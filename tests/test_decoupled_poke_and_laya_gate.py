"""Tests for decoupled PokePolicy, Laya JEV 4-way poke_action, Stream B pre-gate, and LLM router mode."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.host_options_api import HostOptionsWebAPI
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.conversation.pokes import (
    DEFAULT_POKE_DECISION_ENGINE,
    DEFAULT_POKE_RESPONSE_MODE,
    POKE_ACTIONS,
    POKE_DECISION_ENGINES,
    POKE_RESPONSE_MODES,
    PokeDecision,
    PokePolicy,
)
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from tests.group_host_support import GroupFixture, group_config
from tests.native_adapter_support import completion, final_text
from tests.test_astrbot_poke_host import poke_notice
from tests.test_management_access import NOW


class DecoupledPokePolicyUnitTests(unittest.TestCase):
    def test_host_schema_defaults_and_back_only_switch_load_at_startup(self):
        import json
        from pathlib import Path

        schema = Path(__file__).resolve().parents[1] / "_conf_schema.json"
        fields = json.loads(schema.read_text(encoding="utf-8-sig"))["poke"]["items"]
        defaults = {key: spec["default"] for key, spec in fields.items() if "default" in spec}
        self.assertFalse(PokePolicy.parse(defaults).super_poke_back_only_enabled)
        combo = {**defaults, "enabled": True, "back_probability": 1.0,
                 "super_poke_enabled": True, "super_poke_probability": 1.0}
        back_only = PokeDecision.from_action("poke_back_only")
        self.assertFalse(PokePolicy.parse(combo).should_super_poke("test", decision=back_only))
        policy = PokePolicy.parse({**combo, "super_poke_back_only_enabled": True})
        self.assertTrue(policy.should_super_poke("test", decision=back_only))
        self.assertFalse(policy.should_super_poke("test", decision=PokeDecision.from_action("reply_only")))
        with self.assertRaises(ValueError):
            PokePolicy.parse({"super_poke_back_only_enabled": "false"})

    def test_defaults_and_enum_validation(self):
        policy = PokePolicy.parse(None)
        self.assertEqual(policy.poke_response_mode, DEFAULT_POKE_RESPONSE_MODE)
        self.assertEqual(policy.poke_decision_engine, DEFAULT_POKE_DECISION_ENGINE)
        self.assertEqual(policy.poke_response_mode, "independent")
        self.assertEqual(policy.poke_decision_engine, "auto_jev")

        for mode in POKE_RESPONSE_MODES:
            for engine in POKE_DECISION_ENGINES:
                parsed = PokePolicy.parse({
                    "enabled": True,
                    "poke_response_mode": mode,
                    "poke_decision_engine": engine,
                })
                self.assertEqual(parsed.poke_response_mode, mode)
                self.assertEqual(parsed.poke_decision_engine, engine)

        with self.assertRaises(ValueError):
            PokePolicy.parse({"poke_response_mode": "unknown_mode"})
        with self.assertRaises(ValueError):
            PokePolicy.parse({"poke_decision_engine": "unknown_engine"})
        with self.assertRaises(ValueError):
            PokePolicy.parse({"poke_response_mode": 123})

    def test_independent_mode_unlocks_all_four_outcomes_including_poke_back_only(self):
        # Pure poke-back with zero text reply probability.
        back_only = PokePolicy.parse({
            "enabled": True,
            "trigger_probability": 0.0,
            "back_probability": 1.0,
            "poke_response_mode": "independent",
        })
        decision = back_only.decide_local("evt-pure-back")
        self.assertEqual(decision, PokeDecision("poke_back_only", False, True, "rules"))

        # Mixed probabilities unlock all 4 outcomes across event keys.
        mixed = PokePolicy.parse({
            "enabled": True,
            "trigger_probability": 0.5,
            "back_probability": 0.5,
            "poke_response_mode": "independent",
        })
        seen = {mixed.decide_local(f"evt-{i}").action for i in range(120)}
        self.assertEqual(seen, set(POKE_ACTIONS))

    def test_weighted_pool_mode_boundaries_and_variety(self):
        self.assertEqual(
            PokePolicy.parse({
                "enabled": True, "trigger_probability": 0.0, "back_probability": 0.0,
                "poke_response_mode": "weighted_pool",
            }).decide_local("evt-0").action,
            "ignore",
        )
        self.assertEqual(
            PokePolicy.parse({
                "enabled": True, "trigger_probability": 0.0, "back_probability": 1.0,
                "poke_response_mode": "weighted_pool",
            }).decide_local("evt-1").action,
            "poke_back_only",
        )
        self.assertEqual(
            PokePolicy.parse({
                "enabled": True, "trigger_probability": 1.0, "back_probability": 0.0,
                "poke_response_mode": "weighted_pool",
            }).decide_local("evt-2").action,
            "reply_only",
        )
        # r=1, b=1 produces varied non-ignore reactions (reply_only / poke_back_only / reply_and_poke_back).
        full = PokePolicy.parse({
            "enabled": True, "trigger_probability": 1.0, "back_probability": 1.0,
            "poke_response_mode": "weighted_pool",
        })
        seen_full = {full.decide_local(f"full-{i}").action for i in range(80)}
        self.assertEqual(seen_full, {"poke_back_only", "reply_only", "reply_and_poke_back"})

        half = PokePolicy.parse({
            "enabled": True, "trigger_probability": 0.5, "back_probability": 0.5,
            "poke_response_mode": "weighted_pool",
        })
        seen_half = {half.decide_local(f"half-{i}").action for i in range(160)}
        self.assertEqual(seen_half, set(POKE_ACTIONS))

    def test_after_reply_legacy_never_pokes_back_without_text_reply(self):
        legacy = PokePolicy.parse({
            "enabled": True,
            "trigger_probability": 0.0,
            "back_probability": 1.0,
            "poke_response_mode": "after_reply_legacy",
        })
        for i in range(20):
            decision = legacy.decide_local(f"legacy-{i}")
            self.assertEqual(decision.action, "ignore")
            self.assertFalse(decision.should_poke_back)
        self.assertEqual(legacy.clamp_action("poke_back_only"), "ignore")


class LayaPokeClientAndServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_service_classifies_poke_action_and_context_gate_via_remote_http(self):
        with TemporaryDirectory(prefix="laya-poke-test-") as directory:
            store = LayaSettingsStore(Path(directory))
            store.update(
                store.read()["revision"],
                {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://laya.example.test/v1/systemone",
                },
            )
            posted: list[tuple[str, dict]] = []

            class _FakeClient(LayaDecisionClient):
                async def _post(self, model_state: str, questions: dict, *, timeout_seconds=None) -> str:
                    posted.append((model_state, questions))
                    if "poke_action" in questions:
                        return json.dumps({
                            "answers": {"poke_action": {"type": "choice", "choice": "poke_back_only"}}
                        })
                    return json.dumps({
                        "answers": {"poke_context_join": {"type": "choice", "choice": "skip"}}
                    })

            service = LayaDecisionService(store, client_factory=_FakeClient)
            action_res = await service.classify_poke_action({
                "scope_kind": "private",
                "poker_is_core": True,
                "recent_poke_count": 2,
                "allowed_actions": list(POKE_ACTIONS),
                "role_state_summary": {"mood": "轻松", "energy": 78, "busy": "空闲"},
            })
            self.assertEqual(action_res["status"], "ok")
            self.assertEqual(action_res["poke_action"], "poke_back_only")

            gate_res = await service.classify_poke_context_gate({
                "scope_kind": "group",
                "poker_is_core": False,
                "recent_poke_count": 1,
                "poker_label": "群友甲",
                "recent_context": "[12:00:01] 群友甲: 哈哈哈草",
            })
            self.assertEqual(gate_res["status"], "ok")
            self.assertFalse(gate_res["should_join"])
            self.assertEqual(gate_res["choice"], "skip")

            # Verify compact companion state made it into model_state.
            state_doc = json.loads(posted[0][0])
            self.assertEqual(state_doc["facts"]["poke_context"]["poker_is_core"], True)
            self.assertEqual(state_doc["facts"]["poke_context"]["recent_poke_count"], 2)
            self.assertEqual(state_doc["facts"]["role_state_summary"]["energy"], 78)
            self.assertEqual(state_doc["facts"]["role_state_summary"]["mood"], "轻松")

    async def test_laya_context_gate_accepts_boolean_answer_and_skips_when_disabled(self):
        with TemporaryDirectory(prefix="laya-poke-disabled-") as directory:
            store = LayaSettingsStore(Path(directory))
            service = LayaDecisionService(store, client_factory=LayaDecisionClient)
            res = await service.classify_poke_action({"scope_kind": "private"})
            self.assertEqual(res["status"], "skipped")
            self.assertEqual(res["reason"], "laya_disabled")

            store.update(
                store.read()["revision"],
                {"enabled": True, "mode": "remote", "endpoint": "https://laya.example.test/v1/systemone"},
            )

            class _BoolClient(LayaDecisionClient):
                async def _post(self, model_state: str, questions: dict, *, timeout_seconds=None) -> str:
                    return json.dumps({"answers": {"poke_context_join": {"type": "boolean", "value": True}}})

            service2 = LayaDecisionService(store, client_factory=_BoolClient)
            gate = await service2.classify_poke_context_gate({"recent_context": "[12:00] 群友: 你在吗"})
            self.assertEqual(gate["status"], "ok")
            self.assertTrue(gate["should_join"])

    async def test_laya_dual_head_poke_decision_single_rtt_and_partial_fallback(self):
        with TemporaryDirectory(prefix="laya-poke-dual-") as directory:
            store = LayaSettingsStore(Path(directory))
            store.update(
                store.read()["revision"],
                {
                    "enabled": True,
                    "mode": "remote",
                    "endpoint": "https://laya.example.test/v1/systemone",
                },
            )
            posted: list[tuple[str, dict]] = []

            class _DualHeadClient(LayaDecisionClient):
                async def _post(self, model_state: str, questions: dict, *, timeout_seconds=None) -> str:
                    posted.append((model_state, questions))
                    return json.dumps({
                        "answers": {
                            "poke_action": {"type": "choice", "choice": "reply_and_poke_back"},
                            "poke_back_intensity": {"type": "choice", "choice": "super_burst"},
                        }
                    })

            service = LayaDecisionService(store, client_factory=_DualHeadClient)
            res = await service.classify_poke_action({
                "scope_kind": "private",
                "poker_is_core": True,
                "relationship_tier": "core",
                "recent_poke_count": 3,
                "recent_scope_poke_count": 3,
                "super_poke_enabled": True,
                "super_poke_cooldown_ready": True,
                "recent_chat_atmosphere": "对方: 在干嘛呀 | 我: 刚泡完茶",
                "role_state_summary": {"mood": "开心", "energy": 88, "busy": "空闲"},
            })
            self.assertEqual(len(posted), 1, "dual-head classification must complete in a single RTT")
            self.assertEqual(set(posted[0][1].keys()), {"poke_action", "poke_back_intensity"})
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["poke_action"], "reply_and_poke_back")
            self.assertEqual(res["poke_back_intensity"], "super_burst")
            self.assertTrue(res["intensity_from_semantic"])
            state_doc = json.loads(posted[0][0])
            self.assertEqual(state_doc["facts"]["poke_context"]["relationship_tier"], "core")
            self.assertEqual(state_doc["facts"]["poke_context"]["super_poke_cooldown_ready"], True)
            self.assertIn("刚泡完茶", state_doc["facts"]["poke_context"]["recent_chat_atmosphere"])

            # Legacy single-head server response still parses action cleanly via allow_partial=True.
            class _LegacySingleHeadClient(LayaDecisionClient):
                async def _post(self, model_state: str, questions: dict, *, timeout_seconds=None) -> str:
                    return json.dumps({
                        "answers": {
                            "poke_action": {"type": "choice", "choice": "poke_back_only"},
                        }
                    })

            legacy_service = LayaDecisionService(store, client_factory=_LegacySingleHeadClient)
            legacy_res = await legacy_service.classify_poke_action({
                "scope_kind": "private",
                "super_poke_enabled": True,
            })
            self.assertEqual(legacy_res["status"], "ok")
            self.assertEqual(legacy_res["poke_action"], "poke_back_only")
            self.assertEqual(legacy_res["poke_back_intensity"], "normal")
            self.assertFalse(legacy_res["intensity_from_semantic"])


class DecoupledPokeHostIntegrationTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    def configure_poke(
        self,
        *,
        trigger: float = 0.5,
        back: float = 0.5,
        back_times: int = 1,
        mode: str = "independent",
        engine: str = "auto_jev",
        context_reply: bool = False,
        delay: int = 0,
    ):
        config = group_config(delivery_mode="onebot_private", group_delivery_mode="onebot_group")
        config["poke"] = {
            "enabled": True,
            "trigger_probability": trigger,
            "replies": ["在呢。"],
            "back_probability": back,
            "back_times": back_times,
            "model_reply_enabled": False,
            "model_reply_probability": 0.3,
            "context_reply_enabled": context_reply,
            "context_delay_seconds": delay,
            "poke_response_mode": mode,
            "poke_decision_engine": engine,
        }
        self.controller = self.make_controller(config)
        return config

    async def seed_group_observation(self, *, text="哈哈哈草", speaker="201", identifier="seed"):
        event = self.group_event(identifier=identifier, sender=speaker, text=text)
        target = self.controller.settings.target("group-a")
        result = await self.controller.session.prepare_group(event, target)
        self.assertTrue(result.is_success, result.failure)
        return event

    async def wait_context_tasks(self):
        tasks = tuple(getattr(self.controller.session.application, "poke_context_tasks", ()))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def test_independent_poke_back_only_stands_alone_without_text_reply(self):
        self.configure_poke(trigger=0.0, back=1.0, back_times=2, mode="independent", engine="rules_only")
        await self.start_host()
        api = self.native.platform.client._api._wsr_api

        result = (await self.controller.receive_notice(poke_notice(self.event(identifier="801")))).unwrap()
        self.assertEqual(result["state"], "delivered")
        self.assertEqual(result["poke_action"], "poke_back_only")
        self.assertEqual(result["response_kind"], "poke_back_only")
        self.assertIs(result["poke_back"], True)
        self.assertEqual(result["poke_back_count"], 2)
        self.assertEqual([action for action, _ in api.calls], ["friend_poke", "friend_poke"])

        # Legacy mode under identical probabilities stays silent.
        self.controller.poke_policy = PokePolicy.parse({
            "enabled": True, "trigger_probability": 0.0, "back_probability": 1.0,
            "poke_response_mode": "after_reply_legacy", "poke_decision_engine": "rules_only",
        })
        legacy = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="802"), time=int(NOW.timestamp()) + 10))).unwrap()
        self.assertEqual(legacy["state"], "skipped")
        self.assertEqual(legacy["poke_action"], "ignore")
        self.assertEqual(len(api.calls), 2)

    async def test_auto_jev_drives_all_four_outcomes_with_companion_context_and_degrades_silently(self):
        self.configure_poke(trigger=0.5, back=0.5, mode="independent", engine="auto_jev")
        await self.start_host()
        app = self.controller.session.application
        api = self.native.platform.client._api._wsr_api

        # Provide live companion role state so mood/energy/busy are passed to Laya
        # without clobbering the real RoleStateService used by concurrent background ticks.
        app.role_state.read = lambda _ctx, at=None, injection=True: {
            "values": {"energy": 42, "busy": "写代码中", "mood": {"description": "有点困"}}
        }

        seen_facts: list[dict] = []
        scripted = ["poke_back_only", "reply_only", "reply_and_poke_back", "ignore"]

        class _FakeLayaService:
            async def classify_poke_action(self, facts, *, timeout_seconds=None):
                seen_facts.append(dict(facts))
                return {"status": "ok", "poke_action": scripted.pop(0)}

        app.laya_decision_resolver = lambda _ctx: _FakeLayaService()

        # 1) poke_back_only
        r1 = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="901"), time=int(NOW.timestamp()) + 1))).unwrap()
        self.assertEqual((r1["state"], r1["poke_action"], r1["decision_source"]), ("delivered", "poke_back_only", "laya_jev"))
        self.assertEqual([a for a, _ in api.calls], ["friend_poke"])

        # 2) reply_only
        r2 = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="902"), time=int(NOW.timestamp()) + 2))).unwrap()
        self.assertEqual((r2["state"], r2["poke_action"], r2["poke_back"]), ("delivered", "reply_only", False))
        self.assertEqual([a for a, _ in api.calls], ["friend_poke", "send_private_msg"])

        # 3) reply_and_poke_back
        r3 = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="903"), time=int(NOW.timestamp()) + 3))).unwrap()
        self.assertEqual((r3["state"], r3["poke_action"], r3["poke_back"]), ("delivered", "reply_and_poke_back", True))
        self.assertEqual([a for a, _ in api.calls], ["friend_poke", "send_private_msg", "send_private_msg", "friend_poke"])

        # 4) ignore
        r4 = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="904"), time=int(NOW.timestamp()) + 4))).unwrap()
        self.assertEqual((r4["state"], r4["poke_action"]), ("skipped", "ignore"))
        self.assertEqual(len(api.calls), 4)

        # Verify compact companion context & recent_poke_count progression.
        self.assertEqual([item["recent_poke_count"] for item in seen_facts], [1, 2, 3, 4])
        self.assertEqual(seen_facts[0]["scope_kind"], "private")
        self.assertIn("poker_is_core", seen_facts[0])
        self.assertEqual(seen_facts[0]["role_state_summary"]["energy"], 42)
        self.assertEqual(seen_facts[0]["role_state_summary"]["busy"], "写代码中")
        self.assertEqual(seen_facts[0]["role_state_summary"]["mood"], "有点困")

        # 5) Laya unavailable / throws -> silently degrades to local rules!
        class _BrokenLaya:
            async def classify_poke_action(self, facts, *, timeout_seconds=None):
                raise RuntimeError("laya down")

        app.laya_decision_resolver = lambda _ctx: _BrokenLaya()
        self.controller.poke_policy = PokePolicy.parse({
            "enabled": True, "trigger_probability": 0.0, "back_probability": 1.0,
            "poke_response_mode": "independent", "poke_decision_engine": "auto_jev",
        })
        r5 = (await self.controller.receive_notice(
            poke_notice(self.event(identifier="905"), time=int(NOW.timestamp()) + 5))).unwrap()
        self.assertEqual((r5["state"], r5["poke_action"], r5["decision_source"]), ("delivered", "poke_back_only", "rules"))

    async def test_laya_stream_b_boolean_pre_gate_skips_irrelevant_group_poke_without_llm_call(self):
        self.configure_poke(trigger=0.0, back=0.0, mode="independent", engine="auto_jev", context_reply=True, delay=0)
        await self.start_host()
        await self.seed_group_observation(text="哈哈哈草笑死", speaker="201", identifier="seed-irrelevant")

        app = self.controller.session.application
        gate_calls: list[dict] = []

        class _SkipGateLaya:
            async def classify_poke_context_gate(self, facts, *, timeout_seconds=None):
                gate_calls.append(dict(facts))
                return {"status": "ok", "should_join": False, "choice": "skip"}

        app.laya_decision_resolver = lambda _ctx: _SkipGateLaya()

        async def fail_if_generative_called(payload, tools):
            raise AssertionError("Stream B generative LLM must NOT run when Laya pre-gate returns skip!")

        self.native.provider.client.state.behavior = fail_if_generative_called
        result = (await self.controller.receive_notice(
            poke_notice(self.group_event(identifier="911")))).unwrap()
        self.assertEqual(result["state"], "skipped")
        await self.wait_context_tasks()

        self.assertEqual(len(gate_calls), 1)
        self.assertIn("哈哈哈草笑死", gate_calls[0]["recent_context"])
        self.assertEqual(len(self.native.provider.client.state.calls), 0)

        # Now Laya pre-gate returns join=True on a fresh question -> generative LLM runs and delivers.
        await self.seed_group_observation(text="机器人帮我看下明天下雨吗？", speaker="201", identifier="seed-ask")

        class _JoinGateLaya:
            async def classify_poke_context_gate(self, facts, *, timeout_seconds=None):
                gate_calls.append(dict(facts))
                return {"status": "ok", "should_join": True, "choice": "join"}

        app.laya_decision_resolver = lambda _ctx: _JoinGateLaya()

        async def reply_behavior(payload, tools):
            return completion(final_text("我刚看了一眼，明天多云不会下雨"))

        self.native.provider.client.state.behavior = reply_behavior
        await self.controller.receive_notice(
            poke_notice(self.group_event(identifier="912"), time=int(NOW.timestamp()) + 20))
        await self.wait_context_tasks()

        self.assertEqual(len(gate_calls), 2)
        self.assertEqual(len(self.native.provider.client.state.calls), 1)
        api = self.native.platform.client._api._wsr_api
        self.assertEqual([action for action, _ in api.calls], ["send_group_msg"])
        self.assertEqual(api.calls[0][1]["message"], [{"type": "text", "data": {"text": "我刚看了一眼，明天多云不会下雨"}}])

    async def test_llm_engine_reuses_task_model_router_and_rules_only_skips_laya_and_llm(self):
        self.configure_poke(trigger=0.5, back=0.5, mode="independent", engine="llm", context_reply=True, delay=0)
        await self.start_host()
        await self.seed_group_observation(text="纯路过水群", speaker="201", identifier="seed-llm")

        llm_prompts: list[str] = []

        async def routed_text_chat(*, prompt="", system_prompt="", contexts=None, max_tokens=64):
            llm_prompts.append(prompt)
            if "allowed_actions" in prompt:
                return NS(completion_text='{"action": "poke_back_only"}')
            return NS(completion_text='{"join": false}')

        fake_router_provider = NS(text_chat=routed_text_chat)
        # Stub host context's get_provider_by_id to confirm routed provider ID lookup is used.
        seen_provider_ids: list[str] = []
        original_get = self.controller.context.get_provider_by_id

        def tracked_get_provider(pid):
            seen_provider_ids.append(pid)
            return fake_router_provider

        async def fail_if_stream_b_gen_called(payload, tools):
            raise AssertionError("Stream B generative LLM must be skipped when LLM pre-gate says join=false")

        self.native.provider.client.state.behavior = fail_if_stream_b_gen_called
        with patch.object(self.controller.context, "get_provider_by_id", side_effect=tracked_get_provider):
            res = (await self.controller.receive_notice(
                poke_notice(self.group_event(identifier="921")))).unwrap()
            await self.wait_context_tasks()

        self.assertEqual(res["state"], "delivered")
        self.assertEqual(res["poke_action"], "poke_back_only")
        self.assertEqual(res["decision_source"], "llm")
        self.assertTrue(seen_provider_ids, "llm engine must resolve provider via Task Model Router")
        self.assertEqual(len(llm_prompts), 2)
        self.assertEqual(len(self.native.provider.client.state.calls), 0)
        api = self.native.platform.client._api._wsr_api
        self.assertEqual([a for a, _ in api.calls], ["group_poke"])

        # Now test rules_only: zero Laya calls and zero lightweight LLM calls.
        self.controller.poke_policy = PokePolicy.parse({
            "enabled": True, "trigger_probability": 0.0, "back_probability": 1.0,
            "poke_response_mode": "independent", "poke_decision_engine": "rules_only",
            "context_reply_enabled": False,
        })
        app = self.controller.session.application

        class _NeverCalledLaya:
            async def classify_poke_action(self, *args, **kwargs):
                raise AssertionError("rules_only must never call Laya")

        app.laya_decision_resolver = lambda _ctx: _NeverCalledLaya()
        r_rules = (await self.controller.receive_notice(
            poke_notice(self.group_event(identifier="922"), time=int(NOW.timestamp()) + 30))).unwrap()
        self.assertEqual((r_rules["state"], r_rules["poke_action"], r_rules["decision_source"]),
                         ("delivered", "poke_back_only", "rules"))

    async def test_host_options_api_roundtrips_poke_response_mode_and_decision_engine(self):
        config = {"voice_reply": {"enabled": False}, "poke": {}, "runtime": {}}
        saved = []

        def save(candidate):
            saved.append(candidate)
            config.clear()
            config.update(candidate)

        controller = NS(
            config=config,
            runtime=NS(installation_id="poke-api-test"),
            _control_lock=asyncio.Lock(),
            _terminated=False,
            now=lambda: None,
            save_plugin_config=save,
            refresh_settings=lambda: None,
            settings_error=None,
            poke_policy=PokePolicy(),
            settings=NS(),
            session=NS(bridge=NS()),
            last_session=None,
        )
        api = HostOptionsWebAPI(controller)

        async def call(name, body=None):
            payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
            req = NS(username="administrator", query={}, body=AsyncMock(return_value=payload))
            with patch("astrbot_host.host_options_api.request", req), \
                 patch("astrbot_host.host_options_api.require_management_operator", return_value=object()):
                return await getattr(api, name)()

        status = await call("status")
        self.assertEqual(status["status"], "ok")
        self.assertEqual(status["data"]["poke"]["poke_response_mode"], "independent")
        self.assertEqual(status["data"]["poke"]["poke_decision_engine"], "auto_jev")

        updated = await call("poke", {
            "edit_token": status["data"]["edit_tokens"]["poke"],
            "changes": {
                "enabled": True,
                "poke_response_mode": "weighted_pool",
                "poke_decision_engine": "llm",
            },
        })
        self.assertEqual(updated["status"], "ok", updated)
        self.assertEqual(controller.poke_policy.poke_response_mode, "weighted_pool")
        self.assertEqual(controller.poke_policy.poke_decision_engine, "llm")
        self.assertEqual(updated["data"]["poke"]["poke_response_mode"], "weighted_pool")
        self.assertEqual(updated["data"]["poke"]["poke_decision_engine"], "llm")

        bad = await call("poke", {
            "edit_token": updated["data"]["edit_tokens"]["poke"],
            "changes": {"poke_response_mode": "bogus"},
        })
        self.assertEqual(bad["status"], "error")


if __name__ == "__main__":
    unittest.main()
