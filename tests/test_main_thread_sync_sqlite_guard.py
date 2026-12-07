"""Regression tests for the opt-in main-thread synchronous SQLite guard."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from companion_v2.storage.runtime import (
    SYNC_SQLITE_GUARD_ENV_VAR,
    StorageRuntime,
    guard_main_thread_sync_sqlite,
)

INSTALLATION_ID = "guard-test-installation"


class MainThreadSyncSqliteGuardSyncTests(unittest.TestCase):
    """Pure synchronous calls without a running asyncio loop must always pass."""

    def test_sync_startup_without_running_event_loop_is_always_allowed(self) -> None:
        with TemporaryDirectory(prefix="sync-sqlite-guard-sync-") as temporary:
            with StorageRuntime.open_configuration(
                data_root=Path(temporary),
                installation_id=INSTALLATION_ID,
            ) as runtime:
                with guard_main_thread_sync_sqlite("raise"):
                    self.assertEqual(runtime.read_one("SELECT 1", ())[0], 1)
                    self.assertEqual(len(runtime.read_all("SELECT 1", ())), 1)
                    with runtime.read_snapshot() as conn:
                        self.assertEqual(conn.execute("SELECT 2").fetchone()[0], 2)
                    with runtime.transaction() as conn:
                        conn.execute(
                            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                            ("guard.startup", "ok"),
                        )
                    self.assertEqual(len(runtime.checkpoint_passive()), 3)

    def test_invalid_mode_is_rejected_fail_closed(self) -> None:
        with self.assertRaises(ValueError):
            with guard_main_thread_sync_sqlite("strict"):
                pass


class MainThreadSyncSqliteGuardAsyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(prefix="sync-sqlite-guard-async-")
        self.addCleanup(temporary.cleanup)
        self.runtime = StorageRuntime.open_configuration(
            data_root=Path(temporary.name),
            installation_id=INSTALLATION_ID,
        )
        self.addCleanup(self.runtime.close)

    async def test_default_off_mode_is_non_intrusive(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(SYNC_SQLITE_GUARD_ENV_VAR, None)
            with self.assertNoLogs("companion_v2.storage.runtime", level="WARNING"):
                self.assertEqual(self.runtime.read_one("SELECT 1", ())[0], 1)
                self.assertEqual(len(self.runtime.read_all("SELECT 1", ())), 1)
                with self.runtime.read_snapshot() as conn:
                    self.assertEqual(conn.execute("SELECT 1").fetchone()[0], 1)
                with self.runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("guard.off", "ok"),
                    )

    async def test_warn_mode_logs_structured_warning_with_caller_and_stack(self) -> None:
        def helper_sync_read():
            return self.runtime.read_one("SELECT 42", ())

        with guard_main_thread_sync_sqlite("warn"):
            with self.assertLogs("companion_v2.storage.runtime", level="WARNING") as captured:
                row = helper_sync_read()
        self.assertEqual(row[0], 42)
        self.assertEqual(len(captured.output), 1)
        line = captured.output[0]
        self.assertIn("V2 SQLite main-thread sync guard", line)
        self.assertIn("mode=warn", line)
        self.assertIn("operation=read_one", line)
        self.assertIn("test_main_thread_sync_sqlite_guard.py:", line)
        self.assertIn("helper_sync_read", line)
        self.assertIn("stack=", line)
        self.assertIn("sql='SELECT 42'", line)

    async def test_raise_mode_blocks_sync_entries_on_main_loop_with_caller_details(self) -> None:
        with guard_main_thread_sync_sqlite("raise"):
            with self.assertRaises(RuntimeError) as read_one_err:
                self.runtime.read_one("SELECT 1", ())
            self.assertIn("read_one", str(read_one_err.exception))
            self.assertIn("test_main_thread_sync_sqlite_guard.py:", str(read_one_err.exception))

            with self.assertRaises(RuntimeError) as read_all_err:
                self.runtime.read_all("SELECT 1", ())
            self.assertIn("read_all", str(read_all_err.exception))

            with self.assertRaises(RuntimeError) as snapshot_err:
                with self.runtime.read_snapshot():
                    pass
            self.assertIn("read_snapshot", str(snapshot_err.exception))

            with self.assertRaises(RuntimeError) as ro_snapshot_err:
                with self.runtime.read_only_snapshot():
                    pass
            self.assertIn("read_snapshot", str(ro_snapshot_err.exception))

            with self.assertRaises(RuntimeError) as tx_err:
                with self.runtime.transaction():
                    pass
            self.assertIn("transaction", str(tx_err.exception))

            with self.assertRaises(RuntimeError) as ckpt_err:
                self.runtime.checkpoint_passive()
            self.assertIn("checkpoint_passive", str(ckpt_err.exception))

    async def test_offloaded_worker_thread_calls_are_allowed_under_raise_mode(self) -> None:
        with guard_main_thread_sync_sqlite("raise"):
            row = await asyncio.to_thread(self.runtime.read_one, "SELECT 7", ())
            self.assertEqual(row[0], 7)

            async_row = await self.runtime.read_one_async("SELECT 8", ())
            self.assertEqual(async_row[0], 8)

            async_rows = await self.runtime.read_all_async("SELECT 9", ())
            self.assertEqual(async_rows[0][0], 9)

            def write_on_worker() -> str:
                with self.runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO runtime_metadata(key, value) VALUES (?, ?)",
                        ("guard.worker", "saved"),
                    )
                with self.runtime.read_snapshot() as conn:
                    return conn.execute(
                        "SELECT value FROM runtime_metadata WHERE key = ?",
                        ("guard.worker",),
                    ).fetchone()[0]

            saved = await self.runtime.run_read_async(write_on_worker)
            self.assertEqual(saved, "saved")

            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                pooled = await loop.run_in_executor(pool, self.runtime.read_one, "SELECT 11", ())
            self.assertEqual(pooled[0], 11)

    async def test_env_var_configuration_and_context_manager_override_precedence(self) -> None:
        with patch.dict(os.environ, {SYNC_SQLITE_GUARD_ENV_VAR: " RAISE "}, clear=False):
            with self.assertRaises(RuntimeError):
                self.runtime.read_one("SELECT 1", ())

            # Context manager overrides the environment variable and cleanly restores it.
            with guard_main_thread_sync_sqlite("off"):
                self.assertEqual(self.runtime.read_one("SELECT 1", ())[0], 1)

            with self.assertRaises(RuntimeError):
                self.runtime.read_one("SELECT 1", ())

        with patch.dict(os.environ, {SYNC_SQLITE_GUARD_ENV_VAR: "warn"}, clear=False):
            with self.assertLogs("companion_v2.storage.runtime", level="WARNING") as captured:
                self.assertEqual(self.runtime.read_one("SELECT 5", ())[0], 5)
            self.assertIn("operation=read_one", captured.output[0])

        with patch.dict(os.environ, {SYNC_SQLITE_GUARD_ENV_VAR: "unknown-value"}, clear=False):
            with self.assertNoLogs("companion_v2.storage.runtime", level="WARNING"):
                self.assertEqual(self.runtime.read_one("SELECT 6", ())[0], 6)


if __name__ == "__main__":
    unittest.main()
