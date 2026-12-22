"""Regression tests for proactive idle-CPU SQL optimizations and journal offload.

Covers:
1. Sparse partial indexes in ``hot_indexes.py`` accelerating ``has_inflight_contact``
   ``judge_pending`` probes, ``ContactBudget._decision_usage`` pending-task probes,
   and active ``execution_tasks`` counts without scanning historical terminal rows.
2. Indexed ``WITH recent_d`` CTE rewrite in ``ContactBudget._session_delivery_counts``:
   both ``EXPLAIN QUERY PLAN`` index usage and full semantic equivalence against the
   previous join query across all delivery states and edge cases.
3. Offloading synchronous ``JournalCollector.for_day`` to a worker thread in
   ``JournalTriggers._trigger`` so concurrent event-loop tasks stay responsive.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import threading
import time
from types import SimpleNamespace
import unittest

from companion_v2.proactive.budget import ContactBudget, UNRESOLVED_LOOKBACK, local_day_start
from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.role_work.journal.triggers import JournalTriggers
from companion_v2.storage.hot_indexes import (
    ensure_archive_and_native_indexes,
    ensure_hot_table_indexes,
)


class JournalTriggerThreadOffloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_for_day_runs_in_worker_thread_without_blocking_event_loop(self) -> None:
        main_tid = threading.get_ident()
        observed_tid: list[int] = []
        entered = threading.Event()
        release = threading.Event()
        concurrent_ticks = 0

        class _FakeCollector:
            def for_day(self, _ctx, _target):
                observed_tid.append(threading.get_ident())
                entered.set()
                release.wait(timeout=2.0)
                return SimpleNamespace(requires_selection=False, materials=())

        class _FakeWriter:
            async def write_collected(self, *_args, **_kwargs):
                return SimpleNamespace(
                    ok=True, failure=None, value=None, error=None, unwrap=lambda: None
                )

        trig = JournalTriggers.__new__(JournalTriggers)
        trig.authorize = lambda *_args, **_kwargs: None
        trig._admit = lambda *_args, **_kwargs: SimpleNamespace(
            replayed=False,
            operation=SimpleNamespace(operation_id="op-1"),
        )
        trig._invocations = set()
        trig.collector = _FakeCollector()
        trig.writer = _FakeWriter()
        trig._settle = lambda _ctx, op: op
        trig._receipt = lambda _ctx, op, **_kw: SimpleNamespace(operation=op)

        async def _concurrent_heartbeat() -> None:
            nonlocal concurrent_ticks
            deadline = time.monotonic() + 2.0
            while not entered.is_set() and time.monotonic() < deadline:
                await asyncio.sleep(0.005)
            # While for_day is blocked in the worker thread, the event loop can still make progress.
            for _ in range(3):
                concurrent_ticks += 1
                await asyncio.sleep(0.005)
            release.set()

        trigger_task = asyncio.create_task(
            trig._trigger(
                context=SimpleNamespace(key="ctx-1"),
                event=SimpleNamespace(),
                target=SimpleNamespace(key="k-1"),
                role_instruction="role",
                material_ids=None,
                retry_of=None,
                retry_id=None,
            )
        )
        heartbeat_task = asyncio.create_task(_concurrent_heartbeat())
        result, _ = await asyncio.gather(trigger_task, heartbeat_task)

        self.assertIsNone(result.failure)
        self.assertEqual(1, len(observed_tid))
        self.assertNotEqual(main_tid, observed_tid[0])
        self.assertGreaterEqual(concurrent_ticks, 3)


class ProactivePartialIndexAndBudgetQueryTests(unittest.TestCase):
    def _make_db(self) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            """
            CREATE TABLE execution_tasks (
                task_id TEXT PRIMARY KEY,
                origin_key TEXT NOT NULL,
                kind TEXT NOT NULL,
                state TEXT NOT NULL
            );
            CREATE TABLE model_requests (
                request_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE model_calls (
                call_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                state TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            );
            CREATE TABLE proactive_contacts (
                contact_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                origin_key TEXT NOT NULL,
                record_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE background_deliveries (
                delivery_id TEXT PRIMARY KEY,
                origin_key TEXT NOT NULL,
                owner TEXT NOT NULL,
                state TEXT NOT NULL,
                delivered_at TEXT,
                dispatched_at TEXT,
                request_json TEXT NOT NULL
            );
            CREATE TABLE runtime_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        ensure_hot_table_indexes(conn)
        ensure_archive_and_native_indexes(conn)
        return conn

    def _seed_large_history(
        self, conn: sqlite3.Connection, count: int = 1200, *, single_origin: bool = False
    ) -> None:
        tasks = []
        contacts = []
        deliveries = []
        for idx in range(count):
            origin = "origin-0" if single_origin else f"origin-{idx % 4}"
            cid = f"contact-{idx:05d}"
            tid = f"task-{idx:05d}"
            day = (idx % 20) + 1
            ts = f"2026-11-{day:02d}T{idx % 24:02d}:00:00+00:00"
            t_state = "running" if idx == count - 1 else "succeeded"
            tasks.append((tid, origin, "proactive.plan", t_state))
            if idx == count - 1:
                rec = {"decision": "judge_pending", "expires_at": "2026-12-31T00:00:00+00:00", "administrator_test": 0}
            else:
                rec = {"decision": "send" if idx % 2 == 0 else "skip", "administrator_test": 0}
            contacts.append((cid, tid, origin, json.dumps(rec), ts))
            d_state = "delivered" if single_origin else ("pending" if idx == count - 1 else "delivered")
            deliveries.append(
                (
                    f"del-{idx:05d}",
                    origin,
                    "proactive.contact",
                    d_state,
                    ts if d_state == "delivered" else None,
                    ts,
                    json.dumps({"source_ref": cid}),
                )
            )
        conn.executemany("INSERT INTO execution_tasks VALUES (?, ?, ?, ?)", tasks)
        conn.executemany("INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?)", contacts)
        conn.executemany("INSERT INTO background_deliveries VALUES (?, ?, ?, ?, ?, ?, ?)", deliveries)
        conn.execute("ANALYZE")

    def test_partial_indexes_and_budget_cte_avoid_full_scans(self) -> None:
        conn = self._make_db()
        try:
            self._seed_large_history(conn)
            idx_names = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
            }
            self.assertIn("idx_proactive_contacts_origin_judge_pending_expires", idx_names)
            self.assertIn("idx_execution_tasks_origin_kind_active", idx_names)
            self.assertIn("idx_background_deliveries_origin_owner_unresolved", idx_names)
            self.assertIn("idx_background_deliveries_origin_owner_state_delivered", idx_names)

            # Idempotent re-invocation returns False when indexes already exist.
            self.assertFalse(ensure_archive_and_native_indexes(conn))

            plan_judge = "\n".join(
                str(r[3])
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT contact_id FROM proactive_contacts "
                    "WHERE origin_key = ? AND json_extract(record_json, '$.decision') = 'judge_pending' "
                    "AND json_extract(record_json, '$.expires_at') > ? LIMIT 1",
                    ("origin-0", "2026-12-01T00:00:00+00:00"),
                )
            )
            self.assertIn("idx_proactive_contacts_origin_judge_pending_expires", plan_judge)
            self.assertNotIn("SCAN proactive_contacts", plan_judge)

            plan_active_count = "\n".join(
                str(r[3])
                for r in conn.execute(
                    "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM execution_tasks "
                    "WHERE state IN ('created', 'admitted', 'running', 'retry_scheduled', 'cancelling')"
                )
            )
            self.assertIn("USING COVERING INDEX idx_execution_tasks_origin_kind_active", plan_active_count)

            captured_budget_sql: list[tuple[str, tuple]] = []
            captured_pending_sql: list[tuple[str, tuple]] = []

            class _CapturingRuntime:
                def read_one(self, sql, params=()):
                    if "WITH recent_d AS" in sql:
                        captured_budget_sql.append((sql, params))
                    elif "FROM execution_tasks t" in sql and "t.state IN (" in sql:
                        captured_pending_sql.append((sql, params))
                    return conn.execute(sql, params).fetchone()

            budget = ContactBudget.__new__(ContactBudget)
            budget.runtime = _CapturingRuntime()
            prefs = SimpleNamespace(values={"quiet_timezone": "UTC"})
            ctx = SimpleNamespace(key="origin-0")
            now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
            budget._decision_usage(ctx, prefs, now)
            budget._session_delivery_counts(ctx, prefs, now)

            self.assertEqual(1, len(captured_pending_sql))
            p_sql, p_params = captured_pending_sql[0]
            plan_pending = "\n".join(
                str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + p_sql, p_params)
            )
            self.assertIn("USING COVERING INDEX idx_execution_tasks_origin_kind_active", plan_pending)
            self.assertNotIn("SCAN t", plan_pending)

            self.assertEqual(1, len(captured_budget_sql))
            sql, params = captured_budget_sql[0]
            plan_budget = "\n".join(
                str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)
            )
            self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_budget)
            self.assertIn("idx_background_deliveries_origin_owner_unresolved", plan_budget)
            self.assertNotIn("SCAN background_deliveries", plan_budget)
            self.assertNotIn("SCAN proactive_contacts", plan_budget)
        finally:
            conn.close()

    def test_single_origin_skewed_history_still_uses_indexes_after_analyze(self) -> None:
        conn = self._make_db()
        try:
            self._seed_large_history(conn, count=1200, single_origin=True)
            captured_sql: list[tuple[str, tuple]] = []

            class _CapturingRuntime:
                def read_one(self, sql, params=()):
                    if "WITH recent_d AS" in sql:
                        captured_sql.append((sql, params))
                    return conn.execute(sql, params).fetchone()

            budget = ContactBudget.__new__(ContactBudget)
            budget.runtime = _CapturingRuntime()
            prefs = SimpleNamespace(values={"quiet_timezone": "UTC"})
            ctx = SimpleNamespace(key="origin-0")
            now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
            self.assertEqual((0, 0, 0), budget._session_delivery_counts(ctx, prefs, now))

            self.assertEqual(1, len(captured_sql))
            sql, params = captured_sql[0]
            plan_budget = "\n".join(
                str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)
            )
            self.assertIn("idx_background_deliveries_origin_owner_state_delivered", plan_budget)
            self.assertIn("idx_background_deliveries_origin_owner_unresolved", plan_budget)
            self.assertNotIn("SCAN background_deliveries", plan_budget)
            self.assertNotIn("SCAN proactive_contacts", plan_budget)
        finally:
            conn.close()

    def test_budget_cte_matches_legacy_query_semantics_across_all_states(self) -> None:
        conn = self._make_db()
        try:
            now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone(timedelta(hours=8)))
            now_utc = normalize_utc(now, field="contact budget time")
            cutoff = stamp(local_day_start(now_utc, "Asia/Shanghai"))
            unresolved_cutoff = stamp(now_utc - UNRESOLVED_LOOKBACK)
            earliest = min(cutoff, unresolved_cutoff)

            today_iso = datetime(2026, 12, 21, 9, 0, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc).isoformat()
            old_iso = datetime(2026, 12, 19, 9, 0, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc).isoformat()
            recent_iso = datetime(2026, 12, 21, 8, 30, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc).isoformat()
            stale_7h_iso = datetime(2026, 12, 21, 2, 0, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc).isoformat()

            rows = [
                # Delivered today -> occupied + delivered
                ("c1", "o1", "delivered", today_iso, today_iso, today_iso, False),
                # Delivered 2 days ago -> excluded
                ("c2", "o1", "delivered", old_iso, old_iso, old_iso, False),
                # Pending created today -> occupied + unresolved
                ("c3", "o1", "pending", today_iso, None, None, False),
                # Pending created 2 days ago -> excluded
                ("c3b", "o1", "pending", old_iso, None, None, False),
                # Unknown within 6h -> occupied + unresolved
                ("c4", "o1", "unknown", old_iso, None, recent_iso, False),
                # Dispatched within 6h -> occupied + unresolved
                ("c4b", "o1", "dispatched", old_iso, None, recent_iso, False),
                # Accepted with NULL dispatched_at but created within 6h -> occupied + unresolved
                ("c4c", "o1", "accepted", recent_iso, None, None, False),
                # Stale unknown (>6h ago) -> excluded
                ("c5", "o1", "unknown", old_iso, None, stale_7h_iso, False),
                # Cancelled / failed today -> excluded
                ("c6", "o1", "cancelled", today_iso, None, today_iso, False),
                ("c6b", "o1", "failed", today_iso, None, today_iso, False),
                # Admin test delivered today -> excluded
                ("c7", "o1", "delivered", today_iso, today_iso, today_iso, True),
                # Other origin delivered today -> excluded
                ("c8", "o2", "delivered", today_iso, today_iso, today_iso, False),
            ]
            for cid, origin, state, created, delivered, dispatched, admin_test in rows:
                conn.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?)",
                    (cid, f"t-{cid}", origin, json.dumps({"administrator_test": 1 if admin_test else 0}), created),
                )
                conn.execute(
                    "INSERT INTO background_deliveries VALUES (?, ?, 'proactive.contact', ?, ?, ?, ?)",
                    (f"d-{cid}", origin, state, delivered, dispatched, json.dumps({"source_ref": cid})),
                )
            # Add a second delivery part for c1 to verify COUNT(DISTINCT contact_id).
            conn.execute(
                "INSERT INTO background_deliveries VALUES (?, ?, 'proactive.contact', ?, ?, ?, ?)",
                ("d-c1-part2", "o1", "delivered", today_iso, today_iso, json.dumps({"source_ref": "c1"})),
            )

            legacy_sql = """SELECT
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                      OR (d.state = 'delivered' AND d.delivered_at >= ?)
                    THEN c.contact_id END) AS occupied,
                COUNT(DISTINCT CASE
                    WHEN d.state = 'delivered' AND d.delivered_at >= ?
                    THEN c.contact_id END) AS delivered,
                COUNT(DISTINCT CASE
                    WHEN (d.state = 'pending' AND c.created_at >= ?)
                      OR (d.state IN ('dispatched', 'accepted', 'unknown')
                          AND COALESCE(d.dispatched_at, c.created_at) >= ?)
                    THEN c.contact_id END) AS unresolved
            FROM proactive_contacts c
            JOIN background_deliveries d ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE c.origin_key = ? AND d.owner = 'proactive.contact' AND c.contact_id != ?
                AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
                AND (c.created_at >= ? OR d.delivered_at >= ? OR d.dispatched_at >= ?)"""

            class _FakeRuntime:
                def read_one(self, sql, params=()):
                    return conn.execute(sql, params).fetchone()

            budget = ContactBudget.__new__(ContactBudget)
            budget.runtime = _FakeRuntime()
            prefs = SimpleNamespace(values={"quiet_timezone": "Asia/Shanghai"})
            ctx = SimpleNamespace(key="o1")

            for exclude_id in ("", "c1", "c4"):
                legacy_row = conn.execute(
                    legacy_sql,
                    (
                        cutoff, unresolved_cutoff, cutoff,
                        cutoff,
                        cutoff, unresolved_cutoff,
                        "o1", exclude_id,
                        earliest, cutoff, unresolved_cutoff,
                    ),
                ).fetchone()
                expected = (
                    int(legacy_row["occupied"] or 0),
                    int(legacy_row["delivered"] or 0),
                    int(legacy_row["unresolved"] or 0),
                )
                actual = budget._session_delivery_counts(ctx, prefs, now, exclude_contact_id=exclude_id)
                self.assertEqual(expected, actual, f"mismatch for exclude_contact_id={exclude_id!r}")

            self.assertEqual((5, 1, 4), budget._session_delivery_counts(ctx, prefs, now))
            self.assertEqual((4, 0, 4), budget._session_delivery_counts(ctx, prefs, now, exclude_contact_id="c1"))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
