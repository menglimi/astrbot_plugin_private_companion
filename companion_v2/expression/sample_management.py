"""Review raw writing separately from adopting a generated expression rule."""

from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import ScopeKind

from .configuration import read_settings


MAX_SAMPLE_BATCH = 64


class ExpressionSampleManagement:
    def __init__(self, styles):
        self.styles, self.app = styles, styles.app
        self.runtime, self.samples = styles.runtime, styles.samples

    def _collect(self, context, at):
        policy = read_settings(self.runtime, context)
        samples = self.samples.inspect_inputs(context, at, window_hours=policy.window_hours,
            sample_chars=policy.sample_chars,
            member_ids=policy.selected_members if context.scope.kind is ScopeKind.GROUP else None,
            top_level_text_only=policy.top_level_text_only)
        return policy, samples

    def _verify_single_sample(self, context, handle, at, policy):
        """O(1) single-handle verification — never scans 512 messages inside a write lock."""
        verifier = getattr(self.samples, "verify_input_handle", None)
        if callable(verifier):
            return verifier(
                context,
                handle,
                at,
                window_hours=policy.window_hours,
                sample_chars=policy.sample_chars,
                member_ids=policy.selected_members if context.scope.kind is ScopeKind.GROUP else None,
                top_level_text_only=policy.top_level_text_only,
            )
        _, samples = self._collect(context, at)
        return next((sample for sample in samples.samples if sample.handle == handle), None)

    @staticmethod
    def _token(operator, context, value, revision):
        return digest(["expression-sample-decision.v1", operator.subject, operator.binding_id,
            operator.binding_revision, context.key, value, revision])

    @outcome
    def list(self, *, operator, context, state="all", limit=24, after_id=None):
        if state not in ("all", "pending", "approved", "rejected") or type(limit) is not int or not 1 <= limit <= 64:
            raise TaskError("expression_query_invalid", "invalid sample query")
        if after_id is not None and (type(after_id) is not str or len(after_id) > 512):
            raise TaskError("expression_query_invalid", "invalid sample cursor")
        at = self.styles.management.ledger.now()
        pending_writes = []
        with self.runtime.read_snapshot():
            _, revision = self.styles._authorize(operator, context, at)
            policy, samples = self._collect(context, at)
            ordered = sorted(samples.samples, key=lambda sample: (
                stamp(sample.received_at) if sample.received_at else "", sample.handle), reverse=True)
            cursor_index = -1
            if after_id is not None:
                cursor_index = next((index for index, sample in enumerate(ordered) if sample.handle == after_id), -1)
                if cursor_index < 0:
                    raise TaskError("expression_view_stale", "sample cursor is no longer available")
            key_pairs = [(self.samples.reviews.key(context, sample.handle), sample) for sample in ordered]
            raw_map = self.samples.reviews.read_raw_keys(key for key, _ in key_pairs)
            items, counts, eligible_count = [], {"pending": 0, "approved": 0, "rejected": 0}, 0
            for index, (review_key, sample) in enumerate(key_pairs):
                stored = self.samples.reviews.parse_raw_value(raw_map.get(review_key), sample.handle)
                content_hash = sample.content_hash or digest(sample.text)
                if stored is not None and stored["content_hash"] == content_hash:
                    value = stored
                else:
                    value = {
                        "handle": sample.handle,
                        "content_hash": content_hash,
                        "state": "pending",
                        "revision": stored["revision"] + 1 if stored else 1,
                        "seen_at": stamp(at),
                        "decided_at": None,
                        "decided_by": None,
                        "decision_key": None,
                    }
                    pending_writes.append((review_key, sample.handle, stored, value))
                counts[value["state"]] += 1
                eligible = (
                    value["state"] == "approved"
                    or (not policy.sample_review_enabled and value["state"] == "pending")
                )
                eligible_count += int(eligible)
                if (state != "all" and value["state"] != state) or index <= cursor_index:
                    continue
                actions = ["approve", "reject"] if value["state"] == "pending" else (
                    ["reject"] if value["state"] == "approved" else ["approve"])
                items.append({"handle": sample.handle, "text": sample.text, "sender_id": sample.sender_id,
                    "received_at": stamp(sample.received_at) if sample.received_at else None,
                    "state": value["state"], "decided_at": value["decided_at"], "actions": actions,
                    "eligible": eligible,
                    "view_token": self._token(operator, context, value, revision)})
        # Only open a write transaction if brand-new or hash-changed samples need recording.
        # Guard against TOCTOU races with concurrent approve/reject commands:
        # - Brand-new keys use DO NOTHING so a concurrent write is never clobbered.
        # - Hash-changed rows re-check stored revision inside the write transaction.
        if pending_writes:
            with self.runtime.transaction() as connection:
                for review_key, sample_handle, expected_stored, value in pending_writes:
                    if expected_stored is None:
                        connection.execute(
                            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                            ON CONFLICT(key) DO NOTHING""",
                            (review_key, encode(value)),
                        )
                    else:
                        cur_row = connection.execute(
                            "SELECT value FROM runtime_metadata WHERE key = ?",
                            (review_key,),
                        ).fetchone()
                        current = self.samples.reviews.parse_raw_value(
                            cur_row["value"] if cur_row is not None else None,
                            sample_handle,
                        )
                        if current is None or current["revision"] == expected_stored["revision"]:
                            connection.execute(
                                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                                (review_key, encode(value)),
                            )
        return {"items": items[:limit], "counts": counts, "sample_review_enabled": policy.sample_review_enabled,
                "next_cursor": items[limit - 1]["handle"] if len(items) > limit else None,
                "context_key": context.key, "runtime": {**self.app.expression_style.status(context),
                    "eligible_samples": min(eligible_count, policy.sample_limit)}}

    @outcome
    def command(self, *, operator, context, handle, action, view_token, operation_key):
        if action not in ("approve", "reject") or type(handle) is not str or not handle.startswith("input:") or len(handle) > 512:
            raise TaskError("expression_command_invalid", "select an original sample and decision")
        self.styles.management._validate_operation_key(operation_key)
        at = self.styles.management.ledger.now()
        # Authorize and verify the single handle under read_snapshot BEFORE taking a write lock!
        verified_sample = None
        with self.runtime.read_snapshot():
            self.styles._authorize(operator, context, at)
            if action == "approve":
                policy = read_settings(self.runtime, context)
                verified_sample = self._verify_single_sample(context, handle, at, policy)
        with self.runtime.transaction() as connection:
            _, revision = self.styles._authorize(operator, context, at)
            value = self.samples.reviews.read(context, handle, connection=connection)
            if value is None:
                raise TaskError("expression_sample_unavailable", "refresh the sample list")
            decision_key = digest([operator.subject, context.key, operation_key, handle, action])
            state = "approved" if action == "approve" else "rejected"
            if value["decision_key"] == decision_key and value["state"] == state:
                return {
                    "handle": handle,
                    "state": state,
                    "previous_state": state,
                    "replayed": True,
                    "view_token": self._token(operator, context, value, revision),
                }
            if view_token != self._token(operator, context, value, revision):
                raise TaskError("expression_view_stale", "refresh this sample before deciding")
            if action == "approve":
                if verified_sample is None or (verified_sample.content_hash or digest(verified_sample.text)) != value["content_hash"]:
                    raise TaskError("expression_sample_changed", "original sample changed or is no longer authorized")
            previous_state = value["state"]
            updated_value = {
                **value,
                "state": state,
                "revision": value["revision"] + 1,
                "decided_at": stamp(at),
                "decided_by": operator.subject.subject_id,
                "decision_key": decision_key,
            }
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (self.samples.reviews.key(context, handle), encode(updated_value)),
            )
            next_token = self._token(operator, context, updated_value, revision)
        self.app.notify()
        return {
            "handle": handle,
            "state": state,
            "previous_state": previous_state,
            "replayed": False,
            "view_token": next_token,
            "actions": ["reject"] if state == "approved" else ["approve"],
            "eligible": state == "approved",
        }

    @outcome
    def batch_command(self, *, operator, context, items, operation_key):
        """Approve or reject up to 64 writing samples atomically in one transaction."""
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_SAMPLE_BATCH:
            raise TaskError("expression_command_invalid", "select between 1 and 64 samples")
        self.styles.management._validate_operation_key(operation_key)
        normalized = []
        seen_handles = set()
        for entry in items:
            if not isinstance(entry, dict):
                raise TaskError("expression_command_invalid", "invalid sample batch item")
            handle = entry.get("handle")
            action = entry.get("action")
            view_token = entry.get("view_token")
            if (action not in ("approve", "reject") or type(handle) is not str
                    or not handle.startswith("input:") or len(handle) > 512
                    or type(view_token) is not str or not view_token or handle in seen_handles):
                raise TaskError("expression_command_invalid", "invalid sample batch item")
            seen_handles.add(handle)
            normalized.append((handle, action, view_token))

        at = self.styles.management.ledger.now()
        approve_handles = [handle for handle, action, _ in normalized if action == "approve"]
        verified_map = {}
        with self.runtime.read_snapshot():
            self.styles._authorize(operator, context, at)
            if approve_handles:
                policy = read_settings(self.runtime, context)
                batch_verifier = getattr(self.samples, "verify_input_handles", None)
                point_verifier = getattr(self.samples, "verify_input_handle", None)
                if callable(batch_verifier):
                    verified_map.update(batch_verifier(
                        context,
                        approve_handles,
                        at,
                        window_hours=policy.window_hours,
                        sample_chars=policy.sample_chars,
                        member_ids=policy.selected_members if context.scope.kind is ScopeKind.GROUP else None,
                        top_level_text_only=policy.top_level_text_only,
                    ))
                elif callable(point_verifier):
                    for handle in approve_handles:
                        verified_map[handle] = self._verify_single_sample(context, handle, at, policy)
                else:
                    # Single scan fallback when sample provider does not expose O(1) point verification.
                    _, collected = self._collect(context, at)
                    by_handle = {sample.handle: sample for sample in collected.samples}
                    for handle in approve_handles:
                        verified_map[handle] = by_handle.get(handle)

        results = []
        counts_delta = {"pending": 0, "approved": 0, "rejected": 0}
        changed_any = False
        with self.runtime.transaction() as connection:
            _, revision = self.styles._authorize(operator, context, at)
            for idx, (handle, action, view_token) in enumerate(normalized):
                value = self.samples.reviews.read(context, handle, connection=connection)
                if value is None:
                    results.append({"handle": handle, "ok": False, "code": "expression_sample_unavailable"})
                    continue
                item_op_key = f"{operation_key}:{idx}"
                decision_key = digest([operator.subject, context.key, item_op_key, handle, action])
                state = "approved" if action == "approve" else "rejected"
                if value["decision_key"] == decision_key and value["state"] == state:
                    results.append({
                        "handle": handle, "ok": True, "state": state, "previous_state": state,
                        "replayed": True, "view_token": self._token(operator, context, value, revision),
                    })
                    continue
                if view_token != self._token(operator, context, value, revision):
                    results.append({"handle": handle, "ok": False, "code": "expression_view_stale"})
                    continue
                if action == "approve":
                    sample = verified_map.get(handle)
                    if sample is None or (sample.content_hash or digest(sample.text)) != value["content_hash"]:
                        results.append({"handle": handle, "ok": False, "code": "expression_sample_changed"})
                        continue
                previous_state = value["state"]
                updated_value = {
                    **value,
                    "state": state,
                    "revision": value["revision"] + 1,
                    "decided_at": stamp(at),
                    "decided_by": operator.subject.subject_id,
                    "decision_key": decision_key,
                }
                connection.execute(
                    """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (self.samples.reviews.key(context, handle), encode(updated_value)),
                )
                if previous_state != state:
                    counts_delta[previous_state] = counts_delta.get(previous_state, 0) - 1
                    counts_delta[state] = counts_delta.get(state, 0) + 1
                changed_any = True
                results.append({
                    "handle": handle,
                    "ok": True,
                    "state": state,
                    "previous_state": previous_state,
                    "replayed": False,
                    "view_token": self._token(operator, context, updated_value, revision),
                    "actions": ["reject"] if state == "approved" else ["approve"],
                    "eligible": state == "approved",
                })
        if changed_any:
            self.app.notify()
        succeeded = sum(1 for item in results if item.get("ok"))
        return {
            "results": results,
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "counts_delta": counts_delta,
        }

    def _resolve_learn_instruction(self, *, operator, context):
        at = self.styles.management.ledger.now()
        with self.runtime.read_snapshot():
            self.styles._authorize(operator, context, at)
            bound = self.app.state_maintenance.bindings.get(context.key)
            if bound is not None:
                return bound[1]
            row = self.runtime.read_one("""SELECT role_instruction FROM conversation_batches
                WHERE origin_key = ? ORDER BY rowid DESC LIMIT 1""", (context.key,))
            from companion_v2.conversation.native_turns import latest
            row = latest(self.runtime, context.key) or row
            if row is None:
                raise TaskError("expression_sample_unavailable", "this window has no original conversation")
            return row["role_instruction"]

    @outcome
    def prepare_learn(self, *, operator, context):
        """Authorize and prepare manual learning off-loop without creating asyncio tasks."""
        instruction = self._resolve_learn_instruction(operator=operator, context=context)
        immediate, pending = self.app.expression_style.prepare_start(context, instruction)
        return {"result": immediate, "launch": pending}

    @outcome
    def learn(self, *, operator, context):
        instruction = self._resolve_learn_instruction(operator=operator, context=context)
        return self.app.expression_style.start(context, instruction)
