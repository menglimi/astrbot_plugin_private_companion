"""Regression tests for EventLoopStallWatchdog stack sampling,
MainThread sync blocker offloading, and benign WARN noise hygiene.
"""

from __future__ import annotations

from tests import astrbot_data_root  # noqa: F401 - isolate SDK data root before import

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host import core_reply_segmentation as seg_mod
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
from astrbot_host.pricing_sources import PricingCatalogService
from companion_v2.diagnostics import inbound
from companion_v2.expression.style_service import ExpressionStyleService
from companion_v2.foundation.outcome import Outcome
from companion_v2.model_gateway.budget import BudgetLedger
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import (
    Amount,
    BudgetPolicy,
    RELEASE_EXPIRED,
    RELEASE_WITHOUT_USAGE,
)
from companion_v2.proactive.scheduling import ContactSchedule
from companion_v2.storage.runtime import StorageRuntime
from tests.test_main_no_reply import ENTRY
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE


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
        wd = EventLoopStallWatchdog(
            name="synthetic-proof",
            check_interval_seconds=0.04,
            warn_threshold_seconds=0.15,
            min_log_interval_seconds=0.0,
            startup_grace_seconds=0.0,
            on_stall=stalls.append,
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
        self.assertIn("test_evloop_watchdog_and_perf.py:", msg)
        self.assertNotIn("_innocent_sleeping_background_daemon", msg)
        self.assertNotIn("innocent-daemon-task", msg)

        self.assertGreaterEqual(len(stalls), 1)
        self.assertTrue(stalls[0].sampled_live)
        self.assertLess(
            stalls[0].observed_at_monotonic,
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
        self.assertIn("test_evloop_watchdog_and_perf.py:", app_stack[0])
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


class MainThreadOffloadAndFastPathTests(unittest.IsolatedAsyncioTestCase):
    def test_core_reply_segmentation_uses_func_list_without_calling_get_full_tool_set(self):
        # 1) Active tool in func_list -> True without touching get_full_tool_set()
        get_full = Mock(side_effect=AssertionError("get_full_tool_set must not be called when func_list exists"))
        mgr_active = NS(func_list=[NS(active=True)], get_full_tool_set=get_full)
        core_active = {"astrbot_context": NS(get_llm_tool_manager=lambda: mgr_active)}
        self.assertTrue(seg_mod._session_has_tools_attached(None, core_active, None))
        get_full.assert_not_called()

        # 2) Empty/inactive func_list -> still avoids get_full_tool_set()
        mgr_empty = NS(func_list=[NS(active=False)], get_full_tool_set=get_full)
        core_empty = {"astrbot_context": NS(get_llm_tool_manager=lambda: mgr_empty)}
        self.assertFalse(seg_mod._session_has_tools_attached(None, core_empty, None))
        get_full.assert_not_called()

        # 3) Custom manager without func_list/tools -> falls back safely to get_full_tool_set()
        mgr_custom = NS(get_full_tool_set=Mock(return_value=NS(empty=lambda: False)))
        core_custom = {"astrbot_context": NS(get_llm_tool_manager=lambda: mgr_custom)}
        self.assertTrue(seg_mod._session_has_tools_attached(None, core_custom, None))
        mgr_custom.get_full_tool_set.assert_called_once()

    async def test_main_video_route_short_circuits_before_reply_settings_capture(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        capture = Mock(side_effect=AssertionError("reply_settings.capture must not run on non-video turns"))
        application = NS(reply_settings=NS(capture=capture))
        plugin.staging = NS(now=lambda: NOW, session=NS(application=application))

        context = NS(
            key="ctx-non-video",
            scope=NS(kind=NS(value="group"), installation_id="inst", channel_id="g1"),
        )
        extras = {ENTRY.CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"context": context, "event_ref": "ev-no-vid"}}}
        event = NS(
            message_obj=NS(message=[], raw_message={}),
            get_extra=extras.get,
            set_extra=extras.__setitem__,
        )
        await plugin._route_core_video_to_image_provider(event)
        capture.assert_not_called()

        # When video IS present, settings capture is offloaded off the MainThread!
        loop_tid = threading.get_ident()
        capture_tids = []

        def _capture_off_loop(_ctx, _at):
            capture_tids.append(threading.get_ident())
            return {"settings": {"video_understanding_enabled": False}}

        application.reply_settings = NS(capture=_capture_off_loop)
        vid_event = NS(
            message_obj=NS(message=[NS(type="Video", url="https://example.invalid/clip.mp4")], raw_message={}),
            get_extra=extras.get,
            set_extra=extras.__setitem__,
        )
        await plugin._route_core_video_to_image_provider(vid_event)
        self.assertEqual(len(capture_tids), 1)
        self.assertNotEqual(capture_tids[0], loop_tid)

    async def test_main_peak_route_offloads_and_caches_configuration_read_by_write_epoch(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        loop_tid = threading.get_ident()
        epoch = [1]
        read_tids = []

        class _FakeStore:
            def table_write_epoch_snapshot(self, _groups):
                return (epoch[0],)

        class _FakeConfig:
            def __init__(self):
                self.store = _FakeStore()
                self.runtime = self.store

            def read(self, _actor, *, target, group_id, observed_at):
                read_tids.append(threading.get_ident())
                return Outcome.success(NS(fields={
                    "model.conversation.reply.replacement_scope": NS(value="all"),
                    "model.conversation.reply.replacement_rules": NS(value="[]"),
                }))

        application = NS(
            configuration=_FakeConfig(),
            tasks=NS(now=lambda: NOW),
        )
        plugin.staging = NS(now=lambda: NOW, session=NS(application=application), context=None)
        context = NS(
            scope=SCOPE,
            role_binding=NS(role=ROLE),
            actor=NS(binding_id="b1", binding_revision=1),
        )
        extras = {ENTRY.CORE_REPLY_CONTEXT_EXTRA: {"prepared": {"context": context, "text": "hello"}}}
        event = NS(get_extra=extras.get, set_extra=extras.__setitem__)

        # First call misses cache -> offloads read() to worker thread!
        await plugin._route_core_peak_provider(event)
        self.assertEqual(len(read_tids), 1)
        self.assertNotEqual(read_tids[0], loop_tid)

        # Second call with same epoch hits cache -> ZERO additional configuration.read() calls!
        await plugin._route_core_peak_provider(event)
        self.assertEqual(len(read_tids), 1)

        # Write epoch bump invalidates immediately -> reloads off-loop!
        epoch[0] = 2
        await plugin._route_core_peak_provider(event)
        self.assertEqual(len(read_tids), 2)
        self.assertNotEqual(read_tids[1], loop_tid)

    async def test_style_service_run_and_generate_offload_sync_work_off_main_thread(self):
        loop_tid = threading.get_ident()
        tids = {}

        svc = ExpressionStyleService.__new__(ExpressionStyleService)
        svc.closed = False
        svc._state_lock = threading.RLock()
        svc.pending = {}
        svc.committed = set()
        svc.results = {}
        svc.next_checks = {}
        svc.tasks = NS(now=lambda: NOW)
        svc.app = NS(notify=Mock())
        svc.gateway = NS(
            router=NS(profiles={"role.expression.learn": NS(max_output_tokens=1024)}),
            generate=AsyncMock(return_value=NS(
                draft=NS(text='{"summary":"ok","signals":[]}'),
                captured_output=None,
                usage_known=True,
                call_id="c1",
            )),
            ledger=NS(discard=Mock()),
        )

        context = NS(
            key="ctx-style-1",
            scope=NS(kind=NS(value="private")),
        )
        fake_policy = NS(learning_mode="habits")
        fake_job = {
            "context": context,
            "instruction": "persona",
            "policy": fake_policy,
            "material_hash": "abcdef1234567890",
            "samples": NS(samples=()),
            "sample_document": {"characters": 100},
            "existing_rules": (),
        }

        async def _guard(_ctx, _ins):
            return None

        def _prepare(_ctx, _ins, _at):
            tids["prepare"] = threading.get_ident()
            return dict(fake_job)

        def _claim_and_submit(_ctx, _wk, _rk, job, _at):
            tids["claim_and_submit"] = threading.get_ident()
            with svc._lock():
                svc.pending["task-1"] = dict(job)
            return "submitted", (0, "task-1")

        def _assemble(run, job):
            tids["assemble"] = threading.get_ident()
            req = NS(role_instruction="r", instruction="i", context=NS(materials=()))
            return req, (), 3, 4096, 128

        def _commit(run, job, output):
            tids["commit"] = threading.get_ident()
            with svc._lock():
                svc.committed.add(run.task.task_id)
            return "run-1", 0, {"invalid": 0, "signature": 0, "form": 0, "capacity": 0, "support": 0, "confidence": 0, "inserted": 0}, "present"

        def _record_outcome(_ctx, _report, _at):
            tids["record_outcome"] = threading.get_ident()

        svc.guard = _guard
        svc.prepare = _prepare
        svc._work_key = lambda _ctx: "wk-1"
        svc._claim_and_submit_sync = _claim_and_submit
        svc._assemble_request_sync = _assemble
        svc._commit_signals_sync = _commit
        svc._record_outcome = _record_outcome
        svc._degraded_ask = lambda *_args, **_kwargs: None
        svc._note_uncommitted = Mock()

        fake_run = NS(task=NS(task_id="task-1"))

        async def _runner_run(_ctx, _task_id):
            gen_res = await svc.generate(fake_run)
            self.assertEqual(gen_res.status, "succeeded")
            return Outcome.success(NS(task=NS(state="succeeded", reason=None), failure_code=None))

        svc.runner = NS(run=_runner_run)

        parsed_tids = []
        real_parse_output = __import__(
            "companion_v2.expression.style_service", fromlist=["parse_output"]
        ).parse_output

        def _spy_parse_output(*args, **kwargs):
            parsed_tids.append(threading.get_ident())
            return NS(summary="ok", signals=(), rejected_signals=())

        with patch("companion_v2.expression.style_service.parse_output", side_effect=_spy_parse_output), \
                patch("companion_v2.expression.style_service.sample_handles", return_value=set()):
            report = await svc.run(context, "persona")

        self.assertEqual(report["state"], "succeeded")
        for stage_name in ("prepare", "claim_and_submit", "assemble", "commit", "record_outcome"):
            self.assertIn(stage_name, tids)
            self.assertNotEqual(tids[stage_name], loop_tid, f"{stage_name} must run off MainThread")
        self.assertEqual(len(parsed_tids), 1)
        self.assertNotEqual(parsed_tids[0], loop_tid)

    async def test_proactive_scheduling_offloads_row_available_and_synthetic_diagnostic(self):
        loop_tid = threading.get_ident()
        tids = {}

        sched = ContactSchedule.__new__(ContactSchedule)
        sched._closed = False
        sched._advancing = False
        sched._planning = None
        sched._workers = {}
        sched._judges = {}
        sched._maintenance_contexts = {}
        sched._cursor = 0
        sched._native_cursor = 0
        sched._role_cursor = 0
        sched.tasks = NS(now=lambda: NOW)
        sched._reap_completed_workers = Mock()
        sched._dispatch_maintenance_sources = Mock()
        sched._has_extension_proactive_providers = lambda: False
        sched._note_coordinator = lambda *_args, **_kwargs: tids.setdefault("note_coordinator", threading.get_ident())
        sched._begin_tick_offload = lambda *_args: (
            "ready",
            (NOW, ({"origin_key": "k1", "role_event_only": True},), 1, 0, 0),
            (),
        )

        def _row_available(_row, _now):
            tids["row_available"] = threading.get_ident()
            return False

        sched._row_available = _row_available

        await sched.advance_async()
        self.assertIn("row_available", tids)
        self.assertNotEqual(tids["row_available"], loop_tid)
        self.assertNotEqual(tids["note_coordinator"], loop_tid)

        # synthetic_diagnostic_candidate also offloads latest_conversation off MainThread
        def _latest_conv(_ctx):
            tids["latest_conversation"] = threading.get_ident()
            return None

        sched.latest_conversation = _latest_conv
        priv_ctx = NS(key="priv-1", scope=NS(kind=NS(value="private")))
        res = await sched.synthetic_diagnostic_candidate(
            priv_ctx, "chat", at=NOW, test_id="t-1", role_instruction="be kind"
        )
        self.assertEqual(res["role_instruction"], "be kind")
        self.assertNotEqual(tids["latest_conversation"], loop_tid)

    async def test_pricing_catalog_service_offloads_decode_adapt_and_store_io(self):
        loop_tid = threading.get_ident()
        tids: dict[str, int] = {}
        payload_bytes = json.dumps({"openai": {"models": {"gpt-4o": {"cost": {"input": 2.5, "output": 10.0}}}}}).encode("utf-8")

        class _FakeResponse:
            status = 200
            headers = {"ETag": '"etag-1"'}

            class _Content:
                async def iter_chunked(self, _n):
                    yield payload_bytes

            content = _Content()

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                return False

        class _FakeSession:
            def get(self, _url, **_kwargs):
                return _FakeResponse()

        @asynccontextmanager
        async def _session_factory(_timeout):
            yield _FakeSession()

        settings_store = NS(
            read_safe=lambda: (
                tids.__setitem__("settings_read", threading.get_ident())
                or {"price_sources": {"modelsdev": {"kind": "public", "enabled": True, "url": "https://models.dev/api.json"}}}
            ),
            record_auto_sync_at=lambda _iso: tids.__setitem__("settings_write", threading.get_ident()),
        )
        catalog_store = NS(
            read_safe=lambda: (
                tids.__setitem__("catalog_read", threading.get_ident())
                or {"sources": {}}
            ),
            save_batch_results=lambda _updates, updated_at=None: tids.__setitem__("catalog_save", threading.get_ident()),
        )

        svc = PricingCatalogService(
            settings_store=settings_store,
            catalog_store=catalog_store,
            session_factory=_session_factory,
            now=lambda: NOW,
        )

        def _spy_adapt(payload, *, updated_at):
            tids["adapt_modelsdev"] = threading.get_ident()
            return []

        with patch("astrbot_host.pricing_sources.adapt_modelsdev", side_effect=_spy_adapt):
            result = await svc.sync_sources(record_daily_timestamp=True)

        self.assertEqual(result["ok_count"], 1)
        for key in ("settings_read", "catalog_read", "adapt_modelsdev", "catalog_save", "settings_write"):
            self.assertIn(key, tids)
            self.assertNotEqual(tids[key], loop_tid, f"PricingCatalogService.{key} must run off MainThread")


class BenignWarnNoiseHygieneTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        inbound.reset_reply_log()
        self.temporary = TemporaryDirectory(prefix="companion-v2-evloop-warn-hygiene-")
        self.addCleanup(self.temporary.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self.temporary.name), installation_id=INSTALLATION)
        self.addCleanup(self.runtime.close)

    def test_inbound_ledger_downgrades_message_withdrawn_to_info_and_keeps_errors_warn(self):
        ledger = inbound.InboundNoReplyLedger(self.runtime)
        log, handler, records, prev_level = _capture_logger(inbound.logger.name)
        try:
            ledger.emit(
                expectation=inbound.UNMET,
                stage="admission",
                turn="turn-withdrawn-1",
                reason_code="message_withdrawn",
                code="message_withdrawn",
                observed_at=NOW,
                channel="group",
                origin_key="origin-g1",
            )
            ledger.emit(
                expectation=inbound.UNMET,
                stage="flow",
                turn="turn-failed-1",
                reason_code="conversation_task_failed",
                code="model_transport_failed",
                observed_at=NOW,
                channel="group",
                origin_key="origin-g1",
            )
        finally:
            log.removeHandler(handler)
            log.setLevel(prev_level)

        withdrawn_recs = [r for r in records if "message_withdrawn" in r.getMessage()]
        failed_recs = [r for r in records if "model_transport_failed" in r.getMessage()]
        self.assertEqual(len(withdrawn_recs), 1)
        self.assertEqual(withdrawn_recs[0].levelno, logging.INFO)
        self.assertEqual(len(failed_recs), 1)
        self.assertEqual(failed_recs[0].levelno, logging.WARNING)

        rows = self.runtime.read_all("SELECT reason_code, code FROM inbound_no_replies ORDER BY rowid", ())
        self.assertEqual([(r["reason_code"], r["code"]) for r in rows], [
            ("message_withdrawn", "message_withdrawn"),
            ("conversation_task_failed", "model_transport_failed"),
        ])

    async def test_main_admission_message_withdrawn_emits_single_info_and_zero_warn(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(target_id="group-100", key="origin-group-100")
        plugin.staging = NS(
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            runtime=self.runtime,
            now=lambda: NOW,
            session=NS(application=None),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            group_reply_candidate=AsyncMock(return_value=Outcome.success({"admitted": True, "reason": "mention"})),
            prepare_core_reply=AsyncMock(return_value=Outcome.failed("message_withdrawn", "withdrawn during debounce")),
        )
        plugin._origin_key_for_event = lambda _event: "origin-group-100"
        plugin._group_debounce_manager = lambda: NS(
            observe=Mock(),
            reserve_group=Mock(return_value=None),
            resolve_target_policy=Mock(return_value=NS(enabled=False)),
            flush_target=Mock(),
        )

        event = NS(
            platform_meta=NS(id="qq-main", name="aiocqhttp"),
            unified_msg_origin="qq-main:GroupMessage:100",
            message_obj=NS(
                type=NS(value="GroupMessage"),
                message_id="m-withdrawn-1",
                self_id="100",
                session_id="100",
                message=[],
                message_str="hi",
                raw_message={"post_type": "message", "message_type": "group", "user_id": 200, "group_id": 100},
            ),
            message_str="hi",
            extra={},
            stop_event=Mock(),
        )
        event.get_extra = event.extra.get
        event.set_extra = event.extra.__setitem__

        inb_log, inb_h, inb_recs, inb_prev = _capture_logger(inbound.logger.name)
        main_infos: list[str] = []
        main_warns: list[str] = []

        def _cap_info(msg, *args, **_kwargs):
            main_infos.append(msg % args if args else str(msg))

        def _cap_warn(msg, *args, **_kwargs):
            main_warns.append(msg % args if args else str(msg))

        try:
            with patch.object(ENTRY, "is_notice_event", return_value=False), \
                    patch.object(ENTRY, "competing_command_handler", return_value=None), \
                    patch.object(ENTRY, "receive_group_llm_command", AsyncMock(return_value=None)), \
                    patch.object(ENTRY, "suppress_default_reply") as suppress_mock, \
                    patch.object(ENTRY.logger, "info", side_effect=_cap_info), \
                    patch.object(ENTRY.logger, "warning", side_effect=_cap_warn):
                await plugin.receive_companion_message(event)
        finally:
            inb_log.removeHandler(inb_h)
            inb_log.setLevel(inb_prev)

        suppress_mock.assert_called_once_with(event)
        withdrawn_warns = (
            [m for m in main_warns if "message_withdrawn" in m]
            + [r.getMessage() for r in inb_recs if r.levelno >= logging.WARNING and "message_withdrawn" in r.getMessage()]
        )
        withdrawn_infos = (
            [m for m in main_infos if "message_withdrawn" in m]
            + [r.getMessage() for r in inb_recs if r.levelno == logging.INFO and "message_withdrawn" in r.getMessage()]
        )
        self.assertEqual(withdrawn_warns, [], "message_withdrawn must not emit WARN")
        self.assertEqual(len(withdrawn_infos), 1, "message_withdrawn must emit a single concise INFO line")
        row = self.runtime.read_one("SELECT reason_code, code FROM inbound_no_replies", ())
        self.assertIsNotNone(row)
        self.assertEqual((row["reason_code"], row["code"]), ("message_withdrawn", "message_withdrawn"))

    def test_budget_release_logs_info_for_normal_no_usage_and_warn_for_anomalies(self):
        ledger = BudgetLedger(self.runtime, BudgetPolicy(*(Amount(10000, 10000) for _ in range(5))))
        seed_conn = sqlite3.connect(self.runtime.database_path)
        try:
            seed_conn.execute("PRAGMA foreign_keys = OFF")
            seed_conn.execute(
                """INSERT INTO model_budget_accounts (account_key, policy_hash, token_limit, cost_limit,
                    held_tokens, held_cost, spent_tokens, spent_cost)
                   VALUES ('acct-1', 'policy-hash', 10000, 10000, 300, 30, 0, 0)"""
            )
            for idx, cid in enumerate(("call-normal", "call-interrupted", "call-failed", "call-expired"), start=1):
                seed_conn.execute(
                    """INSERT INTO model_calls (call_id, task_id, attempt_id, position, state, provider_json,
                        reserved_tokens, reserved_cost, actual_tokens, actual_cost, receipt_ref,
                        started_at, finished_at, latency_ms)
                       VALUES (?, ?, ?, 0, 'unknown', '{"provider":"p1"}', 50, 5, NULL, NULL, NULL,
                               '2026-10-05T00:00:00+00:00', '2026-10-05T00:00:05+00:00', 120.0)""",
                    (cid, f"task-{idx}", f"attempt-{idx}"),
                )
                seed_conn.execute(
                    "INSERT INTO model_call_accounts (call_id, account_key) VALUES (?, 'acct-1')",
                    (cid,),
                )
            seed_conn.execute(
                """INSERT INTO model_call_failures (call_id, code, observed_at)
                   VALUES ('call-interrupted', ?, '2026-10-05T00:00:05+00:00')""",
                (ModelFailure.INTERRUPTED.value,),
            )
            seed_conn.execute(
                """INSERT INTO model_call_failures (call_id, code, observed_at)
                   VALUES ('call-failed', 'provider_request_failed', '2026-10-05T00:00:05+00:00')"""
            )
            seed_conn.commit()
        finally:
            seed_conn.close()

        log, handler, records, prev_level = _capture_logger("companion_v2.model_gateway.budget")
        try:
            ledger.release("call-normal", reason=RELEASE_WITHOUT_USAGE, observed_at=NOW)
            ledger.release("call-interrupted", reason=RELEASE_WITHOUT_USAGE, observed_at=NOW)
            ledger.release("call-failed", reason=RELEASE_WITHOUT_USAGE, observed_at=NOW)
            ledger.release("call-expired", reason=RELEASE_EXPIRED, observed_at=NOW)
        finally:
            log.removeHandler(handler)
            log.setLevel(prev_level)

        by_call = {
            cid: [r for r in records if f"call={cid}" in r.getMessage()]
            for cid in ("call-normal", "call-interrupted", "call-failed", "call-expired")
        }
        self.assertEqual([r.levelno for r in by_call["call-normal"]], [logging.INFO])
        self.assertEqual([r.levelno for r in by_call["call-interrupted"]], [logging.INFO])
        self.assertEqual([r.levelno for r in by_call["call-failed"]], [logging.WARNING])
        self.assertEqual([r.levelno for r in by_call["call-expired"]], [logging.WARNING])


if __name__ == "__main__":
    unittest.main()
