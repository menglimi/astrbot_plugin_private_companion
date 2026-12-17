"""Regression tests for pr/pc-33: group direct-reply, lean static contracts, single clock & V2 dedup bridge."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, inject_core_reply_prompt
from astrbot_host.core_reply_context import _compact_calendar_payload, build_core_reply_prompt
from astrbot_host.core_reply_image_prompt import _reference_date
from astrbot_host.core_reply_perception import (
    SLIM_EXPRESSION_STYLE_RULE,
    SLIM_GROUP_PARTICIPATION_RULES,
    _GROUP_STATIC_CONTRACT,
    _PRIVATE_STATIC_CONTRACT,
    _group_participation_hint,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_telemetry import _signature
from astrbot_host.external_memory import (
    external_memory_section,
    prepare_background_external_memory,
    prepare_external_memory,
)
from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
from companion_v2.conversation.date_context import ALMANAC_INSTRUCTION, project_local_date
from companion_v2.conversation.device_context import DEVICE_CONTEXT_INSTRUCTION
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.health_context import HEALTH_INSTRUCTION
from companion_v2.conversation.location_context import LOCATION_CONTEXT_INSTRUCTION
from companion_v2.conversation.participation import INSTRUCTION as PARTICIPATION_INSTRUCTION
from companion_v2.conversation.participation_prompts import STATIC_GROUP_PARTICIPATION_RULES
from companion_v2.conversation.phone_context import PHONE_CONTEXT_INSTRUCTION
from companion_v2.foundation.refs import ScopeKind, SubjectKind
from companion_v2.role_work.state.cycle_prompts import (
    INSTRUCTION as CYCLE_INSTRUCTION,
    VARIATION as CYCLE_VARIATION,
)
from companion_v2.role_work.state.mood.prompts import REPLY as MOOD_REPLY_INSTRUCTION
from tests.test_core_reply_voice import FakeEvent


def _stub_messages(**overrides):
    base = {
        "role_profile_context": None,
        "acquaintance": NS(card_contribution=lambda *_args, **_kwargs: None),
        "knowledge": None,
        "proactive_inspirations": None,
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "expression_style_context": None,
        "cross_window_context": None,
        "group_context": NS(authorize=lambda *_args: None),
    }
    base.update(overrides)
    return NS(**base)


class GroupDirectReplyProtocolTests(unittest.TestCase):
    def test_group_participation_prompts_use_direct_reply_and_skip_only(self):
        self.assertIn("决定接话时直接写出回复，不要先调用 group.participation.choose", STATIC_GROUP_PARTICIPATION_RULES)
        self.assertIn("choose(mode=skip)", STATIC_GROUP_PARTICIPATION_RULES)
        self.assertNotIn("非精简工具档先调用 group.participation.choose", STATIC_GROUP_PARTICIPATION_RULES)
        self.assertNotIn("mode=reply", STATIC_GROUP_PARTICIPATION_RULES)

        self.assertIn("决定接话时直接写出回复，不要先调用 group.participation.choose", PARTICIPATION_INSTRUCTION)
        self.assertNotIn("mode=reply", PARTICIPATION_INSTRUCTION)

        hint = _group_participation_hint({
            "group_admission": {"mentioned": False, "reason": "active_follow_up"},
        })
        self.assertIn("决定接话时直接写出回复，不要先调用 group.participation.choose", hint)
        self.assertNotIn("mode=reply", hint)


class FeatureGatedStaticContractTests(unittest.TestCase):
    def test_private_static_contract_omits_disabled_domain_blocks_and_stays_invariant(self):
        features = {
            "current_time": True,
            "calendar": True,
            "almanac": False,
            "personal_date": True,
            "role_state": True,
            "mood": False,
            "cycle": False,
            "schedule": True,
            "expression_style": True,
            "cross_window": True,
            "memory": True,
            "knowledge": True,
            "knowledge_member": True,
            "emoji": True,
            "sent_messages": True,
            "inspirations": True,
            "relationship": True,
            "life": False,
            "growth": False,
            "self_review": False,
            "open_items": False,
            "health": False,
            "phone": False,
            "location": False,
            "device": False,
            "legacy_memory": False,
        }
        lean_contract, lean_rules, channel = build_static_contract(ScopeKind.PRIVATE, features)
        self.assertEqual(channel, "private")
        for omitted in (
            ALMANAC_INSTRUCTION,
            MOOD_REPLY_INSTRUCTION,
            CYCLE_INSTRUCTION,
            CYCLE_VARIATION,
            HEALTH_INSTRUCTION,
            PHONE_CONTEXT_INSTRUCTION,
            LOCATION_CONTEXT_INSTRUCTION,
            DEVICE_CONTEXT_INSTRUCTION,
        ):
            self.assertNotIn(omitted, lean_contract)
            self.assertNotIn(omitted, lean_rules)
        saved_chars = len(_PRIVATE_STATIC_CONTRACT) - len(lean_contract)
        self.assertGreater(saved_chars, 1800)

        # None features preserves exact backward-compatible full contract.
        full_contract, _, _ = build_static_contract(ScopeKind.PRIVATE, None)
        self.assertEqual(full_contract, _PRIVATE_STATIC_CONTRACT)

    def test_group_static_contract_omits_disabled_blocks_and_keeps_participation_rules(self):
        lean_contract, _, channel = build_static_contract(ScopeKind.GROUP, {
            "almanac": False, "mood": False, "cycle": False, "group_core": True,
        })
        self.assertEqual(channel, "group")
        self.assertNotIn(ALMANAC_INSTRUCTION, lean_contract)
        self.assertNotIn(MOOD_REPLY_INSTRUCTION, lean_contract)
        self.assertNotIn(CYCLE_INSTRUCTION, lean_contract)
        self.assertIn(SLIM_GROUP_PARTICIPATION_RULES, lean_contract)
        self.assertLess(len(lean_contract), len(_GROUP_STATIC_CONTRACT))

    def test_window_static_contract_features_reads_real_expression_learning_settings_dataclass(self):
        from astrbot_host.core_reply_context import _window_static_contract_features
        from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
        from companion_v2.expression.configuration import ExpressionLearningSettings

        app = NS(
            runtime=object(),
            messages=_stub_messages(expression_style_context=object()),
        )
        settings = {"current_time_enabled": True, "calendar_enabled": False}
        at = datetime(2026, 10, 12, 14, 0, tzinfo=timezone.utc)

        priv_ctx = NS(scope=NS(kind=ScopeKind.PRIVATE))
        grp_ctx = NS(scope=NS(kind=ScopeKind.GROUP))
        disabled_private = ExpressionLearningSettings.from_values({
            "private_application_enabled": False,
            "group_application_enabled": True,
            "rules_per_turn": 4,
        })
        with patch("companion_v2.expression.configuration.read_settings", return_value=disabled_private):
            priv_features = _window_static_contract_features(app, priv_ctx, settings, at)
            grp_features = _window_static_contract_features(app, grp_ctx, settings, at)

        self.assertFalse(priv_features["expression_style"])
        self.assertTrue(grp_features["expression_style"])
        priv_contract, priv_rules, _ = build_static_contract(ScopeKind.PRIVATE, priv_features)
        grp_contract, _, _ = build_static_contract(ScopeKind.GROUP, grp_features)
        self.assertNotIn(EXPRESSION_STYLE_INSTRUCTION, priv_contract)
        self.assertNotIn(SLIM_EXPRESSION_STYLE_RULE, priv_contract)
        self.assertNotIn(EXPRESSION_STYLE_INSTRUCTION, priv_rules)
        self.assertIn(SLIM_EXPRESSION_STYLE_RULE, grp_contract)


class SingleCalendarAndCompactPayloadTests(unittest.IsolatedAsyncioTestCase):
    def test_calendar_enabled_calls_project_local_date_once_and_omits_disabled_stubs(self):
        settings = {
            "guidance": "",
            "current_time_enabled": True,
            "calendar_enabled": True,
            "calendar_timezone": "Asia/Shanghai",
            "holiday_enabled": False,
            "holiday_country": "CN",
            "lunar_enabled": False,
            "automatic_solar_terms_enabled": False,
            "almanac_enabled": False,
            "platform_enabled": True,
            "model_route_enabled": True,
            "configured_modalities_enabled": True,
        }
        app = NS(
            messages=_stub_messages(),
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
        )
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE))
        at = datetime(2026, 10, 12, 14, 55, tzinfo=timezone.utc)
        with patch("companion_v2.conversation.date_context.project_local_date",
                   wraps=project_local_date) as spy:
            prompt = build_core_reply_prompt(app, ctx, NS(text="几点了", event_id="evt-1"), at=at)
        self.assertEqual(spy.call_count, 1)
        decoded = json.loads(prompt.perception_context)
        self.assertIn("local_calendar_context", decoded)
        self.assertNotIn("current_local_time", decoded)
        self.assertEqual(decoded["local_calendar_context"]["local_time"], "22:55")
        self.assertEqual(decoded["local_calendar_context"]["timezone"], "Asia/Shanghai")
        self.assertNotIn('"status":"disabled"', prompt.perception_context)
        self.assertNotIn("lunar_status", decoded["local_calendar_context"])
        self.assertNotIn("almanac", decoded["local_calendar_context"])
        self.assertNotIn("automatic_solar_terms", decoded["local_calendar_context"])

        # _reference_date falls back cleanly to local_calendar_context.timezone.
        session = NS(
            prepared={"native_input": NS(at=at), "perception_context": prompt.perception_context},
            application=NS(tasks=NS(now=lambda: at), messages=NS(timezone_name="UTC")),
        )
        self.assertEqual(_reference_date(session), "2026-10-12")

    def test_calendar_disabled_compacts_current_local_time_stubs(self):
        raw = project_local_date(
            datetime(2026, 10, 12, 14, 55, tzinfo=timezone.utc),
            "Asia/Shanghai",
            holiday_enabled=False, lunar_enabled=False,
            automatic_solar_terms_enabled=False, almanac_enabled=False,
        )
        compacted = _compact_calendar_payload(raw)
        self.assertEqual(compacted["local_time"], "22:55")
        self.assertNotIn("holiday", compacted)
        self.assertNotIn("almanac", compacted)
        self.assertNotIn("lunar_status", compacted)
        self.assertNotIn("automatic_solar_terms", compacted)

    async def test_interaction_gap_reads_timezone_from_local_calendar_context(self):
        event = FakeEvent()
        prepared = {
            "context": NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq-main")),
            "perception_context": json.dumps({
                "local_calendar_context": {"timezone": "Asia/Shanghai", "local_time": "22:55"},
            }),
            "native_input": NS(text="回来啦"),
            "context_sections": ("perception",),
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        req = NS(system_prompt="base", prompt="回来啦", extra_user_content_parts=[], contexts=[])
        timeline = {
            "input_received_at": "2026-10-12T14:55:00+00:00",
            "before_input": [{"speaker": "user", "at": "2026-10-12T12:55:00+00:00", "text": "先去忙啦"}],
            "after_input": [],
            "current_inputs": [],
            "last_sent_reply_turn_id": None,
        }
        with patch("companion_v2.conversation.private_reply_context.capture_private_reply_context",
                   return_value=timeline):
            await inject_core_reply_perception_context(event, req, application=NS(messages=object(), tasks=NS(now=lambda: None)))
        payload = json.loads(
            req.extra_user_content_parts[-1].text
            .removeprefix("<companion_v2_context>\n")
            .removesuffix("\n</companion_v2_context>")
        )
        self.assertIn("interaction_gap", payload["conversation"])
        self.assertIn("local_calendar_context", req._companion_v2_injected_sections)


class V2DedupBridgeAndHoistingTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_stamps_exact_companion_v2_injected_sections(self):
        event = FakeEvent()
        prepared = {
            "context": NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq-main")),
            "context_sections": (
                "role_state", "cross_window", "person_card", "relationship_profile",
                "sent_messages", "external_memory", "perception",
            ),
            "perception_context": json.dumps({"local_calendar_context": {"timezone": "Asia/Shanghai"}}),
            "stable_prompt_instruction": "【当前私聊关系资料】\n- 称呼：阿星",
            "prompt_instruction": "【角色当前状态】精神不错",
        }
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        req = NS(system_prompt="base", prompt="你好", extra_user_content_parts=[])
        inject_core_reply_perception_policy(event, req)
        inject_core_reply_prompt(event, req)
        await inject_core_reply_perception_context(event, req)
        self.assertEqual(req._companion_v2_injected_sections, frozenset({
            "role_state", "cross_window", "person_card", "relationship_profile",
            "sent_messages", "external_memory", "local_calendar_context",
        }))

        # Group turn maps group_* sections to canonical "group_context".
        group_event = FakeEvent()
        group_event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": {
                "context": NS(scope=NS(kind=ScopeKind.GROUP, platform="qq-main")),
                "context_sections": ("group_participation", "group_speaker", "group_memory"),
            },
        })
        group_req = NS(system_prompt="base", prompt="大家好", extra_user_content_parts=[])
        await inject_core_reply_perception_context(group_event, group_req)
        self.assertEqual(group_req._companion_v2_injected_sections, frozenset({"group_context"}))

    def test_private_relationship_profile_hoists_to_stable_and_volatile_person_card_stays_dynamic(self):
        class _RelProfile:
            def capture(self, *_args):
                return {"fields": {"preferred_address": "小星"}}

            def instruction(self, *_args):
                return "\n\n【当前私聊关系资料】\n- 偏好的称呼：小星"

        volatile_card = ContextContribution(
            "person-speaker-card", "person", "current_person_card",
            ContributionState.READY,
            json.dumps({"native_account_id": "200", "display_name": "小明", "msg_count": 42, "last_seen": "2026-10-12T12:00:00Z"}),
        )
        invariant_card = ContextContribution(
            "person-speaker-card", "person", "current_person_card",
            ContributionState.READY,
            json.dumps({"native_account_id": "200", "display_name": "小明"}),
        )
        settings = {"guidance": "", "calendar_enabled": False, "current_time_enabled": True,
                    "calendar_timezone": "Asia/Shanghai", "platform_enabled": True,
                    "model_route_enabled": True, "configured_modalities_enabled": True}
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE), key="priv-ctx",
                 actor=NS(), role_binding=NS(role=NS()))
        at = datetime(2026, 10, 12, 14, 0, tzinfo=timezone.utc)

        # Volatile person_card stays in dynamic context_instruction so sys_hash never flips per turn,
        # and card_contribution is queried only once (no duplicate DB read);
        # relationship_profile hoists cleanly into stable_instruction (Layer 2 cache).
        volatile_reader = Mock(return_value=volatile_card)
        app_volatile = NS(
            messages=_stub_messages(
                relationship_profile_context=_RelProfile(),
                acquaintance=NS(card_contribution=volatile_reader),
            ),
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
            router=NS(profiles={}),
        )
        prompt_v = build_core_reply_prompt(app_volatile, ctx, NS(text="你好", event_id="e1"), at=at)
        volatile_reader.assert_called_once()
        self.assertIn("【当前私聊关系资料】", prompt_v.stable_instruction)
        self.assertNotIn("【当前私聊关系资料】", prompt_v.context_instruction)
        self.assertIn("relationship_profile", prompt_v.sections)
        self.assertNotIn("当前相识资料", prompt_v.stable_instruction)
        self.assertIn("当前相识资料", prompt_v.context_instruction)

        # Invariant private person_card (no volatile counters) hoists cleanly into stable_instruction.
        invariant_reader = Mock(return_value=invariant_card)
        app_invariant = NS(
            messages=_stub_messages(
                relationship_profile_context=_RelProfile(),
                acquaintance=NS(card_contribution=invariant_reader),
            ),
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
            router=NS(profiles={}),
        )
        prompt_i = build_core_reply_prompt(app_invariant, ctx, NS(text="你好", event_id="e2"), at=at)
        invariant_reader.assert_called_once()
        self.assertIn("当前相识资料", prompt_i.stable_instruction)
        self.assertNotIn("当前相识资料", prompt_i.context_instruction)

        # Absent private person_card also performs only a single lookup.
        empty_reader = Mock(return_value=None)
        app_empty = NS(
            messages=_stub_messages(acquaintance=NS(card_contribution=empty_reader)),
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
            router=NS(profiles={}),
        )
        prompt_e = build_core_reply_prompt(app_empty, ctx, NS(text="你好", event_id="e3"), at=at)
        empty_reader.assert_called_once()
        self.assertNotIn("person_card", prompt_e.sections)

    async def test_foreground_external_memory_defers_to_model_owner_while_background_bridge_works(self):
        owner_plugin, aux_plugin = object(), object()
        stars = [NS(star_cls=owner_plugin, activated=True), NS(star_cls=aux_plugin, activated=True)]
        native = NS(get_all_stars=lambda: stars)
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)

        owner_read = AsyncMock(return_value={"items": [{"id": "m1", "content": "喜欢乌龙茶"}]})
        aux_read = AsyncMock(return_value={"items": [{"id": "m2", "content": "辅助记忆"}]})
        registry.register("memory_companion", plugin=owner_plugin, read=owner_read, handles_model_memory=True, priority=10)
        registry.register("aux_reader", plugin=aux_plugin, read=aux_read, handles_model_memory=False, priority=1)

        from companion_v2.foundation.refs import AudienceRef, ScopeRef, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal

        subject = SubjectRef("inst-1", SubjectKind.HUMAN, "u1")
        role_subject = SubjectRef("inst-1", SubjectKind.BOT, "r1")
        scope = ScopeRef("inst-1", "qq-main", ScopeKind.PRIVATE, "200", "bot-1", "100", "conv-1", "sess-1")
        principal = AuthenticatedHostPrincipal("inst-1", "astrbot", "qq-main", "200", "bot-1", "100")
        ctx = NS(
            key="priv:k1",
            scope=scope,
            actor=NS(subject=subject, principal=principal),
            audience=AudienceRef(scope, (subject,)),
            role_binding=NS(role=role_subject, revision=1),
        )
        policy = NS(automatic_context=True, context_items=8, context_chars=2400, query_chars=240)
        access = NS(check=lambda _ctx: None, policy_for=lambda _ctx: policy)
        app = NS(runtime=object(), memory=NS(writer=NS(access=access)))

        # Foreground core reply defers completely when ANY active handles_model_memory=True owner exists.
        with patch("astrbot_host.external_memory.authorize_memory_request", side_effect=lambda _a, _c, _r, _e, req: req):
            fg = await prepare_external_memory(native, app, ctx, NS(text="喝什么茶"))
            self.assertIsNone(fg)
            owner_read.assert_not_awaited()
            aux_read.assert_not_awaited()

            # Background task read bridge still reaches MC's read API!
            bg = await prepare_background_external_memory(native, app, ctx, query="喝什么茶", purpose="recall")
            self.assertIsNotNone(bg)
            self.assertEqual(bg["provider_id"], "memory_companion")
            self.assertEqual(bg["items"][0]["content"], "喜欢乌龙茶")
            owner_read.assert_awaited_once()

            # Foreground section builder also refuses injection if a model-memory owner is active.
            stale_material = {
                "provider_id": "aux_reader", "items": [{"content": "旧材料"}],
                "_context_key": ctx.key, "_registry": registry,
                "_registration": registry.select("read", handles_model_memory=False),
                "_request": {},
            }
            self.assertEqual(external_memory_section(stale_material, app, ctx), "")


if __name__ == "__main__":
    unittest.main()
