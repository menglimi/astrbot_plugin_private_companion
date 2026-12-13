"""Regression tests for SQLite role_activities indexes, writer-owned journal batching, and short activity ingestion tx."""

from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest

from companion_v2.execution.models import digest, encode
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.memory.service import MemoryService
from companion_v2.role_work.journal.models import JournalContext, JournalDraft, JournalKey, JournalKind, JournalRef
from companion_v2.role_work.journal.service import RoleJournalService
from companion_v2.role_work.ledger import PersistentRoleLifeLedger
from companion_v2.role_work.life.context import RoleLifeContextReader
from companion_v2.role_work.models import RoleActivity, RoleActivityState as State
from companion_v2.sources.dependencies import link
from companion_v2.sources.models import SourceRecord
from companion_v2.storage.hot_indexes import ensure_archive_and_native_indexes
from companion_v2.storage.runtime import StorageRuntime
from tests.memory_support import MemoryFixture
from tests.test_management_access import NOW


class RoleActivitiesHotIndexesTests(unittest.TestCase):
    def test_role_activities_expression_indexes_installed_and_chosen_by_planner(self):
        with tempfile.TemporaryDirectory() as td:
            rt = StorageRuntime.open(data_root=Path(td), installation_id="inst-idx")
            try:
                with rt.read_snapshot() as conn:
                    names = {
                        row[0]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'role_activities'"
                        ).fetchall()
                    }
                    expected = {
                        "idx_role_activities_owner_scope_updated",
                        "idx_role_activities_owner_private_kind_request",
                        "idx_role_activities_owner_active_private_kind",
                        "idx_role_activities_owner_reading_source",
                    }
                    self.assertTrue(expected.issubset(names), f"missing indexes: {expected - names}")

                    plan_scope = " ".join(
                        row[3]
                        for row in conn.execute(
                            "EXPLAIN QUERY PLAN SELECT record_json FROM role_activities "
                            "WHERE owner_key = ? AND json_extract(record_json, '$.scope') = json(?) "
                            "AND updated_at <= ? ORDER BY updated_at DESC, activity_id DESC LIMIT ?",
                            ("owner-1", '{"kind":"private"}', "2026-12-12T00:00:00Z", 32),
                        ).fetchall()
                    )
                    self.assertIn("idx_role_activities_owner_scope_updated", plan_scope)

                    plan_request = " ".join(
                        row[3]
                        for row in conn.execute(
                            "EXPLAIN QUERY PLAN SELECT record_json FROM role_activities "
                            "WHERE owner_key = ? AND json_extract(record_json, '$.scope.kind') = 'private' "
                            "AND json_extract(record_json, '$.work.kind') = ? "
                            "AND json_extract(record_json, '$.work.request_id') = ? "
                            "ORDER BY updated_at DESC, activity_id DESC LIMIT ?",
                            ("owner-1", "sleep", "daily-sleep-2026-12-12", 8),
                        ).fetchall()
                    )
                    self.assertIn("idx_role_activities_owner_private_kind_request", plan_request)

                    plan_active = " ".join(
                        row[3]
                        for row in conn.execute(
                            "EXPLAIN QUERY PLAN SELECT record_json FROM role_activities "
                            "WHERE owner_key = ? AND state IN ('active', 'paused') "
                            "AND json_extract(record_json, '$.scope.kind') = 'private' "
                            "AND json_extract(record_json, '$.work.kind') = 'sleep' "
                            "ORDER BY updated_at DESC, activity_id DESC LIMIT ?",
                            ("owner-1", 32),
                        ).fetchall()
                    )
                    self.assertIn("idx_role_activities_owner_active_private_kind", plan_active)

                    plan_reading = " ".join(
                        row[3]
                        for row in conn.execute(
                            "EXPLAIN QUERY PLAN SELECT record_json FROM role_activities "
                            "WHERE owner_key = ? AND json_extract(record_json, '$.scope') = json(?) "
                            "AND json_extract(record_json, '$.work.kind') = 'reading' "
                            "AND json_extract(record_json, '$.work.source.source_id') IN (?) "
                            "AND state != 'cancelled'",
                            ("owner-1", '{"kind":"private"}', "book-src-1"),
                        ).fetchall()
                    )
                    self.assertIn("idx_role_activities_owner_reading_source", plan_reading)

                    self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            finally:
                rt.close()

    def test_role_activities_expression_indexes_skip_gracefully_without_json1_or_3_9(self):
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                "CREATE TABLE role_activities ("
                "owner_key TEXT NOT NULL, activity_id TEXT NOT NULL, owner_json TEXT NOT NULL, "
                "revision INTEGER NOT NULL, state TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "record_json TEXT NOT NULL, PRIMARY KEY(owner_key, activity_id))"
            )
            self.assertEqual(
                ensure_archive_and_native_indexes(conn, sqlite_version=(3, 8, 5)),
                (),
            )
            self.assertEqual(
                ensure_archive_and_native_indexes(conn, json1_available=False),
                (),
            )
        finally:
            conn.close()


class JournalBatchingAndActivityIngestionPerfTests(MemoryFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.service = MemoryService(self.tasks)
        self.reader = RoleLifeContextReader(
            PersistentRoleLifeLedger(self.runtime, now=self.clock.now),
            RoleJournalService(self.runtime, now=self.clock.now),
            self.tasks,
        )
        self.producer = self.service.attach_life(self.reader)
        self.addCleanup(self.producer.close)
        self.owner = self.reader.owner(self.context)

    def _publish_sources(self, prefix: str, count: int) -> tuple[SourceRef, ...]:
        refs = []
        for idx in range(count):
            event = self.event(f"{prefix}-{idx}")
            refs.append(event.source)
        return tuple(refs)

    def test_writer_owned_journal_validation_batches_source_reads(self):
        # Build a 2-level journal DAG with 18 distinct sources total.
        day1_sources = self._publish_sources("d1", 9)
        day2_sources = self._publish_sources("d2", 9)

        day1_key = JournalKey(self.owner, JournalKind.DIARY, (NOW - timedelta(days=1)).date().isoformat())
        day1_ctx = JournalContext(day1_key, self.context.scope, "UTC")
        day1_receipt = self.reader.journal.save(
            JournalDraft(day1_ctx, body="昨日小记", sources=day1_sources),
            expected_revision=0,
            operation_id="journal-batch-d1",
            observed_at=self.clock.now(),
        )

        day2_key = JournalKey(self.owner, JournalKind.DIARY, NOW.date().isoformat())
        day2_ctx = JournalContext(day2_key, self.context.scope, "UTC")
        self.reader.journal.save(
            JournalDraft(
                day2_ctx,
                body="今日小记",
                sources=day2_sources,
                journals=(JournalRef(day1_key, day1_receipt.head.revision),),
            ),
            expected_revision=0,
            operation_id="journal-batch-d2",
            observed_at=self.clock.now(),
        )

        # Instrument SQL on the writer connection while writer_owned=1.
        sql_log = []
        with self.runtime.transaction() as conn:
            conn.set_trace_callback(sql_log.append)
            try:
                entry = self.reader.journal.get_for_audience(
                    day2_key,
                    scope=self.context.scope,
                    recipient=self.context.actor.subject,
                    observed_at=self.clock.now(),
                )
            finally:
                conn.set_trace_callback(None)

        self.assertEqual(entry.reference.key, day2_key)
        point_source_selects = [
            sql for sql in sql_log
            if "FROM sources WHERE source_id = ?" in sql
        ]
        batched_source_selects = [
            sql for sql in sql_log
            if "FROM sources WHERE source_id IN (" in sql
        ]
        # Before the fix, writer_owned=1 skipped prefetch_sources_in_batch and issued 18+ point selects.
        self.assertEqual(point_source_selects, [])
        self.assertGreaterEqual(len(batched_source_selects), 2)

    def test_activity_ingestion_reads_outside_write_lock_and_skips_idle_write_tx(self):
        sources = self._publish_sources("ingest", 6)
        day_key = JournalKey(self.owner, JournalKind.DIARY, NOW.date().isoformat())
        day_ctx = JournalContext(day_key, self.context.scope, "UTC")
        self.reader.journal.save(
            JournalDraft(day_ctx, body="散步后写的日记", sources=sources),
            expected_revision=0,
            operation_id="journal-ingest-1",
            observed_at=self.clock.now(),
        )
        # Also record a non-completed (paused) activity receipt.
        paused = self.reader.life.add_activity(
            RoleActivity("paused-act", self.owner.persona_id, self.context.scope, NOW, State.ACTIVE, description="暂停活动")
        )
        self.reader.life.transition_activity(
            paused.activity_id,
            owner=self.owner,
            expected_revision=1,
            state=State.PAUSED,
            operation_id="pause-act-1",
            observed_at=self.clock.now(),
        )

        reader_write_depths = []
        original_read = self.producer.reader.read

        def traced_read(*args, **kwargs):
            reader_write_depths.append(int(getattr(self.runtime, "_write_depth", 0) or 0))
            return original_read(*args, **kwargs)

        self.producer.reader.read = traced_read
        report = self.producer.advance(self.context).unwrap()
        self.assertEqual((report["saved"], report["skipped"], report["blocked"]), (1, 1, []))
        # Every receipt's initial read-prep ran OUTSIDE any write transaction (_write_depth == 0)!
        self.assertIn(0, reader_write_depths)
        self.assertEqual(reader_write_depths[0], 0)

        # Idle advance() after cursor is already persisted must open ZERO write transactions.
        tx_enters = []
        original_tx = self.runtime.transaction

        @contextmanager
        def counted_tx(*args, **kwargs):
            tx_enters.append(1)
            with original_tx(*args, **kwargs) as conn:
                yield conn

        self.runtime.transaction = counted_tx
        try:
            idle_report = self.producer.advance(self.context).unwrap()
            self.assertEqual((idle_report["examined"], idle_report["saved"]), (0, 0))
            self.assertEqual(tx_enters, [])

            # Non-completed standalone record() must also acquire ZERO write transactions.
            not_done = self.producer.record(self.context, stream="activity", operation_id="pause-act-1").unwrap()
            self.assertEqual(not_done, {"state": "not_completed", "view_id": None})
            self.assertEqual(tx_enters, [])
        finally:
            self.runtime.transaction = original_tx

        with self.runtime.read_snapshot() as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_activity_ingestion_revalidates_safely_on_concurrent_write_epoch_change(self):
        act = self.reader.life.add_activity(
            RoleActivity("concurrent-walk", self.owner.persona_id, self.context.scope, NOW, State.ACTIVE, description="并发散步")
        )
        self.reader.life.transition_activity(
            act.activity_id,
            owner=self.owner,
            expected_revision=1,
            state=State.COMPLETED,
            operation_id="complete-concurrent-walk",
            observed_at=self.clock.now(),
            checkpoint="走到街角回来。",
        )

        # Simulate a concurrent writer on another thread bumping _write_epoch during Phase 1 read prep.
        import threading
        original_prepare = self.producer._prepare_record
        calls = []

        def prepare_with_bump(*args, **kwargs):
            calls.append(int(getattr(self.runtime, "_write_depth", 0) or 0))
            result = original_prepare(*args, **kwargs)
            if len(calls) == 1:
                def _other_thread_write():
                    with self.runtime.transaction() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES (?, ?)",
                            ("test.epoch.bump", encode({"ok": True})),
                        )
                t = threading.Thread(target=_other_thread_write)
                t.start()
                t.join()
            return result

        self.producer._prepare_record = prepare_with_bump
        res = self.producer.record(self.context, stream="activity", operation_id="complete-concurrent-walk").unwrap()
        self.assertEqual(res["state"], "saved")
        # First prep outside write lock (0), second re-validation inside write lock (1) after epoch bump.
        self.assertEqual(calls, [0, 1])

    def test_dependencies_link_prefetches_multiple_inputs(self):
        inputs = self._publish_sources("link-in", 12)
        dep_ref = SourceRef(
            "derived-link-test",
            "test.derived",
            self.context.scope,
            VersionRef("derived-link-test", 1),
            NOW,
        )
        self.service.writer.sources.publish(
            SourceRecord(dep_ref, self.context.audience, digest("derived"), "derived"),
            observed_at=NOW,
        ).unwrap()

        sql_log = []
        with self.runtime.transaction() as conn:
            conn.set_trace_callback(sql_log.append)
            try:
                link(self.runtime, dep_ref, inputs, NOW)
            finally:
                conn.set_trace_callback(None)

        batched_sources = [sql for sql in sql_log if "FROM sources WHERE source_id IN (" in sql]
        point_sources = [sql for sql in sql_log if "FROM sources WHERE source_id = ?" in sql]
        self.assertGreaterEqual(len(batched_sources), 1)
        self.assertEqual(point_sources, [])


if __name__ == "__main__":
    unittest.main()
