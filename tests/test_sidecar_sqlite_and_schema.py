"""Targeted regression tests for Sidecar SQLite Hygiene, Compaction Registration & _conf_schema.json."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import tests.astrbot_data_root  # noqa: F401
from astrbot_host.dsh.store import BridgeStore
from astrbot_host.native_extensions.screen_provider import (
    ACTION,
    NativeScreenProvider,
    SCHEMA,
)
from companion_v2.content.repository import ContentRepository
from companion_v2.storage.compaction import _discover_sidecar_paths, database_health_report
from companion_v2.storage.runtime import StorageRuntime


ROOT = Path(__file__).resolve().parents[1]


class SidecarSqliteAndSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_screen_provider_wal_cancel_cleanup_and_ttl_prune(self):
        with TemporaryDirectory() as tmp:
            import threading
            now_holder = [datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)]
            loop = asyncio.get_running_loop()
            started = asyncio.Event()
            release = threading.Event()

            def blocking_capture():
                loop.call_soon_threadsafe(started.set)
                release.wait(timeout=2.0)
                return b"\xff\xd8\xff" + b"x" * 64

            provider = NativeScreenProvider(
                Path(tmp) / "screen",
                version="1.0.0",
                capture=blocking_capture,
                now=lambda: now_holder[0],
            )
            conn = sqlite3.connect(provider.database)
            try:
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(str(mode).lower(), "wal")
            finally:
                conn.close()

            def make_req(inv_id: str) -> dict:
                return {
                    "schema": SCHEMA,
                    "action": ACTION,
                    "arguments": {},
                    "invocation_id": inv_id,
                    "origin_key": "origin-1",
                    "arguments_hash": "hash-1",
                    "binding": {
                        "provider": "screen.native",
                        "capability": "screen.process",
                        "version": "1.0.0",
                        "generation": provider.generation,
                    },
                    "context": {"audience": {"scope": {"kind": "private"}}},
                }

            # 1) Cancelled execute() must transition 'pending' -> 'unknown'
            cancel_task = asyncio.create_task(
                provider.execute(make_req("inv-cancel"), before_dispatch=lambda: None)
            )
            await asyncio.wait_for(started.wait(), 1.0)
            cancel_task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await cancel_task
            release.set()
            await asyncio.sleep(0.05)

            conn = sqlite3.connect(provider.database)
            try:
                row = conn.execute(
                    "SELECT state FROM operations WHERE invocation_id = ?", ("inv-cancel",)
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row[0], "unknown")
            finally:
                conn.close()

            # 2) Successful execute() + TTL prune removes expired rows
            res_old = await provider.execute(make_req("inv-old"), before_dispatch=lambda: None)
            self.assertEqual(res_old["state"], "succeeded")
            now_holder[0] = now_holder[0] + timedelta(days=10)
            res_new = await provider.execute(make_req("inv-new"), before_dispatch=lambda: None)
            self.assertEqual(res_new["state"], "succeeded")

            conn = sqlite3.connect(provider.database)
            try:
                ids = {
                    r[0]
                    for r in conn.execute("SELECT invocation_id FROM operations").fetchall()
                }
                self.assertIn("inv-new", ids)
                self.assertNotIn("inv-old", ids)
                self.assertNotIn("inv-cancel", ids)
            finally:
                conn.close()

    def test_dsh_bridge_store_wal_and_bounded_receipts_and_reports(self):
        with TemporaryDirectory() as tmp:
            store = BridgeStore(
                Path(tmp) / "dsh" / "bridge.sqlite3",
                max_receipts=12,
                max_terminal_reports=10,
            )
            try:
                self.assertEqual(str(store.db.execute("PRAGMA journal_mode").fetchone()[0]).lower(), "wal")
                self.assertEqual(int(store.db.execute("PRAGMA foreign_keys").fetchone()[0]), 1)
                for idx in range(25):
                    store.reserve(f"r-{idx}")
                    store.finish(f"r-{idx}", {"ok": idx})
                receipt_count = int(store.db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0])
                self.assertLessEqual(receipt_count, 12)
                self.assertIsNotNone(store.receipt("r-24"))
                self.assertIsNone(store.receipt("r-0"))

                # Pending reports are never pruned while terminal reports stay bounded
                store.enqueue("pending-1", "owner", "ext", {"keep": True})
                for idx in range(20):
                    store.enqueue(f"rep-{idx}", "owner", "ext", {"idx": idx})
                    store.report_state(f"rep-{idx}", "sent")
                terminal_count = int(
                    store.db.execute("SELECT COUNT(*) FROM reports WHERE state != 'pending'").fetchone()[0]
                )
                self.assertLessEqual(terminal_count, 10)
                self.assertEqual([r["id"] for r in store.pending_reports()], ["pending-1"])
            finally:
                store.close()

    def test_content_repository_reentrant_transaction_and_busy_timeout(self):
        with TemporaryDirectory() as tmp:
            repo = ContentRepository(Path(tmp))
            try:
                busy = int(repo._connection.execute("PRAGMA busy_timeout").fetchone()[0])
                self.assertGreaterEqual(busy, 5000)
                # Nested transactions under RLock must use SAVEPOINT cleanly
                with repo.transaction(write=True) as outer_conn:
                    outer_conn.execute(
                        "INSERT INTO content_v2_works VALUES "
                        "('o1','w1','{}','title','story','{}','{}',1,'v1','active','{}','2026-12-23T00:00:00Z')"
                    )
                    with self.assertRaises(RuntimeError):
                        with repo.transaction(write=True) as inner_conn:
                            inner_conn.execute(
                                "INSERT INTO content_v2_works VALUES "
                                "('o1','w2','{}','rolled','story','{}','{}',1,'v1','active','{}','2026-12-23T00:00:00Z')"
                            )
                            raise RuntimeError("inner rollback")
                with repo.transaction() as read_conn:
                    ids = [
                        r[0]
                        for r in read_conn.execute("SELECT work_id FROM content_v2_works ORDER BY work_id").fetchall()
                    ]
                    self.assertEqual(ids, ["w1"])
            finally:
                repo.close()

    def test_compaction_discovers_all_three_sidecar_databases(self):
        with TemporaryDirectory() as tmp:
            data_root = Path(tmp) / "data"
            runtime = StorageRuntime.open(data_root=data_root, installation_id="inst-compact")
            try:
                screen = NativeScreenProvider(data_root / "extensions" / "screen", version="1.0.0")
                dsh = BridgeStore(data_root / "dsh" / "bridge.sqlite3")
                content = ContentRepository(data_root)
                try:
                    paths = _discover_sidecar_paths(runtime, data_root=data_root)
                    self.assertEqual(paths.get("screen_operations"), screen.database)
                    self.assertEqual(paths.get("dsh_bridge"), data_root / "dsh" / "bridge.sqlite3")
                    self.assertEqual(paths.get("content_works"), content.path)
                    report = database_health_report(runtime, data_root=data_root)
                    for name in ("screen_operations", "dsh_bridge", "content_works"):
                        self.assertIn(name, report["databases"])
                        self.assertTrue(report["databases"][name]["exists"])
                finally:
                    dsh.close()
                    content.close()
            finally:
                runtime.close()

    def test_conf_schema_cleanup_and_new_keys(self):
        raw = (ROOT / "_conf_schema.json").read_text(encoding="utf-8")
        schema = json.loads(raw)
        # Dead/mismatched key removed; active upstream keys preserved
        self.assertNotIn("delivery_mode", schema["staging"]["items"])
        self.assertIn("drift_bridge_mode", schema["voice_reply"]["items"])
        self.assertIn("mobile", schema)
        # rules_enabled stays on SegmentationPolicy defaults rather than _conf_schema.json
        # (enforced by test_segmentation_host_settings and test_reply_pipeline_regressions)
        self.assertNotIn("rules_enabled", schema["segmentation"]["items"])
        # Updated poke & smart_pushed & new runtime keys present with Chinese descriptions
        # and zero-surprise legacy/OFF defaults for opt-in behavioral features
        self.assertEqual(schema["poke"]["items"]["tool_max_times"]["default"], 5)
        self.assertEqual(schema["poke"]["items"]["tool_max_times"]["minimum"], 0)
        self.assertEqual(schema["poke"]["items"]["tool_max_times"]["maximum"], 50)
        self.assertEqual(schema["runtime"]["items"]["group_auto_quote_policy"]["default"], "auto")
        self.assertIn("smart_pushed", schema["runtime"]["items"]["group_auto_quote_policy"]["options"])
        for opt_in_bool in (
            "group_zone_c_temporal_elision_enabled",
            "group_laya_peer_framing_enabled",
            "group_voluntary_silence_enabled",
            "group_post_gen_freshness_gate_enabled",
            "passive_cadence_opener_diversity_enabled",
        ):
            self.assertIn(opt_in_bool, schema["runtime"]["items"], f"Missing runtime schema key: {opt_in_bool}")
            self.assertIs(schema["runtime"]["items"][opt_in_bool]["default"], False, f"{opt_in_bool} must default False")
            self.assertTrue(schema["runtime"]["items"][opt_in_bool]["description"])
            self.assertTrue(schema["runtime"]["items"][opt_in_bool]["hint"])
        for key in (
            "diary_backfill_max_days",
            "qzone_life_publish_diary_lookback_days",
        ):
            self.assertIn(key, schema["runtime"]["items"], f"Missing runtime schema key: {key}")
            self.assertTrue(schema["runtime"]["items"][key]["description"])
            self.assertTrue(schema["runtime"]["items"][key]["hint"])


if __name__ == "__main__":
    unittest.main()
