"""Unit tests for config error backoff, multi-fallback chain, holiday rules, TTS failover, and style refusal logging."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.voice import NativeVoiceReply, _provider_with_overrides, admin_voice_override
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import Lane, ProviderBinding, TaskError, TaskResult, digest, encode, stamp
from companion_v2.expression.semantic_service import (
    REACTION_COLLECTION_CIRCUIT_THRESHOLD,
    SemanticService,
)
from companion_v2.expression.style_service import DETERMINISTIC_FAILURES, ExpressionStyleService
from companion_v2.model_gateway.background_circuit import BackgroundProviderCircuitBreaker
from companion_v2.model_gateway.failures import (
    PERMANENT_MODEL_CONFIG_ERROR_CODES,
    PERMANENT_UPSTREAM_CONFIG_STATUSES,
    ConfigErrorBackoff,
    ModelFailure,
    is_permanent_model_config_error,
    routing_change_signature,
)
from companion_v2.model_gateway.models import (
    Amount,
    BudgetPolicy,
    LocalProvider,
    ModelDraft,
    ModelTaskProfile,
    ProviderResponse,
)
from companion_v2.model_gateway.replacement_rules import (
    build_rules,
    checked_rules,
    match_route,
    output_capabilities,
    validate_targets,
)
from companion_v2.model_gateway.response_diagnostics import ResponseDiagnostics
from companion_v2.model_gateway.routing import ModelRouter, configuration_fields
from companion_v2.model_gateway.service import (
    TRANSIENT_UPSTREAM_FALLBACK_STATUSES,
    LocalModelGateway,
)
from companion_v2.role_work.journal.self_review_service import (
    CONFIG_FAILURE_RETRY_SECONDS,
    OUTPUT_FAILURE_RETRY_SECONDS,
    TRANSIENT_FAILURE_RETRY_SECONDS,
    retry_delay,
)
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.storage.runtime import StorageRuntime
from tests.test_model_gateway import ModelFixture


class ConfigErrorBackoffTests(unittest.TestCase):
    def test_classifier_identifies_permanent_config_errors_only(self):
        for code in ("host_provider_changed", "model_provider_unavailable", "model_task_unregistered"):
            self.assertTrue(is_permanent_model_config_error(code))
            self.assertTrue(is_permanent_model_config_error(TaskError(code, "bad")))
            self.assertIn(code, PERMANENT_MODEL_CONFIG_ERROR_CODES)
        self.assertFalse(is_permanent_model_config_error("model_timeout"))
        self.assertFalse(is_permanent_model_config_error("model_transport_failed"))
        self.assertFalse(is_permanent_model_config_error(None))

    def test_exponential_backoff_caps_at_60m_dedupes_logs_hourly_and_wakes_on_signature_change(self):
        backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600, log_interval_seconds=3600)
        now = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        delays = []
        log_flags = []
        for step in range(6):
            retry_at, should_log = backoff.record_failure(
                "sched-1",
                now + timedelta(minutes=step * 5),
                code="host_provider_changed",
                provider_id="deleted-a",
                task_kind="role.state.maintain",
                signature="sig-v1",
            )
            delays.append(int((retry_at - (now + timedelta(minutes=step * 5))).total_seconds()))
            log_flags.append(should_log)
        self.assertEqual(delays, [300, 600, 1200, 2400, 3600, 3600])
        # Within 1 hour, only the first failure logs a warning.
        self.assertEqual(log_flags, [True, False, False, False, False, False])
        # Still blocked while signature unchanged.
        self.assertIsNotNone(backoff.blocked_until("sched-1", now + timedelta(minutes=30), signature="sig-v1"))
        # Immediate wakeup when signature changes (e.g. user saved a valid model or catalog updated).
        self.assertTrue(backoff.detect_recovery("sched-1", signature="sig-v2"))
        self.assertIsNone(backoff.blocked_until("sched-1", now + timedelta(minutes=30), signature="sig-v2"))
        self.assertEqual(backoff.failure_count("sched-1"), 0)

    def test_self_review_retry_delay_separates_config_errors_from_transient_errors(self):
        self.assertEqual(retry_delay("host_provider_changed"), CONFIG_FAILURE_RETRY_SECONDS)
        self.assertEqual(retry_delay("model_provider_unavailable"), CONFIG_FAILURE_RETRY_SECONDS)
        self.assertEqual(retry_delay("model_task_unregistered"), CONFIG_FAILURE_RETRY_SECONDS)
        self.assertEqual(retry_delay("self_review_output_invalid"), OUTPUT_FAILURE_RETRY_SECONDS)
        self.assertEqual(retry_delay("model_transport_failed"), TRANSIENT_FAILURE_RETRY_SECONDS)

    def test_state_maintenance_backs_off_permanently_failed_reaps_and_wakes_on_catalog_change(self):
        with TemporaryDirectory(prefix="maint-backoff-") as temp:
            runtime = StorageRuntime.open(data_root=Path(temp), installation_id="inst-1")
            try:
                now = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
                sig_state = {"sig": "cat-dead"}
                maint = StateMaintenance(runtime)
                maint.tasks = NS(now=lambda: now)
                maint.app = NS(
                    router=NS(catalog_signature=lambda: sig_state["sig"], live_provider_ids=lambda: frozenset()),
                    configuration=None,
                )
                sched_key = "sched-perm-1"
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO role_state_schedules
                        (context_key, context_json, settings_json, enabled, next_at, revision, result_json)
                        VALUES (?, '{}', '{}', 1, ?, 1, NULL)""",
                        (sched_key, stamp(now)),
                    )
                encoded = encode({"state": "failed", "code": "host_provider_changed", "retryable": True})
                with self.assertLogs("companion_v2.role_work.state.maintenance", level="WARNING") as logs:
                    maint.persist_reaped_workers(((sched_key, encoded, True, 1),))
                    row1 = runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (sched_key,))
                    self.assertEqual(row1["next_at"], stamp(now + timedelta(minutes=5)))
                    # Second permanent failure backs off to 10 minutes instead of staying stuck at 5 minutes,
                    # and warning log is deduped within the hour!
                    maint.persist_reaped_workers(((sched_key, encoded, True, 1),))
                    row2 = runtime.read_one("SELECT next_at FROM role_state_schedules WHERE context_key = ?", (sched_key,))
                    self.assertEqual(row2["next_at"], stamp(now + timedelta(minutes=10)))
                self.assertEqual(len([m for m in logs.output if "因模型配置失效已退避" in m]), 1)
                # Signature change triggers immediate recovery detection.
                sig_state["sig"] = "cat-live-b"
                self.assertTrue(maint._config_backoff.detect_recovery(sched_key, signature=maint._routing_signature()))
            finally:
                runtime.close()


class MultiFallbackAndGatewayFailoverTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles = (
            ModelTaskProfile("fixture.read", Lane.FOREGROUND, "primary", "Task supplement", "fb1\nfb2", 10),
            ModelTaskProfile("fixture.background", Lane.BACKGROUND, "primary", "Background supplement", "fb1\nfb2", 10),
        )
        from companion_v2.configuration.registry import FieldRegistry
        from companion_v2.configuration.service import ConfigurationService
        from companion_v2.model_gateway.budget import BudgetLedger

        base_fields = tuple(
            f for f in self.registry.fields.values() if not f.field_id.startswith("model.fixture.")
        )
        self.registry = FieldRegistry(
            version="models.v2",
            fields=base_fields + configuration_fields(self.profiles),
        )
        self.configuration = ConfigurationService(self.runtime, self.registry)
        ceiling = Amount(1000, 10000)
        self.budget_policy = BudgetPolicy(ceiling, ceiling, ceiling, ceiling, ceiling)
        self.providers = tuple(
            replace(self.provider(name), supports_model_override=True, model=f"{name}-base-model")
            for name in ("primary", "fb1", "fb2", "fb3")
        )
        self.router = ModelRouter(self.configuration, self.profiles, self.providers)
        self.router.start(expected_generation=1)
        self.ledger = BudgetLedger(self.runtime, self.budget_policy)
        self.gateway = LocalModelGateway(self.router, self.ledger, self.tasks)

    def test_cloudflare_52x_and_408_in_transient_statuses(self):
        for code in (408, 429, 500, 502, 503, 504, 520, 521, 522, 524, 530):
            self.assertIn(code, TRANSIENT_UPSTREAM_FALLBACK_STATUSES)

    async def test_three_provider_chain_failover_on_cloudflare_524_and_position_stride_no_collision(self):
        self.responses["primary"] = ProviderResponse(
            "unknown",
            failure=ModelFailure.TRANSPORT,
            diagnostics=ResponseDiagnostics(failure=ModelFailure.TRANSPORT, status_code=524, error_type="CloudflareTimeout"),
        )
        self.responses["fb1"] = ProviderResponse(
            "unknown",
            failure=ModelFailure.TRANSPORT,
            diagnostics=ResponseDiagnostics(failure=ModelFailure.TRANSPORT, status_code=522, error_type="CloudflareConnTimeout"),
        )
        self.responses["fb2"] = ProviderResponse(
            "generated",
            ModelDraft("fb2 answer", ()),
            Amount(15, 40),
            "receipt-fb2",
        )
        completion = await self.gateway.generate(self.model_run(), self.request())
        self.assertEqual(completion.draft.text, "fb2 answer")
        self.assertEqual([name for name, _ in self.called], ["primary", "fb1", "fb2"])
        self.assertEqual([row["position"] for row in self.call_rows()], [0, 1, 2])

    async def test_multi_round_position_uses_len_plan_providers_preventing_collision(self):
        # 3 providers in chain: round 0 uses 0,1,2; round 1 (phone format retry) uses 3,4,5 (NOT 2!)
        invalid = ProviderResponse(
            "unknown",
            usage=Amount(12, 30),
            failure=ModelFailure.WIRE_DECODE,
            receipt_ref="primary:bad-json",
        )
        action = '{"action":"tap_text","text":"ok"}'
        self.responses["fb1"] = ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref="fb1:down")
        self.responses["fb2"] = ProviderResponse("generated", ModelDraft(action, ()), Amount(15, 40), "fb2:ok")

        async def primary(envelope):
            if "上一次回复无法解析" not in envelope.original.instruction:
                return invalid
            return ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref="primary:retry-down")

        self.responses["primary"] = primary
        request = replace(self.request(), output_format="phone_action", response_format="json_object")
        completion = await self.gateway.generate(self.model_run(), request)
        self.assertEqual(completion.draft.text, action)
        positions = [row["position"] for row in self.call_rows()]
        # Round 0 pos 0 -> 0; Round 1 pos 0, 1, 2 -> 3, 4, 5 (unique, zero collision!)
        self.assertEqual(positions, [0, 3, 4, 5])
        self.assertEqual(len(positions), len(set(positions)))

    async def test_prompt_snapshot_records_provider_envelope_model_override_on_fallback(self):
        # Primary matches replacement rule with model="custom-override"; primary fails not_started;
        # fallback receives provider_envelope.model_override="" and MUST snapshot fallback's own model!
        rules = json.dumps([{
            "id": "override-rule",
            "provider_id": "primary",
            "model": "custom-override-model",
            "keywords": ["触发词"],
            "priority": 10,
        }])
        self.patch_model(replacement_rules=rules)
        recorded_models = []
        orig_snapshot = self.gateway._record_proactive_prompt_snapshot

        def capture_snapshot(task_id, call_id, provider_name, model_name, messages):
            recorded_models.append((provider_name, model_name))
            return orig_snapshot(task_id, call_id, provider_name, model_name, messages)

        self.gateway._record_proactive_prompt_snapshot = capture_snapshot

        async def primary_fail(envelope):
            if envelope.record_prompt_snapshot:
                envelope.record_prompt_snapshot([{"role": "user", "content": "hi"}])
            return ProviderResponse("not_started", usage=Amount(0, 0), receipt_ref="p:down")

        async def fb1_ok(envelope):
            if envelope.record_prompt_snapshot:
                envelope.record_prompt_snapshot([{"role": "user", "content": "hi"}])
            return ProviderResponse("generated", ModelDraft("ok", ()), Amount(15, 40), "fb1:ok")

        self.responses["primary"] = primary_fail
        self.responses["fb1"] = fb1_ok
        req = self.request()
        mat = replace(req.context.materials[0], payload="包含触发词")
        req = replace(req, output_format="proactive_contact", context=replace(req.context, materials=(mat,)))
        await self.gateway.generate(self.model_run("task-snap"), req)
        self.assertEqual(recorded_models[0], ("primary", "custom-override-model"))
        self.assertEqual(recorded_models[1][0], "fb1")
        self.assertNotEqual(recorded_models[1][1], "custom-override-model")

    def test_resolve_effective_route_keeps_single_fallback_and_exposes_fallbacks_tuple(self):
        route = self.router.resolve_effective_route(self.context, "fixture.read", at=self.clock.now())
        self.assertEqual(route["provider"], "primary")
        self.assertEqual(route["fallback"], "fb1")
        self.assertEqual(route["fallbacks"], ("fb1", "fb2"))

    def test_routing_change_signature_handles_mapping_proxy_and_configuration_targets_revisions(self):
        from types import MappingProxyType

        fake_router = NS(providers=MappingProxyType({"primary": object(), "fb1": object()}), configuration=self.configuration)
        sig1 = routing_change_signature(fake_router)
        self.assertIn("prov:fb1,primary", sig1)
        self.assertIn("tgt:", sig1)
        fake_router.providers = MappingProxyType({"primary": object(), "fb1": object(), "fb2": object()})
        sig2 = routing_change_signature(fake_router)
        self.assertNotEqual(sig1, sig2)
        # Direct target-revision bump (without touching providers) also updates signature.
        with self.configuration.store.transaction() as conn:
            conn.execute(
                """INSERT INTO configuration_targets(target_key, target_json, revision, updated_at)
                VALUES ('tgt-direct', '{}', 1, ?)""",
                (stamp(self.clock.now()),),
            )
        sig3 = routing_change_signature(fake_router)
        self.assertNotEqual(sig2, sig3)
        with self.configuration.store.transaction() as conn:
            conn.execute("UPDATE configuration_targets SET revision = 2 WHERE target_key = 'tgt-direct'")
        sig4 = routing_change_signature(fake_router)
        self.assertNotEqual(sig3, sig4)


class HolidayWorkdayReplacementRuleTests(unittest.TestCase):
    def test_workdays_only_and_holidays_only_honor_cn_statutory_holidays_and_makeup_workdays(self):
        rules = checked_rules(json.dumps([
            {
                "id": "peak-workday",
                "provider_id": "work-provider",
                "priority": 10,
                "time_window": {
                    "timezone": "Asia/Shanghai",
                    "start": "09:00",
                    "end": "18:00",
                    "day_scope": "workdays_only",
                    "holiday_country": "CN",
                },
            },
            {
                "id": "holiday-route",
                "provider_id": "holiday-provider",
                "priority": 5,
                "time_window": {
                    "timezone": "Asia/Shanghai",
                    "start": "09:00",
                    "end": "18:00",
                    "day_scope": "holidays_only",
                    "holiday_country": "CN",
                },
            },
        ]))

        class FakeChineseCalendar:
            @staticmethod
            def is_holiday(day):
                # 2026-10-01 (Thu) is National Day holiday; 2026-10-11 (Sun) is regular weekend.
                return (day.year, day.month, day.day) in {(2026, 10, 1), (2026, 10, 11)}

            @staticmethod
            def is_workday(day):
                # 2026-10-10 (Sat) is CN makeup workday; 2026-10-12 (Mon) is normal workday.
                return (day.year, day.month, day.day) in {(2026, 10, 10), (2026, 10, 12)}

            @staticmethod
            def get_holiday_detail(day):
                return (True, "国庆节") if (day.month, day.day) == (10, 1) else (False, None)

        with patch("companion_v2.conversation.date_context._chinese_calendar", FakeChineseCalendar):
            # 2026-10-01 10:00 CST (Thu, National Day) -> holidays_only matches, workdays_only skipped!
            nat_day = datetime(2026, 10, 1, 2, 0, tzinfo=timezone.utc)
            m1 = match_route(rules, "hi", nat_day)
            self.assertIsNotNone(m1)
            self.assertEqual(m1.rule_id, "holiday-route")

            # 2026-10-10 10:00 CST (Sat, makeup workday 调休上班) -> workdays_only matches!
            makeup_sat = datetime(2026, 10, 10, 2, 0, tzinfo=timezone.utc)
            m2 = match_route(rules, "hi", makeup_sat)
            self.assertIsNotNone(m2)
            self.assertEqual(m2.rule_id, "peak-workday")

            # 2026-10-11 10:00 CST (Sun, weekend) -> holidays_only matches!
            sunday = datetime(2026, 10, 11, 2, 0, tzinfo=timezone.utc)
            m3 = match_route(rules, "hi", sunday)
            self.assertIsNotNone(m3)
            self.assertEqual(m3.rule_id, "holiday-route")

            # 2026-10-12 10:00 CST (Mon, normal workday) -> workdays_only matches!
            monday = datetime(2026, 10, 12, 2, 0, tzinfo=timezone.utc)
            m4 = match_route(rules, "hi", monday)
            self.assertIsNotNone(m4)
            self.assertEqual(m4.rule_id, "peak-workday")

    def test_invalid_day_scope_and_dead_live_provider_rejected(self):
        bad = build_rules([{"id": "bad", "provider_id": "p1", "day_scope": "invalid_scope"}])
        self.assertTrue(bad.issues)
        good = checked_rules(json.dumps([{"id": "ok", "provider_id": "deleted-p", "keywords": ["k"]}]))
        fake_provider = LocalProvider(
            ProviderBinding("model.text", "deleted-p", "1", "local-1"),
            ("text",),
            4096,
            lambda env: Amount(10, 10),
            AsyncMock(),
        )
        with self.assertRaisesRegex(ValueError, "not currently loaded"):
            validate_targets(
                good,
                {"deleted-p": fake_provider},
                capabilities=("text",),
                live_provider_ids=frozenset({"live-p"}),
            )
        caps = output_capabilities(
            {"provider": "p1", "fallback": "p2\np3", "replacement_rules": "[]"},
            {
                "p1": replace(fake_provider, maximum_output_tokens=8192),
                "p2": replace(fake_provider, maximum_output_tokens=4096),
                "p3": replace(fake_provider, maximum_output_tokens=2048),
            },
        )
        self.assertEqual(caps, (8192, 4096, 2048))


class StyleRefusalAndTTSFailoverTests(unittest.IsolatedAsyncioTestCase):
    def test_style_service_deterministic_failures_and_accurate_refusal_log(self):
        self.assertIn("host_provider_changed", DETERMINISTIC_FAILURES)
        self.assertIn("model_not_started", DETERMINISTIC_FAILURES)
        svc = ExpressionStyleService.__new__(ExpressionStyleService)
        # Non-ceiling ConnectError / model_not_started MUST NOT falsely claim ceiling mismatch!
        with self.assertLogs("companion_v2.expression.style_service", level="WARNING") as logs:
            svc._note_refusal(
                {
                    "stage": "model",
                    "diagnosis": {
                        "cause": "upstream_connect_failed",
                        "provider": "relay-a",
                        "upstream_error_type": "ConnectError",
                    },
                },
                "model_not_started",
            )
        joined = "\n".join(logs.output)
        self.assertNotIn("上限配置与模型能力不匹配", joined)
        self.assertIn("code=model_not_started", joined)
        self.assertIn("ConnectError", joined)

        # True ceiling refusal STILL logs the ceiling mismatch diagnostic.
        with self.assertLogs("companion_v2.expression.style_service", level="WARNING") as logs2:
            svc._note_refusal(
                {
                    "stage": "preflight",
                    "diagnosis": {
                        "saved_max_output_tokens": 8192,
                        "provider_max_output_tokens": 4096,
                        "provider_id": "relay-b",
                    },
                },
                "model_output_limit",
            )
        self.assertIn("上限配置与模型能力不匹配", "\n".join(logs2.output))

    async def test_tts_multi_fallback_chain_explicit_missing_and_structured_logs(self):
        with TemporaryDirectory(prefix="tts-failover-") as temp:
            root = Path(temp)
            audio = root / "ok.wav"
            audio.write_bytes(b"RIFFsynthetic-tts-ok")

            policy = VoiceReplyPolicy(
                language="ja",
                ja_provider_id="tts-ja-primary",
                ja_fallback_provider_ids="tts-ja-backup-1, tts-ja-backup-2",
            )
            self.assertEqual(policy.provider_for_language(), "tts-ja-primary,tts-ja-backup-1,tts-ja-backup-2")

            calls = []

            class FakeTTS:
                def __init__(self, pid, fail=False):
                    self._pid = pid
                    self._fail = fail
                    self.provider_config = {"id": pid, "type": "fishaudio_tts_api", "model": "drama-3"}

                def meta(self):
                    return NS(id=self._pid)

                async def get_audio(self, text):
                    calls.append((self._pid, text))
                    if self._fail:
                        raise ConnectionError("primary tts socket closed at https://secret.example/v1?key=abc")
                    return str(audio)

            p_fail = FakeTTS("tts-ja-primary", fail=True)
            p_ok = FakeTTS("tts-ja-backup-1", fail=False)
            p_default = FakeTTS("DefaultTTS", fail=False)
            get_by_id_calls = []

            def forbid_dead_get_by_id(pid):
                get_by_id_calls.append(pid)
                return None

            context = NS(
                get_all_tts_providers=lambda: [p_fail, p_ok, p_default],
                get_using_tts_provider=lambda _umo: p_default,
                get_provider_by_id=forbid_dead_get_by_id,
            )
            task_context = NS(scope=NS(kind=NS(value="private"), platform="qq", session_id="100"))
            voice = NativeVoiceReply(context)

            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=str(root)):
                with self.assertLogs("astrbot_host.voice", level="WARNING") as logs:
                    res = await voice.render(task_context, "おはよう", provider_id=policy.provider_for_language())
            self.assertIsNotNone(res)
            self.assertEqual(calls, [("tts-ja-primary", "おはよう"), ("tts-ja-backup-1", "おはよう")])
            # Unloaded tts-ja-backup-2 NEVER called context.get_provider_by_id!
            self.assertEqual(get_by_id_calls, [])
            joined = "\n".join(logs.output)
            self.assertIn("provider_id=tts-ja-primary", joined)
            self.assertIn("error_type=ConnectionError", joined)
            self.assertIn("elapsed_ms=", joined)
            self.assertNotIn("secret.example", joined)

            # Explicit missing provider truly falls back to default session TTS without Core WARN.
            calls.clear()
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=str(root)):
                res2 = await voice.render(task_context, "你好", provider_id="DeletedTTS")
            self.assertIsNotNone(res2)
            self.assertEqual(calls, [("DefaultTTS", "你好")])
            self.assertEqual(get_by_id_calls, [])

    def test_symmetric_3lang_fallback_chains_and_legacy_compatibility(self):
        policy = VoiceReplyPolicy(
            language="zh",
            provider_id="tts-default",
            fallback_provider_ids="tts-gen-1, tts-gen-2",
            zh_provider_id="tts-zh-primary",
            zh_fallback_provider_ids="tts-zh-b1, tts-zh-b2",
            ja_provider_id="tts-ja-primary",
            ja_fallback_provider_ids="tts-ja-b1",
            en_provider_id="tts-en-primary",
            en_fallback_provider_ids="tts-en-b1, tts-gen-1",
        )
        # Each language tries its own fallback chain BEFORE the universal fallback chain, deduplicated.
        self.assertEqual(
            policy.provider_chain_for_language(language="zh"),
            ("tts-zh-primary", "tts-zh-b1", "tts-zh-b2", "tts-gen-1", "tts-gen-2"),
        )
        self.assertEqual(
            policy.provider_chain_for_language(language="ja"),
            ("tts-ja-primary", "tts-ja-b1", "tts-gen-1", "tts-gen-2"),
        )
        self.assertEqual(
            policy.provider_chain_for_language(language="en"),
            ("tts-en-primary", "tts-en-b1", "tts-gen-1", "tts-gen-2"),
        )
        # Empty zh/en fallback preserves 100% legacy universal-only behavior.
        legacy = VoiceReplyPolicy(
            language="zh",
            provider_id="tts-default",
            fallback_provider_ids="tts-gen-1, tts-gen-2",
        )
        self.assertEqual(legacy.provider_chain_for_language(language="zh"), ("tts-default", "tts-gen-1", "tts-gen-2"))
        self.assertEqual(legacy.provider_chain_for_language(language="en"), ("tts-default", "tts-gen-1", "tts-gen-2"))
        # 512-char length validation enforced symmetrically on zh and en fallback chains.
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(zh_fallback_provider_ids="a" * 513)
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(en_fallback_provider_ids="b" * 513)

    def test_admin_voice_override_and_provider_with_overrides_guard_model_hint(self):
        class EdgeTTS:
            def __init__(self, config, settings):
                self.provider_config = config
                self.provider_settings = settings

        edge = EdgeTTS({"type": "edge_tts", "voice": "zh-CN-XiaoxiaoNeural"}, {})
        unchanged = _provider_with_overrides(edge, model="drama-4")
        self.assertIs(unchanged, edge)
        self.assertNotIn("model", edge.provider_config)

        class RestrictedFish:
            def __init__(self, config, settings):
                self.provider_config = config
                self.provider_settings = settings

        fish = RestrictedFish(
            {"type": "fishaudio_tts_api", "model": "s2.1-pro-free", "supported_models": ["s2.1-pro-free", "drama-3"]},
            {},
        )
        rejected = _provider_with_overrides(fish, model="nonexistent-model-99")
        self.assertEqual(rejected.provider_config["model"], "s2.1-pro-free")
        accepted = _provider_with_overrides(fish, model="drama-3")
        self.assertEqual(accepted.provider_config["model"], "drama-3")

        # Fixed-model catalog provider suppresses unverified model_hint in admin_voice_override.
        catalog = {"state": "ready", "providers": [{"id": "my-edge", "provider_type": "edge_tts", "voice": "xiaoxiao"}]}
        self.assertIsNone(admin_voice_override(VoiceReplyPolicy(provider_id="my-edge"), "用 drama4 模型语音回复", catalog))
        # Ordinary question with model_hint (no action verb) does not trigger voice override.
        self.assertIsNone(admin_voice_override(VoiceReplyPolicy(provider_id="saved"), "drama4 模型语音效果好吗？", catalog))


class SemanticProviderCircuitBreakerTests(unittest.IsolatedAsyncioTestCase):
    def test_semantic_provider_circuit_trips_immediately_on_permanent_error_and_resets_on_sig_change(self):
        sig_state = {"sig": "v1"}
        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        svc = SemanticService.__new__(SemanticService)
        svc.app = NS(
            now=lambda: now,
            router=NS(catalog_signature=lambda: sig_state["sig"], live_provider_ids=lambda: frozenset()),
            configuration=None,
        )

        # Permanent config error trips on failure #1.
        self.assertFalse(svc.provider_circuit_open("group_slang", "dead-p"))
        tripped = svc.record_provider_failure("group_slang", "dead-p", TaskError("model_provider_unavailable", "missing"))
        self.assertTrue(tripped)
        self.assertTrue(svc.provider_circuit_open("group_slang", "dead-p"))

        # Changing catalog signature resets circuit immediately.
        sig_state["sig"] = "v2"
        self.assertFalse(svc.provider_circuit_open("group_slang", "dead-p"))

        # Transient error requires REACTION_COLLECTION_CIRCUIT_THRESHOLD consecutive failures before tripping.
        for _ in range(REACTION_COLLECTION_CIRCUIT_THRESHOLD - 1):
            self.assertFalse(svc.record_provider_failure("reaction_review", "live-p", TimeoutError("slow")))
        self.assertTrue(svc.record_provider_failure("reaction_review", "live-p", TimeoutError("slow")))
        self.assertTrue(svc.provider_circuit_open("reaction_review", "live-p"))
        svc.record_provider_success("reaction_review", "live-p")
        self.assertFalse(svc.provider_circuit_open("reaction_review", "live-p"))

    async def test_semantic_settings_update_and_configure_wake_open_provider_circuits_immediately(self):
        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        sem_cfg = {
            "revision": 1,
            "analysis_provider": "dead-p",
            "vision_review_provider": "dead-v",
            "vision_review_fallback_provider": "",
            "timeout_seconds": 20,
        }
        svc = SemanticService.__new__(SemanticService)
        svc.app = NS(
            now=lambda: now,
            router=NS(catalog_signature=lambda: "static-cat", live_provider_ids=lambda: frozenset()),
            configuration=None,
        )
        svc.store = NS(
            settings=lambda: dict(sem_cfg),
            configure=lambda changes, _rev: {**sem_cfg, **changes, "revision": sem_cfg["revision"] + 1},
        )
        svc.background = {}
        svc.gateway = NS(clear=lambda: None, timeout=20)
        svc.memory = NS(continuations={})
        svc.reactions = NS(clear_lookups=lambda: None)
        svc._qq_reaction_routers = NS(cancel_pending=AsyncMock())
        svc._reaction_emotion_routers = NS(cancel_pending=AsyncMock(), clear=lambda: None)
        svc.style_index = NS(invalidate=lambda: None)
        svc.backfill_runs = {}
        svc.errors = {}

        # 1. Direct semantic-catalog settings update (without main SQLite change) wakes open circuit.
        svc.record_provider_failure("group_slang", "dead-p", TaskError("model_provider_unavailable", "missing"))
        self.assertTrue(svc.provider_circuit_open("group_slang", "dead-p"))
        sem_cfg["revision"] = 2
        sem_cfg["analysis_provider"] = "live-p"
        self.assertFalse(svc.provider_circuit_open("group_slang", "dead-p"))

        # 2. SemanticService.configure() explicitly clears all open provider circuits immediately.
        svc.record_provider_failure("reaction_review", "dead-v", TaskError("model_provider_unavailable", "missing"))
        self.assertTrue(svc.provider_circuit_open("reaction_review", "dead-v"))
        await svc.configure({"vision_review_provider": "live-v"}, revision=2)
        self.assertFalse(svc.provider_circuit_open("reaction_review", "dead-v"))

    def test_permanent_http_401_403_404_and_causes_classified_and_shared_single_circuit(self):
        self.assertEqual(PERMANENT_UPSTREAM_CONFIG_STATUSES, frozenset({401, 403, 404}))
        for status_code, cause in (
            (401, "provider_auth_rejected"),
            (403, "provider_auth_rejected"),
            (404, "model_or_endpoint_not_found"),
        ):
            self.assertTrue(is_permanent_model_config_error("model_not_started", status_code=status_code))
            self.assertTrue(
                is_permanent_model_config_error(
                    TaskError("model_not_started", "bad auth/model", details={"status_code": status_code, "cause": cause})
                )
            )
            self.assertTrue(
                is_permanent_model_config_error(
                    ResponseDiagnostics(failure=ModelFailure.TRANSPORT, status_code=status_code)
                )
            )
        self.assertFalse(is_permanent_model_config_error("model_not_started"))
        self.assertFalse(is_permanent_model_config_error("model_not_started", status_code=429))
        self.assertFalse(
            is_permanent_model_config_error(
                TaskError("model_not_started", "connect timeout", details={"cause": "connect_timeout"})
            )
        )

        # Shared BackgroundProviderCircuitBreaker between gateway and SemanticService (zero dual counters).
        now = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        shared_breaker = BackgroundProviderCircuitBreaker()
        sig_state = {"sig": "cat-1"}
        svc = SemanticService.__new__(SemanticService)
        svc.app = NS(
            now=lambda: now,
            gateway=NS(background_circuit=shared_breaker),
            router=NS(catalog_signature=lambda: sig_state["sig"], live_provider_ids=lambda: frozenset()),
            configuration=None,
        )
        svc.store = NS(settings=lambda: {"revision": 1, "analysis_provider": "bad-404"})
        # The gateway and semantic tasks share the provider circuit with semantic settings enabled.
        shared_breaker.record_failure(
            "bad-404", at=now, immediate=True, reason="http_404", signature=svc._provider_circuit_signature(),
        )
        self.assertTrue(svc.provider_circuit_open("group_slang", "bad-404"))
        self.assertTrue(shared_breaker.snapshot("bad-404", at=now)["permanent"])
        svc.record_provider_failure("group_slang", "bad-401", TaskError(
            "model_not_started", "auth", details={"status_code": 401}))
        self.assertTrue(shared_breaker.is_open(
            "bad-401", at=now, signature=svc._provider_circuit_signature()))
        # Config/catalog signature change wakes both simultaneously.
        sig_state["sig"] = "cat-2"
        self.assertFalse(svc.provider_circuit_open("group_slang", "bad-404"))
        self.assertEqual(shared_breaker.snapshot("bad-404", at=now)["state"], "closed")


class UnifiedGatewayPermanentCircuitTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles = (
            ModelTaskProfile("fixture.read", Lane.FOREGROUND, "primary", "FG supplement", "fb1", 10),
            ModelTaskProfile("fixture.background", Lane.BACKGROUND, "primary", "BG supplement", "fb1", 10),
        )
        from companion_v2.configuration.registry import FieldRegistry
        from companion_v2.configuration.service import ConfigurationService
        from companion_v2.model_gateway.budget import BudgetLedger

        base_fields = tuple(
            f for f in self.registry.fields.values() if not f.field_id.startswith("model.fixture.")
        )
        self.registry = FieldRegistry(
            version="models.circuit.v1",
            fields=base_fields + configuration_fields(self.profiles),
        )
        self.configuration = ConfigurationService(self.runtime, self.registry)
        ceiling = Amount(1000, 10000)
        self.budget_policy = BudgetPolicy(ceiling, ceiling, ceiling, ceiling, ceiling)
        self.providers = tuple(
            replace(self.provider(name), supports_model_override=True, model=f"{name}-model")
            for name in ("primary", "fb1")
        )
        self.sig_state = {"sig": "cat-v1"}
        self.router = ModelRouter(
            self.configuration,
            self.profiles,
            self.providers,
            catalog_signature=lambda: self.sig_state["sig"],
        )
        self.router.start(expected_generation=1)
        self.ledger = BudgetLedger(self.runtime, self.budget_policy)
        self.circuit = BackgroundProviderCircuitBreaker()
        self.gateway = LocalModelGateway(
            self.router, self.ledger, self.tasks, background_circuit=self.circuit,
        )

    async def test_background_401_404_fast_opens_shared_circuit_and_recovers_on_signature_change(self):
        self.responses["primary"] = ProviderResponse(
            "not_started",
            usage=Amount(0, 0),
            receipt_ref="primary:http-401",
            failure=ModelFailure.TRANSPORT,
            diagnostics=ResponseDiagnostics(
                completion_present=False,
                failure=ModelFailure.TRANSPORT,
                status_code=401,
                error_type="AuthenticationError",
            ),
        )
        self.responses["fb1"] = ProviderResponse(
            "generated", ModelDraft("fb1 ok", ()), Amount(10, 20), "fb1-ok-1",
        )

        # Call #1: background hits primary (HTTP 401) -> fails over to fb1 and IMMEDIATELY opens circuit!
        run1 = self.model_run("bg-401-1", kind="fixture.background")
        comp1 = await self.gateway.generate(run1, self.request())
        self.tasks.finish(run1.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(comp1.draft.text, "fb1 ok")
        self.assertEqual([name for name, _ in self.called], ["primary", "fb1"])
        snap = self.circuit.snapshot("primary", at=self.clock.now())
        self.assertEqual(snap["state"], "open")
        self.assertTrue(snap.get("permanent"))
        self.assertEqual(snap.get("reason"), "http_401")

        # Call #2 during cooldown: background goes straight to fb1 without hammering dead 401 primary!
        self.called.clear()
        run2 = self.model_run("bg-401-2", kind="fixture.background")
        comp2 = await self.gateway.generate(run2, self.request())
        self.tasks.finish(run2.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(comp2.draft.text, "fb1 ok")
        self.assertEqual([name for name, _ in self.called], ["fb1"])

        # Foreground is never deprioritized by background circuit.
        self.called.clear()
        self.responses["primary"] = ProviderResponse(
            "generated", ModelDraft("fg primary ok", ()), Amount(10, 20), "fg-ok",
        )
        fg_run = self.model_run("fg-unaffected", kind="fixture.read")
        fg_comp = await self.gateway.generate(fg_run, self.request())
        self.tasks.finish(fg_run.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(fg_comp.draft.text, "fg primary ok")
        self.assertEqual([name for name, _ in self.called], ["primary"])

        # Catalog/config signature update immediately wakes primary for background lane!
        self.sig_state["sig"] = "cat-v2"
        self.called.clear()
        run3 = self.model_run("bg-recovered", kind="fixture.background")
        comp3 = await self.gateway.generate(run3, self.request())
        self.tasks.finish(run3.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(comp3.draft.text, "fg primary ok")
        self.assertEqual([name for name, _ in self.called], ["primary"])
        self.assertEqual(self.circuit.snapshot("primary", at=self.clock.now())["state"], "closed")


if __name__ == "__main__":
    unittest.main()
