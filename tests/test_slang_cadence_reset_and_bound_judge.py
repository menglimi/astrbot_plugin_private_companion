"""Regression tests for group slang timeout, cadence thinking budget, KV-drift reset, and unanchored bound-role judge."""

import asyncio
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    forget_core_request_kv_prefix_window,
    observe_core_request_kv_prefix_drift,
)
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.execution.models import AudienceRef, TaskContext, encode
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    ScopeKind,
    ScopeRef,
    SourceRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
)
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.memory.group.slang import GroupSlang, _analysis_timeout
from companion_v2.model_gateway.aux_dispatch import (
    DEFAULT_THINKING_OUTPUT_FLOOR,
    HIGH_EFFORT_THINKING_OUTPUT_FLOOR,
    adapt_aux_llm_output_tokens,
    is_thinking_model_provider,
)
from companion_v2.proactive.cadence import ProactiveCadenceAssistant, analyze_recent_cadence
from companion_v2.proactive.contact_models import ContactIntent, ContactJob
from companion_v2.proactive.models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from companion_v2.storage.semantic import SemanticStore
from tests.test_management_access import NOW
from tests.test_proactive_appointments_and_judge import JudgeFixture


class SlangAnalysisTimeoutTests(unittest.IsolatedAsyncioTestCase):
    def _group_context(self) -> TaskContext:
        scope = ScopeRef("inst-1", "onebot_qq", ScopeKind.GROUP, "group-9001", "bot-1", "acc-1", "conv-1", "sess-1")
        subject = SubjectRef("inst-1", SubjectKind.HUMAN, "human-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "onebot_qq", "user-1", "bot-1", "acc-1")
        actor = ResolvedIdentity(principal, subject, "binding-1", 1, 1)
        role_binding = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        return TaskContext(actor, role_binding, AudienceRef(scope, (subject,)))

    async def test_slang_observe_uses_analysis_timeout_seconds_and_keeps_fast_search_timeout(self):
        group_context = self._group_context()
        ctx_json = encode(group_context)
        sample_texts = [
            "今晚还开不开小灯呀？老地方挂小灯、打麻将、吃夜宵",
            "小灯开了叫我一声，老地方打麻将再吃夜宵",
            "昨天挂小灯聊太晚，今晚还去老地方吃夜宵吗",
        ]
        rows = [
            {
                "batch_id": "b-1",
                "position": idx,
                "event_json": json.dumps({"received_at": f"2026-12-12T10:00:0{idx}+00:00"}),
                "context_json": ctx_json,
                "text": text,
            }
            for idx, text in enumerate(sample_texts)
        ]

        async def read_all_async(_sql, _params=()):
            return rows

        def input_ref(row):
            idx = row["position"]
            return SourceRef(f"src-{idx}", "group.input", group_context.scope, VersionRef(f"src-{idx}", 1), NOW)

        def access_input(_context, ref):
            idx = int(ref.source_id.split("-")[1])
            return SimpleNamespace(payload=sample_texts[idx]), None, None

        analyze_calls = []
        search_calls = []

        async def slow_analyze(provider, prompt):
            analyze_calls.append((provider, prompt))
            # Slower than 0.05s retrieval timeout_seconds, well within 5s analysis_timeout_seconds.
            await asyncio.sleep(0.12)
            if "挑出最多" in prompt:
                return ["小灯"]
            if "仅凭常见公开语言知识" in prompt:
                return {"known": False, "meaning": ""}
            if "仅依据下列本群发言样例" in prompt:
                return {"meaning": "深夜连麦暗号", "usage": "约深夜语聊", "confidence": 0.9}
            return [{
                "term": "小灯",
                "meaning": "深夜连麦暗号",
                "usage": "约深夜语聊",
                "confidence": 0.9,
                "evidence": [0, 1],
            }]

        async def fast_search(term, limit):
            search_calls.append((term, limit))
            await asyncio.sleep(0.01)
            return [{"title": "示例", "snippet": "参考"}]

        with TemporaryDirectory() as td:
            store = SemanticStore(Path(td))
            cfg = store.settings()
            cfg.update({
                "slang_enabled": True,
                "slang_learning": True,
                "slang_web_search_enabled": True,
                "slang_web_search_candidates": 2,
                "slang_web_search_results": 2,
                "slang_contrast_filter_enabled": True,
                "timeout_seconds": 0.05,
                "analysis_timeout_seconds": 5,
                "learning_interval_seconds": 0,
                "analysis_provider": "primary-llm",
            })
            store.settings = lambda: dict(cfg)

            failures = []
            successes = []
            runtime = SimpleNamespace(read_all_async=read_all_async, read_all=lambda *_a, **_k: ())
            access = SimpleNamespace(
                check=lambda *_a, **_k: None,
                input=access_input,
                _input_for_owner=lambda _owner, _ref: None,
            )
            group_context_store = SimpleNamespace(input_ref=input_ref)
            group_memory = SimpleNamespace(access=access, runtime=runtime, messages=SimpleNamespace(group_context=group_context_store))
            messages = SimpleNamespace(group_memory=group_memory, group_context=group_context_store)
            group_memory.messages = messages
            port = SimpleNamespace(
                analyze=slow_analyze,
                slang_search=SimpleNamespace(available=True, search=fast_search),
            )
            service = SimpleNamespace(
                store=store,
                gateway=SimpleNamespace(port=port),
                app=SimpleNamespace(messages=messages),
                owner=lambda _ctx: "group-owner-1",
                provider_circuit_open=lambda _scope, _pid: False,
                record_provider_failure=lambda scope, pid, err: failures.append((scope, pid, err)),
                record_provider_success=lambda scope, pid: successes.append((scope, pid)),
            )
            slang = GroupSlang(service)
            await slang.observe(group_context, "b-1")

            self.assertEqual(failures, [])
            self.assertEqual(successes, [("group_slang", "primary-llm")])
            self.assertGreaterEqual(len(analyze_calls), 2)
            self.assertEqual(search_calls, [("小灯", 2)])
            saved = store.list("group-owner-1", "slang", limit=10)
            self.assertTrue(any(item["payload"]["term"] == "小灯" for item in saved))

    async def test_contrast_infer_term_defaults_to_analysis_timeout_seconds(self):
        async def slow_analyze(provider, prompt):
            await asyncio.sleep(0.12)
            if "仅凭常见公开语言知识" in prompt:
                return {"known": False, "meaning": ""}
            return {"meaning": "本群自创梗", "usage": "调侃用", "confidence": 0.88}

        with TemporaryDirectory() as td:
            store = SemanticStore(Path(td))
            service = SimpleNamespace(
                store=store,
                gateway=SimpleNamespace(port=SimpleNamespace(analyze=slow_analyze)),
                app=SimpleNamespace(messages=SimpleNamespace(group_memory=SimpleNamespace())),
                owner=lambda _ctx: "group-owner-1",
            )
            slang = GroupSlang(service)
            cfg = {
                "enabled": False,
                "analysis_provider": "primary-llm",
                "timeout_seconds": 0.05,
                "analysis_timeout_seconds": 5,
            }
            result = await slang.contrast_infer_term(
                cfg, "测试群梗", [{"index": 0, "text": "又开始测试群梗了"}],
            )
            if "contrast_valid" in result:
                self.assertTrue(result["contrast_valid"])
            self.assertTrue(result["is_group_specific"])

    def test_analysis_timeout_helper_fallback_order(self):
        self.assertEqual(_analysis_timeout({"timeout_seconds": 5, "analysis_timeout_seconds": 60}), 60.0)
        self.assertEqual(_analysis_timeout({"timeout_seconds": 7}), 7.0)
        self.assertEqual(_analysis_timeout({}), 30.0)


class CadenceThinkingOutputHeadroomTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    def test_adapt_aux_llm_output_tokens_matrix(self):
        plain_provider = SimpleNamespace(model="gpt-4o-mini", maximum_output_tokens=4096, config={})
        self.assertFalse(is_thinking_model_provider(plain_provider))
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, plain_provider, reasoning_policy="inherit"),
            120,
        )

        high_effort_provider = SimpleNamespace(
            model="gemini-4-hydrogen",
            maximum_output_tokens=8192,
            config={"custom_extra_body": {"reasoning_effort": "high"}},
        )
        self.assertTrue(is_thinking_model_provider(high_effort_provider))
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_effort_provider, reasoning_policy="inherit"),
            HIGH_EFFORT_THINKING_OUTPUT_FLOOR,
        )
        # Explicitly opting into reasoning_policy="off" keeps the tight cap.
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_effort_provider, reasoning_policy="off"),
            120,
        )
        # Explicitly opting into "low" uses the standard thinking floor, not high-effort floor.
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_effort_provider, reasoning_policy="low"),
            DEFAULT_THINKING_OUTPUT_FLOOR,
        )

        # Provider ceiling always wins.
        tight_provider = SimpleNamespace(
            model="o3-mini",
            maximum_output_tokens=1024,
            config={"reasoning_effort": "high"},
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, tight_provider, reasoning_policy="inherit"),
            1024,
        )

        # Gemini / Anthropic thinking configs are recognized as thinking-capable.
        gm_provider = SimpleNamespace(
            model="gemini-custom",
            maximum_output_tokens=4096,
            config={"gm_thinking_config": {"budget": 1024}},
        )
        anth_provider = SimpleNamespace(
            model="claude-custom",
            maximum_output_tokens=4096,
            config={"anth_thinking_config": {"type": "enabled", "budget_tokens": 1024}},
        )
        self.assertTrue(is_thinking_model_provider(gm_provider))
        self.assertTrue(is_thinking_model_provider(anth_provider))
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, gm_provider, reasoning_policy="inherit"),
            DEFAULT_THINKING_OUTPUT_FLOOR,
        )

    async def test_routed_cadence_llm_keeps_inherit_policy_and_lifts_output_headroom(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        at = app.now()

        captured = []

        class _ThinkingProvider:
            binding = SimpleNamespace(provider="thinking-primary")
            model = "gemini-4-hydrogen"
            maximum_output_tokens = 8192
            capabilities = ("text",)
            config = {"custom_extra_body": {"reasoning_effort": "high"}}

            async def generate(self, envelope):
                captured.append(envelope)
                return SimpleNamespace(
                    status="generated",
                    draft=SimpleNamespace(text='{"posture":"drop_fragment"}'),
                )

        thinking_provider = _ThinkingProvider()
        app.proactive.gateway.router.selected_route = lambda *_args, **_kwargs: (
            "thinking-primary",
            "",
            [thinking_provider],
        )
        app.proactive.gateway.router.reasoning_policy_resolver = lambda *_args, **_kwargs: "inherit"

        opportunity = Opportunity("opp-cadence", context.scope, at, at + timedelta(minutes=30))
        intent = ContactIntent(
            "chat",
            Thought(
                "th-cadence",
                opportunity,
                ThoughtKind.CONVERSATION,
                "随口打个招呼",
                EvidenceSnapshot(context.scope, at),
                1.0,
            ),
        )
        job = ContactJob(context, intent, "温柔自然的角色人格", "req-hash", "pref-tok", (), 1, 1.0, None, None, None)

        async def caller(*, stage, instruction, payload, max_output_tokens=256):
            return await app.proactive._call_routed_cadence_llm(
                job,
                stage=stage,
                instruction=instruction,
                payload=payload,
                at=at,
                max_output_tokens=max_output_tokens,
            )

        telemetry = analyze_recent_cadence((), purpose="chat")
        pick = await ProactiveCadenceAssistant().select_posture(
            telemetry,
            engine="llm",
            purpose="chat",
            thought="随口打个招呼",
            llm_caller=caller,
        )
        self.assertEqual(pick.posture, "drop_fragment")
        self.assertEqual(pick.source, "llm_router")
        self.assertEqual(len(captured), 1)
        # Principle of Least Surprise: never override reasoning_policy="inherit".
        self.assertEqual(captured[0].reasoning_policy, "inherit")
        # High-effort thinking headroom prevents 120-token reasoning starvation.
        self.assertEqual(captured[0].max_output_tokens, HIGH_EFFORT_THINKING_OUTPUT_FLOOR)


class KVPrefixResetHygieneTests(unittest.IsolatedAsyncioTestCase):
    def test_forget_window_clears_reset_window_without_affecting_other_windows(self):
        warn_logger = MagicMock()
        guard = KVPrefixDriftGuard(guard_logger=warn_logger)

        def make_event(target_id, scope_kind="group"):
            state = {"prepared": {"target_id": target_id, "channel": scope_kind, "instruction": "固定人设"}}
            return SimpleNamespace(
                unified_msg_origin=f"onebot_qq:GroupMessage:{target_id}",
                get_extra=lambda key, default=None: state if key == CORE_REPLY_CONTEXT_EXTRA else default,
            )

        ev_a = make_event("group-a")
        ev_b = make_event("group-b")
        req_a1 = SimpleNamespace(system_prompt="固定前缀\n<group_regulars>\n老成员A\n</group_regulars>", func_tool=None)
        req_a2 = SimpleNamespace(system_prompt="固定前缀\n<group_regulars>\n刷新成员B\n</group_regulars>", func_tool=None)
        req_b1 = SimpleNamespace(system_prompt="固定前缀\n<group_regulars>\n群B旧成员\n</group_regulars>", func_tool=None)
        req_b2 = SimpleNamespace(system_prompt="固定前缀\n<group_regulars>\n群B意外漂移\n</group_regulars>", func_tool=None)

        obs_a1 = observe_core_request_kv_prefix_drift(guard, ev_a, req_a1)
        obs_b1 = observe_core_request_kv_prefix_drift(guard, ev_b, req_b1)
        self.assertEqual((obs_a1.status, obs_b1.status), ("baseline", "baseline"))

        # Simulate /reset on group-a only.
        removed = forget_core_request_kv_prefix_window(
            guard,
            target=SimpleNamespace(target_id="group-a"),
            event=ev_a,
        )
        self.assertEqual(removed, 1)

        # Post-reset refreshed <group_regulars> in group-a establishes a clean baseline with zero WARN.
        obs_a2 = observe_core_request_kv_prefix_drift(guard, ev_a, req_a2)
        self.assertEqual(obs_a2.status, "baseline")
        self.assertFalse(obs_a2.alert_emitted)
        warn_logger.warning.assert_not_called()

        # Unrelated group-b still detects genuine same-day drift.
        obs_b2 = observe_core_request_kv_prefix_drift(guard, ev_b, req_b2)
        self.assertEqual(obs_b2.status, "drift")
        self.assertTrue(obs_b2.alert_emitted)
        warn_logger.warning.assert_called_once()

    async def test_observe_companion_context_reset_hook_evicts_only_handled_non_replayed_window(self):
        from tests.test_main_no_reply import ENTRY

        guard = KVPrefixDriftGuard()
        guard.observe(
            window_key="group-reset-target",
            scope_kind="group",
            calendar_day="2026-12-12",
            expected_revision_signature="rev-1",
            system_prompt="<group_regulars>before</group_regulars>",
        )
        guard.observe(
            window_key="group-other-target",
            scope_kind="group",
            calendar_day="2026-12-12",
            expected_revision_signature="rev-1",
            system_prompt="<group_regulars>stay</group_regulars>",
        )

        target_obj = SimpleNamespace(target_id="group-reset-target")
        cleared_targets = []
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._kv_prefix_drift_guard = guard
        plugin._clear_private_held_images_for_target = lambda t: cleared_targets.append(t)

        # Replayed reset must NOT evict the baseline.
        plugin.staging = SimpleNamespace(
            observe_context_reset=AsyncMock(return_value=Outcome.success({"handled": True, "replayed": True})),
            target_for_event=lambda _ev: target_obj,
        )
        event = SimpleNamespace(unified_msg_origin="onebot_qq:GroupMessage:10001", get_extra=lambda *_a, **_k: None)
        await plugin.observe_companion_context_reset(event)
        self.assertEqual(guard.window_count(), 2)
        self.assertEqual(cleared_targets, [])

        # Fresh handled reset clears both held images and only the reset window's KV baseline.
        plugin.staging.observe_context_reset = AsyncMock(
            return_value=Outcome.success({"handled": True, "replayed": False}),
        )
        await plugin.observe_companion_context_reset(event)
        self.assertEqual(cleared_targets, [target_obj])
        self.assertEqual(guard.window_count(), 1)
        obs = guard.observe(
            window_key="group-reset-target",
            scope_kind="group",
            calendar_day="2026-12-12",
            expected_revision_signature="rev-1",
            system_prompt="<group_regulars>after</group_regulars>",
        )
        self.assertEqual(obs.status, "baseline")


class UnanchoredExternalProactiveJudgeGuardTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_unanchored_external_share_after_reset_uses_bound_role_and_judges_cleanly(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 60,
            "idle_seconds": 60,
            "max_contacts_24h": 5,
            "enable_llm_proactive_persona_judge": True,
        }).unwrap()
        # Bind private role directly (simulating a private window after /reset with no post-reset turn).
        context = self.contact_context()
        guard_calls = []

        async def persona_guard(scope, role_binding):
            guard_calls.append((scope, role_binding))
            return "绑定角色的权威人设提示"

        app.contact_schedule.role_bindings = lambda: {
            context.key: (context, "绑定角色的权威人设提示", persona_guard),
        }

        now = app.now()
        opportunity = self.opportunity("ext-share-after-reset", scope=context.scope, expires_at=now + timedelta(minutes=30))
        intents = (self.intent(
            opportunity,
            purpose="chat",
            identifier="ext-video-1",
            summary="刚看完一个挺有意思的视频想分享给你",
        ),)
        res = await app.proactive.contact(
            context,
            opportunity,
            intents,
            role_instruction="绑定角色的权威人设提示",
            selection_seed="ext-share-seed",
            automatic_origin=None,
            administrator_test=False,
        )
        self.assertTrue(res.is_success, res.failure)

        # Drive persona judge to completion — must resolve bound_role instead of contact_judge_persona_unavailable!
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send", record)
        self.assertTrue(record["judge"]["allowed"], record["judge"])
        self.assertIsNone(record["judge"]["failure"])
        self.assertEqual(len(self.judge_calls), 1)
        self.assertEqual(self.judge_calls[0].original.role_instruction, "绑定角色的权威人设提示")
        self.assertEqual(len(guard_calls), 1)

    async def test_unanchored_external_share_without_bound_role_fails_fast_before_compose(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 60,
            "idle_seconds": 60,
            "max_contacts_24h": 5,
            "enable_llm_proactive_persona_judge": True,
        }).unwrap()
        # No bound role available on schedule.
        app.contact_schedule.role_bindings = lambda: {}
        context = self.contact_context()

        calls_before = len(self.called)
        now = app.now()
        opportunity = self.opportunity("ext-share-unbound", scope=context.scope, expires_at=now + timedelta(minutes=30))
        intents = (self.intent(
            opportunity,
            purpose="chat",
            identifier="ext-video-unbound",
            summary="想分享一个视频",
        ),)
        res = await app.proactive.contact(
            context,
            opportunity,
            intents,
            role_instruction="调用方临时传入人设",
            selection_seed="ext-unbound-seed",
            automatic_origin=None,
            administrator_test=False,
        )
        self.assertFalse(res.is_success)
        self.assertEqual(res.failure.code, "contact_judge_persona_unavailable")
        # Zero LLM calls wasted on proactive.plan or proactive.compose!
        self.assertEqual(len(self.called), calls_before)
        self.assertEqual(self.records(app), [])

    async def test_bound_role_origin_helper_anchors_external_extension_through_judge(self):
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        self.settings(app, {
            "enabled": True,
            "automatic_enabled": True,
            "interval_seconds": 60,
            "idle_seconds": 60,
            "max_contacts_24h": 5,
            "enable_llm_proactive_persona_judge": True,
        }).unwrap()
        context = self.contact_context()

        async def persona_guard(scope, role_binding):
            return "绑定角色的权威人设提示"

        app.contact_schedule.role_bindings = lambda: {
            context.key: (context, "绑定角色的权威人设提示", persona_guard),
        }
        now = app.now()
        origin, instruction = app.contact_schedule.bound_role_origin(
            context, now, extension_id="video_watch",
        )
        self.assertEqual(origin["bound_role"], context.key)
        self.assertEqual(origin["external_extension_event"], {"extension_id": "video_watch"})
        self.assertEqual(instruction, "绑定角色的权威人设提示")

        opportunity = self.opportunity("ext-bound-origin", scope=context.scope, expires_at=now + timedelta(minutes=30))
        intents = (self.intent(
            opportunity,
            purpose="chat",
            identifier="ext-video-2",
            summary="分享刚看到的有趣视频",
        ),)
        res = await app.proactive.contact(
            context,
            opportunity,
            intents,
            role_instruction=instruction,
            selection_seed="ext-bound-origin-seed",
            automatic_origin=origin,
            administrator_test=False,
        )
        self.assertTrue(res.is_success, res.failure)
        record = await self.judged(app)
        self.assertEqual(record["decision"], "send", record)
        self.assertTrue(record["judge"]["allowed"], record["judge"])
        self.assertIsNone(record["judge"]["failure"])


if __name__ == "__main__":
    unittest.main()
