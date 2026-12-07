"""Regression & adversarial tests for R2 PR-04 PC (neutral schedule JSON enums)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.planning import _is_meal_block
from companion_v2.agenda.planning_output import INSTRUCTION, parse_output
from companion_v2.conversation.busy_gate import Settings, busy_context, bypass_reason
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.role_work.life.body_clock import classify_calendar_alarm
from companion_v2.role_work.life.calendar_work import routine_for
from companion_v2.role_work.state.model_wire import (
    ACTIVITY_KINDS,
    INTERRUPTIBILITY_CHOICES,
    OUTING_KINDS,
    ROOM_CATEGORIES,
    normalize_activity_kind,
    normalize_interruptibility,
    normalize_room_category,
    sanitize_schedule_enums,
)


SHANGHAI = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc


class PR04NeutralScheduleEnumsTests(unittest.TestCase):
    def test_neutral_enum_catalog_covers_12_rooms_and_11_activity_kinds(self):
        self.assertEqual(len(ROOM_CATEGORIES), 12)
        self.assertIn("music", ROOM_CATEGORIES)
        self.assertIn("bathroom", ROOM_CATEGORIES)
        self.assertEqual(normalize_room_category("琴房"), "music")
        self.assertEqual(normalize_room_category("卫生间"), "bathroom")
        self.assertEqual(len(ACTIVITY_KINDS), 11)
        self.assertEqual(INTERRUPTIBILITY_CHOICES, frozenset({"busy", "free"}))
        self.assertEqual(len(OUTING_KINDS), 8)
        self.assertEqual(normalize_activity_kind("post_meal"), "post_meal")
        self.assertEqual(normalize_interruptibility("busy"), "busy")
        self.assertIsNone(normalize_activity_kind("unknown_kind"))

        payload = {
            "activity_kind": "MEAL",
            "room_category": "Music",
            "outing_kind": "dining",
            "interruptibility": "FREE",
        }
        sanitize_schedule_enums(payload)
        self.assertEqual(
            payload,
            {"activity_kind": "meal", "room_category": "music", "outing_kind": "dining", "interruptibility": "free"},
        )
        # Prompt must stay neutral with zero map_companion coupling.
        self.assertIn("activity_kind", INSTRUCTION)
        self.assertIn("room_category", INSTRUCTION)
        self.assertNotIn("map_companion", INSTRUCTION)

    def test_parse_output_preserves_neutral_enums_for_multilingual_schedules(self):
        day_start = datetime(2026, 12, 8, 8, 0, tzinfo=SHANGHAI)
        day_end = datetime(2026, 12, 9, 0, 0, tzinfo=SHANGHAI)
        job = {
            "mode": "daily",
            "at": day_start,
            "end": day_end,
            "slot": "daily:Asia/Shanghai:2026-12-08",
            "settings": {"planning_max_items": 10, "planning_timezone": "Asia/Shanghai"},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": [],
        }
        raw = json.dumps({
            "items": [
                {
                    "title": "French restaurant dinner",
                    "start": datetime(2026, 12, 8, 19, 0, tzinfo=SHANGHAI).isoformat(),
                    "minutes": 60,
                    "detail": "Try seasonal tasting menu",
                    "activity_kind": "meal",
                    "room_category": "outdoor",
                    "outing_kind": "dining",
                    "interruptibility": "free",
                },
                {
                    "title": "Forest walk",
                    "start": datetime(2026, 12, 8, 16, 0, tzinfo=SHANGHAI).isoformat(),
                    "minutes": 45,
                    "detail": "Quiet afternoon trail walk",
                    "activity_kind": "outing",
                    "room_category": "outdoor",
                    "outing_kind": "walk",
                    "interruptibility": "free",
                },
                {
                    "title": "准备晚饭后的阅读",
                    "start": datetime(2026, 12, 8, 20, 30, tzinfo=SHANGHAI).isoformat(),
                    "minutes": 40,
                    "detail": "继续读昨晚那本短篇集",
                    "activity_kind": "reading",
                    "room_category": "study",
                    "outing_kind": "stay_in",
                    "interruptibility": "free",
                },
                {
                    "title": "Piano practice",
                    "start": datetime(2026, 12, 8, 10, 0, tzinfo=SHANGHAI).isoformat(),
                    "minutes": 50,
                    "detail": "Chopin nocturne",
                    "activity_kind": "music",
                    "room_category": "music",
                    "outing_kind": "stay_in",
                    "interruptibility": "busy",
                },
            ]
        })
        accepted, rejected = parse_output(raw, job)
        self.assertEqual(rejected, ())
        self.assertEqual(len(accepted), 4)
        by_title = {ev["title"]: meta for ev, meta in accepted}
        self.assertEqual(by_title["French restaurant dinner"]["activity_kind"], "meal")
        self.assertEqual(by_title["French restaurant dinner"]["outing_kind"], "dining")
        self.assertEqual(by_title["Forest walk"]["outing_kind"], "walk")
        self.assertEqual(by_title["准备晚饭后的阅读"]["activity_kind"], "reading")
        self.assertEqual(by_title["Piano practice"]["room_category"], "music")

    def test_meal_block_alarm_routine_and_busy_gate_consume_enums_without_title_guessing(self):
        # "准备晚饭后的阅读" has activity_kind="reading" -> NOT a meal block, YES reading routine!
        post_meal_read = {
            "kind": "role_plan",
            "state": "accepted",
            "title": "准备晚饭后的阅读",
            "planning": {"activity_kind": "reading", "interruptibility": "free"},
        }
        self.assertFalse(_is_meal_block(post_meal_read, post_meal_read))
        self.assertEqual(routine_for(post_meal_read), "reading")

        # English meal title works purely via activity_kind="meal"!
        french_dinner = {
            "kind": "role_plan",
            "state": "accepted",
            "title": "French restaurant",
            "planning": {"activity_kind": "meal"},
        }
        self.assertTrue(_is_meal_block(french_dinner, french_dinner))

        # Legacy record fallback: presence="用餐中" still works when activity_kind is absent.
        legacy_meal = {"kind": "role_plan", "state": "accepted", "title": "食堂", "presence": "用餐中"}
        self.assertTrue(_is_meal_block(legacy_meal, legacy_meal))

        # Body clock alarm classification uses activity_kind="wake" vs "sleep".
        self.assertEqual(
            classify_calendar_alarm({
                "kind": "role_plan",
                "state": "accepted",
                "title": "Early morning flight check-in",
                "planning": {"activity_kind": "wake"},
            }),
            "wake",
        )
        self.assertIsNone(
            classify_calendar_alarm({
                "kind": "role_plan",
                "state": "accepted",
                "title": "起床前多睡一会",
                "planning": {"activity_kind": "sleep"},
            })
        )

        # Busy gate honors structured focus / interruptibility without Chinese default keywords.
        now = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
        settings = Settings.from_values({"busy_reply_gate_enabled": True})
        focus_plan = {
            "id": "p1",
            "kind": "role_plan",
            "state": "accepted",
            "title": "Deep work sprint",
            "detail": "",
            "presence": "",
            "planning": {"activity_kind": "focus"},
            "schedule": {"anchor": now.isoformat(), "timezone_name": "UTC", "frequency": "once", "interval": 1, "count": None, "fold": 0, "gap_policy": "reject"},
            "duration_minutes": 60,
            "exceptions": {},
        }
        self.assertTrue(busy_context([focus_plan], now=now, settings=settings)["busy"])

        leisure_plan = {**focus_plan, "id": "p2", "title": "会议室里发呆", "planning": {"activity_kind": "leisure"}}
        self.assertFalse(busy_context([leisure_plan], now=now, settings=settings)["busy"])

        # Laya wake_urgency bypasses busy gate cleanly; ordinary "现在就回家" does not.
        urgent_bundle = TurnIntentBundle(source="laya_bundle", evaluated_heads=("wake_urgency",), wake_urgency="urgent")
        self.assertEqual(bypass_reason("出事了快帮我看看", settings=settings, turn_intent_bundle=urgent_bundle), "laya_wake_urgent")
        self.assertEqual(bypass_reason("现在就回家", settings=settings), "")


if __name__ == "__main__":
    unittest.main()
