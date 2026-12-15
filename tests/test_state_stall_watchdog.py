"""Deterministic FakeClock regression tests for the Layer-2 state stall watchdog:
- Activity-gated self-healing (stuck worker cancellation, zombie native turn reaping,
  and stale schedule nudging),
- 15-minute per-role cooldown, 240s debounce, sleep gate, and 12h quiet-period 0-trigger,
- Cross-thread safety when patrol executes inside ``asyncio.to_thread``,
- Supervisor fencing error propagation (never swallowed by patrol/watchdog),
- Read-only status projection integrating ``StateWatchdog`` with ``app.driver_health``.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_turns import NativeConversationTurns
from companion_v2.execution.models import TaskError, encode, stamp
from companion_v2.proactive.management import ContactManagement
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.role_work.state.watchdog import (
    STATE_WATCHDOG_COOLDOWN_SECONDS,
    STATE_WATCHDOG_DEBOUNCE_SECONDS,
    STATE_WATCHDOG_MIN_STALE_MINUTES,
    StateWatchdog,
    combined_health_stats,
)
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


class StateStallWatchdogTests(StateFixture, unittest.IsolatedAsyncioTestCase):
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

        # Simulate 12 hours of quiet silence with 0 chat inputs.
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

        # Stuck worker & zombie turn & scan cache are all cleared, next_at pulled to now.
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

        # StateManagement & ContactManagement expose read-only watchdog_stats alongside driver_health.
        state_status = manager.status(self.core).unwrap()
        self.assertIn("driver_health", state_status)
        self.assertEqual(state_status["watchdog_stats"]["recovered_count"], 1)
        self.assertEqual(state_status["watchdog_stats"]["last_reason"], "stale_worker_cancelled")
        self.assertEqual(state_status["maintenance"]["watchdog_stats"]["recovered_count"], 1)

        contact_status = ContactManagement(app, context).status(self.core).unwrap()
        self.assertIn("driver_health", contact_status)
        self.assertEqual(contact_status["watchdog_stats"]["recovered_count"], 1)
        self.assertEqual(contact_status["watchdog_stats"]["last_reason"], "stale_worker_cancelled")

        # Now maintenance advances cleanly and updates state revision 1 -> 2.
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

        # First chat at T0, second chat at T0 + 50min (first_chat elapsed >45m, last_chat elapsed = 60s < 240s).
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

        self.assertEqual(STATE_WATCHDOG_COOLDOWN_SECONDS, 900)
        self.assertEqual(STATE_WATCHDOG_MIN_STALE_MINUTES, 45)

    async def test_watchdog_reaps_stuck_workers_safely_from_to_thread_worker(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        sm = app.state_maintenance
        mono = FakeMonotonic(5000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)
        schedule_key = role_schedule_key(context)

        sm.note_input(context, "cross-thread-ev-1")
        hung_worker = asyncio.create_task(asyncio.sleep(3600))
        self.addCleanup(hung_worker.cancel)
        sm.workers[context.key] = hung_worker
        sm.worker_schedules[context.key] = (schedule_key, 1, True)
        sm._watchdog._observed_worker_started[context.key] = mono.now

        async def _boom():
            raise RuntimeError("orphaned-worker-error")

        failed_worker = asyncio.create_task(_boom())
        await asyncio.gather(failed_worker, return_exceptions=True)
        sm.workers["orphan-failed"] = failed_worker
        sm.worker_schedules["orphan-failed"] = (schedule_key, 1, True)
        sm._watchdog._observed_worker_started["orphan-failed"] = mono.now
        # The live background driver from ready() would otherwise reap the
        # finished orphan before the watchdog thread counts it (1 != 2).
        reaper = patch.object(sm, "collect_reaped_workers", return_value=())
        reaper.start()
        self.addCleanup(reaper.stop)

        self.clock.advance(timedelta(minutes=50))
        mono.advance(50 * 60.0)

        with self.assertLogs("companion_v2.role_work.state.watchdog", level="WARNING"):
            recovered = await asyncio.to_thread(sm.check_stale_watchdog, self.clock.now())

        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["cleared_workers"], 2)
        self.assertEqual(sm.workers, {})
        self.assertEqual(sm.watchdog_stats(context, now=self.clock.now())["recovered_count"], 1)

        await self.until(lambda: hung_worker.cancelled())
        self.assertTrue(hung_worker.cancelled())

    async def test_watchdog_propagates_supervisor_fencing_error_through_patrol(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        sm = app.state_maintenance
        sm._patrol_checked_at = None

        def _fenced(*_args, **_kwargs):
            raise TaskError("supervisor_fenced", "superseded by newer supervisor")

        with patch.object(sm.service, "settings", side_effect=_fenced):
            with self.assertRaises(TaskError) as ctx:
                sm.patrol()
        self.assertEqual(ctx.exception.code, "supervisor_fenced")

    async def test_combined_health_stats_merges_watchdog_and_driver_health(self):
        _, app, context, _ = await self.ready(maintenance_minutes=20)
        sm = app.state_maintenance
        mono = FakeMonotonic(6000.0)
        sm._watchdog = StateWatchdog(sm, monotonic=mono)

        sm.note_input(context, "merge-ev-1")
        self.clock.advance(timedelta(minutes=50))
        mono.advance(50 * 60.0)
        recovered = sm.check_stale_watchdog(self.clock.now())
        self.assertEqual(len(recovered), 1)

        # Simulate one upstream driver recovery occurring 2 minutes later.
        self.clock.advance(timedelta(minutes=2))
        driver_at = self.clock.now()
        app._driver_recoveries = (*app._driver_recoveries, driver_at)

        combined = combined_health_stats(app, context, now=driver_at)
        self.assertEqual(combined["recovered_count"], 2)
        self.assertEqual(combined["last_recovered_at"], stamp(driver_at))
        self.assertEqual(combined["last_reason"], "driver_restart")


if __name__ == "__main__":
    unittest.main()
