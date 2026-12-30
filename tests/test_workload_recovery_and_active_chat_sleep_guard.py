"""Regression tests for sleep-aware workload recovery and active-chat sleep deferral.

Covers:
1. Per-channel bounded workload scoring (private 40 + calendar 24 + group 18 + reading 18 = 100)
   with smooth private-chat saturation so active QQ private chat never pins 24h workload at 100/100.
2. Sleep-recovery carryover: completed or ongoing non-nap sleeps attenuate pre-sleep workload
   proportionally to (slept / base_need) * quality (up to 90% recovery), while short naps preserve
   daytime workload accounting.
3. Active-chat sleep deferral: automatic daytime naps and automatic night sleeps never trigger
   mid-conversation (while a private turn is in flight or ended within the quiet gap), while
   group-chat traffic never blocks private sleep and explicit manual sleep always succeeds.
4. Paused-sleep resume_due never flips PAUSED -> ACTIVE mid-flight during an active private turn.
5. Both RoleLifeRuntime.advance() and host tick_offload share the single nap-trigger path and
   natural Chinese title ("午间小憩").
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.execution.models import encode, stamp
from companion_v2.host.tick_offload import advance_life_runtime_async
from companion_v2.role_work.life.body_clock import ACTIVE_CHAT_SLEEP_QUIET_MINUTES
from companion_v2.role_work.life.physiology import (
    CALENDAR_WORKLOAD_MAX,
    GROUP_WORKLOAD_MAX,
    PRIVATE_WORKLOAD_MAX,
    READING_WORKLOAD_MAX,
    WORKLOAD_SLEEP_RECOVERY_MAX,
    combine_workload_channels,
    latest_workload_recovery_sleep,
    nap_ready,
    sleep_profile,
    sleep_workload_carryover,
    workload_channel_scores,
)
from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt
from tests.test_role_life_runtime import LifeFixture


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
    slept: float | None = None,
    quality: tuple[int, int] = (80, 90),
    workload: int = 0,
):
    duration = max(1, round((end - start).total_seconds() / 60))
    actual_target = duration if target is None else target
    actual_slept = duration if slept is None else slept
    receipt = RoleSleepReceipt(
        kind=kind,
        base_need_minutes=base,
        target_minutes=actual_target,
        slept_seconds=round(actual_slept * 60),
        workload_score=workload,
        quality_min=quality[0],
        quality_max=quality[1],
    )
    return NS(
        activity_id=identifier,
        started_at=start.astimezone(timezone.utc),
        updated_at=end.astimezone(timezone.utc),
        state=state,
        sleep=receipt,
        work=NS(due_at=(start + timedelta(minutes=actual_target)).astimezone(timezone.utc)),
    )


class PureWorkloadChannelAndRecoveryTests(unittest.TestCase):
    def test_four_channels_are_individually_bounded_and_sum_to_100(self):
        self.assertEqual(
            PRIVATE_WORKLOAD_MAX + READING_WORKLOAD_MAX + CALENDAR_WORKLOAD_MAX + GROUP_WORKLOAD_MAX,
            100.0,
        )
        # Small counts stay nearly 1:1 (preserves low-count sensitivity).
        self.assertEqual(combine_workload_channels(workload_channel_scores(private_inputs=2)), 2)
        # Heavy private chat alone saturates smoothly to PRIVATE_WORKLOAD_MAX (40), never 100!
        ch_60 = workload_channel_scores(private_inputs=60)
        ch_300 = workload_channel_scores(private_inputs=300)
        self.assertGreater(ch_60["private"], 28.0)
        self.assertLess(ch_60["private"], PRIVATE_WORKLOAD_MAX)
        self.assertLessEqual(ch_300["private"], PRIVATE_WORKLOAD_MAX)
        self.assertEqual(combine_workload_channels(ch_300), int(PRIVATE_WORKLOAD_MAX))
        # Marathon reading alone caps cleanly at READING_WORKLOAD_MAX (18).
        self.assertEqual(
            combine_workload_channels(workload_channel_scores(reading_minutes=600)),
            int(READING_WORKLOAD_MAX),
        )
        # All four channels simultaneously maxed out reach 100 cleanly.
        self.assertEqual(
            combine_workload_channels(
                workload_channel_scores(
                    private_inputs=500,
                    reading_minutes=300,
                    calendar_minutes=600,
                    group_turns=500,
                )
            ),
            100,
        )

    def test_sleep_workload_carryover_scales_with_sleep_ratio_and_quality_and_ignores_naps(self):
        now = datetime(2026, 12, 29, 9, 0, tzinfo=SHANGHAI)
        full_night = _ep(
            "full-night",
            start=datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 29, 8, 30, tzinfo=SHANGHAI),
            kind="night",
            base=480,
            slept=480,
            quality=(84, 90),
        )
        carry_full = sleep_workload_carryover(full_night, now=now)
        self.assertAlmostEqual(carry_full, 1.0 - WORKLOAD_SLEEP_RECOVERY_MAX, places=4)

        # Even if yesterday was 100/100 across all channels, waking up refreshed drops to 10/100!
        pre_max = workload_channel_scores(
            private_inputs=300, reading_minutes=200, calendar_minutes=600, group_turns=300
        )
        woke_score = combine_workload_channels(
            workload_channel_scores(), pre_max, pre_carryover=carry_full
        )
        self.assertEqual(woke_score, 10)

        # Short interrupted night (180m / 480m, quality 0.65) only recovers ~34% -> carryover ~0.66.
        short_night = _ep(
            "short-night",
            start=datetime(2026, 12, 29, 1, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 29, 4, 0, tzinfo=SHANGHAI),
            kind="night",
            base=480,
            slept=180,
            quality=(60, 70),
        )
        carry_short = sleep_workload_carryover(short_night, now=now)
        self.assertGreater(carry_short, 0.60)
        self.assertLess(carry_short, 0.72)

        # 25m nap never triggers major-sleep carryover or selection.
        nap = _ep(
            "nap-25",
            start=datetime(2026, 12, 29, 14, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 29, 14, 25, tzinfo=SHANGHAI),
            kind="nap",
            base=480,
            target=25,
            slept=25,
        )
        self.assertEqual(sleep_workload_carryover(nap, now=now + timedelta(hours=6)), 1.0)
        self.assertIsNone(
            latest_workload_recovery_sleep(
                (nap,),
                window_start=now - timedelta(hours=18),
                now=now + timedelta(hours=6),
            )
        )

        # Multi-hour manual catch-up sleep (180m) DOES provide proportional workload relief.
        manual_3h = _ep(
            "manual-180",
            start=datetime(2026, 12, 29, 5, 0, tzinfo=SHANGHAI),
            end=datetime(2026, 12, 29, 8, 0, tzinfo=SHANGHAI),
            kind="manual",
            base=480,
            target=180,
            slept=180,
            quality=(80, 80),
        )
        carry_manual = sleep_workload_carryover(manual_3h, now=now)
        self.assertAlmostEqual(carry_manual, 1.0 - (180 / 480), places=3)
        self.assertIs(
            latest_workload_recovery_sleep((manual_3h,), window_start=now - timedelta(hours=24), now=now),
            manual_3h,
        )

    def test_live_active_sleep_recovers_workload_smoothly_and_active_nap_never_teleports_pressure(self):
        bed = datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI)
        mid = bed + timedelta(hours=4)
        active_sleep = _ep(
            "active-night",
            start=bed,
            end=bed,  # updated_at == started_at while running continuously
            kind="night",
            state=State.ACTIVE,
            base=480,
            target=480,
            slept=0,
            quality=(80, 80),
        )
        carry_mid = sleep_workload_carryover(active_sleep, now=mid)
        self.assertAlmostEqual(carry_mid, 0.5, places=3)

        # After a full 8h night sleep (00:30 -> 08:30), a light afternoon at 14:30 (6h awake)
        # with refreshed workload (~28) has low sleep_pressure (~27) and does NOT false-trigger nap_ready.
        woke = _ep(
            "rested-night",
            start=bed,
            end=bed + timedelta(hours=8),
            kind="night",
            base=480,
            slept=480,
            quality=(84, 90),
        )
        afternoon = datetime(2026, 12, 29, 14, 30, tzinfo=SHANGHAI)
        prof = sleep_profile((woke,), workload_score=28, now=afternoon)
        self.assertEqual(prof["sleep_debt_minutes"], 0)
        self.assertLess(prof["sleep_pressure"], 30)
        self.assertFalse(nap_ready(prof, local_minutes=14 * 60 + 30))

        # Active 25m nap (15:29 -> 15:54) must smoothly relieve sleep_pressure instead of
        # dropping 38 -> 0 during the nap and snapping back +34..+36 on wake!
        t_nap_start = datetime(2026, 12, 29, 15, 29, tzinfo=SHANGHAI)
        t_nap_mid = t_nap_start + timedelta(minutes=12)
        t_nap_end = t_nap_start + timedelta(minutes=25)
        before_nap = sleep_profile((woke,), workload_score=80, now=t_nap_start)["sleep_pressure"]
        active_nap = _ep(
            "active-nap",
            start=t_nap_start,
            end=t_nap_start,
            kind="nap",
            state=State.ACTIVE,
            base=480,
            target=25,
            slept=0,
            quality=(75, 85),
        )
        at_start = sleep_profile((woke, active_nap), workload_score=80, now=t_nap_start)["sleep_pressure"]
        at_mid = sleep_profile((woke, active_nap), workload_score=80, now=t_nap_mid)["sleep_pressure"]
        at_end_active = sleep_profile((woke, active_nap), workload_score=80, now=t_nap_end)["sleep_pressure"]
        completed_nap = _ep(
            "active-nap",
            start=t_nap_start,
            end=t_nap_end,
            kind="nap",
            state=State.COMPLETED,
            base=480,
            target=25,
            slept=25,
            quality=(75, 85),
        )
        after_nap = sleep_profile((woke, completed_nap), workload_score=80, now=t_nap_end)["sleep_pressure"]
        self.assertEqual(at_start, before_nap)
        self.assertGreater(at_mid, 0)
        self.assertLessEqual(at_mid, at_start)
        self.assertLess(at_end_active, before_nap)
        self.assertEqual(after_nap, at_end_active)


class WorkloadRecoveryAndActiveChatSleepIntegrationTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
    async def _enable_calendar(self):
        self.grant(self.important, self.task_context.scope, "calendar.read")
        self.grant(self.important, self.task_context.scope, "calendar.write")
        from companion_v2.role_work.state.management import StateManagement

        state_mgr = StateManagement(self.app, self.task_context)
        st = state_mgr.status(self.core).unwrap()
        res = state_mgr.command(
            self.core,
            {
                "action": "configure",
                "operation_key": "enable-cal-workload",
                "edit_token": st["edit_token"],
                "role_edit_token": st["role_edit_token"],
                "changes": {"calendar_enabled": True},
            },
        )
        self.assertTrue(res.is_success, res)

    def _create_calendar_plan(self, identifier: str, *, start: datetime, minutes: int):
        return self.app.calendar.command(
            self.task_context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key="create-" + identifier,
            data={
                "kind": "role_plan",
                "title": identifier,
                "detail": identifier,
                "schedule": json.loads(encode(Schedule(start, "Asia/Shanghai"))),
                "duration_minutes": minutes,
                "presence": "忙碌中",
            },
        )

    def _insert_native_observations(
        self,
        *,
        scope_kind: str,
        count: int,
        at: datetime,
        prefix: str,
        step_seconds: int = 10,
    ):
        NativeConversationObservations(self.app.messages)
        scope = self.task_context.scope
        role_id = self.task_context.role_binding.role.subject_id
        rb_json = json.dumps(
            {
                "role": {"subject_id": role_id},
                "scope": {
                    "bot_id": scope.bot_id,
                    "installation_id": scope.installation_id,
                    "kind": scope_kind,
                },
            }
        )
        ctx_key = self.task_context.key if scope_kind == "private" else f"group-ctx-{prefix}"
        ctx_json = json.dumps({"role_binding": json.loads(rb_json)})
        with self.runtime.transaction() as conn:
            for idx in range(count):
                ts = stamp(at + timedelta(seconds=idx * step_seconds))
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, ?, 'm', 'c', ?, ?, 'input', 'input_observed', ?, '{}', 'h', ?, ?, ?, ?, '')""",
                    (
                        f"{prefix}-obs-{idx}",
                        ctx_key,
                        f"{prefix}-turn-{idx}",
                        f"{prefix}-ev-{idx}",
                        ctx_json,
                        ts,
                        ts,
                        scope_kind,
                        rb_json,
                    ),
                )

    def _insert_native_turn(
        self,
        *,
        turn_id: str,
        scope_kind: str,
        generation_state: str,
        observed_at: datetime,
        phase_at: datetime | None = None,
        last_sent_at: datetime | None = None,
    ):
        NativeConversationTurns(self.runtime)
        scope = self.task_context.scope
        role_id = self.task_context.role_binding.role.subject_id
        rb_json = json.dumps(
            {
                "role": {"subject_id": role_id},
                "scope": {
                    "bot_id": scope.bot_id,
                    "installation_id": scope.installation_id,
                    "kind": scope_kind,
                },
            }
        )
        ctx_key = self.task_context.key if scope_kind == "private" else f"group-ctx-{turn_id}"
        ctx_json = json.dumps({"role_binding": json.loads(rb_json)})
        obs_s = stamp(observed_at)
        phase_s = stamp(phase_at or observed_at)
        sent_s = stamp(last_sent_at) if last_sent_at is not None else None
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_turns
                (turn_id, context_key, context_json, role_instruction, input_observation_id,
                 observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                VALUES (?, ?, ?, 'inst', NULL, ?, ?, ?, ?, ?, ?, '')""",
                (turn_id, ctx_key, ctx_json, obs_s, generation_state, phase_s, sent_s, scope_kind, rb_json),
            )

    async def test_heavy_yesterday_chat_recovers_after_night_sleep_instead_of_pinning_100(self):
        await self.setup_life()
        await self._enable_calendar()
        # Legacy 4-channel carryover regression (private 40 + calendar 24 + group 18 -> ~80).
        await self.configure(homeostasis_enabled=False)
        clock = self.app.role_state.body_clock
        routine = self.manager.life

        # Heavy yesterday (2026-12-28 16:00-23:30 CST): 120 private msgs + 7h calendar + 80 group turns.
        self._create_calendar_plan("yest-work-1", start=datetime(2026, 12, 28, 16, 0, tzinfo=SHANGHAI), minutes=240)
        self._create_calendar_plan("yest-work-2", start=datetime(2026, 12, 28, 20, 30, tzinfo=SHANGHAI), minutes=180)
        self._insert_native_observations(
            scope_kind="private",
            count=120,
            at=datetime(2026, 12, 28, 19, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
            prefix="yest-priv",
        )
        self._insert_native_observations(
            scope_kind="group",
            count=80,
            at=datetime(2026, 12, 28, 18, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
            prefix="yest-grp",
        )

        # Before bedtime (2026-12-29 00:30 CST): workload is genuinely high (~80, not blown past cap).
        t_bed = datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed - self.clock.now())
        wl_bed = clock.workload(self.task_context, now=t_bed)
        self.assertGreaterEqual(wl_bed, 75)
        self.assertLessEqual(wl_bed, 85)

        # Complete an 8h healthy night sleep (00:30 -> 08:30 CST).
        night = routine.start_sleep("daily-sleep-2026-12-29", 480, sleep_kind="night")
        t_wake = datetime(2026, 12, 29, 8, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_wake - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(night.activity_id)

        # Right after waking up (08:35 CST): workload MUST have recovered sharply (never pinned at 100/100!).
        t_morning = t_wake + timedelta(minutes=5)
        wl_morning = clock.workload(self.task_context, now=t_morning)
        self.assertLessEqual(wl_morning, 35, f"expected post-sleep workload recovery, got {wl_morning}")

        # By 15:56 CST after moderate afternoon chat (25 private msgs + 3h calendar):
        # still well below 100/100 and leaves healthy headroom!
        self._create_calendar_plan("today-study", start=datetime(2026, 12, 29, 10, 0, tzinfo=SHANGHAI), minutes=180)
        self._insert_native_observations(
            scope_kind="private",
            count=25,
            at=datetime(2026, 12, 29, 13, 0, tzinfo=SHANGHAI).astimezone(timezone.utc),
            prefix="today-priv",
        )
        t_1556 = datetime(2026, 12, 29, 15, 56, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_1556 - self.clock.now())
        wl_1556 = clock.workload(self.task_context, now=t_1556)
        self.assertLess(wl_1556, 70, f"expected healthy afternoon workload, got {wl_1556}")
        await self.settle()

    async def test_auto_nap_defers_during_active_private_chat_in_both_runtime_and_tick_offload(self):
        await self.setup_life()
        clock = self.app.role_state.body_clock
        routine = self.manager.life

        # Seed a short night (woke at 07:30 CST with 180m sleep debt) so nap_ready() is True at 15:30 CST.
        t_bed = datetime(2026, 12, 29, 2, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed - self.clock.now())
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        short_night = routine.start_sleep("daily-sleep-2026-12-29", 480, sleep_kind="night")
        t_wake = datetime(2026, 12, 29, 7, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_wake - self.clock.now())
        routine.wake(
            short_night.activity_id,
            expected_revision=short_night.revision,
            operation_id="wake-short-night-nap-test",
        )
        routine._dreams.add(short_night.activity_id)

        # Jump to 15:20 CST (inside 11:00-16:00 nap window; nap_ready is True).
        t_chat = datetime(2026, 12, 29, 15, 20, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_chat - self.clock.now())
        self.assertTrue(nap_ready(clock.profile(self.task_context, now=t_chat), local_minutes=15 * 60 + 20))

        # 1) User just finished a private chat exchange 2 minutes ago -> BOTH advance() and tick_offload MUST NOT nap!
        self._insert_native_turn(
            turn_id="priv-mid-chat-1",
            scope_kind="private",
            generation_state="completed",
            observed_at=t_chat - timedelta(minutes=3),
            phase_at=t_chat - timedelta(minutes=2),
            last_sent_at=t_chat - timedelta(minutes=2),
        )
        routine.advance()
        await advance_life_runtime_async(self.app.life_runtime)
        self.assertEqual(clock.active(self.task_context, "sleep"), ())

        # 2) Even after quiet gap passes for private chat, an active IN-FLIGHT private turn STILL blocks nap!
        t_inflight = t_chat + timedelta(minutes=ACTIVE_CHAT_SLEEP_QUIET_MINUTES + 1)
        self.clock.advance(t_inflight - self.clock.now())
        self._insert_native_turn(
            turn_id="priv-inflight-2",
            scope_kind="private",
            generation_state="running",
            observed_at=t_inflight - timedelta(seconds=15),
            phase_at=t_inflight - timedelta(seconds=5),
        )
        routine.advance()
        await advance_life_runtime_async(self.app.life_runtime)
        self.assertEqual(clock.active(self.task_context, "sleep"), ())

        # Mark that turn completed, advance past quiet gap, and inject a fresh GROUP turn 1 minute ago:
        # Group traffic MUST NOT block private nap; tick_offload starts nap with natural title "午间小憩"!
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE conversation_native_turns SET generation_state = 'completed', phase_at = ?, last_sent_at = ? WHERE turn_id = ?",
                (stamp(t_inflight), stamp(t_inflight), "priv-inflight-2"),
            )
        t_quiet = t_inflight + timedelta(minutes=ACTIVE_CHAT_SLEEP_QUIET_MINUTES + 1)
        self.clock.advance(t_quiet - self.clock.now())
        self._insert_native_turn(
            turn_id="grp-noisy-1",
            scope_kind="group",
            generation_state="running",
            observed_at=t_quiet - timedelta(seconds=30),
            phase_at=t_quiet - timedelta(seconds=10),
        )
        await advance_life_runtime_async(self.app.life_runtime)
        active = clock.active(self.task_context, "sleep")
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].sleep.kind, "nap")
        self.assertEqual(active[0].description, "午间小憩")
        await self.settle()

    async def test_auto_night_sleep_defers_mid_chat_preserves_schedule_and_manual_sleep_unaffected(self):
        await self.setup_life()
        clock = self.app.role_state.body_clock
        routine = self.manager.life

        t_pre = datetime(2026, 12, 29, 0, 20, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_pre - self.clock.now())
        await self.configure(
            sleep_enabled=True,
            sleep_time="00:30",
            sleep_timezone="Asia/Shanghai",
            sleep_variation_minutes=0,
            sleep_window_minutes=120,
            sleep_minutes=480,
        )
        routine.refresh()
        due = datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.assertEqual(routine._next_sleep, due)

        # User is chatting at 00:28 CST -> at 00:30 CST bedtime, night sleep defers cleanly without skipping tonight!
        self._insert_native_turn(
            turn_id="night-chat-1",
            scope_kind="private",
            generation_state="completed",
            observed_at=due - timedelta(minutes=2),
            phase_at=due - timedelta(minutes=1),
            last_sent_at=due - timedelta(minutes=1),
        )
        self.clock.advance(due - self.clock.now())
        self.assertFalse(routine._start_due_night_sleep(due))
        self.assertEqual(clock.active(self.task_context, "sleep"), ())
        self.assertEqual(routine._next_sleep, due)

        # Once chat goes quiet (> ACTIVE_CHAT_SLEEP_QUIET_MINUTES), night sleep starts cleanly even if group is active.
        t_after_quiet = due + timedelta(minutes=ACTIVE_CHAT_SLEEP_QUIET_MINUTES + 1)
        self.clock.advance(t_after_quiet - self.clock.now())
        self._insert_native_turn(
            turn_id="night-group-noise",
            scope_kind="group",
            generation_state="running",
            observed_at=t_after_quiet - timedelta(seconds=20),
            phase_at=t_after_quiet - timedelta(seconds=5),
        )
        self.assertTrue(routine._start_due_night_sleep(t_after_quiet))
        active = clock.active(self.task_context, "sleep")
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].sleep.kind, "night")
        await self.settle()

    async def test_manual_sleep_ignores_recent_chat_and_resume_due_respects_inflight_private_turn(self):
        await self.setup_life()
        clock = self.app.role_state.body_clock
        routine = self.manager.life

        t0 = datetime(2026, 12, 29, 1, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t0 - self.clock.now())
        # User literally just chatted 10s ago -> explicit manual sleep STILL succeeds immediately!
        self._insert_native_turn(
            turn_id="manual-chat-1",
            scope_kind="private",
            generation_state="completed",
            observed_at=t0 - timedelta(seconds=10),
            phase_at=t0 - timedelta(seconds=5),
            last_sent_at=t0 - timedelta(seconds=5),
        )
        manual = routine.start_sleep("manual-now", 240, sleep_kind="manual")
        self.assertIs(manual.state, State.ACTIVE)

        # Interrupt sleep after 30m with 30m grace; at wake_until while a private turn is IN FLIGHT,
        # resume_due must NOT flip PAUSED -> ACTIVE mid-reply!
        t_intr = t0 + timedelta(minutes=30)
        self.clock.advance(t_intr - self.clock.now())
        paused = clock.interrupt(self.task_context, manual.activity_id, observed_at=t_intr, grace_minutes=30)
        self.assertIs(paused.state, State.PAUSED)

        t_due_resume = t_intr + timedelta(minutes=30)
        self.clock.advance(t_due_resume - self.clock.now())
        self._insert_native_turn(
            turn_id="resume-inflight-1",
            scope_kind="private",
            generation_state="running",
            observed_at=t_due_resume - timedelta(seconds=10),
            phase_at=t_due_resume - timedelta(seconds=2),
        )
        self.assertEqual(clock.resume_due(self.task_context, observed_at=t_due_resume), ())
        self.assertIs(routine.activity(manual.activity_id).state, State.PAUSED)

        # Once the in-flight private turn finishes, resume_due resumes sleep cleanly!
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE conversation_native_turns SET generation_state = 'completed', phase_at = ? WHERE turn_id = ?",
                (stamp(t_due_resume + timedelta(seconds=5)), "resume-inflight-1"),
            )
        resumed = clock.resume_due(self.task_context, observed_at=t_due_resume + timedelta(seconds=10))
        self.assertEqual(len(resumed), 1)
        self.assertIs(resumed[0].state, State.ACTIVE)
        await self.settle()

    async def test_chat_active_for_nap_handles_missing_native_sends_table(self):
        """Regression: chat_active_for_nap must not crash when conversation_native_sends is absent."""
        from companion_v2.conversation.native_observations import NativeConversationObservations

        await self.setup_life()
        clock = self.app.role_state.body_clock
        now = datetime(2026, 12, 29, 13, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        # Create native observations schema, insert rows, then drop conversation_native_sends & its triggers to emulate a legacy DB.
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
                   VALUES ('legacy-db-old', ?, 'm', 'c', 't-old', 'e-old', 'input', 'input_observed', ?, '{}', 'h', ?)""",
                (self.task_context.key, encode(self.task_context), old_ts),
            )

        # Must return False cleanly without sqlite3.OperationalError: no such table.
        self.assertFalse(clock.chat_active_for_nap(self.task_context, now=now))

        # A recent private observation within 10 minutes must still be detected without conversation_native_sends.
        recent_ts = stamp(now - timedelta(minutes=3))
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_observations
                   (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                    kind, delivery_state, context_json, source_json, content_hash, observed_at,
                    scope_kind, role_binding_key)
                   VALUES ('legacy-db-recent', ?, 'm', 'c', 't-new', 'e-new', 'input', 'input_observed', ?, '{}', 'h', ?,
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

    def test_modified_domain_modules_have_zero_host_imports(self):
        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "companion_v2/role_work/life/physiology.py",
            "companion_v2/role_work/life/body_clock.py",
            "companion_v2/role_work/life/runtime.py",
            "companion_v2/host/tick_offload.py",
        ):
            tree = ast.parse((repo_root / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{rel} imports forbidden host module {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{rel} imports forbidden host module {node.module}",
                    )


if __name__ == "__main__":
    unittest.main()
