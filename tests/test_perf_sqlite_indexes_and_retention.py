"""Regression tests for dual-DB read caching and bounded live telemetry observation archive caps."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_v2.storage.core_reply_telemetry_schema import (
    ROLLUPS_TABLE,
    TABLE as CORE_OBS_TABLE,
    ensure_core_reply_telemetry_schema,
)
from companion_v2.storage.hot_indexes import ensure_archive_and_native_indexes
from companion_v2.storage.read_cache import CONFIGURATION_STORE_TABLES, cached_dual_read
from companion_v2.storage.runtime import StorageRuntime
from companion_v2.storage.telemetry_archive import (
    DEFAULT_LIVE_DETAIL_TRIM_DAYS,
    DEFAULT_MAX_LIVE_CORE_BYTES,
    DEFAULT_MAX_LIVE_CORE_ROWS,
    DEFAULT_MIN_HOT_CORE_HOURS,
    TelemetryArchiveStore,
    archive_cold_telemetry,
)


def _insert_core_observation(conn, *, turn_id: str, ts: str, pad_bytes: int = 2048, input_tokens: int = 1000) -> None:
    record = {
        "version": 1,
        "received_at": ts,
        "provider": "p1",
        "model": "m1",
        "input_tokens": input_tokens,
        "output_tokens": 200,
        "payload_pad": "x" * pad_bytes,
    }
    conn.execute(
        f"""INSERT INTO {CORE_OBS_TABLE}
            (turn_id, revision, role_key, context_key, scope_kind,
             context_json, received_at, observed_at, record_json)
            VALUES (?, 1, 'role-1', 'ctx-1', 'private', '{{}}', ?, ?, ?)""",
        (turn_id, ts, ts, json.dumps(record)),
    )


class SqliteCacheAndArchiveRetentionTests(unittest.TestCase):
    def test_cached_dual_read_invalidates_on_main_or_config_write(self):
        with TemporaryDirectory(prefix="pc-perf-dual-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-dual")
            cfg_store = runtime.configuration_store
            try:
                with runtime.transaction() as conn:
                    conn.execute("CREATE TABLE IF NOT EXISTS demo_main (id TEXT PRIMARY KEY, val TEXT)")
                    conn.execute("INSERT INTO demo_main VALUES ('k1', 'v1')")
                with cfg_store.transaction() as conn:
                    conn.execute(
                        """INSERT INTO configuration_targets
                           (target_key, target_json, revision, updated_at)
                           VALUES ('t1', '{}', 1, '2026-12-10T00:00:00+00:00')"""
                    )
                    conn.execute(
                        """INSERT INTO configuration_values
                           (target_key, field_id, value_json, revision)
                           VALUES ('t1', 'c1', '"a"', 1)"""
                    )

                calls = 0

                def loader():
                    nonlocal calls
                    calls += 1
                    m = runtime.read_one("SELECT val FROM demo_main WHERE id = 'k1'", ())["val"]
                    c = cfg_store.read_one(
                        "SELECT value_json FROM configuration_values WHERE target_key = 't1' AND field_id = 'c1'",
                        (),
                    )["value_json"]
                    return f"{m}:{c}"

                self.assertEqual(cached_dual_read(runtime, "k", frozenset({"demo_main"}), loader), 'v1:"a"')
                self.assertEqual(cached_dual_read(runtime, "k", frozenset({"demo_main"}), loader), 'v1:"a"')
                self.assertEqual(calls, 1)

                with cfg_store.transaction() as conn:
                    conn.execute(
                        "UPDATE configuration_values SET value_json = '\"b\"', revision = 2 WHERE target_key = 't1' AND field_id = 'c1'"
                    )
                self.assertEqual(cached_dual_read(runtime, "k", frozenset({"demo_main"}), loader), 'v1:"b"')
                self.assertEqual(calls, 2)

                with runtime.transaction() as conn:
                    conn.execute("UPDATE demo_main SET val = 'v2' WHERE id = 'k1'")
                self.assertEqual(
                    cached_dual_read(runtime, "k", frozenset({"demo_main"}), loader, config_tables=CONFIGURATION_STORE_TABLES),
                    'v2:"b"',
                )
                self.assertEqual(calls, 3)
            finally:
                runtime.close()

    def test_core_reply_observations_high_water_cap_archives_excess_rows_preserves_rollups_and_idempotency(self):
        self.assertEqual(DEFAULT_LIVE_DETAIL_TRIM_DAYS, 1)
        self.assertEqual(DEFAULT_MAX_LIVE_CORE_ROWS, 2500)
        self.assertEqual(DEFAULT_MAX_LIVE_CORE_BYTES, 32 * 1024 * 1024)
        self.assertEqual(DEFAULT_MIN_HOT_CORE_HOURS, 24)

        with TemporaryDirectory(prefix="pc-perf-cap-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-cap")
            try:
                ensure_core_reply_telemetry_schema(runtime)
                now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
                with runtime.transaction() as conn:
                    for idx in range(12):
                        # 8 rows are 2 days old (eligible for cap archiving), 4 rows are 2 hours old (hot protected)
                        age = timedelta(days=2, minutes=idx) if idx < 8 else timedelta(hours=2, minutes=idx)
                        _insert_core_observation(conn, turn_id=f"turn-{idx}", ts=(now - age).isoformat())

                stats = archive_cold_telemetry(
                    runtime,
                    ttl_days=14,
                    now=now,
                    max_live_core_rows=5,
                    max_live_core_bytes=10 * 1024 * 1024,
                    min_hot_core_hours=24,
                )
                self.assertEqual(stats["core_rows_cap_archived"], 7)
                remaining = runtime.read_one(f"SELECT COUNT(*) AS n FROM {CORE_OBS_TABLE}", ())["n"]
                self.assertEqual(remaining, 5)

                # Archived rows exist in sidecar archive DB and daily rollups record exact count
                archive_store = TelemetryArchiveStore(runtime.data_root)
                self.assertEqual(len(archive_store.list_core_observations("role-1", limit=100)), 7)
                rollup = runtime.read_one(
                    f"SELECT archived_row_count, source_row_count FROM {ROLLUPS_TABLE} WHERE role_key = 'role-1'",
                    (),
                )
                self.assertIsNotNone(rollup)
                self.assertEqual(int(rollup["archived_row_count"]), 7)

                # Re-running archive_cold_telemetry is idempotent (0 new rows, no rollup double-count)
                stats_again = archive_cold_telemetry(
                    runtime,
                    ttl_days=14,
                    now=now,
                    max_live_core_rows=5,
                    max_live_core_bytes=10 * 1024 * 1024,
                    min_hot_core_hours=24,
                )
                self.assertEqual(stats_again["core_rows_cap_archived"], 0)
                self.assertEqual(stats_again["core_rows_archived"], 0)
                rollup_again = runtime.read_one(
                    f"SELECT archived_row_count FROM {ROLLUPS_TABLE} WHERE role_key = 'role-1'",
                    (),
                )
                self.assertEqual(int(rollup_again["archived_row_count"]), 7)
            finally:
                runtime.close()

    def test_archive_hot_guard_protects_recent_rows_and_byte_cap_prunes_cold_blobs(self):
        with TemporaryDirectory(prefix="pc-perf-hot-byte-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-hb")
            try:
                ensure_core_reply_telemetry_schema(runtime)
                now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
                with runtime.transaction() as conn:
                    # 4 hot rows (within min_hot_core_hours=24) + 3 large cold rows (2 days old)
                    for idx in range(4):
                        _insert_core_observation(
                            conn,
                            turn_id=f"hot-{idx}",
                            ts=(now - timedelta(hours=1, minutes=idx)).isoformat(),
                            pad_bytes=512,
                        )
                    for idx in range(3):
                        _insert_core_observation(
                            conn,
                            turn_id=f"cold-{idx}",
                            ts=(now - timedelta(days=2, minutes=idx)).isoformat(),
                            pad_bytes=4096,
                        )

                # Row cap is huge (100), byte cap is tight (6000 B): ONLY cold blobs outside 24h hot guard archive!
                stats = archive_cold_telemetry(
                    runtime,
                    ttl_days=14,
                    now=now,
                    max_live_core_rows=100,
                    max_live_core_bytes=6000,
                    min_hot_core_hours=24,
                )
                self.assertEqual(stats["core_rows_cap_archived"], 3)
                remaining_ids = [
                    r["turn_id"]
                    for r in runtime.read_all(f"SELECT turn_id FROM {CORE_OBS_TABLE} ORDER BY turn_id", ())
                ]
                self.assertEqual(remaining_ids, ["hot-0", "hot-1", "hot-2", "hot-3"])

                # Even with max_live_core_rows=1, all 4 hot rows inside 24h remain strictly untouched!
                stats_hot = archive_cold_telemetry(
                    runtime,
                    ttl_days=14,
                    now=now,
                    max_live_core_rows=1,
                    max_live_core_bytes=1024,
                    min_hot_core_hours=24,
                )
                self.assertEqual(stats_hot["core_rows_cap_archived"], 0)
                self.assertEqual(
                    runtime.read_one(f"SELECT COUNT(*) AS n FROM {CORE_OBS_TABLE}", ())["n"],
                    4,
                )
            finally:
                runtime.close()

    def test_covering_and_expression_hot_indexes_eliminate_table_scans(self):
        with TemporaryDirectory(prefix="pc-perf-hot-idx-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "v2", installation_id="inst-idx")
            try:
                ensure_core_reply_telemetry_schema(runtime)
                with runtime.transaction() as conn:
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS conversation_batches (
                            batch_id TEXT PRIMARY KEY,
                            context_json TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        )"""
                    )
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS execution_tasks (
                            task_id TEXT PRIMARY KEY,
                            kind TEXT NOT NULL,
                            origin_key TEXT NOT NULL
                        )"""
                    )
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS source_dependencies (
                            dependent_id TEXT NOT NULL,
                            dependent_lineage TEXT NOT NULL,
                            dependent_revision INTEGER NOT NULL,
                            input_id TEXT NOT NULL,
                            input_lineage TEXT NOT NULL,
                            input_revision INTEGER NOT NULL
                        )"""
                    )
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS role_journals (
                            journal_id TEXT PRIMARY KEY,
                            owner_key TEXT NOT NULL,
                            state TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            local_date TEXT NOT NULL,
                            kind TEXT NOT NULL
                        )"""
                    )
                    ensure_archive_and_native_indexes(conn)

                    plan_batches = " ".join(
                        str(r["detail"])
                        for r in conn.execute(
                            """EXPLAIN QUERY PLAN
                               SELECT batch_id FROM conversation_batches
                               WHERE json_extract(context_json, '$.role_binding.scope.kind') = 'private'
                                 AND json_extract(context_json, '$.role_binding.role.subject_id') = 'r1'
                                 AND json_extract(context_json, '$.role_binding.scope.bot_id') = 'b1'
                                 AND json_extract(context_json, '$.role_binding.scope.installation_id') = 'i1'
                               ORDER BY created_at DESC LIMIT 10"""
                        ).fetchall()
                    )
                    self.assertIn("idx_conv_batches_private_role_created", plan_batches)

                    plan_tasks = " ".join(
                        str(r["detail"])
                        for r in conn.execute(
                            """EXPLAIN QUERY PLAN
                               SELECT task_id FROM execution_tasks
                               WHERE kind = 'reply' AND origin_key = 'k1'"""
                        ).fetchall()
                    )
                    self.assertIn("USING COVERING INDEX idx_execution_tasks_kind_origin_task", plan_tasks)

                    plan_dep = " ".join(
                        str(r["detail"])
                        for r in conn.execute(
                            """EXPLAIN QUERY PLAN
                               SELECT input_id, input_lineage, input_revision
                               FROM source_dependencies
                               WHERE dependent_id = 's1' AND dependent_lineage = 'l1' AND dependent_revision = 1"""
                        ).fetchall()
                    )
                    self.assertIn("USING COVERING INDEX idx_source_dependencies_dependent_covering", plan_dep)

                    plan_journals = " ".join(
                        str(r["detail"])
                        for r in conn.execute(
                            """EXPLAIN QUERY PLAN
                               SELECT local_date, kind FROM role_journals
                               WHERE owner_key = 'o1' AND state = 'active'
                               ORDER BY updated_at DESC LIMIT 10"""
                        ).fetchall()
                    )
                    self.assertIn("USING COVERING INDEX idx_role_journals_owner_active_updated", plan_journals)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
