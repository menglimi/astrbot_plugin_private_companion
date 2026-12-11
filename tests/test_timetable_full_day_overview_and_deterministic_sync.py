"""Regression and integration tests for orchestrated full-day overview and 0-token weekly timetable sync."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_extra_slimmer import window_role_state_schedule
from astrbot_host.core_reply_perception import (
    _PRIVATE_STATIC_CONTRACT,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from companion_v2.agenda.calendar_prompt import (
    MAX_TODAY_REMAINING,
    ORCHESTRATED_SCHEDULE_RULES,
    continuous_schedule_projection,
    orchestrated_schedule_instruction,
)
from companion_v2.agenda.models import Frequency, Schedule
from companion_v2.agenda.planning import CalendarPlanning, planning_profile
from companion_v2.agenda.planning_inputs import capture as capture_planning
from companion_v2.agenda.weekly_schedule import SCHEMA as WEEKLY_SCHEMA
from companion_v2.agenda.weekly_sync import sync_daily_weekly_schedule
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import TaskError, encode
from companion_v2.foundation.refs import ScopeKind
from companion_v2.host.tick_offload import advance_calendar_planning_async
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_role_state import StateFixture, calendar_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")
NEW_YORK = ZoneInfo("America/New_York")


def _schedule_doc(
    start: datetime,
    *,
    tz: str = "Asia/Shanghai",
    frequency: Frequency = Frequency.ONCE,
    count: int | None = None,
) -> dict:
    return json.loads(encode(Schedule(start, tz, frequency, count=count)))


def _advance_to(clock, target: datetime) -> None:
    target_utc = target.astimezone(timezone.utc)
    delta = target_utc - clock.now()
    if delta < timedelta(0):
        raise AssertionError(f"cannot move clock backwards: {clock.now()} -> {target_utc}")
    if delta:
        clock.advance(delta)


class OrchestratedFullDayOverviewTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_morning_9am_sees_afternoon_2pm_class_and_evening_rehearsal_in_today_remaining(self):
        _, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=True,
            calendar_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
        )
        # 2026-09-21 09:00 Asia/Shanghai (focus window = [07:00, 13:00], local day end = 2026-09-22 00:00)
        at_9am = datetime(2026, 9, 21, 9, 0, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_9am)

        morning_start = datetime(2026, 9, 21, 8, 0, tzinfo=SHANGHAI)
        afternoon_start = datetime(2026, 9, 21, 14, 0, tzinfo=SHANGHAI)
        evening_start = datetime(2026, 9, 21, 19, 0, tzinfo=SHANGHAI)
        tomorrow_start = datetime(2026, 9, 22, 8, 0, tzinfo=SHANGHAI)

        for ident, title, start, mins, detail, kind in (
            ("cls-morning", "高等数学", morning_start, 100, "地点：教三-204；微积分例题", "role_plan"),
            ("cls-afternoon", "大学物理实验", afternoon_start, 100, "地点：实验楼B301；光学干涉", "role_plan"),
            ("cls-evening", "社团排练", evening_start, 120, "礼堂合排新曲目", "role_plan"),
            ("cls-tomorrow", "线性代数（明天）", tomorrow_start, 100, "明天的课不应出现在今日简表", "role_plan"),
            ("user-report-pm", "用户下午开会", datetime(2026, 9, 21, 15, 0, tzinfo=SHANGHAI), 60, "用户自述", "user_report"),
        ):
            app.calendar.command(
                context,
                identifier=ident,
                action="create",
                expected_revision=0,
                operation_key=f"op-{ident}",
                data=calendar_data(
                    kind=kind,
                    title=title,
                    detail=detail,
                    schedule=_schedule_doc(start),
                    duration_minutes=mins,
                ),
            )

        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_9am.astimezone(timezone.utc))
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["schedule_simulation_mode"], "orchestrated")
        # Focus window keeps morning class with full detail and excludes > +4h classes.
        self.assertEqual([item["title"] for item in snapshot["calendar"]["items"]], ["高等数学"])
        self.assertEqual(
            [item["title"] for item in snapshot["calendar_remaining"]],
            ["大学物理实验", "社团排练"],
        )
        self.assertEqual(snapshot["schedule_timezone"], "Asia/Shanghai")

        materials = consumer.contributions(snapshot, context, at_9am.astimezone(timezone.utc))
        schedule_mats = [json.loads(m.payload) for m in materials if m.purpose == "role_schedule"]
        self.assertEqual(len(schedule_mats), 1)
        projected_cal = schedule_mats[0]["calendar"]
        self.assertEqual(len(projected_cal["items"]), 1)
        self.assertEqual(projected_cal["items"][0]["title"], "高等数学")
        self.assertIn("教三-204", projected_cal["items"][0]["detail"])
        self.assertEqual(
            projected_cal["today_remaining"],
            ["14:00-15:40 大学物理实验", "19:00-21:00 社团排练"],
        )
        # Compact token budget: ~25-40 chars total for two remaining entries.
        self.assertLess(len("；".join(projected_cal["today_remaining"])), 60)

        # Extra slimmer preserves today_remaining untouched.
        windowed = window_role_state_schedule(schedule_mats[0], now=at_9am.astimezone(timezone.utc))
        self.assertEqual(windowed["calendar"]["today_remaining"], projected_cal["today_remaining"])

        # Direct instruction rendering includes the compact remaining glance.
        rendered = orchestrated_schedule_instruction(projected_cal, include_items=True)
        self.assertIn("今日剩余日程简表：14:00-15:40 大学物理实验；19:00-21:00 社团排练", rendered)
        self.assertNotIn("线性代数（明天）", rendered)
        self.assertNotIn("用户下午开会", rendered)

        # Noon check (12:00): afternoon 14:00 moves into focus window [10:00, 16:00], evening 19:00 stays in today_remaining.
        at_noon = datetime(2026, 9, 21, 12, 0, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_noon)
        noon_snap = consumer.capture(context, at_noon.astimezone(timezone.utc))
        noon_mats = consumer.contributions(noon_snap, context, at_noon.astimezone(timezone.utc))
        noon_cal = [json.loads(m.payload) for m in noon_mats if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual([item["title"] for item in noon_cal["items"]], ["大学物理实验"])
        self.assertEqual(noon_cal["today_remaining"], ["19:00-21:00 社团排练"])

    async def test_empty_focus_window_still_exposes_afternoon_class_even_with_state_disabled(self):
        _, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=False,
            calendar_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
        )
        at_9am = datetime(2026, 9, 21, 9, 0, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_9am)
        app.calendar.command(
            context,
            identifier="pm-only-class",
            action="create",
            expected_revision=0,
            operation_key="op-pm-only",
            data=calendar_data(
                title="专业选修课",
                detail="下午两点阶梯教室",
                schedule=_schedule_doc(datetime(2026, 9, 21, 14, 0, tzinfo=SHANGHAI)),
                duration_minutes=100,
            ),
        )

        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_9am.astimezone(timezone.utc))
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot["projection_version"], 4)
        self.assertEqual(snapshot["calendar"]["items"], [])
        self.assertEqual([item["title"] for item in snapshot["calendar_remaining"]], ["专业选修课"])

        materials = consumer.contributions(snapshot, context, at_9am.astimezone(timezone.utc))
        self.assertEqual(len(materials), 1)
        self.assertEqual(materials[0].purpose, "role_schedule")
        decoded = json.loads(materials[0].payload)
        self.assertEqual(decoded["calendar"]["items"], [])
        self.assertEqual(decoded["calendar"]["today_remaining"], ["14:00-15:40 专业选修课"])

    async def test_today_remaining_caps_at_8_items_sets_partial_and_enforces_source_revocation(self):
        _, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=True,
            calendar_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
        )
        at_9am = datetime(2026, 9, 21, 9, 0, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_9am)

        first_source = self.source(app, context, "remaining-src-0")
        for idx in range(10):
            start = datetime(2026, 9, 21, 13 + idx, 0, tzinfo=SHANGHAI)
            sources = (first_source,) if idx == 0 else ()
            app.calendar.command(
                context,
                identifier=f"pm-slot-{idx}",
                action="create",
                expected_revision=0,
                operation_key=f"op-pm-{idx}",
                data=calendar_data(
                    title=f"下午事项{idx}",
                    schedule=_schedule_doc(start),
                    duration_minutes=45,
                ),
                sources=sources,
            )

        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_9am.astimezone(timezone.utc))
        self.assertEqual(len(snapshot["calendar_remaining"]), MAX_TODAY_REMAINING)
        self.assertTrue(snapshot["calendar"]["partial"])
        mats = consumer.contributions(snapshot, context, at_9am.astimezone(timezone.utc))
        cal = [json.loads(m.payload) for m in mats if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual(len(cal["today_remaining"]), MAX_TODAY_REMAINING)
        self.assertTrue(cal["partial"])
        self.assertEqual(cal["today_remaining"][0], "13:00-13:45 下午事项0")

        # Revoking a source referenced by a today_remaining plan invalidates the sealed snapshot.
        self.revoke_source(app, first_source)
        with self.assertRaises(TaskError):
            consumer.contributions(snapshot, context, at_9am.astimezone(timezone.utc))

    async def test_local_timezone_cutoff_backward_compat_and_kv_prefix_stability(self):
        _, app, context, manager = self.setup_state()
        self.configure(
            manager,
            enabled=True,
            calendar_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="America/New_York",
        )
        # 2026-09-21 09:00 EDT = 13:00 UTC. A 21:00 EDT event is 01:00 UTC next UTC day,
        # but STILL belongs to 2026-09-21 in America/New_York!
        at_ny_9am = datetime(2026, 9, 21, 9, 0, tzinfo=NEW_YORK)
        _advance_to(self.clock, at_ny_9am)
        app.calendar.command(
            context,
            identifier="ny-evening-class",
            action="create",
            expected_revision=0,
            operation_key="op-ny-evening",
            data=calendar_data(
                title="晚间讨论课",
                schedule=_schedule_doc(datetime(2026, 9, 21, 21, 0, tzinfo=NEW_YORK), tz="America/New_York"),
                duration_minutes=90,
            ),
        )
        app.calendar.command(
            context,
            identifier="ny-next-day-class",
            action="create",
            expected_revision=0,
            operation_key="op-ny-next",
            data=calendar_data(
                title="次日早课",
                schedule=_schedule_doc(datetime(2026, 9, 22, 8, 0, tzinfo=NEW_YORK), tz="America/New_York"),
                duration_minutes=60,
            ),
        )

        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_ny_9am.astimezone(timezone.utc))
        mats = consumer.contributions(snapshot, context, at_ny_9am.astimezone(timezone.utc))
        cal = [json.loads(m.payload) for m in mats if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual(cal["today_remaining"], ["21:00-22:30 晚间讨论课"])

        # Empty remaining keeps exact legacy projection schema (no extraneous keys).
        self.assertEqual(
            continuous_schedule_projection({"items": [], "partial": False}),
            {"items": [], "partial": False},
        )

        # Historical replay stays byte-identical even if planning_timezone changes later.
        self.configure(manager, planning_timezone="Asia/Shanghai")
        replayed = consumer.contributions(
            snapshot, context, at_ny_9am.astimezone(timezone.utc), historical=True,
        )
        replayed_cal = [json.loads(m.payload) for m in replayed if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual(replayed_cal["today_remaining"], ["21:00-22:30 晚间讨论课"])

        # After 20:00 local time (at + 4h >= local day end), no remaining-day bucket is added.
        self.configure(manager, planning_timezone="America/New_York")
        at_ny_2100 = datetime(2026, 9, 21, 21, 0, tzinfo=NEW_YORK)
        _advance_to(self.clock, at_ny_2100)
        late_snap = consumer.capture(context, at_ny_2100.astimezone(timezone.utc))
        self.assertNotIn("calendar_remaining", late_snap)
        self.assertNotIn("schedule_timezone", late_snap)

        # Static prefix contract remains byte-identical across turns and hoists ORCHESTRATED_SCHEDULE_RULES.
        self.assertIn(ORCHESTRATED_SCHEDULE_RULES, _PRIVATE_STATIC_CONTRACT)
        system_prompts = []
        for turn in (1, 2):
            prepared = {
                "context": NS(scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="u1", session_id="s1"), key="k1"),
                "turn_id": f"t-{turn}",
                "native_input": NS(text=f"今天下午有课吗 {turn}"),
                "prompt_instruction": "",
                "prompt_context_instruction": "",
                "prompt_context_blocks": ({
                    "title": "角色当前状态",
                    "instruction": ORCHESTRATED_SCHEDULE_RULES,
                    "materials": [{"kind": "role_schedule", "content": cal}],
                },),
                "perception_instructions": (),
            }
            state = {"prepared": prepared}
            event = NS(get_extra=lambda key, s=state: s if key == CORE_REPLY_CONTEXT_EXTRA else None)
            req = NS(prompt=f"问 {turn}", system_prompt="角色设定", extra_user_content_parts=[], contexts=[])
            inject_core_reply_perception_policy(event, req)
            await inject_core_reply_perception_context(event, req, application=NS(messages=None))
            system_prompts.append(req.system_prompt)
        self.assertEqual(system_prompts[0], system_prompts[1])


class DeterministicWeeklyScheduleSyncTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def _student_timetable(self, *, weekday: int = 1, entries=None, overrides=None) -> dict:
        if entries is None:
            entries = [
                {
                    "weekday": weekday,
                    "start": "06:00",
                    "end": "07:00",
                    "title": "晨跑（已结束）",
                    "interruptibility": "free",
                },
                {
                    "weekday": weekday,
                    "start": "08:00",
                    "end": "09:40",
                    "title": "高等数学",
                    "location": "教三-204",
                    "presence": "在上高数",
                    "interruptibility": "busy",
                },
                {
                    "weekday": weekday,
                    "start": "14:00",
                    "end": "15:40",
                    "title": "大学物理实验",
                    "location": "实验楼B301",
                    "presence": "做实验",
                    "interruptibility": "busy",
                },
            ]
        return {
            "schema": WEEKLY_SCHEMA,
            "skip_holidays": False,
            "entries": entries,
            "overrides": overrides or {},
        }

    async def test_zero_token_sync_works_without_llm_profile_and_with_planning_disabled(self):
        # Deliberately do NOT register planning_profile ("calendar.plan" is absent!).
        host, app, context, manager = self.setup_state()
        at_830 = datetime(2026, 9, 21, 8, 30, tzinfo=SHANGHAI)  # Monday 08:30 (高等数学 is IN PROGRESS!)
        _advance_to(self.clock, at_830)
        self.assertNotIn("calendar.plan", app.gateway.router.profiles)

        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")

        # Save weekly schedule while planning_enabled=False and host is running -> immediate 0-token sync!
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=False,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )

        self.assertEqual(len(self.called), 0, "deterministic weekly sync must use 0 LLM calls")
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        titles = sorted(item["title"] for item in accepted)
        # Ended 06:00-07:00 skipped; in-progress 08:00-09:40 AND afternoon 14:00-15:40 BOTH persisted!
        self.assertEqual(titles, ["大学物理实验", "高等数学"])
        by_title = {item["title"]: item for item in accepted}
        self.assertTrue(by_title["高等数学"]["planning"]["fixed"])
        self.assertEqual(by_title["高等数学"]["planning"]["source"], "weekly_schedule")
        self.assertEqual(by_title["高等数学"]["presence"], "在上高数")
        self.assertIn("教三-204", by_title["高等数学"]["detail"])

        # And at 08:30 orchestrated chat sees 高等数学 in focus window AND 大学物理实验 in today_remaining!
        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_830.astimezone(timezone.utc))
        mats = consumer.contributions(snapshot, context, at_830.astimezone(timezone.utc))
        cal = [json.loads(m.payload) for m in mats if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual([item["title"] for item in cal["items"]], ["高等数学"])
        self.assertEqual(cal["today_remaining"], ["14:00-15:40 大学物理实验"])

        # Even if planner.run(mode="daily") is called directly with calendar.plan unregistered,
        # deterministic sync still succeeds cleanly on a fresh day before raising model_task_unregistered.
        next_mon_830 = datetime(2026, 9, 28, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, next_mon_830)
        with self.assertRaises(TaskError) as missing_profile:
            await app.calendar_planning.run(
                context, "大学生人设", mode="daily", slot="unregistered-day", manual=True,
            )
        self.assertEqual(missing_profile.exception.code, "model_task_unregistered")
        next_mon_occs = app.calendar.occurrences(
            context,
            start=datetime(2026, 9, 28, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
            end=datetime(2026, 9, 29, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
        )["items"]
        self.assertEqual(sorted(item["title"] for item in next_mon_occs), ["大学物理实验", "高等数学"])

        # When calendar_enabled=False, sync is a clean no-op.
        self.configure(manager, calendar_enabled=False)
        self.assertEqual(sync_daily_weekly_schedule(app, context)["state"], "calendar_disabled")

    async def test_continuous_mode_syncs_via_advance_and_offload_and_populates_24h_context_and_alarm(self):
        # No planning_profile registered, continuous mode, planning_enabled=False.
        host, app, context, manager = self.setup_state()
        at_830 = datetime(2026, 9, 21, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_830)
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=False,
            schedule_simulation_mode="continuous",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")

        # Background offloaded tick runs deterministic weekly sync even in continuous mode without LLM!
        await advance_calendar_planning_async(app.calendar_planning)
        self.assertEqual(len(self.called), 0)
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(sorted(item["title"] for item in accepted), ["大学物理实验", "高等数学"])

        # Continuous mode 24h foreground context exposes both classes directly.
        consumer = app.messages.role_state_context
        snapshot = consumer.capture(context, at_830.astimezone(timezone.utc))
        self.assertEqual(snapshot["schedule_simulation_mode"], "continuous")
        mats = consumer.contributions(snapshot, context, at_830.astimezone(timezone.utc))
        cal = [json.loads(m.payload) for m in mats if m.purpose == "role_schedule"][0]["calendar"]
        self.assertEqual([item["title"] for item in cal["items"]], ["高等数学", "大学物理实验"])

        # Sleep wake alarm also honors configured weekly schedule in continuous mode.
        # Earliest Monday item is 06:00 -> 45-minute pre-class wake buffer yields 05:15.
        routine = app.life_runtime.bind(context, "大学生人设")
        next_sunday_night = datetime(2026, 9, 27, 23, 30, tzinfo=SHANGHAI)
        alarm = routine.calendar_wake_alarm(
            context, next_sunday_night, next_sunday_night + timedelta(hours=10),
        )
        self.assertEqual(alarm, datetime(2026, 9, 28, 5, 15, tzinfo=SHANGHAI))

    async def test_llm_timeout_and_429_deferral_still_persist_fixed_weekly_schedule(self):
        self.profiles += (
            planning_profile("primary", max_output_tokens=200),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="timetable-llm-fail", fields=configuration_fields(self.profiles))
        host, app, context, manager = self.setup_state()
        at_830 = datetime(2026, 9, 21, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_830)
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")
        instruction = app.state_maintenance.bindings[context.key][1]

        # 1. LLM times out during planner.run(..., mode="daily") -> fixed timetable still lands!
        async def timed_out(_):
            raise TaskError("provider_wait_timed_out", "upstream timeout")

        self.model_behavior = timed_out
        report = await app.calendar_planning.run(
            context, instruction, mode="daily", slot="timeout-day", automatic=True,
        )
        self.assertNotEqual(report["state"], "succeeded")
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(sorted(item["title"] for item in accepted), ["大学物理实验", "高等数学"])

        # 2. Next week under active LLM ConfigErrorBackoff + background 429 deferral ->
        #    advance() STILL syncs that day's fixed classes with 0 LLM calls!
        next_monday_830 = datetime(2026, 9, 28, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, next_monday_830)
        role_key = app.calendar.records.role_key(context)
        bindings = app.calendar_planning._role_bindings()[role_key]
        app.calendar_planning._record_config_backoff(
            role_key, bindings, next_monday_830.astimezone(timezone.utc), "model_provider_unavailable",
        )
        calls_before = len(self.called)
        with patch.object(
            app.gateway.ledger,
            "background_deferral",
            return_value={"state": "deferred", "code": "rate_limited_429"},
        ):
            app.calendar_planning.advance()
        self.assertEqual(len(self.called), calls_before)
        next_week_occs = app.calendar.occurrences(
            context,
            start=datetime(2026, 9, 28, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
            end=datetime(2026, 9, 29, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
        )["items"]
        self.assertEqual(sorted(item["title"] for item in next_week_occs), ["大学物理实验", "高等数学"])

    async def test_in_progress_class_is_included_in_capture_and_daily_refresh(self):
        self.profiles += (
            planning_profile("primary", max_output_tokens=200),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="timetable-in-progress", fields=configuration_fields(self.profiles))
        host, app, context, manager = self.setup_state()
        at_830 = datetime(2026, 9, 21, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_830)
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=True,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")
        instruction = app.state_maintenance.bindings[context.key][1]

        # Seed an old unstarted AI daily plan so refresh_plans is non-empty!
        app.calendar.command(
            context,
            identifier="old-ai-plan",
            action="create",
            expected_revision=0,
            operation_key="op-old-ai",
            data=calendar_data(
                title="旧的自动空闲安排",
                schedule=_schedule_doc(datetime(2026, 9, 21, 16, 30, tzinfo=SHANGHAI)),
                duration_minutes=45,
            ),
            planning={"mode": "daily", "slot": "old-slot"},
        )

        job = capture_planning(
            app.calendar_planning, context, instruction, "daily", "in-progress-slot", manual=True, refresh=True,
        )
        fixed_titles = [event["title"] for event, _ in job["fixed_weekly_items"]]
        self.assertEqual(fixed_titles, ["高等数学", "大学物理实验"])

        async def empty_model(_):
            return answered('{"items":[]}')

        self.model_behavior = empty_model
        res = await app.calendar_planning.run(
            context, instruction, mode="daily", slot="in-progress-run", manual=True, refresh=True,
        )
        self.assertEqual(res["state"], "succeeded", res)
        self.assertEqual(res["saved"], 2)
        self.assertEqual(res["replaced"], 1)
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(sorted(item["title"] for item in accepted), ["大学物理实验", "高等数学"])

        # Subsequent pending_daily_plans refresh skips fixed weekly items (no pointless churn!).
        pending = app.calendar.records.pending_daily_plans(
            context,
            start=at_830.astimezone(timezone.utc),
            end=datetime(2026, 9, 22, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
        )
        self.assertEqual(pending, ())

    async def test_idempotency_preexisting_manual_plan_and_human_edit_protection(self):
        host, app, context, manager = self.setup_state()
        at_730 = datetime(2026, 9, 28, 7, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_730)

        entries = [
            {"weekday": 1, "start": "08:00", "end": "09:40", "title": "高等数学", "location": "A201"},
            {"weekday": 1, "start": "10:00", "end": "11:40", "title": "英语精读", "location": "B105"},
            {"weekday": 1, "start": "14:00", "end": "15:40", "title": "数据结构", "location": "C302"},
            {"weekday": 1, "start": "16:00", "end": "17:30", "title": "手工已建课", "location": "D401"},
        ]
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=False,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(entries=entries), ensure_ascii=False),
        )
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")

        # Pre-existing manual weekly recurring plan matching 手工已建课 must not be duplicated.
        app.calendar.command(
            context,
            identifier="manual-weekly-course",
            action="create",
            expected_revision=0,
            operation_key="op-manual-weekly",
            data=calendar_data(
                title="手工已建课",
                detail="自己建的每周课",
                schedule=_schedule_doc(datetime(2026, 9, 28, 16, 0, tzinfo=SHANGHAI), frequency=Frequency.WEEKLY),
                duration_minutes=90,
            ),
            operator=self.core,
        )

        # First sync creates the 3 missing fixed classes, skips 手工已建课.
        first = sync_daily_weekly_schedule(app, context)
        self.assertEqual(first["state"], "synced")
        self.assertEqual(first["saved"], 3)
        self.assertEqual(first["skipped"], 1)

        # Second sync + fresh CalendarPlanning instance are strictly idempotent (0 writes!).
        second = sync_daily_weekly_schedule(app, context)
        self.assertEqual(second["state"], "up_to_date")
        self.assertEqual(second["saved"], 0)
        self.assertEqual(second["skipped"], 4)
        restarted = CalendarPlanning(self.runtime)
        restarted.attach(app)
        third = restarted.sync_weekly_schedule(context)
        self.assertEqual(third["saved"], 0)
        await restarted.close()

        # Now human edits 高等数学 (revise), moves 英语精读 (exception), and cancels 数据结构 (cancel).
        by_title = {item["title"]: item for item in app.calendar.inventory(context)["items"]}
        status = manager.status(self.core).unwrap()
        tokens = {item["id"]: item["view_token"] for item in status["calendar"]["items"]}

        # 1. Human revise on 高等数学
        math_item = by_title["高等数学"]
        manager.command(self.core, {
            "action": "calendar.revise",
            "id": math_item["id"],
            "expected_revision": math_item["revision"],
            "view_token": tokens[math_item["id"]],
            "operation_key": "human-revise-math",
            "data": calendar_data(
                title="高等数学（期中答疑）",
                detail="老师改成了期中答疑，带错题本",
                schedule=math_item["schedule"],
                duration_minutes=math_item["duration_minutes"],
            ),
        }).unwrap()

        # 2. Human move (exception) on 英语精读
        eng_item = by_title["英语精读"]
        manager.command(self.core, {
            "action": "calendar.exception",
            "id": eng_item["id"],
            "expected_revision": eng_item["revision"],
            "view_token": tokens[eng_item["id"]],
            "operation_key": "human-move-eng",
            "data": {"sequence": 0, "start": datetime(2026, 9, 28, 19, 0, tzinfo=SHANGHAI).isoformat()},
        }).unwrap()

        # 3. Human cancel on 数据结构
        ds_item = by_title["数据结构"]
        manager.command(self.core, {
            "action": "calendar.cancel",
            "id": ds_item["id"],
            "expected_revision": ds_item["revision"],
            "view_token": tokens[ds_item["id"]],
            "operation_key": "human-cancel-ds",
        }).unwrap()

        # Re-running deterministic sync MUST preserve every human edit/move/cancellation!
        after_human = sync_daily_weekly_schedule(app, context)
        self.assertEqual(after_human["saved"], 0)
        self.assertEqual(after_human["revised"], 0)
        self.assertEqual(after_human["cancelled"], 0)
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(
            sorted(item["title"] for item in accepted),
            ["手工已建课", "英语精读", "高等数学（期中答疑）"],
        )
        self.assertEqual(app.calendar.read(context, ds_item["id"])["state"], "cancelled")
        self.assertIn("0", app.calendar.read(context, eng_item["id"])["exceptions"])

        # And planning_inputs.capture ALSO respects human edits/cancellations (never resurrects 数据结构!).
        self.configure(manager, planning_enabled=True)
        job = capture_planning(
            app.calendar_planning, context, app.state_maintenance.bindings[context.key][1],
            "daily", "after-human-slot", manual=True,
        )
        self.assertEqual(job["fixed_weekly_items"], ())

    async def test_day_overrides_cancel_and_replace_reconcile_only_unstarted_auto_items(self):
        host, app, context, manager = self.setup_state()
        at_830 = datetime(2026, 9, 21, 8, 30, tzinfo=SHANGHAI)
        _advance_to(self.clock, at_830)
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        app.state_maintenance.bind(context, "大学生人设")

        # Initial save at 08:30 syncs ongoing 高等数学 (08:00-09:40) + future 大学物理实验 (14:00-15:40).
        self.configure(
            manager,
            calendar_enabled=True,
            planning_enabled=False,
            schedule_simulation_mode="orchestrated",
            planning_timezone="Asia/Shanghai",
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )
        self.assertEqual(
            sorted(item["title"] for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"),
            ["大学物理实验", "高等数学"],
        )

        # At 09:00 user adds a single-day cancel override for 2026-09-21:
        # already-started 高等数学 stays untouched, unstarted 大学物理实验 is cancelled!
        _advance_to(self.clock, datetime(2026, 9, 21, 9, 0, tzinfo=SHANGHAI))
        cancelled_timetable = self._student_timetable(
            overrides={"2026-09-21": {"action": "cancel", "reason": "学院运动会下午停课"}},
        )
        self.configure(
            manager,
            planning_weekly_schedule=json.dumps(cancelled_timetable, ensure_ascii=False),
        )
        self.assertEqual(
            sorted(item["title"] for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"),
            ["高等数学"],
        )

        # At 09:10 user changes override to replace with a makeup class 线性代数（补课） 15:00-16:30.
        _advance_to(self.clock, datetime(2026, 9, 21, 9, 10, tzinfo=SHANGHAI))
        replaced_timetable = self._student_timetable(
            overrides={
                "2026-09-21": {
                    "action": "replace",
                    "reason": "临时调课",
                    "entries": [{"start": "15:00", "end": "16:30", "title": "线性代数（补课）", "location": "教二-108"}],
                },
            },
        )
        self.configure(
            manager,
            planning_weekly_schedule=json.dumps(replaced_timetable, ensure_ascii=False),
        )
        self.assertEqual(
            sorted(item["title"] for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"),
            ["线性代数（补课）", "高等数学"],
        )

        # At 09:20 user removes the override -> 线性代数（补课） cancelled, original 大学物理实验 cleanly restored!
        _advance_to(self.clock, datetime(2026, 9, 21, 9, 20, tzinfo=SHANGHAI))
        self.configure(
            manager,
            planning_weekly_schedule=json.dumps(self._student_timetable(), ensure_ascii=False),
        )
        self.assertEqual(
            sorted(item["title"] for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"),
            ["大学物理实验", "高等数学"],
        )

        # At 09:25 updating only the location of unstarted 大学物理实验 revises in place with zero duplicates.
        _advance_to(self.clock, datetime(2026, 9, 21, 9, 25, tzinfo=SHANGHAI))
        updated_timetable = self._student_timetable()
        updated_timetable["entries"][2]["location"] = "新实验楼C102"
        self.configure(
            manager,
            planning_weekly_schedule=json.dumps(updated_timetable, ensure_ascii=False),
        )
        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(sorted(item["title"] for item in accepted), ["大学物理实验", "高等数学"])
        phys = next(item for item in accepted if item["title"] == "大学物理实验")
        self.assertIn("新实验楼C102", phys["detail"])


if __name__ == "__main__":
    unittest.main()
