"""Focused regression tests for calendar wake alarms, sleep-aware planning, and proactive sync."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_inputs import capture
from companion_v2.agenda.planning_output import parse_output
from companion_v2.agenda.weekly_schedule import SCHEMA as WEEKLY_SCHEDULE_SCHEMA
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import encode, stamp
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive.service import role_state_for_prompt
from companion_v2.role_work.life import configuration as life_configuration
from companion_v2.role_work.life.configuration import LifeConfigurationOwner
from companion_v2.role_work.models import RoleActivityState as State
from tests.contact_schedule_support import ContactScheduleFixture
from tests.test_calendar_planning import NOW
from tests.test_role_life_runtime import LifeFixture
from tests.test_role_state import StateFixture, calendar_data, state_data


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _schedule_doc(start: datetime, *, frequency: Frequency = Frequency.ONCE, count: int | None = None):
    return json.loads(encode(Schedule(start, "Asia/Shanghai", frequency, count=count)))


class CalendarWakeAlarmAndOversleepTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def _enable_calendar(self, **changes):
        self.grant(self.important, self.task_context.scope, "calendar.read")
        self.grant(self.important, self.task_context.scope, "calendar.write")
        # Ensure calendar_enabled is True on role settings.
        from companion_v2.role_work.state.management import StateManagement
        state_mgr = StateManagement(self.app, self.task_context)
        st = state_mgr.status(self.core).unwrap()
        res = state_mgr.command(self.core, {
            "action": "configure",
            "operation_key": "enable-cal-for-alarm",
            "edit_token": st["edit_token"],
            "role_edit_token": st["role_edit_token"],
            "changes": {"calendar_enabled": True, **changes},
        })
        self.assertTrue(res.is_success, res)

    def _add_calendar_item(self, identifier: str, *, title: str, start: datetime, minutes: int = 60,
                           kind: str = "role_plan", frequency: Frequency = Frequency.ONCE,
                           planning: dict | None = None, accept: bool = False, operator=None):
        self.app.calendar.command(
            self.task_context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key="create-" + identifier,
            data=calendar_data(
                kind=kind,
                title=title,
                schedule=_schedule_doc(start, frequency=frequency),
                duration_minutes=minutes,
            ),
            planning=planning, operator=operator,
        )
        if accept and kind == "commitment":
            self.app.calendar.command(
                self.task_context,
                identifier=identifier,
                action="accept",
                expected_revision=1,
                operation_key="accept-" + identifier,
                operator=self.core,
            )

    async def test_calendar_wake_alarm_classification_and_start_sleep_cap_preserves_debt(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(sleep_enabled=True, sleep_minutes=480, sleep_timezone="Asia/Shanghai")

        bedtime = datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bedtime - self.clock.now())
        routine = self.manager.life

        # Non-alarm items must be ignored: natural wake, pre-sleep wash, free once plan, proposed commitment.
        self._add_calendar_item("natural-wake", title="睡到自然醒",
                                start=datetime(2026, 12, 7, 6, 30, tzinfo=SHANGHAI))
        self._add_calendar_item("pre-sleep", title="睡前洗漱",
                                start=datetime(2026, 12, 7, 2, 30, tzinfo=SHANGHAI))
        self._add_calendar_item("casual-read", title="随便翻翻闲书",
                                start=datetime(2026, 12, 7, 6, 40, tzinfo=SHANGHAI),
                                planning={"mode": "daily", "interruptibility": "free"})
        self._add_calendar_item("unconfirmed-date", title="早茶约定", kind="commitment",
                                start=datetime(2026, 12, 7, 6, 45, tzinfo=SHANGHAI), accept=False)
        self._add_calendar_item("generated-busy", title="早课后整理资料",
                                start=datetime(2026, 12, 7, 6, 50, tzinfo=SHANGHAI),
                                planning={"mode": "daily", "interruptibility": "busy"})
        self.assertIsNone(routine.calendar_wake_alarm(
            self.task_context, bedtime, bedtime + timedelta(minutes=480)))

        # Fixed morning class at 08:00 -> alarm at 07:15 (45m buffer).
        self._add_calendar_item("morning-class", title="专业课（两节连堂）",
                                start=datetime(2026, 12, 7, 8, 0, tzinfo=SHANGHAI), minutes=100,
                                planning={"mode": "daily", "fixed": True, "interruptibility": "busy"})
        alarm_for_class = routine.calendar_wake_alarm(
            self.task_context, bedtime, bedtime + timedelta(minutes=480))
        self.assertEqual(alarm_for_class, datetime(2026, 12, 7, 7, 15, tzinfo=SHANGHAI).astimezone(timezone.utc))

        # Explicit wake-up plan at 07:00 beats 07:15 class buffer -> earliest is 07:00.
        self._add_calendar_item("wake-plan", title="起床洗漱，吃早饭赶早八",
                                start=datetime(2026, 12, 7, 7, 0, tzinfo=SHANGHAI), minutes=50, operator=self.core)
        sleep = routine.start_sleep("daily-sleep-2026-12-07", 480, sleep_kind="night")
        expected_wake = datetime(2026, 12, 7, 7, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.assertEqual(sleep.work.due_at, expected_wake)
        self.assertEqual(sleep.sleep.base_need_minutes, 480)
        self.assertEqual(sleep.sleep.target_minutes, 390)
        self.assertTrue(routine.is_sleep_alarm_capped(sleep))
        self.assertFalse(routine.should_allow_oversleep(self.task_context, sleep, expected_wake))

        # Reaching 07:00 wakes immediately without oversleep extension AND records 90m real sleep debt.
        wake_refresh_calls = []
        with patch("companion_v2.role_work.life.body_clock.oversleep_extension", return_value=30), \
             patch.object(self.app.state_maintenance, "schedule_wake_refresh",
                          side_effect=lambda ctx, at=None: wake_refresh_calls.append((ctx.key, at)) or True,
                          create=True):
            self.advance(self.app, (expected_wake - self.clock.now()).total_seconds())
            await self.until(lambda: routine.activity(sleep.activity_id).state is State.COMPLETED and bool(wake_refresh_calls))
            await self.settle()
        completed = routine.activity(sleep.activity_id)
        self.assertEqual(completed.sleep.oversleep_minutes, 0)
        self.assertEqual(completed.sleep.base_need_minutes, 480)
        self.assertEqual(completed.sleep.slept_seconds, 390 * 60)
        profile = self.app.role_state.body_clock.profile(self.task_context, now=expected_wake, sleep_enabled=True)
        self.assertEqual(profile["sleep_debt_minutes"], 90)
        self.assertEqual(len(wake_refresh_calls), 1)

    async def test_sync_active_sleep_alarm_tightens_running_sleep_after_midnight_plan_and_keeps_slept_seconds(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(sleep_enabled=True, sleep_minutes=480, sleep_timezone="Asia/Shanghai")

        # Goes to bed at 23:30 before next day's daily plan exists -> natural wake 07:30.
        bedtime = datetime(2026, 12, 6, 23, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bedtime - self.clock.now())
        routine = self.manager.life
        sleep = routine.start_sleep("daily-sleep-2026-12-06", 480, sleep_kind="night")
        self.assertEqual(sleep.work.due_at, datetime(2026, 12, 7, 7, 30, tzinfo=SHANGHAI).astimezone(timezone.utc))
        self.assertFalse(routine.is_sleep_alarm_capped(sleep))

        # At 00:05, daily plan adds 07:00 起床 -> sync_active_sleep_alarm tightens due_at to 07:00.
        midnight_plan_at = datetime(2026, 12, 7, 0, 5, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(midnight_plan_at - self.clock.now())
        self._add_calendar_item("dawn-wake", title="起床洗漱",
                                start=datetime(2026, 12, 7, 7, 0, tzinfo=SHANGHAI), minutes=40, operator=self.core)

        tightened = routine.sync_active_sleep_alarm(self.task_context, midnight_plan_at)
        self.assertTrue(tightened)
        updated = routine.activity(sleep.activity_id)
        expected_wake = datetime(2026, 12, 7, 7, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.assertEqual(updated.work.due_at, expected_wake)
        self.assertEqual(updated.sleep.base_need_minutes, 480)
        # 35 minutes slept between 23:30 and 00:05 must be preserved!
        self.assertEqual(updated.sleep.slept_seconds, 35 * 60)
        self.assertTrue(routine.is_sleep_alarm_capped(updated))

        # Idempotent on subsequent sync call.
        self.assertFalse(routine.sync_active_sleep_alarm(self.task_context, midnight_plan_at + timedelta(minutes=1)))
        self.assertEqual(routine.activity(sleep.activity_id).revision, updated.revision)

        # Wake at 07:00 records full 450m slept (35m + 415m), zero minutes lost!
        self.clock.advance(expected_wake - self.clock.now())
        self.app.role_state.body_clock.finish_due(self.task_context, allow_oversleep=False)
        finished = routine.activity(sleep.activity_id)
        self.assertIs(finished.state, State.COMPLETED)
        self.assertEqual(finished.sleep.slept_seconds, 450 * 60)
        await self.settle()

    async def test_overnight_alarm_uses_configured_class_before_calendar_generation(self):
        await self.setup_life()
        weekly = {
            "schema": WEEKLY_SCHEDULE_SCHEMA,
            "skip_holidays": False,
            "entries": [{"weekday": 1, "start": "08:00", "end": "09:40", "title": "高等数学"}],
            "overrides": {"2026-12-14": {"action": "cancel"}},
        }
        await self._enable_calendar(planning_timezone="Asia/Shanghai",
                                    planning_weekly_schedule=json.dumps(weekly, ensure_ascii=False))
        await self.configure(sleep_enabled=True, sleep_minutes=540, sleep_timezone="Asia/Shanghai")
        bedtime = datetime(2026, 12, 6, 23, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bedtime - self.clock.now())
        context = self.task_context
        self.assertEqual(self.app.calendar.occurrences(
            context, start=bedtime, end=bedtime + timedelta(hours=10),
        )["items"], [])
        routine = self.manager.life
        sleep = routine.start_sleep("class-before-generation", 540, sleep_kind="night")
        self.assertEqual(sleep.work.due_at, datetime(2026, 12, 7, 7, 15, tzinfo=SHANGHAI))
        self.assertEqual(sleep.sleep.base_need_minutes, 540)
        late_bedtime = datetime(2026, 12, 7, 7, 30, tzinfo=SHANGHAI)
        self.assertEqual(routine.calendar_wake_alarm(
            context, late_bedtime, late_bedtime + timedelta(hours=9),
        ), datetime(2026, 12, 7, 8, 0, tzinfo=SHANGHAI))
        cancelled_bedtime = bedtime + timedelta(days=7)
        self.assertIsNone(routine.calendar_wake_alarm(
            context, cancelled_bedtime, cancelled_bedtime + timedelta(hours=9),
        ))

    async def test_should_allow_oversleep_blocks_within_45m_horizon_and_allows_relaxed_days(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(sleep_enabled=True, sleep_minutes=480, sleep_timezone="Asia/Shanghai")

        bedtime = datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bedtime - self.clock.now())
        routine = self.manager.life
        sleep = routine.start_sleep("daily-sleep-horizon", 480, sleep_kind="night")
        # Natural due is 08:30; relaxed day (no morning alarm) allows oversleep.
        self.assertTrue(routine.should_allow_oversleep(self.task_context, sleep, sleep.work.due_at))

        # Add a 10:00 commitment -> candidate = 09:15 = due_at + 45m -> inside [due_at, due_at + 45m]!
        self._add_calendar_item("morning-meet", title="约好去图书馆", kind="commitment",
                                start=datetime(2026, 12, 7, 10, 0, tzinfo=SHANGHAI), accept=True)
        self.assertFalse(routine.should_allow_oversleep(self.task_context, sleep, sleep.work.due_at))
        await self.settle()

    async def test_manual_wake_invokes_schedule_wake_refresh_defensively(self):
        await self.setup_life()
        routine = self.manager.life
        sleep = routine.start_sleep("manual-wake-refresh", 60, sleep_kind="manual")
        self.clock.advance(timedelta(minutes=20))
        calls = []
        with patch.object(self.app.state_maintenance, "schedule_wake_refresh",
                          side_effect=lambda ctx, at=None: calls.append((ctx.key, at)) or True,
                          create=True):
            routine.wake(sleep.activity_id, expected_revision=sleep.revision, operation_id="wake-now")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], self.task_context.key)
        await self.settle()


class PlannerSleepAwarenessAndSuppressionTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (planning_profile("primary", max_output_tokens=100),)
        self.registry = FieldRegistry(version="sleep-planning-tests", fields=configuration_fields(self.profiles))

    async def ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "这是原角色，喜欢阅读也愿意休息。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        return app, context, manager
    async def test_role_global_capture_injects_sleep_execution_and_structural_refine_signals_without_private_text(self):
        app, context, manager = await self.ready()
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        self.configure(manager, enabled=True, hunger_enabled=True, location_enabled=True)

        # Write role state with private free-text descriptions AND structural enums.
        app.role_state.write(
            context,
            data={
                **state_data(
                    hunger="刚和私密好友吃完番茄鸡蛋面",
                    location="私密秘密基地宿舍",
                    presence="短句私人地点",
                ),
                "hunger_level": "sated",
                "room_category": "bedroom",
                "outing_kind": "stay_in",
            },
            expected_revision=0,
            operation_key="seed-structural-state",
        )
        routine = app.life_runtime.bind(context, "原角色人格")
        sleep = routine.start_sleep("active-night-sleep", 480, sleep_kind="night")
        instruction = app.state_maintenance.bindings[context.key][1]

        # 1) role_global daily capture keeps role_state stripped (privacy!) and injects privacy-safe sleep_execution.
        daily_job = capture(app.calendar_planning, context, instruction, "daily", "role-global-sleep", role_global=True)
        self.assertNotIn("role_state", daily_job["material"])
        self.assertNotIn("state_signals", daily_job["material"])
        self.assertEqual(daily_job["sources"], ())
        sleep_exec = daily_job["material"]["sleep_execution"]
        self.assertEqual(sleep_exec["state"], "sleeping")
        self.assertEqual(sleep_exec["sleep_kind"], "night")
        self.assertEqual(sleep_exec["started_at"], stamp(sleep.started_at))
        self.assertEqual(sleep_exec["planned_wake_at"], stamp(sleep.work.due_at))
        self.assertIn("debt_minutes", sleep_exec)
        self.assertEqual(daily_job["active_sleep_window"], (sleep.started_at, sleep.work.due_at))
        self.assertNotIn("番茄鸡蛋面", json.dumps(daily_job["material"], ensure_ascii=False))
        self.assertNotIn("私密秘密基地", json.dumps(daily_job["material"], ensure_ascii=False))

        # 2) role_global refine capture adds ONLY structural state_signals (zero free text, zero sources).
        occ_start = self.clock.now() + timedelta(minutes=10)
        app.calendar.command(
            context, identifier="lunch-plan", action="create", expected_revision=0,
            operation_key="lunch-plan",
            data=calendar_data(title="午饭", schedule=_schedule_doc(occ_start), duration_minutes=35),
        )
        occ = app.calendar.occurrences(context, start=self.clock.now(), end=self.clock.now() + timedelta(hours=2))["items"][0]
        refine_job = capture(
            app.calendar_planning, context, instruction, "refine", "refine-slot",
            occurrence=occ, role_global=True,
        )
        self.assertEqual(refine_job["sources"], ())
        self.assertNotIn("role_state", refine_job["material"])
        signals = refine_job["material"]["state_signals"]
        self.assertEqual(set(signals.keys()), {"hunger_level", "room_category", "outing_kind", "updated_at"})
        self.assertEqual(signals["hunger_level"], "sated")
        self.assertEqual(signals["room_category"], "bedroom")
        self.assertEqual(signals["outing_kind"], "stay_in")
        serialized = json.dumps(refine_job["material"], ensure_ascii=False)
        self.assertNotIn("番茄鸡蛋面", serialized)
        self.assertNotIn("私密秘密基地", serialized)
        self.assertNotIn("短句私人地点", serialized)

    async def test_auto_refine_skips_active_sleep_non_alarm_and_recent_sated_meal(self):
        app, context, manager = await self.ready()
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        self.configure(manager, enabled=True, hunger_enabled=True, planning_refine_minutes=15)

        # Active sleep 02:11 -> 10:11; now is 09:13.
        sleep_start = datetime(2026, 12, 5, 2, 11, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(sleep_start - self.clock.now())
        routine = app.life_runtime.bind(context, "原角色人格")
        sleep = routine.start_sleep("late-night-sleep", 480, sleep_kind="night")
        check_at = datetime(2026, 12, 5, 9, 13, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(check_at - self.clock.now())

        # Non-alarm "睡到自然醒" at 09:15 must NOT auto-refine during active sleep.
        app.calendar.command(
            context, identifier="natural-sleep-in", action="create", expected_revision=0,
            operation_key="natural-sleep-in",
            data=calendar_data(
                title="睡到自然醒", detail="周末休息",
                schedule=_schedule_doc(datetime(2026, 12, 5, 9, 15, tzinfo=SHANGHAI)),
                duration_minutes=35,
            ),
        )
        occ_nat = app.calendar.occurrences(context, start=check_at, end=check_at + timedelta(minutes=15))["items"][0]
        series_nat = app.calendar.read(context, "natural-sleep-in")
        self.assertFalse(app.calendar_planning._should_auto_refine(context, occ_nat, series_nat, check_at))

        # Alarm-eligible fixed class at 09:20 IS allowed to refine.
        app.calendar.command(
            context, identifier="fixed-class", action="create", expected_revision=0,
            operation_key="fixed-class",
            data=calendar_data(
                title="专业课", detail="教室上课",
                schedule=_schedule_doc(datetime(2026, 12, 5, 9, 20, tzinfo=SHANGHAI)),
                duration_minutes=90,
            ),
            planning={"mode": "daily", "fixed": True, "interruptibility": "busy"},
        )
        occ_cls = [i for i in app.calendar.occurrences(context, start=check_at, end=check_at + timedelta(minutes=15))["items"]
                   if i["id"] == "fixed-class"][0]
        series_cls = app.calendar.read(context, "fixed-class")
        self.assertTrue(app.calendar_planning._should_auto_refine(context, occ_cls, series_cls, check_at))

        # Wake up, record sated state at 11:29, then check 11:40 lunch refine at 11:38 -> MUST skip!
        wake_at = datetime(2026, 12, 5, 10, 15, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(wake_at - self.clock.now())
        routine.wake(sleep.activity_id, expected_revision=sleep.revision, operation_id="wake-before-noon")

        sated_at = datetime(2026, 12, 5, 11, 29, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(sated_at - self.clock.now())
        app.role_state.write(
            context,
            data={**state_data(hunger="刚吃完午饭"), "hunger_level": "sated"},
            expected_revision=0,
            operation_key="sated-after-lunch",
        )
        lunch_check_at = datetime(2026, 12, 5, 11, 38, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(lunch_check_at - self.clock.now())
        app.calendar.command(
            context, identifier="canteen-lunch", action="create", expected_revision=0,
            operation_key="canteen-lunch",
            data=calendar_data(
                title="去食堂吃午饭", detail="打饭",
                schedule=_schedule_doc(datetime(2026, 12, 5, 11, 40, tzinfo=SHANGHAI)),
                duration_minutes=35, presence="用餐中",
            ),
        )
        occ_lunch = app.calendar.occurrences(context, start=lunch_check_at, end=lunch_check_at + timedelta(minutes=15))["items"][0]
        series_lunch = app.calendar.read(context, "canteen-lunch")
        self.assertFalse(app.calendar_planning._should_auto_refine(context, occ_lunch, series_lunch, lunch_check_at))

        # After 95 minutes (stale sated snapshot), meal refine is allowed again.
        stale_at = sated_at + timedelta(minutes=95)
        self.assertTrue(app.calendar_planning._should_auto_refine(context, occ_lunch, series_lunch, stale_at))
        await app.close()

    def test_parse_output_keeps_fixed_classes_and_discards_generated_sleep_overlaps(self):
        sleep_start = datetime(2026, 12, 5, 2, 11, tzinfo=SHANGHAI)
        sleep_end = datetime(2026, 12, 5, 10, 11, tzinfo=SHANGHAI)
        day_start = datetime(2026, 12, 5, 2, 30, tzinfo=SHANGHAI)
        day_end = datetime(2026, 12, 6, 0, 0, tzinfo=SHANGHAI)
        job = {
            "mode": "daily",
            "at": day_start,
            "end": day_end,
            "slot": "daily:Asia/Shanghai:2026-12-05",
            "settings": {"planning_max_items": 12, "planning_timezone": "Asia/Shanghai"},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": [],
            "active_sleep_window": (sleep_start, sleep_end),
        }
        fixed_start = datetime(2026, 12, 5, 8, 0, tzinfo=SHANGHAI)
        job["fixed_weekly_windows"] = ((fixed_start, fixed_start + timedelta(minutes=90)),)
        job["fixed_weekly_items"] = ((calendar_data(
            title="固定专业课", schedule=_schedule_doc(fixed_start), duration_minutes=90,
        ), {"source": "weekly_schedule", "fixed": True}),)
        payload = json.dumps({"items": [
            {"title": "睡到自然醒", "start": datetime(2026, 12, 5, 9, 15, tzinfo=SHANGHAI).isoformat(), "minutes": 35, "detail": "自然醒"},
            {"title": "起床洗漱", "start": datetime(2026, 12, 5, 7, 0, tzinfo=SHANGHAI).isoformat(), "minutes": 30, "detail": "早起"},
            {"title": "专业课", "start": datetime(2026, 12, 5, 8, 0, tzinfo=SHANGHAI).isoformat(), "minutes": 90, "detail": "早八", "interruptibility": "busy"},
            {"title": "醒后喝温水", "start": datetime(2026, 12, 5, 10, 5, tzinfo=SHANGHAI).isoformat(), "minutes": 15, "detail": "临近醒来"},
            {"title": "下午看展览", "start": datetime(2026, 12, 5, 14, 0, tzinfo=SHANGHAI).isoformat(), "minutes": 60, "detail": "逛逛"},
        ]}, ensure_ascii=False)
        accepted, rejected = parse_output(payload, job)
        self.assertEqual([item[0]["title"] for item in accepted], ["固定专业课", "醒后喝温水", "下午看展览"])
        self.assertEqual(rejected, tuple({"index": index, "code": "overlaps_active_sleep"} for index in range(3)))

        # Filtering the only generated item should still return a valid empty plan.
        job.pop("fixed_weekly_windows")
        job.pop("fixed_weekly_items")
        only_overlap = json.dumps({"items": [
            {"title": "睡到自然醒", "start": datetime(2026, 12, 5, 9, 15, tzinfo=SHANGHAI).isoformat(), "minutes": 35},
        ]}, ensure_ascii=False)
        accepted_empty, rejected_only = parse_output(only_overlap, job)
        self.assertEqual(accepted_empty, [])
        self.assertEqual(rejected_only, ({"index": 0, "code": "overlaps_active_sleep"},))


class ProactiveSleepHoldAndStateFreshnessTests(ContactScheduleFixture, unittest.IsolatedAsyncioTestCase):
    async def test_sleep_hold_blocks_role_plan_finished_during_active_sleep_but_keeps_commitment_exempt(self):
        host, _ = await self.scheduled()
        app = host.application
        context = self.contact_context()
        owner = LifeConfigurationOwner(app.runtime)
        target = life_configuration.target_for(context)
        fields = life_configuration.configuration_fields()
        snapshot = owner.read(target, fields)
        owner.write(target, fields, changes={
            life_configuration.GROUP + ".enable_rest_reply_simulation": True,
            life_configuration.GROUP + ".rest_reply_active_windows": "00:00-23:59",
        }, reset=(), expected_revision=snapshot.revision, observed_at=self.clock.now())
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        routine = app.life_runtime.bind(context, "原角色人格提示")
        sleep = routine.start_sleep("proactive-hold-sleep", 45)
        now = self.clock.now()
        wake_at = now + timedelta(minutes=45)

        # role_plan_finished MUST be held while ACTIVE sleep is running.
        plan_finished_origin = {
            "calendar_event": {"id": "p1", "phase": "role_plan_finished", "purpose": "life"},
        }
        self.assertEqual(app.contact_schedule._sleep_hold(context, plan_finished_origin, now), wake_at)
        # Commitment reminders & post_commitment remain exempt!
        self.assertIsNone(app.contact_schedule._sleep_hold(
            context, {"calendar_event": {"kind": "commitment"}}, now))
        self.assertIsNone(app.contact_schedule._sleep_hold(
            context, {"calendar_event": {"id": "c1", "phase": "post_commitment", "purpose": "followup"}}, now))

        # Once active sleep finishes (even if rest_reply_active_windows is 00:00-23:59), role_plan_finished is released!
        self.clock.advance(timedelta(minutes=50))
        routine.wake(sleep.activity_id, expected_revision=sleep.revision, operation_id="wake-for-plan")
        self.assertIsNone(app.contact_schedule._sleep_hold(context, plan_finished_origin, self.clock.now()))

    async def test_proactive_role_state_summary_includes_updated_at_and_age_minutes(self):
        app = await self.enabled()
        context = self.contact_context()
        self.grant(context.actor, context.scope, "role.state.read")
        self.grant(context.actor, context.scope, "role.state.maintain")
        from companion_v2.role_work.state.management import StateManagement
        state_mgr = StateManagement(app, context)
        st = state_mgr.status(self.core).unwrap()
        res = state_mgr.command(self.core, {
            "action": "configure",
            "operation_key": "enable-state-for-proactive-freshness",
            "edit_token": st["edit_token"],
            "role_edit_token": st["role_edit_token"],
            "changes": {"enabled": True, "hunger_enabled": True, "location_enabled": True, "busy_enabled": True},
        })
        self.assertTrue(res.is_success, res)
        write_at = self.clock.now()
        app.role_state.write(
            context,
            data=state_data(location="宿舍", busy="准备看书", hunger="刚吃完午饭"),
            expected_revision=0,
            operation_key="proactive-freshness-state",
        )
        later = write_at + timedelta(minutes=34)
        self.clock.advance(timedelta(minutes=34))
        summary = app.proactive._role_state_summary(context, later)
        self.assertIsNotNone(summary)
        self.assertEqual(summary["updated_at"], stamp(write_at))
        self.assertEqual(summary["age_minutes"], 34)
        # Must survive role_state_for_prompt projection!
        projected = role_state_for_prompt(summary, "life", injection_mode="full", intensity=60)
        self.assertEqual(projected["updated_at"], stamp(write_at))
        self.assertEqual(projected["age_minutes"], 34)


if __name__ == "__main__":
    unittest.main()
