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
from companion_v2.sources.dependencies import active_validation_batch, validation_batch

from .service import DeliveryRequest, OutboundDelivery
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
        cache = {
            "auth": {},
            "records": {},
            "dialogue": {},
            "dialogue_snapshots": {},
            "reset": {},
            "delivery_rows": {},
            "parsed_requests": {},
            "parsed_contexts": {},
            "receipts": {},
            "receipt_ids_loaded": set(),
            "actual_contexts": {},
            "reply_recalls_checked": set(),
            "reply_recalled": set(),
            "reply_ref_recalled": {},
        }
        token = self._validation.set(cache)
        try:
            yield cache
        finally:
            self._validation.reset(token)

    def _reset_boundary(self, scope, at=None):
        cache = self._validation.get()
        if cache is not None and scope in cache["reset"]:
            return cache["reset"][scope]
        saved = boundary(self.runtime, scope)
        if cache is not None:
            cache["reset"][scope] = saved
        batch = active_validation_batch(self.runtime, at) if at is not None else active_validation_batch(self.runtime)
        if batch is not None and batch.active:
            batch.extras.setdefault("reset.boundary", {})[scope] = saved
        return saved

    def _delivery_row(self, identifier):
        cache = self._validation.get()
        if (cache is not None and type(self.delivery)._row is OutboundDelivery._row
                and identifier in cache["delivery_rows"]):
            row = cache["delivery_rows"][identifier]
            if row is None:
                raise TaskError("delivery_not_found", "delivery record does not exist")
            return row
        return self.delivery._row(identifier)

    def _parsed_request(self, row):
        cache = self._validation.get()
        identifier = row["delivery_id"]
        if cache is not None and identifier in cache["parsed_requests"]:
            return cache["parsed_requests"][identifier]
        if cache is not None:
            data = json.loads(row["request_json"])
            ctx_doc = data["context"]
            ctx_key_str = json.dumps(ctx_doc, sort_keys=True, separators=(",", ":"))
            ctx = cache["parsed_contexts"].get(ctx_key_str)
            if ctx is None:
                ctx = TaskContext.restore(ctx_doc)
                cache["parsed_contexts"][ctx_key_str] = ctx
            req = DeliveryRequest(**{
                **data,
                "context": ctx,
                "not_before": datetime.fromisoformat(data["not_before"]),
                "deadline_at": datetime.fromisoformat(data["deadline_at"]),
            })
            cache["parsed_requests"][identifier] = req
            return req
        return DeliveryRequest.restore(row["request_json"])

    def _actual_context(self, identifier):
        router = getattr(self.delivery, "private_account_router", None)
        if router is None:
            return None
        cache = self._validation.get()
        if cache is not None and identifier in cache["actual_contexts"]:
            return cache["actual_contexts"][identifier]
        actual = router.actual_context(identifier)
        if cache is not None:
            cache["actual_contexts"][identifier] = actual
        return actual

    def _check_platform_message(self, scope, platform_ref):
        if self.verify_platform_message is None:
            return
        cache = self._validation.get()
        if cache is not None:
            ref_key = (scope, platform_ref)
            recalled = cache["reply_ref_recalled"].get(ref_key)
            if recalled is not None:
                if recalled:
                    raise TaskError("message_withdrawn", "the original native message has been withdrawn")
                return
        from companion_v2.conversation.recalls import ConversationRecalls, MessageRecall
        if (cache is not None
                and getattr(self.verify_platform_message, "__func__", None) is ConversationRecalls.check_reply):
            prefix = ConversationRecalls.platform_reference(scope, "")
            if not (isinstance(platform_ref, str) and platform_ref.startswith(prefix)):
                cache["reply_ref_recalled"][(scope, platform_ref)] = False
                return
            if not scope.is_resolved:
                cache["reply_ref_recalled"][(scope, platform_ref)] = False
                return
            message_id = platform_ref[len(prefix):]
            marker = MessageRecall.from_scope(scope, message_id, scope.account_id)
            if marker.key in cache["reply_recalls_checked"] and marker.legacy_key in cache["reply_recalls_checked"]:
                is_rec = marker.key in cache["reply_recalled"] or marker.legacy_key in cache["reply_recalled"]
                cache["reply_ref_recalled"][(scope, platform_ref)] = is_rec
                if is_rec:
                    raise TaskError("message_withdrawn", "the original native message has been withdrawn")
                return
        self.verify_platform_message(scope, platform_ref)

    def _prefetch_delivery_batch(self, rows, delivery_ids, context, at, *, historical=False, include_owner_prefetch=True):
        """Batch-load delivery rows, receipts, linked routes, recalls, and owner artifacts in O(1) SQL queries."""
        cache = self._validation.get()
        if cache is None:
            return
        in_chunk = 400
        can_cache_rows = type(self.delivery)._row is OutboundDelivery._row
        loaded_rows = []
        if rows is not None:
            for row in rows:
                loaded_rows.append(row)
                if can_cache_rows:
                    cache["delivery_rows"][row["delivery_id"]] = row
        if delivery_ids is not None and can_cache_rows:
            missing_ids = tuple(dict.fromkeys(
                did for did in delivery_ids if isinstance(did, str) and did and did not in cache["delivery_rows"]
            ))
            if missing_ids:
                for start in range(0, len(missing_ids), in_chunk):
                    chunk = missing_ids[start:start + in_chunk]
                    marks = ",".join("?" for _ in chunk)
                    for row in self.runtime.read_all(
                        f"SELECT rowid AS _rowid, * FROM background_deliveries WHERE delivery_id IN ({marks})",
                        chunk,
                    ):
                        cache["delivery_rows"][row["delivery_id"]] = row
                for did in missing_ids:
                    cache["delivery_rows"].setdefault(did, None)
            loaded_rows = [cache["delivery_rows"][did] for did in dict.fromkeys(delivery_ids)
                           if cache["delivery_rows"].get(did) is not None]

        if not loaded_rows:
            return

        if not historical:
            self._reset_boundary(context.scope, at=at)

        all_ids = tuple(dict.fromkeys(row["delivery_id"] for row in loaded_rows))

        # 1. Batch-load receipts for all candidate deliveries.
        if include_owner_prefetch:
            missing_receipt_ids = tuple(did for did in all_ids if did not in cache["receipt_ids_loaded"])
            if missing_receipt_ids:
                for start in range(0, len(missing_receipt_ids), in_chunk):
                    chunk = missing_receipt_ids[start:start + in_chunk]
                    marks = ",".join("?" for _ in chunk)
                    for rec in self.runtime.read_all(
                        f"SELECT delivery_id, receipt_ref, receipt_json FROM background_delivery_receipts "
                        f"WHERE delivery_id IN ({marks})",
                        chunk,
                    ):
                        cache["receipts"][(rec["delivery_id"], rec["receipt_ref"])] = rec["receipt_json"]
                cache["receipt_ids_loaded"].update(missing_receipt_ids)

        # 2. Batch-load linked-account actual contexts when router is attached.
        router = getattr(self.delivery, "private_account_router", None)
        if router is not None and callable(getattr(router, "prefetch_actual_contexts", None)):
            missing_router_ids = tuple(did for did in all_ids if did not in cache["actual_contexts"])
            if missing_router_ids:
                cache["actual_contexts"].update(router.prefetch_actual_contexts(missing_router_ids))

        # 3. Parse requests once for recall batching and owner prefetch.
        parsed_requests = []
        for row in loaded_rows:
            try:
                req = self._parsed_request(row)
            except Exception:
                continue
            parsed_requests.append((row, req))

        # 4. Batch-check platform reply recall markers in inbox.
        from companion_v2.conversation.recalls import CONSUMER as RECALL_CONSUMER, ConversationRecalls, MessageRecall
        if (self.verify_platform_message is not None
                and getattr(self.verify_platform_message, "__func__", None) is ConversationRecalls.check_reply):
            recall_keys = []
            ref_markers = []
            prefix_by_scope = {}
            for row, req in parsed_requests:
                actual = cache["actual_contexts"].get(row["delivery_id"]) if router is not None else None
                target_scope = (actual or req.context).scope
                platform_ref = row["platform_ref"]
                ref_key = (target_scope, platform_ref)
                if ref_key in cache["reply_ref_recalled"]:
                    continue
                if not target_scope.is_resolved or not isinstance(platform_ref, str):
                    cache["reply_ref_recalled"][ref_key] = False
                    continue
                prefix = prefix_by_scope.get(target_scope)
                if prefix is None:
                    prefix = ConversationRecalls.platform_reference(target_scope, "")
                    prefix_by_scope[target_scope] = prefix
                if not platform_ref.startswith(prefix):
                    cache["reply_ref_recalled"][ref_key] = False
                    continue
                marker = MessageRecall.from_scope(target_scope, platform_ref[len(prefix):], target_scope.account_id)
                k1, k2 = marker.key, marker.legacy_key
                ref_markers.append((ref_key, k1, k2))
                if k1 not in cache["reply_recalls_checked"]:
                    recall_keys.append(k1)
                if k2 not in cache["reply_recalls_checked"]:
                    recall_keys.append(k2)
            if recall_keys:
                unique_keys = tuple(dict.fromkeys(recall_keys))
                for start in range(0, len(unique_keys), in_chunk):
                    chunk = unique_keys[start:start + in_chunk]
                    marks = ",".join("?" for _ in chunk)
                    for hit in self.runtime.read_all(
                        f"SELECT event_id FROM inbox WHERE consumer = ? AND event_id IN ({marks})",
                        (RECALL_CONSUMER, *chunk),
                    ):
                        cache["reply_recalled"].add(hit["event_id"])
                cache["reply_recalls_checked"].update(unique_keys)
            for ref_key, k1, k2 in ref_markers:
                cache["reply_ref_recalled"][ref_key] = (
                    k1 in cache["reply_recalled"] or k2 in cache["reply_recalled"]
                )

        # 5. Invoke owner-specific batch prefetch hooks (e.g. proactive contacts + native dialogue).
        if include_owner_prefetch:
            by_owner: dict[str, list[DeliveryRequest]] = {}
            for _, req in parsed_requests:
                if req.context.key == context.key:
                    by_owner.setdefault(req.owner, []).append(req)
            for owner_name, owner_requests in by_owner.items():
                owner = self.delivery.owners.get(owner_name)
                if owner is not None and owner.history_prefetch is not None:
                    owner.history_prefetch(owner_requests, context, at)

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
                actual = self._actual_context(identifier)
                if actual is None or actual.key == context.key:
                    root["_history_same_window"] = True
        return root, request

    def _validated_history_record(self, ref, context, at, *, historical):
        identifier = ref["delivery_id"]
        row = self._delivery_row(identifier)
        if not historical:
            reset = self._reset_boundary(context.scope, at=at)
            if reset is not None:
                if "_rowid" in row.keys():
                    is_current = row["_rowid"] > reset["background_sequence"]
                else:
                    is_current = background_current(self.runtime, identifier, context.scope)
                if not is_current:
                    raise TaskError("conversation_context_reset", "the background message precedes this window's reset")
        if (row["state"] != "delivered" or row["origin_key"] != context.key
                or self.reference(row) != ref or datetime.fromisoformat(row["delivered_at"]) > at):
            raise TaskError("delivery_history_changed", "history requires its original confirmed delivery")
        request = self._parsed_request(row)
        if self.verify_platform_message is not None:
            actual = self._actual_context(identifier)
            self._check_platform_message((actual or request.context).scope, row["platform_ref"])
        owner = self.delivery.owners.get(request.owner)
        if (request.context.key != context.key or request.delivery_id != identifier
                or request.payload_hash != row["payload_hash"] or owner is None or owner.history_read is None):
            raise TaskError("delivery_history_unavailable", "history has no original authorized owner")
        self._authorize(request.context, owner.action, at)
        cache = self._validation.get()
        if cache is not None and identifier in cache["receipt_ids_loaded"]:
            raw_receipt = cache["receipts"].get((identifier, row["receipt_ref"]))
            proof = json.loads(raw_receipt) if raw_receipt else {}
        else:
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

    def capture(self, context, at, *, action="conversation.reply", limit=None, max_chars=None, since=None,
                delivered_through=None):
        # A new conversation may acquire its first binding after the incoming message.
        # Validate current authority, but never include receipts newer than the input.
        cutoff = at if delivered_through is None else min(at, delivered_through)
        with validation_batch(self.runtime, at), self.validation_scope() as cache:
            return self._capture(context, at, action=action, limit=limit, max_chars=max_chars, since=since, cutoff=cutoff,
                                 validated_records=cache["records"])

    def _capture(self, context, at, *, action, limit, max_chars, since, cutoff, validated_records=None):
        self._authorize(context, action, at)
        item_cap = DEFAULT_ITEMS if limit is None else max(0, min(int(limit), MAX_ITEMS))
        char_cap = MAX_CHARS if max_chars is None else max(0, min(int(max_chars), MAX_CHARS))
        snapshot = {"version": VERSION, "context_key": context.key, "references": []}
        if not item_cap or not char_cap:
            return snapshot
        scan_limit = max(item_cap, MAX_SCAN_ROUNDS)
        reset = self._reset_boundary(context.scope, at=at)
        bounds = (context.key, stamp(cutoff), reset["background_sequence"] if reset is not None else 0,
                  stamp(since) if since is not None else "")
        rounds = self.runtime.read_all("""SELECT owner, json_extract(request_json, '$.logical_key') AS logical_key,
                json_extract(request_json, '$.source_ref') AS source_ref, MAX(delivered_at) AS latest_at
            FROM background_deliveries
            WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
            GROUP BY owner, logical_key ORDER BY latest_at DESC, owner, logical_key LIMIT ?""",
            (*bounds, scan_limit))
        # A mutable source can outlive several delivered versions. Filter only new
        # snapshots; reading a sealed reference must still check its exact version.
        for owner in self.delivery.owners.values():
            if owner.history_keys is None:
                continue
            sources = {row["source_ref"] for row in rounds if row["owner"] == owner.name}
            if sources:
                current = owner.history_keys(sources)
                rounds = [row for row in rounds
                          if row["owner"] != owner.name or row["logical_key"] in current]
        if not rounds:
            return snapshot
        clauses = " OR ".join("(owner = ? AND json_extract(request_json, '$.logical_key') = ?)"
                              for _ in rounds)
        pair_values = tuple(value for row in rounds for value in (row["owner"], row["logical_key"]))
        rows = self.runtime.read_all(f"""SELECT rowid AS _rowid, * FROM background_deliveries
            WHERE origin_key = ? AND state = 'delivered' AND delivered_at <= ? AND rowid > ? AND delivered_at >= ?
              AND ({clauses}) ORDER BY delivered_at DESC, delivery_id DESC""",
            (*bounds, *pair_values))
        self._prefetch_delivery_batch(rows, None, context, at, historical=False, include_owner_prefetch=True)
        grouped = {(row["owner"], row["logical_key"]): [] for row in rounds}
        for row in rows:
            request = self._parsed_request(row)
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
            for row in sorted(group_rows, key=lambda item: self._parsed_request(item).sequence):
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
        uncached_ids = [
            ref["delivery_id"] for ref in snapshot["references"]
            if validated_records is None
            or (ref["delivery_id"], context.key, stamp(at), historical) not in validated_records
        ]
        if uncached_ids:
            self._prefetch_delivery_batch(
                None, uncached_ids, context, at, historical=historical, include_owner_prefetch=True,
            )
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

    def _has_proactive_contacts_table(self) -> bool:
        """Check whether ``proactive_contacts`` exists so delivery-only schemas stay decoupled."""
        cached = getattr(self, "_proactive_contacts_table_present", None)
        if cached is not None:
            return cached
        row = self.runtime.read_one(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'proactive_contacts'",
            (),
        )
        present = row is not None
        if present:
            self._proactive_contacts_table_present = True
        return present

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
        if self._has_proactive_contacts_table():
            counts = self.runtime.read_one("""SELECT
                (SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref'))
                 FROM background_deliveries
                 WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                   AND delivered_at > ? AND delivered_at <= ? AND rowid > ?
                   AND (? = '' OR COALESCE(json_extract(request_json, '$.source_ref'), '') != ?)) AS unanswered,
                (SELECT COUNT(DISTINCT COALESCE(
                     NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''),
                     NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''),
                     json_extract(d.request_json, '$.source_ref')
                 ))
                 FROM background_deliveries d
                 LEFT JOIN proactive_contacts c
                   ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                 WHERE d.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND d.delivered_at > ? AND d.delivered_at <= ? AND d.rowid > ?
                   AND (? = '' OR COALESCE(json_extract(d.request_json, '$.source_ref'), '') != ?)) AS unanswered_rounds,
                (SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref'))
                 FROM background_deliveries
                 WHERE origin_key = ? AND owner = 'proactive.contact'
                   AND state IN ('dispatched', 'accepted', 'unknown')
                   AND dispatched_at >= ? AND dispatched_at <= ?
                   AND (rowid > ? OR dispatched_at >= ?)
                   AND (? = '' OR COALESCE(json_extract(request_json, '$.source_ref'), '') != ?)) AS unresolved""",
                (context.key, latest["last_input_at"] or "", at_stamp, reset_sequence, excluded_ref, excluded_ref,
                 context.key, latest["last_input_at"] or "", at_stamp, reset_sequence, excluded_ref, excluded_ref,
                 context.key, unresolved_cutoff, at_stamp, reset_sequence, reset_grace_cutoff, excluded_ref, excluded_ref))
            unanswered_rounds = counts["unanswered_rounds"]
        else:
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
            unanswered_rounds = counts["unanswered"]
        return {**latest, "contacts_since_last_input": counts["unanswered"],
                "unanswered_rounds_since_last_input": unanswered_rounds,
                "unresolved_contacts": counts["unresolved"], "recipient_read": "unknown"}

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
                    if (row["state"] != "delivered" or row["part_receipt_ref"] != row["receipt_ref"]
                        or row["part_delivered_at"] != row["delivered_at"]
                        or row["part_batch_id"] != row["batch_id"] or not row["platform_ref"]
                        or TaskContext.restore(json.loads(row["context_json"])).key != context.key):
                        continue
                    proof = json.loads(row["receipt_json"])
                    if any(proof.get(key) != value for key, value in {
                        "part_id": row["part_id"], "operation_id": row["operation_id"],
                        "origin_key": context.key, "payload_hash": row["payload_hash"],
                        "status": "delivered", "delivered_at": row["delivered_at"],
                        "sender": json.loads(row["sender_json"]), "platform_ref": row["platform_ref"],
                        "receipt_ref": row["receipt_ref"],
                    }.items()):
                        continue
                    if self.verify_platform_message is not None:
                        self.verify_platform_message(context.scope, row["platform_ref"])
                    if self.messages is None:
                        continue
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
                        continue
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                if native_reply is not None and native_reply["delivered_at"] >= row["delivered_at"]:
                    return native_reply
                return {"owner": "conversation.confirmed_reply", "delivered_at": row["delivered_at"],
                        "recipient_read": "unknown", "text": row["text"],
                        "reference": {key: row[key] for key in ("part_id", "payload_hash", "receipt_ref", "delivered_at")}}
            if len(rows) < page_limit:
                break
            before_seq = rows[-1]["history_sequence"]
            page_limit = 16
        return native_reply

    def native_turn_replies(self, context, turn_id, at):
        """Read verified text sent in one native turn and its current fingerprint."""
        from companion_v2.conversation.native_history import body, reference, rows
        from companion_v2.conversation.native_observations import ASSISTANT_OWNER
        from companion_v2.conversation.native_turns import turns_available

        self._authorize(context, "proactive.contact", at)
        if self.messages is None or not turns_available(self.runtime):
            raise TaskError("contact_judge_history_unavailable", "native reply history is unavailable")
        with self.runtime.read_snapshot(), validation_batch(self.runtime, at):
            turn = self.runtime.read_one(
                "SELECT observed_at, last_sent_at FROM conversation_native_turns WHERE turn_id = ? AND context_key = ?",
                (turn_id, context.key),
            )
            if turn is None:
                return (), digest(None)
            parts = []
            references = []
            for row in reversed(rows(self.runtime, context, start=turn["observed_at"], end=stamp(at),
                                     kind="assistant", turn_id=turn_id, limit=None)):
                ref = reference(row)
                try:
                    item = body(self.messages, ref, context, at)
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                if item["owner"] == ASSISTANT_OWNER:
                    parts.append(item["text"])
                    references.append((ref, item["delivered_at"]))
            # The turn's send time also advances when a repeated segment reuses
            # an existing text observation.
            return tuple(parts), digest([turn["last_sent_at"], references])

    def verify_reply(self, reference, context, at, *, historical=False):
        if isinstance(reference, dict) and reference.get("kind") == "native_reply":
            from companion_v2.conversation.native_history import body
            self._authorize(context, "proactive.contact", at)
            if self.messages is None:
                raise TaskError("native_history_unavailable", "native reply owner is unavailable")
            scope = self._validation.get()
            if scope is not None:
                cache_key = (
                    "verify_native_reply", context.key, stamp(at), historical,
                    reference.get("observation_id"), reference.get("content_hash"), reference.get("observed_at"),
                )
                hit = scope["dialogue"].get(cache_key)
                if hit is not None:
                    return {**hit}
                item = {"owner": "conversation.native_assistant",
                        **body(self.messages, reference, context, at, historical=historical), "reference": reference}
                scope["dialogue"][cache_key] = item
                return {**item}
            return {"owner": "conversation.native_assistant",
                    **body(self.messages, reference, context, at, historical=historical), "reference": reference}
        if (type(reference) is not dict or set(reference) != {"part_id", "payload_hash", "receipt_ref", "delivered_at"}
                or any(type(value) is not str or not value or len(value) > 1024 for value in reference.values())):
            raise TaskError("delivery_history_invalid", "last reply reference is invalid")
        current = self.latest_reply(context, at, within_minutes=0, part_id=reference["part_id"], historical=historical)
        if current is None or current["reference"] != reference:
            raise TaskError("delivery_history_changed", "last reply or its source was withdrawn or changed")
        return current
