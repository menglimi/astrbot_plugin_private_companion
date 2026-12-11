"""Receipt-backed background history; snapshots contain references, never bodies."""

from dataclasses import dataclass
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
import json
import logging

from companion_v2.execution.models import TaskContext, TaskError, digest, require, stamp
from companion_v2.execution.service import outcome
from companion_v2.conversation.reset import background_current, boundary
from companion_v2.conversation.private_history import PrivateConversationHistory
from companion_v2.sources.dependencies import validation_batch

from .service import DeliveryRequest
from .media import manifest_hash, payload_hash


logger = logging.getLogger(__name__)
VERSION = "delivery.history.v1"
_NATIVE_HISTORY_SYNC_OWNERS = frozenset({"proactive.contact", "agenda.reminder", "phone.notice", "device.notice"})
DEFAULT_ITEMS = 8
MAX_ITEMS = 64
MAX_REFERENCES = MAX_ITEMS * 64
MAX_SCAN_ROUNDS = 64
MAX_CHARS = 8192
MAX_ANCESTORS = 128
# Bound unresolved contact counting so historical crashed/unknown deliveries
# cannot permanently pin unresolved_contacts >= 1 and disable burst pacing.
UNRESOLVED_LOOKBACK = timedelta(hours=6)
# After a window reset, keep a short wire-drain grace window for just-sent
# unknown deliveries while clearing older pre-reset ghosts.
RESET_UNRESOLVED_GRACE = timedelta(minutes=15)
CONTEXT_INSTRUCTION = (
    "已发送背景是本窗口已有投递回执的角色发言（非用户新消息）；同一轮分段按原顺序理解，回执不代表已读或约定已完成，不把旧消息当成仍待回复的内容。"
)
INSTRUCTION = CONTEXT_INSTRUCTION + "不要重复已经说过的话。"


@dataclass(frozen=True)
class HistoricalText:
    text: str
    dependencies: tuple[dict, ...] = ()
    image_manifests: tuple[dict, ...] = ()
    voice_speech: str = ""
    voice_delivery_mode: str = ""
    image_caption: str = ""


class BackgroundHistory:
    def __init__(self, delivery, *, messages=None, verify_platform_message=None):
        self.delivery, self.tasks, self.runtime = delivery, delivery.tasks, delivery.runtime
        self.messages = messages
        self.verify_platform_message = verify_platform_message
        self._reply_reads = ContextVar("background_history_reply_reads", default=frozenset())
        # 一次读取内的验证结果（授权、逐条历史、对话快照）只对本次调用有效：
        # 同一条 capture/read 里同一份引用会被展开几十次，重复校验既慢又会把
        # 全局 SQLite 锁占住（见 2026-11-07 性能报告 D1/D2/D3）。作用域用
        # ContextVar 打开，调用结束即失效，绝不跨请求复用。
        self._validation = ContextVar("background_history_validation", default=None)
        self.conversation = PrivateConversationHistory(self)

    @contextmanager
    def validation_scope(self):
        """Share authorization and reference validation inside one bounded read."""
        cache = self._validation.get()
        if cache is not None:
            yield cache
            return
        cache = {"auth": {}, "records": {}, "dialogue": {}}
        token = self._validation.set(cache)
        try:
            yield cache
        finally:
            self._validation.reset(token)

    def _authorize(self, context, action, at):
        """Memoize one authorization check per capture, not once per reference."""
        cache = self._validation.get()
        if cache is None:
            return require(self.tasks.authorize_context(context, action=action, observed_at=at))
        key = (context.key, action, stamp(at))
        hit = cache["auth"].get(key)
        if hit is None:
            hit = require(self.tasks.authorize_context(context, action=action, observed_at=at))
            cache["auth"][key] = hit
        return hit

    @staticmethod
    def reference(row):
        return {key: row[key] for key in ("delivery_id", "payload_hash", "receipt_ref", "delivered_at")}

    @staticmethod
    def _references(references):
        if not isinstance(references, (list, tuple)) or len(references) > MAX_REFERENCES:
            raise TaskError("delivery_history_invalid", "history references must be bounded")
        keys = {"delivery_id", "payload_hash", "receipt_ref", "delivered_at"}
        if any(type(ref) is not dict or set(ref) != keys
               or any(type(v) is not str or not v or len(v) > 1024 for v in ref.values()) for ref in references):
            raise TaskError("delivery_history_invalid", "original history reference is invalid")
        if len({ref["delivery_id"] for ref in references}) != len(references):
            raise TaskError("delivery_history_invalid", "original history references must be unique")

    def _body(self, reference, context, at, *, historical=False, round_metadata=False, validated_records=None):
        return self._body_with_request(reference, context, at, historical=historical,
                                       round_metadata=round_metadata, validated_records=validated_records)[0]

    def _body_with_request(self, reference, context, at, *, historical=False, round_metadata=False,
                           validated_records=None):
        # Validate this confirmed delivery directly on its own trusted receipt,
        # payload hash, recall boundary, and window-reset check without walking
        # ancestor ``body.dependencies`` (preventing recursive domino collapse
        # where one older expired/revoked delivery erases newer confirmed chat).
        if validated_records is None:
            scope = self._validation.get()
            if scope is not None:
                validated_records = scope["records"]
        self._references((reference,))
        identifier = reference["delivery_id"]
        cache_key = (identifier, context.key, stamp(at), historical)
        cached = validated_records.get(cache_key) if validated_records is not None else None
        if cached is None:
            row, request, body = self._validated_history_record(reference, context, at, historical=historical)
            if validated_records is not None:
                validated_records[cache_key] = (dict(reference), row, request, body)
        else:
            cached_ref, row, request, body = cached
            if cached_ref != reference:
                raise TaskError("delivery_history_changed", "history ancestry changed")
        self._references(body.dependencies)
        root = {
            "role": "assistant",
            "origin": "proactive_self" if request.owner == "proactive.contact" else request.owner,
            "owner": request.owner,
            "delivered_at": row["delivered_at"],
            "recipient_read": "unknown",
            "text": body.text,
        }
        if round_metadata:
            root["_history_round"] = "delivery:" + digest([request.owner, request.logical_key])
            root["_history_part"] = {"sequence": request.sequence + 1,
                                     "part_count": request.part_count}
            if body.image_manifests:
                root["_history_image_count"] = len(body.image_manifests)
            if body.image_caption:
                root["_history_image_caption"] = body.image_caption
            if body.voice_speech:
                root["_history_voice_speech"] = body.voice_speech
            if body.voice_delivery_mode:
                root["_history_voice_mode"] = body.voice_delivery_mode
            if request.owner in _NATIVE_HISTORY_SYNC_OWNERS:
                router = getattr(self.delivery, "private_account_router", None)
                actual = router.actual_context(identifier) if router is not None else None
                if actual is None or actual.key == context.key:
                    root["_history_same_window"] = True
        return root, request

    def _validated_history_record(self, ref, context, at, *, historical):
        identifier = ref["delivery_id"]
        row = self.delivery._row(identifier)
        if not historical and not background_current(self.runtime, identifier, context.scope):
            raise TaskError("conversation_context_reset", "the background message precedes this window's reset")
        if (row["state"] != "delivered" or row["origin_key"] != context.key
                or self.reference(row) != ref or datetime.fromisoformat(row["delivered_at"]) > at):
            raise TaskError("delivery_history_changed", "history requires its original confirmed delivery")
        request = DeliveryRequest.restore(row["request_json"])
        if self.verify_platform_message is not None:
            router = getattr(self.delivery, "private_account_router", None)
            actual = router.actual_context(identifier) if router is not None else None
            self.verify_platform_message((actual or request.context).scope, row["platform_ref"])
        owner = self.delivery.owners.get(request.owner)
        if (request.context.key != context.key or request.delivery_id != identifier
                or request.payload_hash != row["payload_hash"] or owner is None or owner.history_read is None):
            raise TaskError("delivery_history_unavailable", "history has no original authorized owner")
        self._authorize(request.context, owner.action, at)
        receipt = self.runtime.read_one("""SELECT receipt_json FROM background_delivery_receipts
            WHERE delivery_id = ? AND receipt_ref = ?""", (identifier, row["receipt_ref"]))
        proof = json.loads(receipt[0]) if receipt else {}
        if any(proof.get(key) != value for key, value in {
            "part_id": identifier, "operation_id": row["operation_id"], "origin_key": context.key,
            "payload_hash": row["payload_hash"], "status": "delivered", "delivered_at": row["delivered_at"],
            "sender": json.loads(row["sender_json"]), "platform_ref": row["platform_ref"],
        }.items()):
            raise TaskError("delivery_history_unproven", "history requires its original trusted receipt")
        body = require(owner.history_read(request, at))
        if (not isinstance(body, HistoricalText)
                or manifest_hash(body.text, body.image_manifests) != row["payload_hash"]):
            raise TaskError("delivery_history_changed", "historical body no longer matches the dispatch")
        return row, request, body

    def capture(self, context, at, *, action="conversation.reply", limit=None, max_chars=None, since=None):
        with validation_batch(self.runtime, at), self.validation_scope() as cache:
            return self._capture(context, at, action=action, limit=limit, max_chars=max_chars, since=since,
                                 validated_records=cache["records"])

    def _capture(self, context, at, *, action, limit, max_chars, since, validated_records=None):
        self._authorize(context, action, at)
        item_cap = DEFAULT_ITEMS if limit is None else max(0, min(int(limit), MAX_ITEMS))
        char_cap = MAX_CHARS if max_chars is None else max(0, min(int(max_chars), MAX_CHARS))
        snapshot = {"version": VERSION, "context_key": context.key, "references": []}
        if not item_cap or not char_cap:
            return snapshot
        scan_limit = max(item_cap, MAX_SCAN_ROUNDS)
        reset = boundary(self.runtime, context.scope)
        bounds = (context.key, stamp(at), reset["background_sequence"] if reset is not None else 0,
                  stamp(since) if since is not None else "")
        rounds = self.runtime.read_all("""SELECT owner, json_extract(request_json, '$.logical_key') AS logical_key,
                MAX(delivered_at) AS latest_at
            FROM background_deliveries
            WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
            GROUP BY owner, logical_key ORDER BY latest_at DESC, owner, logical_key LIMIT ?""",
            (*bounds, scan_limit))
        if not rounds:
            return snapshot
        clauses = " OR ".join("(owner = ? AND json_extract(request_json, '$.logical_key') = ?)"
                              for _ in rounds)
        pair_values = tuple(value for row in rounds for value in (row["owner"], row["logical_key"]))
        rows = self.runtime.read_all(f"""SELECT * FROM background_deliveries
            WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
              AND ({clauses}) ORDER BY delivered_at DESC, delivery_id DESC""",
            (*bounds, *pair_values))
        grouped = {(row["owner"], row["logical_key"]): [] for row in rounds}
        for row in rows:
            request = DeliveryRequest.restore(row["request_json"])
            grouped.setdefault((request.owner, request.logical_key), []).append(row)
        latest = {(row["owner"], row["logical_key"]): row["latest_at"] for row in rounds}
        ordered = sorted(grouped.items(), key=lambda item: latest.get(item[0], ""), reverse=True)
        used = 0
        selected = []
        # Only this synchronous database snapshot shares validation. Every new
        # read (including the send fence) rechecks withdrawals and authority.
        for key, group_rows in ordered:
            if len(selected) >= item_cap:
                break
            group_refs, group_size = [], 0
            for row in sorted(group_rows,
                              key=lambda item: DeliveryRequest.restore(item["request_json"]).sequence):
                ref = self.reference(row)
                try:
                    item = self._body(ref, context, at, validated_records=validated_records)
                except TaskError as error:
                    logger.warning(
                        "delivery_history_item_skipped code=%s owner=%s delivery_id=%s",
                        error.code, row["owner"], row["delivery_id"],
                    )
                    continue  # Optional history unavailable before sealing does not block a new conversation.
                group_refs.append(ref)
                group_size += len(json.dumps(item, ensure_ascii=False))
            if not group_refs or used + group_size > char_cap:
                continue
            selected.append(group_refs)
            used += group_size
        snapshot["references"] = [ref for refs in reversed(selected) for ref in refs]
        return snapshot

    def read(self, snapshot, context, at, *, action="conversation.reply", historical=False,
             round_metadata=False):
        with validation_batch(self.runtime, at), self.validation_scope() as cache:
            return self._read(snapshot, context, at, action=action, historical=historical,
                              round_metadata=round_metadata,
                               validated_records=cache["records"])

    def _read(self, snapshot, context, at, *, action, historical, round_metadata, validated_records=None):
        self._authorize(context, action, at)
        if (type(snapshot) is not dict or set(snapshot) != {"version", "context_key", "references"}
                or snapshot["version"] != VERSION or snapshot["context_key"] != context.key
                or type(snapshot["references"]) is not list or len(snapshot["references"]) > MAX_REFERENCES):
            raise TaskError("delivery_history_invalid", "history snapshot belongs to another original context")
        self._references(snapshot["references"])
        items = tuple(self._body(ref, context, at, historical=historical,
                                 round_metadata=round_metadata, validated_records=validated_records)
                      for ref in snapshot["references"])
        if sum(len(json.dumps({key: value for key, value in item.items() if not key.startswith("_")},
                              ensure_ascii=False)) for item in items) > MAX_CHARS:
            raise TaskError("delivery_history_invalid", "original history exceeds its context budget")
        return items

    @outcome
    def recent(self, context):
        at = self.tasks.now()
        with validation_batch(self.runtime, at), self.validation_scope():
            return self.read(self.capture(context, at), context, at)

    def latest_observed_input(self, context, at, *, action="conversation.reply", by_admission=False):
        """Use event time for readback and admission order when fencing pending work."""
        self._authorize(context, action, at)
        reset = boundary(self.runtime, context.scope)
        order = "i.rowid DESC" if by_admission else "received_at DESC, i.rowid DESC"
        latest = self.runtime.read_one(f"""SELECT i.event_key, i.event_hash, b.created_at,
            json_extract(i.event_json, '$.received_at') AS received_at FROM conversation_inputs i
            JOIN conversation_batches b ON b.batch_id = i.batch_id WHERE b.origin_key = ? AND i.withdrawn = 0
            AND b.rowid > ? AND json_extract(i.event_json, '$.received_at') <= ?
            ORDER BY {order} LIMIT 1""",
            (context.key, reset["batch_sequence"] if reset is not None else 0, stamp(at)))
        last_at = latest["received_at"] if latest else None
        if latest is not None and by_admission:
            last_at = max(last_at, latest["created_at"])
        input_reference = {"event_key": latest["event_key"], "event_hash": latest["event_hash"]} if latest else None
        if self.messages is not None:
            from companion_v2.conversation.native_history import latest_input
            native = latest_input(self.messages, context, at)
            if native is not None and (last_at is None or native[1]["received_at"] >= last_at):
                row, item = native
                last_at = item["received_at"]
                input_reference = {"event_key": row["observation_id"], "event_hash": row["content_hash"]}
            from companion_v2.conversation.native_turns import latest_turn_activity
            turn_input = latest_turn_activity(
                self.runtime,
                context.key,
                end=stamp(at),
                after=reset["reset_at"] if reset is not None and "reset_at" in reset.keys() else None,
            )
            if (turn_input is not None and not turn_input["input_observation_id"]
                    and (last_at is None or turn_input["observed_at"] > last_at)):
                last_at = turn_input["observed_at"]
                input_reference = {"event_key": turn_input["turn_id"], "event_hash": turn_input["observed_at"]}
        return {"latest_input": input_reference, "last_input_at": last_at}

    def interaction(self, context, at, *, action="conversation.reply", exclude_contact_id: str = ""):
        """Observable communication only; unanswered does not mean unread or unwilling.

        When re-validating an in-flight contact at the send fence, ``exclude_contact_id``
        excludes that contact's own dispatched or earlier-part rows so a burst or
        segmented proactive contact never deadlocks on itself.
        """
        latest = self.latest_observed_input(context, at, action=action, by_admission=True)
        reset = boundary(self.runtime, context.scope)
        reset_sequence = reset["background_sequence"] if reset is not None else 0
        at_stamp = stamp(at)
        unresolved_cutoff = stamp(at - UNRESOLVED_LOOKBACK)
        reset_grace_cutoff = stamp(at - RESET_UNRESOLVED_GRACE)
        excluded_ref = str(exclude_contact_id or "").strip()
        counts = self.runtime.read_one("""SELECT
            (SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref'))
             FROM background_deliveries
             WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
               AND delivered_at > ? AND delivered_at <= ? AND rowid > ?
               AND (? = '' OR COALESCE(json_extract(request_json, '$.source_ref'), '') != ?)) AS unanswered,
            (SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref'))
             FROM background_deliveries
             WHERE origin_key = ? AND owner = 'proactive.contact'
               AND state IN ('dispatched', 'accepted', 'unknown')
               AND dispatched_at >= ? AND dispatched_at <= ?
               AND (rowid > ? OR dispatched_at >= ?)
               AND (? = '' OR COALESCE(json_extract(request_json, '$.source_ref'), '') != ?)) AS unresolved""",
            (context.key, latest["last_input_at"] or "", at_stamp, reset_sequence, excluded_ref, excluded_ref,
             context.key, unresolved_cutoff, at_stamp, reset_sequence, reset_grace_cutoff, excluded_ref, excluded_ref))
        return {**latest, "contacts_since_last_input": counts["unanswered"],
                "unresolved_contacts": counts["unresolved"], "recipient_read": "unknown"}

    def _verify_sent_history_row(self, row, context, at):
        """Verify one ``conversation_sent_history`` joined row against receipts and payload hash."""
        if (row["state"] != "delivered" or row["part_receipt_ref"] != row["receipt_ref"]
                or row["part_delivered_at"] != row["delivered_at"]
                or row["part_batch_id"] != row["batch_id"] or not row["platform_ref"]
                or TaskContext.restore(json.loads(row["context_json"])).key != context.key):
            return None
        proof = json.loads(row["receipt_json"])
        if any(proof.get(key) != value for key, value in {
            "part_id": row["part_id"], "operation_id": row["operation_id"],
            "origin_key": context.key, "payload_hash": row["payload_hash"],
            "status": "delivered", "delivered_at": row["delivered_at"],
            "sender": json.loads(row["sender_json"]), "platform_ref": row["platform_ref"],
            "receipt_ref": row["receipt_ref"],
        }.items()):
            return None
        if self.verify_platform_message is not None:
            self.verify_platform_message(context.scope, row["platform_ref"])
        if self.messages is None:
            return None
        batch = self.messages.batch(row["batch_id"])
        active = self._reply_reads.get()
        if row["part_id"] in active or len(active) >= 32:
            raise TaskError("delivery_history_invalid", "reply history ancestry is cyclic or too deep")
        token = self._reply_reads.set(active | {row["part_id"]})
        try:
            request = self.messages._request(batch, context, at, include_tools=False, historical=True)
            owner = self.messages.confirmed_reply_sources
            if owner is not None:
                owner._tool_dependencies(context, row["batch_id"], request)
            images, _, image_position = self.messages.reply_images.for_part(
                row, batch, context, at, request=request, with_position=True)
        finally:
            self._reply_reads.reset(token)
        if payload_hash(row["text"], images, image_position=image_position) != row["payload_hash"]:
            return None
        return {
            "owner": "conversation.confirmed_reply",
            "delivered_at": row["delivered_at"],
            "recipient_read": "unknown",
            "text": row["text"],
            "reference": {key: row[key] for key in ("part_id", "payload_hash", "receipt_ref", "delivered_at")},
        }

    def latest_reply(self, context, at, *, within_minutes, action="proactive.contact", part_id=None, historical=False):
        """The last confirmed foreground text in this window, if its receipt still verifies."""
        self._authorize(context, action, at)
        cutoff = stamp(at - timedelta(minutes=within_minutes)) if within_minutes else ""
        reset = None if historical else boundary(self.runtime, context.scope)
        base_query = """SELECT h.*, p.text, p.payload_hash, p.operation_id,
            p.sender_json, p.platform_ref, p.state, p.receipt_ref AS part_receipt_ref,
            p.delivered_at AS part_delivered_at, p.batch_id AS part_batch_id,
            b.context_json, r.receipt_json
            FROM conversation_sent_history h JOIN conversation_parts p ON p.part_id = h.part_id
            JOIN conversation_batches b ON b.batch_id = h.batch_id
            JOIN conversation_delivery_receipts r ON r.part_id = h.part_id AND r.receipt_ref = h.receipt_ref
            WHERE h.origin_key = ? AND h.delivered_at >= ? AND h.delivered_at <= ? AND b.rowid > ?
            """
        base_params = [context.key, cutoff, stamp(at), reset["batch_sequence"] if reset is not None else 0]
        if part_id is not None:
            base_query += " AND h.part_id = ?"
            base_params.append(part_id)
        native_reply = None
        if self.messages is not None:
            from companion_v2.conversation.native_history import body, reference, rows as native_rows
            for observed in native_rows(self.runtime, context, end=stamp(at), kind="assistant"):
                if part_id is not None and observed["observation_id"] != part_id:
                    continue
                try:
                    ref = reference(observed)
                    item = body(self.messages, ref, context, at, historical=historical)
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                if item["delivered_at"] >= cutoff:
                    native_reply = {"owner": "conversation.native_assistant", **item, "reference": ref}
                    break
        before_seq = None
        page_limit = 1
        while True:
            page_sql = base_query
            page_params = list(base_params)
            if before_seq is not None:
                page_sql += " AND h.history_sequence < ?"
                page_params.append(before_seq)
            page_sql += " ORDER BY h.history_sequence DESC LIMIT ?"
            page_params.append(page_limit)
            rows = self.runtime.read_all(page_sql, tuple(page_params))
            if not rows:
                break
            for row in rows:
                try:
                    verified = self._verify_sent_history_row(row, context, at)
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                if verified is None:
                    continue
                if native_reply is not None and native_reply["delivered_at"] >= verified["delivered_at"]:
                    return native_reply
                return verified
            if len(rows) < page_limit:
                break
            before_seq = rows[-1]["history_sequence"]
            page_limit = 16
        return native_reply

    def _merge_reply_segments(self, anchor, segments, *, turn_key_field=None, turn_key=None):
        """Merge chronological reply segments for one trigger turn onto the anchor reply view."""
        if not segments:
            return anchor
        merged_parts = [seg["text"] for seg in segments if isinstance(seg.get("text"), str) and seg["text"].strip()]
        merged_text = "\n".join(merged_parts) if merged_parts else anchor.get("text", "")
        delivered_times = [seg["delivered_at"] for seg in segments if isinstance(seg.get("delivered_at"), str) and seg["delivered_at"]]
        latest_delivered = max(delivered_times) if delivered_times else anchor.get("delivered_at", "")
        merged = {
            **anchor,
            "text": merged_text,
            "delivered_at": latest_delivered,
            "segment_count": len(segments),
        }
        if len(segments) > 1:
            merged["segments"] = [
                {"text": seg["text"], "delivered_at": seg["delivered_at"]}
                for seg in segments
            ]
        if turn_key_field and turn_key:
            merged[turn_key_field] = turn_key
        return merged

    def _collect_turn_segments_for_reference(self, anchor, reference, context, at, *, historical=False):
        """Expand one verified reply reference to all confirmed segments of its foreground turn."""
        if isinstance(reference, dict) and reference.get("kind") == "native_reply":
            if self.messages is None:
                return anchor
            from companion_v2.conversation.native_history import body, reference as native_ref
            from companion_v2.conversation.native_observations import observations_available
            if not observations_available(self.runtime):
                return anchor
            anchor_row = self.runtime.read_one(
                "SELECT turn_id FROM conversation_native_observations WHERE observation_id = ?",
                (reference["observation_id"],),
            )
            turn_id = str(anchor_row["turn_id"] or "") if anchor_row is not None else ""
            if not turn_id:
                return anchor
            sibling_rows = self.runtime.read_all(
                """SELECT * FROM conversation_native_observations
                WHERE context_key = ? AND kind = 'assistant' AND delivery_state = 'send_returned'
                  AND turn_id = ? AND effective_at <= ?
                ORDER BY effective_at ASC, rowid ASC""",
                (context.key, turn_id, stamp(at)),
            )
            segments = []
            seen_ids = set()
            for row in sibling_rows:
                obs_id = row["observation_id"]
                if obs_id in seen_ids:
                    continue
                try:
                    ref = native_ref(row)
                    item = body(self.messages, ref, context, at, historical=historical)
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                seen_ids.add(obs_id)
                segments.append({
                    "id": obs_id,
                    "text": item["text"],
                    "delivered_at": item["delivered_at"],
                    "reference": ref,
                })
            if not segments:
                return anchor
            return self._merge_reply_segments(anchor, segments, turn_key_field="turn_id", turn_key=turn_id)

        part_id = reference.get("part_id") if isinstance(reference, dict) else None
        if not part_id:
            return anchor
        reset = None if historical else boundary(self.runtime, context.scope)
        anchor_row = self.runtime.read_one(
            "SELECT batch_id FROM conversation_sent_history WHERE part_id = ? AND origin_key = ?",
            (part_id, context.key),
        )
        batch_id = str(anchor_row["batch_id"] or "") if anchor_row is not None else ""
        if not batch_id:
            return anchor
        rows = self.runtime.read_all(
            """SELECT h.*, p.text, p.payload_hash, p.operation_id,
                p.sender_json, p.platform_ref, p.state, p.receipt_ref AS part_receipt_ref,
                p.delivered_at AS part_delivered_at, p.batch_id AS part_batch_id,
                b.context_json, r.receipt_json
                FROM conversation_sent_history h JOIN conversation_parts p ON p.part_id = h.part_id
                JOIN conversation_batches b ON b.batch_id = h.batch_id
                JOIN conversation_delivery_receipts r ON r.part_id = h.part_id AND r.receipt_ref = h.receipt_ref
                WHERE h.origin_key = ? AND h.batch_id = ? AND h.delivered_at <= ? AND b.rowid > ?
                ORDER BY h.history_sequence ASC""",
            (context.key, batch_id, stamp(at), reset["batch_sequence"] if reset is not None else 0),
        )
        segments = []
        seen_ids = set()
        for row in rows:
            pid = row["part_id"]
            if pid in seen_ids:
                continue
            try:
                verified = self._verify_sent_history_row(row, context, at)
            except (TaskError, ValueError, KeyError, TypeError):
                continue
            if verified is None:
                continue
            seen_ids.add(pid)
            segments.append({
                "id": pid,
                "text": verified["text"],
                "delivered_at": verified["delivered_at"],
                "reference": verified["reference"],
            })
        if not segments:
            return anchor
        return self._merge_reply_segments(anchor, segments, turn_key_field="batch_id", turn_key=batch_id)

    def latest_reply_turn(self, context, at, *, reference=None, within_minutes=0,
                          action="proactive.contact", historical=False):
        """Return a merged view of all confirmed reply segments belonging to one foreground turn.

        When ``reference`` is provided it is verified first via ``verify_reply`` so
        tamper/withdrawal checks remain strict, then expanded to include all verified
        segments from the same ``turn_id`` (native) or ``batch_id`` (V2) up to ``at``.
        """
        if reference is not None:
            anchor = self.verify_reply(reference, context, at, historical=historical)
            return self._collect_turn_segments_for_reference(anchor, reference, context, at, historical=historical)
        latest = self.latest_reply(context, at, within_minutes=within_minutes, action=action, historical=historical)
        if latest is None:
            return None
        return self._collect_turn_segments_for_reference(latest, latest["reference"], context, at, historical=historical)

    def latest_reply_cursor(self, context, at, *, action="proactive.contact", historical=False):
        """Return a deterministic cursor for the newest delivered foreground reply segment.

        Used by proactive pre-send guards so any newer foreground normal reply segment
        sent between draft preparation and dispatch cleanly invalidates the stale draft.
        """
        latest = self.latest_reply(context, at, within_minutes=0, action=action, historical=historical)
        if latest is None:
            return None
        ref = latest["reference"]
        if isinstance(ref, dict) and ref.get("kind") == "native_reply":
            obs_id = ref["observation_id"]
            row = self.runtime.read_one(
                "SELECT turn_id FROM conversation_native_observations WHERE observation_id = ?",
                (obs_id,),
            )
            turn_id = str(row["turn_id"] or "") if row is not None else ""
            if turn_id:
                count_row = self.runtime.read_one(
                    """SELECT COUNT(*) AS cnt FROM conversation_native_observations
                    WHERE context_key = ? AND kind = 'assistant' AND delivery_state = 'send_returned'
                      AND turn_id = ? AND effective_at <= ?""",
                    (context.key, turn_id, stamp(at)),
                )
                segment_count = int(count_row["cnt"]) if count_row is not None else 1
            else:
                segment_count = 1
            return {
                "kind": "native_reply",
                "latest_id": obs_id,
                "delivered_at": latest["delivered_at"],
                "turn_key": turn_id or obs_id,
                "segment_count": max(1, segment_count),
            }
        part_id = ref["part_id"]
        row = self.runtime.read_one(
            "SELECT batch_id FROM conversation_sent_history WHERE part_id = ? AND origin_key = ?",
            (part_id, context.key),
        )
        batch_id = str(row["batch_id"] or "") if row is not None else ""
        if batch_id:
            reset = None if historical else boundary(self.runtime, context.scope)
            count_row = self.runtime.read_one(
                """SELECT COUNT(*) AS cnt FROM conversation_sent_history h
                JOIN conversation_batches b ON b.batch_id = h.batch_id
                WHERE h.origin_key = ? AND h.batch_id = ? AND h.delivered_at <= ? AND b.rowid > ?""",
                (context.key, batch_id, stamp(at), reset["batch_sequence"] if reset is not None else 0),
            )
            segment_count = int(count_row["cnt"]) if count_row is not None else 1
        else:
            segment_count = 1
        return {
            "kind": "confirmed_reply",
            "latest_id": part_id,
            "delivered_at": latest["delivered_at"],
            "turn_key": batch_id or part_id,
            "segment_count": max(1, segment_count),
        }

    def verify_reply(self, reference, context, at, *, historical=False):
        if isinstance(reference, dict) and reference.get("kind") == "native_reply":
            from companion_v2.conversation.native_history import body
            self._authorize(context, "proactive.contact", at)
            if self.messages is None:
                raise TaskError("native_history_unavailable", "native reply owner is unavailable")
            return {"owner": "conversation.native_assistant",
                    **body(self.messages, reference, context, at, historical=historical), "reference": reference}
        if (type(reference) is not dict or set(reference) != {"part_id", "payload_hash", "receipt_ref", "delivered_at"}
                or any(type(value) is not str or not value or len(value) > 1024 for value in reference.values())):
            raise TaskError("delivery_history_invalid", "last reply reference is invalid")
        current = self.latest_reply(context, at, within_minutes=0, part_id=reference["part_id"], historical=historical)
        if current is None or current["reference"] != reference:
            raise TaskError("delivery_history_changed", "last reply or its source was withdrawn or changed")
        return current
