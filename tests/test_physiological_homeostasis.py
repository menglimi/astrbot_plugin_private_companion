"""Comprehensive mathematical, scenario (S1-S5), and end-to-end integration tests
for the dual-track physiological homeostasis engine (homeostasis.py).

Verifies:
1. Sampling-frequency / step-size invariance (< 1e-12, both linear and elastic Riccati ODE).
2. Global boundedness in [0, 100], elastic half-life anti-stall, and NaN/Inf immunity.
3. Anti-spam & anti-eviction invariants: 100-300 rounds of `soothing` strictly capped <= 18%/h
   (and 100 CEP leisure events strictly capped <= 25%/h), without evicting prior taxing tags.
4. Global Lyapunov stability (zero oscillation), sweep-line temporal causality, and 500-trial
   randomized monotonicity across rest, nap, and sleep segments.
5. Real-world scenarios S1-S5 (including healthy-engagement sleep quality bonus,
   200-bubble burst immunity, and dramatic recovery after nap + walk + soothing).
6. Downstream fixes: night_sleep_ready single-charge workload, smooth recommended_sleep_minutes,
   bimodal Borbely-SAFTE afternoon dip, and unified energy reservoir idle decay.
7. End-to-end SQLite integration: continuous 24h multi-sleep timeline, merged private turns,
   calendar activity_kind/outing_kind effort-vs-recovery split, <pc_meta>.state_delta.chat_load
   piggyback, CEP v2.5 ActivityEventBus hook, mood tide, legacy index auto-upgrade, and
   zero astrbot imports across domain modules.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.cep.events import ActivityEventBus, ActivityInteractionEvent
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.static_contract import SLIM_TRAILING_META_RULE
from companion_v2.conversation.trailing_meta import (
    CHAT_LOAD_LEVELS,
    TRAILING_META_STATIC_INSTRUCTION,
    extract_trailing_meta,
)
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.references.service import owner_key as references_owner_key
from companion_v2.role_work.life.configuration import (
    DEFAULTS as LIFE_DEFAULTS,
    ROLE_SHARED_LIFE_FIELDS,
    configuration_fields as life_configuration_fields,
)
from companion_v2.role_work.life.homeostasis import (
    CO_REGULATION_HOURLY_CAP,
    CO_REGULATION_TURN_DOSE,
    LEISURE_HOURLY_CAP,
    HomeostasisConfig,
    HomeostasisEvent,
    MoodTide,
    afternoon_dip_propensity,
    apply_bounded_recovery,
    apply_idle_homeostasis_decay,
    bimodal_circadian_alertness,
    classify_calendar_activity,
    classify_shared_activity,
    compute_borbely_episode_pressure,
    compute_mood_tide,
    derive_energy_attractor,
    dual_track_sleep_quality_range,
    elastic_relaxation_rate,
    engagement_sleep_quality_bonus,
    evaluate_homeostasis_snapshot,
    evolve_borbely_sleep_pressure,
    evolve_engagement_interval,
    evolve_strain_interval,
    fold_private_bubble_turns,
    integrate_homeostasis_timeline,
    integrate_homeostasis_timeline_detailed,
    make_cep_activity_homeostasis_hook,
    nap_propensity,
    read_chat_load_signals,
    record_chat_load_signal,
    smooth_workload_sleep_extension,
)
from companion_v2.role_work.life.physiology import (
    nap_ready,
    night_sleep_ready,
    recommended_sleep_minutes,
    sleep_quality_range,
)
from companion_v2.role_work.shared_activity_seed import (
    build_together_diary_seed,
    record_shared_activity_diary_seed,
)
from companion_v2.role_work.state.ownership import role_owner
from tests.test_role_life_runtime import LifeFixture


SHANGHAI = ZoneInfo("Asia/Shanghai")
REPO_ROOT = Path(__file__).resolve().parents[1]


class HomeostasisMathematicalPropertiesTests(unittest.TestCase):
    def test_step_size_invariance_linear_and_elastic_riccati_under_1e_12(self):
        # 1) Linear regime (A0=80, A_eq=10, lambda=0.15/h, T=6h).
        one_step_lin = evolve_strain_interval(
            80.0, 6.0, input_rate=1.5, recovery_rate=0.08, base_rate=0.07, elasticity=0.0
        )
        iter_lin = 80.0
        for _ in range(360):
            iter_lin = evolve_strain_interval(
                iter_lin, 1.0 / 60.0, input_rate=1.5, recovery_rate=0.08, base_rate=0.07, elasticity=0.0
            )
        self.assertLess(abs(one_step_lin - iter_lin), 1e-12)

        # 2) Nonlinear elastic Riccati regime (elasticity=0.80): pure decay, driven, and active recovery.
        for a0, u, rec, tide in (
            (85.0, 0.0, 0.0, 1.0),
            (80.0, 3.2, 0.12, 1.20),
            (15.0, 12.5, 0.0, 0.90),
            (98.0, 0.0, 0.35, 1.25),
        ):
            with self.subTest(a0=a0, u=u, rec=rec, tide=tide):
                direct = evolve_strain_interval(
                    a0, 6.0, input_rate=u, recovery_rate=rec, elasticity=0.80, tide_multiplier=tide
                )
                stepped = a0
                for _ in range(360):
                    stepped = evolve_strain_interval(
                        stepped, 1.0 / 60.0, input_rate=u, recovery_rate=rec, elasticity=0.80, tide_multiplier=tide
                    )
                self.assertLess(abs(direct - stepped), 1e-12)

        # 3) Borbely Process S (awake + asleep) and Activity Engagement E step-size invariance.
        s_awake_1 = evolve_borbely_sleep_pressure(20.0, 8.0, asleep=False, engagement=60.0)
        s_awake_n = 20.0
        for _ in range(480):
            s_awake_n = evolve_borbely_sleep_pressure(s_awake_n, 1.0 / 60.0, asleep=False, engagement=60.0)
        self.assertLess(abs(s_awake_1 - s_awake_n), 1e-12)

        s_sleep_1 = evolve_borbely_sleep_pressure(78.0, 7.5, asleep=True, quality=0.88)
        s_sleep_n = 78.0
        for _ in range(450):
            s_sleep_n = evolve_borbely_sleep_pressure(s_sleep_n, 1.0 / 60.0, asleep=True, quality=0.88)
        self.assertLess(abs(s_sleep_1 - s_sleep_n), 1e-12)

        e_1 = evolve_engagement_interval(72.0, 5.0, input_rate=1.2)
        e_n = 72.0
        for _ in range(300):
            e_n = evolve_engagement_interval(e_n, 1.0 / 60.0, input_rate=1.2)
        self.assertLess(abs(e_1 - e_n), 1e-12)

        # 4) Exact batch-splitting invariance for apply_bounded_recovery.
        a_single, _, _ = apply_bounded_recovery(70.0, 0.0, 0.08, hourly_cap=0.18)
        a_split, h = 70.0, 0.0
        for _ in range(8):
            a_split, h, _ = apply_bounded_recovery(a_split, h, 0.01, hourly_cap=0.18)
        self.assertLess(abs(a_single - a_split), 1e-12)

    def test_global_boundedness_elastic_pull_and_nan_inf_immunity(self):
        # Higher strain relaxes faster per unit strain than low strain (elastic half-life).
        self.assertGreater(elastic_relaxation_rate(90.0), elastic_relaxation_rate(20.0))

        for a0 in (-50.0, 0.0, 50.0, 100.0, 999.0, float("nan"), float("inf")):
            for dt in (-1.0, 0.0, 0.01, 12.0, 1e6, float("nan")):
                for u in (0.0, 5.0, 1e6):
                    val = evolve_strain_interval(a0, dt, input_rate=u, recovery_rate=0.1)
                    self.assertTrue(math.isfinite(val))
                    self.assertGreaterEqual(val, 0.0)
                    self.assertLessEqual(val, 100.0)

    def test_100_soothing_spam_strictly_capped_under_18_percent_per_hour(self):
        # Exact telescoping numerical verification: A0=70.0, delta=0.04, cap=0.18.
        a = 70.0
        h = 0.0
        a, h, _ = apply_bounded_recovery(a, h, CO_REGULATION_TURN_DOSE, hourly_cap=CO_REGULATION_HOURLY_CAP)
        self.assertAlmostEqual(a, 67.49, delta=0.02)

        for _ in range(9):
            a, h, _ = apply_bounded_recovery(a, h, CO_REGULATION_TURN_DOSE, hourly_cap=CO_REGULATION_HOURLY_CAP)
        self.assertAlmostEqual(a, 58.77, delta=0.02)

        for _ in range(90):
            a, h, _ = apply_bounded_recovery(a, h, CO_REGULATION_TURN_DOSE, hourly_cap=CO_REGULATION_HOURLY_CAP)
        self.assertAlmostEqual(a, 57.40, delta=0.02)
        total_reduction_pct = (70.0 - a) / 70.0
        self.assertLessEqual(total_reduction_pct, CO_REGULATION_HOURLY_CAP + 1e-9)

        # Full snapshot test with 100 soothing turns inside 1 hour + 100 CEP leisure events inside 1 hour.
        snap = evaluate_homeostasis_snapshot(
            private_turn_loads={"taxing": 25.0, "soothing": 100.0},
            calendar_effort_minutes=300.0,
            soothing_doses_by_hour={1000: 100.0 * CO_REGULATION_TURN_DOSE},
            shared_recovery_doses_by_hour={1000: 100.0 * 0.065},
            has_structured_signals=True,
        )
        self.assertLessEqual(snap.recovery_breakdown["coregulation_relief"], CO_REGULATION_HOURLY_CAP)
        self.assertLessEqual(snap.recovery_breakdown["shared_activity_relief"], LEISURE_HOURLY_CAP)
        self.assertGreater(snap.allostatic_strain, 25.0)  # Never zeroes out a hard day!

    def test_lyapunov_monotonic_stability_zero_oscillation_and_interval_ownership(self):
        # Verify V(A) = 0.5 * (A - A*)^2 decreases monotonically with zero oscillation.
        u = 4.0
        c = 0.07
        k = 0.07 * 0.80 / 100.0
        a_star = (2.0 * u) / (c + math.sqrt(c * c + 4.0 * k * u))

        for start_a in (95.0, 2.0):
            a = start_a
            prev_v = 0.5 * (a - a_star) ** 2
            prev_sign = 1 if a > a_star else -1
            for _ in range(200):
                a = evolve_strain_interval(a, 0.25, input_rate=u, elasticity=0.80)
                cur_v = 0.5 * (a - a_star) ** 2
                self.assertLessEqual(cur_v, prev_v + 1e-14)
                if abs(a - a_star) > 1e-10:
                    self.assertEqual(1 if a > a_star else -1, prev_sign)
                prev_v = cur_v

        # MIT feltstate last_arousal interval-ownership invariant:
        # A taxing event arriving at t0 + 10h must NOT alter the 10h quiet decay before it.
        t0 = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)
        t_event = t0 + timedelta(hours=10)
        e_quiet, a_quiet = integrate_homeostasis_timeline(
            50.0, 80.0, (), start_at=t0, end_at=t_event
        )
        e_with_late, a_with_late = integrate_homeostasis_timeline(
            50.0,
            80.0,
            (HomeostasisEvent(at=t_event, kind="chat", strain_impulse=12.0, engagement_impulse=6.0),),
            start_at=t0,
            end_at=t_event,
        )
        self.assertAlmostEqual(a_with_late - a_quiet, 12.0, places=3)
        self.assertAlmostEqual(e_with_late - e_quiet, 6.0, places=3)

        # Read-only mood tide accelerates relaxation on rising mood without mutating inputs.
        prev_mood = {"joy": 4, "anger": 6, "sorrow": 5, "fear": 4}
        cur_mood = {"joy": 8, "anger": 2, "sorrow": 2, "fear": 1}
        prev_copy = dict(prev_mood)
        cur_copy = dict(cur_mood)
        rising = compute_mood_tide(cur_mood, prev_mood)
        self.assertEqual(prev_mood, prev_copy)
        self.assertEqual(cur_mood, cur_copy)
        self.assertEqual(rising.state, "rising")
        self.assertGreater(rising.relaxation_multiplier, 1.0)
        self.assertLessEqual(rising.relaxation_multiplier, 1.25)

        falling = compute_mood_tide(prev_mood, cur_mood)
        self.assertEqual(falling.state, "falling")
        self.assertLess(falling.relaxation_multiplier, 1.0)
        self.assertGreaterEqual(falling.relaxation_multiplier, 0.85)

        a_rising = evolve_strain_interval(70.0, 2.0, tide_multiplier=rising.relaxation_multiplier)
        a_steady = evolve_strain_interval(70.0, 2.0, tide_multiplier=1.0)
        self.assertLess(a_rising, a_steady)

    def test_five_benchmark_scenarios_s1_through_s5(self):
        # Benchmark S1-S5 directly against the production evaluate_homeostasis_from_timeline engine.
        from companion_v2.role_work.life.homeostasis import (
            CHAT_LOAD_ENGAGEMENT_WEIGHTS,
            CHAT_LOAD_STRAIN_WEIGHTS,
            TIMELINE_CALENDAR_EFFORT_RATE,
            TIMELINE_CALENDAR_ENGAGEMENT_RATE,
            TIMELINE_CALENDAR_RECOVERY_RATE,
            TIMELINE_GROUP_ENGAGEMENT_IMPULSE,
            TIMELINE_GROUP_STRAIN_IMPULSE,
            TIMELINE_READING_ENGAGEMENT_RATE,
            TIMELINE_READING_STRAIN_RATE,
            evaluate_homeostasis_from_timeline,
        )

        day_start = datetime(2026, 12, 29, 8, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)

        # S1: Heavy yesterday + 9h healthy sleep -> refreshed at 09:05.
        s1 = evaluate_homeostasis_from_timeline(
            initial_engagement=75.0 * 0.10,
            initial_strain=78.0 * 0.10,
            events=(),
            start_at=day_start,
            end_at=day_start + timedelta(minutes=35),
            sleep_carryover=0.10,
            local_minutes=9 * 60 + 5,
            has_structured_signals=True,
        )
        s1_qual = dual_track_sleep_quality_range(
            activity_engagement=s1.activity_engagement,
            allostatic_strain=s1.allostatic_strain,
            sleep_debt_minutes=0,
        )
        self.assertLess(s1.activity_engagement, 10.0)
        self.assertLess(s1.allostatic_strain, 10.0)
        self.assertGreaterEqual(s1_qual[0], 82)

        # S2: Happy pleasant day (2.5h light calendar + 15 light + 10 soothing + 25m nap + 60m walk/music).
        s2_events = [
            HomeostasisEvent(
                at=day_start + timedelta(hours=1),
                kind="effort",
                duration_hours=2.5,
                strain_input_rate=TIMELINE_CALENDAR_EFFORT_RATE * 0.55,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE * 0.80,
            ),
            *[
                HomeostasisEvent(
                    at=day_start + timedelta(hours=3, minutes=30 + i * 2),
                    kind="chat",
                    strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS["light"],
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["light"],
                    scale_by_headroom=True,
                )
                for i in range(15)
            ],
            HomeostasisEvent(
                at=day_start + timedelta(hours=5),
                kind="nap",
                duration_hours=25.0 / 60.0,
                sleep_quality=0.85,
            ),
            HomeostasisEvent(
                at=day_start + timedelta(hours=6),
                kind="rest",
                duration_hours=1.0,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE,
                recovery_rate=TIMELINE_CALENDAR_RECOVERY_RATE,
            ),
            *[
                HomeostasisEvent(
                    at=day_start + timedelta(hours=7, minutes=i),
                    kind="chat",
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"],
                    recovery_channel="coreg",
                    recovery_dose=CO_REGULATION_TURN_DOSE,
                    scale_by_headroom=True,
                )
                for i in range(10)
            ],
        ]
        s2 = evaluate_homeostasis_from_timeline(
            initial_engagement=0.0,
            initial_strain=0.0,
            events=s2_events,
            start_at=day_start,
            end_at=day_start + timedelta(hours=7, minutes=30),
            local_minutes=16 * 60,
            has_structured_signals=True,
        )
        s2_qual = dual_track_sleep_quality_range(
            activity_engagement=s2.activity_engagement,
            allostatic_strain=s2.allostatic_strain,
            sleep_debt_minutes=0,
        )
        self.assertGreaterEqual(s2.activity_engagement, 30.0)
        self.assertLess(s2.allostatic_strain, 15.0)
        self.assertGreater(s2_qual[0], 82)  # Healthy engagement REWARDS sleep quality (+2..+4)!

        # S3: 200 rapid bubbles folded into 20 light turns over 2h, 0 calendar -> never blows up!
        t_base = datetime(2026, 12, 29, 14, 0, tzinfo=SHANGHAI)
        bubbles = [
            {"turn_id": f"chat-turn-{i // 10}", "at": t_base + timedelta(seconds=i * 30)}
            for i in range(200)
        ]
        folded = fold_private_bubble_turns(bubbles, burst_window_seconds=90)
        self.assertEqual(len(folded), 20)
        s3_events = [
            HomeostasisEvent(
                at=turn["ended_at"],
                kind="chat",
                strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS["light"],
                engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["light"],
                scale_by_headroom=True,
            )
            for turn in folded
        ]
        s3 = evaluate_homeostasis_from_timeline(
            initial_engagement=0.0,
            initial_strain=0.0,
            events=s3_events,
            start_at=t_base.astimezone(timezone.utc),
            end_at=(t_base + timedelta(hours=2)).astimezone(timezone.utc),
            local_minutes=16 * 60,
            has_structured_signals=True,
        )
        s3_qual = dual_track_sleep_quality_range(
            activity_engagement=s3.activity_engagement,
            allostatic_strain=s3.allostatic_strain,
            sleep_debt_minutes=0,
        )
        self.assertLess(s3.allostatic_strain, 15.0)
        self.assertLess(s3.workload_score, 20)
        self.assertGreaterEqual(s3_qual[0], 82)

        # S4: High-pressure workday (5h focus + 1h busy reading + 15 engaged + 15 taxing + 40 group, 0 rest).
        s4_events = [
            HomeostasisEvent(
                at=day_start + timedelta(minutes=30),
                kind="effort",
                duration_hours=3.0,
                strain_input_rate=TIMELINE_CALENDAR_EFFORT_RATE * 1.20,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE * 1.10,
            ),
            HomeostasisEvent(
                at=day_start + timedelta(hours=4),
                kind="effort",
                duration_hours=2.0,
                strain_input_rate=TIMELINE_CALENDAR_EFFORT_RATE,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE,
            ),
            HomeostasisEvent(
                at=day_start + timedelta(hours=6),
                kind="reading",
                duration_hours=1.0,
                strain_input_rate=TIMELINE_READING_STRAIN_RATE * 1.6,
                engagement_input_rate=TIMELINE_READING_ENGAGEMENT_RATE,
            ),
            *[
                HomeostasisEvent(
                    at=day_start + timedelta(hours=7, minutes=i),
                    kind="chat",
                    strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS["engaged"],
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["engaged"],
                    scale_by_headroom=True,
                )
                for i in range(15)
            ],
            *[
                HomeostasisEvent(
                    at=day_start + timedelta(hours=7, minutes=20 + i),
                    kind="chat",
                    strain_impulse=CHAT_LOAD_STRAIN_WEIGHTS["taxing"],
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["taxing"],
                    scale_by_headroom=True,
                )
                for i in range(15)
            ],
            *[
                HomeostasisEvent(
                    at=day_start + timedelta(hours=7, minutes=40, seconds=i * 20),
                    kind="group",
                    strain_impulse=TIMELINE_GROUP_STRAIN_IMPULSE,
                    engagement_impulse=TIMELINE_GROUP_ENGAGEMENT_IMPULSE,
                    scale_by_headroom=True,
                )
                for i in range(40)
            ],
        ]
        t_s4_end = day_start + timedelta(hours=8, minutes=30)
        s4 = evaluate_homeostasis_from_timeline(
            initial_engagement=0.0,
            initial_strain=0.0,
            events=s4_events,
            start_at=day_start,
            end_at=t_s4_end,
            local_minutes=17 * 60,
            has_structured_signals=True,
        )
        s4_qual = dual_track_sleep_quality_range(
            activity_engagement=s4.activity_engagement,
            allostatic_strain=s4.allostatic_strain,
            sleep_debt_minutes=0,
        )
        self.assertGreater(s4.activity_engagement, 60.0)
        self.assertGreater(s4.allostatic_strain, 65.0)
        self.assertLess(s4_qual[0], 78)

        # S5: S4 + 25m nap + 40m walk/music + 5 soothing turns -> dramatic recovery, E stays rich!
        s5_events = [
            *s4_events,
            HomeostasisEvent(
                at=t_s4_end + timedelta(minutes=5),
                kind="nap",
                duration_hours=25.0 / 60.0,
                sleep_quality=0.85,
            ),
            HomeostasisEvent(
                at=t_s4_end + timedelta(minutes=35),
                kind="rest",
                duration_hours=40.0 / 60.0,
                engagement_input_rate=TIMELINE_CALENDAR_ENGAGEMENT_RATE,
                recovery_rate=TIMELINE_CALENDAR_RECOVERY_RATE,
            ),
            *[
                HomeostasisEvent(
                    at=t_s4_end + timedelta(minutes=76 + i),
                    kind="chat",
                    engagement_impulse=CHAT_LOAD_ENGAGEMENT_WEIGHTS["soothing"],
                    recovery_channel="coreg",
                    recovery_dose=CO_REGULATION_TURN_DOSE,
                    scale_by_headroom=True,
                )
                for i in range(5)
            ],
        ]
        s5 = evaluate_homeostasis_from_timeline(
            initial_engagement=0.0,
            initial_strain=0.0,
            events=s5_events,
            start_at=day_start,
            end_at=t_s4_end + timedelta(hours=1, minutes=30),
            mood_tide=MoodTide("rising", 2.0, 1.16),
            local_minutes=18 * 60 + 30,
            has_structured_signals=True,
        )
        s5_qual = dual_track_sleep_quality_range(
            activity_engagement=s5.activity_engagement,
            allostatic_strain=s5.allostatic_strain,
            sleep_debt_minutes=0,
        )
        self.assertGreaterEqual(s5.activity_engagement, s4.activity_engagement - 2.0)
        self.assertLess(s5.allostatic_strain, s4.allostatic_strain - 25.0)
        self.assertLess(s5.workload_score, s4.workload_score - 15)
        self.assertGreaterEqual(s5_qual[0], 82)
        self.assertGreater(s5_qual[0], s4_qual[0] + 6)

    def test_downstream_double_counting_step_cliffs_bimodal_dip_and_energy_reservoir(self):
        # 1) night_sleep_ready no longer double-counts workload_score (-0.12*W on threshold removed).
        # With base_need=480 (base_threshold=60.0), debt=0, workload=100, pressure=55:
        # Old buggy 2x code lowered threshold to 60 - 12 = 48 -> wrongly returned True (55 >= 48)!
        # Fixed 1x code keeps threshold at 60.0 -> cleanly False (55 < 60)!
        borderline = {
            "sleep_pressure": 55,
            "sleep_debt_minutes": 0,
            "workload_score": 100,
            "awake_minutes": 600,
            "has_sleep_history": True,
        }
        self.assertFalse(night_sleep_ready(borderline, base_need_minutes=480, delta_after_due_minutes=0.0))

        # 2) recommended_sleep_minutes has zero 55/80 cliffs (smooth, monotonic, <= 1m per step).
        recs = [recommended_sleep_minutes(480, 0, w) for w in range(101)]
        self.assertEqual(recs[0], 480)
        self.assertEqual(recs[100], 510)
        for w in range(100):
            diff = recs[w + 1] - recs[w]
            self.assertGreaterEqual(diff, 0)
            self.assertLessEqual(diff, 1, f"cliff detected between w={w} and w={w+1}: {recs[w]}->{recs[w+1]}")
        self.assertEqual(smooth_workload_sleep_extension(0), 0)
        self.assertEqual(smooth_workload_sleep_extension(100), 30)

        # 3) Legacy sleep_quality_range no longer penalizes healthy moderate chat (<= 45).
        self.assertEqual(sleep_quality_range(0, 0), sleep_quality_range(40, 0))
        self.assertLess(sleep_quality_range(95, 0)[0], sleep_quality_range(40, 0)[0])
        # Healthy engagement bonus gives +4 at E=55!
        self.assertAlmostEqual(engagement_sleep_quality_bonus(55.0), 4.0, places=3)
        self.assertGreater(
            sleep_quality_range(20, 0, activity_engagement=55.0, allostatic_strain=10.0)[0],
            sleep_quality_range(0, 0)[0],
        )

        # 4) Bimodal Borbely-SAFTE 24h+12h rhythm exhibits natural post-lunch dip & hysteresis.
        self.assertLess(bimodal_circadian_alertness(4.5), bimodal_circadian_alertness(10.0))
        self.assertGreater(afternoon_dip_propensity(14 * 60 + 30), afternoon_dip_propensity(11 * 60))
        self.assertGreater(afternoon_dip_propensity(14 * 60 + 30), afternoon_dip_propensity(19 * 60))
        # Happy relaxed day (E=45, A=9, debt=0) must NOT trigger nap_ready!
        happy_prof = {
            "sleep_pressure": 38,
            "sleep_debt_minutes": 0,
            "workload_score": 20,
            "activity_engagement": 45.0,
            "allostatic_strain": 9.0,
            "awake_minutes": 420,
            "has_sleep_history": True,
        }
        self.assertFalse(nap_ready(happy_prof, local_minutes=14 * 60 + 30))

        # Early nap window (11:30, dip ~ 0) preserves legacy nap_ready contract smoothly!
        early_win_strain = {
            "sleep_pressure": 38,
            "sleep_debt_minutes": 0,
            "allostatic_strain": 40.0,
            "workload_score": 40,
            "awake_minutes": 360,
            "has_sleep_history": True,
        }
        early_win_debt = {
            "sleep_pressure": 38,
            "sleep_debt_minutes": 90,
            "allostatic_strain": 0.0,
            "workload_score": 0,
            "awake_minutes": 360,
            "has_sleep_history": True,
        }
        self.assertTrue(nap_propensity(early_win_strain, local_minutes=11 * 60 + 30)[0])
        self.assertTrue(nap_propensity(early_win_debt, local_minutes=11 * 60 + 30)[0])
        self.assertTrue(nap_ready(early_win_strain, local_minutes=11 * 60 + 30))
        self.assertTrue(nap_ready(early_win_debt, local_minutes=11 * 60 + 30))

        # 5) Unified energy reservoir & idle decay cleans zombie ("stress", 20) island.
        rested_energy = derive_energy_attractor(sleep_pressure=15.0, allostatic_strain=10.0, local_hour=10.0)
        exhausted_energy = derive_energy_attractor(sleep_pressure=75.0, allostatic_strain=80.0, local_hour=23.5)
        self.assertGreater(rested_energy, exhausted_energy + 40.0)

        modern_vals = {"energy": 85}
        apply_idle_homeostasis_decay(modern_vals, elapsed_minutes=60.0, local_period="afternoon")
        self.assertNotIn("stress", modern_vals)
        self.assertNotIn("mood_score", modern_vals)
        self.assertLess(modern_vals["energy"], 85)

        maint_src = (REPO_ROOT / "companion_v2" / "role_work" / "state" / "maintenance.py").read_text(encoding="utf-8")
        self.assertNotIn('("stress", 20)', maint_src)
        self.assertNotIn('("mood_score", 65)', maint_src)

    def test_structured_calendar_and_shared_activity_classifiers_zero_wordlists(self):
        # Effort vs restorative calendar classification.
        self.assertGreater(classify_calendar_activity(activity_kind="focus").effort_weight, 0.9)
        self.assertEqual(classify_calendar_activity(activity_kind="rest").effort_weight, 0.0)
        self.assertGreater(classify_calendar_activity(activity_kind="rest").recovery_weight, 1.0)
        self.assertEqual(classify_calendar_activity(activity_kind="music").effort_weight, 0.0)
        self.assertGreater(classify_calendar_activity(activity_kind="music").recovery_weight, 0.8)
        self.assertEqual(classify_calendar_activity(activity_kind="outing", outing_kind="walk").effort_weight, 0.0)
        self.assertGreater(classify_calendar_activity(activity_kind="outing", outing_kind="walk").recovery_weight, 0.8)
        self.assertGreater(classify_calendar_activity(activity_kind="outing", outing_kind="transit").effort_weight, 0.7)

        # Shared activity & CEP v2.5 domain classification.
        walk_cep = classify_shared_activity("map", metadata={"outing_kind": "walk"})
        self.assertGreater(walk_cep.recovery_dose, 0.0)
        self.assertGreater(walk_cep.engagement_credit, 0.0)
        comp_game = classify_shared_activity("game", metadata={"intensity": "competitive"})
        self.assertEqual(comp_game.recovery_dose, 0.0)
        self.assertGreater(comp_game.engagement_credit, 0.0)
        self.assertGreater(comp_game.effort_credit, 0.0)

    def test_timeline_boundaries_sliding_window_burst_cap_mood_expiry_and_stress_equilibrium(self):
        t0 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
        t_end = t0 + timedelta(hours=2)

        # Pre-start_at impulse must be ignored (no historical leak).
        _, a_base = integrate_homeostasis_timeline(20.0, 20.0, (), start_at=t0, end_at=t_end)
        _, a_old = integrate_homeostasis_timeline(
            20.0,
            20.0,
            (HomeostasisEvent(at=t0 - timedelta(hours=5), kind="chat", strain_impulse=30.0),),
            start_at=t0,
            end_at=t_end,
        )
        self.assertAlmostEqual(a_base, a_old, places=4)

        # Overlapping duration spans must not double-integrate.
        _, a_single_2h = integrate_homeostasis_timeline(
            0.0, 0.0,
            (HomeostasisEvent(at=t0, kind="effort", duration_hours=2.0, strain_input_rate=10.0),),
            start_at=t0, end_at=t_end,
        )
        _, a_overlap_2h = integrate_homeostasis_timeline(
            0.0, 0.0,
            (
                HomeostasisEvent(at=t0, kind="effort", duration_hours=1.5, strain_input_rate=10.0),
                HomeostasisEvent(at=t0 + timedelta(minutes=30), kind="effort", duration_hours=1.5, strain_input_rate=10.0),
            ),
            start_at=t0, end_at=t_end,
        )
        self.assertAlmostEqual(a_single_2h, a_overlap_2h, places=3)

        # Hybrid event with both duration and impulse executes both cleanly.
        _, a_dur_only = integrate_homeostasis_timeline(
            0.0, 10.0,
            (HomeostasisEvent(at=t0, kind="effort", duration_hours=1.0, strain_input_rate=6.0),),
            start_at=t0, end_at=t0 + timedelta(hours=1),
        )
        _, a_hybrid = integrate_homeostasis_timeline(
            0.0, 10.0,
            (HomeostasisEvent(at=t0, kind="effort", duration_hours=1.0, strain_input_rate=6.0, strain_impulse=5.0),),
            start_at=t0, end_at=t0 + timedelta(hours=1),
        )
        self.assertAlmostEqual(a_hybrid - a_dur_only, 5.0, places=3)

        # True sliding 60-minute window defeats 60-second cross-hour soothing burst.
        t_5930 = datetime(2026, 12, 29, 17, 59, 30, tzinfo=timezone.utc)
        t_0030 = datetime(2026, 12, 29, 18, 0, 30, tzinfo=timezone.utc)
        cross_hour_events = [
            HomeostasisEvent(at=t_5930, kind="chat", recovery_channel="coreg", recovery_dose=0.04)
            for _ in range(50)
        ] + [
            HomeostasisEvent(at=t_0030, kind="chat", recovery_channel="coreg", recovery_dose=0.04)
            for _ in range(50)
        ]
        _, a_after_cross, rec_cross = integrate_homeostasis_timeline_detailed(
            40.0,
            70.0,
            cross_hour_events,
            start_at=t_5930,
            end_at=t_0030,
        )
        self.assertLessEqual(rec_cross["coregulation_relief"], CO_REGULATION_HOURLY_CAP + 1e-4)
        self.assertGreaterEqual(a_after_cross, 70.0 * (1.0 - CO_REGULATION_HOURLY_CAP) - 0.5)

        # 2-hour continuous untagged stream (120 msgs @ 1/min) splits cleanly instead of collapsing to 1 turn.
        stream_2h = [{"turn_id": "", "at": t0 + timedelta(minutes=i)} for i in range(120)]
        folded_2h = fold_private_bubble_turns(stream_2h, burst_window_seconds=90)
        self.assertGreaterEqual(len(folded_2h), 15)
        self.assertLess(len(folded_2h), 60)

        # Smooth exponential mood tide: zero cliff across 240m -> 241m and expires to steady/1.0 when stale.
        t240 = compute_mood_tide(
            {"joy": 9, "anger": 1, "sorrow": 1, "fear": 1},
            {"joy": 3, "anger": 6, "sorrow": 5, "fear": 5},
            age_minutes=240.0,
            half_life_minutes=120.0,
        )
        t241 = compute_mood_tide(
            {"joy": 9, "anger": 1, "sorrow": 1, "fear": 1},
            {"joy": 3, "anger": 6, "sorrow": 5, "fear": 5},
            age_minutes=241.0,
            half_life_minutes=120.0,
        )
        self.assertLess(abs(t241.relaxation_multiplier - t240.relaxation_multiplier), 0.002)
        stale_tide = compute_mood_tide(
            {"joy": 9, "anger": 1, "sorrow": 1, "fear": 1},
            {"joy": 3, "anger": 6, "sorrow": 5, "fear": 5},
            age_minutes=2000.0,
            half_life_minutes=120.0,
        )
        self.assertEqual(stale_tide.state, "steady")
        self.assertEqual(stale_tide.relaxation_multiplier, 1.0)

        # Strict bool parsing in HomeostasisConfig.from_settings ("false" falls back safely to default).
        self.assertFalse(HomeostasisConfig.from_settings({"homeostasis_enabled": False}).enabled)
        self.assertTrue(HomeostasisConfig.from_settings({"homeostasis_enabled": "false"}).enabled)

        # Legacy stress relaxes to exact strain_attractor under elastic Riccati ODE.
        vals = {"energy": 50, "stress": 20.0}
        for _ in range(120):
            apply_idle_homeostasis_decay(
                vals,
                elapsed_minutes=60.0,
                local_period="afternoon",
                homeostasis_snapshot={"allostatic_strain": 80.0},
            )
        self.assertGreater(vals["stress"], 78.0)
        self.assertLessEqual(vals["stress"], 80.5)

        # compute_borbely_episode_pressure drives continuous Process S across real sleep/wake episodes.
        from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt
        from types import SimpleNamespace as NS

        bed = datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        wake = bed + timedelta(hours=8)
        ep = NS(
            started_at=bed,
            updated_at=wake,
            state=State.COMPLETED,
            sleep=RoleSleepReceipt(kind="night", base_need_minutes=480, target_minutes=480, slept_seconds=28800),
            work=NS(due_at=wake),
        )
        s_wake = compute_borbely_episode_pressure((ep,), now=wake, engagement=30.0)
        s_evening = compute_borbely_episode_pressure((ep,), now=wake + timedelta(hours=14), engagement=30.0)
        self.assertIsNotNone(s_wake)
        self.assertIsNotNone(s_evening)
        self.assertLess(s_wake, 25.0)
        self.assertGreater(s_evening, 55.0)

    def test_sweep_line_causality_overlap_priority_and_strict_rest_nap_monotonicity(self):
        # 14:00-14:40 rest + 14:10 taxing (+20) splits causally at 14:10 and relaxes over 14:10..14:40
        # (short 30m segment stays below REST_ACTIVITY_RECOVERY_CAP=0.32 so it matches exact Riccati ODE).
        from companion_v2.role_work.life.homeostasis import (
            NAP_STRAIN_RELIEF_CAP,
            REST_ACTIVITY_RECOVERY_CAP,
        )

        t14 = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
        t1440 = t14 + timedelta(minutes=40)
        t17 = datetime(2026, 12, 29, 17, 0, tzinfo=timezone.utc)
        _, a_short, rec_short = integrate_homeostasis_timeline_detailed(
            0.0,
            0.0,
            (
                HomeostasisEvent(at=t14, kind="rest", duration_hours=40.0 / 60.0, recovery_rate=0.42),
                HomeostasisEvent(at=t14 + timedelta(minutes=10), kind="chat", strain_impulse=20.0),
            ),
            start_at=t14,
            end_at=t1440,
        )
        expected_short = evolve_strain_interval(20.0, 30.0 / 60.0, recovery_rate=0.42)
        self.assertAlmostEqual(a_short, expected_short, delta=1e-3)
        self.assertGreater(rec_short["rest_activity_relief"], 0.15)
        self.assertLessEqual(rec_short["rest_activity_relief"], REST_ACTIVITY_RECOVERY_CAP + 1e-4)

        # Long 3h rest is strictly bounded by REST_ACTIVITY_RECOVERY_CAP (0.32) rather than
        # replacing overnight sleep recovery!
        _, a_long_rest, rec_long_rest = integrate_homeostasis_timeline_detailed(
            0.0,
            0.0,
            (
                HomeostasisEvent(at=t14, kind="rest", duration_hours=3.0, recovery_rate=0.42),
                HomeostasisEvent(at=t14 + timedelta(minutes=10), kind="chat", strain_impulse=20.0),
            ),
            start_at=t14,
            end_at=t17,
        )
        a_no_rest = evolve_strain_interval(20.0, 170.0 / 60.0, recovery_rate=0.0)
        self.assertAlmostEqual(a_long_rest, a_no_rest * (1.0 - REST_ACTIVITY_RECOVERY_CAP), delta=1e-3)
        self.assertLessEqual(rec_long_rest["rest_activity_relief"], REST_ACTIVITY_RECOVERY_CAP + 1e-4)
        self.assertGreater(rec_long_rest["rest_activity_relief"], 0.30)

        # Long 1h nap is strictly bounded by NAP_STRAIN_RELIEF_CAP (0.30).
        _, a_long_nap, rec_long_nap = integrate_homeostasis_timeline_detailed(
            0.0,
            80.0,
            (HomeostasisEvent(at=t14, kind="nap", duration_hours=1.0, sleep_quality=1.0),),
            start_at=t14,
            end_at=t14 + timedelta(hours=1),
        )
        a_nap_plain = evolve_strain_interval(80.0, 1.0, recovery_rate=0.0)
        self.assertAlmostEqual(a_long_nap, a_nap_plain * (1.0 - NAP_STRAIN_RELIEF_CAP), delta=1e-3)
        self.assertLessEqual(rec_long_nap["nap_relief"], NAP_STRAIN_RELIEF_CAP + 1e-4)

        # 14:00-17:00 effort + 14:10 soothing cuts only the first 10m of effort (causal).
        _, a_poc1b, _ = integrate_homeostasis_timeline_detailed(
            0.0,
            0.0,
            (
                HomeostasisEvent(at=t14, kind="effort", duration_hours=3.0, strain_input_rate=11.5),
                HomeostasisEvent(
                    at=t14 + timedelta(minutes=10),
                    kind="chat",
                    recovery_channel="coreg",
                    recovery_dose=0.20,
                ),
            ),
            start_at=t14,
            end_at=t17,
        )
        from companion_v2.role_work.life.homeostasis import _calibrated_instant_cap

        a_10m = evolve_strain_interval(0.0, 10.0 / 60.0, input_rate=11.5)
        b_inst = _calibrated_instant_cap(CO_REGULATION_HOURLY_CAP)
        a_after_sooth = a_10m * (1.0 - b_inst * (-math.expm1(-0.20 / CO_REGULATION_HOURLY_CAP)))
        expected_poc1b = evolve_strain_interval(a_after_sooth, 170.0 / 60.0, input_rate=11.5)
        self.assertAlmostEqual(a_poc1b, expected_poc1b, delta=1e-3)

        # Overlapping 14:00-16:00 reading + 14:30-15:00 nap must not swallow the nap.
        _, a_poc2, rec_poc2 = integrate_homeostasis_timeline_detailed(
            40.0,
            60.0,
            (
                HomeostasisEvent(at=t14, kind="reading", duration_hours=2.0, strain_input_rate=3.5),
                HomeostasisEvent(at=t14 + timedelta(minutes=30), kind="nap", duration_hours=0.5, sleep_quality=0.85),
            ),
            start_at=t14,
            end_at=t14 + timedelta(hours=2),
        )
        self.assertGreater(rec_poc2["nap_relief"], 0.15)
        self.assertLess(a_poc2, 52.0)

        # Strict monotonicity for rest: adding 1.5h morning rest must not raise evening strain.
        t08 = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)
        t16 = datetime(2026, 12, 29, 16, 0, tzinfo=timezone.utc)
        base_work_walk = (
            HomeostasisEvent(at=t08 + timedelta(hours=2), kind="effort", duration_hours=5.0, strain_input_rate=11.5),
            HomeostasisEvent(at=t08 + timedelta(hours=7), kind="rest", duration_hours=1.0, recovery_rate=0.42),
        )
        _, a_no_morning_rest = integrate_homeostasis_timeline(0.0, 5.0, base_work_walk, start_at=t08, end_at=t16)
        _, a_with_morning_rest = integrate_homeostasis_timeline(
            0.0,
            5.0,
            (HomeostasisEvent(at=t08, kind="rest", duration_hours=1.5, recovery_rate=0.42), *base_work_walk),
            start_at=t08,
            end_at=t16,
        )
        self.assertLessEqual(a_with_morning_rest, a_no_morning_rest)

        # Strict monotonicity for nap: adding 1h morning nap at A=0 must not raise afternoon strain.
        base_work_nap = (
            HomeostasisEvent(at=t08 + timedelta(hours=2), kind="effort", duration_hours=5.0, strain_input_rate=11.5),
            HomeostasisEvent(at=t08 + timedelta(hours=7), kind="nap", duration_hours=0.5, sleep_quality=0.85),
        )
        _, a_no_early_nap = integrate_homeostasis_timeline(0.0, 0.0, base_work_nap, start_at=t08, end_at=t16)
        _, a_with_early_nap = integrate_homeostasis_timeline(
            0.0,
            0.0,
            (HomeostasisEvent(at=t08, kind="nap", duration_hours=1.0, sleep_quality=0.85), *base_work_nap),
            start_at=t08,
            end_at=t16,
        )
        self.assertLessEqual(a_with_early_nap, a_no_early_nap)

    def test_500_random_timelines_strict_rest_nap_sleep_monotonicity_and_snapshot_adapter_fidelity(self):
        import random

        # 1) Production-constant check: nap(q=0.85) overlapping activity_kind='rest'(0.504/h) MUST NOT raise strain!
        t14 = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
        t15 = t14 + timedelta(hours=1)
        rest_only = (HomeostasisEvent(at=t14, kind="rest", duration_hours=1.0, recovery_rate=0.42 * 1.20),)
        _, a_rest_only = integrate_homeostasis_timeline(0.0, 80.0, rest_only, start_at=t14, end_at=t15)
        _, a_rest_plus_nap = integrate_homeostasis_timeline(
            0.0,
            80.0,
            (*rest_only, HomeostasisEvent(at=t14, kind="nap", duration_hours=1.0, sleep_quality=0.85)),
            start_at=t14,
            end_at=t15,
        )
        self.assertLessEqual(a_rest_plus_nap, a_rest_only + 1e-9)

        # 2) 500-trial randomized monotonicity fuzz across effort/rest/reading/chat/nap/sleep!
        rng = random.Random(20261229)
        t0 = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)
        t_end = t0 + timedelta(hours=12)
        for trial in range(500):
            init_a = rng.uniform(0.0, 95.0)
            init_e = rng.uniform(0.0, 80.0)
            base_events = []
            for _ in range(rng.randint(2, 8)):
                offset_m = rng.randint(0, 660)
                ev_t = t0 + timedelta(minutes=offset_m)
                kind_pick = rng.choice(("effort", "rest", "reading", "chat_tax", "chat_sooth"))
                if kind_pick == "effort":
                    base_events.append(HomeostasisEvent(
                        at=ev_t,
                        kind="effort",
                        duration_hours=rng.uniform(0.25, 2.5),
                        strain_input_rate=rng.uniform(4.0, 14.0),
                        engagement_input_rate=rng.uniform(4.0, 10.0),
                    ))
                elif kind_pick == "rest":
                    base_events.append(HomeostasisEvent(
                        at=ev_t,
                        kind="rest",
                        duration_hours=rng.uniform(0.25, 2.0),
                        recovery_rate=rng.uniform(0.20, 0.55),
                        engagement_input_rate=rng.uniform(1.0, 6.0),
                    ))
                elif kind_pick == "reading":
                    base_events.append(HomeostasisEvent(
                        at=ev_t,
                        kind="reading",
                        duration_hours=rng.uniform(0.25, 2.0),
                        strain_input_rate=3.5,
                        engagement_input_rate=9.0,
                    ))
                elif kind_pick == "chat_tax":
                    base_events.append(HomeostasisEvent(
                        at=ev_t, kind="chat", strain_impulse=rng.uniform(0.5, 4.5), scale_by_headroom=True
                    ))
                else:
                    base_events.append(HomeostasisEvent(
                        at=ev_t, kind="chat", recovery_channel="coreg", recovery_dose=0.04
                    ))
            _, a_base = integrate_homeostasis_timeline(init_e, init_a, base_events, start_at=t0, end_at=t_end)
            add_kind = rng.choice(("rest", "nap", "sleep"))
            add_t = t0 + timedelta(minutes=rng.randint(0, 660))
            add_dur = rng.uniform(0.25, 2.0)
            if add_kind == "rest":
                extra = HomeostasisEvent(at=add_t, kind="rest", duration_hours=add_dur, recovery_rate=rng.uniform(0.2, 0.55))
            elif add_kind == "nap":
                extra = HomeostasisEvent(at=add_t, kind="nap", duration_hours=add_dur, sleep_quality=rng.uniform(0.35, 1.0))
            else:
                extra = HomeostasisEvent(at=add_t, kind="sleep", duration_hours=add_dur, sleep_quality=rng.uniform(0.35, 1.0))
            _, a_extra = integrate_homeostasis_timeline(init_e, init_a, (*base_events, extra), start_at=t0, end_at=t_end)
            self.assertLessEqual(
                a_extra,
                a_base + 1e-6,
                f"Monotonicity violation on trial={trial} ({add_kind}): base={a_base} vs extra={a_extra}",
            )

        # 3) Public evaluate_homeostasis_snapshot fidelity: calendar_engagement_minutes, timestamps, dict hour keys!
        snap_no_eng = evaluate_homeostasis_snapshot(calendar_engagement_minutes=0.0)
        snap_with_eng = evaluate_homeostasis_snapshot(calendar_engagement_minutes=180.0)
        self.assertGreater(snap_with_eng.activity_engagement, snap_no_eng.activity_engagement + 5.0)

        t_ref = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
        snap_burst_1m = evaluate_homeostasis_snapshot(
            pre_strain=70.0,
            soothing_events=((t_ref, 0.20), (t_ref + timedelta(minutes=1), 0.20)),
        )
        snap_spread_3h = evaluate_homeostasis_snapshot(
            pre_strain=70.0,
            soothing_events=((t_ref, 0.20), (t_ref + timedelta(hours=3), 0.20)),
        )
        self.assertLess(snap_spread_3h.allostatic_strain, snap_burst_1m.allostatic_strain)

        snap_hr_01 = evaluate_homeostasis_snapshot(
            pre_strain=70.0,
            soothing_doses_by_hour={0: 0.20, 1: 0.20},
        )
        snap_hr_05 = evaluate_homeostasis_snapshot(
            pre_strain=70.0,
            soothing_doses_by_hour={0: 0.20, 5: 0.20},
        )
        self.assertLess(snap_hr_05.allostatic_strain, snap_hr_01.allostatic_strain)

    def test_1000_adversarial_fuzz_causal_mood_tide_cap_scaling_and_continuity(self):
        import random

        t0 = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)

        # 1) Causal mood tide: zero retroactive upward bounce during pure rest across 240m->241m & hl=30m.
        t_mood = t0 + timedelta(hours=15)
        ev_load = [HomeostasisEvent(at=t0 + timedelta(hours=8), kind="chat", strain_impulse=80.0)]
        prev_a = None
        for mins in (0, 60, 120, 239, 240, 241, 242, 360):
            now = t_mood + timedelta(minutes=mins)
            tide = compute_mood_tide(
                {"joy": 9, "anger": 0.5, "sorrow": 0.5, "fear": 0.5},
                {"joy": 1, "anger": 4, "sorrow": 4, "fear": 4},
                age_minutes=float(mins),
                half_life_minutes=120.0,
                updated_at=t_mood,
            )
            _, cur_a, _ = integrate_homeostasis_timeline_detailed(
                0.0, 0.0, ev_load, start_at=now - timedelta(hours=24), end_at=now, mood_tide=tide
            )
            if prev_a is not None:
                self.assertLessEqual(cur_a, prev_a + 1e-4)
            prev_a = cur_a

        t_mood_fast = t0 + timedelta(hours=18)
        ev_fast = [HomeostasisEvent(at=t0 + timedelta(hours=1), kind="chat", strain_impulse=90.0)]
        prev_fast = None
        for mins in (0, 10, 30, 60, 90, 120, 180):
            now = t_mood_fast + timedelta(minutes=mins)
            tide = compute_mood_tide(
                {"joy": 8.5, "anger": 1, "sorrow": 1, "fear": 1},
                {"joy": 5.0, "anger": 1, "sorrow": 1, "fear": 1},
                age_minutes=float(mins),
                half_life_minutes=30.0,
                updated_at=t_mood_fast,
            )
            _, cur_a, _ = integrate_homeostasis_timeline_detailed(
                0.0, 0.0, ev_fast, start_at=now - timedelta(hours=24), end_at=now, mood_tide=tide
            )
            if prev_fast is not None:
                self.assertLessEqual(cur_a, prev_fast + 1e-4)
            prev_fast = cur_a

        # Smooth continuity of compute_mood_tide across delta=0.6 (zero step jump).
        m_lo = compute_mood_tide({"joy": 6.59, "anger": 1, "sorrow": 1, "fear": 1}, {"joy": 6.0, "anger": 1, "sorrow": 1, "fear": 1})
        m_hi = compute_mood_tide({"joy": 6.61, "anger": 1, "sorrow": 1, "fear": 1}, {"joy": 6.0, "anger": 1, "sorrow": 1, "fear": 1})
        self.assertLess(abs(m_hi.relaxation_multiplier - m_lo.relaxation_multiplier), 0.005)

        # 2) coregulation_hourly_cap_pct across 5..35% is strictly monotone with zero 25% truncation.
        pulses_30m = [
            HomeostasisEvent(at=t0 + timedelta(minutes=i), kind="chat", recovery_channel="coreg", recovery_dose=0.10)
            for i in range(30)
        ]
        prev_cap_a = 101.0
        for pct in (5, 10, 15, 18, 20, 25, 26, 30, 35):
            cfg = HomeostasisConfig(coregulation_hourly_cap=pct / 100.0)
            _, a_val, rec = integrate_homeostasis_timeline_detailed(
                0.0, 80.0, pulses_30m, start_at=t0, end_at=t0 + timedelta(minutes=30), config=cfg
            )
            self.assertLess(a_val, prev_cap_a)
            self.assertLessEqual(rec["coregulation_relief"], pct / 100.0 + 1e-4)
            prev_cap_a = a_val

        pulses_60m = [
            HomeostasisEvent(at=t0 + timedelta(seconds=i * 30), kind="chat", recovery_channel="coreg", recovery_dose=0.20)
            for i in range(120)
        ]
        for pct in (5, 18, 25, 30, 35):
            cfg = HomeostasisConfig(coregulation_hourly_cap=pct / 100.0)
            _, _, rec = integrate_homeostasis_timeline_detailed(
                0.0, 80.0, pulses_60m, start_at=t0, end_at=t0 + timedelta(minutes=60), config=cfg
            )
            self.assertLessEqual(rec["coregulation_relief"], pct / 100.0 + 1e-4)

        # 3) Zero cliff across a0 = 1e-7 vs 2e-6 and zero low-residual budget exhaustion inversion.
        evs_cont = [
            HomeostasisEvent(at=t0 + timedelta(minutes=1), kind="chat", recovery_channel="coreg", recovery_dose=0.18),
            HomeostasisEvent(at=t0 + timedelta(minutes=5), kind="chat", strain_impulse=60.0),
            HomeostasisEvent(at=t0 + timedelta(minutes=10), kind="chat", recovery_channel="coreg", recovery_dose=0.18),
        ]
        _, a_low, _ = integrate_homeostasis_timeline_detailed(0.0, 1e-7, evs_cont, start_at=t0, end_at=t0 + timedelta(minutes=20))
        _, a_hi, _ = integrate_homeostasis_timeline_detailed(0.0, 2e-6, evs_cont, start_at=t0, end_at=t0 + timedelta(minutes=20))
        self.assertLess(abs(a_hi - a_low), 1e-3)

        for channel, count, dose in (("coreg", 8, 0.04), ("leisure", 4, 0.075)):
            base_evs = [
                HomeostasisEvent(at=t0 + timedelta(hours=2), kind="chat", strain_impulse=70.0),
                *[
                    HomeostasisEvent(at=t0 + timedelta(hours=2, minutes=1 + i), kind="chat", recovery_channel=channel, recovery_dose=dose)
                    for i in range(count)
                ],
            ]
            extra_evs = [
                *[
                    HomeostasisEvent(at=t0 + timedelta(minutes=1 + i), kind="chat", recovery_channel=channel, recovery_dose=dose)
                    for i in range(count)
                ],
                *base_evs,
            ]
            _, a_base, _ = integrate_homeostasis_timeline_detailed(0.0, 0.5, base_evs, start_at=t0, end_at=t0 + timedelta(hours=3))
            _, a_extra, _ = integrate_homeostasis_timeline_detailed(0.0, 0.5, extra_evs, start_at=t0, end_at=t0 + timedelta(hours=3))
            self.assertLessEqual(a_extra, a_base + 1e-4)

        # 4) Smooth continuity of engagement_sleep_quality_bonus (zero jump at e=1.0) & together work effort.
        self.assertEqual(engagement_sleep_quality_bonus(0.0), 0.0)
        self.assertAlmostEqual(engagement_sleep_quality_bonus(55.0), 4.0, places=6)
        for step in range(1000):
            e1, e2 = step * 0.1, (step + 1) * 0.1
            self.assertLess(abs(engagement_sleep_quality_bonus(e2) - engagement_sleep_quality_bonus(e1)), 0.03)

        work_credit = classify_shared_activity("custom", metadata={"mode": "work", "activity": "shared_work"})
        self.assertGreater(work_credit.effort_credit, 0.0)
        self.assertEqual(work_credit.recovery_dose, 0.0)

        # 5) 1,000-trial 5-invariant adversarial fuzz (0/5000 monotonicity/causality violations).
        rng = random.Random(20261229)
        for trial in range(1000):
            a0 = rng.choice((0.0, 1e-7, 1e-6, 0.2, 0.5, 5.0, rng.uniform(0.0, 95.0)))
            e0 = rng.uniform(0.0, 90.0)
            hl = rng.uniform(30.0, 300.0)
            t_m = t0 + timedelta(minutes=rng.uniform(-120.0, 480.0))
            cur_ax = {k: rng.uniform(0.0, 10.0) for k in ("joy", "anger", "sorrow", "fear")}
            prev_ax = {k: rng.uniform(0.0, 10.0) for k in ("joy", "anger", "sorrow", "fear")}
            t_end = t0 + timedelta(hours=rng.uniform(4.0, 14.0))
            tide = compute_mood_tide(
                cur_ax, prev_ax, age_minutes=max(0.0, (t_end - t_m).total_seconds() / 60.0), half_life_minutes=hl, updated_at=t_m
            )
            cap_c = rng.uniform(0.05, 0.30)
            cfg = HomeostasisConfig(coregulation_hourly_cap=cap_c)
            evs = []
            span_m = (t_end - t0).total_seconds() / 60.0 - 5.0
            for _ in range(rng.randint(4, 12)):
                k = rng.choice(("effort", "rest", "nap", "sleep", "chat_tax", "chat_sooth", "leisure"))
                ev_at = t0 + timedelta(minutes=rng.uniform(0.0, span_m))
                if k == "effort":
                    evs.append(HomeostasisEvent(at=ev_at, kind="effort", duration_hours=rng.uniform(0.2, 2.0), strain_input_rate=rng.uniform(4.0, 16.0), engagement_input_rate=8.5))
                elif k == "rest":
                    evs.append(HomeostasisEvent(at=ev_at, kind="rest", duration_hours=rng.uniform(0.2, 1.5), recovery_rate=rng.uniform(0.2, 0.6)))
                elif k == "nap":
                    evs.append(HomeostasisEvent(at=ev_at, kind="nap", duration_hours=rng.uniform(0.2, 1.0), sleep_quality=rng.uniform(0.5, 1.0)))
                elif k == "sleep":
                    evs.append(HomeostasisEvent(at=ev_at, kind="sleep", duration_hours=rng.uniform(0.2, 3.0), sleep_quality=rng.uniform(0.5, 1.0)))
                elif k == "chat_tax":
                    evs.append(HomeostasisEvent(at=ev_at, kind="chat", strain_impulse=rng.uniform(1.0, 40.0), scale_by_headroom=rng.choice((True, False))))
                elif k == "chat_sooth":
                    evs.append(HomeostasisEvent(at=ev_at, kind="chat", recovery_channel="coreg", recovery_dose=rng.uniform(0.02, 0.15)))
                else:
                    evs.append(HomeostasisEvent(at=ev_at, kind="shared", recovery_channel="leisure", recovery_dose=rng.uniform(0.02, 0.12)))

            _, a_base, _ = integrate_homeostasis_timeline_detailed(e0, a0, evs, start_at=t0, end_at=t_end, config=cfg, mood_tide=tide)
            ins_t = t0 + timedelta(minutes=rng.uniform(0.0, (t_end - t0).total_seconds() / 60.0))

            _, a_c, _ = integrate_homeostasis_timeline_detailed(
                e0, a0, (*evs, HomeostasisEvent(at=ins_t, kind="chat", recovery_channel="coreg", recovery_dose=rng.uniform(0.02, 0.2))),
                start_at=t0, end_at=t_end, config=cfg, mood_tide=tide,
            )
            self.assertLessEqual(a_c, a_base + 1e-4, f"coreg violation trial={trial}")

            _, a_l, _ = integrate_homeostasis_timeline_detailed(
                e0, a0, (*evs, HomeostasisEvent(at=ins_t, kind="shared", recovery_channel="leisure", recovery_dose=rng.uniform(0.02, 0.2))),
                start_at=t0, end_at=t_end, config=cfg, mood_tide=tide,
            )
            self.assertLessEqual(a_l, a_base + 1e-4, f"leisure violation trial={trial}")

            rk = rng.choice(("rest", "nap", "sleep"))
            extra_seg = HomeostasisEvent(at=ins_t, kind=rk, duration_hours=rng.uniform(0.1, 1.5), recovery_rate=0.42 if rk == "rest" else 0.0, sleep_quality=0.85)
            _, a_r, _ = integrate_homeostasis_timeline_detailed(
                e0, a0, (*evs, extra_seg), start_at=t0, end_at=t_end, config=cfg, mood_tide=tide,
            )
            self.assertLessEqual(a_r, a_base + 1e-4, f"{rk} violation trial={trial}")

            t_end2 = t_end + timedelta(minutes=rng.uniform(1.0, 180.0))
            tide2 = compute_mood_tide(
                cur_ax, prev_ax, age_minutes=max(0.0, (t_end2 - t_m).total_seconds() / 60.0), half_life_minutes=hl, updated_at=t_m
            )
            _, a_ext, _ = integrate_homeostasis_timeline_detailed(e0, a0, evs, start_at=t0, end_at=t_end2, config=cfg, mood_tide=tide2)
            active_effort_past_end = any(
                ev.duration_hours > 0.0 and ev.strain_input_rate > 0.0 and ev.at + timedelta(hours=ev.duration_hours) > t_end
                for ev in evs
            )
            if not active_effort_past_end:
                self.assertLessEqual(a_ext, a_base + 1e-4, f"pure-rest violation trial={trial}")

            cfg_hi = HomeostasisConfig(coregulation_hourly_cap=min(0.35, cap_c + 0.05))
            _, a_hi_cap, _ = integrate_homeostasis_timeline_detailed(e0, a0, evs, start_at=t0, end_at=t_end, config=cfg_hi, mood_tide=tide)
            self.assertLessEqual(a_hi_cap, a_base + 1e-4, f"higher-cap violation trial={trial}")

        # 4) compute_borbely_episode_pressure uses actual_sleep_seconds and ignores State.PLANNED!
        from companion_v2.role_work.models import RoleActivityState as State, RoleSleepReceipt
        from types import SimpleNamespace as NS

        bed = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)
        wake = bed + timedelta(hours=9)
        t_noon = bed + timedelta(hours=12)
        ep_full_9h = NS(
            activity_id="full-9h",
            started_at=bed,
            updated_at=wake,
            state=State.COMPLETED,
            sleep=RoleSleepReceipt(kind="night", base_need_minutes=480, target_minutes=540, slept_seconds=9 * 3600),
            work=NS(due_at=wake),
        )
        ep_interrupted_6h = NS(
            activity_id="intr-6h",
            started_at=bed,
            updated_at=wake,
            state=State.COMPLETED,
            sleep=RoleSleepReceipt(kind="night", base_need_minutes=480, target_minutes=540, slept_seconds=6 * 3600),
            work=NS(due_at=wake),
        )
        ep_planned = NS(
            activity_id="planned-sleep",
            started_at=wake,
            updated_at=t_noon,
            state=State.PLANNED,
            sleep=RoleSleepReceipt(kind="nap", base_need_minutes=480, target_minutes=60, slept_seconds=3600),
            work=NS(due_at=t_noon),
        )
        s_full = compute_borbely_episode_pressure((ep_full_9h,), now=t_noon, engagement=20.0)
        s_intr = compute_borbely_episode_pressure((ep_interrupted_6h,), now=t_noon, engagement=20.0)
        s_with_planned = compute_borbely_episode_pressure((ep_full_9h, ep_planned), now=t_noon, engagement=20.0)
        self.assertGreater(s_intr, s_full + 5.0)
        self.assertEqual(s_with_planned, s_full)


class TrailingMetaChatLoadAndConfigTests(unittest.TestCase):
    def test_trailing_meta_parses_optional_chat_load_and_preserves_legacy_keys(self):
        # Without chat_load -> exact legacy dict keys (zero regression!).
        _, meta_legacy = extract_trailing_meta(
            '好的<pc_meta>{"state_delta":{"needs_maintain":false,"mood_shift":"平静"}}</pc_meta>'
        )
        self.assertEqual(meta_legacy.state_delta, {"needs_maintain": False, "mood_shift": "平静", "activity": ""})

        # With valid chat_load alone -> parsed cleanly, visible prose stripped!
        for level in CHAT_LOAD_LEVELS:
            clean, meta = extract_trailing_meta(
                f'抱抱你～<pc_meta>{{"state_delta":{{"chat_load":"{level.upper()}"}}}}</pc_meta>'
            )
            self.assertEqual(clean, "抱抱你～")
            self.assertEqual(meta.state_delta["chat_load"], level)

        # Invalid chat_load silently dropped (fail-open, zero crash).
        _, meta_bad = extract_trailing_meta(
            '嗯<pc_meta>{"state_delta":{"needs_maintain":false,"chat_load":"invalid_xyz"}}</pc_meta>'
        )
        self.assertNotIn("chat_load", meta_bad.state_delta)

        # Prompt contracts mention chat_load for private turns while keeping minimal group prompt compact.
        self.assertIn("chat_load", TRAILING_META_STATIC_INSTRUCTION)
        self.assertIn("chat_load", SLIM_TRAILING_META_RULE)

    def test_optional_life_homeostasis_configuration_keys(self):
        for key in (
            "homeostasis_enabled",
            "homeostasis_bimodal_nap_enabled",
            "homeostasis_chat_burst_window_seconds",
            "homeostasis_coregulation_hourly_cap_pct",
        ):
            self.assertIn(key, LIFE_DEFAULTS)
            self.assertIn(key, ROLE_SHARED_LIFE_FIELDS)
        field_ids = {f.field_id for f in life_configuration_fields()}
        self.assertIn("role.life.homeostasis_enabled", field_ids)
        self.assertIn("role.life.homeostasis_coregulation_hourly_cap_pct", field_ids)

        cfg = HomeostasisConfig.from_settings({
            "homeostasis_enabled": True,
            "homeostasis_bimodal_nap_enabled": False,
            "homeostasis_chat_burst_window_seconds": 120,
            "homeostasis_coregulation_hourly_cap_pct": 15,
        })
        self.assertFalse(cfg.bimodal_nap_enabled)
        self.assertEqual(cfg.chat_burst_window_seconds, 120)
        self.assertAlmostEqual(cfg.coregulation_hourly_cap, 0.15, places=4)


class HomeostasisEndToEndIntegrationTests(LifeFixture, unittest.IsolatedAsyncioTestCase):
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
                "operation_key": "enable-cal-hom",
                "edit_token": st["edit_token"],
                "role_edit_token": st["role_edit_token"],
                "changes": {"calendar_enabled": True},
            },
        )
        self.assertTrue(res.is_success, res)

    def _add_calendar(self, identifier: str, *, start: datetime, minutes: int, planning: dict):
        return self.app.calendar.command(
            self.task_context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key="create-" + identifier,
            planning=planning,
            data={
                "kind": "role_plan",
                "title": identifier,
                "detail": identifier,
                "schedule": json.loads(encode(Schedule(start, "Asia/Shanghai"))),
                "duration_minutes": minutes,
                "presence": "日常",
            },
        )

    def _insert_private_bubbles(self, *, count: int, at: datetime, step_seconds: int, turn_prefix: str = ""):
        NativeConversationObservations(self.app.messages)
        scope = self.task_context.scope
        role_id = self.task_context.role_binding.role.subject_id
        rb_json = json.dumps({
            "role": {"subject_id": role_id},
            "scope": {"bot_id": scope.bot_id, "installation_id": scope.installation_id, "kind": "private"},
        })
        ctx_json = json.dumps({"role_binding": json.loads(rb_json)})
        with self.runtime.transaction() as conn:
            for idx in range(count):
                ts = stamp(at + timedelta(seconds=idx * step_seconds))
                turn_id = f"{turn_prefix}-{idx // 10}" if turn_prefix else ""
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, ?, 'm', 'c', ?, ?, 'input', 'input_observed', ?, '{}', 'h', ?, ?, 'private', ?, '')""",
                    (
                        f"hom-obs-{turn_prefix}-{idx}-{ts}",
                        self.task_context.key,
                        turn_id,
                        f"hom-ev-{idx}-{ts}",
                        ctx_json,
                        ts,
                        ts,
                        rb_json,
                    ),
                )

    async def test_e2e_s4_to_s5_recovery_with_calendar_nap_chat_load_cep_and_mood_tide(self):
        await self.setup_life()
        await self._enable_calendar()
        clock = self.app.role_state.body_clock
        routine = self.manager.life
        owner_key = digest(role_owner(self.task_context))

        # Build S4 high-pressure day: 5h focus + 20 taxing turns.
        t_s4 = datetime(2026, 12, 29, 17, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_s4 - self.clock.now())
        self._add_calendar(
            "focus-morning",
            start=datetime(2026, 12, 29, 9, 0, tzinfo=SHANGHAI),
            minutes=180,
            planning={"activity_kind": "focus", "interruptibility": "do_not_disturb"},
        )
        self._add_calendar(
            "focus-afternoon",
            start=datetime(2026, 12, 29, 13, 30, tzinfo=SHANGHAI),
            minutes=120,
            planning={"activity_kind": "writing", "interruptibility": "busy"},
        )
        for i in range(20):
            record_chat_load_signal(
                self.runtime,
                owner_key,
                chat_load="taxing",
                at=t_s4 - timedelta(minutes=30 - i),
                turn_id=f"s4-tax-{i}",
            )
        # Add 40 group-chat turns matching a full high-pressure day.
        NativeConversationObservations(self.app.messages)
        scope = self.task_context.scope
        role_id = self.task_context.role_binding.role.subject_id
        grp_rb = json.dumps({
            "role": {"subject_id": role_id},
            "scope": {"bot_id": scope.bot_id, "installation_id": scope.installation_id, "kind": "group"},
        })
        grp_at = stamp(t_s4 - timedelta(hours=1))
        with self.runtime.transaction() as conn:
            for idx in range(40):
                conn.execute(
                    """INSERT INTO conversation_native_observations
                    (observation_id, context_key, memory_owner, conversation_owner, turn_id, event_id,
                     kind, delivery_state, context_json, source_json, content_hash, observed_at,
                     effective_at, scope_kind, role_binding_key, context_hash)
                    VALUES (?, 'grp-s4', 'm', 'c', ?, ?, 'input', 'input_observed', '{}', '{}', 'h', ?, ?, 'group', ?, '')""",
                    (f"s4-grp-{idx}", f"s4-gturn-{idx}", f"s4-gev-{idx}", grp_at, grp_at, grp_rb),
                )

        hom_s4 = clock.homeostasis(self.task_context, now=t_s4)
        wl_s4 = clock.workload(self.task_context, now=t_s4)
        prof_s4 = clock.profile(self.task_context, now=t_s4)
        self.assertGreater(hom_s4.allostatic_strain, 55.0)
        self.assertEqual(wl_s4, hom_s4.workload_score)
        # sleep_profile stays strictly KV-Cache-clean (5 stable keys, zero volatile floats).
        self.assertEqual(
            set(prof_s4.keys()),
            {"sleep_pressure", "sleep_debt_minutes", "workload_score", "awake_minutes", "has_sleep_history"},
        )

        # Now transition to S5: 25m nap + 40m park walk (ART) + CEP v2.5 map stroll + 5 soothing turns!
        nap_start = t_s4 + timedelta(minutes=5)
        self.clock.advance(nap_start - self.clock.now())
        nap = routine.start_sleep("s5-nap", 25, sleep_kind="nap")
        self.clock.advance(timedelta(minutes=25))
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(nap.activity_id)

        self._add_calendar(
            "park-walk-music",
            start=datetime(2026, 12, 29, 17, 35, tzinfo=SHANGHAI),
            minutes=40,
            planning={"activity_kind": "outing", "outing_kind": "walk", "interruptibility": "free"},
        )

        # Publish a real CEP v2.5 activity.interaction event on ActivityEventBus!
        bus = ActivityEventBus()
        hook = make_cep_activity_homeostasis_hook(self.runtime, lambda _p: owner_key)
        bus.subscribe(hook, domains=("map", "video", "music", "game"), phases=("end",))
        t_walk_end = datetime(2026, 12, 29, 18, 20, tzinfo=SHANGHAI).astimezone(timezone.utc)
        bus.publish(
            ActivityInteractionEvent(
                extension_id="map_companion",
                domain="map",
                phase="end",
                session_id="stroll-01",
                metadata={"outing_kind": "walk"},
                occurred_at=t_walk_end.timestamp(),
            )
        )
        bus.close()

        # Piggyback 5 soothing <pc_meta>.state_delta.chat_load turns via mark_dialogue_stale with turn_id!
        for i in range(5):
            ts = t_walk_end + timedelta(minutes=i + 1)
            self.app.state_maintenance.mark_dialogue_stale(
                self.task_context,
                text="辛苦啦，抱抱你",
                source="dialogue",
                at=ts,
                state_delta={"needs_maintain": False, "chat_load": "soothing"},
                turn_id=f"s5-sooth-{i}",
            )

        # Persist a SharedActivityDiarySeed via build_together_diary_seed using references.service.owner_key.
        seed = build_together_diary_seed(
            owner_key=references_owner_key(self.task_context),
            scope_key=self.task_context.key,
            mode="watch",
            title="一起看轻松动画",
            room_id="room-s5",
            epoch=1,
            local_date="2026-12-29",
            observed_at=t_walk_end + timedelta(minutes=2),
        )
        record_shared_activity_diary_seed(self.runtime, seed)

        state_owner_key = digest(["role-body.v1", role_owner(self.task_context)])
        mood_record = {
            "revision": 1,
            "updated_at": stamp(t_walk_end + timedelta(minutes=3)),
            "values": {"energy": 68, "mood": {"baseline": 6, "joy": 8, "anger": 1, "sorrow": 1, "fear": 1, "intensity": "mild", "description": "松了口气"}},
            "mood_dynamics": {
                "updated_at": stamp(t_walk_end + timedelta(minutes=3)),
                "baseline": 6,
                "axes": {"joy": 8, "anger": 1, "sorrow": 1, "fear": 1},
                "previous_axes": {"joy": 4, "anger": 5, "sorrow": 5, "fear": 4},
            },
        }
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO role_state_records(owner_key, record_id, revision, record_json, updated_at)
                   VALUES (?, 'current', 1, ?, ?)
                   ON CONFLICT(owner_key, record_id) DO UPDATE SET record_json = excluded.record_json""",
                (state_owner_key, encode(mood_record), stamp(t_walk_end + timedelta(minutes=3))),
            )

        t_s5 = datetime(2026, 12, 29, 18, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_s5 - self.clock.now())
        hom_s5 = clock.homeostasis(self.task_context, now=t_s5)
        wl_s5 = clock.workload(self.task_context, now=t_s5)

        # S5 MUST recover dramatically (never rise like 89 -> 92!) while keeping rich E!
        self.assertGreaterEqual(hom_s5.activity_engagement, hom_s4.activity_engagement - 2.0)
        self.assertLess(hom_s5.allostatic_strain, hom_s4.allostatic_strain - 20.0)
        self.assertLess(wl_s5, wl_s4 - 12)
        self.assertGreater(hom_s5.recovery_breakdown["nap_relief"], 0.10)
        self.assertGreater(hom_s5.recovery_breakdown["rest_activity_relief"], 0.10)
        self.assertGreater(hom_s5.recovery_breakdown["shared_activity_relief"], 0.08)
        self.assertGreater(hom_s5.recovery_breakdown["coregulation_relief"], 0.08)
        self.assertEqual(hom_s5.mood_tide, "rising")
        self.assertGreater(hom_s5.recovery_breakdown["mood_tide_multiplier"], 1.0)
        self.assertIsNotNone(hom_s5.borbely_sleep_pressure)

        # Verify bedtime receipt inherits dual-track quality (healthy E bonus, no low-strain penalty!)
        # AND preserves BOTH high-strain penalties and healthy bonuses through finish_due() morning wake!
        bed_at = datetime(2026, 12, 29, 23, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bed_at - self.clock.now())
        night = routine.start_sleep("s5-night", 480, sleep_kind="night")
        self.assertIsNotNone(night.sleep.activity_engagement)
        self.assertIsNotNone(night.sleep.allostatic_strain)
        self.assertGreater(night.sleep.quality_min, 82)
        wake_at = night.work.due_at
        self.clock.advance(wake_at - self.clock.now())
        woken = clock.finish_due(self.task_context, allow_oversleep=False)
        self.assertEqual(len(woken), 1)
        self.assertGreater(woken[0].sleep.quality_min, 82)
        routine._dreams.add(night.activity_id)
        await self.settle()

    async def test_e2e_no_retroactive_jump_high_strain_wake_signal_align_and_sql_plan(self):
        await self.setup_life()
        await self._enable_calendar()
        clock = self.app.role_state.body_clock
        routine = self.manager.life
        owner_key = digest(role_owner(self.task_context))

        # 1) 4h focus (08:00-12:00) + 8h quiet -> 1 engaged msg at 20:00 must not
        #    trigger a retroactive un-decay jump.
        self._add_calendar(
            "morning-focus-block",
            start=datetime(2026, 12, 29, 8, 0, tzinfo=SHANGHAI),
            minutes=240,
            planning={"activity_kind": "focus", "interruptibility": "do_not_disturb"},
        )
        t_2000 = datetime(2026, 12, 29, 20, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_2000 - self.clock.now())
        before_msg = clock.homeostasis(self.task_context, now=t_2000)
        record_chat_load_signal(
            self.runtime, owner_key, chat_load="engaged", at=t_2000, turn_id="single-engaged-2000"
        )
        after_msg = clock.homeostasis(self.task_context, now=t_2000)
        delta_strain = after_msg.allostatic_strain - before_msg.allostatic_strain
        self.assertGreater(delta_strain, 0.5)
        self.assertLess(delta_strain, 3.0, f"Retroactive un-decay jump detected: +{delta_strain}")

        # 2) _align_private_turns_with_signals with mixed ID + untagged never drops/double-counts.
        aligned = clock._align_private_turns_with_signals(
            [{"turn_key": "burst:0", "ended_at": t_2000, "chat_load": ""}],
            [
                {"id": "unmatched-turn-id", "chat_load": "taxing", "_ts": t_2000 - timedelta(minutes=1)},
                {"id": "", "chat_load": "soothing", "_ts": t_2000},
            ],
        )
        loads = [load for _, load in aligned]
        self.assertEqual(loads.count("taxing"), 1)
        self.assertEqual(loads.count("soothing"), 1)

        # 3) Repeated mark_dialogue_stale with same turn_id (multi-bubble) deduplicates to 1 signal.
        for _ in range(4):
            self.app.state_maintenance.mark_dialogue_stale(
                self.task_context,
                text="多气泡测试",
                source="dialogue",
                at=t_2000 + timedelta(seconds=5),
                state_delta={"needs_maintain": False, "chat_load": "taxing"},
                turn_id="dedup-multi-bubble-turn-1",
            )
        recorded = [
            s for s in read_chat_load_signals(
                self.runtime, owner_key,
                window_start=t_2000 - timedelta(minutes=5),
                window_end=t_2000 + timedelta(minutes=5),
            )
            if s.get("id") == "dedup-multi-bubble-turn-1"
        ]
        self.assertEqual(len(recorded), 1)

        # 4) High-strain bedtime (E=20, A=85, W=66 -> (70, 88)) stays (70, 88) on finish_due.
        from companion_v2.role_work.life.physiology import sleep_receipt
        from companion_v2.role_work.models import RoleActivity, RoleActivityState as State
        from companion_v2.role_work.work_models import RoleWorkSpec

        hi_receipt = sleep_receipt(
            kind="night",
            base_need_minutes=480,
            target_minutes=480,
            workload_score=66,
            sleep_debt_minutes=0,
            activity_engagement=20.0,
            allostatic_strain=85.0,
        )
        self.assertEqual((hi_receipt.quality_min, hi_receipt.quality_max), (70, 88))
        bed_hi = t_2000 + timedelta(hours=3)
        self.clock.advance(bed_hi - self.clock.now())
        hi_act = self.app.role_life.add_activity(
            RoleActivity(
                "hi-strain-night",
                routine.owner.persona_id,
                self.task_context.scope,
                bed_hi,
                State.ACTIVE,
                description="夜间睡眠",
                work=RoleWorkSpec("sleep", self.task_context.key, "hi-strain-req", due_at=bed_hi + timedelta(hours=8)),
                sleep=hi_receipt,
            )
        )
        self.clock.advance(timedelta(hours=8))
        woke_hi = clock.finish_due(self.task_context, allow_oversleep=False)
        self.assertEqual(len(woke_hi), 1)
        self.assertEqual((woke_hi[0].sleep.quality_min, woke_hi[0].sleep.quality_max), (70, 88))
        routine._dreams.add(hi_act.activity_id)

        # 5) Unrelated runtime_metadata writes do not bust body_clock.homeostasis cache.
        t_cache = self.clock.now()
        snap_before = clock.homeostasis(self.task_context, now=t_cache)
        stats_1 = self.runtime._read_cache.stats()
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_metadata(key, value) VALUES ('unrelated:heartbeat', '1')"
            )
        snap_after = clock.homeostasis(self.task_context, now=t_cache)
        stats_2 = self.runtime._read_cache.stats()
        self.assertEqual(snap_before, snap_after)
        self.assertGreater(stats_2["hits"], stats_1["hits"])

        # 6) EXPLAIN QUERY PLAN for multi-hash private turn lookup has zero TEMP B-TREE,
        #    and private turn-folded observation lookup uses COVERING INDEX!
        from companion_v2.conversation.native_turns import NativeConversationTurns
        NativeConversationTurns(self.runtime)
        plan_direct = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT 1 FROM conversation_native_turns
                   WHERE context_key = ?
                     AND observed_at >= ? AND observed_at <= ?
                     AND (last_sent_at >= ? OR phase_at >= ? OR observed_at >= ?)
                   LIMIT 1""",
                (
                    self.task_context.key,
                    stamp(t_cache - timedelta(hours=2)),
                    stamp(t_cache),
                    stamp(t_cache - timedelta(minutes=10)),
                    stamp(t_cache - timedelta(minutes=10)),
                    stamp(t_cache - timedelta(minutes=10)),
                ),
            )
        )
        self.assertNotIn("TEMP B-TREE", plan_direct.upper())
        plan_multi_hash = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT 1 FROM conversation_native_turns
                   WHERE context_hash IN (?, ?)
                     AND observed_at >= ? AND observed_at <= ?
                     AND (last_sent_at >= ? OR phase_at >= ? OR observed_at >= ?)
                   LIMIT 1""",
                (
                    "hash-a",
                    "hash-b",
                    stamp(t_cache - timedelta(hours=2)),
                    stamp(t_cache),
                    stamp(t_cache - timedelta(minutes=10)),
                    stamp(t_cache - timedelta(minutes=10)),
                    stamp(t_cache - timedelta(minutes=10)),
                ),
            )
        )
        self.assertNotIn("TEMP B-TREE", plan_multi_hash.upper())
        self.assertIn("idx_native_turns_context_hash", plan_multi_hash)

        plan_obs_cov = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT turn_id, observed_at FROM conversation_native_observations
                   WHERE kind = 'input'
                     AND context_hash IN (?, ?)
                     AND observed_at >= ? AND observed_at <= ?
                     AND delivery_state = 'input_observed'""",
                (
                    "hash-a",
                    "hash-b",
                    stamp(t_cache - timedelta(hours=24)),
                    stamp(t_cache),
                ),
            )
        )
        self.assertIn("COVERING INDEX", plan_obs_cov.upper())

        # 7) Single source of truth (zero split-brain / zero meal cliff) and true master switch.
        t_chat = t_cache + timedelta(hours=2)
        self.clock.advance(t_chat - self.clock.now())
        self._insert_private_bubbles(count=30, at=t_chat - timedelta(minutes=30), step_seconds=45, turn_prefix="p11")
        hom_pre_meal = clock.homeostasis(self.task_context, now=t_chat)
        wl_pre_meal = clock.workload(self.task_context, now=t_chat)
        self.assertEqual(wl_pre_meal, hom_pre_meal.workload_score)
        self._add_calendar(
            "p11-lunch",
            start=t_chat.astimezone(SHANGHAI) - timedelta(minutes=45),
            minutes=30,
            planning={"activity_kind": "meal", "interruptibility": "free"},
        )
        hom_post_meal = clock.homeostasis(self.task_context, now=t_chat)
        wl_post_meal = clock.workload(self.task_context, now=t_chat)
        self.assertEqual(wl_post_meal, hom_post_meal.workload_score)
        self.assertLessEqual(hom_post_meal.allostatic_strain, hom_pre_meal.allostatic_strain)
        self.assertLessEqual(abs(wl_post_meal - wl_pre_meal), 2)

        await self.configure(homeostasis_enabled=False)
        status_off = self.manager.status(self.core)["sleep_schedule"]
        self.assertNotIn("allostatic_strain", status_off["physiology"])
        self.assertNotIn("activity_engagement", status_off["physiology"])
        await self.settle()

    async def test_e2e_real_host_cep_subscriber_multi_bubble_dedup_and_shared_effort_credits(self):
        from dataclasses import replace as dc_replace
        from astrbot_host.core_reply_observations import CoreReplyObservations
        from astrbot_host.extension_bus import CompanionExtensionBus, EXTENSION_BUS_ATTRIBUTE
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.role_work.shared_activity_seed import build_game_diary_seed
        from types import SimpleNamespace as NS

        await self.setup_life()
        clock = self.app.role_state.body_clock
        now = datetime(2026, 12, 29, 15, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        # 1) MultiHostSession._bind_homeostasis_activity_subscriber + read-only live active bus query.
        native_ctx = NS()
        bus = CompanionExtensionBus()
        setattr(native_ctx, EXTENSION_BUS_ATTRIBUTE, bus)
        stub_session = MultiHostSession.__new__(MultiHostSession)
        stub_session.runtime = self.runtime
        stub_session.application = self.app
        stub_session.settings = NS(all_targets=())
        stub_session._activity_bus_tokens = []
        stub_session._bind_homeostasis_activity_subscriber(native_ctx)
        self.assertEqual(len(stub_session._activity_bus_tokens), 1)

        # Attach the exact same pure read-only live active-activity query port used by MultiHostSession!
        self.runtime.list_active_cep_activities = lambda *, role_id="", window_id="", now=None: tuple(
            bus.activity_events.snapshot_active_activities(role_id=role_id, window_id=window_id, now=now)
        )

        # Publish an in-flight "start" event -> pure read-only snapshot picks it up without pruning!
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="map_companion",
                domain="map",
                phase="start",
                session_id="live-stroll-99",
                role_id=self.task_context.role_binding.role.subject_id,
                window_id=self.task_context.key,
                metadata={"outing_kind": "walk"},
                occurred_at=(now - timedelta(minutes=2)).timestamp(),
            )
        )
        # Publish a completed "end" event -> async MultiHostSession subscriber persists off-loop!
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="video_watch",
                domain="video",
                phase="end",
                session_id="watch-99",
                role_id=self.task_context.role_binding.role.subject_id,
                window_id=self.task_context.key,
                occurred_at=(now - timedelta(minutes=1)).timestamp(),
            )
        )
        shared_summary = clock._read_shared_activity_summary(
            self.task_context, window_start=now - timedelta(hours=1), window_end=now, include_live_active=True
        )
        self.assertGreaterEqual(shared_summary["count"], 2)

        # Read-only homeostasis(ctx, now=future) must not prune live sessions on bus.
        _future_hom = clock.homeostasis(self.task_context, now=now + timedelta(hours=5))
        self.assertEqual(len(bus.activity_events.snapshot_active_activities(now=now.timestamp())), 1)

        # Historical pre-sleep window (include_live_active=False) never leaks live session.
        pre_summary = clock._read_shared_activity_summary(
            self.task_context,
            window_start=now - timedelta(hours=24),
            window_end=now - timedelta(hours=8),
            include_live_active=False,
        )
        self.assertEqual(pre_summary["count"], 0)

        # Single Together room emitting both CEP end (custom) and diary seed deduplicates to 1.
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="together",
                domain="custom",
                phase="end",
                session_id="room-dedup-abc",
                role_id=self.task_context.role_binding.role.subject_id,
                window_id=self.task_context.key,
                metadata={"room_id": "room-dedup-abc"},
                occurred_at=(now - timedelta(minutes=3)).timestamp(),
            )
        )
        dedup_seed = build_together_diary_seed(
            owner_key=references_owner_key(self.task_context),
            scope_key=self.task_context.key,
            mode="watch",
            title="去重测试",
            room_id="room-dedup-abc",
            epoch=1,
            local_date="2026-12-29",
            observed_at=now - timedelta(minutes=3),
        )
        record_shared_activity_diary_seed(self.runtime, dedup_seed)
        dedup_summary = clock._read_shared_activity_summary(
            self.task_context, window_start=now - timedelta(minutes=4), window_end=now - timedelta(minutes=2)
        )
        self.assertEqual(dedup_summary["count"], 1)
        self.assertAlmostEqual(dedup_summary["events"][0][1].engagement_credit, 3.5, places=3)

        # Verify unsubscribe works cleanly (no leaked subscriber after teardown).
        for act_bus, token in tuple(stub_session._activity_bus_tokens):
            self.assertTrue(act_bus.unsubscribe(token))
        stub_session._activity_bus_tokens.clear()
        bus.close()

        # 2) Competitive game seed effort_credits raises allostatic_strain.
        before_comp = clock.homeostasis(self.task_context, now=now)
        base_game_seed = build_game_diary_seed(
            owner_key=references_owner_key(self.task_context),
            scope_key=self.task_context.key,
            room_id="gomoku-comp-1",
            game_type="gomoku",
            outcome="player_win",
            score_summary="五子棋高强度连败三局",
            moves=64,
            local_date="2026-12-29",
            observed_at=now - timedelta(seconds=30),
        )
        comp_seed = dc_replace(
            base_game_seed,
            metadata=tuple(sorted((*base_game_seed.metadata, ("intensity", "competitive")))),
        )
        record_shared_activity_diary_seed(self.runtime, comp_seed)
        after_comp = clock.homeostasis(self.task_context, now=now)
        self.assertGreater(after_comp.allostatic_strain, before_comp.allostatic_strain)

        # 3) CoreReplyObservations multi-bubble send_returned records chat_load once.
        recorded_calls = []

        def _capture_stale(ctx, *, text="", source="dialogue", at=None, state_delta=None,
                           turn_intent_bundle=None, turn_id=""):
            recorded_calls.append((turn_id, dict(state_delta) if isinstance(state_delta, dict) else None))
            return False

        stub_obs_session = NS(
            runtime=self.runtime,
            application=NS(
                messages=NS(trailing_meta_active=True),
                state_maintenance=NS(_input_epochs={}, mark_dialogue_stale=_capture_stale),
                notify=lambda: None,
            ),
            now=lambda: now,
            authorize=lambda _ctx: None,
        )
        obs = CoreReplyObservations.__new__(CoreReplyObservations)
        obs.session = stub_obs_session
        obs.owner = NS(capture_output=lambda *a, **kw: "ref-1")
        obs._latest_state_delta = {}
        obs._deferred_inputs = {}
        obs._pending = set()
        obs._closed = False
        obs._apply_deferred_feedback_sync = lambda _p: None
        obs._schedule = lambda fn, **_kw: (fn(), None)[1]

        prepared = {
            "context": self.task_context,
            "turn_id": "multi-bubble-real-turn-42",
            "event_id": "ev-42",
            "text": "好难啊帮我排查一下",
            "trailing_meta_enabled": True,
            "trailing_meta": {"state_delta": {"needs_maintain": False, "chat_load": "taxing"}},
        }
        # Simulate 3 split outbound bubbles firing send_returned for the SAME turn!
        obs.output(prepared, "第一条气泡", state="send_returned")
        obs.output(prepared, "第二条气泡", state="send_returned")
        obs.output(prepared, "第三条气泡", state="send_returned")

        chat_load_hits = [
            (tid, delta.get("chat_load"))
            for tid, delta in recorded_calls
            if isinstance(delta, dict) and delta.get("chat_load")
        ]
        self.assertEqual(chat_load_hits, [("multi-bubble-real-turn-42", "taxing")])
        await self.settle()

    async def test_e2e_200_rapid_chatty_bubbles_fold_into_merged_turns_and_never_blow_up(self):
        await self.setup_life()
        clock = self.app.role_state.body_clock
        t_start = datetime(2026, 12, 29, 14, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        # 200 untagged rapid short bubbles spaced 3s apart (10 minutes of chatty QQ messages).
        self._insert_private_bubbles(count=200, at=t_start, step_seconds=3, turn_prefix="")
        t_now = t_start + timedelta(minutes=15)
        self.clock.advance(t_now - self.clock.now())

        # Merged into bounded burst turns (~17 instead of 200!) -> workload stays gentle!
        wl = clock.workload(self.task_context, now=t_now)
        hom = clock.homeostasis(self.task_context, now=t_now)
        self.assertLess(wl, 22, f"200 rapid bubbles blew up workload to {wl}")
        self.assertLess(hom.allostatic_strain, 15.0)
        await self.settle()

    async def test_e2e_100_soothing_spam_via_mark_dialogue_stale_strictly_bounded(self):
        await self.setup_life()
        await self._enable_calendar()
        clock = self.app.role_state.body_clock
        owner_key = digest(role_owner(self.task_context))
        t0 = datetime(2026, 12, 29, 16, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t0 - self.clock.now())
        self._add_calendar(
            "hard-sprint",
            start=datetime(2026, 12, 29, 10, 0, tzinfo=SHANGHAI),
            minutes=300,
            planning={"activity_kind": "focus", "interruptibility": "do_not_disturb"},
        )
        for i in range(25):
            record_chat_load_signal(
                self.runtime, owner_key, chat_load="taxing", at=t0 - timedelta(minutes=30 - i), turn_id=f"tx-{i}"
            )
        before = clock.homeostasis(self.task_context, now=t0)

        # Prompt-injection / spam attack: 100 soothing messages inside 20 minutes!
        for i in range(100):
            ts = t0 + timedelta(seconds=10 * (i + 1))
            self.app.state_maintenance.mark_dialogue_stale(
                self.task_context,
                text="抱抱",
                source="dialogue",
                at=ts,
                state_delta={"needs_maintain": False, "chat_load": "soothing"},
                turn_id=f"spam-sooth-{i}",
            )
        t_after = t0 + timedelta(minutes=20)
        self.clock.advance(t_after - self.clock.now())
        after = clock.homeostasis(self.task_context, now=t_after)

        self.assertLessEqual(after.recovery_breakdown["coregulation_relief"], CO_REGULATION_HOURLY_CAP + 1e-4)
        # Even after 100 soothing messages, strain cannot be wiped to 0!
        self.assertGreater(after.allostatic_strain, before.allostatic_strain * 0.72)
        await self.settle()

    async def test_sql_legacy_index_upgrade_group_plan_snapshot_projection_and_borbely_e(self):
        from companion_v2.conversation.native_turns import NativeConversationTurns
        from companion_v2.role_work.state.snapshot_projection import read_body_clock_projection
        from companion_v2.storage.hot_indexes import ensure_archive_and_native_indexes
        from companion_v2.storage.native_dedup import has_unhashed_context_rows

        await self.setup_life()
        clock = self.app.role_state.body_clock
        routine = self.manager.life
        owner_key = digest(role_owner(self.task_context))
        NativeConversationTurns(self.runtime)
        NativeConversationObservations(self.app.messages)

        # 1) Legacy 4-column idx_native_obs_kind_hash_obs_delivery auto-upgrades to 5-col covering index.
        with self.runtime.transaction() as conn:
            conn.execute('DROP INDEX IF EXISTS "idx_native_obs_kind_hash_obs_delivery"')
            conn.execute(
                "CREATE INDEX idx_native_obs_kind_hash_obs_delivery "
                "ON conversation_native_observations(kind, context_hash, delivery_state, observed_at)"
            )
            upgraded = ensure_archive_and_native_indexes(conn)
        self.assertIn("idx_native_obs_kind_hash_obs_delivery", upgraded)
        plan_upgraded = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT turn_id, observed_at FROM conversation_native_observations
                   WHERE kind = 'input' AND context_hash IN (?, ?)
                     AND delivery_state = 'input_observed'
                     AND observed_at >= ? AND observed_at <= ?""",
                ("h1", "h2", "2026-12-28T00:00:00+00:00", "2026-12-29T00:00:00+00:00"),
            )
        )
        self.assertIn("COVERING INDEX idx_native_obs_kind_hash_obs_delivery", plan_upgraded)

        # 2) Modern deduped DB short-circuits has_unhashed_context_rows == False, and
        #    legacy split query uses idx_native_turns_context_hash with bounded observed_at!
        self.assertFalse(has_unhashed_context_rows(self.runtime, "conversation_native_turns"))
        plan_legacy_turn = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT scope_kind, observed_at, phase_at, last_sent_at, role_binding_key, context_json
                   FROM conversation_native_turns
                   WHERE context_hash = '' AND observed_at >= ? AND observed_at <= ?""",
                ("2026-12-29T00:00:00+00:00", "2026-12-29T02:00:00+00:00"),
            )
        )
        self.assertIn("idx_native_turns_context_hash", plan_legacy_turn)
        self.assertIn("observed_at>", plan_legacy_turn)
        self.assertNotIn("TEMP B-TREE", plan_legacy_turn.upper())

        # 3) Group interaction assistant query uses bounded index seek (0 MULTI-INDEX OR / 0 TEMP B-TREE).
        plan_grp_asst = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT turn_id, observation_id, observed_at
                   FROM conversation_native_observations
                   WHERE kind = 'assistant' AND context_hash IN (?, ?)
                     AND observed_at >= ? AND observed_at <= ?
                     AND delivery_state IN ('output_observed', 'send_returned')""",
                ("g1", "g2", "2026-12-28T00:00:00+00:00", "2026-12-29T00:00:00+00:00"),
            )
        )
        self.assertTrue(
            "idx_native_obs_kind_hash_obs_delivery" in plan_grp_asst
            or "idx_native_obs_context_hash" in plan_grp_asst,
            plan_grp_asst,
        )
        self.assertIn("observed_at>", plan_grp_asst)
        self.assertNotIn("MULTI-INDEX", plan_grp_asst.upper())
        self.assertNotIn("TEMP B-TREE", plan_grp_asst.upper())

        # 4) read_body_clock_projection exposes live dual-track fields while body_clock.read() stays
        #    KV-Cache pure, and borbely_sleep_pressure uses today's real engagement E.
        bed = datetime(2026, 12, 29, 0, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(bed - self.clock.now())
        night = routine.start_sleep("borbely-night", 480, sleep_kind="night")
        self.clock.advance(timedelta(hours=8))
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(night.activity_id)

        t_check = bed + timedelta(hours=16)
        self.clock.advance(t_check - self.clock.now())
        hom_idle = clock.homeostasis(self.task_context, now=t_check)
        for i in range(40):
            record_chat_load_signal(
                self.runtime,
                owner_key,
                chat_load="engaged",
                at=t_check - timedelta(minutes=60 - i),
                turn_id=f"borbely-eng-{i}",
            )
        hom_engaged = clock.homeostasis(self.task_context, now=t_check)
        self.assertGreater(hom_engaged.activity_engagement, 35.0)
        self.assertGreater(hom_engaged.borbely_sleep_pressure, hom_idle.borbely_sleep_pressure)

        proj = read_body_clock_projection(self.app, self.runtime, self.task_context, now=t_check)
        self.assertIsNotNone(proj)
        self.assertIn("activity_engagement", proj)
        self.assertIn("allostatic_strain", proj)
        self.assertAlmostEqual(proj["activity_engagement"], hom_engaged.activity_engagement, places=2)
        raw_read = clock.read(self.task_context, now=t_check)
        self.assertNotIn("activity_engagement", raw_read)
        self.assertNotIn("allostatic_strain", raw_read)
        await self.settle()

    async def test_e2e_continuous_sleep_monotonicity_anti_eviction_legacy_open_and_multibot_cep(self):
        from dataclasses import replace as dc_replace
        import tempfile
        from astrbot_host.extension_bus import CompanionExtensionBus, EXTENSION_BUS_ATTRIBUTE
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.storage.native_conversation_schema import ensure_native_conversation_schema
        from companion_v2.storage.runtime import StorageRuntime
        from types import SimpleNamespace as NS

        await self.setup_life()
        await self._enable_calendar()
        clock = self.app.role_state.body_clock
        routine = self.manager.life
        owner_key = digest(role_owner(self.task_context))

        # 1) Scenario B1: 30 morning taxing turns + 50m nap -> 22:00 bedtime: 29m -> 30m MUST NOT jump up!
        t_morning = datetime(2026, 12, 29, 10, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        for i in range(30):
            record_chat_load_signal(
                self.runtime, owner_key, chat_load="taxing", at=t_morning + timedelta(minutes=i), turn_id=f"b1-tx-{i}"
            )
        t_nap = datetime(2026, 12, 29, 13, 30, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_nap - self.clock.now())
        nap = routine.start_sleep("b1-nap", 50, sleep_kind="nap")
        self.clock.advance(timedelta(minutes=50))
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(nap.activity_id)

        t_bed = datetime(2026, 12, 29, 22, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed - self.clock.now())
        night_b1 = routine.start_sleep("b1-night", 480, sleep_kind="night")
        self.clock.advance(timedelta(minutes=29))
        hom_29 = clock.homeostasis(self.task_context, now=self.clock.now())
        self.clock.advance(timedelta(minutes=1))
        hom_30 = clock.homeostasis(self.task_context, now=self.clock.now())
        self.assertLessEqual(hom_30.allostatic_strain, hom_29.allostatic_strain)
        self.assertLessEqual(hom_30.workload_score, hom_29.workload_score)
        self.assertGreater(hom_30.recovery_breakdown["nap_relief"], 0.15)
        self.clock.advance(night_b1.work.due_at - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(night_b1.activity_id)

        # 2) Scenario B2: Full 8h Night1 cleared yesterday's stress -> Night2 29m->30m MUST NOT resurrect it!
        t_bed2 = datetime(2026, 12, 30, 21, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_bed2 - self.clock.now())
        night_b2 = routine.start_sleep("b2-night", 480, sleep_kind="night")
        self.clock.advance(timedelta(minutes=29))
        hom2_29 = clock.homeostasis(self.task_context, now=self.clock.now())
        self.clock.advance(timedelta(minutes=1))
        hom2_30 = clock.homeostasis(self.task_context, now=self.clock.now())
        self.assertLessEqual(hom2_30.allostatic_strain, hom2_29.allostatic_strain)
        self.assertLess(hom2_30.allostatic_strain, 5.0)
        self.clock.advance(night_b2.work.due_at - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(night_b2.activity_id)

        # 3) Anti-eviction: 300 rapid soothing turns NEVER evict earlier 25 taxing signals from ring buffer!
        t_day3 = datetime(2026, 12, 31, 10, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_day3 - self.clock.now())
        self._insert_private_bubbles(count=25, at=t_day3, step_seconds=60, turn_prefix="evict-tx")
        for i in range(25):
            record_chat_load_signal(
                self.runtime,
                owner_key,
                chat_load="taxing",
                at=t_day3 + timedelta(minutes=i),
                turn_id=f"evict-tx-{i // 10}" if False else f"tax-keep-{i}",
            )
        t_before_spam = t_day3 + timedelta(minutes=50)
        self.clock.advance(t_before_spam - self.clock.now())
        before_spam = clock.homeostasis(self.task_context, now=t_before_spam)
        self.assertGreater(before_spam.allostatic_strain, 45.0)

        t_spam_start = t_day3 + timedelta(hours=1)
        for i in range(300):
            record_chat_load_signal(
                self.runtime,
                owner_key,
                chat_load="soothing",
                at=t_spam_start + timedelta(seconds=i * 2),
                turn_id=f"sooth-flood-{i}",
            )
        t_after_spam = t_spam_start + timedelta(minutes=10)
        self.clock.advance(t_after_spam - self.clock.now())
        sigs = read_chat_load_signals(
            self.runtime, owner_key, window_start=t_day3 - timedelta(minutes=5), window_end=t_after_spam
        )
        taxing_remaining = sum(1 for s in sigs if s.get("chat_load") == "taxing")
        self.assertEqual(taxing_remaining, 25)
        after_spam = clock.homeostasis(self.task_context, now=t_after_spam)
        self.assertLessEqual(after_spam.recovery_breakdown["coregulation_relief"], CO_REGULATION_HOURLY_CAP + 1e-4)
        self.assertGreater(after_spam.allostatic_strain, before_spam.allostatic_strain * 0.72)

        # 4) Calendar overlap: stronger recovery ('rest' 1.2) beats earlier weaker recovery ('meal' 0.5)!
        self._add_calendar(
            "early-meal",
            start=datetime(2026, 12, 31, 12, 55, tzinfo=SHANGHAI),
            minutes=65,
            planning={"activity_kind": "meal", "interruptibility": "free"},
        )
        self._add_calendar(
            "strong-rest",
            start=datetime(2026, 12, 31, 13, 0, tzinfo=SHANGHAI),
            minutes=60,
            planning={"activity_kind": "rest", "interruptibility": "free"},
        )
        t_1405 = datetime(2026, 12, 31, 14, 5, tzinfo=SHANGHAI).astimezone(timezone.utc)
        cal_bd = clock._completed_calendar_breakdown(
            self.task_context, t_1405, window_start=t_1405 - timedelta(hours=2), window_end=t_1405
        )
        self.assertAlmostEqual(cal_bd["rest_minutes"], 5.0 * 0.5 + 60.0 * 1.2, places=2)

        # 5) Live CEP: optional empty window_id preserved + zero cross-window cache pollution + multi-bot unambiguous!
        self.clock.advance(t_1405 - self.clock.now())
        native_ctx = NS()
        bus = CompanionExtensionBus()
        setattr(native_ctx, EXTENSION_BUS_ATTRIBUTE, bus)
        self.runtime.list_active_cep_activities = lambda *, role_id="", window_id="", now=None: tuple(
            bus.activity_events.snapshot_active_activities(role_id=role_id, window_id=window_id, now=now)
        )
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="music_player",
                domain="music",
                phase="start",
                session_id="no-win-music-1",
                role_id=self.task_context.role_binding.role.subject_id,
                window_id="",
                occurred_at=(t_1405 - timedelta(minutes=2)).timestamp(),
            ),
            now=t_1405.timestamp(),
        )
        other_scope = dc_replace(self.task_context.scope, native_scope_id="other-private-win")
        other_window_ctx = dc_replace(
            self.task_context,
            role_binding=dc_replace(self.task_context.role_binding, scope=other_scope),
            audience=dc_replace(self.task_context.audience, scope=other_scope),
        )
        hom_win_b = clock.homeostasis(other_window_ctx, now=t_1405)
        hom_win_a = clock.homeostasis(self.task_context, now=t_1405)
        self.assertGreaterEqual(hom_win_b.channel_breakdown["shared_events"], 1.0)
        self.assertGreaterEqual(hom_win_a.channel_breakdown["shared_events"], 1.0)

        # Multi-bot ambiguity guard on MultiHostSession._bind_homeostasis_activity_subscriber:
        bot2_scope = dc_replace(
            self.task_context.scope,
            bot_id="bot-two",
            native_scope_id="bot2-win",
        )
        bot2_ctx = dc_replace(
            self.task_context,
            role_binding=dc_replace(self.task_context.role_binding, scope=bot2_scope),
            audience=dc_replace(self.task_context.audience, scope=bot2_scope),
        )
        stub_multi = MultiHostSession.__new__(MultiHostSession)
        stub_multi.runtime = self.runtime
        stub_multi.application = NS(
            state_maintenance=NS(bindings={
                self.task_context.key: (self.task_context, "inst", None),
                bot2_ctx.key: (bot2_ctx, "inst", None),
            }),
            life_runtime=NS(routines={}),
        )
        stub_multi.settings = NS(all_targets=())
        stub_multi._activity_bus_tokens = []
        stub_multi._bind_homeostasis_activity_subscriber(native_ctx)
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="video_ext",
                domain="video",
                phase="end",
                session_id="ambig-multibot-1",
                role_id=self.task_context.role_binding.role.subject_id,
                window_id="",
                occurred_at=(t_1405 - timedelta(seconds=10)).timestamp(),
            ),
            now=t_1405.timestamp(),
        )
        from companion_v2.role_work.life.homeostasis import read_cep_homeostasis_events
        ambig_recorded = [
            e for e in read_cep_homeostasis_events(
                self.runtime, owner_key, window_start=t_1405 - timedelta(minutes=5), window_end=t_1405
            )
            if e.get("session_id") == "ambig-multibot-1"
        ]
        self.assertEqual(ambig_recorded, [])
        bus.close()

        # 6) Real StorageRuntime.open() upgrades legacy 4-col index even when existing_indexes is passed!
        with tempfile.TemporaryDirectory() as tmpdir:
            rt1 = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-upg")
            try:
                ensure_native_conversation_schema(rt1)
                with rt1.transaction() as conn:
                    conn.execute('DROP INDEX IF EXISTS "idx_native_obs_kind_hash_obs_delivery"')
                    conn.execute(
                        "CREATE INDEX idx_native_obs_kind_hash_obs_delivery "
                        "ON conversation_native_observations(kind, context_hash, delivery_state, observed_at)"
                    )
            finally:
                rt1.close()
            rt2 = StorageRuntime.open(data_root=Path(tmpdir), installation_id="inst-upg")
            try:
                idx_row = rt2.read_one(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_native_obs_kind_hash_obs_delivery'",
                    (),
                )
                self.assertIsNotNone(idx_row)
                self.assertIn("turn_id", str(idx_row["sql"]))
                plan_reopen = " | ".join(
                    str(r["detail"])
                    for r in rt2.read_all(
                        """EXPLAIN QUERY PLAN
                           SELECT turn_id, observed_at FROM conversation_native_observations
                           WHERE kind = 'input' AND context_hash IN (?, ?)
                             AND delivery_state = 'input_observed'
                             AND observed_at >= ? AND observed_at <= ?""",
                        ("h1", "h2", "2026-12-28T00:00:00+00:00", "2026-12-29T00:00:00+00:00"),
                    )
                )
                self.assertIn("COVERING INDEX idx_native_obs_kind_hash_obs_delivery", plan_reopen)
            finally:
                rt2.close()

        # 7) V2 conversation_batches query plan has zero USE TEMP B-TREE FOR GROUP BY!
        plan_v2 = " | ".join(
            str(r["detail"])
            for r in self.runtime.read_all(
                """EXPLAIN QUERY PLAN
                   SELECT b.batch_id, b.created_at
                   FROM conversation_inputs i
                   JOIN conversation_batches b ON b.batch_id = i.batch_id
                   WHERE b.created_at >= ? AND b.created_at <= ? AND i.withdrawn = 0
                     AND json_extract(b.context_json, '$.role_binding.scope.kind') = 'private'
                     AND json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
                     AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?""",
                (
                    stamp(t_1405 - timedelta(hours=24)),
                    stamp(t_1405),
                    self.task_context.scope.installation_id,
                    self.task_context.scope.bot_id,
                    self.task_context.role_binding.role.subject_id,
                ),
            )
        )
        self.assertNotIn("TEMP B-TREE", plan_v2.upper())
        await self.settle()

    async def test_e2e_multibot_live_cep_isolation_dual_queue_savepoint_and_guard_contracts(self):
        from dataclasses import replace as dc_replace
        import sqlite3
        from types import SimpleNamespace as NS

        from astrbot_host.extension_bus import CompanionExtensionBus, EXTENSION_BUS_ATTRIBUTE
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.cep.events import ActivityInteractionEvent
        from companion_v2.conversation.native_turns import has_recent_private_turn_for_role
        from companion_v2.foundation.refs import ScopeKind
        from companion_v2.role_work.life.homeostasis import (
            _append_ring_record,
            _read_ring_records,
            read_cep_homeostasis_events,
            record_cep_homeostasis_event,
        )
        from companion_v2.storage.hot_indexes import HotIndexSpec, _install_index_specs

        await self.setup_life()
        clock = self.app.role_state.body_clock
        owner_a = digest(role_owner(self.task_context))
        now = datetime(2026, 12, 29, 15, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        # 1) Multi-Bot live CEP active session isolation (publish_activity omits metadata.bot_id!).
        bot_b_scope = dc_replace(self.task_context.scope, bot_id="bot-B", native_scope_id="win-bot-b")
        bot_b_ctx = dc_replace(
            self.task_context,
            role_binding=dc_replace(self.task_context.role_binding, scope=bot_b_scope),
            audience=dc_replace(self.task_context.audience, scope=bot_b_scope),
        )
        owner_b = digest(role_owner(bot_b_ctx))
        self.assertNotEqual(owner_a, owner_b)

        native_ctx = NS()
        bus = CompanionExtensionBus()
        setattr(native_ctx, EXTENSION_BUS_ATTRIBUTE, bus)
        stub_multi = MultiHostSession.__new__(MultiHostSession)
        stub_multi.runtime = self.runtime
        stub_multi.application = NS(
            state_maintenance=NS(bindings={
                self.task_context.key: (self.task_context, "inst", None),
                bot_b_ctx.key: (bot_b_ctx, "inst", None),
            }),
            life_runtime=NS(routines={}),
        )
        stub_multi.settings = NS(all_targets=())
        stub_multi._activity_bus_tokens = []

        def _host_list_active(*, owner_key="", role_id="", window_id="", now=None):
            items = bus.activity_events.snapshot_active_activities(role_id=role_id, window_id=window_id, now=now)
            if owner_key:
                return tuple(it for it in items if stub_multi._resolve_homeostasis_owner_key(it) == owner_key)
            return tuple(items)

        self.runtime.list_active_cep_activities = _host_list_active

        # Bot B starts a live game WITHOUT metadata.bot_id (matching publish_activity), plus +2s clock skew!
        role_id = self.task_context.role_binding.role.subject_id
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="game_companion",
                domain="game",
                phase="start",
                session_id="bot-b-live-game",
                role_id=role_id,
                window_id=bot_b_ctx.key,
                metadata={"room_id": "room-b"},
                occurred_at=now.timestamp() + 2.0,
            ),
            now=now.timestamp(),
        )
        # Ambiguous live event (no window_id, no bot_id) across two bots sharing role_id must leak to NEITHER.
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="third_party",
                domain="music",
                phase="start",
                session_id="ambig-live-music",
                role_id=role_id,
                window_id="",
                occurred_at=now.timestamp() - 5.0,
            ),
            now=now.timestamp(),
        )
        # snapshot_active_activities agrees 1:1 with list_active_activities under +2.0s positive clock skew!
        snap_all = bus.activity_events.snapshot_active_activities(role_id=role_id, now=now.timestamp())
        list_all = bus.activity_events.list_active_activities(role_id=role_id, now=now.timestamp())
        self.assertEqual(len(snap_all), 2)
        self.assertEqual(len(list_all), 2)

        hom_a = clock.homeostasis(self.task_context, now=now)
        hom_b = clock.homeostasis(bot_b_ctx, now=now)
        self.assertEqual(hom_a.channel_breakdown["shared_events"], 0.0)
        self.assertEqual(hom_b.channel_breakdown["shared_events"], 1.0)
        bus.close()

        # 2) CEP dual-queue anti-eviction: 5 competitive games survive 260 soothing custom spam events!
        for i in range(5):
            record_cep_homeostasis_event(
                self.runtime,
                owner_a,
                {
                    "extension_id": "game_ext",
                    "domain": "game",
                    "phase": "end",
                    "session_id": f"comp-game-{i}",
                    "metadata": {"intensity": "competitive"},
                },
                at=now - timedelta(minutes=30 - i),
            )
        for i in range(260):
            record_cep_homeostasis_event(
                self.runtime,
                owner_a,
                {
                    "extension_id": "spam_ext",
                    "domain": "custom",
                    "phase": "end",
                    "session_id": f"custom-spam-{i}",
                    "metadata": {"intensity": "soothing"},
                },
                at=now - timedelta(minutes=10) + timedelta(seconds=i * 2),
            )
        cep_events = read_cep_homeostasis_events(
            self.runtime, owner_a, window_start=now - timedelta(hours=1), window_end=now
        )
        comp_surviving = [e for e in cep_events if str(e.get("session_id", "")).startswith("comp-game-")]
        self.assertEqual(len(comp_surviving), 5)

        # 3) _append_ring_record sorts by timestamp before truncating so out-of-order writes keep newest items.
        test_ring_key = "test-ring-order.v1:check"
        for i in range(20):
            _append_ring_record(
                self.runtime,
                test_ring_key,
                {"id": f"new-{i}", "at": stamp(now - timedelta(minutes=20 - i))},
                now=now,
                max_items=16,
            )
        _append_ring_record(
            self.runtime,
            test_ring_key,
            {"id": "very-old-late-callback", "at": stamp(now - timedelta(hours=10))},
            now=now,
            max_items=16,
        )
        ring_rows = _read_ring_records(
            self.runtime, test_ring_key, window_start=now - timedelta(hours=12), window_end=now + timedelta(minutes=1)
        )
        ring_ids = {r["id"] for r in ring_rows}
        self.assertNotIn("very-old-late-callback", ring_ids)
        self.assertIn("new-19", ring_ids)

        # 4) hot_indexes._install_index_specs wraps DROP + CREATE in SAVEPOINT so failed rebuild preserves old index.
        mem_conn = sqlite3.connect(":memory:")
        try:
            mem_conn.execute("CREATE TABLE t_demo(a TEXT, b TEXT)")
            mem_conn.execute("CREATE INDEX idx_demo_ab ON t_demo(a)")
            bad_spec = HotIndexSpec(
                table="t_demo",
                name="idx_demo_ab",
                statement="CREATE INDEX IF NOT EXISTS idx_demo_ab ON t_demo(a, missing_col)",
            )
            created = _install_index_specs(mem_conn, (bad_spec,), tables={"t_demo"}, existing_indexes={"idx_demo_ab"})
            self.assertEqual(created, ())
            preserved = mem_conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_demo_ab'"
            ).fetchone()
            self.assertIsNotNone(preserved)
            self.assertIn("(a)", str(preserved[0]))
        finally:
            mem_conn.close()

        # 5) has_recent_private_turn_for_role rejects group turns even when called with a group context directly.
        from companion_v2.conversation.native_turns import NativeConversationTurns

        grp_scope = dc_replace(self.task_context.scope, kind=ScopeKind.GROUP, native_scope_id="grp-123")
        grp_ctx = dc_replace(
            self.task_context,
            role_binding=dc_replace(self.task_context.role_binding, scope=grp_scope),
            audience=dc_replace(self.task_context.audience, scope=grp_scope),
        )
        NativeConversationTurns(self.runtime).mark(
            {"context": grp_ctx, "turn_id": "grp-turn-1", "instruction": ""},
            "running",
            at=now - timedelta(minutes=2),
        )
        self.assertFalse(
            has_recent_private_turn_for_role(
                self.runtime, grp_ctx, cutoff_at=now - timedelta(minutes=10), now_at=now
            )
        )

        # 6) homeostasis() cache immediately invalidates when role timezone changes within the same 60s bucket.
        hom_sh = clock.homeostasis(self.task_context, now=now)
        await self.configure(sleep_timezone="America/New_York")
        hom_ny = clock.homeostasis(self.task_context, now=now)
        self.assertNotAlmostEqual(hom_sh.circadian_alertness, hom_ny.circadian_alertness, places=2)

        # 7) Frontend workbench-page.js registers Chinese error messages for both homeostasis audit error codes.
        wb_js = (REPO_ROOT / "pages" / "陪伴小屋" / "workbench-page.js").read_text(encoding="utf-8")
        self.assertIn("life_homeostasis_burst_window_invalid:", wb_js)
        self.assertIn("life_homeostasis_coreg_cap_invalid:", wb_js)
        await self.settle()

    async def test_e2e_cold_start_multibot_window_only_cep_zero_credit_future_mood_and_idle_attractor(self):
        from dataclasses import replace as dc_replace
        import sqlite3
        from types import SimpleNamespace as NS

        from astrbot_host.extension_bus import CompanionExtensionBus, EXTENSION_BUS_ATTRIBUTE
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.cep.events import ActivityInteractionEvent
        from companion_v2.role_work.life.homeostasis import (
            _append_ring_record,
            _read_ring_records,
            bump_homeostasis_epoch,
            evaluate_homeostasis_from_timeline,
            read_cep_homeostasis_events,
            record_cep_homeostasis_event,
        )
        from companion_v2.storage.hot_indexes import HotIndexSpec, _install_index_specs

        await self.setup_life()
        clock = self.app.role_state.body_clock
        owner_a = digest(role_owner(self.task_context))
        role_id = self.task_context.role_binding.role.subject_id
        bot_a_id = self.task_context.scope.bot_id
        now = datetime(2026, 12, 29, 15, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        # 1) Cold-start / partial binding multi-bot shared-role CEP isolation:
        #    Only bot-A is loaded in bindings, while settings declares both bot-A and bot-B.
        stub_multi = MultiHostSession.__new__(MultiHostSession)
        stub_multi.runtime = self.runtime
        stub_multi.application = NS(
            state_maintenance=NS(bindings={self.task_context.key: (self.task_context, "inst", None)}),
            life_runtime=NS(routines={}),
        )
        stub_multi.settings = NS(
            all_targets=(NS(bot_id=bot_a_id), NS(bot_id="bot-B")),
            personas=(
                NS(bot_id=bot_a_id, role_id=role_id),
                NS(bot_id="bot-B", role_id=role_id),
            ),
            account_bindings=(),
        )
        self.assertEqual(
            stub_multi._resolve_homeostasis_owner_key({"role_id": role_id, "window_id": "", "metadata": {}}),
            "",
        )
        self.assertEqual(
            stub_multi._resolve_homeostasis_owner_key(
                {"role_id": role_id, "window_id": "win-bot-B-unloaded", "metadata": {}}
            ),
            "",
        )
        # Explicit window match for bot-A STILL resolves cleanly even in multi-bot installations.
        self.assertEqual(
            stub_multi._resolve_homeostasis_owner_key(
                {"role_id": "", "window_id": self.task_context.key, "metadata": {}}
            ),
            owner_a,
        )
        # Explicit metadata.bot_id="bot-B" resolves to bot-B canonical owner even before bot-B binds!
        bot_b_scope = dc_replace(self.task_context.scope, bot_id="bot-B", native_scope_id="win-bot-b")
        bot_b_ctx = dc_replace(
            self.task_context,
            role_binding=dc_replace(self.task_context.role_binding, scope=bot_b_scope),
            audience=dc_replace(self.task_context.audience, scope=bot_b_scope),
        )
        owner_b = digest(role_owner(bot_b_ctx))
        self.assertEqual(
            stub_multi._resolve_homeostasis_owner_key(
                {"role_id": role_id, "window_id": "win-bot-B-unloaded", "metadata": {"bot_id": "bot-B"}}
            ),
            owner_b,
        )

        # 2) Live window_id-only (role_id="") CEP activity stays visible via host & direct-bus paths,
        #    while direct-bus cross-window activities without bot_id stay isolated.
        native_ctx = NS()
        bus = CompanionExtensionBus()
        setattr(native_ctx, EXTENSION_BUS_ATTRIBUTE, bus)

        def _host_list_active(*, owner_key="", role_id="", window_id="", now=None):
            q_role = "" if owner_key else role_id
            items = bus.activity_events.snapshot_active_activities(
                role_id=q_role, window_id=window_id, now=now
            )
            if owner_key:
                return tuple(it for it in items if stub_multi._resolve_homeostasis_owner_key(it) == owner_key)
            return tuple(items)

        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="map_companion",
                domain="map",
                phase="start",
                session_id="win-only-walk",
                role_id="",
                window_id=self.task_context.key,
                metadata={"outing_kind": "walk"},
                occurred_at=now.timestamp() - 30.0,
            ),
            now=now.timestamp(),
        )
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="map_companion",
                domain="map",
                phase="start",
                session_id="other-win-walk",
                role_id=role_id,
                window_id=bot_b_ctx.key,
                metadata={"outing_kind": "walk"},
                occurred_at=now.timestamp() - 20.0,
            ),
            now=now.timestamp(),
        )

        # Host-scoped path sees window_id-only activity for bot-A and excludes bot-B's window.
        self.runtime.list_active_cep_activities = _host_list_active
        bump_homeostasis_epoch(self.runtime)
        hom_host = clock.homeostasis(self.task_context, now=now)
        self.assertEqual(hom_host.channel_breakdown["shared_events"], 1.0)

        # Direct-bus fallback path also sees window_id-only activity for ctx_a and blocks ctx_b's window!
        self.runtime.list_active_cep_activities = None
        self.runtime.activity_events = bus.activity_events
        bump_homeostasis_epoch(self.runtime)
        hom_direct = clock.homeostasis(self.task_context, now=now)
        self.assertEqual(hom_direct.channel_breakdown["shared_events"], 1.0)
        self.runtime.activity_events = None
        bus.close()

        # 3) Zero-credit / unknown CEP domains short-circuit without consuming the 24/h recovery cap.
        for i in range(25):
            ok = record_cep_homeostasis_event(
                self.runtime,
                owner_a,
                {"extension_id": "telemetry", "domain": "telemetry_unknown", "phase": "end", "session_id": f"unk-{i}"},
                at=now - timedelta(minutes=10) + timedelta(seconds=i),
            )
            self.assertFalse(ok)
        ok_real = record_cep_homeostasis_event(
            self.runtime,
            owner_a,
            {
                "extension_id": "map_companion",
                "domain": "map",
                "phase": "end",
                "session_id": "real-walk-after-unknowns",
                "metadata": {"outing_kind": "walk"},
            },
            at=now - timedelta(minutes=5),
        )
        self.assertTrue(ok_real)
        cep_rows = read_cep_homeostasis_events(
            self.runtime, owner_a, window_start=now - timedelta(hours=1), window_end=now
        )
        self.assertEqual([r["session_id"] for r in cep_rows], ["real-walk-after-unknowns"])

        # 4) Future mood_dynamics.updated_at > now never leaks future tide metadata into historical snapshots.
        future_ts = now + timedelta(hours=2)
        state_owner_key = digest(["role-body.v1", role_owner(self.task_context)])
        future_mood_record = {
            "revision": 2,
            "updated_at": stamp(future_ts),
            "values": {"energy": 70, "mood": {"baseline": 6, "joy": 9, "anger": 0, "sorrow": 0, "fear": 0}},
            "mood_dynamics": {
                "updated_at": stamp(future_ts),
                "baseline": 6,
                "axes": {"joy": 9, "anger": 0, "sorrow": 0, "fear": 0},
                "previous_axes": {"joy": 2, "anger": 6, "sorrow": 6, "fear": 6},
            },
        }
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO role_state_records(owner_key, record_id, revision, record_json, updated_at)
                   VALUES (?, 'current', 2, ?, ?)
                   ON CONFLICT(owner_key, record_id) DO UPDATE SET record_json = excluded.record_json""",
                (state_owner_key, encode(future_mood_record), stamp(future_ts)),
            )
        bump_homeostasis_epoch(self.runtime)
        hom_past = clock.homeostasis(self.task_context, now=now)
        self.assertEqual(hom_past.mood_tide, "steady")
        self.assertEqual(hom_past.recovery_breakdown["mood_tide_multiplier"], 1.0)

        # Direct evaluate_homeostasis_from_timeline with a future MoodTide also reports steady / 1.0!
        future_tide = compute_mood_tide(
            {"joy": 9, "anger": 0, "sorrow": 0, "fear": 0},
            {"joy": 2, "anger": 6, "sorrow": 6, "fear": 6},
            age_minutes=0.0,
            updated_at=future_ts,
        )
        snap_direct_past = evaluate_homeostasis_from_timeline(
            initial_engagement=10.0,
            initial_strain=40.0,
            events=(),
            start_at=now - timedelta(hours=2),
            end_at=now,
            mood_tide=future_tide,
        )
        self.assertEqual(snap_direct_past.mood_tide, "steady")
        self.assertEqual(snap_direct_past.recovery_breakdown["mood_tide_multiplier"], 1.0)

        # 5) apply_idle_homeostasis_decay honors high strain even without sleep history & uses borbely_sleep_pressure.
        vals_no_sleep = {"energy": 68}
        changed_no_sleep = apply_idle_homeostasis_decay(
            vals_no_sleep,
            elapsed_minutes=120.0,
            local_period="afternoon",
            local_hour=15.0,
            homeostasis_snapshot={"allostatic_strain": 90.0, "borbely_sleep_pressure": None},
            sleep_pressure=None,
        )
        self.assertTrue(changed_no_sleep)
        self.assertLess(vals_no_sleep["energy"], 68)

        vals_borbely = {"energy": 70}
        apply_idle_homeostasis_decay(
            vals_borbely,
            elapsed_minutes=120.0,
            local_period="afternoon",
            local_hour=15.0,
            homeostasis_snapshot={"allostatic_strain": 20.0, "borbely_sleep_pressure": 85.0},
            sleep_pressure=None,
        )
        self.assertLess(vals_borbely["energy"], 70)

        # 6) SAVEPOINT rolls back cleanly on sqlite3.IntegrityError (non-OperationalError) too!
        mem_conn = sqlite3.connect(":memory:")
        try:
            mem_conn.execute("CREATE TABLE t_dup(a TEXT)")
            mem_conn.execute("INSERT INTO t_dup VALUES ('x'), ('x')")
            mem_conn.execute("CREATE INDEX idx_dup_a ON t_dup(a)")
            uniq_spec = HotIndexSpec(
                table="t_dup",
                name="idx_dup_a",
                statement="CREATE UNIQUE INDEX IF NOT EXISTS idx_dup_a ON t_dup(a)",
            )
            created = _install_index_specs(mem_conn, (uniq_spec,), tables={"t_dup"}, existing_indexes={"idx_dup_a"})
            self.assertEqual(created, ())
            preserved = mem_conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_dup_a'"
            ).fetchone()
            self.assertIsNotNone(preserved)
            self.assertNotIn("UNIQUE", str(preserved[0]).upper())
        finally:
            mem_conn.close()

        # 7) _append_ring_record hourly rate throttle bounds by <= stamp(now) so future records don't block earlier ones.
        rate_key = "test-ring-upper-bound.v1:check"
        for i in range(5):
            _append_ring_record(
                self.runtime,
                rate_key,
                {"id": f"future-{i}", "at": stamp(now + timedelta(minutes=30 + i))},
                now=now + timedelta(minutes=30 + i),
                max_items=16,
                hourly_rate_cap=4,
            )
        _append_ring_record(
            self.runtime,
            rate_key,
            {"id": "earlier-not-blocked", "at": stamp(now)},
            now=now,
            max_items=16,
            hourly_rate_cap=4,
        )
        rows_ub = _read_ring_records(
            self.runtime, rate_key, window_start=now - timedelta(minutes=5), window_end=now + timedelta(hours=1)
        )
        self.assertIn("earlier-not-blocked", {r["id"] for r in rows_ub})

        # 8) config-tiers.js classifies both numeric homeostasis tunables as 'expert'.
        tiers_js = (REPO_ROOT / "pages" / "陪伴小屋" / "config-tiers.js").read_text(encoding="utf-8")
        self.assertIn('homeostasis_chat_burst_window_seconds: "expert"', tiers_js)
        self.assertIn('homeostasis_coregulation_hourly_cap_pct: "expert"', tiers_js)
        await self.settle()

    async def test_e2e_webui_section_mount_borbely_causality_disabled_sleep_and_live_cep_guards(self):
        from types import SimpleNamespace as NS

        from astrbot_host.extension_bus import CompanionExtensionBus, EXTENSION_BUS_ATTRIBUTE
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.cep.events import ActivityInteractionEvent
        from companion_v2.role_work.life.homeostasis import (
            bump_homeostasis_epoch,
            homeostasis_epoch,
            record_cep_homeostasis_event,
        )
        from unittest.mock import patch

        # 1) WebUI section mounting & pausedWhen contract: app.js mounts 'homeostasis' in #lifeConfigWorkspace
        #    and every section declared in spec.life.sections is mounted across app.js.
        app_js = (REPO_ROOT / "pages" / "陪伴小屋" / "app.js").read_text(encoding="utf-8")
        self.assertRegex(
            app_js,
            r"lifeConfigWorkspace['\"],\s*\['life'\],\s*\{\s*life:\s*\{sectionIds:\s*\[[^\]]*['\"]homeostasis['\"]",
        )
        cfg_js = (REPO_ROOT / "pages" / "陪伴小屋" / "config-editor.js").read_text(encoding="utf-8")
        for sub_field in (
            "homeostasis_bimodal_nap_enabled",
            "homeostasis_chat_burst_window_seconds",
            "homeostasis_coregulation_hourly_cap_pct",
        ):
            self.assertRegex(cfg_js, rf"{sub_field}:\s*\{{[^}}]*homeostasis_enabled:\s*false")

        await self.setup_life()
        clock = self.app.role_state.body_clock
        routine = self.manager.life
        owner_a = digest(role_owner(self.task_context))
        role_id = self.task_context.role_binding.role.subject_id

        # 2) Borbely historical causality: adding Day 2 sleep must NEVER alter Day 1 historical query!
        day1_bed = datetime(2026, 12, 29, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(day1_bed - self.clock.now())
        await self.configure(sleep_enabled=True, sleep_time="00:00", sleep_timezone="Asia/Shanghai")
        ep1 = routine.start_sleep("borbely-day1", 480, sleep_kind="night")
        self.clock.advance(ep1.work.due_at - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(ep1.activity_id)

        t_day1_1000 = datetime(2026, 12, 29, 10, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_day1_1000 - self.clock.now())
        hom_before_day2 = clock.homeostasis(self.task_context, now=t_day1_1000)
        self.assertIsNotNone(hom_before_day2.borbely_sleep_pressure)
        self.assertLess(hom_before_day2.borbely_sleep_pressure, 30.0)

        day2_bed = datetime(2026, 12, 30, 0, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(day2_bed - self.clock.now())
        ep2 = routine.start_sleep("borbely-day2", 480, sleep_kind="night")
        self.clock.advance(ep2.work.due_at - self.clock.now())
        clock.finish_due(self.task_context, allow_oversleep=False)
        routine._dreams.add(ep2.activity_id)

        bump_homeostasis_epoch(self.runtime)
        hom_after_day2 = clock.homeostasis(self.task_context, now=t_day1_1000)
        self.assertEqual(hom_after_day2.borbely_sleep_pressure, hom_before_day2.borbely_sleep_pressure)
        self.assertEqual(hom_after_day2.energy_attractor, hom_before_day2.energy_attractor)

        # Pure function: future-only episode list returns None!
        self.assertIsNone(compute_borbely_episode_pressure((ep2,), now=t_day1_1000, engagement=10.0))

        # 3) sleep_enabled=False stale sleep (> 24h) returns borbely_sleep_pressure=None (no 99.88 crash),
        #    and toggling sleep_enabled immediately invalidates cache!
        await self.configure(sleep_enabled=False)
        t_5days = datetime(2027, 1, 4, 10, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(t_5days - self.clock.now())
        hom_disabled = clock.homeostasis(self.task_context, now=t_5days)
        prof_disabled = clock.profile(self.task_context, now=t_5days)
        self.assertIsNone(prof_disabled["sleep_pressure"])
        self.assertIsNone(hom_disabled.borbely_sleep_pressure)
        self.assertGreaterEqual(hom_disabled.energy_attractor, 70)

        await self.configure(sleep_enabled=True)
        hom_reenabled = clock.homeostasis(self.task_context, now=t_5days)
        self.assertIsNotNone(hom_reenabled.borbely_sleep_pressure)

        # 4) Zero-credit shared_activity_seed & unknown live CEP never pollute stats or shadow valid CEP!
        zero_seed = NS(
            activity_kind="unknown_telemetry_kind",
            outcome="",
            mood_tone="",
            created_at=stamp(t_5days - timedelta(minutes=10)),
            metadata={"room_id": "shared-room-1"},
        )
        record_cep_homeostasis_event(
            self.runtime,
            owner_a,
            {
                "extension_id": "game_companion",
                "domain": "game",
                "phase": "end",
                "session_id": "shared-room-1",
                "metadata": {"room_id": "shared-room-1"},
            },
            at=t_5days - timedelta(minutes=5),
        )
        # Live active list includes unknown domain + NaN started_at + valid map session:
        # unknown & NaN are skipped per-item without dropping the valid map session!
        self.runtime.list_active_cep_activities = lambda *, owner_key="", role_id="", window_id="", now=None: (
            {"domain": "telemetry_unknown", "session_id": "unk-live", "role_id": role_id, "started_at": t_5days.timestamp() - 10.0, "metadata": {}},
            {"domain": "music", "session_id": "nan-live", "role_id": role_id, "started_at": float("nan"), "metadata": {}},
            {"domain": "map", "session_id": "good-live", "role_id": role_id, "started_at": t_5days.timestamp() - 15.0, "metadata": {"outing_kind": "walk"}},
        )
        bump_homeostasis_epoch(self.runtime)
        with patch(
            "companion_v2.role_work.shared_activity_seed.list_shared_activity_diary_seeds",
            return_value=[zero_seed],
        ):
            hom_live = clock.homeostasis(self.task_context, now=t_5days)
        # Exactly 2 valid shared events: persisted game (unshadowed by zero seed) + good-live map!
        self.assertEqual(hom_live.channel_breakdown["shared_events"], 2.0)

        # Historical query (2h earlier than self.clock.now()) disables live CEP inclusion completely!
        t_hist = t_5days - timedelta(hours=2)
        hom_hist = clock.homeostasis(self.task_context, now=t_hist)
        self.assertEqual(hom_hist.channel_breakdown["shared_events"], 0.0)
        self.runtime.list_active_cep_activities = None

        # 5) Clipped duration+pulse event (ev_end > t_end) must NOT prematurely trigger its end pulse.
        _, a_clipped, _ = integrate_homeostasis_timeline_detailed(
            0.0,
            0.0,
            (HomeostasisEvent(at=t_5days, kind="effort", duration_hours=2.0, strain_input_rate=10.0, strain_impulse=25.0),),
            start_at=t_5days,
            end_at=t_5days + timedelta(hours=1),
        )
        _, a_dur_only, _ = integrate_homeostasis_timeline_detailed(
            0.0,
            0.0,
            (HomeostasisEvent(at=t_5days, kind="effort", duration_hours=2.0, strain_input_rate=10.0),),
            start_at=t_5days,
            end_at=t_5days + timedelta(hours=1),
        )
        self.assertAlmostEqual(a_clipped, a_dur_only, places=4)

        # 6) apply_idle_homeostasis_decay rejects bool and NaN sleep_pressure cleanly.
        vals_bool = {"energy": 65}
        apply_idle_homeostasis_decay(
            vals_bool,
            elapsed_minutes=60.0,
            local_period="morning",
            local_hour=10.0,
            homeostasis_snapshot={"allostatic_strain": 0.0, "borbely_sleep_pressure": float("nan")},
            sleep_pressure=True,  # type: ignore[arg-type]
        )
        self.assertEqual(vals_bool["energy"], 67)  # Moves toward bucket target 70, not NaN/True=1.0 distortion

        # 7) Step 1 conflicting metadata.bot_id rejected & CEP 'start' immediately bumps homeostasis epoch!
        native_ctx = NS()
        bus = CompanionExtensionBus()
        setattr(native_ctx, EXTENSION_BUS_ATTRIBUTE, bus)
        stub_multi = MultiHostSession.__new__(MultiHostSession)
        stub_multi.runtime = self.runtime
        stub_multi.application = NS(
            state_maintenance=NS(bindings={self.task_context.key: (self.task_context, "inst", None)}),
            life_runtime=NS(routines={}),
        )
        stub_multi.settings = NS(all_targets=(), personas=(), account_bindings=())
        stub_multi._activity_bus_tokens = []
        self.assertEqual(
            stub_multi._resolve_homeostasis_owner_key(
                {"window_id": self.task_context.key, "role_id": role_id, "metadata": {"bot_id": "wrong-bot"}}
            ),
            "",
        )
        stub_multi._bind_homeostasis_activity_subscriber(native_ctx)
        epoch_before = homeostasis_epoch(self.runtime)
        await bus.activity_events.apublish(
            ActivityInteractionEvent(
                extension_id="music_ext",
                domain="music",
                phase="start",
                session_id="epoch-bump-start",
                role_id=role_id,
                window_id=self.task_context.key,
                occurred_at=t_5days.timestamp(),
            ),
            now=t_5days.timestamp(),
        )
        self.assertGreater(homeostasis_epoch(self.runtime), epoch_before)
        bus.close()
        await self.settle()

    async def test_disabled_switch_pause_continuous_caps_nan_safety_and_mid_sleep_parity(self):
        """Regression guard for toggle pause contract, bounded rest/nap caps, NaN/Inf safety,
        mid-sleep replay parity, hook start epoch bump, and PLANNED sleep exclusion in reading.
        """
        import random
        from types import SimpleNamespace as NS
        from unittest.mock import patch

        from companion_v2.execution.models import encode
        from companion_v2.role_work.life.homeostasis import (
            NAP_STRAIN_RELIEF_CAP,
            REST_ACTIVITY_RECOVERY_CAP,
            afternoon_dip_propensity,
            bimodal_circadian_alertness,
            compute_borbely_episode_pressure,
            evaluate_homeostasis_from_timeline,
            homeostasis_epoch,
            make_cep_activity_homeostasis_hook,
            nap_propensity,
            record_cep_homeostasis_event,
        )
        from companion_v2.role_work.models import (
            RoleActivityState as State,
            RoleSleepReceipt,
        )

        await self.setup_life()
        clock = self.app.role_state.body_clock
        now = datetime(2026, 12, 29, 15, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        self.clock.advance(now - self.clock.now())

        # 1) When homeostasis_enabled=False, homeostasis_chat_burst_window_seconds MUST have zero
        #    effect on _private_inbound_count, _native_private_inbound_count, and workload().
        self._insert_private_bubbles(count=10, at=now - timedelta(minutes=20), step_seconds=45)
        cutoff = stamp(now - timedelta(hours=24))
        until = stamp(now)

        await self.configure(homeostasis_enabled=False, homeostasis_chat_burst_window_seconds=15)
        cnt_15 = clock._private_inbound_count(self.task_context, cutoff=cutoff, until=until)
        nat_15 = clock._native_private_inbound_count(self.task_context, cutoff=cutoff, until=until)
        wl_15 = clock.workload(self.task_context, now=now)

        await self.configure(homeostasis_enabled=False, homeostasis_chat_burst_window_seconds=120)
        cnt_120 = clock._private_inbound_count(self.task_context, cutoff=cutoff, until=until)
        nat_120 = clock._native_private_inbound_count(self.task_context, cutoff=cutoff, until=until)
        wl_120 = clock.workload(self.task_context, now=now)

        self.assertEqual(cnt_15, 10)
        self.assertEqual(cnt_120, 10)
        self.assertEqual(nat_15, 10)
        self.assertEqual(nat_120, 10)
        self.assertEqual(wl_15, wl_120)

        # Re-enabling homeostasis restores burst folding immediately using the preserved value (120s).
        await self.configure(homeostasis_enabled=True, homeostasis_chat_burst_window_seconds=120)
        self.assertLess(clock._private_inbound_count(self.task_context, cutoff=cutoff, until=until), 10)
        self.assertLess(clock._native_private_inbound_count(self.task_context, cutoff=cutoff, until=until), 10)

        # 2) REST_ACTIVITY_RECOVERY_CAP & NAP_STRAIN_RELIEF_CAP + custom HomeostasisConfig caps
        #    are strictly enforced AND Kamke-monotone across 1,000 randomized adversarial timelines!
        t0 = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)
        t1 = t0 + timedelta(hours=1)
        t3 = t0 + timedelta(hours=3)
        _, a_rest_def, rec_rest_def = integrate_homeostasis_timeline_detailed(
            0.0, 80.0, (HomeostasisEvent(at=t0, kind="rest", duration_hours=3.0, recovery_rate=0.504),),
            start_at=t0, end_at=t3,
        )
        _, a_rest_low, rec_rest_low = integrate_homeostasis_timeline_detailed(
            0.0, 80.0, (HomeostasisEvent(at=t0, kind="rest", duration_hours=3.0, recovery_rate=0.504),),
            start_at=t0, end_at=t3, config=HomeostasisConfig(rest_activity_cap=0.05),
        )
        self.assertLessEqual(rec_rest_def["rest_activity_relief"], REST_ACTIVITY_RECOVERY_CAP + 1e-4)
        self.assertLessEqual(rec_rest_low["rest_activity_relief"], 0.05 + 1e-4)
        self.assertLess(a_rest_def, a_rest_low)

        _, a_nap_def, rec_nap_def = integrate_homeostasis_timeline_detailed(
            0.0, 80.0, (HomeostasisEvent(at=t0, kind="nap", duration_hours=1.0, sleep_quality=1.0),),
            start_at=t0, end_at=t1,
        )
        _, a_nap_low, rec_nap_low = integrate_homeostasis_timeline_detailed(
            0.0, 80.0, (HomeostasisEvent(at=t0, kind="nap", duration_hours=1.0, sleep_quality=1.0),),
            start_at=t0, end_at=t1, config=HomeostasisConfig(nap_strain_relief_cap=0.05),
        )
        self.assertLessEqual(rec_nap_def["nap_relief"], NAP_STRAIN_RELIEF_CAP + 1e-4)
        self.assertLessEqual(rec_nap_low["nap_relief"], 0.05 + 1e-4)
        self.assertLess(a_nap_def, a_nap_low)

        rng = random.Random(2026122907)
        t_end = t0 + timedelta(hours=18)
        for _ in range(1000):
            base_events = []
            for _j in range(rng.randint(3, 8)):
                ev_t = t0 + timedelta(minutes=rng.randint(0, 1020))
                pick = rng.choice(("effort", "tax", "rest", "nap", "coreg", "leisure"))
                if pick == "effort":
                    base_events.append(HomeostasisEvent(at=ev_t, kind="effort", duration_hours=rng.uniform(0.3, 2.0), strain_input_rate=rng.uniform(4.0, 14.0)))
                elif pick == "tax":
                    base_events.append(HomeostasisEvent(at=ev_t, kind="chat", strain_impulse=rng.uniform(5.0, 25.0), scale_by_headroom=rng.choice((True, False))))
                elif pick == "rest":
                    base_events.append(HomeostasisEvent(at=ev_t, kind="rest", duration_hours=rng.uniform(0.25, 2.5), recovery_rate=rng.uniform(0.2, 0.6)))
                elif pick == "nap":
                    base_events.append(HomeostasisEvent(at=ev_t, kind="nap", duration_hours=rng.uniform(0.25, 1.5), sleep_quality=rng.uniform(0.6, 1.0)))
                elif pick == "coreg":
                    base_events.append(HomeostasisEvent(at=ev_t, kind="chat", recovery_channel="coreg", recovery_dose=rng.uniform(0.02, 0.12)))
                else:
                    base_events.append(HomeostasisEvent(at=ev_t, kind="shared", recovery_channel="leisure", recovery_dose=rng.uniform(0.04, 0.16)))
            a0 = rng.uniform(0.0, 90.0)
            cfg_low = HomeostasisConfig(rest_activity_cap=0.18, nap_strain_relief_cap=0.15)
            cfg_hi = HomeostasisConfig(rest_activity_cap=0.32, nap_strain_relief_cap=0.30)
            _, a_base, rec_base = integrate_homeostasis_timeline_detailed(0.0, a0, base_events, start_at=t0, end_at=t_end, config=cfg_low)
            self.assertLessEqual(rec_base["rest_activity_relief"], 0.18 + 1e-4)
            self.assertLessEqual(rec_base["nap_relief"], 0.15 + 1e-4)
            _, a_hi, rec_hi = integrate_homeostasis_timeline_detailed(0.0, a0, base_events, start_at=t0, end_at=t_end, config=cfg_hi)
            self.assertLessEqual(a_hi, a_base + 1e-4)
            self.assertLessEqual(rec_hi["rest_activity_relief"], 0.32 + 1e-4)
            self.assertLessEqual(rec_hi["nap_relief"], 0.30 + 1e-4)

            extra_t = t0 + timedelta(minutes=rng.randint(0, 1020))
            for extra in (
                HomeostasisEvent(at=extra_t, kind="rest", duration_hours=rng.uniform(0.25, 2.0), recovery_rate=0.45),
                HomeostasisEvent(at=extra_t, kind="nap", duration_hours=rng.uniform(0.25, 1.5), sleep_quality=0.85),
                HomeostasisEvent(at=extra_t, kind="sleep", duration_hours=rng.uniform(0.5, 4.0), sleep_quality=0.85),
                HomeostasisEvent(at=extra_t, kind="chat", recovery_channel="coreg", recovery_dose=0.06),
                HomeostasisEvent(at=extra_t, kind="shared", recovery_channel="leisure", recovery_dose=0.08),
            ):
                _, a_plus, _ = integrate_homeostasis_timeline_detailed(
                    0.0, a0, (*base_events, extra), start_at=t0, end_at=t_end, config=cfg_hi,
                )
                self.assertLessEqual(a_plus, a_hi + 1e-4)

        # 3) Untrusted boundary timestamps (1e20/-1e20) & NaN/Inf/bool inputs never crash or leak NaN.
        owner_a = digest(role_owner(self.task_context))
        for bad_ts in (1e20, -1e20, float("nan"), float("inf"), True):
            self.assertTrue(
                record_cep_homeostasis_event(
                    self.runtime,
                    owner_a,
                    {"extension_id": "map_ext", "domain": "map", "phase": "end", "session_id": f"badts-{bad_ts}", "occurred_at": bad_ts, "metadata": {"outing_kind": "walk"}},
                )
            )
        vals_nan = {"energy": 65, "stress": 40.0}
        self.assertFalse(apply_idle_homeostasis_decay(vals_nan, elapsed_minutes=float("nan"), local_period="morning"))
        self.assertFalse(apply_idle_homeostasis_decay(vals_nan, elapsed_minutes=float("inf"), local_period="morning"))
        apply_idle_homeostasis_decay(
            vals_nan,
            elapsed_minutes=60.0,
            local_period="morning",
            local_hour=float("nan"),
            homeostasis_snapshot={"allostatic_strain": 10.0, "borbely_sleep_pressure": 20.0},
        )
        # Invalid local_hour falls back to morning bucket target (70), never collapsing to 10!
        self.assertEqual(vals_nan["energy"], 67)
        self.assertTrue(math.isfinite(bimodal_circadian_alertness(float("nan"))))
        self.assertTrue(math.isfinite(afternoon_dip_propensity(float("inf"))))
        self.assertEqual(nap_propensity({"has_sleep_history": True, "awake_minutes": float("nan"), "sleep_pressure": 60.0}, local_minutes=840.0), (False, 0.0))
        snap_nan = evaluate_homeostasis_from_timeline(
            initial_engagement=float("nan"),
            initial_strain=float("inf"),
            events=(HomeostasisEvent(at=t0, kind="effort", duration_hours=float("nan"), strain_input_rate=float("nan")),),
            start_at=t0,
            end_at=t1,
            local_minutes=float("nan"),
            borbely_sleep_pressure=float("nan"),
            sleep_carryover=float("nan"),
            channel_breakdown={"private_turns": float("nan")},
        )
        # Strict JSON encode (allow_nan=False) must succeed cleanly!
        encoded_snap = encode(snap_nan.to_dict())
        self.assertNotIn("NaN", encoded_snap)
        self.assertNotIn("Infinity", encoded_snap)

        # 4) Historical mid-sleep replay denominator parity between body_clock._compute_homeostasis
        #    and compute_borbely_episode_pressure (23:00..07:00 wall 8h, 4h slept, queried at 03:00 => 2h).
        bed = datetime(2026, 12, 28, 23, 0, tzinfo=SHANGHAI).astimezone(timezone.utc)
        mid = bed + timedelta(hours=4)
        wake = bed + timedelta(hours=8)
        ep_interrupted = NS(
            activity_id="sleep-mid-replay",
            state=State.COMPLETED,
            started_at=bed,
            updated_at=wake,
            work=NS(due_at=wake),
            sleep=RoleSleepReceipt(kind="night", base_need_minutes=480, target_minutes=480, slept_seconds=14400, quality_min=85, quality_max=85),
        )
        # Verify effective sleep duration is 2h (not 4h) and matches compute_borbely_episode_pressure!
        with patch.object(clock, "episodes", return_value=[ep_interrupted]):
            hom_mid = clock._compute_homeostasis(self.task_context, mid)
        expected_2h_surv = math.exp(-((0.85 / HomeostasisConfig().sleep_tau_hours) * 1.35) * 2.0)
        self.assertAlmostEqual(hom_mid.recovery_breakdown["sleep_carryover"], expected_2h_surv, delta=0.02)
        expected_borbely_mid = compute_borbely_episode_pressure(
            (ep_interrupted,), now=mid, engagement=hom_mid.activity_engagement
        )
        self.assertEqual(hom_mid.borbely_sleep_pressure, expected_borbely_mid)

        # 5) Pure-domain make_cep_activity_homeostasis_hook bumps homeostasis epoch on phase='start'.
        hook = make_cep_activity_homeostasis_hook(self.runtime, lambda payload: owner_a)
        ep_before = homeostasis_epoch(self.runtime)
        self.assertTrue(hook({"domain": "music", "phase": "start", "session_id": "hook-start-1"}))
        self.assertGreater(homeostasis_epoch(self.runtime), ep_before)

        # 6) _reading_segments skips State.PLANNED sleep episodes (matches _compute_homeostasis).
        read_start = now - timedelta(hours=2)
        reading_act = NS(
            activity_id="reading-planned-check",
            state=State.ACTIVE,
            started_at=read_start,
            updated_at=read_start,
            reading=None,
        )
        planned_sleep = NS(
            activity_id="sleep-planned-only",
            state=State.PLANNED,
            started_at=read_start,
            updated_at=now,
            work=NS(due_at=now),
            sleep=RoleSleepReceipt(kind="night", base_need_minutes=480, target_minutes=480),
        )
        with (
            patch.object(clock, "_records", return_value=[reading_act]),
            patch.object(clock, "episodes", return_value=[planned_sleep]),
        ):
            segs = clock._reading_segments(self.task_context, window_start=read_start, window_end=now, now=now)
        self.assertEqual(len(segs), 1)
        self.assertAlmostEqual((segs[0][1] - segs[0][0]).total_seconds(), 7200.0, delta=1.0)
        await self.settle()

    def test_zero_astrbot_imports_across_all_homeostasis_domain_modules(self):
        domain_files = (
            "companion_v2/role_work/life/homeostasis.py",
            "companion_v2/role_work/life/physiology.py",
            "companion_v2/role_work/life/body_clock.py",
            "companion_v2/role_work/life/runtime.py",
            "companion_v2/role_work/life/configuration.py",
            "companion_v2/role_work/life/coordinator.py",
            "companion_v2/role_work/models.py",
            "companion_v2/role_work/shared_activity_seed.py",
            "companion_v2/conversation/native_turns.py",
            "companion_v2/conversation/trailing_meta.py",
            "companion_v2/conversation/static_contract.py",
            "companion_v2/role_work/state/maintenance.py",
            "companion_v2/role_work/state/snapshot_projection.py",
        )
        for rel in domain_files:
            tree = ast.parse((REPO_ROOT / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{rel} imports forbidden module {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{rel} imports forbidden module {node.module}",
                    )


if __name__ == "__main__":
    unittest.main()
