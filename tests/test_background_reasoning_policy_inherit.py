"""Regression tests for background_reasoning_policy defaulting to inherit."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_cadence import _classify_posture_via_routed_llm
from astrbot_host.model_settings import (
    BACKGROUND_REASONING_POLICIES,
    DEFAULT_BACKGROUND_REASONING_POLICY,
    background_reasoning_policy_resolver,
    normalize_background_reasoning_policy,
)
from astrbot_host.settings import HostControlError, HostSettings
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff
from companion_v2.agenda.planning import planning_profile
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.execution.models import Lane, ProviderBinding
from companion_v2.memory.reflection import reflection_profile
from companion_v2.model_gateway.aux_dispatch import (
    has_explicit_provider_thinking_config,
    prefer_fast_non_thinking_providers,
    resolve_aux_reasoning_policy,
)
from companion_v2.model_gateway.models import ModelEnvelope, ModelTaskProfile
from companion_v2.model_gateway.routing import ModelRouter, configuration_fields
from companion_v2.proactive.service import contact_profile, persona_judge_profile, plan_profile
from companion_v2.role_work.background_gate import _run_routed_llm_state_delta_gate
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.journal.self_review_service import self_review_profile
from companion_v2.role_work.journal.writing import SELECT_KIND, writing_profiles
from companion_v2.role_work.state.maintenance import state_profile
from tests.test_model_gateway import ModelFixture


REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeFunctionTool:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _FakeToolSet:
    def __init__(self, tools=()):
        self.tools = list(tools)


class _FakeGeminiProvider:
    """Minimal native Gemini provider stub observing provider_config and _prepare_query_config."""

    def __init__(self, *, model: str, provider_config: dict, initial_thinking_config=None):
        self.provider_config = deepcopy(provider_config)
        self.model_name = model
        self.calls: list[dict] = []
        self._initial_thinking_config = initial_thinking_config

    def meta(self):
        return NS(id=self.provider_config.get("id", "gemini-p"), model=self.model_name, type="googlegenai_chat_completion")

    async def _prepare_query_config(self, payloads, tools=None):
        return NS(thinking_config=deepcopy(self._initial_thinking_config), response_mime_type=None, tools=tools)

    async def _query(self, payloads, tools=None, request_max_retries=1):
        cfg = await self._prepare_query_config(payloads, tools)
        self.calls.append({
            "payloads": deepcopy(payloads),
            "provider_config": deepcopy(self.provider_config),
            "thinking_config": deepcopy(cfg.thinking_config),
        })
        return NS(
            completion_text='{"items":[]}',
            raw_completion=None,
            tools_call_name=[],
            tools_call_args=[],
            usage=NS(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


class _FakeAnthropicProvider:
    """Minimal native Anthropic provider stub observing provider_config and thinking_config."""

    def __init__(self, *, model: str, provider_config: dict, thinking_config: dict | None = None):
        self.provider_config = deepcopy(provider_config)
        self.thinking_config = deepcopy(thinking_config) if thinking_config is not None else {}
        self.model_name = model
        self.calls: list[dict] = []

    def meta(self):
        return NS(id=self.provider_config.get("id", "anth-p"), model=self.model_name, type="anthropic_chat_completion")

    async def _query(self, payloads, tools=None, request_max_retries=1):
        self.calls.append({
            "payloads": deepcopy(payloads),
            "provider_config": deepcopy(self.provider_config),
            "thinking_config": deepcopy(self.thinking_config),
        })
        return NS(
            completion_text='{"items":[]}',
            raw_completion=None,
            tools_call_name=[],
            tools_call_args=[],
            usage=NS(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


def _make_native_adapter(native, *, kind: str, model: str, is_anthropic: bool = False) -> AstrBotTextProvider:
    adapter = AstrBotTextProvider.__new__(AstrBotTextProvider)
    adapter.native = native
    adapter.config = deepcopy(native.provider_config)
    adapter.model = model
    adapter.kind = kind
    adapter.is_anthropic = is_anthropic
    adapter.provider_id = native.provider_config.get("id", "test-p")
    adapter.binding = ProviderBinding("model.text", adapter.provider_id, "4.30.4", "fp-test")
    adapter.provider_type = type(native)
    adapter.function_tool_type = _FakeFunctionTool
    adapter.tool_set_type = _FakeToolSet
    adapter.tariff = UsageTariff(0, 0, 0)
    adapter.maximum_output_tokens = 16384
    adapter.maximum_input_estimate = 131072
    adapter.output_key = "max_tokens"
    adapter.streaming = False
    adapter.supports_response_format = False
    adapter.supports_gemini_json_mime = kind == "gemini"
    adapter.conversation_temperature = None
    adapter.background_temperature_locked = False
    adapter.bridge = NS(verify_role=lambda *_a, **_kw: asyncio.sleep(0))
    adapter._current = lambda: None
    adapter._estimate = lambda *_a, **_kw: None
    return adapter


class SchemaAndResolverTests(unittest.TestCase):
    def test_conf_schema_and_host_settings_default_to_inherit(self):
        schema = json.loads((REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        field = schema["model"]["items"]["background_reasoning_policy"]
        self.assertEqual(field["default"], "inherit")
        self.assertEqual(tuple(field["options"]), BACKGROUND_REASONING_POLICIES)
        self.assertEqual(DEFAULT_BACKGROUND_REASONING_POLICY, "inherit")

        parsed_default = HostSettings.parse({})
        self.assertEqual(parsed_default.background_reasoning_policy, "inherit")
        for mode in BACKGROUND_REASONING_POLICIES:
            self.assertEqual(HostSettings.parse({"model": {"background_reasoning_policy": mode}}).background_reasoning_policy, mode)
        self.assertEqual(HostSettings.parse({"model": {"background_reasoning_policy": "minimal"}}).background_reasoning_policy, "low")
        with self.assertRaises(HostControlError):
            HostSettings.parse({"model": {"background_reasoning_policy": "turbo"}})

    def test_resolver_defaults_to_inherit_and_preserves_creative_tasks(self):
        structured = (
            state_profile("p"),
            planning_profile("p"),
            plan_profile("p"),
            persona_judge_profile("p"),
            reflection_profile("p"),
            growth_progress_profile("p"),
            self_review_profile("p"),
            next(p for p in writing_profiles("p") if p.kind == SELECT_KIND),
        )
        creative = (
            contact_profile("p"),
            *(p for p in writing_profiles("p") if p.kind != SELECT_KIND),
        )
        fg = ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "p", "reply")

        # 1. Missing / unset config defaults to "inherit" for ALL background tasks!
        unset_resolver = background_reasoning_policy_resolver(lambda: {})
        self.assertIsNone(unset_resolver(None, fg))
        for profile in structured + creative:
            self.assertEqual(unset_resolver(None, profile), "inherit", profile.kind)

        # 2. Explicit "inherit": all background tasks inherit.
        inherit_resolver = background_reasoning_policy_resolver(lambda: {"model": {"background_reasoning_policy": "inherit"}})
        for profile in structured + creative:
            self.assertEqual(inherit_resolver(None, profile), "inherit", profile.kind)

        # 3. "smart" / "low" / "off": structured tasks receive mode; creative tasks remain "inherit".
        for mode in ("smart", "low", "off"):
            resolver = background_reasoning_policy_resolver(lambda m=mode: {"model": {"background_reasoning_policy": m}})
            for profile in structured:
                self.assertEqual(resolver(None, profile), mode, (mode, profile.kind))
            for profile in creative:
                self.assertEqual(resolver(None, profile), "inherit", (mode, profile.kind))

        # 4. Per-task explicit override beats global default even on creative tasks.
        override_resolver = background_reasoning_policy_resolver(lambda: {
            "model": {
                "background_reasoning_policy": "inherit",
                "reasoning_policies": {"role.journal.diary": "low", "role.self_review": "off"},
            }
        })
        diary = next(p for p in writing_profiles("p") if p.kind == "role.journal.diary")
        self.assertEqual(override_resolver(None, diary), "low")
        self.assertEqual(override_resolver(None, self_review_profile("p")), "off")
        self.assertEqual(override_resolver(None, reflection_profile("p")), "inherit")

        self.assertEqual(normalize_background_reasoning_policy("minimal"), "low")
        self.assertEqual(normalize_background_reasoning_policy(""), "inherit")


class RouterAndProviderInheritPolicyTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    def _build_router(self, config_dict: dict, *, bg_default_provider: str = "main-chat"):
        profiles = (
            ModelTaskProfile("conversation.reply", Lane.FOREGROUND, "main-chat", "FG", "", 256),
            ModelTaskProfile("role.state.maintain", Lane.BACKGROUND, bg_default_provider, "BG", "", 256, reasoning_policy="off"),
            ModelTaskProfile("role.journal.diary", Lane.BACKGROUND, bg_default_provider, "Diary", "", 256, reasoning_policy="inherit"),
        )
        base_fields = tuple(f for f in self.registry.fields.values() if not f.field_id.startswith("model."))
        self.registry = FieldRegistry(version="bg-reasoning-policy.v1", fields=base_fields + configuration_fields(profiles))
        self.configuration = ConfigurationService(self.runtime, self.registry)
        providers = (self.provider("main-chat"), self.provider("dedicated-bg"))
        router = ModelRouter(
            self.configuration,
            profiles,
            providers,
            reasoning_policy_resolver=background_reasoning_policy_resolver(lambda: config_dict),
        )
        gen = getattr(self, "_router_gen", 1)
        router.start(expected_generation=gen)
        self._router_gen = gen + 1
        return router

    def _run_for(self, kind: str, lane: Lane = Lane.BACKGROUND):
        from companion_v2.execution.models import SideEffect, TaskDefinition, TaskRegistration, TaskSpec
        from companion_v2.execution.runner import TaskRun
        from companion_v2.foundation.outcome import Outcome

        if not getattr(self, "_tasks_started", False):
            if kind not in {r.definition.kind for r in self.registrations}:
                self.registrations = self.registrations + (
                    TaskRegistration(TaskDefinition(kind, kind, "configuration.read", lane, side_effect=SideEffect.NONE),
                                     lambda _s, _at: Outcome.success(True)),
                )
            self.tasks = self.supervisor()
            self.tasks.start(expected_generation=1).unwrap()
            self._tasks_started = True
        now = self.clock.now()
        seq = getattr(self, "_tid_seq", 0) + 1
        self._tid_seq = seq
        tid = f"task-{kind}-{seq}"
        self.tasks.submit(TaskSpec(tid, self.context, kind, f"ref-{tid}", f"key-{tid}", now, now + timedelta(seconds=60))).unwrap()
        claim = self.tasks.claim(lane).unwrap().claim
        self.tasks.begin(claim).unwrap()
        return TaskRun(self.tasks, claim, self.tasks.read(self.context, tid).unwrap())

    def test_smart_mode_respects_dedicated_background_provider_and_reused_main_model(self):
        run = self._run_for("role.state.maintain")
        # 1. Reusing main-chat under "smart" -> envelope receives "smart"
        router_reuse = self._build_router({"model": {"background_reasoning_policy": "smart"}}, bg_default_provider="main-chat")
        plan_reuse = router_reuse.resolve(run, self.request())
        self.assertEqual(plan_reuse.envelope.reasoning_policy, "smart")

        # 2. Separate global background provider distinct from conversation.reply -> "inherit"!
        router_sep = self._build_router({"model": {"background_reasoning_policy": "smart"}}, bg_default_provider="dedicated-bg")
        plan_sep = router_sep.resolve(run, self.request())
        self.assertEqual(plan_sep.envelope.reasoning_policy, "inherit")

        # 3. Explicitly pinned role/window-layer provider on the task -> "inherit" (even when pinned to same id)!
        router_pin = self._build_router({"model": {"background_reasoning_policy": "smart"}}, bg_default_provider="main-chat")
        self.patch_model(kind="role.state.maintain", provider="dedicated-bg")
        plan_pin = router_pin.resolve(run, self.request())
        self.assertEqual(plan_pin.envelope.reasoning_policy, "inherit")

        self.patch_model(kind="role.state.maintain", provider="main-chat")
        plan_pin_same = router_pin.resolve(run, self.request())
        self.assertEqual(plan_pin_same.envelope.reasoning_policy, "inherit")

        # 4. Default unset config -> "inherit" even when reusing main-chat!
        router_default = self._build_router({}, bg_default_provider="main-chat")
        plan_default = router_default.resolve(run, self.request())
        self.assertEqual(plan_default.envelope.reasoning_policy, "inherit")

    async def test_gemini_all_four_modes_preserve_or_override_cleanly(self):
        base_cfg = {
            "id": "sta1n/gemini-4-hydrogen",
            "model": "gemini-4-hydrogen",
            "custom_extra_body": {"reasoning_effort": "high"},
        }
        native = _FakeGeminiProvider(
            model="gemini-4-hydrogen",
            provider_config=base_cfg,
            initial_thinking_config={"thinking_level": "HIGH"},
        )
        adapter = _make_native_adapter(native, kind="gemini", model="gemini-4-hydrogen")
        req = replace(self.request(), output_format="calendar_planning", response_format="json_object")

        # 1. inherit: NEVER strips custom_extra_body or overwrites ThinkingConfig!
        await adapter.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="inherit"))
        call = native.calls[-1]
        self.assertEqual(call["provider_config"]["custom_extra_body"], {"reasoning_effort": "high"})
        self.assertEqual(call["thinking_config"], {"thinking_level": "HIGH"})
        self.assertNotIn("reasoning_effort", call["payloads"])

        # 2. smart WITH explicit provider custom_extra_body: 100% preserved!
        await adapter.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="smart"))
        call = native.calls[-1]
        self.assertEqual(call["provider_config"]["custom_extra_body"], {"reasoning_effort": "high"})
        self.assertEqual(call["thinking_config"], {"thinking_level": "HIGH"})
        self.assertNotIn("reasoning_effort", call["payloads"])

        # 3. low: overrides to LOW on per-call copy only; adapter.config remains untouched!
        await adapter.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="low"))
        call = native.calls[-1]
        self.assertEqual(call["payloads"].get("reasoning_effort"), "LOW")
        self.assertEqual(call["provider_config"]["custom_extra_body"].get("reasoning_effort"), "LOW")
        self.assertIn("LOW", str(call["thinking_config"]).upper())
        self.assertEqual(adapter.config["custom_extra_body"]["reasoning_effort"], "high")

        # 4. smart WITHOUT explicit provider thinking config: lightly reduced to LOW!
        native_plain = _FakeGeminiProvider(
            model="gemini-3.0-flash",
            provider_config={"id": "plain-gemini", "model": "gemini-3.0-flash"},
            initial_thinking_config=None,
        )
        adapter_plain = _make_native_adapter(native_plain, kind="gemini", model="gemini-3.0-flash")
        await adapter_plain.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="smart"))
        self.assertEqual(native_plain.calls[-1]["payloads"].get("reasoning_effort"), "LOW")

        # 5. off on gemini-3.0-flash -> MINIMAL; on gemini-2.5-flash -> budget 0!
        await adapter_plain.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="off"))
        self.assertEqual(native_plain.calls[-1]["payloads"].get("reasoning_effort"), "MINIMAL")

        native_25 = _FakeGeminiProvider(
            model="gemini-2.5-flash",
            provider_config={"id": "g25", "model": "gemini-2.5-flash", "gm_thinking_config": {"budget": 4096}},
            initial_thinking_config={"thinking_budget": 4096},
        )
        adapter_25 = _make_native_adapter(native_25, kind="gemini", model="gemini-2.5-flash")
        await adapter_25.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="smart"))
        self.assertEqual(native_25.calls[-1]["provider_config"]["gm_thinking_config"], {"budget": 4096})
        self.assertEqual(native_25.calls[-1]["thinking_config"], {"thinking_budget": 4096})
        await adapter_25.generate(ModelEnvelope(req, "task", 512, "cfg", before_dispatch=lambda: None, reasoning_policy="off"))
        self.assertEqual(native_25.calls[-1]["payloads"].get("thinking_budget"), 0)
        self.assertEqual(adapter_25.config["gm_thinking_config"], {"budget": 4096})

    async def test_anthropic_all_four_modes_preserve_or_override_thinking_config(self):
        native = _FakeAnthropicProvider(
            model="claude-sonnet-4-5",
            provider_config={"id": "anth-main", "model": "claude-sonnet-4-5", "anth_thinking_config": {"type": "enabled", "budget_tokens": 4096}},
            thinking_config={"type": "enabled", "budget_tokens": 4096},
        )
        adapter = _make_native_adapter(native, kind="native", model="claude-sonnet-4-5", is_anthropic=True)
        req = replace(self.request(), output_format="calendar_planning", response_format="json_object")

        # inherit & smart (explicit anth_thinking_config) preserve thinking_config untouched!
        for mode in ("inherit", "smart"):
            await adapter.generate(ModelEnvelope(req, "task", 2048, "cfg", before_dispatch=lambda: None, reasoning_policy=mode))
            self.assertEqual(native.calls[-1]["thinking_config"], {"type": "enabled", "budget_tokens": 4096})
            self.assertNotIn("thinking", native.calls[-1]["payloads"])

        # low -> enabled budget_tokens=1024; off -> disabled (and native.thinking_config on original untouched!)
        await adapter.generate(ModelEnvelope(req, "task", 2048, "cfg", before_dispatch=lambda: None, reasoning_policy="low"))
        self.assertEqual(native.calls[-1]["payloads"].get("thinking"), {"type": "enabled", "budget_tokens": 1024})
        self.assertEqual(native.calls[-1]["thinking_config"], {"type": "enabled", "budget_tokens": 1024})

        await adapter.generate(ModelEnvelope(req, "task", 2048, "cfg", before_dispatch=lambda: None, reasoning_policy="off"))
        self.assertEqual(native.calls[-1]["payloads"].get("thinking"), {"type": "disabled"})
        self.assertEqual(native.calls[-1]["thinking_config"], {})
        self.assertEqual(native.thinking_config, {"type": "enabled", "budget_tokens": 4096})

    async def test_former_bypasses_obey_resolver_and_never_demote_thinking_provider_under_inherit(self):
        thinking = NS(
            model="gemini-4-hydrogen",
            provider_config={"id": "think-p", "custom_extra_body": {"reasoning_effort": "high"}},
            binding=ProviderBinding("model.text", "think-p", "4.30.4", "fp-1"),
            capabilities=("text",),
            maximum_output_tokens=8192,
        )
        fast = NS(
            model="gpt-4o-mini",
            provider_config={"id": "fast-p"},
            binding=ProviderBinding("model.text", "fast-p", "4.30.4", "fp-2"),
            capabilities=("text",),
            maximum_output_tokens=8192,
        )
        self.assertTrue(has_explicit_provider_thinking_config(thinking))
        self.assertFalse(has_explicit_provider_thinking_config(fast))

        # 1. prefer_fast_non_thinking_providers preserves user order under inherit & explicit smart!
        self.assertIs(prefer_fast_non_thinking_providers([thinking, fast], reasoning_policy="inherit")[0][0], thinking)
        self.assertIs(prefer_fast_non_thinking_providers([thinking, fast], reasoning_policy="smart")[0][0], thinking)
        self.assertIs(prefer_fast_non_thinking_providers([thinking, fast], reasoning_policy="low")[0][0], fast)
        self.assertIs(prefer_fast_non_thinking_providers([thinking, fast], reasoning_policy="off")[0][0], fast)

        # 2. background_gate obeys resolver (default inherit -> thinking first + reasoning_policy="inherit"; off -> fast first + "off")
        gate_calls: list[tuple[str, str]] = []

        async def _fake_gate_generate(provider_name: str, envelope: ModelEnvelope):
            gate_calls.append((provider_name, envelope.reasoning_policy))
            return NS(draft=NS(text='{"state_delta_present":"no"}'))

        thinking.generate = lambda env: _fake_gate_generate("think-p", env)
        fast.generate = lambda env: _fake_gate_generate("fast-p", env)

        cfg_box = {"model": {}}
        fake_router = NS(
            profiles={
                "role.state.maintain": state_profile("think-p"),
                "proactive.judge": persona_judge_profile("think-p"),
            },
            reasoning_policy_resolver=background_reasoning_policy_resolver(lambda: cfg_box),
            selected_route=lambda _ctx, _kind, _req, at=None: ("think-p", "gemini-4-hydrogen", (thinking, fast)),
        )
        gateway = NS(router=fake_router, runtime=None, tasks=None)
        at = datetime(2026, 12, 12, 1, 0, tzinfo=timezone.utc)

        decision_inherit = await _run_routed_llm_state_delta_gate(
            gateway, self.context, task_kind="role.state.maintain", request_id="r-1", at=at,
            dialogue_slice=[{"speaker": "user", "text": "刚刚有点累"}],
        )
        self.assertEqual(decision_inherit.choice, "no")
        self.assertEqual(gate_calls[-1], ("think-p", "inherit"))

        cfg_box["model"]["background_reasoning_policy"] = "off"
        await _run_routed_llm_state_delta_gate(
            gateway, self.context, task_kind="role.state.maintain", request_id="r-2", at=at,
            dialogue_slice=[{"speaker": "user", "text": "刚刚有点累"}],
        )
        self.assertEqual(gate_calls[-1], ("fast-p", "off"))

        # 3. core_reply_cadence obeys resolver (default inherit -> thinking first + reasoning_policy="inherit"; low -> fast first + "low")
        cadence_calls: list[tuple[str, str]] = []

        async def _fake_cadence_generate(provider_name: str, envelope: ModelEnvelope):
            cadence_calls.append((provider_name, envelope.reasoning_policy))
            return NS(draft=NS(text='{"posture":"emotional_comfort"}'))

        thinking.generate = lambda env: _fake_cadence_generate("think-p", env)
        fast.generate = lambda env: _fake_cadence_generate("fast-p", env)

        cfg_box["model"] = {}
        app = NS(router=fake_router, runtime=None, tasks=None)
        posture_inherit, _ = await _classify_posture_via_routed_llm(
            app, self.context, channel="private", current_user_text="今晚风好大", recent_dialogue=[], at=at,
        )
        self.assertEqual(posture_inherit, "emotional_comfort")
        self.assertEqual(cadence_calls[-1], ("think-p", "inherit"))

        cfg_box["model"]["background_reasoning_policy"] = "low"
        posture_low, _ = await _classify_posture_via_routed_llm(
            app, self.context, channel="private", current_user_text="今晚风好大", recent_dialogue=[], at=at,
        )
        self.assertEqual(posture_low, "emotional_comfort")
        self.assertEqual(cadence_calls[-1], ("fast-p", "low"))

        # 4. resolve_aux_reasoning_policy preserves inherit for dedicated route under smart!
        cfg_box["model"]["background_reasoning_policy"] = "smart"
        fake_router.is_dedicated_background_route = lambda *_a, **_kw: True
        self.assertEqual(resolve_aux_reasoning_policy(fake_router, self.context, "role.state.maintain"), "inherit")


if __name__ == "__main__":
    unittest.main()
