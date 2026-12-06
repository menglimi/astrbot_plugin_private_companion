"""Deterministic FakeClock regression tests for PR-B1:
- TickScheduler unit-level fault isolation, exponential backoff, fencing/cancel propagation
- StateMaintenance hard wall-clock timeout (210s) and unified worker reaping (error/cancel/fencing)
- stage_state_maintenance & advance row-level fault isolation
- NativeConversationTurns stale-busy cutoff (900s) and patrol reaping
- Restart binding recovery from live group role activity without waiting for private chat
- state_foreground_active deferred CAS commit without wasting LLM tokens or logging [ERRO]
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

from companion_v2.conversation.native_turns import (
    NATIVE_TURN_STALE_BUSY_SECONDS,
    NativeConversationTurns,
    begin_inflight_turn,
    foreground_busy,
    reap_stale_open_turns,
)
from companion_v2.execution.models import TaskContext, TaskError, encode, stamp
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.host.tick_budget import StagedOffload, TickScheduler, TickUnit
from companion_v2.host.tick_offload import stage_state_maintenance
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.role_work.state import maintenance as state_maintenance_mod
from companion_v2.role_work.state.maintenance import (
    STATE_BUDGET_SECONDS,
    STATE_CANCELLED_RETRY_MINUTES,
    STATE_WORKER_HARD_TIMEOUT_SECONDS,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from tests.test_management_access import INSTALLATION, NOW, ROLE, SCOPE
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class ManualMonotonicClock:
    def __init__(self, start: float = 100.0):
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += float(seconds)
        return self.now


class TickSchedulerFaultIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_unit_failure_is_isolated_with_exponential_backoff_and_recovery(self):
        clock = ManualMonotonicClock(1000.0)
        calls = {"good_a": 0, "flaky": 0, "good_b": 0}
        should_fail = [True]

        def good_a():
            calls["good_a"] += 1
            return "a"

        def flaky():
            calls["flaky"] += 1
            if should_fail[0]:
                raise RuntimeError("transient bug")
            return "recovered"

        def good_b():
            calls["good_b"] += 1
            return "b"

        scheduler = TickScheduler(
            (
                TickUnit("good_a", good_a),
                TickUnit("flaky", flaky),
                TickUnit("good_b", good_b),
            ),
            budget_seconds=10.0,
            clock=clock,
        )

        # Failure #1 -> isolated, backoff = 5s; remaining units still run.
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR") as logs:
            report1 = await scheduler.advance()
        self.assertTrue(report1.completed)
        self.assertEqual(calls, {"good_a": 1, "flaky": 1, "good_b": 1})
        self.assertEqual(report1.results["flaky"], {"isolated_error": "RuntimeError", "consecutive_failures": 1})
        self.assertEqual(scheduler._unit_failures["flaky"], (1, 1005.0))
        self.assertTrue(any("维护单元异常已隔离" in r.getMessage() and r.exc_info for r in logs.records))

        # During 5s cooldown (+4.9s), flaky is skipped cleanly while healthy units run.
        clock.advance(4.9)
        report_cool = await scheduler.advance()
        self.assertTrue(report_cool.completed)
        self.assertEqual(calls, {"good_a": 2, "flaky": 1, "good_b": 2})
        self.assertEqual(report_cool.results["flaky"], {"isolated_cooldown": True, "consecutive_failures": 1})

        # Failure #2 (+0.1s -> 1005.0) -> backoff = 15s (1020.0)
        clock.advance(0.1)
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR"):
            report2 = await scheduler.advance()
        self.assertEqual(report2.results["flaky"], {"isolated_error": "RuntimeError", "consecutive_failures": 2})
        self.assertEqual(scheduler._unit_failures["flaky"], (2, 1020.0))

        # Failure #3 (+15s -> 1020.0) -> backoff = 45s (1065.0)
        clock.advance(15.0)
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR"):
            report3 = await scheduler.advance()
        self.assertEqual(report3.results["flaky"], {"isolated_error": "RuntimeError", "consecutive_failures": 3})
        self.assertEqual(scheduler._unit_failures["flaky"], (3, 1065.0))

        # Failure #4 (+45s -> 1065.0) -> backoff = 135s (1200.0)
        clock.advance(45.0)
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR"):
            report4 = await scheduler.advance()
        self.assertEqual(scheduler._unit_failures["flaky"], (4, 1200.0))

        # Failure #5 (+135s -> 1200.0) -> capped at 300s (1500.0)
        clock.advance(135.0)
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR"):
            report5 = await scheduler.advance()
        self.assertEqual(scheduler._unit_failures["flaky"], (5, 1500.0))

        # Success at +300s clears failure state completely.
        should_fail[0] = False
        clock.advance(300.0)
        report_ok = await scheduler.advance()
        self.assertEqual(report_ok.results["flaky"], "recovered")
        self.assertNotIn("flaky", scheduler._unit_failures)

    async def test_staged_first_rotation_isolates_unit_error_and_propagates_fencing_and_cancel(self):
        clock = ManualMonotonicClock(50.0)
        cleaned = []
        ran = []

        def stage_ok():
            return StagedOffload("offload", scan=lambda: "ok1", apply=lambda v: (ran.append(v), v)[1])

        def stage_boom_scan():
            return StagedOffload(
                "offload",
                scan=lambda: (_ for _ in ()).throw(ValueError("bad scan")),
                apply=lambda v: v,
                cleanup=lambda: cleaned.append("boom"),
            )

        def stage_after():
            return StagedOffload("offload", scan=lambda: "ok2", apply=lambda v: (ran.append(v), v)[1])

        scheduler = TickScheduler(
            (
                TickUnit("ok1", lambda: "ok1", stage=stage_ok),
                TickUnit("boom", lambda: "boom", stage=stage_boom_scan),
                TickUnit("ok2", lambda: "ok2", stage=stage_after),
            ),
            budget_seconds=10.0,
            clock=clock,
        )
        with self.assertLogs("companion_v2.host.tick_budget", level="ERROR"):
            report = await scheduler.advance()
        self.assertTrue(report.completed)
        self.assertEqual(ran, ["ok1", "ok2"])
        self.assertEqual(cleaned, ["boom"])
        self.assertEqual(report.results["boom"], {"isolated_error": "ValueError", "consecutive_failures": 1})

        # Fencing error in staged scan must propagate immediately.
        fenced_scheduler = TickScheduler(
            (
                TickUnit(
                    "fenced",
                    lambda: None,
                    stage=lambda: StagedOffload(
                        "offload",
                        scan=lambda: (_ for _ in ()).throw(TaskError("supervisor_generation_conflict", "fenced")),
                    ),
                ),
            ),
            budget_seconds=10.0,
            clock=clock,
        )
        with self.assertRaises(TaskError) as caught:
            await fenced_scheduler.advance()
        self.assertEqual(caught.exception.code, "supervisor_generation_conflict")

        # CancelledError must NEVER be swallowed.
        async def cancelled_coro():
            raise asyncio.CancelledError()

        cancel_scheduler = TickScheduler(
            (TickUnit("cancel_unit", cancelled_coro),),
            budget_seconds=10.0,
            clock=clock,
        )
        with self.assertRaises(asyncio.CancelledError):
            await cancel_scheduler.advance()


class StateMaintenanceIsolationAndRecoveryTests(StateFixture, unittest.IsolatedAsyncioTestCase):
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

    async def test_hard_wall_clock_timeout_cancels_hung_worker_and_recovers_next_cycle(self):
        self.assertEqual(STATE_WORKER_HARD_TIMEOUT_SECONDS, STATE_BUDGET_SECONDS + 30)
        self.assertEqual(STATE_WORKER_HARD_TIMEOUT_SECONDS, 210)

        _, app, context, _ = await self.ready()
        sm = app.state_maintenance
        schedule_key = role_schedule_key(context)
        hung = asyncio.Event()
        attempts = [0]

        async def _fake_run(*_args, **_kwargs):
            attempts[0] += 1
            if attempts[0] == 1:
                hung.set()
                await asyncio.Future()
            return {"state": "succeeded", "task_id": "recovered-task"}

        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )

        with patch.object(state_maintenance_mod, "STATE_WORKER_HARD_TIMEOUT_SECONDS", 0.05), \
             patch.object(sm, "run", side_effect=_fake_run):
            with self.assertLogs("companion_v2.role_work.state.maintenance", level="ERROR") as logs:
                sm.advance()
                await hung.wait()
                self.assertIn(context.key, sm.workers)
                self.assertIn(context.key, sm._worker_started_at)
                # Wait until hard timeout cancels the hung worker and the host/reaper clears it.
                await self.until(
                    lambda: (
                        (context.key in sm.workers and sm.workers[context.key].done())
                        or sm.results.get(context.key, {}).get("code") == "state_worker_hard_timeout"
                    )
                )
                sm._reap_completed_workers()
            self.assertEqual(sm.workers, {})
            self.assertEqual(sm._worker_started_at, {})
            self.assertEqual(sm.results[context.key]["state"], "failed")
            self.assertEqual(sm.results[context.key]["code"], "state_worker_hard_timeout")
            self.assertTrue(sm.results[context.key]["retryable"])
            self.assertTrue(any("硬壁钟超时" in r.getMessage() for r in logs.records))
            self.assertTrue(any("状态维护 worker 执行异常" in r.getMessage() and r.exc_info for r in logs.records))

            # Next cycle launches cleanly after 5min retry backoff elapses.
            self.clock.advance(timedelta(seconds=301))
            sm._scan_after = None
            sm.advance()
            await self.until(
                lambda: (
                    attempts[0] >= 2
                    and (
                        (context.key in sm.workers and sm.workers[context.key].done())
                        or sm.results.get(context.key, {}).get("state") == "succeeded"
                    )
                )
            )
            sm._reap_completed_workers()
            self.assertEqual(attempts[0], 2)
            self.assertEqual(sm.results[context.key]["state"], "succeeded")

    async def test_reap_done_workers_handles_cancelled_and_fencing_signals(self):
        _, app, context, _ = await self.ready()
        sm = app.state_maintenance
        schedule_key = role_schedule_key(context)
        far_future = stamp(self.clock.now() + timedelta(hours=3))
        row = self.runtime.read_one(
            "SELECT revision FROM role_state_schedules WHERE context_key = ?", (schedule_key,)
        )
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (far_future, schedule_key),
            )

        # 1. Cancelled periodic worker -> warning + {"state": "cancelled", "retryable": True} + next_at <= now + 2min.
        async def _sleeper():
            await asyncio.sleep(60)

        cancelled_task = asyncio.create_task(_sleeper())
        cancelled_task.cancel()
        await asyncio.gather(cancelled_task, return_exceptions=True)
        sm.workers[context.key] = cancelled_task
        sm._worker_started_at[context.key] = 123.0
        sm.worker_schedules[context.key] = (schedule_key, row["revision"], True)

        with self.assertLogs("companion_v2.role_work.state.maintenance", level="WARNING") as warn_logs:
            sm._reap_completed_workers()
        self.assertEqual(sm.workers, {})
        self.assertEqual(sm._worker_started_at, {})
        self.assertEqual(sm.results[context.key], {"state": "cancelled", "retryable": True})
        self.assertTrue(any("被取消" in r.getMessage() for r in warn_logs.records))

        saved = self.runtime.read_one(
            "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        self.assertEqual(json.loads(saved["result_json"]), {"state": "cancelled", "retryable": True})
        expected_retry = stamp(self.clock.now() + timedelta(minutes=STATE_CANCELLED_RETRY_MINUTES))
        self.assertEqual(saved["next_at"], expected_retry)

        # 2. Supervisor fencing error pops slot and cleans metadata before propagating.
        async def _fenced():
            raise TaskError("supervisor_fenced", "superseded")

        fenced_task = asyncio.create_task(_fenced())
        await asyncio.gather(fenced_task, return_exceptions=True)
        sm.workers[context.key] = fenced_task
        sm._worker_started_at[context.key] = 456.0
        sm.worker_schedules[context.key] = (schedule_key, row["revision"], True)
        with self.assertRaises(TaskError) as caught:
            sm.collect_reaped_workers()
        self.assertEqual(caught.exception.code, "supervisor_fenced")
        self.assertEqual(sm.workers, {})
        self.assertEqual(sm.worker_schedules, {})
        self.assertEqual(sm._worker_started_at, {})

    async def test_stage_state_maintenance_isolates_corrupt_row_and_serves_subsequent_healthy_row(self):
        _, app, context, _ = await self.ready()
        sm = app.state_maintenance
        schedule_key = role_schedule_key(context)
        now = self.clock.now()
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(now), schedule_key),
            )
            # Insert a poisoned row ordered STRICTLY BEFORE the healthy row by next_at.
            connection.execute(
                """INSERT INTO role_state_schedules
                   (context_key, context_json, settings_json, next_at, revision, enabled, result_json)
                   VALUES (?, ?, ?, ?, 1, 1, NULL)""",
                ("000-poison-schedule", "{corrupt-json", "{}", stamp(now - timedelta(minutes=10))),
            )

        sm._scan_after = None
        staged = stage_state_maintenance(sm)
        self.assertIsNotNone(staged)
        with self.assertLogs("companion_v2.host.tick_offload", level="ERROR") as logs:
            launch_spec, _notify_more = staged.scan()
        self.assertIsNotNone(launch_spec, "healthy schedule after poison row must still be claimed")
        self.assertEqual(launch_spec[0].key, context.key)
        self.assertTrue(any("状态维护扫描单行异常已隔离" in r.getMessage() for r in logs.records))
        poison_res = json.loads(
            self.runtime.read_one(
                "SELECT result_json FROM role_state_schedules WHERE context_key = ?",
                ("000-poison-schedule",),
            )["result_json"]
        )
        self.assertEqual(poison_res["code"], "state_scan_row_error")
        staged.cleanup()

    async def test_stale_open_native_turn_ignored_after_15min_and_reaped_by_patrol(self):
        self.assertEqual(NATIVE_TURN_STALE_BUSY_SECONDS, 900)
        _, app, context, _ = await self.ready()
        NativeConversationTurns(self.runtime)
        t0 = self.clock.now()
        with self.runtime.transaction() as conn:
            conn.execute(
                """INSERT INTO conversation_native_turns
                   (turn_id, context_key, context_json, role_instruction, input_observation_id,
                    observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                   VALUES (?, ?, ?, ?, NULL, ?, 'running', ?, NULL, 'private', ?, '')""",
                ("zombie-turn-1", context.key, encode(context), "role", stamp(t0), stamp(t0), encode(context.role_binding)),
            )

        # At 14m59s, still considered foreground busy.
        self.assertTrue(foreground_busy(self.runtime, context, at=t0 + timedelta(seconds=899), role_wide=True))
        # At 15m01s, zombie open turn no longer blocks foreground_busy.
        self.assertFalse(foreground_busy(self.runtime, context, at=t0 + timedelta(seconds=901), role_wide=True))

        # Reaping via patrol marks the zombie row as failed with warning log.
        self.clock.advance(timedelta(seconds=905))
        app.state_maintenance._patrol_checked_at = None
        begin_inflight_turn(self.runtime, context.key, "zombie-turn-1", role_owner=context)
        with self.assertLogs("companion_v2.conversation.native_turns", level="WARNING") as logs:
            app.state_maintenance.patrol()
        self.assertTrue(any("已回收超期未闭合原生对话回合" in r.getMessage() for r in logs.records))
        row = self.runtime.read_one(
            "SELECT generation_state FROM conversation_native_turns WHERE turn_id = ?",
            ("zombie-turn-1",),
        )
        self.assertEqual(row["generation_state"], "failed")
        # Subsequent reap is idempotent (0 rows).
        self.assertEqual(reap_stale_open_turns(self.runtime, at=self.clock.now()), 0)

    async def test_restart_recovers_persisted_schedule_from_group_activity_without_private_chat(self):
        _, app, context, _ = await self.ready()
        app.role_state.write(
            context,
            data=state_data(mood="平静", energy=55),
            expected_revision=0,
            operation_key="seed-before-restart",
        )
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(mood="开心", energy=60)))
        )
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", (stamp(self.clock.now()),))
        await app.close()

        # Reopen after restart -> bindings is empty; cold advance waits as contracted.
        reopened = self.host()
        other = reopened.application
        await self.start(reopened, task_generation=1, model_generation=1)
        other.state_maintenance.advance()
        self.assertEqual(other.state_maintenance.bindings, {})
        waiting = json.loads(
            self.runtime.read_one("SELECT result_json FROM role_state_schedules", ())["result_json"]
        )
        self.assertEqual(waiting["code"], "state_role_context_unavailable")

        # Now a GROUP chat turn arrives for the exact same role (no private chat yet!).
        group_scope = ScopeRef(
            INSTALLATION,
            context.scope.platform,
            ScopeKind.GROUP,
            "group-999",
            context.scope.bot_id,
            context.scope.account_id,
            "conv-group-999",
            "sess-group-999",
        )
        group_ctx = TaskContext(
            context.actor,
            RoleBinding(group_scope, context.role_binding.role, 1),
            AudienceRef(group_scope, (context.actor.subject,)),
        )
        guard_calls = []

        async def _verify_role(scope, binding, instruction=None):
            guard_calls.append(scope.kind)
            if scope.kind is ScopeKind.PRIVATE:
                raise TaskError("host_native_session_unavailable", "private session not yet initialized")
            return instruction

        recovered = other.state_maintenance.bind_from_role_activity(
            group_ctx, "原角色人格提示", guard=_verify_role
        )
        self.assertTrue(recovered)
        # Group context must NEVER enter bindings; only the authorized PRIVATE anchor is restored.
        self.assertIn(context.key, other.state_maintenance.bindings)
        self.assertFalse(
            any(b[0].scope.kind is ScopeKind.GROUP for b in other.state_maintenance.bindings.values())
        )
        # Preflight waiting status was cleared immediately.
        self.assertIsNone(
            self.runtime.read_one("SELECT result_json FROM role_state_schedules", ())["result_json"]
        )

        # Maintenance now runs and updates state without waiting for a private message!
        other.state_maintenance._scan_after = None
        other.state_maintenance.advance()
        await self.until(lambda: (other.role_state.records.get(context, "current") or {}).get("revision") == 2)
        self.assertEqual(other.role_state.read(context)["values"]["energy"], 60)
        self.assertIn(ScopeKind.GROUP, guard_calls)

    async def test_foreground_active_defers_commit_without_wasting_tokens_or_logging_error(self):
        _, app, context, _ = await self.ready()
        NativeConversationTurns(self.runtime)
        turn_id = "fg-turn-active-1"

        async def respond(_envelope):
            # Foreground reply becomes active while LLM is generating state.
            begin_inflight_turn(self.runtime, context.key, turn_id, role_owner=context)
            return answered(encode(state_data(busy="忙碌", energy=77)))

        self.model_behavior = respond
        with self.assertLogs("companion_v2", level="INFO") as logs:
            result = await app.state_maintenance.run(context, "原角色人格提示", "fg-defer-1")

        # Must NOT log ERROR, must NOT mutate state while foreground is busy, and must stash draft.
        self.assertFalse(any(r.levelname == "ERROR" for r in logs.records), [r.getMessage() for r in logs.records])
        self.assertEqual(result["state"], "deferred")
        self.assertEqual(result["code"], "state_foreground_active")
        self.assertIsNone(app.role_state.records.get(context, "current"))
        self.assertEqual(len(self.called), 1)
        self.assertIn(role_schedule_key(context), app.state_maintenance._deferred_commits)

        # Still busy -> flush does not commit yet.
        self.assertEqual(app.state_maintenance.flush_deferred_commits(), 0)
        self.assertIsNone(app.role_state.records.get(context, "current"))

        # Foreground finishes -> advance/flush commits stashed draft with ZERO second LLM call!
        from companion_v2.conversation.native_turns import end_inflight_turn

        end_inflight_turn(self.runtime, context.key, turn_id, role_owner=context)
        committed = app.state_maintenance.flush_deferred_commits()
        self.assertEqual(committed, 1)
        self.assertEqual(len(self.called), 1, "must reuse stashed LLM result without a second model call")
        self.assertEqual(app.role_state.read(context)["revision"], 1)
        self.assertEqual(app.role_state.read(context)["values"]["busy"], "忙碌")
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 77)
        self.assertEqual(app.state_maintenance._deferred_commits, {})

    async def test_foreground_active_deferred_draft_discards_safely_on_revision_cas_conflict(self):
        _, app, context, _ = await self.ready()
        NativeConversationTurns(self.runtime)
        turn_id = "fg-turn-cas-1"

        async def respond(_envelope):
            begin_inflight_turn(self.runtime, context.key, turn_id, role_owner=context)
            return answered(encode(state_data(busy="旧草稿", energy=33)))

        self.model_behavior = respond
        result = await app.state_maintenance.run(context, "原角色人格提示", "fg-defer-cas")
        self.assertEqual(result["state"], "deferred")

        # External write advances revision to 1 while draft is waiting.
        app.role_state.write(
            context,
            data=state_data(busy="更新后的状态", energy=88),
            expected_revision=0,
            operation_key="newer-write",
        )
        from companion_v2.conversation.native_turns import end_inflight_turn

        end_inflight_turn(self.runtime, context.key, turn_id, role_owner=context)
        # CAS rejects stale draft instead of overwriting newer state.
        self.assertEqual(app.state_maintenance.flush_deferred_commits(), 0)
        self.assertEqual(app.state_maintenance._deferred_commits, {})
        self.assertEqual(app.role_state.read(context)["revision"], 1)
        self.assertEqual(app.role_state.read(context)["values"]["busy"], "更新后的状态")
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 88)


if __name__ == "__main__":
    unittest.main()
