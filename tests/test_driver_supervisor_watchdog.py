"""Deterministic FakeClock regression tests for PR-B2:
- CompanionApplication Driver Supervisor: exponential backoff (2s->5s->15s->60s->300s),
  10-minute sliding window circuit breaker (5 crashes -> faulted), window expiry,
  and strict non-restart on CancelledError & supervisor fencing.
- StateWatchdog: activity-gated self-healing (stuck worker, stale native_turn, schedule nudge),
  15-minute per-role cooldown, 240s debounce, sleep gate, and 12h nighttime 0-chat 0-trigger.
- Read-only status projection (StateManagement & ContactManagement) exposing watchdog_stats.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.execution.models import TaskError, encode, stamp
from companion_v2.host.application import CompanionApplication
from companion_v2.proactive.management import ContactManagement
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.role_work.state.watchdog import (
    STATE_WATCHDOG_COOLDOWN_SECONDS,
    STATE_WATCHDOG_DEBOUNCE_SECONDS,
    STATE_WATCHDOG_MIN_STALE_MINUTES,
    StateWatchdog,
)
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class FakeMonotonic:
    def __init__(self, start: float = 1000.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


class DriverSupervisorTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    async def test_supervisor_exponential_backoff_and_10min_5_crash_circuit_breaker(self):
        host = self.host()
        app = host.application
        sleeps: list[float] = []
        attempts = [0]

        async def _fake_sleep(seconds: float):
            sleeps.append(seconds)
            self.clock.advance(timedelta(seconds=seconds))

        async def _always_crash():
            attempts[0] += 1
            raise RuntimeError(f"unexpected-crash-{attempts[0]}")

        app._supervisor_sleep = _fake_sleep
        app.state = "running"

        with patch.object(app, "_drive_once", side_effect=_always_crash):
            with self.assertLogs("companion_v2.host.application", level="ERROR") as logs:
                await app._drive_supervisor()

        self.assertEqual(attempts[0], CompanionApplication.DRIVER_SUPERVISOR_MAX_RESTARTS)
        self.assertEqual(sleeps, [2.0, 5.0, 15.0, 60.0])
        self.assertEqual(app.state, "faulted")
        self.assertTrue(app._driver_circuit_open)
        self.assertEqual(app.failure_code, "host_dispatch_failed")
        self.assertTrue(any("已触发熔断停机" in r.getMessage() for r in logs.records))
        stats = app.driver_recovery_stats(now=self.clock.now())
        self.assertEqual(stats["recovered_count"], 4)
        self.assertEqual(stats["last_reason"], "driver_restart")
        # Circuit breaker open -> ensure_driver_alive refuses to revive.
        self.assertFalse(app.ensure_driver_alive())

    async def test_supervisor_recovers_after_transient_crash_and_resets_window_after_10min(self):
        host = self.host()
        app = host.application
        sleeps: list[float] = []
        attempts = [0]

        async def _fake_sleep(seconds: float):
            sleeps.append(seconds)
            self.clock.advance(timedelta(seconds=seconds))

        async def _flaky_drive():
            attempts[0] += 1
            if attempts[0] in (1, 2, 3, 4):
                raise RuntimeError("transient-burst-1")
            if attempts[0] == 5:
                # Survive longer than the 600s sliding window, then hit one more transient crash.
                self.clock.advance(timedelta(seconds=605))
                raise RuntimeError("transient-after-window")
            # Attempt 6: healthy exit
            return

        app._supervisor_sleep = _fake_sleep
        app.state = "running"

        with patch.object(app, "_drive_once", side_effect=_flaky_drive):
            with self.assertLogs("companion_v2.host.application", level="ERROR"):
                await app._drive_supervisor()

        self.assertEqual(attempts[0], 6)
        # First 4 crashes used 2, 5, 15, 60; 5th crash happened >600s later so backoff reset to 2.0!
        self.assertEqual(sleeps, [2.0, 5.0, 15.0, 60.0, 2.0])
        self.assertEqual(app.state, "running")
        self.assertFalse(app._driver_circuit_open)
        self.assertEqual(app.driver_recovery_stats(now=self.clock.now())["recovered_count"], 5)

    async def test_supervisor_never_restarts_on_fencing_or_cancellation(self):
        for code in ("supervisor_fenced", "supervisor_generation_conflict"):
            host = self.host()
            app = host.application
            sleeps: list[float] = []
            attempts = [0]

            async def _fake_sleep(seconds: float):
                sleeps.append(seconds)

            async def _fenced(c=code):
                attempts[0] += 1
                raise TaskError(c, "superseded by newer supervisor")

            app._supervisor_sleep = _fake_sleep
            app.state = "running"
            with patch.object(app, "_drive_once", side_effect=_fenced):
                await app._drive_supervisor()

            self.assertEqual(attempts[0], 1, code)
            self.assertEqual(sleeps, [], code)
            self.assertEqual(app.state, "faulted", code)
            self.assertEqual(app.failure_code, code)

        # CancelledError propagates cleanly without restarting or faulting.
        host = self.host()
        app = host.application
        sleeps = []

        async def _cancelled():
            raise asyncio.CancelledError()

        app._supervisor_sleep = lambda s: sleeps.append(s)
        app.state = "running"
        with patch.object(app, "_drive_once", side_effect=_cancelled):
            with self.assertRaises(asyncio.CancelledError):
                await app._drive_supervisor()
        self.assertEqual(sleeps, [])
        self.assertEqual(app.state, "running")


class StateWatchdogAndProjectionTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def ready(self, **changes):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, **changes)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                ((NOW + timedelta(days=1)).isoformat(),),
            )
        await self.start(host)
        return host, app, context, manager

    async def test_watchdog_nighttime_12h_zero_chat_triggers_zero_times_and_zero_llm_calls(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        app.role_state.write(
            context,
            data=state_data(mood="平静", energy=80),
            expected_revision=0,
            operation_key="seed-night",
        )
        sm = app.state_maintenance
        mono = FakeMonotonic(1000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)

        # Simulate 12 hours of nighttime silence with 0 chat inputs.
        for _ in range(12):
            self.clock.advance(timedelta(seconds=3600))
            mono.advance(3600.0)
            recovered = sm.check_stale_watchdog(self.clock.now())
            self.assertEqual(recovered, ())

        self.assertEqual(sm.watchdog_stats(context, now=self.clock.now())["recovered_count"], 0)
        self.assertEqual(len(self.called), 0)

    async def test_watchdog_recovers_stalled_role_with_chat_cleans_worker_and_native_turn_and_advances_revision(self):
        _, app, context, manager = await self.ready(maintenance_minutes=20)
        NativeConversationTurns(self.runtime)
        app.role_state.write(
            context,
            data=state_data(mood="平静", energy=70),
            expected_revision=0,
            operation_key="seed-stale",
        )
        sm = app.state_maintenance
        mono = FakeMonotonic(2000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)
        schedule_key = role_schedule_key(context)

        # Simulate 5 real chat inputs arriving after the last state refresh.
        for idx in range(5):
            self.clock.advance(timedelta(seconds=60))
            mono.advance(60.0)
            sm.note_input(context, f"chat-ev-{idx}")

        # Plant all 3 stall symptoms simultaneously:
        # 1) a hung worker older than 210s,
        # 2) a zombie open native_turn older than 15min,
        # 3) schedule next_at pushed far into the future + stale _scan_after.
        hung_task = asyncio.create_task(asyncio.sleep(3600))
        self.addCleanup(hung_task.cancel)
        sm.workers[context.key] = hung_task
        sm.worker_schedules[context.key] = (schedule_key, 1, True)
        sm._watchdog._observed_worker_started[context.key] = mono.now
        sm._scan_after = ("9999-12-31T00:00:00+00:00", "zzz")
        zombie_at = self.clock.now()
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_turns
                   (turn_id, context_key, context_json, role_instruction, input_observation_id,
                    observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, NULL, ?, 'running', ?, NULL, 'private', ?, '')""",
                ("wd-zombie-1", context.key, encode(context), "role", stamp(zombie_at), stamp(zombie_at),
                 encode(context.role_binding)),
            )
            conn.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(hours=8)), schedule_key),
            )

        # Before threshold (< 45 min), watchdog does NOT fire.
        self.clock.advance(timedelta(minutes=30))
        mono.advance(30 * 60.0)
        self.assertEqual(sm.check_stale_watchdog(self.clock.now()), ())

        # Cross max(maintenance_minutes*2, 45min) = 45min AND >240s debounce -> watchdog self-heals!
        self.clock.advance(timedelta(minutes=20))
        mono.advance(20 * 60.0)
        with self.assertLogs("companion_v2.role_work.state.watchdog", level="WARNING") as logs:
            recovered = sm.check_stale_watchdog(self.clock.now())
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["reason"], "stale_worker_cancelled")
        self.assertEqual(recovered[0]["cleared_workers"], 1)
        self.assertEqual(recovered[0]["reaped_turns"], 1)
        self.assertEqual(recovered[0]["inputs_since_refresh"], 5)
        self.assertTrue(any("状态看门狗触发自动自愈" in r.getMessage() for r in logs.records))

        # Stuck worker & zombie turn & scan cache are all cleared, next_at pulled to now!
        self.assertEqual(sm.workers, {})
        self.assertIsNone(sm._scan_after)
        zombie_row = self.runtime.read_one(
            "SELECT generation_state FROM conversation_native_turns WHERE turn_id = ?", ("wd-zombie-1",)
        )
        self.assertEqual(zombie_row["generation_state"], "failed")
        sched_row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,)
        )
        self.assertEqual(sched_row["next_at"], stamp(self.clock.now()))

        # Per-role 15-minute cooldown prevents immediate re-triggering.
        self.clock.advance(timedelta(seconds=300))
        mono.advance(300.0)
        self.assertEqual(sm.check_stale_watchdog(self.clock.now()), ())

        # StateManagement & ContactManagement expose read-only watchdog_stats cleanly.
        state_status = manager.status(self.core).unwrap()
        self.assertEqual(state_status["watchdog_stats"]["recovered_count"], 1)
        self.assertEqual(state_status["watchdog_stats"]["last_reason"], "stale_worker_cancelled")
        self.assertEqual(state_status["maintenance"]["watchdog_stats"]["recovered_count"], 1)

        contact_status = ContactManagement(app, context).status(self.core).unwrap()
        self.assertEqual(contact_status["watchdog_stats"]["recovered_count"], 1)
        self.assertEqual(contact_status["watchdog_stats"]["last_reason"], "stale_worker_cancelled")

        # Now maintenance advances cleanly and updates state revision 1 -> 2!
        self.model_behavior = lambda _env: asyncio.sleep(
            0, result=answered(encode(state_data(mood="振作", energy=82)))
        )
        sm.advance()
        await self.until(lambda: (app.role_state.records.get(context, "current") or {}).get("revision") == 2)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 82)

    async def test_watchdog_respects_debounce_and_sleep_state(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        sm = app.state_maintenance
        mono = FakeMonotonic(3000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)

        # First chat at T0, second chat at T0 + 50min (so first_chat elapsed >45m, but last_chat elapsed = 60s < 240s).
        sm.note_input(context, "ev-first")
        self.clock.advance(timedelta(minutes=50))
        mono.advance(50 * 60.0)
        sm.note_input(context, "ev-recent")
        self.clock.advance(timedelta(seconds=60))
        mono.advance(60.0)
        self.assertEqual(sm.check_stale_watchdog(self.clock.now()), (), "must respect 240s debounce after latest chat")

        # While sleeping, even after debounce passes, watchdog must not fire.
        self.clock.advance(timedelta(seconds=STATE_WATCHDOG_DEBOUNCE_SECONDS))
        mono.advance(float(STATE_WATCHDOG_DEBOUNCE_SECONDS))
        with patch.object(sm, "_sleep_wake_at", return_value=self.clock.now() + timedelta(hours=4)):
            self.assertEqual(sm.check_stale_watchdog(self.clock.now()), ())

        # Once awake and past debounce + stale threshold, watchdog triggers cleanly.
        recovered = sm.check_stale_watchdog(self.clock.now())
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["reason"], "stale_schedule_nudged")

        # Verify cooldown constant is 15 minutes (900s) and threshold floor is 45 minutes.
        self.assertEqual(STATE_WATCHDOG_COOLDOWN_SECONDS, 900)
        self.assertEqual(STATE_WATCHDOG_MIN_STALE_MINUTES, 45)

    async def test_watchdog_and_ensure_driver_alive_work_safely_from_to_thread_worker(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        sm = app.state_maintenance
        mono = FakeMonotonic(5000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)
        schedule_key = role_schedule_key(context)

        # Record real chat activity and advance past threshold + debounce.
        sm.note_input(context, "cross-thread-ev-1")
        hung_worker = asyncio.create_task(asyncio.sleep(3600))
        self.addCleanup(hung_worker.cancel)
        sm.workers[context.key] = hung_worker
        sm.worker_schedules[context.key] = (schedule_key, 1, True)
        sm._watchdog._observed_worker_started[context.key] = mono.now

        # Also plant an already-failed orphaned worker to verify exception retrieval callback suppresses warnings.
        async def _boom():
            raise RuntimeError("orphaned-worker-error")

        failed_worker = asyncio.create_task(_boom())
        await asyncio.gather(failed_worker, return_exceptions=True)
        sm.workers["orphan-failed"] = failed_worker
        sm.worker_schedules["orphan-failed"] = (schedule_key, 1, True)
        sm._watchdog._observed_worker_started["orphan-failed"] = mono.now

        # Kill the current driver task so ensure_driver_alive must revive it from the worker thread.
        old_driver = app._driver
        old_driver.cancel()
        await asyncio.gather(old_driver, return_exceptions=True)
        self.assertTrue(old_driver.done())
        self.assertEqual(app.state, "running")

        self.clock.advance(timedelta(minutes=50))
        mono.advance(50 * 60.0)

        # Execute check_stale_watchdog inside asyncio.to_thread (mirroring stage_state_maintenance patrol).
        with self.assertLogs("companion_v2.role_work.state.watchdog", level="WARNING"):
            recovered = await asyncio.to_thread(sm.check_stale_watchdog, self.clock.now())

        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["cleared_workers"], 2)
        self.assertTrue(recovered[0]["driver_revived"])
        self.assertEqual(sm.workers, {})
        self.assertEqual(sm.watchdog_stats(context, now=self.clock.now())["recovered_count"], 1)

        # Yield to the owning event loop so call_soon_threadsafe callbacks run cleanly.
        await self.until(lambda: hung_worker.cancelled() and app._driver is not old_driver and not app._driver.done())
        self.assertTrue(hung_worker.cancelled())
        self.assertIsNot(app._driver, old_driver)
        self.assertFalse(app._driver.done())

        # Without any live loop, ensure_driver_alive returns False without raising.
        saved_loop, saved_driver = app._loop, app._driver
        app._loop = None
        app._driver = None
        try:
            self.assertFalse(await asyncio.to_thread(app.ensure_driver_alive))
        finally:
            app._loop, app._driver = saved_loop, saved_driver


if __name__ == "__main__":
    unittest.main()
