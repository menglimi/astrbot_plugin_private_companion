"""Tests for PR-PC4: structured agenda interruptibility (free|busy|do_not_disturb),
busy_gate delexicon, passive_cadence & group_questions zero-wordlist slimming, and
SemanticPrototypeRouter news context classification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from companion_v2.agenda.models import INTERRUPTIBILITY_CHOICES, normalize_interruptibility, schedule_interruptibility
from companion_v2.agenda.planning_output import _normalize_interruptibility
from companion_v2.agenda.weekly_schedule import _parse_interruptibility
from companion_v2.conversation import busy_gate, group_questions, passive_cadence
from companion_v2.decision.prototype_router import SemanticPrototypeRouter
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.proactive.news_context import (
    NEWS_PROTOTYPE_ROUTES,
    requests_news,
    requests_shared_source,
)


NOW = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)


def _plan(title: str, *, interruptibility: str = "", planning_interruptibility: str = ""):
    item = {
        "kind": "role_plan",
        "state": "accepted",
        "title": title,
        "detail": "",
        "presence": "",
        "duration_minutes": 45,
        "schedule": {
            "anchor": NOW.isoformat(),
            "timezone_name": "UTC",
            "frequency": "once",
            "interval": 1,
            "count": None,
            "fold": 0,
            "gap_policy": "reject",
        },
    }
    if interruptibility:
        item["interruptibility"] = interruptibility
    if planning_interruptibility:
        item["planning"] = {"interruptibility": planning_interruptibility}
    return item


class ScheduleInterruptibilityAndBusyGateTests(unittest.TestCase):
    def test_three_state_interruptibility_enum_across_agenda_models(self):
        self.assertEqual(INTERRUPTIBILITY_CHOICES, frozenset(("free", "busy", "do_not_disturb")))
        for value in ("free", "busy", "do_not_disturb"):
            self.assertEqual(normalize_interruptibility(value), value)
            self.assertEqual(_normalize_interruptibility(value), value)
            self.assertEqual(_parse_interruptibility(value, "f"), value)
        self.assertEqual(normalize_interruptibility("do-not-disturb"), "do_not_disturb")
        # Generated plans discard one malformed optional field without losing the day.
        self.assertEqual(_normalize_interruptibility("invalid_state"), "")
        with self.assertRaises(ValueError):
            _parse_interruptibility("invalid_state", "interruptibility")

    def test_s09_busy_gate_uses_interruptibility_and_laya_wake_urgency_without_wordlists(self):
        # Default keyword lists are retired (empty) — zero 127-word keyword dependency!
        self.assertEqual(busy_gate.DEFAULT_ACTIVITY_KEYWORDS, ())
        self.assertEqual(busy_gate.DEFAULT_EXCLUDE_KEYWORDS, ())
        self.assertEqual(busy_gate.DEFAULT_URGENT_KEYWORDS, ())

        settings = busy_gate.Settings.from_values({**busy_gate.DEFAULTS, "busy_reply_gate_enabled": True})
        self.assertEqual(settings.busy_activity_keywords, ())

        # S09 exact scenario: {"title": "钢琴排练", "interruptibility": "busy"} triggers delay with 0 keywords
        rehearsal = _plan("钢琴排练", interruptibility="busy")
        ctx_busy = busy_gate.busy_context([rehearsal], now=NOW, settings=settings)
        self.assertTrue(ctx_busy["busy"])
        self.assertEqual(ctx_busy["reason"], "schedule_interruptibility")
        self.assertEqual(ctx_busy["interruptibility"], "busy")
        self.assertGreaterEqual(busy_gate.defer_seconds(settings, now=NOW, busy=ctx_busy, text="在忙吗"), 60.0)

        # do_not_disturb triggers strict busy reason
        exam = _plan("音乐学院演出", planning_interruptibility="do_not_disturb")
        ctx_dnd = busy_gate.busy_context([exam], now=NOW, settings=settings)
        self.assertTrue(ctx_dnd["busy"])
        self.assertEqual(ctx_dnd["reason"], "schedule_do_not_disturb")
        self.assertEqual(ctx_dnd["interruptibility"], "do_not_disturb")
        legacy = {**exam, "duration_minutes": 90, "planning": {}, "interruptibility": "do-not-disturb"}
        self.assertEqual(schedule_interruptibility(legacy), "do_not_disturb")
        from companion_v2.role_work.state.snapshot_projection import _project_calendar_occurrence
        projection = _project_calendar_occurrence(
            {**legacy, "start": NOW.isoformat(), "end": (NOW + timedelta(minutes=90)).isoformat()}, observed_at=NOW)
        self.assertEqual(projection[2]["interruptibility"], "do_not_disturb")
        combined = busy_gate.busy_context((rehearsal, exam, legacy), now=NOW, settings=settings)
        self.assertEqual(combined["until"], NOW + timedelta(minutes=90))
        self.assertEqual(combined["reason"], "schedule_do_not_disturb")
        self.assertEqual(busy_gate.proactive_defer_until(settings, combined, now=NOW), NOW + timedelta(minutes=100))
        self.assertTrue(busy_gate.busy_exempt_source({"calendar_event": {}}))

        # free explicitly clears busy regardless of title
        free_plan = _plan("午后喝咖啡", interruptibility="free")
        ctx_free = busy_gate.busy_context([free_plan], now=NOW, settings=settings)
        self.assertFalse(ctx_free["busy"])

        # Laya TurnIntentBundle.wake_urgency == "urgent" bypasses busy delay without urgent keyword table
        urgent_bundle = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("wake_urgency",),
            wake_urgency="urgent",
        )
        self.assertEqual(
            busy_gate.bypass_reason("我这边突然出了一点很急的状况", settings=settings, turn_intent_bundle=urgent_bundle),
            "laya_wake_urgent",
        )
        self.assertEqual(
            busy_gate.defer_seconds(settings, now=NOW, busy=ctx_busy, text="突然有急事", turn_intent_bundle=urgent_bundle),
            0.0,
        )
        # Hard crisis safety override still always bypasses
        self.assertEqual(busy_gate.bypass_reason("我不想活了", settings=settings), "hard_safety_crisis")


class PassiveCadenceAndGroupQuestionsDelexiconTests(unittest.TestCase):
    def test_passive_cadence_prefers_turn_intent_bundle_and_uses_structural_fallback(self):
        self.assertFalse(hasattr(passive_cadence, "_PRACTICAL_TASK_RE"))
        serious = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("turn_posture",),
            turn_posture="serious",
        )
        playful = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("turn_posture",),
            turn_posture="playful",
        )
        self.assertTrue(passive_cadence.looks_like_practical_request("聊聊这个安排", turn_intent_bundle=serious))
        self.assertFalse(passive_cadence.looks_like_practical_request("帮我写段代码吧", turn_intent_bundle=playful))
        # Structural fallback detects code fence / URL / traceback / protocol token without Chinese wordlists
        self.assertTrue(passive_cadence.looks_like_practical_request("```python\nprint(1)\n```"))
        self.assertTrue(passive_cadence.looks_like_practical_request("看下 https://example.com/docs"))
        self.assertTrue(passive_cadence.looks_like_practical_request("ValueError: bad token"))
        self.assertFalse(passive_cadence.looks_like_practical_request("今晚吃什么呀"))

    def test_group_questions_uses_wake_urgency_and_structural_fallback_without_regex_lists(self):
        for legacy_name in ("QUESTION", "PUBLIC_HELP", "TROUBLE", "URGENT", "SHORT_REACTION"):
            self.assertFalse(hasattr(group_questions, legacy_name))
        urgent_help = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("group_mood", "wake_urgency"),
            group_mood="help_request",
            wake_urgency="urgent",
        )
        res = group_questions.question_signal("电脑突然黑屏开不了机", turn_intent_bundle=urgent_help)
        self.assertGreaterEqual(res["score"], 90)
        self.assertTrue(res["public_help"])
        self.assertEqual(res["source"], "laya_group_mood")

        # Structural cues may enter review, but cannot establish public help.
        offline_q = group_questions.question_signal("请问大家报错怎么解决？")
        self.assertLess(offline_q["score"], 65)
        self.assertFalse(offline_q["public_help"])
        self.assertEqual(group_questions.question_signal("明天要一起坐车去图书馆吗？")["score"], offline_q["score"])
        offline_plain = group_questions.question_signal("今天晚饭真好吃")
        self.assertEqual(offline_plain["score"], 0)


class NewsPrototypeRouterDelexiconTests(unittest.TestCase):
    def test_news_context_uses_semantic_prototype_router_without_49_word_table(self):
        import companion_v2.proactive.news_context as nc

        for legacy_name in ("_NEWS_CUES", "_CURRENT_CUES", "_AI_TOPICS", "_SOURCE_FOLLOWUP_CUES", "_SHARED_NEWS_CUES"):
            self.assertFalse(hasattr(nc, legacy_name))

        router = SemanticPrototypeRouter(
            routes=NEWS_PROTOTYPE_ROUTES,
            centroids={
                "ai_news_lookup": [1.0, 0.0, 0.0],
                "shared_source_followup": [0.0, 1.0, 0.0],
                "ordinary_chat": [0.0, 0.0, 1.0],
            },
            threshold=0.62,
        )
        self.assertTrue(requests_news("最近 AI 领域有什么新动态", vector=[0.98, 0.1, 0.0], router=router))
        self.assertFalse(requests_news("今晚吃拉面吧", vector=[0.0, 0.1, 0.99], router=router))
        self.assertTrue(requests_shared_source("刚才那条新闻出处链接发我一下", vector=[0.05, 0.99, 0.0], router=router))
        self.assertFalse(requests_shared_source("最近 AI 领域有什么新动态", vector=[0.98, 0.1, 0.0], router=router))
        # Strict Fail-Open when vectors/router absent
        self.assertFalse(requests_news("AI新闻", vector=None, router=None))


if __name__ == "__main__":
    unittest.main()
