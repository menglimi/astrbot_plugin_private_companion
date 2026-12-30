"""Tests for cancellation-safe run_sync_work_shielded, pool semaphore gating,
4C4G (<6 GiB / low-IO) SQLite mmap=0 + background PASSIVE checkpoint, and AST regression gate."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from companion_v2.foundation.async_work import (
    run_sqlite_work_shielded,
    run_sync_work_shielded,
    sync_io_semaphore,
)
from companion_v2.storage.sqlite_tuning import (
    BackgroundPassiveCheckpointer,
    apply_sidecar_pragmas,
    tuning_profile,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

# Direct blocking SQLite / disk IO calls forbidden directly inside hardened async def bodies.
_FORBIDDEN_DIRECT_SYNC_ATTRS = frozenset({
    "transaction",
    "read_one",
    "read_all",
    "read_text",
    "write_text",
    "continuation_status",
    "evaluate_air_guard",
})

_GUARDED_ASYNC_MODULES = (
    "astrbot_host/group_reply_api.py",
    "astrbot_host/reply_api.py",
    "astrbot_host/soul_api.py",
    "astrbot_host/native_extensions/service.py",
    "astrbot_host/native_extensions/scheduled_authoring.py",
    "companion_v2/memory/reflection.py",
    "companion_v2/memory/scheduling.py",
    "companion_v2/role_work/life/management.py",
)


def _find_direct_sync_io_in_async_defs(rel_path: str) -> list[str]:
    """Return AST violations where an async def directly invokes blocking SQLite/file IO
    (excluding nested sync helper ``def`` closures intended for worker-thread offload)."""
    source = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source, filename=rel_path)
    violations: list[str] = []

    class _DirectAsyncVisitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.async_fn: str | None = None

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            prev = self.async_fn
            self.async_fn = node.name
            for stmt in node.body:
                self.visit(stmt)
            self.async_fn = prev

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            # Nested synchronous closures passed to run_sync_work_shielded / to_thread
            # execute on a worker thread, not the event loop.
            return

        def visit_Call(self, node: ast.Call) -> None:
            if self.async_fn is not None and isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                if attr in _FORBIDDEN_DIRECT_SYNC_ATTRS:
                    line_text = lines[node.lineno - 1] if 1 <= node.lineno <= len(lines) else ""
                    if "# sync-io-ok:" not in line_text:
                        violations.append(f"{rel_path}:{node.lineno} async def {self.async_fn} directly calls .{attr}()")
            self.generic_visit(node)

    _DirectAsyncVisitor().visit(tree)
    return violations


class AsyncOffloadAndSqliteTuningTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_sync_work_shielded_holds_caller_lock_until_worker_exits_on_cancel(self):
        lock = asyncio.Lock()
        started = threading.Event()
        release = threading.Event()
        events: list[str] = []

        def slow_sync_write():
            events.append("worker_start")
            started.set()
            release.wait(timeout=2.0)
            time.sleep(0.04)
            events.append("worker_done")
            return "ok"

        async def guarded_caller():
            async with lock:
                try:
                    return await run_sync_work_shielded(slow_sync_write)
                finally:
                    events.append("lock_release")

        task = asyncio.create_task(guarded_caller())
        await asyncio.to_thread(started.wait, 2.0)
        task.cancel()
        await asyncio.sleep(0.02)
        # While worker is still running, caller MUST still hold the lock!
        self.assertTrue(lock.locked())
        self.assertEqual(events, ["worker_start"])
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        # Worker completed strictly BEFORE lock was released!
        self.assertEqual(events, ["worker_start", "worker_done", "lock_release"])
        self.assertFalse(lock.locked())

    async def test_run_sqlite_work_shielded_caps_concurrency_by_semaphore(self):
        active = 0
        peak = 0
        mu = threading.Lock()

        def work():
            nonlocal active, peak
            with mu:
                active += 1
                peak = max(peak, active)
            time.sleep(0.04)
            with mu:
                active -= 1
            return True

        results = await asyncio.gather(*(run_sqlite_work_shielded(work, limit=2) for _ in range(6)))
        self.assertEqual(results, [True] * 6)
        self.assertLessEqual(peak, 2)
        self.assertIs(sync_io_semaphore(2), sync_io_semaphore(2))

    def test_4c4g_and_low_io_sqlite_profiles_disable_mmap_and_enable_passive_bg_checkpoint(self):
        # Tencent Cloud 4C4G reports ~3.6 GiB usable RAM (< 6 GiB threshold)
        p_36g = tuning_profile(int(3.6 * 1024**3), cpu_count=4)
        self.assertEqual(p_36g.mmap_size, 0)
        self.assertEqual(p_36g.sidecar_mmap_size, 0)
        self.assertEqual(p_36g.wal_autocheckpoint, 0)
        self.assertEqual(p_36g.busy_timeout_ms, 8000)

        p_low_io = tuning_profile(16 * 1024**3, cpu_count=8, low_io=True)
        self.assertEqual(p_low_io.tier, "low_io")
        self.assertEqual(p_low_io.mmap_size, 0)
        self.assertEqual(p_low_io.sidecar_mmap_size, 0)
        self.assertEqual(p_low_io.reader_pool_size, 3)

        p_high = tuning_profile(8 * 1024**3, cpu_count=8)
        self.assertGreater(p_high.mmap_size, 0)

        with TemporaryDirectory(prefix="wal-bg-") as tmp:
            db_path = Path(tmp) / "sidecar.sqlite3"
            conn = sqlite3.connect(str(db_path))
            try:
                apply_sidecar_pragmas(conn, profile=p_36g, enable_wal=True, db_path=db_path)
                self.assertEqual(conn.execute("PRAGMA mmap_size").fetchone()[0], 0)
                self.assertEqual(conn.execute("PRAGMA wal_autocheckpoint").fetchone()[0], 0)
                self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 8000)
                conn.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, body TEXT)")
                conn.execute("INSERT INTO t(body) VALUES ('hello-4c4g')")
                conn.commit()
            finally:
                conn.close()

            worker_threads: set[int] = set()
            main_ident = threading.get_ident()
            checkpointer = BackgroundPassiveCheckpointer(db_path, interval_seconds=60.0, profile=p_36g)
            orig_run_once = checkpointer.run_once

            def _tracked():
                worker_threads.add(threading.get_ident())
                return orig_run_once()

            checkpointer.run_once = _tracked  # type: ignore[method-assign]
            checkpointer.start()
            try:
                checkpointer.request_checkpoint()
                deadline = time.monotonic() + 3.0
                while checkpointer.runs < 1 and time.monotonic() < deadline:
                    time.sleep(0.02)
            finally:
                checkpointer.stop()

            self.assertGreaterEqual(checkpointer.runs, 1)
            self.assertTrue(worker_threads)
            self.assertNotIn(main_ident, worker_threads, "PASSIVE checkpoint must execute off main thread")

            # Concurrently deleted DB opened via mode=rw URI MUST fail cleanly without creating a 0-byte ghost file
            deleted_path = Path(tmp) / "ghost_never_created.sqlite3"
            self.assertFalse(deleted_path.exists())
            ghost_cp = BackgroundPassiveCheckpointer(deleted_path, interval_seconds=60.0, profile=p_36g)
            self.assertEqual(ghost_cp.run_once(), (1, -1, -1))
            self.assertFalse(deleted_path.exists(), "mode=rw URI must never create a 0-byte ghost database")

            # Main StorageRuntime must also apply busy_timeout_ms=8000 on 4C4G profile (writer + reader pool + hot apply)
            from unittest.mock import patch
            from companion_v2.storage import runtime as runtime_mod
            with patch.object(runtime_mod, "active_sqlite_tuning_profile", return_value=p_36g):
                rt_4c4g = runtime_mod.StorageRuntime.open(
                    data_root=Path(tmp) / "main_4c4g",
                    installation_id="inst-busy-timeout",
                )
            try:
                with rt_4c4g.transaction() as wconn:
                    self.assertEqual(wconn.execute("PRAGMA busy_timeout").fetchone()[0], 8000)
                with rt_4c4g.read_snapshot() as rconn:
                    self.assertEqual(rconn.execute("PRAGMA busy_timeout").fetchone()[0], 8000)
                rt_4c4g.apply_tuning_profile(p_high)
                with rt_4c4g.transaction() as wconn2:
                    self.assertEqual(wconn2.execute("PRAGMA busy_timeout").fetchone()[0], int(p_high.busy_timeout_ms))
            finally:
                rt_4c4g.close()

    def test_ast_regression_gate_forbids_direct_sync_sqlite_or_file_io_in_hardened_async_modules(self):
        all_violations: list[str] = []
        checked = 0
        for rel_path in _GUARDED_ASYNC_MODULES:
            if (REPO_ROOT / rel_path).exists():
                checked += 1
                all_violations.extend(_find_direct_sync_io_in_async_defs(rel_path))
        self.assertGreaterEqual(checked, 5)
        self.assertEqual(all_violations, [], "\n".join(all_violations))

    def test_multi_session_prepare_group_uses_shielded_offload_not_direct_sync_guards(self):
        src = (REPO_ROOT / "astrbot_host/multi_session.py").read_text(encoding="utf-8")
        self.assertIn("_evaluate_group_admission_sync", src)
        self.assertIn("_evaluate_group_guards_sync", src)
        self.assertIn("run_sqlite_work_shielded", src)


if __name__ == "__main__":
    unittest.main()
