"""Targeted regression tests for startup & runtime [WARN] hygiene (F1-1, F1-2, F1-4, F1-5)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import importlib.util
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.extension_bus import (
    CompanionExtensionBus,
    WORLD_GLOBE_LKG_TTL_SECONDS,
)
from astrbot_host.private_semantic_debounce import LayaTurnCompleteness
import companion_v2.adapters.astrbot.native as astrbot_native
from companion_v2.adapters.astrbot.native import HostAccount
from companion_v2.execution.models import TaskError, TaskResult
from companion_v2.foundation.outcome import Outcome
from companion_v2.model_gateway.budget import (
    NO_USAGE_RELEASE_LOG_INTERVAL_SECONDS,
    _reset_release_log_state,
)
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import (
    Amount,
    ProviderResponse,
    RELEASE_EXPIRED,
    RELEASE_WITHOUT_USAGE,
    is_released,
)

from tests.test_model_gateway import ModelFixture
from tests.test_notice_event_and_startup_retry import _build_main_import_stubs


ROOT = Path(__file__).resolve().parents[1]
HAS_ASTRBOT = importlib.util.find_spec("astrbot") is not None


class F11NativeVersionContractTests(unittest.TestCase):
    def test_astrbot_4_30_series_is_reviewed_and_silent(self):
        self.assertIn("4.30.4", astrbot_native.SUPPORTED_VERSIONS)
        self.assertIn("4.30.5", astrbot_native.SUPPORTED_VERSIONS)
        self.assertIn("4.30", astrbot_native.VERIFIED_SERIES)
        for version in ("4.30.0", "4.30.1", "4.30.4", "4.30.5", "4.30.9", "4.30.4-rc.1"):
            with self.subTest(version=version):
                astrbot_native._REPORTED_UNVERIFIED.discard(version)
                with self.assertNoLogs("companion_v2.adapters.astrbot.native", level="WARNING"):
                    astrbot_native.check_version(version)

    def test_unreviewed_4_31_still_emits_single_warning_listing_reviewed_releases(self):
        version = "4.31.0"
        astrbot_native._REPORTED_UNVERIFIED.discard(version)
        try:
            with self.assertLogs("companion_v2.adapters.astrbot.native", level="WARNING") as captured:
                astrbot_native.check_version(version)
                astrbot_native.check_version(version)
            self.assertEqual(len(captured.records), 1)
            msg = captured.records[0].getMessage()
            self.assertIn("4.31.0", msg)
            self.assertIn("4.30.4", msg)
            self.assertIn("4.30.5", msg)
            self.assertIn("loading anyway", msg)
        finally:
            astrbot_native._REPORTED_UNVERIFIED.discard(version)


class F12StartupColdBootGraceTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        pkg_name, plugin_logger, stubs = _build_main_import_stubs()
        cls.plugin_logger = plugin_logger
        msg_mod = ModuleType("astrbot.core.message")
        msg_comp = ModuleType("astrbot.core.message.components")
        for name in ("At", "Face", "Image", "Plain", "Record", "Reply", "Video", "File", "Forward"):
            setattr(msg_comp, name, type(name, (), {}))
        msg_res = ModuleType("astrbot.core.message.message_event_result")
        msg_res.MessageChain = list
        stubs.setdefault("astrbot.core.message", msg_mod)
        stubs.setdefault("astrbot.core.message.components", msg_comp)
        stubs.setdefault("astrbot.core.message.message_event_result", msg_res)
        stubs.setdefault(pkg_name + ".astrbot_host.telegram_private_media", NS(restore_voice_caption=lambda *_a, **_kw: None))
        cls.enterClassContext(patch.dict(sys.modules, stubs))
        spec = importlib.util.spec_from_file_location(pkg_name + ".main", ROOT / "main.py")
        entry = importlib.util.module_from_spec(spec)
        cls.enterClassContext(patch.dict(sys.modules, {spec.name: entry}))
        spec.loader.exec_module(entry)
        cls.ENTRY = entry

    def _new_plugin(self, staging, *, constructed_at: float = 100.0):
        plugin = self.ENTRY.PrivateCompanionV2StagingPlugin.__new__(
            self.ENTRY.PrivateCompanionV2StagingPlugin
        )
        plugin.config = {}
        plugin._host_start_task = None
        plugin._session_settings_warm_task = None
        plugin._automatic_backup = NS()
        plugin._qzone_life_publisher = NS()
        plugin._qzone_credential_watch = None
        plugin._dsh_tasks = None
        plugin._private_debounce = NS()
        plugin._startup_failure_key = None
        plugin._startup_failure_at = 0.0
        plugin._constructed_at = constructed_at
        plugin.staging = staging
        return plugin

    async def test_load_existing_provider_unavailable_within_grace_logs_info_only_and_recovers(self):
        now = [100.5]
        staging = NS(
            settings=NS(enabled=True),
            _terminated=False,
            _accepting=False,
            session=None,
            startup_readiness=Mock(return_value=None),
            load_existing=AsyncMock(side_effect=(
                Outcome.failed(
                    "host_provider_unavailable",
                    "phase=provider_lookup: configured text provider not loaded yet (loaded_text_providers=0)",
                ),
                Outcome.failed(
                    "host_provider_unavailable",
                    "phase=provider_lookup: configured text provider not loaded yet (loaded_text_providers=0)",
                ),
                Outcome.success({"loaded": True}),
            )),
            start=AsyncMock(return_value=Outcome.success({"state": "running"})),
        )
        plugin = self._new_plugin(staging, constructed_at=100.0)
        plugin._startup_monotonic_now = lambda: now[0]

        async def _advance_sleep(_delay):
            now[0] += 1.0

        with patch.object(self.ENTRY, "warm_session_settings", new=AsyncMock()), \
                patch.object(asyncio, "sleep", side_effect=_advance_sleep), \
                self.assertLogs(self.plugin_logger.name, level="INFO") as captured:
            await plugin.initialize()
            self.assertIsNotNone(plugin._host_start_task)
            await asyncio.wait_for(plugin._host_start_task, timeout=3)

        warn_records = [rec for rec in captured.records if rec.levelno >= logging.WARNING]
        info_messages = [rec.getMessage() for rec in captured.records if rec.levelno == logging.INFO]
        self.assertEqual(warn_records, [])
        self.assertEqual(staging.load_existing.await_count, 3)
        staging.start.assert_awaited_once()
        self.assertIsNone(plugin._startup_failure_key)
        self.assertTrue(
            any(
                "等待宿主模型提供方就绪后自动载入" in msg
                and "host_provider_unavailable" in msg
                and "phase=provider_lookup" in msg
                for msg in info_messages
            ),
            info_messages,
        )

    async def test_load_existing_escalates_to_warning_after_grace_window_expires(self):
        now = [100.5]
        staging = NS(
            settings=NS(enabled=True),
            _terminated=False,
            _accepting=False,
            session=None,
            startup_readiness=Mock(return_value=None),
            load_existing=AsyncMock(side_effect=(
                Outcome.failed(
                    "host_provider_unavailable",
                    "phase=provider_lookup: configured text provider not loaded yet (loaded_text_providers=0)",
                ),
                Outcome.failed(
                    "host_provider_unavailable",
                    "phase=provider_lookup: configured text provider not loaded yet (loaded_text_providers=0)",
                ),
                Outcome.failed(
                    "host_provider_unavailable",
                    "phase=provider_lookup: configured text provider not loaded yet (loaded_text_providers=0)",
                ),
                Outcome.success({"loaded": True}),
            )),
            start=AsyncMock(return_value=Outcome.success({"state": "running"})),
        )
        plugin = self._new_plugin(staging, constructed_at=100.0)
        plugin._startup_monotonic_now = lambda: now[0]

        async def _jump_past_grace(_delay):
            now[0] += 16.0

        with patch.object(self.ENTRY, "warm_session_settings", new=AsyncMock()), \
                patch.object(asyncio, "sleep", side_effect=_jump_past_grace), \
                self.assertLogs(self.plugin_logger.name, level="INFO") as captured:
            await plugin.initialize()
            self.assertIsNotNone(plugin._host_start_task)
            await asyncio.wait_for(plugin._host_start_task, timeout=3)

        info_messages = [rec.getMessage() for rec in captured.records if rec.levelno == logging.INFO]
        warn_messages = [rec.getMessage() for rec in captured.records if rec.levelno >= logging.WARNING]
        self.assertTrue(any("等待宿主模型提供方就绪后自动载入" in msg for msg in info_messages), info_messages)
        self.assertEqual(len(warn_messages), 1, warn_messages)
        self.assertIn("已固定 profile 加载失败", warn_messages[0])
        self.assertIn("host_provider_unavailable", warn_messages[0])
        self.assertIn("phase=provider_lookup", warn_messages[0])

    async def test_non_retryable_load_existing_failure_warns_immediately_even_during_grace(self):
        staging = NS(
            settings=NS(enabled=True),
            _terminated=False,
            _accepting=False,
            session=None,
            startup_readiness=Mock(return_value=None),
            load_existing=AsyncMock(return_value=Outcome.failed("host_binding_changed", "binding changed")),
            start=AsyncMock(),
        )
        plugin = self._new_plugin(staging, constructed_at=100.0)
        plugin._startup_monotonic_now = lambda: 100.2

        with patch.object(self.ENTRY, "warm_session_settings", new=AsyncMock()), \
                self.assertLogs(self.plugin_logger.name, level="WARNING") as captured:
            await plugin.initialize()

        self.assertIsNone(plugin._host_start_task)
        self.assertTrue(any("host_binding_changed" in rec.getMessage() for rec in captured.records))


@unittest.skipUnless(HAS_ASTRBOT, "requires AstrBot runtime dependencies")
class F12MultiControllerDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_multi_controller_failure_and_probe_include_phase_without_leaking_secrets(self):
        from astrbot_host.multi_controller import AstrBotMultiController
        secret_key = "sk-super-secret-do-not-leak-99999"
        secret_url = "https://secret-relay.example.invalid/v1"
        fake_provider = NS(api_key=secret_key, base_url=secret_url)
        fake_context = NS(
            get_all_providers=lambda: [fake_provider],
            get_platform_inst=lambda _pid: None,
            persona_manager=NS(get_persona_v3_by_id=lambda _pid: {"name": "p1", "prompt": "hi"}),
        )
        with TemporaryDirectory(prefix="companion-v2-f12-") as tmp:
            controller = AstrBotMultiController(
                fake_context,
                {},
                Path(tmp),
                native_types=NS(
                    version="4.30.4",
                    event=object,
                    text_provider=int,
                    session_persona_override_lookup=None,
                    persona_snapshot_lookup=None,
                    persona_selection_lookup=None,
                ),
            )
            fake_settings = NS(
                installation_id="inst-f12",
                personas=(),
                accounts=(HostAccount("qq-main", "100", "bot-1"),),
                all_targets=(),
                targets=(),
                common=NS(provider_id="my-secret-provider", additional_providers=()),
                binding_contract={},
                fingerprint="fp-1",
            )
            # Case 1: provider not loaded yet (None)
            with patch("astrbot_host.multi_controller.refresh_persona_mapping_cache", new=AsyncMock()), \
                    patch("astrbot_host.multi_controller.get_live_provider", return_value=None):
                try:
                    await controller._probe(
                        fake_settings,
                        include_conversations=False,
                        include_window_personas=False,
                    )
                    self.fail("Expected TaskError for missing live provider")
                except TaskError as err:
                    outcome = controller._failure(err, operation="load_existing")
            self.assertEqual(outcome.failure.code, "host_provider_unavailable")
            self.assertIn("phase=provider_lookup", outcome.failure.reason)
            self.assertIn("loaded_text_providers=1", outcome.failure.reason)
            self.assertNotIn(secret_key, outcome.failure.reason)
            self.assertNotIn(secret_url, outcome.failure.reason)

            # Case 2: provider object present but fails native_text_provider check
            with patch("astrbot_host.multi_controller.refresh_persona_mapping_cache", new=AsyncMock()), \
                    patch("astrbot_host.multi_controller.get_live_provider", return_value=fake_provider), \
                    patch("astrbot_host.multi_controller.native_text_provider", return_value=False):
                try:
                    await controller._probe(
                        fake_settings,
                        include_conversations=False,
                        include_window_personas=False,
                    )
                    self.fail("Expected TaskError for unverified adapter")
                except TaskError as err:
                    outcome = controller._failure(err, operation="load_existing")
            self.assertEqual(outcome.failure.code, "host_provider_unavailable")
            self.assertIn("phase=provider_adapter", outcome.failure.reason)
            self.assertIn("adapter_type=", outcome.failure.reason)
            self.assertNotIn(secret_key, outcome.failure.reason)
            self.assertNotIn(secret_url, outcome.failure.reason)


class F14WorldGlobeLkgFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_lkg_fallback_on_timeout_downgrades_first_timeout_and_rate_limits_warn(self):
        self.assertEqual(WORLD_GLOBE_LKG_TTL_SECONDS, 60.0)
        bus = CompanionExtensionBus()
        now = [1000.0]
        mode = ["ok"]

        async def _telemetry(_req):
            if mode[0] == "ok":
                return {
                    "primary": {"label": "海港站", "lat": 35.1, "lon": 120.2},
                    "updated_at": "2026-12-11T03:00:00Z",
                }
            if mode[0] == "timeout":
                raise asyncio.TimeoutError()
            raise RuntimeError("boom")

        bus.register_ui_extension_card({
            "id": "world_ext",
            "title": "世界观测",
            "route": "/#/plugin-view/world_ext/main",
            "furniture": {"kind": "world_globe", "model": "globe"},
            "get_telemetry": _telemetry,
        })
        try:
            with patch("astrbot_host.extension_bus.time.monotonic", side_effect=lambda: now[0]):
                # 1. Fresh fetch populates cache + LKG
                first = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertTrue(first["connected"])
                self.assertEqual(first["telemetry"]["primary"]["label"], "海港站")
                self.assertNotIn("stale", first)

                # 2. Advance past 10s cache TTL (still inside 60s LKG TTL); first transient timeout -> DEBUG only, returns LKG!
                now[0] = 1020.0
                mode[0] = "timeout"
                with self.assertLogs("astrbot_host.extension_bus", level="DEBUG") as cap1:
                    res_t1 = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertFalse(any(r.levelno >= logging.WARNING for r in cap1.records), cap1.output)
                self.assertTrue(res_t1["connected"])
                self.assertTrue(res_t1["stale"])
                self.assertTrue(res_t1["degraded"])
                self.assertEqual(res_t1["fallback_reason"], "timeout")
                self.assertAlmostEqual(res_t1["lkg_age_seconds"], 20.0, places=2)
                self.assertEqual(res_t1["telemetry"]["primary"]["label"], "海港站")

                # 3. Second consecutive timeout -> emits 1 rate-limited WARN, still serves LKG
                now[0] = 1025.0
                with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as cap2:
                    res_t2 = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertEqual(len(cap2.records), 1)
                self.assertIn("repeated timeout", cap2.records[0].getMessage())
                self.assertTrue(res_t2["stale"])
                self.assertEqual(res_t2["telemetry"]["primary"]["label"], "海港站")

                # 4. Third consecutive timeout within 60s warn window -> rate-limited to DEBUG (0 WARN)
                now[0] = 1030.0
                with self.assertLogs("astrbot_host.extension_bus", level="DEBUG") as cap3:
                    res_t3 = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertFalse(any(r.levelno >= logging.WARNING for r in cap3.records), cap3.output)
                self.assertTrue(res_t3["stale"])
                self.assertEqual(res_t3["telemetry"]["primary"]["label"], "海港站")

                # 5. Once LKG expires (> 60s since 1000.0), timeout returns telemetry=None truthfully
                now[0] = 1070.0
                res_expired = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertTrue(res_expired["connected"])
                self.assertIsNone(res_expired["telemetry"])
                self.assertFalse(res_expired["stale"])
                self.assertTrue(res_expired["degraded"])
                self.assertEqual(res_expired["fallback_reason"], "timeout")

                # 6. Recovery resets timeout streak and refreshes LKG
                now[0] = 1075.0
                mode[0] = "ok"
                recovered = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertEqual(recovered["telemetry"]["primary"]["label"], "海港站")
                self.assertNotIn("stale", recovered)

                # 7. Non-timeout crash still warns immediately
                now[0] = 1090.0
                mode[0] = "crash"
                with self.assertLogs("astrbot_host.extension_bus", level="WARNING") as cap_crash:
                    crashed = await bus.collect_world_globe(cache_ttl_seconds=10.0, lkg_ttl_seconds=60.0)
                self.assertEqual(len(cap_crash.records), 1)
                self.assertIn("RuntimeError", cap_crash.records[0].getMessage())
                self.assertIsNone(crashed["telemetry"])
        finally:
            bus.close()


class F15BudgetHygieneTests(ModelFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        _reset_release_log_state()

    def _reserve_dispatched(self, task_id: str, call_id: str, *, provider_index: int = 0, tokens: int = 10):
        run = self.model_run(task_id, kind="fixture.background")
        self.stage_plan(run)
        binding = self.providers[provider_index].binding
        self.ledger.reserve(run, call_id=call_id, position=0, provider=binding, amount=Amount(tokens, tokens * 2))
        self.ledger.dispatch(run, call_id)
        self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()
        return run, binding

    def _held_totals(self) -> tuple[int, int]:
        rows = self.accounts()
        return max((r["held_tokens"] for r in rows), default=0), max((r["held_cost"] for r in rows), default=0)

    def test_expired_release_and_reclaim_log_info_while_preserving_ledger_accounting(self):
        self._reserve_dispatched("t-exp-1", "call-exp-1", tokens=12)
        with self.assertLogs("companion_v2.model_gateway.budget", level="INFO") as captured:
            released = self.ledger.release("call-exp-1", reason="expired", observed_at=self.clock.now())
        self.assertEqual((released.tokens, released.cost_microusd), (12, 24))
        self.assertEqual(self._held_totals(), (0, 0))
        self.assertFalse(any(r.levelno >= logging.WARNING for r in captured.records), captured.output)
        self.assertTrue(any("过期模型预留已释放" in r.getMessage() for r in captured.records))
        row = self.runtime.read_one("SELECT receipt_ref FROM model_calls WHERE call_id = ?", ("call-exp-1",))
        self.assertEqual(row["receipt_ref"], "local:released:" + RELEASE_EXPIRED)

        # reclaim_expired also logs INFO summary (0 WARN) and preserves reclaim_audit & ledger integrity
        self._reserve_dispatched("t-reclaim-1", "call-reclaim-1", tokens=15)
        old = (self.clock.now() - timedelta(seconds=400)).isoformat(timespec="microseconds")
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE model_calls SET started_at = ? WHERE call_id = ?", (old, "call-reclaim-1"))
        with self.assertLogs("companion_v2.model_gateway.budget", level="INFO") as cap_reclaim:
            report = self.ledger.reclaim_expired(self.tasks)
        self.assertEqual((report["released_calls"], report["released_tokens"]), (1, 15))
        self.assertEqual(self._held_totals(), (0, 0))
        self.assertFalse(any(r.levelno >= logging.WARNING for r in cap_reclaim.records), cap_reclaim.output)
        self.assertTrue(any("过期模型预留已回收" in r.getMessage() for r in cap_reclaim.records))
        self.assertEqual(self.ledger.reclaim_audit()["released_tokens"], 15)

    def test_no_usage_receipt_rate_limits_info_per_provider_and_warns_on_anomalous_failure(self):
        mono = [500.0]
        _, binding_a = self._reserve_dispatched("t-nu-1", "call-nu-1", provider_index=0, tokens=5)
        self._reserve_dispatched("t-nu-2", "call-nu-2", provider_index=0, tokens=6)
        self._reserve_dispatched("t-nu-3", "call-nu-3", provider_index=1, tokens=7)
        self._reserve_dispatched("t-nu-4", "call-nu-4", provider_index=0, tokens=8)

        with patch("companion_v2.model_gateway.budget.time.monotonic", side_effect=lambda: mono[0]):
            # 1st for primary -> INFO (0 WARN)
            with self.assertLogs("companion_v2.model_gateway.budget", level="DEBUG") as c1:
                r1 = self.ledger.release("call-nu-1", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
            self.assertEqual(r1.tokens, 5)
            self.assertEqual([r.levelno for r in c1.records], [logging.INFO])

            # 2nd for primary within 300s -> rate-limited to DEBUG (0 INFO, 0 WARN)
            mono[0] = 530.0
            with self.assertLogs("companion_v2.model_gateway.budget", level="DEBUG") as c2:
                r2 = self.ledger.release("call-nu-2", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
            self.assertEqual(r2.tokens, 6)
            self.assertEqual([r.levelno for r in c2.records], [logging.DEBUG])

            # 1st for fallback -> independent INFO (0 WARN)
            with self.assertLogs("companion_v2.model_gateway.budget", level="DEBUG") as c3:
                r3 = self.ledger.release("call-nu-3", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
            self.assertEqual(r3.tokens, 7)
            self.assertEqual([r.levelno for r in c3.records], [logging.INFO])

            # 3rd for primary after 300s window -> aggregated INFO summary (calls=2, tokens=14)
            mono[0] = 500.0 + NO_USAGE_RELEASE_LOG_INTERVAL_SECONDS + 1.0
            with self.assertLogs("companion_v2.model_gateway.budget", level="DEBUG") as c4:
                r4 = self.ledger.release("call-nu-4", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
            self.assertEqual(r4.tokens, 8)
            self.assertEqual([r.levelno for r in c4.records], [logging.INFO])
            summary = c4.records[0].getMessage()
            self.assertIn("模型预留已释放汇总", summary)
            self.assertIn("calls=2", summary)
            self.assertIn("tokens=14", summary)

        self.assertEqual(self._held_totals(), (0, 0))
        # Idempotent double-release returns 0 and late receipt still charges strictly once
        self.assertEqual(
            self.ledger.release("call-nu-1", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now()),
            Amount(0, 0),
        )
        self.ledger.reconcile_usage("call-nu-1", binding_a, Amount(4, 8), receipt_ref="late-1", observed_at=self.clock.now())
        row = self.runtime.read_one("SELECT actual_tokens, receipt_ref FROM model_calls WHERE call_id = ?", ("call-nu-1",))
        self.assertEqual(row["actual_tokens"], 4)
        self.assertFalse(is_released(row["receipt_ref"]))

        # Interrupted restart/cancel (ModelFailure.INTERRUPTED) is non-anomalous -> INFO/DEBUG, NOT WARN
        _run_int, binding_int = self._reserve_dispatched("t-int-1", "call-int-1", provider_index=1, tokens=4)
        self.ledger.settle(
            "call-int-1",
            binding_int,
            ProviderResponse("unknown", failure=ModelFailure.INTERRUPTED),
            observed_at=self.clock.now(),
        )
        with self.assertLogs("companion_v2.model_gateway.budget", level="DEBUG") as c_int:
            r_int = self.ledger.release("call-int-1", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
        self.assertEqual(r_int.tokens, 4)
        self.assertFalse(any(r.levelno >= logging.WARNING for r in c_int.records), c_int.output)

        # Genuinely anomalous failure (ModelFailure.TRANSPORT) STILL emits [WARN]!
        _run_err, binding_err = self._reserve_dispatched("t-anom-1", "call-anom-1", provider_index=0, tokens=9)
        self.ledger.settle(
            "call-anom-1",
            binding_err,
            ProviderResponse("unknown", failure=ModelFailure.TRANSPORT),
            observed_at=self.clock.now(),
        )
        with self.assertLogs("companion_v2.model_gateway.budget", level="WARNING") as c_warn:
            r_err = self.ledger.release("call-anom-1", reason=RELEASE_WITHOUT_USAGE, observed_at=self.clock.now())
        self.assertEqual(r_err.tokens, 9)
        self.assertEqual(len(c_warn.records), 1)
        self.assertIn("模型预留异常释放", c_warn.records[0].getMessage())
        self.assertIn(ModelFailure.TRANSPORT.value, c_warn.records[0].getMessage())
        self.assertEqual(self._held_totals(), (0, 0))


class F15PrivateDebounceElapsedTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_semantic_debounce_timeout_logs_elapsed_ms_and_budget_ms(self):
        async def _slow(_facts, *, timeout_seconds=None):
            await asyncio.sleep(5.0)
            return {"status": "ok", "turn_state": "unfinished"}

        service = NS(
            store=NS(raw=lambda: {"enabled": True, "timeout_seconds": 6}),
            classify_turn_completeness=AsyncMock(side_effect=_slow),
        )
        laya = LayaTurnCompleteness(lambda _ctx: service, wait_seconds=10.0, max_timeout=0.12)
        with self.assertLogs("astrbot_host.private_semantic_debounce", level="WARNING") as captured:
            outcome = await laya.classify_turn_state("跟你说个事", 2.0)
        self.assertIsNone(outcome)
        self.assertEqual(len(captured.records), 1)
        msg = captured.records[0].getMessage()
        self.assertIn("code=TimeoutError", msg)
        self.assertIn("elapsed_ms=", msg)
        self.assertIn("budget_ms=120", msg)


if __name__ == "__main__":
    unittest.main()
