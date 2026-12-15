"""Unit and integration tests for structured weekly schedules (planning_weekly_schedule)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.annual_calendar import parse_annual_calendar
from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_config import configured_weekly_schedule
from companion_v2.agenda.weekly_schedule import SCHEMA, parse_weekly_schedule
from companion_v2.configuration.models import ConfigurationError
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture
from tests.test_role_tool_loop import answered


ZONE = ZoneInfo("Asia/Shanghai")


def _annual(year: int, *, holidays=(), makeup_workdays=()):
    return parse_annual_calendar({
        "schema": "companion.annual-calendar.v1",
        "year": year,
        "holidays": list(holidays),
        "makeup_workdays": list(makeup_workdays),
        "solar_terms": [],
    })


def _sample_timetable(**overrides):
    payload = {
        "schema": SCHEMA,
        "term_start": "2026-09-01",
        "term_end": "2027-01-20",
        "skip_holidays": True,
        "slots": {
            "1-2": {"start": "08:00", "end": "09:40"},
            "3-4": {"start": "10:00", "end": "11:40"},
            "5-6": {"start": "14:00", "end": "15:40"},
        },
        "entries": [
            {
                "weekday": 1,
                "slot": "1-2",
                "title": "高等数学",
                "location": "A201",
                "parity": "all",
                "weeks": [1, 16],
                "interruptibility": "busy",
            },
            {
                "weekday": 1,
                "slot": "3-4",
                "title": "物理实验（单周）",
                "parity": "odd",
                "weeks": [1, 16],
            },
            {
                "weekday": 1,
                "slot": "3-4",
                "title": "编程上机（双周）",
                "parity": "even",
                "weeks": [1, 16],
            },
            {
                "weekday": 6,
                "start": "09:00",
                "end": "10:30",
                "title": "周六选修课",
            },
        ],
    }
    payload.update(overrides)
    return payload


class WeeklyScheduleDomainTests(unittest.TestCase):
    def test_do_not_disturb_survives_weekly_resolution(self):
        data = _sample_timetable()
        data["entries"][0]["interruptibility"] = "do-not-disturb"
        schedule = parse_weekly_schedule(data)
        day = schedule.resolve_day(date(2026, 9, 7), holiday_enabled=False)
        self.assertEqual(day.items[0].interruptibility, "do_not_disturb")

    def test_parse_and_resolve_parity_weeks_and_term_bounds(self):
        schedule = parse_weekly_schedule(_sample_timetable())

        # Before term_start (2026-08-31 is Monday before 2026-09-01)
        before = schedule.resolve_day(date(2026, 8, 31), holiday_enabled=False)
        self.assertEqual(before.status, "outside_term")
        self.assertEqual(before.items, ())

        # Week 2 Monday (2026-09-07): term_start 2026-09-01 is Tuesday of Week 1, so Sep 7 is Week 2 (even)
        week2 = schedule.resolve_day(date(2026, 9, 7), holiday_enabled=False)
        self.assertEqual(week2.status, "active")
        self.assertEqual(week2.week_number, 2)
        self.assertEqual([item.title for item in week2.items], ["高等数学", "编程上机（双周）"])
        self.assertEqual(week2.items[0].minutes, 100)
        self.assertEqual(week2.items[0].location, "A201")

        # Week 3 Monday (2026-09-14): odd week
        week3 = schedule.resolve_day(date(2026, 9, 14), holiday_enabled=False)
        self.assertEqual(week3.week_number, 3)
        self.assertEqual([item.title for item in week3.items], ["高等数学", "物理实验（单周）"])

        # Week 17 Monday (2026-12-21): inside term_end but outside entry weeks [1, 16]
        week17 = schedule.resolve_day(date(2026, 12, 21), holiday_enabled=False)
        self.assertEqual(week17.week_number, 17)
        self.assertEqual(week17.status, "no_entries")
        self.assertEqual(week17.items, ())

    def test_statutory_holidays_skipped_while_ordinary_weekends_and_makeup_workdays_kept(self):
        schedule = parse_weekly_schedule(_sample_timetable())
        cal = _annual(
            2026,
            holidays=[{"name": "国庆节", "start": "2026-10-01", "end": "2026-10-07"}],
            makeup_workdays=[{"date": "2026-10-10", "name": "国庆调休上班"}],
        )

        # Ordinary Saturday (2026-09-12) must NOT be skipped by chinese_calendar weekend flag
        sat = schedule.resolve_day(date(2026, 9, 12), annual_calendars=(cal,), holiday_enabled=True, holiday_country="CN")
        self.assertEqual(sat.status, "active")
        self.assertEqual([item.title for item in sat.items], ["周六选修课"])

        # Statutory holiday Monday (2026-10-05) is skipped
        hol = schedule.resolve_day(date(2026, 10, 5), annual_calendars=(cal,), holiday_enabled=True, holiday_country="CN")
        self.assertEqual(hol.status, "holiday_skipped")
        self.assertEqual(hol.holiday_label, "国庆节")
        self.assertEqual(hol.items, ())

        # Explicit makeup workday Saturday (2026-10-10) stays Saturday's own schedule (no auto weekday remap)
        makeup = schedule.resolve_day(date(2026, 10, 10), annual_calendars=(cal,), holiday_enabled=True, holiday_country="CN")
        self.assertEqual(makeup.status, "active")
        self.assertEqual([item.title for item in makeup.items], ["周六选修课"])

        # skip_holidays=False keeps entries even on statutory holidays
        keep_hol = parse_weekly_schedule(_sample_timetable(skip_holidays=False))
        kept = keep_hol.resolve_day(date(2026, 10, 5), annual_calendars=(cal,), holiday_enabled=True, holiday_country="CN")
        self.assertEqual(kept.status, "active")
        self.assertEqual(len(kept.items), 2)

    def test_day_overrides_cancel_and_replace(self):
        payload = _sample_timetable(overrides={
            "2026-09-14": {"action": "cancel", "reason": "学院运动会停课"},
            "2026-10-10": {
                "action": "replace",
                "reason": "按学校通知补周一课",
                "entries": [
                    {"slot": "1-2", "title": "高等数学（补课）", "location": "A201"},
                    {"start": "15:00", "end": "16:30", "title": "班会", "interruptibility": "free"},
                ],
            },
        })
        schedule = parse_weekly_schedule(payload)

        cancelled = schedule.resolve_day(date(2026, 9, 14), holiday_enabled=False)
        self.assertEqual(cancelled.status, "override_cancelled")
        self.assertEqual(cancelled.override_reason, "学院运动会停课")
        self.assertEqual(cancelled.items, ())

        replaced = schedule.resolve_day(date(2026, 10, 10), holiday_enabled=False)
        self.assertEqual(replaced.status, "override_replaced")
        self.assertEqual(replaced.override_reason, "按学校通知补周一课")
        self.assertEqual([item.title for item in replaced.items], ["高等数学（补课）", "班会"])
        self.assertEqual(replaced.items[1].interruptibility, "free")

    def test_fixed_work_shift_without_term_dates(self):
        schedule = parse_weekly_schedule({
            "schema": SCHEMA,
            "entries": [
                {"weekday": 2, "start": "09:00", "end": "12:00", "title": "上午值班", "presence": "值班中"},
                {"weekday": 2, "start": "14:00", "end": "18:00", "title": "下午值班"},
            ],
        })
        tue = schedule.resolve_day(date(2026, 11, 3), holiday_enabled=False)
        self.assertIsNone(tue.week_number)
        self.assertEqual(tue.status, "active")
        self.assertEqual([item.title for item in tue.items], ["上午值班", "下午值班"])
        self.assertEqual(tue.items[0].presence, "值班中")

    def test_validation_rejects_invalid_shapes_and_overlaps(self):
        invalid_payloads = [
            "{}",
            json.dumps({"schema": "wrong.v1", "entries": []}),
            json.dumps({"schema": SCHEMA, "term_start": "2026-10-01", "term_end": "2026-09-01", "entries": []}),
            json.dumps({"schema": SCHEMA, "entries": [{"weekday": 1, "start": "08:00", "end": "09:00", "title": "A", "parity": "odd"}]}),
            json.dumps({"schema": SCHEMA, "entries": [{"weekday": 1, "start": "09:00", "end": "08:00", "title": "A"}]}),
            json.dumps({"schema": SCHEMA, "entries": [
                {"weekday": 1, "start": "08:00", "end": "09:30", "title": "A"},
                {"weekday": 1, "start": "09:00", "end": "10:00", "title": "B"},
            ]}),
            json.dumps({"schema": SCHEMA, "entries": [], "overrides": {
                "2026-09-14": {"action": "cancel", "entries": [{"start": "08:00", "end": "09:00", "title": "X"}]},
            }}),
            json.dumps({"schema": SCHEMA, "entries": []}) + " " * 32769,
        ]
        for raw in invalid_payloads:
            with self.assertRaises(ConfigurationError, msg=raw[:120]):
                configured_weekly_schedule(raw)


class WeeklySchedulePlanningIntegrationTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=200),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="weekly-schedule-tests", fields=configuration_fields(self.profiles))

    async def _ready(self, weekly_payload: dict):
        host, app, context, manager = self.setup_state()
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=True,
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(weekly_payload, ensure_ascii=False),
        )
        await self.start(host)
        app.state_maintenance.bind(context, "这是原角色，作息规律。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        return app, context, manager

    async def test_daily_planning_merges_fixed_schedule_and_drops_overlapping_model_items(self):
        local_now = NOW.astimezone(ZONE)
        today_weekday = local_now.isoweekday()
        fixed_start = (local_now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        fixed_end = fixed_start + timedelta(hours=2)
        if fixed_end.date() != local_now.date():
            fixed_start = datetime.combine(local_now.date(), time(20, 0), ZONE)
            fixed_end = datetime.combine(local_now.date(), time(21, 30), ZONE)
        free_start = fixed_end + timedelta(minutes=15)

        weekly = {
            "schema": SCHEMA,
            "skip_holidays": False,
            "entries": [
                {
                    "weekday": today_weekday,
                    "start": fixed_start.strftime("%H:%M"),
                    "end": fixed_end.strftime("%H:%M"),
                    "title": "专业必修课",
                    "location": "学院教室",
                    "interruptibility": "busy",
                },
            ],
        }
        app, context, _ = await self._ready(weekly)
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        settings = app.role_state.settings(context)[0]
        mode, slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(mode, "daily")

        # Model attempts one overlapping item (must be dropped) and one free-time item (must be kept).
        model_items = [
            {
                "title": "偷偷出去玩（冲突）",
                "start": (fixed_start + timedelta(minutes=30)).isoformat(),
                "minutes": 45,
                "detail": "与固定课表重叠",
            },
            {
                "title": "课后散步",
                "start": free_start.isoformat(),
                "minutes": 30,
                "detail": "放松一下",
            },
        ]

        async def respond(_):
            return answered(json.dumps({"items": model_items}, ensure_ascii=False))

        self.model_behavior = respond
        result = await planner.run(context, instruction, mode=mode, slot=slot, automatic=True)
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(result["saved"], 2)
        self.assertTrue(any(r["code"] == "overlaps_fixed_schedule" for r in result["rejected"]))

        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        titles = [item["title"] for item in accepted]
        self.assertIn("专业必修课", titles)
        self.assertIn("课后散步", titles)
        self.assertNotIn("偷偷出去玩（冲突）", titles)

    async def test_preexisting_fixed_slot_still_blocks_overlapping_model_items(self):
        local_now = NOW.astimezone(ZONE)
        fixed_start = (local_now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        fixed_end = fixed_start + timedelta(hours=1)
        weekly = {
            "schema": SCHEMA,
            "skip_holidays": False,
            "entries": [{
                "weekday": local_now.isoweekday(),
                "start": fixed_start.strftime("%H:%M"),
                "end": fixed_end.strftime("%H:%M"),
                "title": "固定值班",
            }],
        }
        app, context, _ = await self._ready(weekly)
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]

        async def empty_model(_):
            return answered('{"items":[]}')

        self.model_behavior = empty_model
        first = await planner.run(context, instruction, mode="daily", slot="fixed-initial", manual=True)
        self.assertEqual(first["saved"], 1, first)

        async def overlapping_model(_):
            return answered(json.dumps({"items": [
                {"title": "临时安排", "start": (fixed_start + timedelta(minutes=10)).isoformat(), "minutes": 20},
            ]}, ensure_ascii=False))

        self.model_behavior = overlapping_model
        second = await planner.run(context, instruction, mode="daily", slot="fixed-repeat", manual=True)
        self.assertEqual(second["saved"], 0, second)
        self.assertEqual(list(second["rejected"]), [{"index": 0, "code": "overlaps_fixed_schedule"}])
        self.assertEqual([item["title"] for item in app.calendar.inventory(context)["items"]], ["固定值班"])

    async def test_daily_planning_saves_fixed_items_even_when_model_returns_empty(self):
        local_now = NOW.astimezone(ZONE)
        today_weekday = local_now.isoweekday()
        fixed_start = (local_now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        fixed_end = fixed_start + timedelta(minutes=90)
        if fixed_end.date() != local_now.date():
            fixed_start = datetime.combine(local_now.date(), time(20, 0), ZONE)
            fixed_end = datetime.combine(local_now.date(), time(21, 30), ZONE)

        weekly = {
            "schema": SCHEMA,
            "skip_holidays": False,
            "entries": [
                {
                    "weekday": today_weekday,
                    "start": fixed_start.strftime("%H:%M"),
                    "end": fixed_end.strftime("%H:%M"),
                    "title": "晚间值班",
                },
            ],
        }
        app, context, _ = await self._ready(weekly)
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        settings = app.role_state.settings(context)[0]
        mode, slot, _ = planner.opportunity(context, settings, self.clock.now())

        async def empty_model(_):
            return answered(json.dumps({"items": []}, ensure_ascii=False))

        self.model_behavior = empty_model
        result = await planner.run(context, instruction, mode=mode, slot=slot, automatic=True)
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(result["saved"], 1)
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual([item["title"] for item in accepted], ["晚间值班"])


if __name__ == "__main__":
    unittest.main()
