"""Tests for structured physiological routine settlement, wake reconciliation, monotonic refine, and soul-profile hygiene."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.planning_inputs import capture as capture_planning_inputs
from companion_v2.agenda.wake_reconciliation import reconcile_schedule_after_wake
from companion_v2.proactive.balance_events import BalanceContactEvents
from companion_v2.proactive.service import ProactiveContacts
from companion_v2.role_work.soul_profile import (
    PersonaSoulProfile,
    PersonaSoulProfileStore,
    ensure_soul_profile_schema,
    soul_owner_key,
)
from companion_v2.role_work.state.maintenance import _schedule_at
from companion_v2.role_work.state.routine_settlement import (
    build_settled_routine_receipts,
    reconcile_monotonic_planning_state,
)
from companion_v2.system_prompts import background_rules
from tests.test_role_state import StateFixture


SH = ZoneInfo("Asia/Shanghai")


class RoutineSettlementUnitTests(unittest.TestCase):
    def test_elapsed_meal_and_rest_emit_settled_receipts_and_recently_ended(self):
        at = datetime(2026, 12, 12, 9, 25, tzinfo=SH).astimezone(timezone.utc)
        calendar = {
            "items": [
                {
                    "id": "plan-breakfast",
                    "sequence": 0,
                    "kind": "role_plan",
                    "state": "accepted",
                    "title": "赖床起身与早餐时间",
                    "start": datetime(2026, 12, 12, 8, 30, tzinfo=SH).isoformat(),
                    "end": datetime(2026, 12, 12, 9, 15, tzinfo=SH).isoformat(),
                    "presence": "用餐中",
                    "planning": {"mode": "daily", "activity_kind": "meal"},
                },
                {
                    "id": "plan-rest",
                    "sequence": 0,
                    "kind": "role_plan",
                    "state": "accepted",
                    "title": "饭后小憩",
                    "start": datetime(2026, 12, 12, 9, 15, tzinfo=SH).isoformat(),
                    "end": datetime(2026, 12, 12, 9, 22, tzinfo=SH).isoformat(),
                    "presence": "休息中",
                    "planning": {"mode": "daily", "activity_kind": "rest"},
                },
                {
                    "id": "plan-piano",
                    "sequence": 0,
                    "kind": "role_plan",
                    "state": "accepted",
                    "title": "上午开手热身与曲目打磨",
                    "start": datetime(2026, 12, 12, 9, 30, tzinfo=SH).isoformat(),
                    "end": datetime(2026, 12, 12, 12, 0, tzinfo=SH).isoformat(),
                    "presence": "练琴中",
                    "planning": {"mode": "daily", "activity_kind": "music"},
                },
            ]
        }
        receipts = build_settled_routine_receipts(calendar, at=at, timezone_name="Asia/Shanghai")
        self.assertEqual([r["activity_kind"] for r in receipts], ["rest", "meal"])
        meal_r = next(r for r in receipts if r["activity_kind"] == "meal")
        self.assertEqual(meal_r["receipt_kind"], "settled_routine_receipt")
        self.assertEqual(meal_r["expected_effect"], "hunger_sated")
        self.assertEqual(meal_r["ended_minutes_ago"], 10)
        self.assertTrue(meal_r["overridable_by_dialogue"])

        schedule = _schedule_at(calendar, at, "Asia/Shanghai")
        self.assertEqual([e["title"] for e in schedule["recently_ended"]], ["饭后小憩", "赖床起身与早餐时间"])
        self.assertEqual([e["title"] for e in schedule["next"]], ["上午开手热身与曲目打磨"])

    def test_sleep_overlap_or_cancelled_activity_suppresses_routine_settlement(self):
        at = datetime(2026, 12, 12, 9, 25, tzinfo=SH).astimezone(timezone.utc)
        breakfast = {
            "id": "plan-breakfast",
            "sequence": 0,
            "kind": "role_plan",
            "state": "accepted",
            "title": "早餐时间",
            "start": datetime(2026, 12, 12, 8, 30, tzinfo=SH).isoformat(),
            "end": datetime(2026, 12, 12, 9, 15, tzinfo=SH).isoformat(),
            "planning": {"mode": "daily", "activity_kind": "meal"},
        }
        # Slept through >= 50% of the meal window (00:34 - 08:55 covers 25 of 45 minutes).
        sleep_exec = {
            "state": "awake",
            "started_at": datetime(2026, 12, 12, 0, 34, tzinfo=SH).isoformat(),
            "ended_at": datetime(2026, 12, 12, 8, 55, tzinfo=SH).isoformat(),
        }
        self.assertEqual(
            build_settled_routine_receipts([breakfast], at=at, timezone_name="Asia/Shanghai", sleep_execution=sleep_exec),
            [],
        )

        # Still sleeping suppresses settlement too.
        still_asleep = {
            "state": "sleeping",
            "started_at": datetime(2026, 12, 12, 0, 34, tzinfo=SH).isoformat(),
            "planned_wake_at": datetime(2026, 12, 12, 9, 30, tzinfo=SH).isoformat(),
        }
        self.assertEqual(
            build_settled_routine_receipts([breakfast], at=at, timezone_name="Asia/Shanghai", sleep_execution=still_asleep),
            [],
        )

        # Actual cancelled activity receipt for this occurrence suppresses settlement.
        activities = {"items": [{"occurrence_id": "plan-breakfast", "kind": "meal", "state": "cancelled"}]}
        self.assertEqual(
            build_settled_routine_receipts([breakfast], at=at, timezone_name="Asia/Shanghai", activities=activities),
            [],
        )

        # Non-physiological focus block never settles as physiological routine.
        focus = {
            "id": "plan-focus",
            "sequence": 0,
            "kind": "role_plan",
            "state": "accepted",
            "title": "整理乐谱",
            "start": datetime(2026, 12, 12, 8, 30, tzinfo=SH).isoformat(),
            "end": datetime(2026, 12, 12, 9, 15, tzinfo=SH).isoformat(),
            "planning": {"mode": "daily", "activity_kind": "focus"},
        }
        self.assertEqual(
            build_settled_routine_receipts([focus], at=at, timezone_name="Asia/Shanghai"),
            [],
        )

    def test_monotonic_planning_state_overrides_stale_pre_meal_hunger(self):
        at = datetime(2026, 12, 12, 9, 18, tzinfo=SH).astimezone(timezone.utc)
        meal_end = datetime(2026, 12, 12, 9, 15, tzinfo=SH)
        receipts = [
            {
                "receipt_kind": "settled_routine_receipt",
                "activity_kind": "meal",
                "occurrence_id": "plan-breakfast",
                "sequence": 0,
                "title": "早餐",
                "started_at": datetime(2026, 12, 12, 8, 30, tzinfo=SH).isoformat(timespec="minutes"),
                "ended_at": meal_end.isoformat(timespec="minutes"),
                "ended_at_utc": meal_end.astimezone(timezone.utc).isoformat(),
                "ended_minutes_ago": 3,
                "status": "settled",
            }
        ]
        stale_role_state = {
            "hunger": "还没吃早饭，胃里空落落的",
            "hunger_level": "hungry",
            "updated_at": datetime(2026, 12, 12, 9, 16, tzinfo=SH).isoformat(),
        }
        stale_signals = {
            "hunger_level": "hungry",
            "updated_at": datetime(2026, 12, 12, 9, 16, tzinfo=SH).isoformat(),
        }
        next_state, next_signals = reconcile_monotonic_planning_state(
            stale_role_state, stale_signals, receipts, at=at,
        )
        self.assertEqual(next_signals["hunger_level"], "sated")
        self.assertTrue(next_signals["post_settle_reconciled"])
        self.assertEqual(next_state["hunger_level"], "sated")
        self.assertNotIn("hunger", next_state)
        self.assertLessEqual(len(background_rules.STATE_MAINTENANCE_GUIDANCE), 1100)
        self.assertIn("settled_routine_receipts", background_rules.STATE_MAINTENANCE_GUIDANCE)


class WakeReconciliationAndMonotonicRefineTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setup_planning(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, calendar_enabled=True, planning_enabled=True)
        app.state_maintenance.bind(context, "原角色人格提示")
        return host, app, context
    def _create_daily_plan(self, app, context, *, identifier, title, start_local, minutes,
                           activity_kind="focus", presence="", fixed=False):
        data = {
            "kind": "role_plan",
            "title": title,
            "detail": f"计划：{title}",
            "schedule": {
                "frequency": "once",
                "anchor": start_local.isoformat(),
                "timezone_name": "Asia/Shanghai",
            },
            "duration_minutes": minutes,
            "presence": presence,
        }
        planning = {"mode": "daily", "activity_kind": activity_kind}
        if fixed:
            planning["fixed"] = True
            planning["source"] = "weekly_schedule"
        return app.calendar.command(
            context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key=f"seed:{identifier}",
            data=data,
            sources=(),
            planning=planning,
        )

    def _set_clock(self, local_dt: datetime) -> None:
        target = local_dt.astimezone(timezone.utc)
        delta = target - self.clock.now()
        if delta.total_seconds() > 0:
            self.clock.advance(delta)

    async def test_wake_reconciliation_shifts_overlapping_breakfast_and_cascades_without_overlap(self):
        host, app, context = self.setup_planning()
        # Move clock to 2026-12-12 08:50 +08:00 (actual wake after 00:34 sleep).
        wake_local = datetime(2026, 12, 12, 8, 50, tzinfo=SH)
        sleep_local = datetime(2026, 12, 12, 0, 34, tzinfo=SH)
        self._set_clock(wake_local)

        self._create_daily_plan(
            app, context,
            identifier="plan-breakfast",
            title="赖床起身与早餐时间",
            start_local=datetime(2026, 12, 12, 8, 30, tzinfo=SH),
            minutes=45,
            activity_kind="meal",
            presence="用餐中",
        )
        self._create_daily_plan(
            app, context,
            identifier="plan-practice",
            title="上午开手热身与曲目打磨",
            start_local=datetime(2026, 12, 12, 9, 30, tzinfo=SH),
            minutes=150,
            activity_kind="music",
            presence="练琴中",
        )
        self._create_daily_plan(
            app, context,
            identifier="plan-lunch",
            title="午饭时间",
            start_local=datetime(2026, 12, 12, 12, 15, tzinfo=SH),
            minutes=60,
            activity_kind="meal",
            presence="用餐中",
        )
        # Ghost non-meal block completely inside sleep (07:00-07:30) should be cancelled.
        self._create_daily_plan(
            app, context,
            identifier="plan-early-chores",
            title="早起整理",
            start_local=datetime(2026, 12, 12, 7, 0, tzinfo=SH),
            minutes=30,
            activity_kind="chore",
        )

        summary = reconcile_schedule_after_wake(
            app,
            context,
            sleep_started_at=sleep_local.astimezone(timezone.utc),
            actual_wake_at=wake_local.astimezone(timezone.utc),
        )
        self.assertEqual(summary["shifted"], 2)
        self.assertEqual(summary["cancelled"], 1)
        self.assertEqual(summary["unchanged"], 1)

        page = app.calendar.occurrences(
            context,
            start=datetime(2026, 12, 12, 0, 0, tzinfo=SH).astimezone(timezone.utc),
            end=datetime(2026, 12, 13, 0, 0, tzinfo=SH).astimezone(timezone.utc),
            kinds=("role_plan",),
        )
        by_id = {item["id"]: item for item in page["items"]}
        self.assertNotIn("plan-early-chores", by_id)
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-breakfast"]["start"]).astimezone(SH),
            datetime(2026, 12, 12, 8, 50, tzinfo=SH),
        )
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-breakfast"]["end"]).astimezone(SH),
            datetime(2026, 12, 12, 9, 35, tzinfo=SH),
        )
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-practice"]["start"]).astimezone(SH),
            datetime(2026, 12, 12, 9, 35, tzinfo=SH),
        )
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-practice"]["end"]).astimezone(SH),
            datetime(2026, 12, 12, 12, 5, tzinfo=SH),
        )
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-lunch"]["start"]).astimezone(SH),
            datetime(2026, 12, 12, 12, 15, tzinfo=SH),
        )

        # Zero overlap with sleep AND zero overlap between consecutive blocks.
        intervals = sorted(
            (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
            for item in page["items"]
        )
        for start_dt, _end_dt in intervals:
            self.assertGreaterEqual(start_dt, wake_local.astimezone(timezone.utc))
        for (_, prev_end), (next_start, _) in zip(intervals, intervals[1:]):
            self.assertLessEqual(prev_end, next_start)

        # Replay is strictly idempotent.
        replay = reconcile_schedule_after_wake(
            app,
            context,
            sleep_started_at=sleep_local.astimezone(timezone.utc),
            actual_wake_at=wake_local.astimezone(timezone.utc),
        )
        self.assertEqual(replay["shifted"], 0)
        self.assertEqual(replay["cancelled"], 0)

    async def test_refine_capture_projects_monotonic_sated_state_after_breakfast_ends(self):
        host, app, context = self.setup_planning()
        # Breakfast finished at 09:15; refine runs at 09:18 for 09:30 practice.
        self._set_clock(datetime(2026, 12, 12, 9, 18, tzinfo=SH))
        self._create_daily_plan(
            app, context,
            identifier="plan-breakfast",
            title="早餐时间",
            start_local=datetime(2026, 12, 12, 8, 30, tzinfo=SH),
            minutes=45,
            activity_kind="meal",
            presence="用餐中",
        )
        self._create_daily_plan(
            app, context,
            identifier="plan-practice",
            title="上午开手热身",
            start_local=datetime(2026, 12, 12, 9, 30, tzinfo=SH),
            minutes=120,
            activity_kind="music",
            presence="练琴中",
        )
        # Persist a stale pre-settle role_state with hunger_level="hungry".
        app.role_state.write(
            context,
            operation_key="seed-hungry-state",
            expected_revision=0,
            data={
                "energy": 72,
                "hunger": "醒来还没吃早饭，肚子空落落的",
                "hunger_level": "hungry",
                "health": None,
                "sleep": None,
                "busy": None,
                "mood": None,
                "location": "卧室",
                "cycle": None,
                "presence": "刚起床",
                "conditions": [],
            },
            sources=(),
        )
        # Query occurrence to refine.
        page = app.calendar.occurrences(
            context,
            start=datetime(2026, 12, 12, 9, 25, tzinfo=SH).astimezone(timezone.utc),
            end=datetime(2026, 12, 12, 10, 0, tzinfo=SH).astimezone(timezone.utc),
            kinds=("role_plan",),
        )
        occ = next(item for item in page["items"] if item["id"] == "plan-practice")
        job = capture_planning_inputs(
            app.calendar_planning,
            context,
            "原角色人格提示",
            "refine",
            "refine:test",
            occurrence=occ,
            role_global=True,
        )
        material = job["material"]
        self.assertIn("settled_routine_receipts", material)
        self.assertEqual(material["settled_routine_receipts"][0]["activity_kind"], "meal")
        self.assertEqual(material["state_signals"]["hunger_level"], "sated")
        self.assertTrue(material["state_signals"]["post_settle_reconciled"])
        self.assertNotIn("hunger", material.get("role_state") or {})
        self.assertTrue(material["adjacent_occurrences"]["previous"]["routine_settled"])

        # Duplicate meal refine right after breakfast is suppressed monotonically.
        self._create_daily_plan(
            app, context,
            identifier="plan-second-breakfast",
            title="补吃早饭",
            start_local=datetime(2026, 12, 12, 9, 25, tzinfo=SH),
            minutes=30,
            activity_kind="meal",
            presence="用餐中",
        )
        second_page = app.calendar.occurrences(
            context,
            start=datetime(2026, 12, 12, 9, 20, tzinfo=SH).astimezone(timezone.utc),
            end=datetime(2026, 12, 12, 9, 40, tzinfo=SH).astimezone(timezone.utc),
            kinds=("role_plan",),
        )
        meal_occ = next(item for item in second_page["items"] if item["id"] == "plan-second-breakfast")
        meal_series = app.calendar.read(context, "plan-second-breakfast")
        self.assertTrue(
            app.calendar_planning._recently_sated_suppresses_meal_refine(
                context, meal_occ, meal_series, self.clock.now(),
            )
        )

    async def test_wake_reconciliation_respects_immutable_fixed_barrier(self):
        _, app, context = self.setup_planning()
        wake_local = datetime(2026, 12, 12, 8, 50, tzinfo=SH)
        sleep_local = datetime(2026, 12, 12, 0, 34, tzinfo=SH)
        self._set_clock(wake_local)

        self._create_daily_plan(
            app, context,
            identifier="plan-breakfast",
            title="早餐时间",
            start_local=datetime(2026, 12, 12, 8, 30, tzinfo=SH),
            minutes=45,
            activity_kind="meal",
            presence="用餐中",
        )
        self._create_daily_plan(
            app, context,
            identifier="plan-fixed-class",
            title="固定排练课",
            start_local=datetime(2026, 12, 12, 9, 10, tzinfo=SH),
            minutes=60,
            activity_kind="music",
            fixed=True,
        )

        summary = reconcile_schedule_after_wake(
            app,
            context,
            sleep_started_at=sleep_local.astimezone(timezone.utc),
            actual_wake_at=wake_local.astimezone(timezone.utc),
        )
        self.assertEqual(summary["shifted"], 1)
        page = app.calendar.occurrences(
            context,
            start=datetime(2026, 12, 12, 0, 0, tzinfo=SH).astimezone(timezone.utc),
            end=datetime(2026, 12, 13, 0, 0, tzinfo=SH).astimezone(timezone.utc),
            kinds=("role_plan",),
        )
        by_id = {item["id"]: item for item in page["items"]}
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-fixed-class"]["start"]).astimezone(SH),
            datetime(2026, 12, 12, 9, 10, tzinfo=SH),
        )
        self.assertEqual(
            datetime.fromisoformat(by_id["plan-breakfast"]["start"]).astimezone(SH),
            datetime(2026, 12, 12, 10, 10, tzinfo=SH),
        )

    async def test_maintenance_prepare_captures_recent_calendar_for_settled_receipts(self):
        host, app, context = self.setup_planning()
        self._set_clock(datetime(2026, 12, 12, 9, 20, tzinfo=SH))
        self._create_daily_plan(
            app, context,
            identifier="plan-breakfast",
            title="早餐时间",
            start_local=datetime(2026, 12, 12, 8, 30, tzinfo=SH),
            minutes=45,
            activity_kind="meal",
            presence="用餐中",
        )
        with patch.object(app, "_drive", return_value=None):
            await self.start(host)
        job = app.state_maintenance.prepare(context, "原角色人格提示", "req-settled-meal")
        receipts = build_settled_routine_receipts(
            job["recent_calendar"],
            at=job["at"],
            timezone_name="Asia/Shanghai",
            sleep_execution=job["sleep_execution"],
            activities=job["activities"],
        )
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["activity_kind"], "meal")
        self.assertEqual(receipts[0]["expected_effect"], "hunger_sated")
        schedule = _schedule_at(job["recent_calendar"], job["at"], "Asia/Shanghai")
        self.assertEqual([e["title"] for e in schedule["recently_ended"]], ["早餐时间"])


class LegacyPollutedSoulProfileTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setup_planning(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        return host, app, context

    async def test_soul_profile_for_without_instruction_cleans_legacy_campus_meal_card(self):
        _, app, context = self.setup_planning()
        ensure_soul_profile_schema(app.runtime)
        store = PersonaSoulProfileStore(app.runtime)
        owner = soul_owner_key(context=context)
        polluted = PersonaSoulProfile(
            role_id=context.role_binding.role.subject_id,
            clinginess=0.70,
            tsundere=0.60,
            night_owl=0.40,
            humor_edge=0.45,
            voice_affinity=0.35,
            poke_affinity=0.40,
            worldview_era="campus",
            allowance_metaphor="饭卡",
            persona_hash="legacy-hash-kazusa",
            manual_override_lock=False,
            source="heuristic",
            updated_at="2026-12-06T00:00:00+00:00",
        )
        store.save(owner, polluted)

        service = SimpleNamespace(
            tasks=app.tasks,
            soul_profiles=store,
        )
        # 1. Inside read_snapshot: cleans in memory with ZERO DB writes.
        with app.runtime.read_snapshot():
            in_snap = ProactiveContacts.soul_profile_for(service, context)
            self.assertEqual(in_snap.worldview_era, "modern")
            self.assertEqual(in_snap.allowance_metaphor, "零花钱")
            self.assertNotEqual(in_snap.allowance_metaphor, "饭卡")
            # Persisted row was untouched inside read_snapshot.
            self.assertEqual(store.get(owner).allowance_metaphor, "饭卡")

        # 2. Outside read_snapshot: returns cleaned profile AND self-heals DB row.
        healed = ProactiveContacts.soul_profile_for(service, context)
        self.assertEqual(healed.worldview_era, "modern")
        self.assertEqual(healed.allowance_metaphor, "零花钱")
        self.assertEqual(store.get(owner).allowance_metaphor, "零花钱")

        # 3. BalanceEvents._metaphor() never returns "饭卡" for this persona.
        balance = BalanceContactEvents.__new__(BalanceContactEvents)
        balance.contacts = SimpleNamespace(
            soul_profile_for=lambda ctx: ProactiveContacts.soul_profile_for(service, ctx),
        )
        self.assertEqual(balance._metaphor(context), "零花钱")

        # 4. Locked manual override is strictly respected even if campus/饭卡.
        locked = PersonaSoulProfile(
            role_id=context.role_binding.role.subject_id,
            worldview_era="campus",
            allowance_metaphor="饭卡",
            persona_hash="manual-hash",
            manual_override_lock=True,
            source="manual",
            updated_at="2026-12-12T00:00:00+00:00",
        )
        store.save(owner, locked)
        preserved = ProactiveContacts.soul_profile_for(service, context)
        self.assertEqual(preserved.worldview_era, "campus")
        self.assertEqual(preserved.allowance_metaphor, "饭卡")
