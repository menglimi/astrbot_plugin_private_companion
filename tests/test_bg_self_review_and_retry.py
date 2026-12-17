"""后台任务自我复盘退避、同通道重试白名单与调度退避回归测试。

覆盖内容：
1. role.self_review 6 小时退避（读取 RunResult.failure_code）、输出契约统一与柔韧解析；
2. model_gateway 后台结构化 JSON 同通道重试白名单（含 calendar_planning 与 json_schema）；
3. background_streaming_policy 默认保持 "inherit" 且保留 "off" 显式选项；
4. tick_offload（stage_self_review / stage_state_maintenance）配置退避恢复与周期维护指数退避。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import inspect
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from astrbot_host.model_settings import (
    background_streaming_policy_resolver,
    normalize_background_streaming_policy,
)
from astrbot_host.settings import HostSettings
from companion_v2.adapters.astrbot.model_wire import BACKGROUND_OUTPUT_NOTES
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    ModelDraft,
    PromptRequest,
)
from companion_v2.execution.models import Lane, TaskError, TaskResult, TaskSpec, encode, stamp
from companion_v2.execution.runner import TaskRun
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.host.tick_offload import stage_self_review, stage_state_maintenance
from companion_v2.model_gateway.budget import BudgetLedger
from companion_v2.model_gateway.failures import ConfigErrorBackoff, ModelFailure
from companion_v2.model_gateway.models import (
    Amount,
    BACKGROUND_STREAMING_POLICIES,
    BudgetPolicy,
    DEFAULT_BACKGROUND_STREAMING_POLICY,
    ModelTaskProfile,
    ProviderResponse,
)
from companion_v2.model_gateway.response_diagnostics import ResponseDiagnostics
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.model_gateway.service import (
    BACKGROUND_VALIDATION_RETRY_FORMATS,
    BACKGROUND_WIRE_RETRY_FORMATS,
    LocalModelGateway,
    is_background_structured_format,
)
from companion_v2.role_work.journal import self_review
from companion_v2.role_work.journal.self_review_service import (
    OUTPUT_FAILURE_RETRY_SECONDS,
    OUTPUT_FORMAT,
    SelfReviewService,
    self_review_profile,
)
from companion_v2.role_work.state.maintenance import StateMaintenance
from companion_v2.storage.runtime import StorageRuntime
from tests.test_host_application import HostFixture
from tests.test_model_gateway import ModelFixture
from tests.test_role_tool_loop import answered


REPO_ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


class SelfReviewResilienceAndBackoffTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (self_review_profile("primary", max_output_tokens=256),)
        self.registry = FieldRegistry(
            version="self-review.v1",
            fields=configuration_fields(self.profiles),
        )

    def test_prompt_notes_unify_rule_feedback_and_no_change_contract(self):
        note = BACKGROUND_OUTPUT_NOTES["role_self_review"]
        self.assertIn("rule_feedback", note)
        self.assertIn("no_change", note)
        self.assertNotIn("顶层只允许 summary 和 guidance 两个字段", note)

    def test_resilient_parser_cleans_minor_quirks_and_drops_single_bad_entries(self):
        allowed = {"reply:a", "reply:b"}
        payload = {
            "summary": "  今天整体回复节奏比较自然。 ",
            "extra_top_reasoning": "ignored top-level field",
            "guidance": [
                {
                    "kind": "keep",
                    "observation": "先接住情绪再回答",
                    "next_action": "继续保持这个节奏",
                    "confidence": "0.85",
                    "evidence_handles": [" reply:a ", "reply:a", "reply:hallucinated"],
                    "expires_at": (NOW + timedelta(hours=3)).replace(tzinfo=None).isoformat(),
                    "extra_item_note": "ignored",
                },
                {
                    "kind": "try_next_time",
                    "observation": "过期时间比当前早",
                    "next_action": "顺延成短期有效",
                    "confidence": 0.5,
                    "evidence_handles": ["reply:b"],
                    "expires_at": (NOW - timedelta(minutes=10)).isoformat(),
                },
                {
                    "kind": "no_change",
                    "observation": "",
                    "next_action": "",
                    "confidence": 0.9,
                    "evidence_handles": [],
                    "expires_at": "",
                },
                {
                    "kind": "unknown_kind",
                    "observation": "坏条目",
                    "next_action": "丢弃",
                    "confidence": 0.5,
                    "evidence_handles": ["reply:a"],
                    "expires_at": (NOW + timedelta(hours=4)).isoformat(),
                },
                {
                    "kind": "keep",
                    "observation": "缺少有效证据的坏条目",
                    "next_action": "丢弃",
                    "confidence": 0.5,
                    "evidence_handles": ["reply:does-not-exist"],
                    "expires_at": (NOW + timedelta(hours=4)).isoformat(),
                },
            ],
            "rule_feedback": [
                {
                    "signal_id": "sig-good",
                    "verdict": "POSITIVE",
                    "evidence_handle": "reply:a",
                    "extra_fb_note": "ignored",
                },
                {
                    "signal_id": "sig-bad-verdict",
                    "verdict": "maybe",
                    "evidence_handle": "reply:a",
                },
                {
                    "signal_id": "sig-bad-handle",
                    "verdict": "negative",
                    "evidence_handle": "reply:missing",
                },
                "not-an-object",
            ],
        }
        with self.assertLogs("companion_v2.role_work.journal.self_review", level="WARNING") as logs:
            parsed = self_review.parse_output(
                json.dumps(payload, ensure_ascii=False),
                allowed_evidence=allowed,
                now=NOW,
                allowed_signal_ids={"sig-good", "sig-bad-verdict", "sig-bad-handle"},
            )
        self.assertEqual(parsed.summary, "今天整体回复节奏比较自然。")
        self.assertEqual(len(parsed.guidance), 3)
        self.assertEqual(parsed.guidance[0].kind, "keep")
        self.assertEqual(parsed.guidance[0].evidence_handles, ("reply:a",))
        self.assertEqual(parsed.guidance[0].expires_at, NOW + timedelta(hours=3))
        self.assertEqual(parsed.guidance[1].kind, "try_next_time")
        self.assertGreater(parsed.guidance[1].expires_at, NOW)
        self.assertEqual(parsed.guidance[2].kind, "no_change")
        self.assertEqual(parsed.guidance[2].evidence_handles, ())
        self.assertEqual(len(parsed.rule_feedback), 1)
        self.assertEqual(parsed.rule_feedback[0].signal_id, "sig-good")
        self.assertEqual(parsed.rule_feedback[0].verdict, "positive")
        joined = "\n".join(logs.output)
        self.assertIn("reject_code=invalid_kind", joined)
        self.assertIn("reject_code=invalid_evidence", joined)
        self.assertIn("reject_code=invalid_rule_feedback_verdict", joined)
        self.assertIn("reject_code=invalid_rule_feedback_evidence", joined)

    def test_unrecoverable_shape_logs_warning_with_reject_subcode(self):
        with self.assertLogs("companion_v2.role_work.journal.self_review", level="WARNING") as logs:
            with self.assertRaises(ValueError) as raised:
                self_review.parse_output(
                    '{"review": "missing summary and guidance"}',
                    allowed_evidence={"reply:a"},
                    now=NOW,
                )
        self.assertEqual(str(raised.exception), "invalid_shape")
        self.assertTrue(any("reject_code=invalid_shape" in line for line in logs.output))

    async def test_invalid_self_review_output_preserves_real_code_and_activates_6h_backoff(self):
        host = await self.start()
        app = host.application
        for idx in range(2):
            self.clock.advance(timedelta(minutes=2))
            batch = host.receive(self.event(f"sr-turn-{idx}", text=f"聊聊第 {idx} 句", at=self.clock.now())).unwrap()
            self.advance(app)
            self.assertEqual((await self.done(app, batch))["state"], "complete")
        context = self.context(app, batch)
        app.state_maintenance.bind(context, "原角色人格提示")

        review_calls = []

        async def bad_review(envelope):
            if envelope.original.output_format != OUTPUT_FORMAT:
                return answered("收到")
            review_calls.append(envelope)
            return answered('{"review": {"note": "wrong top-level keys"}}')

        self.model_behavior = bad_review
        cursor_key, _ = app.self_review._cursor(context)
        run_at = self.clock.now()
        report = await app.self_review._run_scheduled(context, "原角色人格提示", cursor_key, run_at)

        self.assertEqual(len(review_calls), 2)
        self.assertEqual(review_calls[0].original.instruction, review_calls[1].original.instruction)
        self.assertIn("校验错误", review_calls[1].original.user_instruction)

        self.assertEqual(report["code"], "self_review_output_invalid")
        self.assertEqual(app.self_review.status(context)["code"], "self_review_output_invalid")
        self.assertEqual(
            app.self_review.next_checks[context.key],
            self.clock.now() + timedelta(seconds=OUTPUT_FAILURE_RETRY_SECONDS),
        )
        self.assertGreaterEqual(OUTPUT_FAILURE_RETRY_SECONDS, 6 * 3600)


class ModelGatewaySameChannelRetryTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        ceiling = Amount(100_000, 1_000_000)
        self.ledger = BudgetLedger(self.runtime, BudgetPolicy(ceiling, ceiling, ceiling, ceiling, ceiling))
        self.gateway = LocalModelGateway(self.router, self.ledger, self.tasks)

    def _claim_bg(self, task_id: str) -> TaskRun:
        now = self.clock.now()
        spec = TaskSpec(
            task_id, self.context, "fixture.background", "ref-" + task_id, "key-" + task_id,
            now, now + timedelta(seconds=120),
        )
        self.tasks.submit(spec).unwrap()
        claim = self.tasks.claim(Lane.BACKGROUND).unwrap().claim
        self.assertIsNotNone(claim)
        self.tasks.begin(claim).unwrap()
        return TaskRun(self.tasks, claim, self.tasks.read(self.context, task_id).unwrap())

    def _bg_request(self, output_format: str, *, use_inbound_event: bool = False) -> PromptRequest:
        base = self.request()
        event = (
            base.event
            if use_inbound_event
            else BackgroundPromptTrigger(
                f"bg-{output_format}", self.context.actor.principal, self.context.scope, self.clock.now(),
            )
        )
        return replace(
            base,
            event=event,
            output_format=output_format,
            response_format="json_object" if output_format == "role_self_review" else "text",
        )

    def test_structured_background_predicate_and_whitelists_cover_all_structured_tasks(self):
        for fmt in (
            "role_self_review",
            "role_growth_progress",
            "journal",
            "journal_derivatives",
            "journal_selection",
            "role_reading",
            "calendar_planning",
            "role_state",
            "proactive_contact",
            "proactive_plan",
            "role_expression_learning",
            "role_expression_review",
            "poke_reply",
            "content_authoring",
            "image_review",
            "screen_interpretation",
            "phone_action",
        ):
            self.assertIn(fmt, BACKGROUND_VALIDATION_RETRY_FORMATS)
            self.assertTrue(is_background_structured_format(fmt))
        for fmt in (
            "calendar_planning",
            "role_self_review",
            "role_growth_progress",
            "journal",
            "journal_derivatives",
            "journal_selection",
        ):
            self.assertIn(fmt, BACKGROUND_WIRE_RETRY_FORMATS)
        self.assertTrue(is_background_structured_format("role_future_structured_json"))
        self.assertFalse(is_background_structured_format("conversation"))
        self.assertFalse(is_background_structured_format("memory_reflection"))

    async def test_wire_decode_retries_same_primary_first_for_self_review_growth_and_journal(self):
        for idx, (fmt, use_inbound) in enumerate((
            ("role_self_review", False),
            ("role_growth_progress", False),
            ("journal", True),
            ("journal_derivatives", True),
        )):
            with self.subTest(output_format=fmt):
                self.called.clear()
                with self.runtime.transaction() as conn:
                    conn.execute("DELETE FROM model_call_accounts")
                    conn.execute("DELETE FROM model_budget_accounts")

                attempts = []

                async def primary_fn(envelope):
                    attempts.append(envelope)
                    if len(attempts) == 1:
                        return ProviderResponse(
                            "unknown",
                            usage=Amount(12, 30),
                            failure=ModelFailure.WIRE_DECODE,
                            receipt_ref=f"bad-{fmt}",
                        )
                    return ProviderResponse("generated", ModelDraft('{"ok": true}', ()), Amount(15, 40), f"ok-{fmt}")

                self.responses["primary"] = primary_fn
                self.responses["fallback"] = ProviderResponse(
                    "generated",
                    ModelDraft('{"from": "fallback-provider"}', ()),
                    Amount(15, 40),
                    "fallback-provider-should-not-run",
                )
                run = self._claim_bg(f"bg-retry-{idx}")
                completion = await self.gateway.generate(run, self._bg_request(fmt, use_inbound_event=use_inbound))
                self.tasks.finish(run.claim, TaskResult("succeeded")).unwrap()

                self.assertEqual(completion.draft.text, '{"ok": true}')
                # 留在主通道复用热前缀缓存，未提前切换备用通道 fallback-provider
                self.assertEqual([name for name, _ in self.called], ["primary", "primary"])
                self.assertEqual(attempts[0].original.instruction, attempts[1].original.instruction)
                self.assertIn("校验错误", attempts[1].original.user_instruction)

    async def test_falls_back_to_fallback_provider_only_after_same_channel_retry_fails_or_on_real_outage(self):
        # 情况 1：主通道连续 WIRE_DECODE -> 先在主通道带错重试 1 次，仍失败才切 fallback-provider
        self.responses["primary"] = ProviderResponse(
            "unknown", usage=Amount(12, 30), failure=ModelFailure.WIRE_DECODE, receipt_ref="bad-always",
        )
        self.responses["fallback"] = ProviderResponse(
            "generated",
            ModelDraft('{"from": "fallback-provider"}', ()),
            Amount(15, 40),
            "fallback-provider-ok",
        )
        run1 = self._claim_bg("bg-wire-fail-twice")
        completion1 = await self.gateway.generate(run1, self._bg_request("role_self_review"))
        self.tasks.finish(run1.claim, TaskResult("succeeded")).unwrap()
        self.assertEqual(completion1.draft.text, '{"from": "fallback-provider"}')
        self.assertEqual([name for name, _ in self.called], ["primary", "primary", "fallback"])

        # 情况 2：主通道真实故障（HTTP 502 / EmptyModelOutputError）-> 直接切 fallback-provider
        for case_name, outage_resp in (
            (
                "http-502",
                ProviderResponse(
                    "unknown",
                    failure=ModelFailure.TRANSPORT,
                    diagnostics=ResponseDiagnostics(
                        completion_present=False, failure=ModelFailure.TRANSPORT, status_code=502,
                    ),
                ),
            ),
            (
                "empty-model-output",
                ProviderResponse(
                    "unknown",
                    failure=ModelFailure.NATIVE_PARSE,
                    diagnostics=ResponseDiagnostics(
                        completion_present=False,
                        failure=ModelFailure.NATIVE_PARSE,
                        error_type="EmptyModelOutputError",
                    ),
                ),
            ),
        ):
            with self.subTest(outage=case_name):
                self.called.clear()
                with self.runtime.transaction() as conn:
                    conn.execute("DELETE FROM model_call_accounts")
                    conn.execute("DELETE FROM model_budget_accounts")
                self.responses["primary"] = outage_resp
                run_out = self._claim_bg(f"bg-outage-{case_name}")
                comp = await self.gateway.generate(run_out, self._bg_request("role_self_review"))
                self.tasks.finish(run_out.claim, TaskResult("succeeded")).unwrap()
                self.assertEqual(comp.draft.text, '{"from": "fallback-provider"}')
                self.assertEqual([name for name, _ in self.called], ["primary", "fallback"])

    def test_model_gateway_retries_json_schema_wire_decode_before_failover(self):
        self.assertIn("calendar_planning", BACKGROUND_WIRE_RETRY_FORMATS)
        self.assertTrue(is_background_structured_format("calendar_planning"))
        chain_src = inspect.getsource(LocalModelGateway._generate_chain)
        idx = chain_src.index("raise _BackgroundFormatRejected(")
        guard_window = chain_src[max(0, idx - 700):idx]
        self.assertIn("is_background_structured_format(envelope.original.output_format)", guard_window)
        self.assertNotIn('response_format != "json_schema"', guard_window)


class BackgroundStreamingInheritDefaultTests(unittest.TestCase):
    def test_inherit_is_default_and_off_remains_explicit_option(self):
        self.assertEqual(DEFAULT_BACKGROUND_STREAMING_POLICY, "inherit")
        self.assertEqual(BACKGROUND_STREAMING_POLICIES, ("inherit", "on", "off"))
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        spec = schema["model"]["items"]["background_streaming_policy"]
        self.assertEqual(spec["default"], "inherit")
        self.assertIn("off", spec["options"])
        self.assertEqual(HostSettings.parse({}).background_streaming_policy, "inherit")
        self.assertEqual(normalize_background_streaming_policy(None), "inherit")
        self.assertEqual(normalize_background_streaming_policy("off"), "off")
        resolver = background_streaming_policy_resolver(lambda: {})
        bg_profile = ModelTaskProfile("role.self_review", Lane.BACKGROUND, "p1", "review")
        self.assertEqual(resolver(None, bg_profile), "inherit")


class BackgroundOffloadAndPeriodicBackoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_stage_self_review_config_backoff_recovery_and_non_config_backoff(self):
        now = datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)
        backoff = ConfigErrorBackoff(base_seconds=300, max_seconds=3600)
        sig_state = {"sig": "v1"}
        priv_scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u1", "bot-1", "acc-1", "c1", "s1")
        ctx = NS(key="priv-ctx-1", scope=priv_scope)
        recorded_config = []
        recorded_fail = []

        sr = SelfReviewService.__new__(SelfReviewService)
        sr.closed = False
        sr.workers = {}
        sr.results = {}
        sr.next_checks = {}
        sr.cursor = 0
        sr.tasks = NS(now=lambda: now)
        sr.gateway = NS(router=NS(profiles={"role.self_review": object()}))
        sr.app = NS(state_maintenance=NS(bindings={ctx.key: (ctx, "inst", None)}), night_burst=None, notify=lambda: None)
        sr._backoff = lambda: backoff
        sr._routing_signature = lambda: sig_state["sig"]
        sr._record_config_backoff = lambda k, at, code: (
            recorded_config.append((k, code)),
            sr.next_checks.__setitem__(k, backoff.record_failure(k, at, code=code, signature=sig_state["sig"])[0]),
        )
        sr._record_failure = lambda _c, state, code, _at: recorded_fail.append((state, code))
        sr.due = lambda _c, _at: True
        sr.prepare = lambda _c, _i, _at: (_ for _ in ()).throw(
            TaskError("model_provider_unavailable", "provider missing")
        )

        offload = stage_self_review(sr)
        self.assertEqual(offload.kind, "offload")
        self.assertIsNone(offload.scan())
        self.assertEqual(recorded_config, [(ctx.key, "model_provider_unavailable")])
        self.assertEqual(sr.next_checks[ctx.key], now + timedelta(seconds=300))

        self.assertEqual(stage_self_review(sr).kind, "skip")

        sig_state["sig"] = "v2"
        sr.prepare = lambda _c, _i, _at: (_ for _ in ()).throw(
            TaskError("transient_prepare_issue", "transient")
        )
        offload2 = stage_self_review(sr)
        self.assertEqual(offload2.kind, "offload")
        self.assertIsNone(offload2.scan())
        self.assertGreater(sr.next_checks[ctx.key], now + timedelta(seconds=30))

    def test_periodic_state_maintenance_exponential_backoff_and_reset(self):
        with tempfile.TemporaryDirectory(prefix="periodic-backoff-") as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-1")
            try:
                now = datetime(2026, 12, 17, 1, 0, tzinfo=timezone.utc)
                maint = StateMaintenance(runtime)
                maint.tasks = NS(now=lambda: now)
                maint.app = NS(router=None, configuration=None)
                sched_key = "sched-periodic-1"
                with runtime.transaction() as conn:
                    conn.execute(
                        """INSERT INTO role_state_schedules
                        (context_key, context_json, settings_json, enabled, next_at, revision, result_json)
                        VALUES (?, '{}', '{}', 1, ?, 1, NULL)""",
                        (sched_key, stamp(now + timedelta(minutes=30))),
                    )
                err_payload = encode({"state": "failed", "code": "model_transport_failed", "retryable": True})
                expected_minutes = [5, 15, 30, 60, 60]
                for mins in expected_minutes:
                    maint.persist_reaped_workers(((sched_key, err_payload, True, 1, True, None),))
                    row = runtime.read_one(
                        "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (sched_key,)
                    )
                    self.assertEqual(row["next_at"], stamp(now + timedelta(minutes=mins)))

                ok_payload = encode({"state": "succeeded"})
                maint.persist_reaped_workers(((sched_key, ok_payload, False, 1, False, None),))
                self.assertNotIn(sched_key, maint._periodic_failure_counts)
            finally:
                runtime.close()

    def test_stage_state_maintenance_passes_error_and_detects_recovery(self):
        src = inspect.getsource(stage_state_maintenance)
        self.assertIn("detect_recovery", src)
        self.assertIn("error=error", src)


if __name__ == "__main__":
    unittest.main()
