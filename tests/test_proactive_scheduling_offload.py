"""The contact planner is off the AstrBot event loop, but task activation stays on it."""

import asyncio
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from companion_v2.execution.models import TaskError
from companion_v2.proactive.scheduling import ContactSchedule


class ContactScheduleOffloadTests(unittest.IsolatedAsyncioTestCase):
    def _planning_schedule(self, rows, planner):
        scheduler = object.__new__(ContactSchedule)
        scheduler._closed = False
        scheduler._advancing = False
        scheduler._planning = None
        scheduler._workers = {}
        scheduler._judges = {}
        scheduler._maintenance_contexts = {}
        scheduler.tasks = SimpleNamespace(now=lambda: "tick")
        scheduler._cursor = 0
        scheduler._native_cursor = 0
        scheduler._begin_tick = lambda: ("now", rows, 1, len(rows), 0)
        scheduler._row_available = lambda *_: True
        scheduler._row_cursor = lambda *_: None
        scheduler._plan_one = planner
        scheduler._activate_plan = lambda *_: 0
        scheduler._note_coordinator = Mock()
        scheduler._row_context = lambda _: "context"
        scheduler._note_window = Mock()
        scheduler._reap_completed_workers = lambda: None
        scheduler._has_extension_proactive_providers = lambda: False
        return scheduler

    def test_advance_isolates_candidate_value_error_and_continues(self):
        rows = [
            {"origin_key": "broken", "sequence": 1},
            {"origin_key": "healthy", "sequence": 2},
        ]
        planned = []

        def planner(row, _now):
            planned.append(row["origin_key"])
            if row["origin_key"] == "broken":
                raise ValueError("invalid news source URL")

        scheduler = self._planning_schedule(rows, planner)
        scheduler.advance()

        self.assertEqual(planned, ["broken", "healthy"])
        scheduler._note_window.assert_called_once_with(
            "context", rows[0], "now", "validation", "failed", "contact_candidate_planning_error",
        )
        scheduler._note_coordinator.assert_called_once_with("tick", "running", "contact_schedule_running")

    async def test_advance_async_isolates_candidate_value_error_and_continues(self):
        rows = [
            {"origin_key": "broken", "sequence": 1},
            {"origin_key": "healthy", "sequence": 2},
        ]
        planned = []

        def planner(row, _now):
            planned.append(row["origin_key"])
            if row["origin_key"] == "broken":
                raise ValueError("invalid news source URL")

        scheduler = self._planning_schedule(rows, planner)
        await scheduler.advance_async()

        self.assertEqual(planned, ["broken", "healthy"])
        scheduler._note_window.assert_called_once_with(
            "context", rows[0], "now", "validation", "failed", "contact_candidate_planning_error",
        )
        scheduler._note_coordinator.assert_called_once_with("tick", "running", "contact_schedule_running")

    async def test_advance_async_still_propagates_supervisor_fencing(self):
        row = {"origin_key": "fenced", "sequence": 1}
        error = TaskError("supervisor_fenced", "new host took ownership")

        def planner(_row, _now):
            raise error

        scheduler = self._planning_schedule([row], planner)
        with self.assertRaises(TaskError) as caught:
            await scheduler.advance_async()

        self.assertIs(caught.exception, error)
        scheduler._note_window.assert_called_once_with(
            "context", row, "now", "validation", "failed", "supervisor_fenced",
        )

    def test_advance_still_propagates_supervisor_generation_conflict(self):
        row = {"origin_key": "fenced", "sequence": 1}
        error = TaskError("supervisor_generation_conflict", "new host took ownership")

        def planner(_row, _now):
            raise error

        scheduler = self._planning_schedule([row], planner)
        with self.assertRaises(TaskError) as caught:
            scheduler.advance()

        self.assertIs(caught.exception, error)
        scheduler._note_window.assert_called_once_with(
            "context", row, "now", "validation", "failed", "supervisor_generation_conflict",
        )

    async def test_advance_async_plans_in_worker_and_activates_on_loop(self):
        scheduler = object.__new__(ContactSchedule)
        scheduler._closed = False
        scheduler._advancing = False
        scheduler._planning = None
        scheduler._workers = {}
        scheduler._judges = {}
        scheduler._maintenance_contexts = {}
        scheduler.tasks = SimpleNamespace(now=lambda: object())
        scheduler._cursor = 1
        scheduler._native_cursor = 1
        row = {"origin_key": "origin", "sequence": 1}
        plan = ("plan",)

        seen = {}
        loop_thread = threading.get_ident()
        scheduler._begin_tick_offload = lambda *_: ("ready", (object(), (row,), 1, 1, 0), ())
        scheduler._row_available = lambda *_: True
        scheduler._row_cursor = lambda current: seen.setdefault("cursor", current)

        def plan_one(current, now):
            seen["plan_thread"] = threading.get_ident()
            threading.Event().wait(0.05)
            return plan

        def activate(current, current_plan, available, now):
            seen["activate_thread"] = threading.get_ident()
            seen["plan"] = current_plan
            return available - 1

        scheduler._plan_one = plan_one
        scheduler._activate_plan = activate
        scheduler._note_coordinator = lambda *args: seen.setdefault("coordinator_thread", threading.get_ident())

        ticks = 0

        async def ticker():
            nonlocal ticks
            for _ in range(3):
                await asyncio.sleep(0.005)
                ticks += 1

        await asyncio.gather(ticker(), scheduler.advance_async())
        self.assertNotEqual(seen["plan_thread"], loop_thread)
        self.assertEqual(seen["activate_thread"], loop_thread)
        self.assertNotEqual(seen["coordinator_thread"], loop_thread)
        self.assertEqual(seen["plan"], plan)
        self.assertGreater(ticks, 0, "event loop must keep running while candidate sources are evaluated")

    async def test_close_waits_for_inflight_planner_before_closing_sources(self):
        scheduler = object.__new__(ContactSchedule)
        scheduler._closed = False
        scheduler._workers = {}
        scheduler._judges = {}
        for name in ("events", "growth_events", "journal_events", "calendar_events",
                     "reminiscence_events", "weather_events", "weather_change_events",
                     "official_alert_events"):
            setattr(scheduler, name, None)
        seen = {}
        planning = asyncio.create_task(asyncio.sleep(0.05))
        scheduler._planning = planning

        class Source:
            def close(self):
                seen["closed_after_planner"] = planning.done()

        scheduler.balance_events = Source()
        scheduler.news_events = Source()
        scheduler.screen_events = Source()

        await scheduler.close()
        self.assertTrue(seen["closed_after_planner"], "planner must finish before sources close")
        self.assertTrue(planning.done())


if __name__ == "__main__":
    unittest.main()
