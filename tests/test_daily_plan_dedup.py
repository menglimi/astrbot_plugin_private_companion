"""Regression tests for settling daily planning retry and review attempts (#1005)."""

from __future__ import annotations

from datetime import datetime, time, timedelta
import json
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_observation import daily_observation
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import TaskError
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.growth.progress import growth_progress_profile
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture
from tests.test_role_tool_loop import answered


ZONE = ZoneInfo("Asia/Shanghai")


def _plan_item(title: str, start: datetime, minutes: int = 30, detail: str = "按节奏完成") -> dict:
    return {"title": title, "start": start.isoformat(), "minutes": minutes, "detail": detail}


class DailyPlanRetrySettlementTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=100),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="daily-dedup-tests", fields=configuration_fields(self.profiles))

    async def _ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True, planning_timezone="Asia/Shanghai")
        await self.start(host)
        app.state_maintenance.bind(context, "这是原角色，作息规律，喜欢晚间读书和喝暖牛奶。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        return app, context, manager

    async def test_retry_success_settles_daily_slot_and_stops_further_retry_and_review_slots(self):
        app, context, _ = await self._ready()
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        settings = app.role_state.settings(context)[0]

        mode, base_slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(mode, "daily")

        # Initial attempt fails (e.g. model timeout or malformed JSON).
        async def fail_once(_):
            raise TaskError("provider_wait_timed_out", "model timeout")

        self.model_behavior = fail_once
        first = await planner.run(context, instruction, mode=mode, slot=base_slot, automatic=True)
        self.assertEqual(first["state"], "failed")
        self.assertEqual(
            datetime.fromisoformat(planner.status(context)["next_review_at"]),
            NOW + timedelta(minutes=5),
        )

        # +5 min: :retry:5 fires. The balanced-density quality gate may use its
        # one bounded feedback retry before committing the same 2 daily plans.
        self.clock.advance(timedelta(minutes=5))
        mode, retry5_slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(retry5_slot, base_slot + ":retry:5")

        local_day = self.clock.now().astimezone(ZONE).date()
        retry_items = [
            _plan_item("晚间读书", datetime.combine(local_day, time(21, 0), ZONE), 30),
            _plan_item("睡前温牛奶", datetime.combine(local_day, time(23, 0), ZONE), 25),
        ]

        async def succeed(_):
            return answered(json.dumps({"items": retry_items}, ensure_ascii=False))

        self.model_behavior = succeed
        second = await planner.run(context, instruction, mode=mode, slot=retry5_slot, automatic=True)
        self.assertEqual(second["state"], "succeeded", second)
        self.assertEqual(second["saved"], 2)

        # Status immediately settles; next_review_at is cleared.
        status = planner.status(context)
        self.assertEqual(status["daily_result"]["state"], "succeeded")
        self.assertIsNone(status["next_review_at"])

        # Advancing past +15m, +30m, and later dayparts must NEVER emit :retry:15, :retry:30, or :review:*.
        for step in (timedelta(minutes=10), timedelta(minutes=20), timedelta(hours=5), timedelta(hours=6)):
            self.clock.advance(step)
            nxt = planner.opportunity(context, settings, self.clock.now())
            self.assertEqual(nxt[0], "horizon", f"unexpected follow-up daily slot after retry success: {nxt}")

        accepted = [item for item in app.calendar.inventory(context)["items"] if item["state"] == "accepted"]
        self.assertEqual(len(accepted), 2)
        self.assertEqual(len(self.called), 3)

    async def test_retry_5_failure_advances_to_retry_15_and_stops_before_retry_30_once_succeeded(self):
        app, context, _ = await self._ready()
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        settings = app.role_state.settings(context)[0]

        mode, base_slot, _ = planner.opportunity(context, settings, self.clock.now())

        async def fail(_):
            raise TaskError("provider_wait_timed_out", "model timeout")

        self.model_behavior = fail
        await planner.run(context, instruction, mode=mode, slot=base_slot, automatic=True)

        # +5 min: :retry:5 also fails.
        self.clock.advance(timedelta(minutes=5))
        mode, retry5_slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(retry5_slot, base_slot + ":retry:5")
        await planner.run(context, instruction, mode=mode, slot=retry5_slot, automatic=True)

        # +15 min after retry:5 failure: :retry:15 runs and succeeds.
        self.clock.advance(timedelta(minutes=15))
        mode, retry15_slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(retry15_slot, base_slot + ":retry:15")

        local_day = self.clock.now().astimezone(ZONE).date()

        async def succeed(_):
            return answered(json.dumps({"items": [
                _plan_item("整理书桌", datetime.combine(local_day, time(19, 0), ZONE), 30),
            ]}, ensure_ascii=False))

        self.model_behavior = succeed
        third = await planner.run(context, instruction, mode=mode, slot=retry15_slot, automatic=True)
        self.assertEqual(third["state"], "succeeded", third)

        # +30 min: :retry:30 must NOT run.
        self.clock.advance(timedelta(minutes=30))
        nxt = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(nxt[0], "horizon")
        self.assertIsNone(planner.status(context)["next_review_at"])

    async def test_intentional_empty_retry_settles_daily_slot(self):
        app, context, _ = await self._ready()
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        settings = app.role_state.settings(context)[0]

        mode, base_slot, _ = planner.opportunity(context, settings, self.clock.now())

        async def fail(_):
            raise TaskError("provider_wait_timed_out", "model timeout")

        self.model_behavior = fail
        await planner.run(context, instruction, mode=mode, slot=base_slot, automatic=True)

        self.clock.advance(timedelta(minutes=5))
        mode, retry5_slot, _ = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(retry5_slot, base_slot + ":retry:5")

        async def empty_plan(_):
            return answered(json.dumps({"items": []}, ensure_ascii=False))

        self.model_behavior = empty_plan
        second = await planner.run(context, instruction, mode=mode, slot=retry5_slot, automatic=True)
        self.assertEqual((second["state"], second["saved"]), ("succeeded", 0))

        self.clock.advance(timedelta(minutes=15))
        nxt = planner.opportunity(context, settings, self.clock.now())
        self.assertEqual(nxt[0], "horizon")
        self.assertIsNone(planner.status(context)["next_review_at"])

    async def test_failed_replacement_keeps_prior_plans_intact_until_retry_succeeds_and_settles(self):
        app, context, manager = await self._ready()
        planner = app.calendar_planning
        instruction = app.state_maintenance.bindings[context.key][1]
        local_day = NOW.astimezone(ZONE).date()

        settings_a = app.role_state.settings(context)[0]
        mode_a, slot_a, _ = planner.opportunity(context, settings_a, self.clock.now())

        async def round1(_):
            return answered(json.dumps({"items": [
                _plan_item("原晚间计划", datetime.combine(local_day, time(21, 0), ZONE), 30),
            ]}, ensure_ascii=False))

        self.model_behavior = round1
        await planner.run(context, instruction, mode=mode_a, slot=slot_a, automatic=True)

        # Settings token changes -> slot B fails on first try.
        self.configure(manager, planning_prompt="改一下偏好")
        planner.next_checks[context.key] = self.clock.now() + timedelta(days=1)
        settings_b = app.role_state.settings(context)[0]
        mode_b, slot_b, _ = planner.opportunity(context, settings_b, self.clock.now())

        async def fail(_):
            raise TaskError("provider_wait_timed_out", "temporary outage")

        self.model_behavior = fail
        failed = await planner.run(context, instruction, mode=mode_b, slot=slot_b, automatic=True)
        self.assertEqual(failed["state"], "failed")

        # Original 21:00 plan MUST remain accepted when replacement failed.
        items_after_fail = [i for i in app.calendar.inventory(context)["items"] if i["state"] == "accepted"]
        self.assertEqual([i["title"] for i in items_after_fail], ["原晚间计划"])

        # +5m: :retry:5 succeeds and atomically supersedes slot A's plan.
        self.clock.advance(timedelta(minutes=5))
        mode_r, retry5_slot, _ = planner.opportunity(context, settings_b, self.clock.now())
        self.assertEqual(retry5_slot, slot_b + ":retry:5")

        async def round2(_):
            return answered(json.dumps({"items": [
                _plan_item("新晚间计划", datetime.combine(local_day, time(21, 0), ZONE), 30),
            ]}, ensure_ascii=False))

        self.model_behavior = round2
        succeeded = await planner.run(context, instruction, mode=mode_r, slot=retry5_slot, automatic=True)
        self.assertEqual((succeeded["state"], succeeded["saved"], succeeded["replaced"]), ("succeeded", 1, 1))

        active = [i for i in app.calendar.inventory(context)["items"] if i["state"] == "accepted"]
        self.assertEqual([i["title"] for i in active], ["新晚间计划"])

        # And +15m must NOT launch :retry:15!
        self.clock.advance(timedelta(minutes=15))
        self.assertEqual(planner.opportunity(context, settings_b, self.clock.now())[0], "horizon")

    def test_active_or_uncertain_retry_blocks_subsequent_retry_and_review_slots(self):
        base_slot = "daily:Asia/Shanghai:2026-09-25"
        local = datetime(2026, 9, 25, 13, 0, tzinfo=ZONE)

        class _StubPlanner:
            def __init__(self, task_ids):
                self._task_ids = task_ids

            def _automatic_task_id(self, _context, slot):
                return self._task_ids.get(slot)

            def attempted(self, _context, slot, *, automatic=True):
                return slot in self._task_ids

        failed_base = {
            "task_id": "t-base",
            "state": "failed",
            "effect": "none",
            "committed": False,
            "operation_unknown": False,
            "observed_at": datetime(2026, 9, 25, 8, 0, tzinfo=ZONE).isoformat(),
        }
        for state, extra in (
            ("running", {"effect": "none", "committed": False, "operation_unknown": False}),
            ("uncertain", {"effect": "unknown", "committed": False, "operation_unknown": True}),
            ("failed", {"effect": "none", "committed": True, "operation_unknown": False}),
        ):
            retry_res = {
                "task_id": "t-retry-5",
                "state": state,
                "observed_at": datetime(2026, 9, 25, 8, 5, tzinfo=ZONE).isoformat(),
                **extra,
            }
            later_failed_review = {
                "task_id": "t-review-12",
                "state": "failed",
                "effect": "none",
                "committed": False,
                "operation_unknown": False,
                "observed_at": datetime(2026, 9, 25, 12, 0, tzinfo=ZONE).isoformat(),
            }
            results = {
                "t-base": failed_base,
                "t-retry-5": retry_res,
                "t-review-12": later_failed_review,
            }
            planner = _StubPlanner({
                base_slot: "t-base",
                base_slot + ":retry:5": "t-retry-5",
                base_slot + ":review:12": "t-review-12",
            })
            with patch("companion_v2.agenda.planning_observation.task_result", side_effect=lambda _p, _c, tid: results.get(tid)):
                result, next_slot, ready_at = daily_observation(planner, object(), base_slot, local)
            self.assertEqual(result["task_id"], "t-retry-5", state)
            self.assertIsNone(next_slot, state)
            self.assertIsNone(ready_at, state)


if __name__ == "__main__":
    unittest.main()
