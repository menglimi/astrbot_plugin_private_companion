"""Exercise event-loop sampling and its logging contract."""

import asyncio
import logging
import sys
import threading
import time
from types import SimpleNamespace as NS
import unittest

from astrbot_host import event_loop_watchdog as wd_mod
from astrbot_host.event_loop_watchdog import (
    DEFAULT_CHECK_INTERVAL_SECONDS,
    DEFAULT_DEBUG_THRESHOLD_SECONDS,
    DEFAULT_MIN_LOG_INTERVAL_SECONDS,
    DEFAULT_STARTUP_GRACE_SECONDS,
    DEFAULT_WARN_THRESHOLD_SECONDS,
    EventLoopStallWatchdog,
    extract_blocker_stack,
)


def _capture_logger(logger_name: str) -> tuple[logging.Logger, logging.Handler, list[logging.LogRecord], int]:
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append
    log = logging.getLogger(logger_name)
    prev_level = log.level
    log.setLevel(logging.DEBUG)
    log.addHandler(handler)
    return log, handler, records, prev_level


class DaemonWatchdogStackSamplerTests(unittest.IsolatedAsyncioTestCase):
    def test_defaults_and_constructor_compatibility(self):
        wd = EventLoopStallWatchdog(name="defaults-check")
        snap = wd.snapshot()
        self.assertEqual(DEFAULT_CHECK_INTERVAL_SECONDS, 0.25)
        self.assertEqual(DEFAULT_WARN_THRESHOLD_SECONDS, 1.5)
        self.assertEqual(DEFAULT_DEBUG_THRESHOLD_SECONDS, 0.5)
        self.assertEqual(DEFAULT_MIN_LOG_INTERVAL_SECONDS, 30.0)
        self.assertEqual(DEFAULT_STARTUP_GRACE_SECONDS, 20.0)
        self.assertEqual(snap["check_interval_ms"], 250)
        self.assertEqual(snap["warn_threshold_ms"], 1500)
        self.assertEqual(snap["stall_threshold_ms"], 1500)
        self.assertEqual(snap["debug_threshold_ms"], 500)
        self.assertEqual(snap["min_log_interval_ms"], 30000)
        self.assertEqual(snap["startup_grace_ms"], 20000)

        legacy = EventLoopStallWatchdog(stall_threshold_seconds=0.8)
        self.assertEqual(legacy.snapshot()["warn_threshold_ms"], 800)
        self.assertEqual(legacy.snapshot()["debug_threshold_ms"], 500)

        with self.assertRaises(ValueError):
            EventLoopStallWatchdog(warn_threshold_seconds=1.5, stall_threshold_seconds=0.5)
        with self.assertRaises(ValueError):
            EventLoopStallWatchdog(debug_threshold_seconds=-0.1)

    async def test_daemon_captures_live_mainthread_blocking_function_before_return(self):
        stalls = []
        loop_thread_id = threading.get_ident()

        def record_stall(record):
            stalls.append((record, threading.get_ident()))

        wd = EventLoopStallWatchdog(
            name="synthetic-proof",
            check_interval_seconds=0.04,
            warn_threshold_seconds=0.15,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=0.0,
            on_stall=record_stall,
        )

        async def _innocent_sleeping_background_daemon():
            await asyncio.sleep(10.0)

        def _synthetic_blocking_culprit():
            time.sleep(0.35)

        innocent = asyncio.create_task(
            _innocent_sleeping_background_daemon(),
            name="innocent-daemon-task",
        )
        log, handler, records, prev_level = _capture_logger(wd_mod.logger.name)
        try:
            self.assertTrue(wd.start())
            await asyncio.sleep(0.06)
            _synthetic_blocking_culprit()
            unblocked_at = time.monotonic()
            await asyncio.sleep(0.08)
            await wd.stop()
        finally:
            log.removeHandler(handler)
            log.setLevel(prev_level)
            innocent.cancel()
            try:
                await innocent
            except asyncio.CancelledError:
                pass

        warnings = [r for r in records if r.levelno == logging.WARNING]
        self.assertGreaterEqual(len(warnings), 1)
        msg = warnings[0].getMessage()
        self.assertIn("事件循环卡顿告警", msg)
        self.assertIn("live_sample=yes", msg)
        self.assertIn("_synthetic_blocking_culprit", msg)
        self.assertIn("test_event_loop_watchdog.py:", msg)
        self.assertNotIn("_innocent_sleeping_background_daemon", msg)
        self.assertNotIn("innocent-daemon-task", msg)

        self.assertGreaterEqual(len(stalls), 1)
        record, callback_thread_id = stalls[0]
        self.assertEqual(callback_thread_id, loop_thread_id)
        self.assertTrue(record.sampled_live)
        self.assertLess(
            record.observed_at_monotonic,
            unblocked_at,
            "Daemon sampler must capture MainThread stack BEFORE time.sleep returns",
        )
        snap = wd.snapshot()
        self.assertFalse(snap["running"])
        self.assertFalse(snap["sampler_alive"])
        self.assertGreaterEqual(snap["stall_count"], 1)
        self.assertIn("_synthetic_blocking_culprit", snap["recent_stalls"][0]["stack"])

    async def test_sub_threshold_lag_logs_debug_only_with_zero_warnings(self):
        wd = EventLoopStallWatchdog(
            name="micro-lag-check",
            check_interval_seconds=0.02,
            warn_threshold_seconds=0.35,
            debug_threshold_seconds=0.05,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=0.0,
        )
        log, handler, records, prev_level = _capture_logger(wd_mod.logger.name)
        try:
            self.assertTrue(wd.start())
            await asyncio.sleep(0.04)
            time.sleep(0.11)  # ~90ms lag: inside [50ms, 350ms) -> DEBUG only!
            await asyncio.sleep(0.06)
            await wd.stop()
        finally:
            log.removeHandler(handler)
            log.setLevel(prev_level)

        warnings = [r for r in records if r.levelno >= logging.WARNING]
        debugs = [r for r in records if r.levelno == logging.DEBUG and "轻微抖动" in r.getMessage()]
        self.assertEqual(warnings, [])
        self.assertGreaterEqual(len(debugs), 1)
        snap = wd.snapshot()
        self.assertEqual(snap["stall_count"], 0)
        self.assertGreaterEqual(snap["debug_lag_count"], 1)
        self.assertGreaterEqual(len(snap["recent_debug_lags"]), 1)

    async def test_cooldown_and_startup_grace_enforced(self):
        # 1) Startup grace suppresses warnings during cold boot.
        grace_wd = EventLoopStallWatchdog(
            name="grace-enforce",
            check_interval_seconds=0.02,
            warn_threshold_seconds=0.06,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=5.0,
        )
        log, handler, records, prev_level = _capture_logger(wd_mod.logger.name)
        try:
            self.assertTrue(grace_wd.start())
            await asyncio.sleep(0.03)
            time.sleep(0.14)
            await asyncio.sleep(0.05)
            await grace_wd.stop()
        finally:
            log.removeHandler(handler)
            log.setLevel(prev_level)

        self.assertEqual([r for r in records if r.levelno >= logging.WARNING], [])
        self.assertGreaterEqual(grace_wd.snapshot()["startup_grace_stalls"], 1)
        self.assertEqual(grace_wd.snapshot()["stall_count"], 0)

        # 2) Cooldown suppresses second WARNING within min_log_interval_seconds.
        cool_wd = EventLoopStallWatchdog(
            name="cooldown-enforce",
            check_interval_seconds=0.02,
            warn_threshold_seconds=0.06,
            min_log_interval_seconds=60.0,
            startup_grace_seconds=0.0,
        )
        log2, handler2, records2, prev_level2 = _capture_logger(wd_mod.logger.name)
        try:
            self.assertTrue(cool_wd.start())
            await asyncio.sleep(0.03)
            time.sleep(0.13)
            await asyncio.sleep(0.06)
            time.sleep(0.13)
            await asyncio.sleep(0.06)
            await cool_wd.stop()
        finally:
            log2.removeHandler(handler2)
            log2.setLevel(prev_level2)

        warns2 = [r for r in records2 if r.levelno == logging.WARNING]
        self.assertEqual(len(warns2), 1)
        snap2 = cool_wd.snapshot()
        self.assertEqual(snap2["stall_count"], 2)
        self.assertEqual(snap2["suppressed_warn_count"], 1)

    def test_extract_blocker_stack_skips_stdlib_and_falls_back_when_pure_stdlib(self):
        frame = sys._getframe()
        app_stack = extract_blocker_stack(frame, max_frames=4)
        self.assertGreaterEqual(len(app_stack), 1)
        self.assertLessEqual(len(app_stack), 4)
        self.assertIn("test_event_loop_watchdog.py:", app_stack[0])
        self.assertIn("test_extract_blocker_stack_skips_stdlib_and_falls_back_when_pure_stdlib", app_stack[0])
        # Never leaks host drive letters or user directories.
        for item in app_stack:
            self.assertNotIn(":\\", item)

        # Pure stdlib fallback produces non-empty stack when no app frames exist.
        fake_outer = NS(f_code=NS(co_filename="<frozen importlib._bootstrap>", co_name="_load"), f_lineno=12, f_back=None)
        fake_inner = NS(f_code=NS(co_filename="/usr/lib/python3.12/asyncio/base_events.py", co_name="_run_once"), f_lineno=99, f_back=fake_outer)
        fallback = extract_blocker_stack(fake_inner, max_frames=4)
        self.assertEqual(len(fallback), 2)
        self.assertIn("asyncio/base_events.py:99(_run_once)", fallback[0])
        self.assertIn("<internal>:12(_load)", fallback[1])

    def test_default_sample_reaches_past_tracked_sqlite_frames(self):
        frame = NS(f_code=NS(co_filename="/plugin/identity_policy/personas.py", co_name="_load_route"),
                   f_lineno=268, f_back=None)
        for name in ("read_one", "execute", "execute", "_run_tracked"):
            frame = NS(f_code=NS(co_filename="/plugin/storage/runtime.py", co_name=name), f_lineno=1, f_back=frame)
        self.assertIn("identity_policy/personas.py:268(_load_route)", extract_blocker_stack(frame))
        self.assertEqual(len(extract_blocker_stack(frame, max_frames=4)), 4)
