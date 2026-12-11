"""One drive pass is bounded, and no maintenance unit starves.

``_drive`` used to call every component ``advance()`` unconditionally. A unit whose
cost grows with the stored history therefore occupied the event loop for its whole
duration, with intake, timers and page reads behind it. The scheduler keeps the
order and the yields but caps a pass; these tests pin the cap, the resumption point
and the guarantee that a deferred unit is served on a later pass.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import sqlite3
import unittest
from unittest.mock import AsyncMock, patch

from companion_v2.execution.models import TaskError
from companion_v2.host.tick_budget import StagedOffload, TickScheduler, TickUnit
from companion_v2.storage.runtime import StorageWriterBusyError
from tests.test_host_application import HostFixture


class SteppingClock:
    """A monotonic clock that advances a fixed amount on every reading."""

    def __init__(self, step):
        self.now = 0.0
        self.step = step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


def recorder(ran):
    def record(name):
        def run():
            ran.append(name)
            return name
        return run
    return record


class TickSchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_units_run_in_order_and_report_their_results(self):
        ran = []
        scheduler = TickScheduler(tuple(TickUnit(name, recorder(ran)(name))
                                        for name in ("first", "second", "third")),
                                  budget_seconds=10.0)
        report = await scheduler.advance()
        self.assertEqual(ran, ["first", "second", "third"])
        self.assertTrue(report.completed)
        self.assertEqual(report.ran, ("first", "second", "third"))
        self.assertEqual(report.results, {"first": "first", "second": "second", "third": "third"})
        self.assertEqual(scheduler.cursor, 0)

    async def test_a_spent_slice_defers_the_rest_and_resumes_there(self):
        ran = []
        units = tuple(TickUnit(name, recorder(ran)(name))
                      for name in ("first", "second", "third", "fourth"))
        # Each clock reading costs 50 ms, so a 60 ms slice fits exactly two units.
        scheduler = TickScheduler(units, budget_seconds=0.06, clock=SteppingClock(0.05))
        # The first rotation is never deferred: it is the startup look, and every
        # component decides from it.
        startup = await scheduler.advance()
        self.assertTrue(startup.completed)
        self.assertEqual(ran, ["first", "second", "third", "fourth"])
        ran.clear()

        deferred = await scheduler.advance()
        self.assertEqual(ran, ["first", "second"])
        self.assertFalse(deferred.completed)
        self.assertEqual(deferred.ran, ("first", "second"))
        self.assertEqual(scheduler.cursor, 2)

        resumed = await scheduler.advance()
        self.assertEqual(ran, ["first", "second", "third", "fourth"])
        self.assertTrue(resumed.completed)
        self.assertEqual(scheduler.cursor, 0)

    async def test_one_unit_always_runs_even_when_the_slice_is_already_spent(self):
        ran = []
        scheduler = TickScheduler((TickUnit("only", recorder(ran)("only")),),
                                  budget_seconds=1e-9, clock=SteppingClock(1.0))
        report = await scheduler.advance()
        self.assertEqual(ran, ["only"])
        self.assertTrue(report.completed)

    async def test_the_startup_rotation_is_never_deferred(self):
        """The first look must see exactly what the unconditional pass saw.

        Components decide from that first look — the expression service opens its
        one-minute discovery gate from it whether or not it found work — so a unit
        left for a later slice would answer a different question than before.
        """

        names = ("first", "second", "third")
        ran = []
        scheduler = TickScheduler(tuple(TickUnit(name, recorder(ran)(name)) for name in names),
                                  budget_seconds=1e-9, clock=SteppingClock(1.0))
        report = await scheduler.advance()
        self.assertEqual(ran, list(names))
        self.assertTrue(report.completed)

    async def test_no_unit_starves_when_every_slice_runs_out(self):
        names = ("first", "second", "third", "fourth", "fifth")
        ran = []
        scheduler = TickScheduler(tuple(TickUnit(name, recorder(ran)(name)) for name in names),
                                  budget_seconds=1e-9, clock=SteppingClock(1.0))
        await scheduler.advance()  # the unbounded startup rotation
        ran.clear()
        for _ in range(len(names)):
            await scheduler.advance()
        self.assertEqual(ran, list(names))

    async def test_a_failing_unit_cools_down_while_other_units_keep_running(self):
        ran = []
        clock = SteppingClock(0)
        attempts = 0

        def explode():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError("unit failed")
            return "recovered"

        scheduler = TickScheduler((TickUnit("first", recorder(ran)("first")),
                                   TickUnit("boom", explode),
                                   TickUnit("last", recorder(ran)("last"))),
                                  budget_seconds=10.0, clock=clock)
        with self.assertLogs("companion_v2.host.tick_budget", "ERROR"):
            first = await scheduler.advance()
        self.assertTrue(first.completed)
        self.assertEqual(first.results["boom"]["isolated_error"], "RuntimeError")
        self.assertEqual(ran, ["first", "last"])
        second = await scheduler.advance()
        self.assertEqual(second.ran, ("first", "last"))
        self.assertEqual(attempts, 1)
        clock.now += 5.0
        self.assertEqual((await scheduler.advance()).results["boom"], "recovered")

    async def test_startup_isolates_a_failed_stage_scan_or_apply(self):
        for phase in ("stage", "scan", "apply"):
            with self.subTest(phase=phase):
                ran, cleaned = [], []

                def fail_if(target):
                    if phase == target:
                        raise ValueError("invalid unit")

                def broken_stage():
                    fail_if("stage")
                    return StagedOffload(
                        "offload", scan=lambda: fail_if("scan"),
                        apply=lambda _: fail_if("apply"), cleanup=lambda: cleaned.append("broken"),
                    )

                units = (
                    TickUnit("first", lambda: None, stage=lambda: StagedOffload(
                        "offload", scan=lambda: "first", apply=ran.append)),
                    TickUnit("broken", lambda: None, stage=broken_stage),
                    TickUnit("last", recorder(ran)("last")),
                )
                scheduler = TickScheduler(units, budget_seconds=10.0)
                with self.assertLogs("companion_v2.host.tick_budget", "ERROR"):
                    report = await scheduler.advance()
                self.assertTrue(report.completed)
                self.assertEqual(ran, ["first", "last"])
                self.assertEqual(report.results["broken"]["isolated_error"], "ValueError")
                self.assertEqual(cleaned, [] if phase == "stage" else ["broken"])

    async def test_startup_scan_fencing_discards_scanned_work_and_propagates(self):
        applied, cleaned = [], []

        def fenced():
            raise TaskError("supervisor_fenced", "new host took ownership")

        scheduler = TickScheduler((
            TickUnit("first", lambda: None, stage=lambda: StagedOffload(
                "offload", scan=lambda: 1, apply=applied.append, cleanup=lambda: cleaned.append("first"))),
            TickUnit("fenced", lambda: None, stage=lambda: StagedOffload(
                "offload", scan=fenced, cleanup=lambda: cleaned.append("fenced"))),
        ), budget_seconds=10.0)
        with self.assertRaisesRegex(TaskError, "new host took ownership"):
            await scheduler.advance()
        self.assertEqual(applied, [])
        self.assertEqual(cleaned, ["first", "fenced"])

    async def test_startup_write_contention_retries_the_failed_unit(self):
        def busy(_):
            raise StorageWriterBusyError("database writer is busy")

        scheduler = TickScheduler((
            TickUnit("writer", lambda: None, stage=lambda: StagedOffload("offload", scan=lambda: 1, apply=busy)),
            TickUnit("last", lambda: "last"),
        ), budget_seconds=10.0)
        result = await scheduler.advance()
        self.assertFalse(result.completed)
        self.assertEqual(scheduler.cursor, 0)
        self.assertEqual(result.results["writer"]["deferred"], "sqlite_operational_error")

    def test_a_rotation_needs_named_unique_units_and_a_positive_budget(self):
        with self.assertRaises(ValueError):
            TickScheduler((), budget_seconds=1.0)
        with self.assertRaises(ValueError):
            TickScheduler((TickUnit("a", lambda: None), TickUnit("a", lambda: None)),
                          budget_seconds=1.0)
        with self.assertRaises(ValueError):
            TickScheduler((TickUnit("a", lambda: None),), budget_seconds=0)


class DrivePassBudgetTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_driver_recovers_without_closing_intake(self):
        host = self.host()
        app = host.application
        app.on_driver_fault = AsyncMock()
        app.DRIVER_RESTART_DELAYS_SECONDS = (0,)
        advance_foreground = app._advance_foreground
        retrying = []

        async def fail_once():
            retrying.append(app.driver_health(now=app.now())["retrying"])
            if len(retrying) == 1:
                raise RuntimeError("temporary driver error")
            await advance_foreground()

        with patch.object(app, "_advance_foreground", fail_once), self.assertLogs("companion_v2.host.application", "WARNING"):
            await self.start(host)
            await self.until(lambda: app.driver_health(now=app.now())["recovered_count_24h"] == 1)
        self.assertEqual(app.state, "running")
        self.assertEqual(retrying[:2], [False, True])
        health = app.driver_health(now=app.now())
        self.assertFalse(health["retrying"])
        self.assertIsNotNone(health["last_recovered_at"])
        self.assertEqual(app.driver_health(now=app.now() + timedelta(hours=24))["recovered_count_24h"], 0)
        app.on_driver_fault.assert_not_awaited()

    async def test_fenced_driver_stops_without_restarting(self):
        host = self.host()
        app = host.application
        app.on_driver_fault = AsyncMock()
        drive_once = AsyncMock(side_effect=TaskError("supervisor_fenced", "another host took over"))
        with patch.object(app, "_drive_once", drive_once), self.assertLogs("companion_v2.host.application", "ERROR"):
            await self.start(host)
            await asyncio.wait_for(app._driver, timeout=3)
        self.assertEqual(drive_once.await_count, 1)
        self.assertEqual(app.state, "faulted")
        self.assertEqual(app.failure_code, "supervisor_fenced")
        self.assertEqual(app.driver_health(now=app.now())["failure_reason"], "fenced")
        app.on_driver_fault.assert_not_awaited()

    async def test_driver_closes_intake_after_repeated_failures(self):
        host = self.host()
        app = host.application
        app.on_driver_fault = AsyncMock()
        app.DRIVER_RESTART_DELAYS_SECONDS = (0,)
        drive_once = AsyncMock(side_effect=RuntimeError("persistent driver error"))
        with patch.object(app, "_drive_once", drive_once), self.assertLogs("companion_v2.host.application", "WARNING"):
            await self.start(host)
            await asyncio.wait_for(app._driver, timeout=3)
        self.assertEqual(drive_once.await_count, 2)
        self.assertEqual(app.state, "faulted")
        self.assertEqual(app.failure_code, "host_dispatch_failed")
        health = app.driver_health(now=app.now())
        self.assertFalse(health["retrying"])
        self.assertEqual(health["recovered_count_24h"], 0)
        self.assertEqual(health["failure_reason"], "retry_exhausted")
        app.on_driver_fault.assert_awaited_once_with(app.failure_detail)
        self.assertEqual(app.failure_detail["error_type"], "RuntimeError")

    async def test_a_transient_sqlite_lock_is_deferred_instead_of_killing_the_host(self):
        attempts = []

        def locked():
            attempts.append("locked")
            raise sqlite3.OperationalError("database is locked")

        scheduler = TickScheduler((TickUnit("reflection", locked), TickUnit("next", lambda: "ok")),
                                  budget_seconds=10.0)
        first = await scheduler.advance()
        self.assertFalse(first.completed)
        self.assertEqual(first.ran, ())
        self.assertEqual(first.results["reflection"]["deferred"], "sqlite_operational_error")
        self.assertEqual(scheduler.cursor, 0)
        self.assertEqual(attempts, ["locked"])

        # A later slice retries the same unit rather than skipping it.
        first_unit = scheduler._units[0]
        scheduler._units = (TickUnit("reflection", lambda: "recovered"), first_unit.__class__("next", lambda: "ok"))
        second = await scheduler.advance()
        self.assertTrue(second.completed)
        self.assertEqual(second.ran, ("reflection", "next"))

    async def test_every_component_is_still_served_when_slices_are_tiny(self):
        """The bound may delay a unit, never drop it."""

        from unittest import mock

        host = self.host()
        application = host.application
        application.TICK_BUDGET_SECONDS = 1e-9  # one unit per pass, worst case
        spied = {}
        for name, (component, method) in {
                "state-maintenance": (application.state_maintenance, "advance"),
                "expression-style": (application.expression_style, "advance"),
                "journal-schedule": (application.journal_schedule, "advance"),
                "background": (application.background, "advance")}.items():
            patcher = mock.patch.object(component, method, wraps=getattr(component, method))
            spied[name] = patcher.start()
            self.addCleanup(patcher.stop)

        await self.start(host)
        deadline = asyncio.get_running_loop().time() + 10.0
        while asyncio.get_running_loop().time() < deadline:
            if all(spy.call_count for spy in spied.values()):
                break
            await asyncio.sleep(0.02)
        self.assertTrue(all(spy.call_count for spy in spied.values()),
                        {name: spy.call_count for name, spy in spied.items()})
        # Both background units ran: the planner page and the delivery page.
        spellings = [call.kwargs for call in spied["background"].call_args_list]
        self.assertIn({"planners": False}, spellings)
        self.assertIn({}, spellings)


if __name__ == "__main__":
    unittest.main()
