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
from astrbot_host.core_reply_cadence import _classify_posture_via_routed_llm
from astrbot_host.kv_prefix_drift_guard import (
    KVPrefixDriftGuard,
    forget_core_request_kv_prefix_window,
    observe_core_request_kv_prefix_drift,
)
from astrbot_host.model_settings import (
    background_thinking_output_cap_resolver,
    normalize_background_thinking_max_output_tokens,
)
from astrbot_host.settings import HostControlError, HostSettings
from companion_v2.conversation.flow import ConversationPolicy
from companion_v2.execution.models import AudienceRef, Lane, TaskContext, encode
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
    DEFAULT_THINKING_OUTPUT_FALLBACK_CAP,
    _explicit_thinking_budget,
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
        # Even when an explicit thinking_output_cap is configured, non-thinking models keep exact tiny cap.
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, plain_provider, reasoning_policy="inherit", thinking_output_cap=4096),
            256,
        )

        # Default (None / 0) on thinking model with provider limit follows provider.maximum_output_tokens directly.
        high_cap_provider = SimpleNamespace(
            model="gemini-4-hydrogen",
            maximum_output_tokens=65536,
            config={"custom_extra_body": {"reasoning_effort": "high"}},
        )
        self.assertTrue(is_thinking_model_provider(high_cap_provider))
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_cap_provider, reasoning_policy="inherit"),
            65536,
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_cap_provider, reasoning_policy="inherit", thinking_output_cap=0),
            65536,
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_cap_provider, reasoning_policy="low"),
            65536,
        )
        # Explicitly opting into reasoning_policy="off" preserves exact tiny cap.
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_cap_provider, reasoning_policy="off"),
            120,
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, high_cap_provider, reasoning_policy="off", thinking_output_cap=4096),
            256,
        )

        # Explicit positive user override honors override, clamped by provider_limit and >= base.
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, high_cap_provider, reasoning_policy="inherit", thinking_output_cap=4096),
            4096,
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, high_cap_provider, reasoning_policy="inherit", thinking_output_cap=128),
            256,
        )

        # Provider ceiling always wins (both under auto default and explicit override).
        tight_provider = SimpleNamespace(
            model="o3-mini",
            maximum_output_tokens=1024,
            config={"reasoning_effort": "high"},
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, tight_provider, reasoning_policy="inherit"),
            1024,
        )
        self.assertEqual(
            adapt_aux_llm_output_tokens(256, tight_provider, reasoning_policy="inherit", thinking_output_cap=4096),
            1024,
        )

        # Missing provider_limit: falls back to DEFAULT_THINKING_OUTPUT_FALLBACK_CAP (16384),
        # or explicit_budget + max(requested, 1024) when a larger thinking budget is configured.
        no_limit_no_budget = SimpleNamespace(
            model="deepseek-r1",
            maximum_output_tokens=None,
            config={},
        )
        self.assertEqual(_explicit_thinking_budget(no_limit_no_budget), 0)
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, no_limit_no_budget, reasoning_policy="inherit"),
            DEFAULT_THINKING_OUTPUT_FALLBACK_CAP,
        )

        for cfg in (
            {"gm_thinking_config": {"thinking_budget": 24576}},
            {"gm_thinking_config": {"budget": 24576}},
            {"anth_thinking_config": {"type": "enabled", "budget_tokens": 24576}},
            {"custom_extra_body": {"thinking_budget": 24576}},
            {"custom_extra_body": {"thinking": {"type": "enabled", "budget_tokens": 24576}}},
        ):
            budgeted = SimpleNamespace(model="custom-model", maximum_output_tokens=None, config=cfg)
            self.assertTrue(is_thinking_model_provider(budgeted), cfg)
            self.assertEqual(_explicit_thinking_budget(budgeted), 24576, cfg)
            self.assertEqual(
                adapt_aux_llm_output_tokens(120, budgeted, reasoning_policy="inherit"),
                25600,
                cfg,
            )

        # Claude adaptive thinking and default-thinking families are recognized;
        # explicit reasoning_effort="none" or thinking_budget=0 disables thinking detection.
        adaptive_claude = SimpleNamespace(
            model="claude-sonnet",
            maximum_output_tokens=65536,
            config={"anth_thinking_config": {"type": "adaptive"}},
        )
        self.assertTrue(is_thinking_model_provider(adaptive_claude))
        self.assertEqual(adapt_aux_llm_output_tokens(120, adaptive_claude, reasoning_policy="inherit"), 65536)

        for family_model in (
            "gemini-2.5-pro",
            "gemini-2.5-flash",
            "gemini-3-pro",
            "gemini-4-hydrogen",
            "gpt-5",
            "gpt-6-mini",
            "qwen3-235b",
            "glm-4.5",
            "glm-4.7",
            "glm-5",
            "glm-z1",
            "deepseek-v4",
            "mimo-v2",
        ):
            fam_provider = SimpleNamespace(model=family_model, maximum_output_tokens=65536, config={})
            self.assertTrue(is_thinking_model_provider(fam_provider), family_model)
            self.assertEqual(adapt_aux_llm_output_tokens(64, fam_provider, reasoning_policy="inherit"), 65536, family_model)

        for disable_cfg in (
            {"reasoning_effort": "none"},
            {"reasoning_effort": "off"},
            {"reasoning_effort": "disabled"},
            {"gm_thinking_config": {"thinking_budget": 0}},
            {"custom_extra_body": {"thinking_budget": 0}},
            {"custom_extra_body": {"enable_thinking": False}},
        ):
            disabled_provider = SimpleNamespace(model="gemini-2.5-pro", maximum_output_tokens=65536, config=disable_cfg)
            self.assertFalse(is_thinking_model_provider(disabled_provider), disable_cfg)
            self.assertEqual(adapt_aux_llm_output_tokens(120, disabled_provider, reasoning_policy="inherit"), 120, disable_cfg)

        # LocalProvider-style wrapper (generate.__self__.native.provider_config) is unwrapped cleanly.
        class _Owner:
            native = SimpleNamespace(provider_config={"gm_thinking_config": {"thinking_budget": 20000}})
            async def generate(self, _env):
                return None

        wrapped = SimpleNamespace(model="custom-gemini", maximum_output_tokens=None, generate=_Owner().generate)
        self.assertTrue(is_thinking_model_provider(wrapped))
        self.assertEqual(_explicit_thinking_budget(wrapped), 20000)
        self.assertEqual(
            adapt_aux_llm_output_tokens(120, wrapped, reasoning_policy="inherit"),
            21024,
        )

    def test_schema_host_settings_and_cap_resolver_roundtrip(self):
        repo_root = Path(__file__).resolve().parents[1]
        schema = json.loads((repo_root / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        field = schema["model"]["items"]["background_thinking_max_output_tokens"]
        self.assertEqual(field["type"], "int")
        self.assertEqual(field["default"], 0)
        self.assertEqual(field["description"], "后台思考模型输出上限覆盖")

        for empty in (None, "", "  ", 0, "0"):
            self.assertIsNone(normalize_background_thinking_max_output_tokens(empty, strict=True), repr(empty))
            self.assertIsNone(
                HostSettings.parse({"model": {"background_thinking_max_output_tokens": empty}}).background_thinking_max_output_tokens,
                repr(empty),
            )
        self.assertEqual(normalize_background_thinking_max_output_tokens(4096, strict=True), 4096)
        self.assertEqual(normalize_background_thinking_max_output_tokens("8192", strict=True), 8192)
        self.assertEqual(
            HostSettings.parse({"model": {"background_thinking_max_output_tokens": 4096}}).background_thinking_max_output_tokens,
            4096,
        )
        for bad in (-1, 100, 2_000_000, True, "abc", 4096.5):
            with self.assertRaises(ValueError, msg=repr(bad)):
                normalize_background_thinking_max_output_tokens(bad, strict=True)
            with self.assertRaises(HostControlError, msg=repr(bad)):
                HostSettings.parse({"model": {"background_thinking_max_output_tokens": bad}})

        # Lenient mode clamps out-of-range positive ints sensibly and falls back to None on invalid inputs.
        self.assertEqual(normalize_background_thinking_max_output_tokens(100, strict=False), 256)
        self.assertEqual(normalize_background_thinking_max_output_tokens(2_000_000, strict=False), 1_048_576)
        self.assertIsNone(normalize_background_thinking_max_output_tokens("oops", strict=False))

        cfg_box = {"model": {"background_thinking_max_output_tokens": 0}}
        resolver = background_thinking_output_cap_resolver(lambda: cfg_box)
        bg_profile = SimpleNamespace(kind="proactive.plan", lane=Lane.BACKGROUND)
        fg_profile = SimpleNamespace(kind="conversation.reply", lane=Lane.FOREGROUND)
        self.assertIsNone(resolver(None, bg_profile))
        cfg_box["model"]["background_thinking_max_output_tokens"] = 4096
        self.assertEqual(resolver(None, bg_profile), 4096)
        self.assertIsNone(resolver(None, fg_profile))

    async def test_routed_cadence_llm_keeps_inherit_policy_and_honors_default_and_override_cap(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        at = app.now()

        captured = []

        class _ThinkingProvider:
            binding = SimpleNamespace(provider="thinking-primary")
            model = "gemini-4-hydrogen"
            maximum_output_tokens = 65536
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
        cfg_box = {"model": {"background_thinking_max_output_tokens": 0}}
        app.proactive.gateway.router.thinking_output_cap_resolver = background_thinking_output_cap_resolver(lambda: cfg_box)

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
        # Default (0 / auto) follows provider.maximum_output_tokens without artificial truncation.
        self.assertEqual(captured[0].max_output_tokens, 65536)

        # Explicit user cap (4096) takes effect immediately on the next call.
        cfg_box["model"]["background_thinking_max_output_tokens"] = 4096
        pick2 = await ProactiveCadenceAssistant().select_posture(
            telemetry,
            engine="llm",
            purpose="chat",
            thought="再看看节奏",
            llm_caller=caller,
        )
        self.assertEqual(pick2.posture, "drop_fragment")
        self.assertEqual(len(captured), 2)
        self.assertEqual(captured[1].reasoning_policy, "inherit")
        self.assertEqual(captured[1].max_output_tokens, 4096)

    async def test_core_reply_cadence_adapts_thinking_output_cap_for_native_and_local_providers(self):
        host, batch = await self.scheduled()
        app = host.application
        context = self.context(app, batch)
        at = app.now()

        native_calls = []

        class _NativeThinking:
            provider_config = {"custom_extra_body": {"reasoning_effort": "high"}}

            async def text_chat(self, **kwargs):
                native_calls.append(kwargs)
                return SimpleNamespace(completion_text='{"posture":"emotional_comfort"}')

        native_provider = SimpleNamespace(
            binding=SimpleNamespace(provider="thinking-native"),
            model="gemini-4-hydrogen",
            maximum_output_tokens=65536,
            native=_NativeThinking(),
        )
        cfg_box = {"model": {"background_thinking_max_output_tokens": 0}}
        policy_box = {"policy": "inherit"}
        router = SimpleNamespace(
            profiles={"role.expression.review": SimpleNamespace(kind="role.expression.review")},
            selected_route=lambda *_args, **_kwargs: ("thinking-native", "", (native_provider,)),
            reasoning_policy_resolver=lambda *_args, **_kwargs: policy_box["policy"],
            thinking_output_cap_resolver=background_thinking_output_cap_resolver(lambda: cfg_box),
        )
        fake_app = SimpleNamespace(router=router, runtime=app.runtime, tasks=app.tasks)

        posture, kind = await _classify_posture_via_routed_llm(
            fake_app,
            context,
            channel="private",
            current_user_text="今天好累啊",
            recent_dialogue=[],
            at=at,
        )
        self.assertEqual(posture, "emotional_comfort")
        self.assertEqual(kind, "role.expression.review")
        self.assertEqual(native_calls[-1]["max_tokens"], 65536)

        cfg_box["model"]["background_thinking_max_output_tokens"] = 8192
        posture2, _ = await _classify_posture_via_routed_llm(
            fake_app,
            context,
            channel="private",
            current_user_text="嗯嗯好的",
            recent_dialogue=[],
            at=at,
        )
        self.assertEqual(posture2, "emotional_comfort")
        self.assertEqual(native_calls[-1]["max_tokens"], 8192)

        # When reasoning_policy == "off", keep exact tiny cap (64).
        policy_box["policy"] = "off"
        posture3, _ = await _classify_posture_via_routed_llm(
            fake_app,
            context,
            channel="private",
            current_user_text="好的",
            recent_dialogue=[],
            at=at,
        )
        self.assertEqual(posture3, "emotional_comfort")
        self.assertEqual(native_calls[-1]["max_tokens"], 64)

        # LocalProvider branch (without native.text_chat) also honors auto / override / off.
        local_envelopes = []

        class _LocalThinking:
            binding = SimpleNamespace(provider="thinking-local")
            model = "gemini-4-hydrogen"
            maximum_output_tokens = 32768
            capabilities = ("text",)
            config = {"custom_extra_body": {"reasoning_effort": "high"}}

            async def generate(self, env):
                local_envelopes.append(env)
                return SimpleNamespace(draft=SimpleNamespace(text='{"posture":"casual_banter"}'))

        policy_box["policy"] = "inherit"
        cfg_box["model"]["background_thinking_max_output_tokens"] = 0
        router.selected_route = lambda *_args, **_kwargs: ("thinking-local", "", (_LocalThinking(),))
        posture4, _ = await _classify_posture_via_routed_llm(
            fake_app,
            context,
            channel="private",
            current_user_text="今天天气不错",
            recent_dialogue=[],
            at=at,
        )
        self.assertEqual(posture4, "casual_banter")
        self.assertEqual(local_envelopes[-1].max_output_tokens, 32768)

        cfg_box["model"]["background_thinking_max_output_tokens"] = 4096
        posture5, _ = await _classify_posture_via_routed_llm(
            fake_app,
            context,
            channel="private",
            current_user_text="哈哈哈哈",
            recent_dialogue=[],
            at=at,
        )
        self.assertEqual(posture5, "casual_banter")
        self.assertEqual(local_envelopes[-1].max_output_tokens, 4096)

    async def test_safe_aux_text_chat_and_provider_probe_chokepoints(self):
        from astrbot_host.aux_llm import safe_aux_text_chat
        from astrbot_host.setup_api import SetupWebAPI

        calls = []

        class _FakeProvider:
            def __init__(self, model, provider_config=None, maximum_output_tokens=None):
                self.model = model
                self.provider_config = provider_config or {}
                if maximum_output_tokens is not None:
                    self.maximum_output_tokens = maximum_output_tokens

            async def text_chat(self, **kwargs):
                calls.append(kwargs)
                return SimpleNamespace(completion_text="OK")

        # Non-thinking provider keeps exact tiny max_tokens.
        plain = _FakeProvider("gpt-4o-mini")
        await safe_aux_text_chat(plain, prompt="hi", max_tokens=32)
        self.assertEqual(calls[-1]["max_tokens"], 32)
        self.assertNotIn("reasoning_effort", calls[-1])

        # Thinking provider without maximum_output_tokens omits artificial low max_tokens by default.
        thinking_raw = _FakeProvider("gemini-2.5-pro")
        await safe_aux_text_chat(thinking_raw, prompt="hi", max_tokens=32)
        self.assertNotIn("max_tokens", calls[-1])
        self.assertNotIn("reasoning_effort", calls[-1])

        # Explicit user override via config is honored cleanly.
        await safe_aux_text_chat(
            thinking_raw,
            prompt="hi",
            max_tokens=32,
            config={"model": {"background_thinking_max_output_tokens": 4096}},
        )
        self.assertEqual(calls[-1]["max_tokens"], 4096)

        # Thinking provider with declared maximum_output_tokens follows provider limit under auto.
        thinking_limited = _FakeProvider("gpt-5", maximum_output_tokens=32768)
        await safe_aux_text_chat(thinking_limited, prompt="hi", max_tokens=64)
        self.assertEqual(calls[-1]["max_tokens"], 32768)

        # SetupWebAPI._run_provider_probe lifts PROBE_OUTPUT_TOKENS on thinking models without overriding thinking.
        probe_payloads = []

        class _FakeNativeProbeProvider:
            def __init__(self, model):
                self.model = model
                self.provider_config = {"type": "openai_chat_completion", "model": model}
                self.client = SimpleNamespace(with_options=lambda **_kw: SimpleNamespace())

            def get_model(self):
                return self.model

            async def _query(self, payload, _tools, **_kw):
                probe_payloads.append(dict(payload))
                return SimpleNamespace(completion_text="OK")

        api = SetupWebAPI.__new__(SetupWebAPI)
        await api._run_provider_probe(_FakeNativeProbeProvider("gpt-4o-mini"))
        self.assertEqual(probe_payloads[-1]["max_tokens"], 256)

        await api._run_provider_probe(_FakeNativeProbeProvider("gemini-2.5-pro"))
        self.assertEqual(probe_payloads[-1]["max_tokens"], DEFAULT_THINKING_OUTPUT_FALLBACK_CAP)

        await api._run_provider_probe(_FakeNativeProbeProvider("gpt-5"))
        self.assertEqual(probe_payloads[-1]["max_completion_tokens"], DEFAULT_THINKING_OUTPUT_FALLBACK_CAP)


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
