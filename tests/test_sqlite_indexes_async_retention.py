"""Tests for SQLite composite/partial indexes, async threadpool offload, and observation slimming."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest

from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.conversation.native_tool_results import PREFIX, PREFIX_END
from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.model_gateway.core_observations import slim_observation_record
from companion_v2.storage.core_reply_telemetry_schema import (
    TABLE as CORE_OBS_TABLE,
    ensure_core_reply_telemetry_schema,
)
from companion_v2.storage.native_dedup import has_unhashed_context_rows
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.telemetry_archive import slim_live_core_observations


def _explain(db_path: Path, sql: str, params=()) -> str:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
        return " | ".join(str(tuple(r)) for r in rows)
    finally:
        conn.close()


class SqliteIndexQueryPlanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="sqlite-idx-")
        self.addCleanup(self._tmp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self._tmp.name) / "v2", installation_id="inst-1")
        self.addCleanup(self.runtime.close)
        NativeConversationTurns(self.runtime)
        ensure_core_reply_telemetry_schema(self.runtime)

    def test_latest_assistant_reply_at_uses_covering_partial_index_without_temp_btree(self):
        plan = _explain(
            self.runtime.database_path,
            """SELECT effective_at FROM conversation_native_observations
               WHERE context_key = ? AND kind = 'assistant'
                 AND delivery_state = 'send_returned' AND effective_at <= ?
               ORDER BY effective_at DESC, rowid DESC LIMIT 1""",
            ("ctx-1", "2026-12-01T12:00:00Z"),
        )
        self.assertIn("idx_native_obs_ctx_kind_effective", plan)
        self.assertNotIn("USE TEMP B-TREE", plan)

    def test_core_reply_empty_context_hash_probe_uses_sparse_partial_index(self):
        plan = _explain(
            self.runtime.database_path,
            f"SELECT 1 FROM {CORE_OBS_TABLE} WHERE COALESCE(context_hash, '') = '' LIMIT 1",
        )
        self.assertIn("idx_core_reply_empty_ctxhash", plan)
        self.assertFalse(has_unhashed_context_rows(self.runtime, CORE_OBS_TABLE))

    def test_operations_owner_created_query_uses_composite_index(self):
        plan = _explain(
            self.runtime.database_path,
            "SELECT * FROM operations WHERE owner = ? ORDER BY created_at DESC LIMIT 40",
            ("configuration",),
        )
        self.assertIn("idx_operations_owner_created", plan)
        self.assertNotIn("USE TEMP B-TREE", plan)

    def test_runtime_metadata_album_join_uses_partial_expression_index(self):
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                (PREFIX + "legacy", "legacy non-JSON metadata"),
            )
        plan = _explain(
            self.runtime.database_path,
            f"""SELECT json_extract(m.value, '$.invocation_id')
                FROM runtime_metadata m
                JOIN execution_tasks t ON t.task_id = json_extract(m.value, '$.task_id')
                WHERE m.key >= '{PREFIX}' AND m.key < '{PREFIX_END}' AND json_valid(m.value)
                  AND json_extract(m.value, '$.action') IN ('image.generate','image.edit','image.mask_edit')
                  AND json_extract(m.value, '$.origin_key') IN ('orig-1')
                  AND json_extract(m.value, '$.state') = 'succeeded'""",
        )
        self.assertIn("idx_runtime_metadata_core_tool_task", plan)

    def test_private_workload_uses_native_and_activity_indexes_on_fresh_store(self):
        hashed = _explain(
            self.runtime.database_path,
            """SELECT COUNT(*) FROM conversation_native_observations
               WHERE kind = 'input' AND context_hash IN (?, ?)
                 AND observed_at BETWEEN ? AND ? AND delivery_state = 'input_observed'""",
            ("hash-a", "hash-b", "2026-12-01", "2026-12-02"),
        )
        self.assertIn("USING COVERING INDEX idx_native_obs_kind_hash_obs_delivery", hashed)

        inline = _explain(
            self.runtime.database_path,
            """SELECT COUNT(*) FROM conversation_native_observations
               WHERE kind = 'input' AND context_hash = ''
                 AND observed_at BETWEEN ? AND ? AND delivery_state = 'input_observed'
                 AND (scope_kind = 'private' OR (scope_kind = ''
                      AND json_extract(context_json, '$.role_binding.scope.kind') = 'private'))
                 AND json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key
                      ELSE json_extract(context_json, '$.role_binding') END, '$.scope.installation_id') = ?
                 AND json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key
                      ELSE json_extract(context_json, '$.role_binding') END, '$.scope.bot_id') = ?
                 AND json_extract(CASE WHEN role_binding_key <> '' THEN role_binding_key
                      ELSE json_extract(context_json, '$.role_binding') END, '$.role.subject_id') = ?""",
            ("2026-12-01", "2026-12-02", "inst-1", "bot-a", "role-a"),
        )
        self.assertIn("idx_native_obs_legacy_unhashed_input", inline)

        activity = _explain(
            self.runtime.database_path,
            """SELECT record_json FROM role_activities
               WHERE owner_key = ? AND json_extract(record_json, '$.scope.kind') = 'private'
                 AND json_extract(record_json, '$.work.kind') = ?
               ORDER BY updated_at DESC, activity_id DESC LIMIT 20""",
            ("owner-a", "sleep"),
        )
        self.assertIn("idx_role_activities_owner_private_kind_updated", activity)
        self.assertNotIn("USE TEMP B-TREE", activity)

    def test_model_accounting_journals_and_expired_telemetry_seek_indexes(self):
        accounting = _explain(
            self.runtime.database_path,
            """WITH matched AS (
                 SELECT call_id FROM model_call_accounts WHERE account_key IN (?)
                 UNION SELECT c.call_id FROM execution_tasks t JOIN model_calls c ON c.task_id = t.task_id
                 WHERE t.kind = ? AND t.origin_key = ?
               ) SELECT call_id FROM matched""",
            ("account-a", "conversation.reply", "origin-a"),
        )
        self.assertIn("USING COVERING INDEX idx_model_call_accounts_account_call", accounting)
        self.assertIn("USING COVERING INDEX idx_model_calls_task_call", accounting)

        journals = _explain(
            self.runtime.database_path,
            """SELECT * FROM role_journals WHERE owner_key = ? AND state = 'active'
                 AND local_date <= ? ORDER BY local_date DESC, kind LIMIT 7""",
            ("owner-a", "2026-12-02"),
        )
        self.assertIn("idx_role_journals_owner_active_local_date", journals)
        self.assertNotIn("USE TEMP B-TREE", journals)

        telemetry = _explain(
            self.runtime.database_path,
            f"""SELECT rowid, record_json FROM {CORE_OBS_TABLE} WHERE received_at < ?
                ORDER BY received_at ASC, rowid ASC LIMIT 100""",
            ("2026-12-02",),
        )
        self.assertIn("idx_core_reply_obs_received_at", telemetry)
        self.assertNotIn("USE TEMP B-TREE", telemetry)


class AsyncOffloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_storage_runtime_async_readers_run_off_event_loop_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-async")
            try:
                loop_tid = threading.get_ident()
                row = await runtime.read_one_async("SELECT 1 AS v", ())
                self.assertEqual(row["v"], 1)
                rows = await runtime.read_all_async("SELECT 1 AS v UNION ALL SELECT 2 AS v", ())
                self.assertEqual([r["v"] for r in rows], [1, 2])
                worker_tid = await runtime.run_read_async(threading.get_ident)
                self.assertNotEqual(worker_tid, loop_tid)
            finally:
                runtime.close()

    async def test_qzone_draft_plan_offloads_material_reads_off_event_loop(self):
        loop_tid = threading.get_ident()
        observed_tids = []

        class FakeProvider:
            async def text_chat(self, **_kwargs):
                return NS(completion_text="今日练琴结束")

        controller = NS(
            context=NS(get_provider_by_id=lambda _pid: FakeProvider()),
        )
        pub = QzoneLifePublisher(controller)
        pub._provider_id = lambda _c, _s: "p-1"
        pub._profile = lambda _s, _c: (observed_tids.append(threading.get_ident()) or {"name": "角色A"})
        pub._recent_diaries = lambda *_a, **_kw: ()
        pub._recent_activities = lambda *_a, **_kw: ()
        pub._recent_schedules = lambda *_a, **_kw: ()
        pub._album_candidates = lambda *_a, **_kw: (observed_tids.append(threading.get_ident()) or ())

        app = NS(qzone_life_images=None)
        session = NS(application=app)
        plan = await pub._draft_plan(
            session,
            app,
            NS(),
            {"life_publish_style_prompt": ""},
            datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(plan.text, "今日练琴结束")
        self.assertEqual(len(observed_tids), 2)
        for tid in observed_tids:
            self.assertNotEqual(tid, loop_tid)


class CoreReplyObservationSlimmingTests(unittest.TestCase):
    def test_slim_live_core_observations_strips_context_hashes_and_preserves_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-slim")
            try:
                ensure_core_reply_telemetry_schema(runtime)
                bloated_hashes = [f"{i:064x}" for i in range(200)]
                record = {
                    "version": 1,
                    "revision": 2,
                    "turn_id": "turn-bloat-1",
                    "received_at": "2026-12-01T10:00:00+00:00",
                    "observed_at": "2026-12-01T10:00:05+00:00",
                    "request_hook_signature": {
                        "context_hashes": bloated_hashes,
                        "context_sequence_hash": "seq-123",
                        "context_material_count": 200,
                    },
                    "requests": [
                        {
                            "position": 0,
                            "provider": "p-main",
                            "usage": {"input_tokens": 12000, "cached_input_tokens": 9000, "output_tokens": 300},
                            "signature": {
                                "context_hashes": bloated_hashes,
                                "context_sequence_hash": "seq-123",
                            },
                        }
                    ],
                }
                slim_direct = slim_observation_record(record)
                self.assertEqual(slim_direct["request_hook_signature"]["context_hashes"], [])
                self.assertEqual(slim_direct["requests"][0]["signature"]["context_hashes"], [])
                self.assertEqual(slim_direct["requests"][0]["usage"]["cached_input_tokens"], 9000)

                raw_json = json.dumps(record)
                self.assertGreater(len(raw_json), 20000)
                with runtime.transaction() as conn:
                    conn.execute(
                        f"""INSERT INTO {CORE_OBS_TABLE}
                            (turn_id, revision, role_key, context_key, scope_kind, context_json,
                             received_at, observed_at, record_json, context_hash)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            "turn-bloat-1",
                            2,
                            "rk-1",
                            "ck-1",
                            "private",
                            "{}",
                            "2026-12-01T10:00:00+00:00",
                            "2026-12-01T10:00:05+00:00",
                            raw_json,
                            "h" * 64,
                        ),
                    )

                stats = slim_live_core_observations(runtime, min_bytes=4096)
                self.assertEqual(stats["rows_slimmed"], 1)
                self.assertGreater(stats["bytes_reclaimed"], 20000)

                stored = runtime.read_one(
                    f"SELECT record_json FROM {CORE_OBS_TABLE} WHERE turn_id = ?",
                    ("turn-bloat-1",),
                )
                parsed = json.loads(stored["record_json"])
                self.assertEqual(parsed["request_hook_signature"]["context_hashes"], [])
                self.assertEqual(parsed["requests"][0]["signature"]["context_hashes"], [])
                self.assertEqual(parsed["requests"][0]["usage"]["cached_input_tokens"], 9000)
                self.assertEqual(parsed["requests"][0]["usage"]["input_tokens"], 12000)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
