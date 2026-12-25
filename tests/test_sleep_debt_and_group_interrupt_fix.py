"""Comprehensive regression tests for the sleep-debt ratchet & group-interrupt fix.

Covers:
1. Group-chat replies and group_repeat '+1' observations never interrupt, pause,
   or early-complete a private night sleep (CoreReplyObservations,
   coordinate_active_reply_wakeup, RoleBodyClock.interrupt).
2. Realistic 7-night group-interrupted sequence keeps sleep debt at 0.
3. Manual sleep semantics (120m / 90m / early-woken 480m / 5m brief-abort) can
   only reduce (never inflate) sleep debt.
4. 14-day rolling sleep horizon, natural circadian elapsed-day decay, healthy-night
   residual dissipation (>= 30%), and <= 5m Zeno snap-to-zero.
5. Acute sleep-pressure debt cap (min(30.0, debt * 0.08)) prevents instant 0 -> 100
   danger spike on wake.
6. Tightened _SUSTAINED_WAKE_MIN_SLEPT_RATIO (0.75) avoids premature 55%-slept lock-in.
7. Sibling fixes: CANCELLED sleeps skipped in latest(), short PAUSED sleeps do not
   overwrite latest_major, frame_active_sleep_state preserves body_clock slept_minutes,
   RoleStateService.read passes now=at, and sleep_schedule_status separates
   active_wake_at (sleeping only) from pause_wake_until (interrupted).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_observations import CoreReplyObservations
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import (
    AudienceRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
)
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)
from companion_v2.role_work.life.coordinator import (
    _SUSTAINED_WAKE_MIN_SLEPT_RATIO,
    _should_finish_sleep_on_wakeup,
)
from companion_v2.role_work.life import rest_gate
from companion_v2.role_work.life.physiology import (
    SLEEP_DEBT_HEALTHY_NIGHT_DECAY,
    SLEEP_DEBT_HORIZON_DAYS,
    SLEEP_PRESSURE_DEBT_MAX,
    sleep_profile,
    sleep_quality_range,
)
from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt
from companion_v2.role_work.state.service import frame_active_sleep_state
from tests.test_role_state import StateFixture


NOW = datetime(2026, 12, 25, 0, 30, tzinfo=timezone.utc)


def _ep(
    identifier: str,
    *,
    start: datetime,
    end: datetime | None = None,
    kind: str = "night",
    state: State = State.COMPLETED,
    base: int = 480,
    target: int = 480,
    slept: float = 480,
    quality: tuple[int, int] = (84, 94),
    workload: int = 0,
    interruptions: int = 0,
    early: int = 0,
):
    end_at = end if end is not None else start + timedelta(minutes=max(1, target))
    receipt = RoleSleepReceipt(
        kind=kind,
        base_need_minutes=base,
        target_minutes=target,
        slept_seconds=round(slept * 60),
        workload_score=workload,
        quality_min=quality[0],
        quality_max=quality[1],
        interruptions=interruptions,
        early_interruptions=early,
    )
    return NS(
        activity_id=identifier,
        started_at=start,
        updated_at=end_at,
        state=state,
        sleep=receipt,
        work=NS(due_at=start + timedelta(minutes=target)),
    )


def _make_group_context(private_ctx: TaskContext, group_id: str = "group-night-1") -> TaskContext:
    group_scope = ScopeRef(
        private_ctx.scope.installation_id,
        private_ctx.scope.platform,
        ScopeKind.GROUP,
        group_id,
        private_ctx.scope.bot_id,
        private_ctx.scope.account_id,
        f"conv-{group_id}",
        f"sess-{group_id}",
    )
    return TaskContext(
        private_ctx.actor,
        RoleBinding(group_scope, private_ctx.role_binding.role, 1),
        AudienceRef(group_scope, (private_ctx.actor.subject,)),
    )


class PureSleepPhysiologyDebtAndDecayTests(unittest.TestCase):
    def test_manual_sleep_120m_and_90m_never_inflate_debt_and_reduce_existing_debt(self):
        # Starting from zero debt: two 120m manual sleeps + a 90m manual sleep MUST keep debt at 0.
        m1 = _ep("m-120-a", start=NOW - timedelta(hours=10), kind="manual", base=480, target=120, slept=120)
        m2 = _ep("m-120-b", start=NOW - timedelta(hours=6), kind="manual", base=480, target=120, slept=120)
        m3 = _ep("m-90", start=NOW - timedelta(hours=3), kind="manual", base=480, target=90, slept=90)
        prof_zero = sleep_profile((m1, m2, m3), workload_score=0, now=NOW)
        self.assertEqual(prof_zero["sleep_debt_minutes"], 0)

        # Starting from 240m debt: a 120m manual catch-up sleep (quality 0.89) strictly reduces debt.
        short_night = _ep("short", start=NOW - timedelta(days=1), kind="night", base=480, target=480, slept=240)
        catchup = _ep("m-catchup", start=NOW - timedelta(hours=4), kind="manual", base=480, target=120, slept=120, quality=(88, 90))
        before = sleep_profile((short_night,), workload_score=0, now=NOW)
        after = sleep_profile((short_night, catchup), workload_score=0, now=NOW)
        self.assertEqual(before["sleep_debt_minutes"], 240)
        self.assertLess(after["sleep_debt_minutes"], before["sleep_debt_minutes"])
        # Expected ~240 - 120 * 0.89 * 0.5 = 186.6 -> 187
        self.assertAlmostEqual(after["sleep_debt_minutes"], 187, delta=2)

        # Early-woken 480m manual sleep (slept 90m) also reduces rather than adding +390m debt.
        early_manual = _ep("m-early", start=NOW - timedelta(hours=3), kind="manual", base=480, target=480, slept=90, quality=(85, 85))
        after_early = sleep_profile((short_night, early_manual), workload_score=0, now=NOW)
        self.assertLess(after_early["sleep_debt_minutes"], before["sleep_debt_minutes"])

    def test_14_day_rolling_horizon_elapsed_day_decay_healthy_night_dissipation_and_zeno_snap(self):
        # 1. Episodes older than 14 days do NOT contribute to current debt.
        ancient_short = _ep(
            "ancient",
            start=NOW - timedelta(days=SLEEP_DEBT_HORIZON_DAYS + 2),
            end=NOW - timedelta(days=SLEEP_DEBT_HORIZON_DAYS + 1, hours=16),
            slept=180,
        )
        ancient_prof = sleep_profile((ancient_short,), workload_score=0, now=NOW)
        self.assertEqual(ancient_prof["sleep_debt_minutes"], 0)

        # 2. Healthy completed night (slept >= 90% base) dissipates >= 30% of residual debt.
        bad_night = _ep("bad", start=NOW - timedelta(days=2), slept=240)
        normal_night = _ep("normal", start=NOW - timedelta(days=1), slept=480)
        after_bad = sleep_profile((bad_night,), workload_score=0, now=NOW)["sleep_debt_minutes"]
        after_normal = sleep_profile((bad_night, normal_night), workload_score=0, now=NOW)["sleep_debt_minutes"]
        self.assertEqual(after_bad, 240)
        self.assertLessEqual(after_normal, round(240 * (1.0 - SLEEP_DEBT_HEALTHY_NIGHT_DECAY)))

        # 3. Natural circadian decay across multi-day elapsed gaps.
        five_days_ago = _ep("gap-bad", start=NOW - timedelta(days=5), end=NOW - timedelta(days=5) + timedelta(hours=4), slept=240)
        decayed = sleep_profile((five_days_ago,), workload_score=0, now=NOW)["sleep_debt_minutes"]
        self.assertLess(decayed, 200)
        self.assertGreater(decayed, 0)

        # 4. Zeno trap elimination: 1m..5m residual debt snaps cleanly to 0.
        tiny_short = _ep("tiny", start=NOW - timedelta(days=2), slept=479)
        self.assertEqual(sleep_profile((tiny_short,), workload_score=0, now=NOW)["sleep_debt_minutes"], 0)

        # Even a larger debt converges all the way to exact 0 after healthy nights (never stuck at 1m).
        chain = [_ep("d0", start=NOW - timedelta(days=12), slept=360)]
        for offset in range(11, 0, -1):
            chain.append(_ep(f"d-{offset}", start=NOW - timedelta(days=offset), slept=480))
        self.assertEqual(sleep_profile(chain, workload_score=0, now=NOW)["sleep_debt_minutes"], 0)

    def test_sleep_pressure_debt_contribution_is_capped_and_never_snaps_to_100_on_wake(self):
        # Accumulate max 720m debt over 3 severe short nights, then wake at awake_minutes == 0.
        n1 = _ep("s1", start=NOW - timedelta(days=3), end=NOW - timedelta(days=3) + timedelta(hours=4), slept=200)
        n2 = _ep("s2", start=NOW - timedelta(days=2), end=NOW - timedelta(days=2) + timedelta(hours=4), slept=200)
        n3 = _ep("s3", start=NOW - timedelta(hours=4), end=NOW, slept=200)
        woke = sleep_profile((n1, n2, n3), workload_score=0, now=NOW)
        self.assertEqual(woke["awake_minutes"], 0)
        self.assertEqual(woke["sleep_debt_minutes"], 720)
        self.assertLessEqual(woke["sleep_pressure"], int(SLEEP_PRESSURE_DEBT_MAX))
        self.assertEqual(woke["sleep_pressure"], 30)

    def test_short_paused_sleep_does_not_overwrite_latest_major_or_drop_pressure_to_zero(self):
        # Woke yesterday at 08:30 (16h ago -> awake_minutes = 960, pressure = 64).
        yesterday = _ep("yest", start=NOW - timedelta(hours=24), end=NOW - timedelta(hours=16), slept=480)
        # Tonight started sleeping 15m ago, interrupted after 10m -> PAUSED with only 10m slept.
        paused_short = _ep(
            "tonight-paused",
            start=NOW - timedelta(minutes=15),
            end=NOW - timedelta(minutes=5),
            state=State.PAUSED,
            slept=10,
            interruptions=1,
        )
        prof = sleep_profile((yesterday, paused_short), workload_score=0, now=NOW)
        self.assertGreaterEqual(prof["awake_minutes"], 900)
        self.assertGreaterEqual(prof["sleep_pressure"], 60)

    def test_sustained_wake_min_slept_ratio_tightened_to_075(self):
        self.assertEqual(_SUSTAINED_WAKE_MIN_SLEPT_RATIO, 0.75)
        start = NOW - timedelta(minutes=360)  # 75% wall elapsed on 480m target
        # 60% slept (288m) with 2 interruptions: previously prematurely completed; now MUST NOT finish!
        mid_60 = _ep(
            "mid-60",
            start=start,
            end=start + timedelta(minutes=288),
            state=State.PAUSED,
            base=480,
            target=480,
            slept=288,
            interruptions=2,
        )
        self.assertFalse(_should_finish_sleep_on_wakeup(mid_60, NOW, explicit_awake=False))

        # 76% slept (365m) with 2 interruptions and >= 70% wall elapsed: completes cleanly.
        mid_76 = _ep(
            "mid-76",
            start=start,
            end=start + timedelta(minutes=365),
            state=State.PAUSED,
            base=480,
            target=480,
            slept=365,
            interruptions=2,
        )
        self.assertTrue(_should_finish_sleep_on_wakeup(mid_76, NOW, explicit_awake=False))

    def test_issue_1559_exact_four_episode_repro_reduces_debt_and_bounds_pressure(self):
        # Exact sequence from issue #1559 (UTC+8 converted to UTC):
        # 1) 12-22 23:38 night   target=525 base=510 slept=713.7m intr=0/0 workload=72
        # 2) 12-23 23:38 night   target=540 base=510 slept=63.6m  intr=2/2 workload=100
        # 3) 12-24 12:46 manual  target=300 base=510 slept=316.6m intr=0/0 workload=100
        # 4) 12-24 21:32 manual  target=630 base=630 slept=633.1m intr=0/0 workload=74
        ep1 = _ep(
            "daily-sleep-2026-12-22",
            start=datetime(2026, 12, 22, 15, 38, tzinfo=timezone.utc),
            end=datetime(2026, 12, 23, 3, 31, 42, tzinfo=timezone.utc),
            kind="night",
            base=510,
            target=525,
            slept=713.7,
            quality=sleep_quality_range(72, 0),
            workload=72,
        )
        ep2 = _ep(
            "daily-sleep-2026-12-23",
            start=datetime(2026, 12, 23, 15, 38, tzinfo=timezone.utc),
            end=datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc),
            kind="night",
            base=510,
            target=540,
            slept=63.6,
            quality=sleep_quality_range(100, 0, 2, 2),
            workload=100,
            interruptions=2,
            early=2,
        )
        after_ep2 = sleep_profile((ep1, ep2), workload_score=100, now=ep2.updated_at)
        self.assertEqual(after_ep2["sleep_debt_minutes"], 446)

        # Row 3: 12-24 12:46 manual 300m (slept 316.6m, base=510) MUST reduce debt (never inflate to 640m!).
        ep3 = _ep(
            "life-command-1224-1246",
            start=datetime(2026, 12, 24, 4, 46, tzinfo=timezone.utc),
            end=datetime(2026, 12, 24, 10, 2, 36, tzinfo=timezone.utc),
            kind="manual",
            base=510,
            target=300,
            slept=316.6,
            quality=sleep_quality_range(100, after_ep2["sleep_debt_minutes"]),
            workload=100,
        )
        after_ep3 = sleep_profile((ep1, ep2, ep3), workload_score=100, now=ep3.updated_at)
        self.assertLess(after_ep3["sleep_debt_minutes"], after_ep2["sleep_debt_minutes"] - 90)

        # Row 4: 12-24 21:32 manual 630m (slept 633.1m, even with legacy inflated base=630)
        # MUST keep reducing debt substantially and NEVER pin post-wake sleep_pressure at 100/100!
        ep4 = _ep(
            "life-command-1224-2132",
            start=datetime(2026, 12, 24, 13, 32, tzinfo=timezone.utc),
            end=datetime(2026, 12, 25, 0, 5, 6, tzinfo=timezone.utc),
            kind="manual",
            base=630,
            target=630,
            slept=633.1,
            quality=sleep_quality_range(74, after_ep3["sleep_debt_minutes"]),
            workload=74,
        )
        after_ep4 = sleep_profile((ep1, ep2, ep3, ep4), workload_score=74, now=ep4.updated_at)
        self.assertLess(after_ep4["sleep_debt_minutes"], after_ep3["sleep_debt_minutes"] - 80)
        self.assertLess(after_ep4["sleep_debt_minutes"], 260)
        self.assertLess(after_ep4["sleep_pressure"], 40)

    def test_frame_active_sleep_state_preserves_credited_slept_minutes_and_falls_back_when_absent(self):
        started = datetime(2026, 12, 24, 16, 33, tzinfo=timezone.utc)
        at = started + timedelta(minutes=468)
        base_result = {
            "updated_at": (started - timedelta(minutes=10)).isoformat(),
            "values": {"sleep": "准备睡", "busy": "看书", "mood": "平静"},
        }
        # 1. Credited slept_minutes=338 from body_clock.read() MUST be preserved (not overwritten with 468).
        body_sleep = {
            "state": "sleeping",
            "started_at": started.isoformat(),
            "planned_wake_at": (started + timedelta(minutes=600)).isoformat(),
            "slept_minutes": 338,
        }
        _, framed = frame_active_sleep_state(base_result, body_sleep, at=at)
        self.assertEqual(framed["slept_minutes"], 338)
        self.assertIn("5小时38分钟", framed["sleep_progress_note"])

        # 2. When slept_minutes is absent, gracefully fall back to wall-clock (468m).
        legacy_sleep = {
            "state": "sleeping",
            "started_at": started.isoformat(),
            "planned_wake_at": (started + timedelta(minutes=600)).isoformat(),
        }
        _, framed_fallback = frame_active_sleep_state(base_result, legacy_sleep, at=at)
        self.assertEqual(framed_fallback["slept_minutes"], 468)


class GroupIsolationAndRuntimeSleepTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_core_reply_observations_gates_sleep_wakeup_strictly_to_private_scope(self):
        role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
        user = SubjectRef("inst-1", SubjectKind.HUMAN, "user-1")
        priv_scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "c-p", "s-p")
        grp_scope = ScopeRef("inst-1", "qq", ScopeKind.GROUP, "g-1", "bot-1", "acc-1", "c-g", "s-g")
        actor = ResolvedIdentity(
            AuthenticatedHostPrincipal("inst-1", "host-1", "qq", "u-1", "bot-1", "acc-1"),
            user,
            "bind-1",
            1,
            1,
        )
        priv_ctx = TaskContext(actor, RoleBinding(priv_scope, role, 1), AudienceRef(priv_scope, (user,)))
        grp_ctx = TaskContext(actor, RoleBinding(grp_scope, role, 1), AudienceRef(grp_scope, (user,)))

        wakeup_calls = []
        session = NS(
            now=lambda: NOW,
            authorize=lambda ctx: None,
            runtime=None,
            application=NS(messages=NS(trailing_meta_active=False), state_maintenance=NS(_input_epochs={})),
            notify_active_reply_wakeup=lambda ctx, now=None: wakeup_calls.append((ctx.scope.kind, now)),
        )
        obs = CoreReplyObservations.__new__(CoreReplyObservations)
        obs.session = session
        obs.owner = NS(capture_output=lambda *args, **kwargs: "ref-1")
        obs._pending = set()
        obs._tails = {}
        obs._intervention_latest = {}
        obs._intervention_locks = {}
        obs._intervention_tasks = set()
        obs._latest_state_delta = {}
        obs._deferred_inputs = {}
        obs._closed = False
        obs._schedule = lambda work, **kwargs: (work(), None)[1]

        # Group normal reply + group_repeat "+1": MUST NOT trigger notify_active_reply_wakeup!
        obs.output(
            {"context": grp_ctx, "turn_id": "g-turn-1", "event_id": "g-ev-1"},
            "晚上好呀",
            state="send_returned",
        )
        obs.output(
            {"context": grp_ctx, "turn_id": "g-turn-2", "event_id": "g-ev-2"},
            "+1",
            state="send_returned",
        )
        self.assertEqual(wakeup_calls, [])

        # Private reply: MUST trigger notify_active_reply_wakeup!
        obs.output(
            {"context": priv_ctx, "turn_id": "p-turn-1", "event_id": "p-ev-1"},
            "还没睡呢",
            state="send_returned",
        )
        self.assertEqual(len(wakeup_calls), 1)
        self.assertIs(wakeup_calls[0][0], ScopeKind.PRIVATE)

    async def test_seven_night_group_interrupted_sequence_keeps_debt_zero(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        group_ctx = _make_group_context(context, "group-night-7d")
        routine = app.life_runtime.bind(context, "测试角色")
        base_start = datetime(2026, 12, 18, 16, 30, tzinfo=timezone.utc)

        for day in range(7):
            night_start = base_start + timedelta(days=day)
            self.clock.set(night_start)
            act = routine.start_sleep(f"daily-sleep-2026-12-{18 + day:02d}", 480, sleep_kind="night")
            self.assertIs(act.state, State.ACTIVE)

            # Simulate 6 night group-chat replies / '+1' repeats throughout the 8h night.
            for offset_min in (30, 90, 150, 220, 310, 440):
                ping_at = night_start + timedelta(minutes=offset_min)
                self.clock.set(ping_at)
                res = app.life_runtime.notify_active_reply_wakeup(group_ctx, ping_at, reason="group_reply")
                self.assertFalse(res["transitioned"])
                self.assertEqual(res["action"], "noop")
                self.assertIsNone(
                    app.role_state.body_clock.interrupt(
                        group_ctx, act.activity_id, observed_at=ping_at, grace_minutes=30
                    )
                )

            # Natural morning wake after full 480m undisturbed private sleep.
            wake_at = night_start + timedelta(minutes=480)
            self.clock.set(wake_at)
            finished = app.role_state.body_clock.finish_due(context, allow_oversleep=False)
            self.assertEqual(len(finished), 1)
            self.assertEqual(finished[0].sleep.interruptions, 0)
            self.assertEqual(finished[0].sleep.slept_seconds, 480 * 60)

            prof = app.role_state.body_clock.profile(context, now=wake_at, sleep_enabled=True)
            self.assertEqual(prof["sleep_debt_minutes"], 0)
            self.assertEqual(prof["sleep_pressure"], 0)

    async def test_manual_brief_wake_cancels_cleanly_and_cancelled_sleep_never_sticks_interrupted(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        routine = app.life_runtime.bind(context, "测试角色")
        t0 = datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc)
        self.clock.set(t0)

        # 1. Start a 480m manual sleep and click '现在醒来' after 5m -> CANCELLED, 0 debt, not stuck interrupted!
        brief = routine.start_sleep("manual-brief-5m", 480, sleep_kind="manual")
        t_wake = t0 + timedelta(minutes=5)
        self.clock.set(t_wake)
        ended = routine.wake(brief.activity_id, expected_revision=brief.revision, operation_id="wake-brief-5m")
        self.assertIs(ended.state, State.CANCELLED)
        self.assertIsNone(app.role_state.body_clock.latest(context))
        self.assertIsNone(app.role_state.body_clock.read(context, now=t_wake))
        prof = app.role_state.body_clock.profile(context, now=t_wake, sleep_enabled=True)
        self.assertEqual(prof["sleep_debt_minutes"], 0)

        # 2. Complete a healthy night sleep, then manually start & cancel another sleep ->
        #    latest() must skip the cancelled one and read() must stay 'awake' (not 'interrupted')!
        t_night = t0 + timedelta(hours=2)
        self.clock.set(t_night)
        night = routine.start_sleep("night-ok", 480, sleep_kind="night")
        t_morning = t_night + timedelta(minutes=480)
        self.clock.set(t_morning)
        app.role_state.body_clock.finish_due(context, allow_oversleep=False)

        t_cancel_start = t_morning + timedelta(hours=3)
        self.clock.set(t_cancel_start)
        extra = routine.start_sleep("manual-cancel", 120, sleep_kind="manual")
        t_cancel = t_cancel_start + timedelta(minutes=10)
        self.clock.set(t_cancel)
        app.role_state.body_clock.finish(
            context,
            extra,
            operation_id="user-cancel-manual",
            observed_at=t_cancel,
            checkpoint="用户主动取消",
            state=State.CANCELLED,
        )
        latest = app.role_state.body_clock.latest(context)
        self.assertIsNotNone(latest)
        self.assertEqual(latest.activity_id, night.activity_id)
        body = app.role_state.body_clock.read(context, now=t_cancel)
        self.assertEqual(body["state"], "awake")

    async def test_sleep_schedule_status_separates_active_wake_at_and_pause_wake_until_and_service_passes_now(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")
        self.grant(context.actor, context.scope, "role.state.read")

        from companion_v2.role_work.life.configuration import (
            LifeConfigurationOwner,
            configuration_fields as life_config_fields,
            target_for as life_target_for,
        )

        routine = app.life_runtime.bind(context, "测试角色")
        config_snap = LifeConfigurationOwner(app.runtime).read(life_target_for(context), life_config_fields())
        t0 = datetime(2026, 12, 24, 16, 30, tzinfo=timezone.utc)
        self.clock.set(t0)
        act = routine.start_sleep("daily-sleep-2026-12-25", 480, sleep_kind="night")

        # 1. While actively sleeping: active_wake_at is set, pause_wake_until is None.
        status_sleeping = app.life_runtime.sleep_schedule_status(
            routine, config_snap, now=t0 + timedelta(minutes=30)
        )
        self.assertEqual(status_sleeping["sleep_state"], "sleeping")
        self.assertIsNotNone(status_sleeping["active_wake_at"])
        self.assertIsNone(status_sleeping["pause_wake_until"])

        # 2. After private interruption (PAUSED): active_wake_at is None, pause_wake_until is wake_until!
        t_intr = t0 + timedelta(minutes=45)
        self.clock.set(t_intr)
        res = app.life_runtime.notify_active_reply_wakeup(context, t_intr, grace_minutes=30)
        self.assertEqual(res["state"], "interrupted")
        status_paused = app.life_runtime.sleep_schedule_status(
            routine, config_snap, now=t_intr + timedelta(minutes=5)
        )
        self.assertEqual(status_paused["sleep_state"], "interrupted")
        self.assertIsNone(status_paused["active_wake_at"])
        self.assertEqual(
            datetime.fromisoformat(status_paused["pause_wake_until"]),
            t_intr + timedelta(minutes=30),
        )

        # 3. RoleStateService.read(context, at=...) forwards now=at into body_clock.read().
        seen_nows = []
        orig_read = app.role_state.body_clock.read

        def spy_read(ctx, *args, **kwargs):
            seen_nows.append(kwargs.get("now"))
            return orig_read(ctx, *args, **kwargs)

        custom_at = t_intr + timedelta(minutes=12)
        with patch.object(app.role_state.body_clock, "read", side_effect=spy_read):
            app.role_state.read(context, at=custom_at)
        self.assertEqual(seen_nows, [custom_at])

    async def test_rest_gate_deferral_ignores_group_scope_without_interrupt_or_state_write(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        routine = app.life_runtime.bind(context, "测试角色")
        t0 = datetime(2026, 12, 24, 16, 0, tzinfo=timezone.utc)
        self.clock.set(t0)
        act = routine.start_sleep("daily-sleep-rest-gate-group", 480, sleep_kind="night")
        group_ctx = _make_group_context(context, "group-rest-gate-1")

        t_msg = t0 + timedelta(minutes=25)
        self.clock.set(t_msg)
        interrupt_calls = []

        class SpyClock:
            def interrupt(self, *args, **kwargs):
                interrupt_calls.append((args, kwargs))
                return app.role_state.body_clock.interrupt(*args, **kwargs)

        # Both enable_rest_reply_simulation=False and True must short-circuit for GROUP scope!
        for sim_enabled in (False, True):
            settings = rest_gate.Settings.from_values({
                **rest_gate.DEFAULTS,
                "enable_rest_reply_simulation": sim_enabled,
                "rest_reply_probability": 0,
                "rest_reply_awake_grace_minutes": 30,
                "sleep_enabled": True,
            })
            delay = rest_gate.deferral(
                app.runtime,
                group_ctx,
                text="快醒醒",
                now=t_msg,
                event_key=f"grp-ev-{sim_enabled}",
                settings=settings,
                body_clock=SpyClock(),
            )
            self.assertEqual(delay, 0.0)

        self.assertEqual(interrupt_calls, [])
        self.assertEqual(rest_gate.document(app.runtime, group_ctx), rest_gate.empty_document())
        reloaded = app.role_life.activity(act.activity_id, owner=routine.owner)
        self.assertIs(reloaded.state, State.ACTIVE)
        self.assertEqual(reloaded.sleep.interruptions, 0)

    async def test_manual_sleep_preserves_base_need_and_evening_catchup_does_not_suppress_night_sleep(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        self.grant(context.actor, context.scope, "role.life.run")
        self.grant(context.actor, context.scope, "role.life.read")

        routine = app.life_runtime.bind(context, "测试角色")
        # 1. Even if routine.settings is None, starting a 630m manual sleep must NOT inflate base_need_minutes to 630.
        routine.settings = None
        t_start = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
        self.clock.set(t_start)
        long_manual = routine.start_sleep("manual-630-no-inflate", 630, sleep_kind="manual")
        self.assertEqual(long_manual.sleep.target_minutes, 630)
        self.assertEqual(long_manual.sleep.base_need_minutes, 480)
        self.clock.set(t_start + timedelta(minutes=5))
        routine.wake(long_manual.activity_id, expected_revision=long_manual.revision, operation_id="cancel-630")

        # 2. A 180m evening manual catch-up sleep (started at due - 3h) must NOT suppress tonight's auto night sleep,
        #    whereas a 420m manual overnight sleep DOES cover tonight's schedule.
        due_at = datetime(2026, 12, 24, 15, 30, tzinfo=timezone.utc)
        t_evening = due_at - timedelta(hours=3)
        self.clock.set(t_evening)
        evening_catchup = routine.start_sleep("manual-evening-180", 180, sleep_kind="manual")
        self.assertEqual(evening_catchup.sleep.base_need_minutes, 480)
        self.clock.set(t_evening + timedelta(minutes=180))
        app.role_state.body_clock.finish_due(context, allow_oversleep=False)
        self.assertFalse(
            app.role_state.body_clock.night_sleep_covered(
                context,
                "daily-sleep-2026-12-24",
                due_at=due_at,
                window_minutes=120,
                sleep_minutes=480,
            )
        )

        self.clock.set(due_at + timedelta(minutes=5))
        overnight_manual = routine.start_sleep("manual-overnight-420", 420, sleep_kind="manual")
        self.assertTrue(
            app.role_state.body_clock.night_sleep_covered(
                context,
                "daily-sleep-2026-12-24",
                due_at=due_at,
                window_minutes=120,
                sleep_minutes=480,
            )
        )
        self.assertEqual(overnight_manual.sleep.base_need_minutes, 480)


if __name__ == "__main__":
    unittest.main()
