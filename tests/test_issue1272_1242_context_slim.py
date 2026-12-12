"""Regression tests for #1272 context slimming/hoisting and #1242 deterministic bloat pruning."""

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_context import (
    DAILY_CALENDAR_PIN_HEADER,
    _filter_relevant_inspirations,
    build_core_reply_prompt,
)
from astrbot_host.core_reply_perception import (
    _structured_background,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.perception_settings import DEFAULTS as PERCEPTION_DEFAULTS
from companion_v2.foundation.refs import ScopeKind
from companion_v2.role_work.state.service import project_foreground_activities


UTC = timezone.utc


def _minimal_messages(**overrides):
    base = dict(
        role_profile_context=None,
        acquaintance=NS(card_contribution=lambda *_a, **_kw: None),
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
        group_context=NS(authorize=lambda *_a: None),
    )
    base.update(overrides)
    return NS(**base)


class Issue1272And1242ContextSlimTests(unittest.IsolatedAsyncioTestCase):
    def test_sent_messages_filters_items_older_than_prior_user_input(self):
        at = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
        prior_user_iso = "2026-12-12T10:00:00+00:00"
        items = [
            {"text": "更早已经聊过的旧主动消息", "delivered_at": "2026-12-12T08:30:00+00:00",
             "owner": "proactive.contact", "_history_round": "r-old",
             "_history_part": {"sequence": 1, "part_count": 1}},
            {"text": "用户上轮之后刚发的新主动消息", "delivered_at": "2026-12-12T11:15:00+00:00",
             "owner": "proactive.contact", "_history_round": "r-new",
             "_history_part": {"sequence": 1, "part_count": 1}},
        ]
        runtime = NS(read_one=lambda _sql, _params: {"observed_at": prior_user_iso})
        bg_history = NS(capture=lambda *_a, **_kw: {}, read=lambda *_a, **_kw: items)
        settings = {**PERCEPTION_DEFAULTS, "calendar_enabled": False}
        app = NS(
            runtime=runtime,
            messages=_minimal_messages(),
            background_history=bg_history,
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
        )
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE), key="ctx-sent-filter", actor=NS(), role_binding=NS(role=NS()))
        prompt = build_core_reply_prompt(app, ctx, NS(text="回来了", event_id="evt-now", at=at), at=at)
        self.assertIn("用户上轮之后刚发的新主动消息", prompt.context_instruction)
        self.assertNotIn("更早已经聊过的旧主动消息", prompt.context_instruction)

    def test_legacy_memory_honors_mem_delegated_and_falls_back_when_not_delegated(self):
        at = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
        legacy_calls = []

        class FakeLegacy:
            def context(self, *_a, **_kw):
                legacy_calls.append("called")
                return (ContextContribution("leg-1", "memory.legacy", "legacy_memory",
                                            ContributionState.READY, '{"summary":"旧迁移历史"}'),)

        memory_owner = NS(
            query=NS(legacy=FakeLegacy()),
            writer=NS(access=NS(policy_for=lambda _c: NS(automatic_context=True, context_items=3))),
        )
        settings = {**PERCEPTION_DEFAULTS, "calendar_enabled": False}
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE), key="ctx-legacy-del", actor=NS(), role_binding=NS(role=NS()))

        delegated_app = NS(
            messages=_minimal_messages(memory_context=NS(delegated=lambda _c: True)),
            memory=memory_owner,
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
        )
        delegated_prompt = build_core_reply_prompt(
            delegated_app, ctx, NS(text="聊聊", event_id="evt-1", at=at), at=at,
        )
        self.assertNotIn("legacy_memory", delegated_prompt.sections)
        self.assertFalse(delegated_prompt.static_contract_features["legacy_memory"])
        self.assertEqual(legacy_calls, [])

        # When delegation is OFF, legacy_memory feature activates cleanly.
        local_app = NS(
            messages=_minimal_messages(memory_context=NS(delegated=lambda _c: False)),
            memory=memory_owner,
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
        )
        local_prompt = build_core_reply_prompt(
            local_app, ctx, NS(text="聊聊", event_id="evt-2", at=at), at=at,
        )
        self.assertTrue(local_prompt.static_contract_features["legacy_memory"])

    async def test_daily_calendar_and_personal_dates_hoist_to_layer2_and_trim_zone_c(self):
        at = datetime(2026, 10, 23, 8, 0, tzinfo=UTC)
        settings = {
            **PERCEPTION_DEFAULTS,
            "calendar_timezone": "Asia/Shanghai",
            "calendar_enabled": True,
            "holiday_enabled": True,
            "lunar_enabled": True,
            "almanac_enabled": False,
            "automatic_solar_terms_enabled": False,
        }

        class RoleProfile:
            def capture(self, *_a):
                return {"fields": {"birthday": "10月24日"}}

            def instruction(self, *_a):
                return ""

        app = NS(
            messages=_minimal_messages(role_profile_context=RoleProfile()),
            perception_settings=NS(capture=lambda *_a: {"settings": settings}),
            router=NS(profiles={}),
            tools=NS(),
        )
        ctx = NS(scope=NS(kind=ScopeKind.PRIVATE), key="ctx-cal-hoist", actor=NS(), role_binding=NS(role=NS()))
        prompt = build_core_reply_prompt(app, ctx, NS(text="今天过得怎么样", event_id="evt-cal", at=at), at=at)
        self.assertIn(DAILY_CALENDAR_PIN_HEADER, prompt.stable_instruction)
        self.assertIn("角色生日", prompt.stable_instruction)

        prepared = {
            "context": ctx,
            "native_input": NS(text="今天过得怎么样", event_id="evt-cal", at=at),
            "static_contract_features": prompt.static_contract_features,
            "perception_options": prompt.perception_options,
            "perception_context": prompt.perception_context,
            "perception_instructions": prompt.perception_instructions,
            "stable_prompt_instruction": prompt.stable_instruction,
        }
        event = NS(get_extra={CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared}}.get)
        request = NS(system_prompt="当前人格\n" + prompt.stable_instruction, extra_user_content_parts=[])
        inject_core_reply_perception_policy(event, request)
        await inject_core_reply_perception_context(event, request, prefetched={})
        zone_c = json.loads(
            request.extra_user_content_parts[-1].text
            .removeprefix("<companion_v2_context>\n")
            .removesuffix("\n</companion_v2_context>")
        )
        conv = zone_c["conversation"]
        # Dynamic clock stays in Zone C, while hoisted static personal dates & lunar fields are trimmed.
        self.assertIn("local_time", conv["local_calendar_context"])
        self.assertIn("local_date", conv["local_calendar_context"])
        self.assertNotIn("lunar_date", conv["local_calendar_context"])
        self.assertNotIn("weekday", conv["local_calendar_context"])
        self.assertNotIn("personal_date_context", conv)

    def test_proactive_inspirations_on_demand_for_passive_turns(self):
        stale = ContextContribution(
            "insp-1", "proactive.inspirations", "shared_news_provenance", ContributionState.READY,
            json.dumps({
                "items": [{
                    "text": "昨天刷到一篇星空观测报道",
                    "shared_at": "2026-12-11T09:00:00+00:00",
                    "provenance": {"media": "天文快报", "title": "冬季星图观测", "url": "https://example.invalid/a"},
                }]
            }, ensure_ascii=False),
        )
        prior_user = "2026-12-12T10:00:00+00:00"
        # Ordinary passive turn with unrelated chat omits stale unlinked inspiration.
        self.assertIsNone(
            _filter_relevant_inspirations(stale, prior_user_at=prior_user, input_text="晚饭想吃拉面")
        )
        # Explicit data-driven provenance media mention keeps it on demand.
        by_media = _filter_relevant_inspirations(stale, prior_user_at=prior_user, input_text="天文快报那个链接还在吗")
        self.assertIsNotNone(by_media)
        # Structured Laya memory recall need keeps it on demand.
        by_laya = _filter_relevant_inspirations(
            stale, prior_user_at=prior_user, input_text="刚才那篇在哪看到的",
            laya_decision={"memory_recall_need": "light"},
        )
        self.assertIsNotNone(by_laya)
        # Fresh inspiration shared after prior_user_at is always kept.
        fresh = ContextContribution(
            "insp-2", "proactive.inspirations", "shared_news_provenance", ContributionState.READY,
            json.dumps({"items": [{"text": "刚刚分享的趣闻", "shared_at": "2026-12-12T11:00:00+00:00"}]}, ensure_ascii=False),
        )
        self.assertIsNotNone(_filter_relevant_inspirations(fresh, prior_user_at=prior_user, input_text="哈哈"))

    def test_project_foreground_activities_prunes_completed_bloat_and_raw_sources(self):
        raw_items = [
            {
                "id": "act-active", "revision": 3, "state": "active", "kind": "reading",
                "description": "正在读《银河铁道之夜》", "started_at": "2026-12-12T08:00:00Z",
                "updated_at": "2026-12-12T09:00:00Z", "due_at": None,
                "sources": [{"source_id": "src-huge", "owner": "role.life", "version": {"revision": 1}}],
            },
            *[
                {
                    "id": f"act-done-{i}", "revision": 2, "state": "completed", "kind": "sleep",
                    "description": f"旧睡眠记录-{i}", "started_at": "2026-12-10T00:00:00Z",
                    "updated_at": f"2026-12-11T0{i}:00:00Z", "due_at": None,
                    "sources": [{"source_id": f"src-{i}", "owner": "role.life"}],
                }
                for i in range(10)
            ],
        ]
        projected = project_foreground_activities({"items": raw_items, "partial": False}, max_completed=2)
        self.assertEqual(len(projected["items"]), 3)
        self.assertEqual(projected["items"][0]["id"], "act-active")
        self.assertTrue(projected["partial"])
        for item in projected["items"]:
            self.assertNotIn("sources", item)
            self.assertNotIn("revision", item)
            self.assertNotIn("due_at", item)

    def test_structured_background_drops_empty_section_shell_after_all_contacts_fold(self):
        delivered = "2026-12-12T08:00:00+00:00"
        prepared = {
            "prompt_context_instruction": "base",
            "native_contact_parts": (("sent_1", 1),),
            "prompt_context_blocks": (
                {
                    "title": "本窗口已发送的主动消息与提醒",
                    "instruction": "仅用于参考的规则文案",
                    "materials": [
                        {
                            "kind": "confirmed_background_message",
                            "content": {
                                "ref": "sent_1",
                                "part": {"sequence": 1, "part_count": 1},
                                "delivered_at": delivered,
                                "role": "assistant",
                                "text": "早安呀。",
                                "owner": "proactive.contact",
                            },
                        }
                    ],
                },
            ),
        }
        timeline = {
            "before_input": [
                {
                    "speaker": "assistant",
                    "at": delivered,
                    "sent_ref": "sent_1",
                    "part": {"sequence": 1, "part_count": 1},
                    "text_in_host_history": True,
                },
                {"speaker": "user", "at": "2026-12-12T09:00:00+00:00", "text": "早安"},
            ]
        }
        orig_timeline = {
            "before_input": [
                {
                    "speaker": "assistant",
                    "at": delivered,
                    "sent_ref": "sent_1",
                    "part": {"sequence": 1, "part_count": 1},
                    "text": "早安呀。",
                },
                {"speaker": "user", "at": "2026-12-12T09:00:00+00:00", "text": "早安"},
            ]
        }
        result = _structured_background(
            prepared,
            "base",
            private_context=timeline,
            original_private_context=orig_timeline,
        )
        # All contacts folded cleanly -> no empty instruction-only section shell remains.
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
