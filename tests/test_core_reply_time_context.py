from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import CURRENT_TIME_MEANING, build_core_reply_prompt
from astrbot_host.core_reply_perception import (
    SLIM_CALENDAR_RULE,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.conversation.date_context import CALENDAR_INSTRUCTION
from companion_v2.foundation.refs import ScopeKind
from companion_v2.system_prompts.catalog import CORE_REPLY_TIME_STYLE


class CoreReplyTimeContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_prompt_always_includes_local_clock_and_history_boundary(self):
        settings = {"guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                    "platform_enabled": True, "model_route_enabled": True,
                    "configured_modalities_enabled": True}
        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=None,
            expression_style_context=None,
            group_context=NS(authorize=lambda *_args: None),
        )
        application = NS(
            messages=messages,
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
        )
        context = NS(scope=NS(kind=ScopeKind.PRIVATE))
        native_input = NS(text="才八点", event_id="clock-test")
        at = datetime(2026, 10, 12, 14, 55, tzinfo=timezone.utc)

        prompt = build_core_reply_prompt(application, context, native_input, at=at)

        perception = json.loads(prompt.perception_context)
        self.assertEqual(perception["current_local_time"]["local_time"], "22:55")
        self.assertEqual(perception["current_local_time"]["timezone"], "Asia/Shanghai")
        self.assertNotIn('"local_time":"22:55"', prompt.instruction)
        self.assertIn(CURRENT_TIME_MEANING + "\n" + CORE_REPLY_TIME_STYLE, prompt.perception_instructions)
        self.assertEqual(prompt.perception_options, (True, True, True))
        application.runtime = object()
        with patch("astrbot_host.core_reply_context.SystemPromptContext") as prompts:
            prompts.return_value.overrides.return_value = {"reply_style": "自己的风格", "reply_time_style": ""}
            configured = build_core_reply_prompt(application, context, native_input, at=at)
        self.assertEqual(configured.perception_style, "自己的风格")
        self.assertIn(CURRENT_TIME_MEANING, configured.perception_instructions)
        self.assertNotIn(CORE_REPLY_TIME_STYLE, "\n".join(configured.perception_instructions))
        self.assertEqual(json.loads(configured.perception_context)["current_local_time"],
                         perception["current_local_time"])

        settings["calendar_enabled"] = True
        for scope in (ScopeKind.PRIVATE, ScopeKind.GROUP):
            context.scope.kind = scope
            for custom in ("", "沿着人物卡的语气决定怎样接话。"):
                with self.subTest(scope=scope, custom=custom):
                    with patch("astrbot_host.core_reply_context.SystemPromptContext") as prompts:
                        prompts.return_value.overrides.return_value = {"reply_time_style": custom}
                        configured = build_core_reply_prompt(application, context, native_input, at=at)
                    prepared = {
                        "context": context,
                        "native_input": native_input,
                        "static_contract_features": configured.static_contract_features,
                        "perception_options": configured.perception_options,
                        "perception_context": configured.perception_context,
                        "perception_instructions": configured.perception_instructions,
                    }
                    extras = {CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared}}
                    event = NS(get_extra=extras.get)
                    request = NS(system_prompt="当前人格", extra_user_content_parts=[])
                    inject_core_reply_perception_policy(event, request)
                    await inject_core_reply_perception_context(event, request, prefetched={})
                    user_context = "\n".join(part.text for part in request.extra_user_content_parts)
                    full_prompt = request.system_prompt + "\n" + user_context
                    self.assertIn(SLIM_CALENDAR_RULE, request.system_prompt)
                    self.assertNotIn(CALENDAR_INSTRUCTION, user_context)
                    self.assertRegex(user_context, r'"local_date":\s*"2026-10-12"')
                    self.assertNotIn(CORE_REPLY_TIME_STYLE, full_prompt)
                    self.assertNotIn("先自然打招呼", full_prompt)
                    if custom:
                        self.assertEqual(full_prompt.count(custom), 1)
        settings["calendar_enabled"] = False
        context.scope.kind = ScopeKind.PRIVATE

        # Native snapshots name their arrival time ``at``. Preparation can run
        # after another reply part has been sent, so its wall time is too late.
        native_input.at = at.replace(minute=54)
        capture = Mock(return_value={})
        application.background_history = NS(capture=capture,
                                            read=lambda *_args, **_kwargs: ())
        context.key = "private-time-test"
        build_core_reply_prompt(application, context, native_input, at=at)
        self.assertEqual(capture.call_args.args[1], native_input.at)

        context.scope.kind = ScopeKind.GROUP
        group_prompt = build_core_reply_prompt(application, context, native_input, at=at)
        self.assertIn("perception", group_prompt.sections)
        self.assertIn("current_local_time", group_prompt.perception_context)
        self.assertEqual(group_prompt.perception_options, (True, True, True))

    def test_reflection_created_anniversary_is_available_inside_private_reply_context(self):
        settings = {"guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                    "platform_enabled": True, "model_route_enabled": True,
                    "configured_modalities_enabled": True}
        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None, proactive_inspirations=None, relationship_profile_context=None,
            memory_context=None, relationship_context=None, life_context=None,
            role_growth_context=None, role_self_review_context=None, open_items_context=None,
            role_state_context=None, expression_style_context=None,
            group_context=NS(authorize=lambda *_args: None),
        )
        application = NS(
            messages=messages,
            runtime=object(),
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
        )
        context = NS(scope=NS(kind=ScopeKind.PRIVATE), key="anniversary-private",
                     actor=NS(), role_binding=NS(role=NS()))
        anniversary = {"basis": "auto_relationship_anniversary", "label": "第一次认真说出喜欢",
                       "date": "2026-10-23", "days_until": 0, "calendar": "gregorian"}
        with patch("companion_v2.relationships.anniversaries.upcoming", return_value=(anniversary,)):
            prompt = build_core_reply_prompt(
                application, context, NS(text="今天是什么日子", event_id="anniversary-question"),
                at=datetime(2026, 10, 23, 8, 0, tzinfo=timezone.utc))
        perception = json.loads(prompt.perception_context)
        self.assertNotIn("personal_date_context", perception)
        self.assertIn("【当日日历与纪念日】", prompt.stable_instruction)
        self.assertIn("第一次认真说出喜欢", prompt.stable_instruction)
        self.assertIn("auto_anniversaries", prompt.stable_instruction)
        self.assertTrue(any("auto_anniversaries" in item for item in prompt.perception_instructions))

    def test_stable_role_guidance_is_separate_from_turn_background(self):
        from companion_v2.conversation.reply_settings import GROUP
        from companion_v2.conversation.foreground import ContributionState

        contribution = NS(purpose="relationship_background", state=ContributionState.READY,
                          payload='{"interpretation":"今天一起聊了星星"}')
        messages = NS(
            role_profile_context=NS(capture=lambda *_: {}, instruction=lambda *_: "稳定角色档案"),
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None, proactive_inspirations=None, relationship_profile_context=None,
            memory_context=None,
            relationship_context=NS(capture=lambda *_: {}, contributions=lambda *_: (contribution,)),
            life_context=None, role_growth_context=None, role_self_review_context=None,
            open_items_context=None, role_state_context=None, expression_style_context=None,
        )
        settings = {"guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                    "platform_enabled": True, "model_route_enabled": True,
                    "configured_modalities_enabled": True}
        app = NS(messages=messages, perception_settings=NS(capture=lambda *_: {"settings": settings}),
            reply_settings=NS(snapshot=lambda *_: NS(values={
                GROUP + ".style_prompt": "自然地接话",
                GROUP + ".prompt_style_mode": "guided",
                GROUP + ".enable_humanized_expression": True,
                GROUP + ".humanized_expression_prompt": "别像在做汇报",
            })), router=NS(profiles={}), tools=NS())
        context = NS(scope=NS(kind=ScopeKind.PRIVATE), actor=NS(), role_binding=NS(role=NS()), key="context")
        native_input = NS(text="晚上看星星", event_id="split-context-test")

        prompt = build_core_reply_prompt(app, context, native_input, at=datetime(2026, 10, 12, tzinfo=timezone.utc))

        self.assertNotIn("稳定角色档案", prompt.stable_instruction)
        self.assertIn("自然地接话", prompt.stable_instruction)
        self.assertIn("别像在做汇报", prompt.stable_instruction)
        self.assertNotIn("今天一起聊了星星", prompt.stable_instruction)
        self.assertIn("今天一起聊了星星", prompt.context_instruction)
        self.assertNotIn("稳定角色档案", prompt.context_instruction)

    def test_personal_birthday_reference_is_prioritized_and_scoped_to_private_window(self):
        settings = {"guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": True,
                    "holiday_enabled": False, "holiday_country": "CN", "lunar_enabled": False,
                    "automatic_solar_terms_enabled": False, "almanac_enabled": False,
                    "platform_enabled": True, "model_route_enabled": True,
                    "configured_modalities_enabled": True}

        class RoleProfile:
            def capture(self, *_args):
                return {"fields": {"birthday": "10月24日"}}

            def instruction(self, *_args):
                return ""

        class RelationshipProfile:
            def capture(self, context, *_args):
                return {"fields": {"user_birthday": "2001-10-24"}} \
                    if context.scope.kind is ScopeKind.PRIVATE else None

            def instruction(self, *_args):
                return ""

        messages = NS(
            role_profile_context=RoleProfile(),
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None, proactive_inspirations=None,
            relationship_profile_context=RelationshipProfile(), memory_context=None,
            relationship_context=None, life_context=None, role_growth_context=None,
            role_self_review_context=None, open_items_context=None, role_state_context=None,
            expression_style_context=None,
        )
        application = NS(messages=messages,
            perception_settings=NS(capture=lambda *_args: {"settings": settings}),
            router=NS(profiles={}), tools=NS())
        context = NS(scope=NS(kind=ScopeKind.PRIVATE), key="birthday-private",
                     actor=NS(), role_binding=NS(role=NS()))
        native_input = NS(text="看看明天是什么日子", event_id="birthday-date-question")
        at = datetime(2026, 10, 23, 8, 0, tzinfo=timezone.utc)

        prompt = build_core_reply_prompt(application, context, native_input, at=at)
        perception = json.loads(prompt.perception_context)
        self.assertNotIn("personal_date_context", perception)
        self.assertIn("【当日日历与纪念日】", prompt.stable_instruction)
        self.assertIn("角色生日", prompt.stable_instruction)
        self.assertIn("对方生日", prompt.stable_instruction)
        self.assertTrue(any("先自然说明与当前日期相符的个人日期" in item
                            for item in prompt.perception_instructions))

        context.scope.kind = ScopeKind.GROUP
        group_prompt = build_core_reply_prompt(application, context, native_input, at=at)
        group_perception = json.loads(group_prompt.perception_context)
        self.assertEqual(group_perception["personal_date_context"]["entries"], [
            {"subject": "role", "label": "角色生日", "date": "2026-10-24",
             "days_until": 1, "calendar": "gregorian"},
        ])


if __name__ == "__main__":
    unittest.main()
