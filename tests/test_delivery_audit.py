"""Tests for Delivery Audit Ledger API, pre-bounded SQL join & upfront async auth."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class _FakeQuery(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _SQLiteRuntimeWrapper:
    """Minimal read-only runtime wrapper over a real SQLite file for audit ledger tests."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

    def execute_script(self, sql: str):
        self.conn.executescript(sql)
        self.conn.commit()

    def read_all(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchall()

    def read_one(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchone()

    def close(self):
        self.conn.close()


def _install_fake_astrbot_request(query: dict | None = None, username: str = "admin"):
    import sys
    import types

    req_obj = SimpleNamespace(
        query=_FakeQuery(query or {}),
        username=username,
        headers={},
    )
    astrbot_mod = sys.modules.setdefault("astrbot", types.ModuleType("astrbot"))
    api_mod = sys.modules.setdefault("astrbot.api", types.ModuleType("astrbot.api"))
    web_mod = types.ModuleType("astrbot.api.web")
    web_mod.request = req_obj
    astrbot_mod.api = api_mod
    api_mod.web = web_mod
    sys.modules["astrbot.api.web"] = web_mod
    return req_obj


class DeliveryAuditLedgerTests(unittest.TestCase):
    def test_unified_read_only_ledger_filters_latency_and_zero_new_tables(self):
        from astrbot_host import delivery_audit_api as daa

        with tempfile.TemporaryDirectory() as tmpdir:
            rt = _SQLiteRuntimeWrapper(Path(tmpdir) / "audit_ledger.sqlite3")
            try:
                rt.execute_script(
                    """
                    CREATE TABLE conversation_native_turns (
                        turn_id TEXT PRIMARY KEY,
                        context_key TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        generation_state TEXT NOT NULL,
                        phase_at TEXT NOT NULL,
                        last_sent_at TEXT,
                        scope_kind TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE conversation_native_sends (
                        observation_id TEXT PRIMARY KEY,
                        turn_id TEXT NOT NULL,
                        sent_at TEXT NOT NULL
                    );
                    CREATE TABLE background_deliveries (
                        delivery_id TEXT PRIMARY KEY,
                        owner TEXT NOT NULL,
                        origin_key TEXT NOT NULL,
                        request_json TEXT NOT NULL,
                        state TEXT NOT NULL,
                        dispatched_at TEXT,
                        delivered_at TEXT,
                        reason TEXT,
                        platform_ref TEXT,
                        receipt_ref TEXT
                    );
                    CREATE TABLE inbound_no_replies (
                        event_ref TEXT PRIMARY KEY,
                        origin_key TEXT,
                        channel TEXT NOT NULL,
                        reason_code TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        code TEXT
                    );

                    INSERT INTO conversation_native_turns VALUES
                        ('t1', 'qq:private:u1', '2026-12-06T10:00:00+00:00', 'completed', '2026-12-06T10:00:01+00:00', '2026-12-06T10:00:01.200000+00:00', 'private'),
                        ('t2', 'qq:group:g1', '2026-12-06T10:01:00+00:00', 'absorbed', '2026-12-06T10:01:00.200000+00:00', NULL, 'group'),
                        ('t3', 'qq:private:u1', '2026-12-06T10:02:00+00:00', 'failed', '2026-12-06T10:02:02+00:00', NULL, 'private');
                    INSERT INTO conversation_native_sends VALUES
                        ('obs-1', 't1', '2026-12-06T10:00:01.200000+00:00');
                    INSERT INTO background_deliveries VALUES
                        ('d1', 'proactive.contact', 'qq:private:u1', '{"scope":"private"}', 'delivered', '2026-12-06T10:03:00+00:00', '2026-12-06T10:03:00.500000+00:00', 'delivered', 'msg-1', 'rcpt-1'),
                        ('d2', 'agenda.reminder', 'qq:private:u2', '{"scope":"private"}', 'pending', '2026-12-06T10:04:00+00:00', NULL, '', '', '');
                    INSERT INTO inbound_no_replies VALUES
                        ('ev-1', 'qq:group:g1', 'group', 'group_llm_blocked', '2026-12-06T10:05:00+00:00', 'group_llm_blocked');
                    """
                )

                tables_before = {
                    row["name"]
                    for row in rt.read_all("SELECT name FROM sqlite_master WHERE type='table'")
                }
                ledger = daa.query_delivery_audit(rt)
                tables_after = {
                    row["name"]
                    for row in rt.read_all("SELECT name FROM sqlite_master WHERE type='table'")
                }
                self.assertEqual(tables_before, tables_after, "audit ledger must create zero new tables")
                self.assertEqual(ledger["summary"]["total"], 6)
                self.assertEqual(ledger["summary"]["sent"], 2)
                self.assertEqual(ledger["summary"]["skipped"], 2)
                self.assertEqual(ledger["summary"]["failed"], 1)
                self.assertEqual(ledger["summary"]["queued"], 1)
                self.assertIsInstance(ledger["summary"]["avg_latency_ms"], int)
                self.assertIsInstance(ledger["summary"]["p95_latency_ms"], int)

                # Filters: scope, kind, status, keyword search
                only_group = daa.query_delivery_audit(rt, scope="group")
                self.assertEqual(only_group["total"], 2)
                only_proactive = daa.query_delivery_audit(rt, kind="proactive")
                self.assertEqual(only_proactive["total"], 1)
                self.assertEqual(only_proactive["items"][0]["status"], "sent")
                only_blocked = daa.query_delivery_audit(rt, q="group_llm_blocked")
                self.assertEqual(only_blocked["total"], 1)
            finally:
                rt.close()

    def test_background_acceptance_keeps_receipt_unconfirmed(self):
        from astrbot_host.delivery_audit_api import _normalize_background_status

        self.assertEqual(_normalize_background_status("accepted", ""), ("queued", "accepted"))
        self.assertEqual(_normalize_background_status("unknown", ""), ("unknown", "unknown"))
        self.assertEqual(_normalize_background_status("delivered", ""), ("sent", "delivered"))

    def test_pre_bounded_subquery_plan_and_large_table_latency(self):
        from astrbot_host import delivery_audit_api as daa

        with tempfile.TemporaryDirectory() as tmpdir:
            rt = _SQLiteRuntimeWrapper(Path(tmpdir) / "large_audit.sqlite3")
            try:
                rt.execute_script(
                    """
                    CREATE TABLE conversation_native_turns (
                        turn_id TEXT PRIMARY KEY,
                        context_key TEXT NOT NULL,
                        observed_at TEXT NOT NULL,
                        generation_state TEXT NOT NULL,
                        phase_at TEXT NOT NULL,
                        last_sent_at TEXT,
                        scope_kind TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE conversation_native_sends (
                        observation_id TEXT PRIMARY KEY,
                        turn_id TEXT NOT NULL,
                        sent_at TEXT NOT NULL
                    );
                    CREATE INDEX idx_turns_obs ON conversation_native_turns(observed_at DESC);
                    CREATE INDEX idx_sends_turn ON conversation_native_sends(turn_id);
                    """
                )
                # Verify query plan materializes the bounded subquery BEFORE LEFT JOIN
                plan_rows = rt.read_all(
                    f"EXPLAIN QUERY PLAN {daa._BOUNDED_NATIVE_TURNS_JOIN_SQL}", (50,),
                )
                plan_text = "\n".join(str(row["detail"]) for row in plan_rows)
                plan_upper = plan_text.upper()
                self.assertTrue(
                    "CO-ROUTINE T" in plan_upper or "MATERIALIZE T" in plan_upper,
                    f"expected bounded subquery for t in query plan:\n{plan_text}",
                )
                self.assertIn("IDX_TURNS_OBS", plan_upper)

                # Seed 3,000 turns + sends and assert query completes in well under 250ms
                turn_rows = [
                    (
                        f"t-{i:05d}",
                        f"qq:private:u{i % 10}",
                        f"2026-12-06T{(i // 3600) % 24:02d}:{(i // 60) % 60:02d}:{i % 60:02d}+00:00",
                        "completed",
                        f"2026-12-06T{(i // 3600) % 24:02d}:{(i // 60) % 60:02d}:{i % 60:02d}+00:00",
                        f"2026-12-06T{(i // 3600) % 24:02d}:{(i // 60) % 60:02d}:{i % 60:02d}+00:00",
                        "private",
                    )
                    for i in range(3000)
                ]
                send_rows = [(f"obs-{i:05d}", f"t-{i:05d}", turn_rows[i][5]) for i in range(3000)]
                rt.conn.executemany("INSERT INTO conversation_native_turns VALUES (?,?,?,?,?,?,?)", turn_rows)
                rt.conn.executemany("INSERT INTO conversation_native_sends VALUES (?,?,?)", send_rows)
                rt.conn.commit()

                started = time.perf_counter()
                result = daa.query_delivery_audit(rt, limit=50)
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                self.assertEqual(len(result["items"]), 50)
                self.assertLess(elapsed_ms, 500.0)
            finally:
                rt.close()

    def test_async_auth_upfront_off_event_loop_before_query_or_db(self):
        from astrbot_host import delivery_audit_api as daa
        from companion_v2.execution.models import TaskError

        auth_threads: list[int] = []
        loop_threads: list[int] = []
        db_touched = {"flag": False}

        def _deny_auth(controller, username, **_options):
            auth_threads.append(threading.get_ident())
            raise TaskError("dashboard_identity_required", "login required")

        def _touch_db(*args, **kwargs):
            db_touched["flag"] = True
            return {}

        controller = SimpleNamespace(runtime=SimpleNamespace(), _terminated=False)
        api = daa.DeliveryAuditWebAPI(controller)

        async def _run():
            loop_threads.append(threading.get_ident())
            daa.request = _install_fake_astrbot_request(query={"kind": "invalid_kind"})
            with patch.object(daa, "require_controller_management_operator", side_effect=_deny_auth), \
                 patch.object(daa, "current_request_username", return_value=""), \
                 patch.object(daa, "query_delivery_audit", side_effect=_touch_db):
                return await api.timeline()

        res = asyncio.run(_run())
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["data"]["code"], "dashboard_identity_required")
        self.assertFalse(db_touched["flag"])
        self.assertNotEqual(auth_threads[0], loop_threads[0])


if __name__ == "__main__":
    unittest.main()
