"""Unit tests for PR-PC-23: dead index cleanup, conversation_contexts/execution_tasks indexes, and diagnostics query guard."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401
from companion_v2.conversation import native_reply_diagnostics
from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.execution.models import TaskContext, digest, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.model_gateway.core_observations import _ensure_schema as ensure_core_schema, record_observation
from companion_v2.storage.native_dedup import DEAD_NATIVE_INDEX_NAMES, dedup_native_storage, store_context_json
from companion_v2.storage.runtime import StorageRuntime


NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def _make_context(index: int = 1, kind: ScopeKind = ScopeKind.PRIVATE, inst: str = "pc23-inst") -> TaskContext:
    scope = ScopeRef(
        inst, "onebot", kind, f"native-{index}",
        "bot-a", "login-a", f"conv-{index}", f"sess-{index}",
    )
    principal = AuthenticatedHostPrincipal(inst, "host-a", "onebot", f"user-{index}", "bot-a", "login-a")
    actor = ResolvedIdentity(principal, SubjectRef(inst, SubjectKind.HUMAN, f"human-{index}"), f"b-{index}", 1, 1)
    role = SubjectRef(inst, SubjectKind.BOT, f"role-{index}")
    return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (actor.subject,)))


def _explain(runtime: StorageRuntime, sql: str, params: tuple = ()) -> str:
    rows = runtime.read_all("EXPLAIN QUERY PLAN " + sql, params)
    return "\n".join(str(row["detail"]) for row in rows)


class Pc23DbIndexesTests(unittest.TestCase):
    def test_dead_json_extract_and_redundant_indexes_dropped_idempotently_on_reopen(self):
        with TemporaryDirectory(prefix="pc23-drop-dead-") as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="pc23-inst")
            try:
                NativeConversationTurns(runtime)
                ensure_core_schema(runtime)
                # Simulate an upgraded legacy DB that still carries all 7 dead json_extract indexes
                # plus the unused duplicate conversation_native_turn_context_idx.
                with runtime.transaction() as conn:
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_input_role_idx "
                        "ON conversation_native_observations(json_extract(context_json, '$.role_binding'), observed_at DESC, observation_id)"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_observations_private_participant_idx "
                        "ON conversation_native_observations(json_extract(context_json, '$.role_binding.role.subject_id'))"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_obs_role_input_recent_idx "
                        "ON conversation_native_observations(json_extract(context_json, '$.role_binding.role.subject_id'), observed_at)"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_scope_idx "
                        "ON conversation_native_turns(json_extract(context_json, '$.audience.scope.installation_id'), observed_at DESC)"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_turns_scope_family_idx "
                        "ON conversation_native_turns(json_extract(context_json, '$.role_binding.scope.installation_id'))"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_turns_private_participant_idx "
                        "ON conversation_native_turns(json_extract(context_json, '$.role_binding.role.subject_id'))"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS idx_core_reply_scope_lookup "
                        "ON astrbot_core_reply_observations(role_key, scope_kind, json_extract(context_json, '$.role_binding.scope.native_scope_id'))"
                    )
                    conn.execute(
                        "CREATE INDEX IF NOT EXISTS conversation_native_turn_context_idx "
                        "ON conversation_native_turns(context_key, observed_at DESC, turn_id)"
                    )
                # Confirm all 8 exist before reopen.
                before = {
                    row["name"]
                    for row in runtime.read_all("SELECT name FROM sqlite_master WHERE type = 'index'", ())
                }
                self.assertTrue(set(DEAD_NATIVE_INDEX_NAMES).issubset(before))
            finally:
                runtime.close()

            # Reopening runs idempotent migrations and drops all 8 dead/redundant indexes.
            reopened = StorageRuntime.open(data_root=root, installation_id="pc23-inst")
            try:
                after = {
                    row["name"]
                    for row in reopened.read_all("SELECT name FROM sqlite_master WHERE type = 'index'", ())
                }
                self.assertEqual(set(DEAD_NATIVE_INDEX_NAMES) & after, set())
                # Active indexes must remain untouched.
                self.assertIn("conversation_native_turn_context_recent_idx", after)
                self.assertIn("conversation_batches_role_recent_idx", after)
                self.assertIn("conversation_batches_scope_family_idx", after)
                self.assertIn("idx_conversation_contexts_role_scope", after)
                self.assertIn("idx_conversation_contexts_audience_scope", after)
                self.assertIn("idx_conversation_contexts_role_bot_inst", after)
                self.assertIn("idx_execution_tasks_kind_state_created", after)

                # Running dedup_native_storage a second time is completely idempotent (0 dropped).
                stats = dedup_native_storage(reopened)
                self.assertEqual(stats["dead_indexes_dropped"], 0)
            finally:
                reopened.close()

    def test_conversation_contexts_and_execution_tasks_queries_avoid_table_scans(self):
        with TemporaryDirectory(prefix="pc23-eqp-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc23-inst"
        ) as runtime:
            NativeConversationTurns(runtime)
            ctx = _make_context(1)
            with runtime.transaction() as conn:
                store_context_json(
                    conn,
                    encode(ctx),
                    context_key=ctx.key,
                    scope_kind=ctx.scope.kind.value,
                    role_binding_key=encode(ctx.role_binding),
                    created_at=stamp(NOW),
                )

            plan_role_scope = _explain(
                runtime,
                "SELECT context_hash FROM conversation_contexts "
                "WHERE json_extract(context_json, '$.role_binding.scope.native_scope_id') = ? "
                "AND json_extract(context_json, '$.role_binding.scope.session_id') = ? "
                "AND json_extract(context_json, '$.role_binding.scope.conversation_id') = ?",
                (ctx.scope.native_scope_id, ctx.scope.session_id, ctx.scope.conversation_id),
            )
            self.assertIn("COVERING INDEX idx_conversation_contexts_role_scope", plan_role_scope)
            self.assertNotIn("SCAN conversation_contexts", plan_role_scope)

            plan_audience = _explain(
                runtime,
                "SELECT context_hash FROM conversation_contexts "
                "WHERE json_extract(context_json, '$.audience.scope.installation_id') = ? "
                "AND json_extract(context_json, '$.audience.scope.platform') = ? "
                "AND json_extract(context_json, '$.audience.scope.kind') = ? "
                "AND json_extract(context_json, '$.audience.scope.native_scope_id') = ? "
                "AND json_extract(context_json, '$.audience.scope.bot_id') = ? "
                "AND json_extract(context_json, '$.audience.scope.account_id') = ? "
                "AND json_extract(context_json, '$.audience.scope.session_id') = ?",
                (
                    ctx.scope.installation_id,
                    ctx.scope.platform,
                    ctx.scope.kind.value,
                    ctx.scope.native_scope_id,
                    ctx.scope.bot_id,
                    ctx.scope.account_id,
                    ctx.scope.session_id,
                ),
            )
            self.assertIn("COVERING INDEX idx_conversation_contexts_audience_scope", plan_audience)
            self.assertNotIn("SCAN conversation_contexts", plan_audience)

            plan_role_bot = _explain(
                runtime,
                "SELECT context_hash FROM conversation_contexts "
                "WHERE json_extract(context_json, '$.role_binding.role.subject_id') = ? "
                "AND json_extract(context_json, '$.role_binding.scope.bot_id') = ? "
                "AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?",
                (ctx.role_binding.role.subject_id, ctx.scope.bot_id, ctx.scope.installation_id),
            )
            self.assertIn("COVERING INDEX idx_conversation_contexts_role_bot_inst", plan_role_bot)
            self.assertNotIn("SCAN conversation_contexts", plan_role_bot)

            plan_exec = _explain(
                runtime,
                "SELECT * FROM execution_tasks "
                "WHERE kind = 'image.generate' AND state = 'succeeded' "
                "AND json_extract(record_json, '$.spec.context.role_binding.role.subject_id') = ? "
                "ORDER BY created_at DESC, task_id DESC LIMIT 128",
                ("role-1",),
            )
            self.assertIn("SEARCH execution_tasks USING INDEX idx_execution_tasks_kind_state_created", plan_exec)
            self.assertNotIn("SCAN execution_tasks", plan_exec)
            self.assertNotIn("TEMP B-TREE", plan_exec)

    def test_native_reply_diagnostics_skips_legacy_json_extract_query_when_fully_deduplicated(self):
        with TemporaryDirectory(prefix="pc23-diag-") as tmp, StorageRuntime.open(
            data_root=Path(tmp), installation_id="pc23-inst"
        ) as runtime:
            ctx = _make_context(1)
            record = {
                "version": 1,
                "turn_id": "turn-dedup-1",
                "revision": 1,
                "received_at": stamp(NOW),
                "observed_at": stamp(NOW),
                "generation_state": "completed",
                "delivery": {"state": "returned", "returned": 1},
                "requests": [],
                "materials": [],
                "offered_tools": [],
                "tools": [],
            }
            record_observation(runtime, ctx, record)

            executed_sql: list[str] = []
            orig_read_all = runtime.read_all

            def spy_read_all(stmt, params=()):
                executed_sql.append(stmt)
                return orig_read_all(stmt, params)

            with patch.object(runtime, "read_all", side_effect=spy_read_all):
                rows = native_reply_diagnostics.recent(runtime, ctx.scope, ctx.role_binding.role, limit=5)

            self.assertEqual([item["batch_id"] for item in rows], ["turn-dedup-1"])
            # Must NOT execute the legacy json_extract query on astrbot_core_reply_observations!
            legacy_queries = [
                sql
                for sql in executed_sql
                if "FROM astrbot_core_reply_observations" in sql and "json_extract(context_json" in sql
            ]
            self.assertEqual(legacy_queries, [])

            # Now insert a legacy unhashed row directly and verify the fallback still finds both!
            rk = digest([ctx.scope.installation_id, ctx.scope.platform, ctx.scope.bot_id, ctx.scope.account_id, ctx.role_binding.role])
            legacy_record = {**record, "turn_id": "turn-legacy-2", "received_at": "2026-11-20T12:05:00+00:00"}
            with runtime.transaction() as conn:
                conn.execute(
                    """INSERT INTO astrbot_core_reply_observations
                       (turn_id, revision, role_key, context_key, scope_kind, context_json, received_at, observed_at, record_json, context_hash)
                       VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, '')""",
                    (
                        "turn-legacy-2",
                        rk,
                        ctx.key,
                        ctx.scope.kind.value,
                        encode(ctx),
                        legacy_record["received_at"],
                        legacy_record["received_at"],
                        encode(legacy_record),
                    ),
                )
            rows_mixed = native_reply_diagnostics.recent(runtime, ctx.scope, ctx.role_binding.role, limit=5)
            self.assertEqual([item["batch_id"] for item in rows_mixed], ["turn-legacy-2", "turn-dedup-1"])


if __name__ == "__main__":
    unittest.main()
