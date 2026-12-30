"""Comprehensive regression and simulation tests for Borbely two-process sleep,
nap anchor separation, pre-bedtime quiet guardrail, bounded wake anchors,
everyday calendar/group workload, and persisted circadian idle state decay.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.host.tick_offload import advance_life_runtime_async
from companion_v2.role_work.life.body_clock import (
    CALENDAR_WORKLOAD_MAX,
    GROUP_WORKLOAD_MAX,
    MAX_RESUME_EXTENSION_MINUTES,
)
from companion_v2.role_work.life.physiology import (
    CIRCADIAN_DRIVE_MAX,
    NAP_RELIEF_MAX,
    adaptive_sleep_threshold_base,
    circadian_sleep_drive,
    is_nap_activity,
    min_awake_for_night_sleep,
    night_sleep_ready,
    oversleep_extension,
    sleep_profile,
)
from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt
from companion_v2.role_work.state.maintenance import StateMaintenance, _local_day_bucket
from companion_v2.storage.runtime import StorageRuntime
from tests.test_role_life_runtime import LifeFixture
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _ep(
    identifier: str,
    *,
    start: datetime,
    end: datetime,
    kind: str = "night",
    state: State = State.COMPLETED,
    base: int = 480,
    target: int | None = None,
    slept: int | None = None,
    quality: tuple[int, int] = (82, 95),
    workload: int = 0,
    interruptions: int = 0,
    early: int = 0,
):
    duration = max(1, round((end - start).total_seconds() / 60))
    actual_target = duration if target is None else target
    actual_slept = duration if slept is None else slept
    receipt = RoleSleepReceipt(
        kind=kind,
        base_need_minutes=base,
        target_minutes=actual_target,
        slept_seconds=actual_slept * 60,
        workload_score=workload,
        quality_min=quality[0],
        quality_max=quality[1],
        interruptions=interruptions,
        early_interruptions=early,
    )
    return NS(
        activity_id=identifier,
        started_at=start.astimezone(timezone.utc),
        updated_at=end.astimezone(timezone.utc),
        state=state,
        sleep=receipt,
        work=NS(due_at=(start + timedelta(minutes=actual_target)).astimezone(timezone.utc)),
    )


def _simulate_nights(
    *,
    days: int,
    sleep_minutes: int,
    workload_score: int,
    initial_bed_start: datetime,
    first_due: datetime,
    window_minutes: int = 120,
    initial_slept_minutes: int | None = None,
    extra_wake_shift_by_day: dict[int, int] | None = None,
    nap_by_day: dict[int, tuple[int, int, str]] | None = None,
) -> list[tuple[int, int, int]]:
    """Simulate consecutive nights minute-by-minute.

    Returns ``(day_index, delay_after_due_minutes, sleep_pressure_at_start)`` per night.
    """
    extra_wake_shift_by_day = extra_wake_shift_by_day or {}
    nap_by_day = nap_by_day or {}
    init_slept = sleep_minutes if initial_slept_minutes is None else initial_slept_minutes
    episodes = [
        _ep(
            "night-0",
            start=initial_bed_start,
            end=initial_bed_start + timedelta(minutes=init_slept),
            kind="night",
            base=sleep_minutes,
            target=sleep_minutes,
            slept=init_slept,
            workload=workload_score,
        )
    ]
    results: list[tuple[int, int, int]] = []
    for day_idx in range(1, days + 1):
        due = first_due + timedelta(days=day_idx - 1)
        if day_idx in nap_by_day:
            nap_offset_from_due_h, nap_minutes, nap_kind = nap_by_day[day_idx]
            nap_start = due - timedelta(hours=nap_offset_from_due_h)
            episodes.append(
                _ep(
                    f"nap-{day_idx}",
                    start=nap_start,
                    end=nap_start + timedelta(minutes=nap_minutes),
                    kind=nap_kind,
                    base=sleep_minutes,
                    target=nap_minutes,
                    slept=nap_minutes,
                    workload=workload_score,
                )
            )
        chosen_delay = window_minutes
        chosen_pressure = 0
        for minute in range(window_minutes + 1):
            now = due + timedelta(minutes=minute)
            profile = sleep_profile(episodes, workload_score=workload_score, now=now)
            if minute == window_minutes or night_sleep_ready(
                profile,
                base_need_minutes=sleep_minutes,
                delta_after_due_minutes=float(minute),
            ):
                chosen_delay = minute
                chosen_pressure = int(profile["sleep_pressure"] or 0)
                break
        bed_start = due + timedelta(minutes=chosen_delay)
        extra_wake = extra_wake_shift_by_day.get(day_idx, 0)
        episodes.append(
            _ep(
                f"night-{day_idx}",
                start=bed_start,
                end=bed_start + timedelta(minutes=sleep_minutes + extra_wake),
                kind="night",
                base=sleep_minutes,
                target=sleep_minutes,
                slept=sleep_minutes + extra_wake,
                workload=workload_score,
            )
        )
        results.append((day_idx, chosen_delay, chosen_pressure))
    return results


class TwoProcessPhysiologySimulationTests(unittest.TestCase):
    def test_scenario_1_daytime_nap_anchors_to_major_wake_and_avoids_0230_lock(self):
        wake_morning = datetime(2026, 12, 7, 8, 30, tzinfo=SHANGHAI)
        night_0 = _ep(
            "night-0",
            start=datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI),
            end=wake_morning,
            kind="night",
            base=480,
            slept=480,
        )
        nap_25 = _ep(
            "nap-25",
            start=datetime(2026, 12, 7, 14, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 7, 14, 25, tzinfo=SHANGHAI),
            kind="nap",
            base=480,
            target=25,
            slept=25,
        )
        nap_45_manual = _ep(
            "nap-45",
            start=datetime(2026, 12, 7, 14, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 7, 14, 45, tzinfo=SHANGHAI),
            kind="manual",
            base=480,
            target=45,
            slept=45,
        )
        nap_60_manual = _ep(
            "nap-60",
            start=datetime(2026, 12, 7, 14, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 7, 15, 0, tzinfo=SHANGHAI),
            kind="manual",
            base=480,
            target=60,
            slept=60,
            quality=(95, 95),
        )
        self.assertTrue(is_nap_activity(nap_25))
        self.assertTrue(is_nap_activity(nap_45_manual))
        self.assertFalse(is_nap_activity(night_0))

        bedtime = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI)
        no_nap = sleep_profile((night_0,), workload_score=5, now=bedtime)
        with_25 = sleep_profile((night_0, nap_25), workload_score=5, now=bedtime)
        with_45 = sleep_profile((night_0, nap_45_manual), workload_score=5, now=bedtime)
        with_two_naps = sleep_profile((night_0, nap_60_manual, nap_45_manual), workload_score=5, now=bedtime)

        # Awake duration stays anchored to 08:30 major wake (960m), never reset to 14:25!
        self.assertEqual(with_25["awake_minutes"], 960)
        self.assertEqual(with_45["awake_minutes"], 960)
        # Adenosine nap relief is smooth and strictly bounded by NAP_RELIEF_MAX (14).
        self.assertLess(with_25["sleep_pressure"], no_nap["sleep_pressure"])
        self.assertLess(with_45["sleep_pressure"], with_25["sleep_pressure"])
        self.assertGreaterEqual(no_nap["sleep_pressure"] - with_two_naps["sleep_pressure"], 13)
        self.assertLessEqual(no_nap["sleep_pressure"] - with_two_naps["sleep_pressure"], int(NAP_RELIEF_MAX) + 1)

        # Full simulation: 25m and 45m naps fall asleep naturally near bedtime, never dragged to +120m!
        sim_25 = _simulate_nights(
            days=2,
            sleep_minutes=480,
            workload_score=5,
            initial_bed_start=datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI),
            first_due=bedtime,
            nap_by_day={1: (10, 25, "nap")},
        )
        sim_45 = _simulate_nights(
            days=2,
            sleep_minutes=480,
            workload_score=5,
            initial_bed_start=datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI),
            first_due=bedtime,
            nap_by_day={1: (10, 45, "manual")},
        )
        self.assertLessEqual(sim_25[0][1], 10)
        self.assertEqual(sim_25[1][1], 0)
        self.assertLessEqual(sim_45[0][1], 30)
        self.assertEqual(sim_45[1][1], 0)

        # Nap-only history (no prior major sleep) falls back cleanly to latest nap without double relief.
        nap_only = sleep_profile((nap_25,), workload_score=0, now=datetime(2026, 12, 7, 16, 25, tzinfo=SHANGHAI))
        self.assertEqual(nap_only["awake_minutes"], 120)
        self.assertEqual(nap_only["sleep_pressure"], 8)

    def test_scenario_2_long_sleep_9h_and_9_5h_zero_workload_never_drifts_over_7_days(self):
        self.assertEqual(adaptive_sleep_threshold_base(480), 60.0)
        self.assertEqual(adaptive_sleep_threshold_base(510), 58.0)
        self.assertEqual(adaptive_sleep_threshold_base(540), 56.0)
        self.assertEqual(adaptive_sleep_threshold_base(570), 54.0)

        first_due = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI)
        for sleep_minutes in (510, 540, 570):
            traj = _simulate_nights(
                days=7,
                sleep_minutes=sleep_minutes,
                workload_score=0,
                initial_bed_start=datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI),
                first_due=first_due,
                extra_wake_shift_by_day={2: 15, 5: 15},
            )
            self.assertEqual(
                [delay for _, delay, _ in traj],
                [0] * 7,
                f"sleep_minutes={sleep_minutes} drifted: {traj}",
            )

    def test_scenario_3_late_night_recovers_smoothly_within_1_to_2_nights(self):
        first_due = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI)

        # Stayed up to 02:00 (8h sleep, low workload=5) -> gentle D1 delay, exact 00:30 by D2.
        traj_0200 = _simulate_nights(
            days=3,
            sleep_minutes=480,
            workload_score=5,
            initial_bed_start=datetime(2026, 12, 7, 2, 0, tzinfo=SHANGHAI),
            first_due=first_due,
        )
        self.assertGreater(traj_0200[0][1], 0)
        self.assertLessEqual(traj_0200[0][1], 20)
        self.assertEqual(traj_0200[1][1], 0)
        self.assertEqual(traj_0200[2][1], 0)

        # Stayed up to 02:30 (9h sleep, wl=0) -> previously took 17 days, now recovers by D2!
        traj_9h_late = _simulate_nights(
            days=3,
            sleep_minutes=540,
            workload_score=0,
            initial_bed_start=datetime(2026, 12, 7, 2, 30, tzinfo=SHANGHAI),
            first_due=first_due,
        )
        self.assertGreater(traj_9h_late[0][1], 5)
        self.assertLessEqual(traj_9h_late[0][1], 25)
        self.assertEqual(traj_9h_late[1][1], 0)

        # Extreme late night 04:00 (woke 12:00, 8h, wl=5) -> keeps natural ~35-55m elasticity on D1, D2 returns to 00:30!
        traj_0400 = _simulate_nights(
            days=3,
            sleep_minutes=480,
            workload_score=5,
            initial_bed_start=datetime(2026, 12, 7, 4, 0, tzinfo=SHANGHAI),
            first_due=first_due,
        )
        self.assertGreaterEqual(traj_0400[0][1], 30)
        self.assertLessEqual(traj_0400[0][1], 60)
        self.assertEqual(traj_0400[1][1], 0)

        # Late start suppresses oversleep in pure helper too.
        late_sleep = _ep(
            "late-night",
            start=datetime(2026, 12, 7, 2, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 7, 10, 0, tzinfo=SHANGHAI),
            workload=80,
            interruptions=2,
        )
        self.assertGreater(oversleep_extension(late_sleep, sleep_debt_minutes=120, roll=0, late_start_minutes=0), 0)
        self.assertEqual(oversleep_extension(late_sleep, sleep_debt_minutes=120, roll=0, late_start_minutes=60), 0)

    def test_scenario_4_evening_wake_is_never_force_slept_by_process_c(self):
        self.assertEqual(min_awake_for_night_sleep(480), 480)
        # Slept daytime 12:47 -> 20:47 (only 3.7h awake at 00:30, 5.7h at 02:29).
        daytime_sleep = _ep(
            "day-sleep",
            start=datetime(2026, 12, 7, 12, 47, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 7, 20, 47, tzinfo=SHANGHAI),
            kind="manual",
            base=480,
            target=480,
            slept=480,
        )
        due = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI)
        for delta in (0, 30, 60, 90, 119):
            now = due + timedelta(minutes=delta)
            prof = sleep_profile((daytime_sleep,), workload_score=90, now=now)
            self.assertEqual(
                circadian_sleep_drive(delta, awake_minutes=prof["awake_minutes"], base_need_minutes=480),
                0.0,
            )
            self.assertFalse(
                night_sleep_ready(prof, base_need_minutes=480, delta_after_due_minutes=float(delta))
            )

        # Even waking at 18:30 with high workload + high debt stays protected while awake < 8h.
        evening_wake_profile = {
            "sleep_pressure": 62,
            "sleep_debt_minutes": 120,
            "workload_score": 80,
            "awake_minutes": 360,
            "has_sleep_history": True,
        }
        self.assertFalse(night_sleep_ready(evening_wake_profile, base_need_minutes=480, delta_after_due_minutes=90.0))

        # Sanity: Process C is strictly monotonic and bounded below CIRCADIAN_DRIVE_MAX when awake >= floor.
        c30 = circadian_sleep_drive(30, awake_minutes=840)
        c90 = circadian_sleep_drive(90, awake_minutes=840)
        c600 = circadian_sleep_drive(600, awake_minutes=840)
        self.assertGreater(c30, 0.0)
        self.assertGreater(c90, c30)
        self.assertLess(c600, CIRCADIAN_DRIVE_MAX)


class RuntimeQuietGuardrailAndWorkloadIntegrationTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def _enable_calendar(self):
        self.grant(self.important, self.task_context.scope, "calendar.read")
        self.grant(self.important, self.task_context.scope, "calendar.write")
        from companion_v2.role_work.state.management import StateManagement
        state_mgr = StateManagement(self.app, self.task_context)
        st = state_mgr.status(self.core).unwrap()
        res = state_mgr.command(self.core, {
            "action": "configure",
            "operation_key": "enable-cal",
            "edit_token": st["edit_token"],
            "role_edit_token": st["role_edit_token"],
            "changes": {"calendar_enabled": True},
        })
        self.assertTrue(res.is_success, res)

    def _create_calendar_plan(
        self,
        identifier: str,
        *,
        title: str,
        start: datetime,
        minutes: int,
        kind: str = "role_plan",
        planning: dict | None = None,
        cancel: bool = False,
    ):
        res = self.app.calendar.command(
            self.task_context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key="create-" + identifier,
            planning=planning,
            data={
                "kind": kind,
                "title": title,
                "detail": title,
                "schedule": json.loads(encode(Schedule(start, "Asia/Shanghai"))),
                "duration_minutes": minutes,
                "presence": "忙碌中",
            },
        )
        if cancel:
            self.app.calendar.command(
                self.task_context,
                identifier=identifier,
                action="cancel",
                expected_revision=res["revision"],
                operation_key="cancel-" + identifier,
            )
        return res

    async def test_scenario_5_pre_bedtime_quiet_guardrail_blocks_reading_and_allows_timely_sleep(self):
        await self.setup_life()
        await self._enable_calendar()
        # Place clock at 2026-12-08 00:05 CST (25m before 00:30 bedtime) BEFORE enabling sleep schedule.
        start_time = datetime(2026, 12, 8, 0, 5, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(start_time - self.clock.now())
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
            reading_enabled=True,
        )
        await self.add_text("这是供测试使用的夜间阅读材料。")

        routine = self.manager.life
        routine.refresh()
        due = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.assertEqual(routine._next_sleep, due)

        # Schedule a late-night reading block spanning 00:15..01:15 (overlapping due - 15m and due).
        self._create_calendar_plan(
            "late-reading-slot",
            title="书架阅读",
            start=datetime(2026, 12, 8, 0, 15, tzinfo=SHANGHAI),
            minutes=60,
            planning={"mode": "daily", "routine": "reading"},
        )

        # At 00:10 (due - 20m): NOT yet in quiet window.
        self.assertFalse(routine.in_bedtime_quiet_window(due - timedelta(minutes=20)))

        # At 00:15 (due - 15m) and 00:25 (due - 5m): quiet guardrail blocks reading in BOTH sync and tick_offload!
        for offset in (15, 5):
            at = due - timedelta(minutes=offset)
            self.clock.advance(at - self.clock.now())
            self.assertTrue(routine.in_bedtime_quiet_window(at))
            routine._next_calendar_work = None
            routine.advance()
            await advance_life_runtime_async(self.app.life_runtime)
            self.assertEqual(self.app.role_state.body_clock.active(self.task_context, "reading"), ())
            self.assertEqual(self.called, [])

        # At 00:30 (due): no reading worker is blocking -> night sleep starts immediately!
        self.clock.advance(due - self.clock.now())
        await advance_life_runtime_async(self.app.life_runtime)
        active_sleep = self.app.role_state.body_clock.active(self.task_context, "sleep")
        self.assertEqual(len(active_sleep), 1)
        self.assertEqual(active_sleep[0].sleep.kind, "night")
        await self.settle()

    async def test_auto_nap_waits_for_private_conversation_in_both_tick_paths(self):
        from companion_v2.conversation.native_observations import NativeConversationObservations
        from companion_v2.conversation.native_turns import NativeConversationTurns

        await self.setup_life()
        now = datetime(2026, 12, 7, 15, 29, 31, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())
        await self.configure(sleep_enabled=True, sleep_time="00:30", sleep_timezone="Asia/Shanghai",
                             sleep_variation_minutes=0, sleep_window_minutes=120, sleep_minutes=480,
                             homeostasis_enabled=False)
        routine = self.manager.life
        clock = self.app.role_state.body_clock
        ctx = self.task_context
        NativeConversationObservations(self.app.messages)
        NativeConversationTurns(self.runtime)
        old = stamp(now - timedelta(minutes=20))
        sent = stamp(now - timedelta(seconds=43))
        with self.runtime.transaction() as conn:
            for i in range(12):
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at)
                    VALUES (?, ?, 'm', 'c', ?, ?, 'input', 'input_observed', ?, '{}', 'h', ?)""",
                    (f'in-{i}', ctx.key, f't-{i}', f'e-{i}', encode(ctx), old))
            conn.execute(
                """INSERT INTO conversation_native_observations
                (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                 kind, delivery_state, context_json, source_json, content_hash, observed_at)
                VALUES ('last-part', ?, 'm', 'c', 't-11', 'sent', 'assistant', 'send_returned', ?, '{}', 'h', ?)""",
                (ctx.key, encode(ctx), old))
        # Under the dual-track homeostasis engine, 12 burst observations yield a bounded low workload score.
        wl = clock.workload(ctx, now=now)
        self.assertGreaterEqual(wl, 1)
        self.assertLess(wl, 15)
        self.assertTrue(clock.chat_active_for_nap(ctx, now=now - timedelta(minutes=19)))
        self.assertFalse(clock.chat_active_for_nap(ctx, now=now))
        with self.runtime.transaction() as conn:
            conn.execute("INSERT INTO conversation_native_sends VALUES ('last-part', 't-11', ?)", (sent,))
        ready = {"has_sleep_history": True, "awake_minutes": 383, "sleep_pressure": 38,
                 "workload_score": 100, "sleep_debt_minutes": 0}
        with patch.object(clock, "profile", return_value=ready):
            routine.advance()
            await advance_life_runtime_async(self.app.life_runtime)
            self.assertEqual(clock.active(ctx, "sleep"), ())
            self.clock.advance(timedelta(minutes=10))
            with patch("companion_v2.conversation.native_turns.foreground_busy", return_value=True) as busy:
                self.assertFalse(routine._start_due_nap(self.clock.now()))
                busy.assert_called_once_with(self.runtime, ctx, at=self.clock.now(), role_wide=True)
            self.assertFalse(routine._start_due_nap(now + timedelta(minutes=31)))
            await advance_life_runtime_async(self.app.life_runtime)
            self.assertEqual([a.sleep.kind for a in clock.active(ctx, "sleep")], ["nap"])
            self.assertFalse(routine._start_due_nap(self.clock.now()))

    async def test_chat_active_for_nap_handles_missing_native_sends_table(self):
        """Legacy databases lacking conversation_native_sends must not raise OperationalError."""
        from companion_v2.conversation.native_observations import NativeConversationObservations

        await self.setup_life()
        clock = self.app.role_state.body_clock
        now = datetime(2026, 12, 29, 13, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        NativeConversationObservations(self.app.messages)
        old_ts = stamp(now - timedelta(hours=2))
        with self.runtime.transaction() as conn:
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' AND sql LIKE '%conversation_native_sends%'"
            ).fetchall():
                conn.execute(f'DROP TRIGGER IF EXISTS "{row["name"]}"')
            conn.execute("DROP TABLE IF EXISTS conversation_native_sends")
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at)
                   VALUES ('legacy-old', ?, 'm', 'c', 't-old', 'e-old', 'input', 'input_observed', ?, '{}', 'h', ?)""",
                (self.task_context.key, encode(self.task_context), old_ts),
            )

        self.assertFalse(clock.chat_active_for_nap(self.task_context, now=now))

        recent_ts = stamp(now - timedelta(minutes=3))
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    scope_kind, role_binding_key)
                   VALUES ('legacy-recent', ?, 'm', 'c', 't-new', 'e-new', 'input', 'input_observed', ?, '{}', 'h', ?,
                           'private', ?)""",
                (
                    self.task_context.key,
                    encode(self.task_context),
                    recent_ts,
                    encode(self.task_context.role_binding),
                ),
            )
        self.assertTrue(clock.chat_active_for_nap(self.task_context, now=now))
        await self.settle()

    async def test_runtime_nap_does_not_delay_tonight_and_interrupt_resume_is_bounded(self):
        await self.setup_life()
        await self._enable_calendar()
        # Night 1: 00:30 -> 08:30 CST.
        t_bed1 = datetime(2026, 12, 7, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed1 - self.clock.now())
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        routine = self.manager.life
        clock = self.app.role_state.body_clock
        routine.refresh()
        self.assertTrue(routine._start_due_night_sleep(t_bed1))
        night1 = clock.active(self.task_context, "sleep")[0]
        t_wake1 = datetime(2026, 12, 7, 8, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_wake1 - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(night1.activity_id)

        # Afternoon 25m nap: 14:00 -> 14:25 CST.
        t_nap = datetime(2026, 12, 7, 14, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_nap - self.clock.now())
        nap = routine.start_sleep("daily-nap-2026-12-07", 25, sleep_kind="nap")
        self.clock.advance(timedelta(minutes=25))
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(nap.activity_id)

        # Night 2 at 00:30 CST (exact due, wl=0): brief nap refreshment keeps character awake a few minutes;
        # by 00:36 CST (+6m after due): naturally enters sleep instead of waiting to 02:30!
        t_bed2_due = datetime(2026, 12, 8, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed2_due - self.clock.now())
        self.assertFalse(routine._start_due_night_sleep(t_bed2_due))
        t_bed2 = datetime(2026, 12, 8, 0, 36, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed2 - self.clock.now())
        self.assertTrue(routine._start_due_night_sleep(t_bed2))
        night2 = clock.active(self.task_context, "sleep")[0]
        original_end = night2.started_at + timedelta(minutes=night2.sleep.target_minutes)
        wake_cap = original_end + timedelta(minutes=MAX_RESUME_EXTENSION_MINUTES)

        # Interrupt night 2 THREE times with 30m wake graces (90m total disruption):
        # wake time MUST remain capped at original_end + 45m, and oversleep is suppressed!
        for idx in range(3):
            self.clock.advance(timedelta(minutes=60))
            paused = clock.interrupt(self.task_context, night2.activity_id, observed_at=self.clock.now(), grace_minutes=30)
            self.assertIsNotNone(paused)
            self.clock.advance(timedelta(minutes=30))
            resumed = clock.resume_due(self.task_context, observed_at=self.clock.now())[0]
            self.assertIs(resumed.state, State.ACTIVE)
            self.assertLessEqual(resumed.work.due_at, wake_cap)

        capped = routine.activity(night2.activity_id)
        self.assertEqual(capped.work.due_at, wake_cap)
        self.assertFalse(routine.should_allow_oversleep(self.task_context, capped, wake_cap))

        # Direct finish_due at wake_cap also suppresses oversleep even when allow_oversleep=True!
        self.clock.advance(wake_cap - self.clock.now())
        with patch("companion_v2.role_work.life.body_clock.oversleep_extension", return_value=30):
            completed = clock.finish_due(self.task_context, allow_oversleep=True)
        self.assertEqual(len(completed), 1)
        self.assertIs(completed[0].state, State.COMPLETED)
        self.assertEqual(completed[0].sleep.oversleep_minutes, 0)

        # If a single long interruption pushes wake_until past wake_cap, resume_due completes immediately!
        t_short = wake_cap + timedelta(hours=14)
        self.clock.advance(t_short - self.clock.now())
        short_sleep = routine.start_sleep("manual-cap-complete", 60, sleep_kind="manual")
        self.clock.advance(timedelta(minutes=10))
        clock.interrupt(self.task_context, short_sleep.activity_id, observed_at=self.clock.now(), grace_minutes=120)
        self.clock.advance(timedelta(minutes=120))
        finished_on_resume = clock.resume_due(self.task_context, observed_at=self.clock.now())
        self.assertEqual(len(finished_on_resume), 1)
        self.assertIs(finished_on_resume[0].state, State.COMPLETED)
        routine._dreams.add(short_sleep.activity_id)
        await self.settle()

    async def test_late_night_start_suppresses_oversleep_in_runtime(self):
        await self.setup_life()
        await self._enable_calendar()
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        routine = self.manager.life
        # Went to bed 90m late at 02:00 CST (vs nominal 00:30).
        late_start = datetime(2026, 12, 8, 2, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(late_start - self.clock.now())
        routine.refresh()
        late_sleep = routine.start_sleep("daily-sleep-2026-12-08", 480, sleep_kind="night")
        self.assertFalse(routine.should_allow_oversleep(self.task_context, late_sleep, late_sleep.work.due_at))
        await self.settle()

    async def test_scenario_6a_calendar_and_group_interactions_add_gentle_bounded_workload(self):
        await self.setup_life()
        await self._enable_calendar()
        # Scenario 6A asserts exact legacy 4-channel integer formulas (240*0.06=14, caps 24/18).
        await self.configure(homeostasis_enabled=False)
        clock = self.app.role_state.body_clock

        now = datetime(2026, 12, 8, 22, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())
        self.assertEqual(clock.workload(self.task_context, now=now), 0)

        # 1) Completed daily activities: 120m (10:00-12:00) + overlapping 90m (11:00-12:30 -> merged 150m)
        #    + 90m (15:00-16:30) = 240 unique completed minutes -> 240 * 0.06 = 14.4 -> 14!
        #    Also add a cancelled plan, a future uncompleted plan, and a routine='reading' plan (all ignored).
        self._create_calendar_plan("piano", title="练琴", start=datetime(2026, 12, 8, 10, 0, tzinfo=SHANGHAI), minutes=120)
        self._create_calendar_plan("overlap", title="合奏", start=datetime(2026, 12, 8, 11, 0, tzinfo=SHANGHAI), minutes=90)
        self._create_calendar_plan("walk", title="出门散步", start=datetime(2026, 12, 8, 15, 0, tzinfo=SHANGHAI), minutes=90)
        self._create_calendar_plan("cancelled-item", title="取消安排", start=datetime(2026, 12, 8, 13, 0, tzinfo=SHANGHAI), minutes=120, cancel=True)
        self._create_calendar_plan("future-item", title="明早安排", start=datetime(2026, 12, 8, 23, 0, tzinfo=SHANGHAI), minutes=120)
        self._create_calendar_plan(
            "reading-slot",
            title="书架阅读",
            start=datetime(2026, 12, 8, 17, 0, tzinfo=SHANGHAI),
            minutes=60,
            planning={"mode": "routine", "routine": "reading"},
        )
        wl_after_cal = clock.workload(self.task_context, now=now)
        self.assertEqual(wl_after_cal, 14)

        # 1b) If an actual sleep episode overlaps a calendar block, the asleep overlap is excluded.
        # Sleep during 15:30-16:00 (30m) trims 240m -> 210m -> 210 * 0.06 = 12.6 -> 13.
        routine = self.manager.life
        t_nap_start = datetime(2026, 12, 8, 15, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        t_nap_end = datetime(2026, 12, 8, 16, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        with patch.object(self.app, "now", return_value=t_nap_start):
            overlap_nap = routine.start_sleep("overlap-nap", 30, sleep_kind="nap")
        with patch.object(self.app, "now", return_value=t_nap_end):
            routine.wake(overlap_nap.activity_id, expected_revision=overlap_nap.revision, operation_id="wake-overlap-nap")
        routine._dreams.add(overlap_nap.activity_id)
        self.assertEqual(clock.workload(self.task_context, now=now), 13)

        # 2) Verify calendar workload caps cleanly at CALENDAR_WORKLOAD_MAX (24) even with packed schedule.
        self._create_calendar_plan("packed-1", title="排练", start=datetime(2026, 12, 8, 18, 0, tzinfo=SHANGHAI), minutes=240)
        self._create_calendar_plan("packed-2", title="学习", start=datetime(2026, 12, 8, 4, 0, tzinfo=SHANGHAI), minutes=300)
        wl_cal_capped = clock.workload(self.task_context, now=now)
        self.assertEqual(wl_cal_capped, int(CALENDAR_WORKLOAD_MAX))

        # 3) Group chat interactions via both V2 conversation_batches and conversation_native_observations
        #    (same turn_id input+assistant in native observations counts once!).
        from companion_v2.conversation.native_observations import NativeConversationObservations
        NativeConversationObservations(self.app.messages)
        scope = self.task_context.scope
        role_binding_key = json.dumps({
            "role": {"subject_id": self.task_context.role_binding.role.subject_id},
            "scope": {"bot_id": scope.bot_id, "installation_id": scope.installation_id, "kind": "group"},
        })
        obs_at = stamp(now - timedelta(hours=2))
        batch_ctx_json = json.dumps({
            "role_binding": {
                "role": {"subject_id": self.task_context.role_binding.role.subject_id},
                "scope": {"bot_id": scope.bot_id, "installation_id": scope.installation_id, "kind": "group"},
            }
        })
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_batches
                (batch_id, origin_key, context_json, role_instruction, state, revision, created_at, contributions_json)
                VALUES ('grp-batch-1', 'grp-origin', ?, 'inst', 'sealed', 1, ?, '[]')""",
                (batch_ctx_json, obs_at),
            )
            conn.execute(
                """INSERT INTO conversation_inputs VALUES ('grp-ev-1', 'grp-batch-1', 1, '{}', 'h1', 0)"""
            )
            conn.execute(
                """INSERT INTO conversation_inputs VALUES ('grp-ev-2', 'grp-batch-1', 2, '{}', 'h2', 0)"""
            )
            for idx in range(8):
                turn_id = f"grp-turn-{idx}"
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', 'h', ?, ?, 'group', ?, '')""",
                    (f"g-in-{idx}", "g-ctx", "m", "c", turn_id, f"e-in-{idx}", "input", "input_observed",
                     obs_at, obs_at, role_binding_key),
                )
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', 'h', ?, ?, 'group', ?, '')""",
                    (f"g-out-{idx}", "g-ctx", "m", "c", turn_id, f"e-out-{idx}", "assistant", "send_returned",
                     obs_at, obs_at, role_binding_key),
                )
        # 2 V2 group inputs + 8 native group turns = 10 group interactions -> 10 * 0.35 = 3.5 -> 24 + 3.5 = 28.
        wl_with_group = clock.workload(self.task_context, now=now)
        self.assertEqual(wl_with_group, round(CALENDAR_WORKLOAD_MAX + 10 * 0.35))

        # 4) Flood of 100 group turns caps strictly at GROUP_WORKLOAD_MAX (18) -> 24 + 18 = 42!
        with self.runtime.transaction() as conn:
            for idx in range(8, 108):
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', 'h', ?, ?, 'group', ?, '')""",
                    (f"g-in-{idx}", "g-ctx", "m", "c", f"grp-turn-{idx}", f"e-in-{idx}", "input", "input_observed",
                     obs_at, obs_at, role_binding_key),
                )
        wl_group_capped = clock.workload(self.task_context, now=now)
        self.assertEqual(wl_group_capped, int(CALENDAR_WORKLOAD_MAX + GROUP_WORKLOAD_MAX))
        await self.settle()


class PersistedCircadianIdleDecayTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_scenario_6b_idle_bucket_decay_persists_to_sqlite_and_never_raises_night_energy(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, planning_timezone="Asia/Shanghai")
        app.state_maintenance.bind(context, "原角色人格提示")
        await self.start(host)

        # Seed a real persisted role_state_records row at 10:30 CST (morning) with high energy=90.
        t_morning = datetime(2026, 12, 7, 10, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_morning - self.clock.now())
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(encode(state_data(energy=90))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "seed-morning")
        self.assertEqual(first["state"], "succeeded", first)

        # Flip bucket to 11:15 CST (noon, +45m) with zero external changes -> decays AND persists to SQLite!
        t_noon = datetime(2026, 12, 7, 11, 15, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_noon - self.clock.now())
        settings, token = app.role_state.settings(context)
        unchanged = app.state_maintenance._non_dialogue_environment_unchanged(context, settings, token, t_noon)
        self.assertIsNotNone(unchanged)
        returned_rec, _ = unchanged
        self.assertLess(returned_rec["values"]["energy"], 90)
        reloaded = app.role_state.records.get(context, "current")
        self.assertEqual(reloaded["values"]["energy"], returned_rec["values"]["energy"])

        # Now seed tired evening state at 21:30 CST (energy=30) -> flip to 22:15 CST (night) and 00:15 CST (late_night):
        # MUST NOT raise energy upward toward 70!
        t_evening = datetime(2026, 12, 7, 21, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_evening - self.clock.now())
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(encode(state_data(energy=30))))
        second = await app.state_maintenance.run(context, "原角色人格提示", "seed-evening-tired")
        self.assertEqual(second["state"], "succeeded", second)
        self.assertEqual(app.role_state.records.get(context, "current")["values"]["energy"], 30)

        t_night = datetime(2026, 12, 7, 22, 15, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_night - self.clock.now())
        settings, token = app.role_state.settings(context)
        unchanged_night = app.state_maintenance._non_dialogue_environment_unchanged(context, settings, token, t_night)
        self.assertIsNotNone(unchanged_night)
        self.assertEqual(app.role_state.records.get(context, "current")["values"]["energy"], 30)

        t_late_night = datetime(2026, 12, 8, 0, 15, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_late_night - self.clock.now())
        unchanged_late = app.state_maintenance._non_dialogue_environment_unchanged(context, settings, token, t_late_night)
        self.assertIsNotNone(unchanged_late)
        self.assertEqual(app.role_state.records.get(context, "current")["values"]["energy"], 30)

        # High evening energy (75 at 21:30 -> 22:30 night) DOES gently decline toward 45 and persists!
        t_evening2 = datetime(2026, 12, 8, 21, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_evening2 - self.clock.now())
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(encode(state_data(energy=75))))
        third = await app.state_maintenance.run(context, "原角色人格提示", "seed-evening-alert")
        self.assertEqual(third["state"], "succeeded", third)
        t_night2 = datetime(2026, 12, 8, 22, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_night2 - self.clock.now())
        settings, token = app.role_state.settings(context)
        unchanged_night2 = app.state_maintenance._non_dialogue_environment_unchanged(context, settings, token, t_night2)
        self.assertIsNotNone(unchanged_night2)
        persisted_energy = app.role_state.records.get(context, "current")["values"]["energy"]
        self.assertLess(persisted_energy, 75)
        self.assertGreaterEqual(persisted_energy, 45)

    def test_deterministic_idle_decay_preserves_existing_mock_contract(self):
        # Verifies full backward compatibility with #1251 deterministic idle bucket decay contract.
        t_morning = datetime(2026, 12, 7, 2, 30, 0, tzinfo=timezone.utc)
        t_noon = datetime(2026, 12, 7, 3, 15, 0, tzinfo=timezone.utc)
        self.assertNotEqual(_local_day_bucket(t_morning, "Asia/Shanghai"), _local_day_bucket(t_noon, "Asia/Shanghai"))

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp), installation_id="inst-decay")
            try:
                maint = StateMaintenance.__new__(StateMaintenance)
                maint.runtime = runtime
                ctx = NS(
                    key="win-decay",
                    scope=NS(
                        kind=ScopeKind.PRIVATE, installation_id="inst-decay", platform="qq",
                        bot_id="b1", account_id="a1", native_scope_id="u1", conversation_id="c1",
                    ),
                    role_binding=NS(role=NS(subject_id="r1"), scope=NS(installation_id="inst-decay", bot_id="b1")),
                )
                settings = {"calendar_timezone": "Asia/Shanghai", "cycle_enabled": False}
                record = {
                    "revision": 5,
                    "updated_at": stamp(t_morning),
                    "values": {"energy": 90, "stress": 40, "conditions": []},
                }
                maint.service = NS(
                    records=NS(get=lambda _c, _k: record),
                    activity_context=lambda _c: {"items": []},
                    body_clock=NS(read=lambda _c, now=None: None),
                )
                maint._calendar = lambda _c, _now, start=None: {"items": []}
                maint._skills = lambda _c, _now: ((), (), ())
                maint._idle_timezone = lambda _s, _context=None: "Asia/Shanghai"

                env_fp = maint._idle_env_fingerprint(ctx, settings, "tok-1", t_morning)
                old_fp = digest({
                    "env_fingerprint": env_fp,
                    "local_day_bucket": _local_day_bucket(t_morning, "Asia/Shanghai"),
                })
                with runtime.transaction() as conn:
                    maint._save_idle_fingerprint(
                        conn, ctx, revision=5, settled_at=t_morning, fingerprint=old_fp, env_fingerprint=env_fp,
                    )

                unchanged = maint._non_dialogue_environment_unchanged(ctx, settings, "tok-1", t_noon)
                self.assertIsNotNone(unchanged)
                returned_rec, elapsed = unchanged
                self.assertAlmostEqual(elapsed, 45.0, delta=0.5)
                self.assertLess(returned_rec["values"]["energy"], 90)
                self.assertLess(returned_rec["values"]["stress"], 40)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
