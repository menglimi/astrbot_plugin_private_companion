"""Regression tests for state-board maintenance, offload retry parity, failure metadata, and cycle prompt pruning."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import sqlite3
import unittest
from unittest.mock import patch

from companion_v2.agenda import planning_observation
from companion_v2.execution.models import encode, stamp
from companion_v2.host.tick_offload import advance_state_maintenance_async, stage_state_maintenance
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import Amount, ProviderResponse
from companion_v2.model_gateway.response_diagnostics import ResponseDiagnostics
from companion_v2.model_gateway.task_failure_summary import read_task_failure_summary
from companion_v2.role_work.state import cycle
from companion_v2.role_work.state.cycle_prompts import (
    MAINTENANCE as CYCLE_MAINTENANCE,
    PHASE_HINTS,
    maintenance_instruction as cycle_maintenance_instruction,
)
from companion_v2.role_work.state.maintenance import _maintenance_settings, _schedule_at
from companion_v2.role_work.state.ownership import role_schedule_key
from companion_v2.system_prompts.background_rules import STATE_CYCLE_GUIDANCE
from tests.test_management_access import NOW
from tests.test_role_cycle import assertion
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class CyclePromptPruningTests(unittest.TestCase):
    def test_maintenance_instruction_injects_only_identified_phase(self):
        disabled = cycle_maintenance_instruction({"applicability": "applicable", "phase": "luteal"}, enabled=False)
        self.assertEqual(disabled, "cycle 使用 null，conditions 不添加 cycle 项。")

        luteal = cycle_maintenance_instruction({"applicability": "applicable", "phase": "luteal"}, enabled=True)
        self.assertIn(STATE_CYCLE_GUIDANCE, luteal)
        self.assertIn(CYCLE_MAINTENANCE, luteal)
        self.assertIn(PHASE_HINTS["luteal"], luteal)
        for other_phase, text in PHASE_HINTS.items():
            if other_phase != "luteal":
                self.assertNotIn(text, luteal)

        not_applicable = cycle_maintenance_instruction({"applicability": "not_applicable"}, enabled=True)
        self.assertNotIn(STATE_CYCLE_GUIDANCE, not_applicable)
        self.assertIn(CYCLE_MAINTENANCE, not_applicable)
        for text in PHASE_HINTS.values():
            self.assertNotIn(text, not_applicable)

        timeline = {"applicability": "applicable", "phase": "luteal"}
        self.assertEqual(cycle_maintenance_instruction(timeline, enabled=True, guidance=""), CYCLE_MAINTENANCE)
        customized = cycle_maintenance_instruction(timeline, enabled=True, guidance="写下现在的感受")
        self.assertEqual(customized, CYCLE_MAINTENANCE + "\n写下现在的感受")

        unknown = cycle_maintenance_instruction({"applicability": "unknown"}, enabled=True)
        self.assertIn("当前阶段未知，不自行补日期。", unknown)
        for text in PHASE_HINTS.values():
            self.assertNotIn(text, unknown)

    def test_maintenance_settings_strips_six_phase_preference_duplicates(self):
        full = dict(cycle.DEFAULTS, cycle_enabled=True, cycle_expression_prompt="保持自然", enabled=True)
        pruned = _maintenance_settings(full)
        self.assertEqual(pruned["cycle_expression_prompt"], "保持自然")
        self.assertTrue(pruned["cycle_enabled"])
        for phase in cycle.PHASES:
            for suffix in ("energy", "mood", "prompt"):
                self.assertNotIn(f"cycle_{phase}_{suffix}", pruned)

        disabled = _maintenance_settings(dict(full, cycle_enabled=False))
        self.assertFalse(disabled["cycle_enabled"])
        self.assertEqual([k for k in disabled if k.startswith("cycle_")], ["cycle_enabled"])


class ScheduleProjectionTests(unittest.TestCase):
    def test_current_and_upcoming_plans_use_local_time_and_exclude_tentative_commitments(self):
        at = datetime(2026, 12, 4, 2, 24, tzinfo=timezone.utc)
        def event(title, start, end, *, kind="role_plan", state="accepted"):
            return {"title": title, "kind": kind, "state": state,
                    "start": f"2026-12-04T{start}:00+00:00", "end": f"2026-12-04T{end}:00+00:00"}
        calendar = {"items": [
            event("上一节课", "00:00", "02:00"),
            event("当前课程", "02:00", "03:40"),
            event("待定约会", "02:30", "03:00", kind="commitment", state="proposed"),
            event("午饭", "03:40", "06:00"),
        ]}
        projection = _schedule_at(calendar, at, "Asia/Shanghai")
        self.assertEqual(projection["now_local"], "2026-12-04T10:24+08:00")
        self.assertEqual([event["title"] for event in projection["current"]], ["当前课程"])
        self.assertEqual([event["title"] for event in projection["next"]], ["午饭"])
        self.assertEqual(projection["next"][0]["start"], "2026-12-04T11:40+08:00")
        transition = _schedule_at(calendar, at.replace(hour=3, minute=40), "Asia/Shanghai")
        self.assertEqual([event["title"] for event in transition["current"]], ["午饭"])


class StateBoardAndOffloadTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def _ready_state(self, *, automatic=True, **changes):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True, **changes)
        app.state_maintenance.bind(context, "原角色人格提示")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ?",
                ((NOW + timedelta(days=1)).isoformat(),),
            )
        if automatic:
            await self.start(host)
        else:
            with patch.object(app, "_drive", return_value=None):
                await self.start(host)
        return host, app, context, manager

    async def test_corrupt_schedule_context_does_not_abort_the_rest_of_the_scan(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        maintenance = app.state_maintenance
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO role_state_schedules
                   (context_key, context_json, settings_json, next_at, revision, enabled, result_json)
                   SELECT ?, ?, settings_json, ?, revision, enabled, NULL
                   FROM role_state_schedules WHERE context_key = ?""",
                ("broken-context", "{broken", stamp(NOW - timedelta(days=1)), schedule_key),
            )
        with patch.object(maintenance, "_current_role_binding", wraps=maintenance._current_role_binding) as binding:
            for offloaded in (False, True):
                with self.subTest(offloaded=offloaded):
                    maintenance._preflight_checks.pop("broken-context", None)
                    if offloaded:
                        await advance_state_maintenance_async(maintenance)
                    else:
                        maintenance.advance()
                    self.assertTrue(any(call.args[0].key == context.key for call in binding.call_args_list))
                    binding.reset_mock()
                    row = self.runtime.read_one(
                        "SELECT result_json FROM role_state_schedules WHERE context_key = ?", ("broken-context",),
                    )
                    self.assertEqual(json.loads(row["result_json"])["code"], "state_schedule_context_invalid")

    async def test_state_worker_deadline_cancels_and_records_a_retry(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        maintenance = app.state_maintenance
        row = self.runtime.read_one(
            "SELECT * FROM role_state_schedules WHERE context_key = ?", (role_schedule_key(context),),
        )
        stopped = asyncio.Event()

        async def stalled(*_args, **_kwargs):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with (patch.object(maintenance, "run", new=stalled),
              patch("companion_v2.role_work.state.maintenance.STATE_WORKER_TIMEOUT_SECONDS", 0.02)):
            maintenance._launch_cycle(context, "原角色人格提示", row, (row["next_at"], None), None)
            await asyncio.wait_for(stopped.wait(), timeout=2)
            await asyncio.gather(maintenance.workers[context.key], return_exceptions=True)
        with self.assertLogs("companion_v2.role_work.state.maintenance", "ERROR"):
            updates = maintenance.collect_reaped_workers()
        self.assertFalse(maintenance.workers)
        self.assertEqual(maintenance.results[context.key]["code"], "state_worker_timeout")
        self.assertTrue(updates[0][2])

    async def test_early_periodic_round_preserves_review_and_near_round_coalesces(self):
        _, app, context, manager = await self._ready_state(automatic=False, maintenance_minutes=59)
        service = app.state_maintenance
        appointment = service.review_command(context, action="set", after_minutes=120)["payload"]
        due_at = appointment["due_at"]
        self.assertEqual(manager.status(self.core).unwrap()["maintenance"]["review_due_at"], due_at)
        with self.runtime.transaction() as connection:
            connection.execute("UPDATE role_state_schedules SET next_at = ?", (stamp(NOW + timedelta(hours=1)),))
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data())))

        self.clock.advance(timedelta(hours=1))
        await advance_state_maintenance_async(service)
        self.assertEqual((await service.workers[context.key])["state"], "succeeded")
        first = json.loads(next(m.payload for m in self.called[-1].original.context.materials
                                if m.purpose == "maintenance_basis"))
        self.assertEqual(first["review_due_at"], due_at)
        self.assertFalse(first["review_due"])
        self.assertEqual(service.review_status(context)["due_at"], due_at)

        self.clock.advance(timedelta(minutes=59))
        await advance_state_maintenance_async(service)
        self.assertEqual(service.workers, {})
        self.clock.advance(timedelta(minutes=1))
        await advance_state_maintenance_async(service)
        self.assertEqual((await service.workers[context.key])["state"], "succeeded")
        self.assertEqual(len(self.called), 2)
        self.assertIsNone(service.review_status(context)["due_at"])
        self.assertEqual(service._read_scheduled_cycle(context)["next_at"],
                         stamp(self.clock.now() + timedelta(minutes=59)))

    async def test_overdue_review_runs_after_restart_once_without_new_input(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        service = app.state_maintenance
        original_next_at = service._read_scheduled_cycle(context)["next_at"]
        due_at = service.review_command(context, action="set", after_minutes=10)["payload"]["due_at"]
        await app.close()
        self.clock.advance(timedelta(hours=2))
        restarted = self.host()
        other = restarted.application.state_maintenance
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data())))
        self.assertEqual(other.review_status(context)["due_at"], due_at)
        await self.start(restarted, task_generation=1, model_generation=1)
        self.assertEqual(other.bindings, {})
        other.bind(context, "原角色人格提示")
        restarted.application.notify()
        await self.until(lambda: other.review_status(context)["due_at"] is None)
        self.assertEqual(len(self.called), 1)
        self.assertEqual(other._read_scheduled_cycle(context)["next_at"], original_next_at)
        self.assertEqual(self.sent, [])

    async def test_due_review_waits_for_foreground_and_sleep_then_bypasses_idle_skip(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        service = app.state_maintenance
        original_next_at = service._read_scheduled_cycle(context)["next_at"]
        pending = service.review_command(context, action="set", after_minutes=10)["payload"]
        self.clock.advance(timedelta(minutes=10))
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data())))
        with patch.object(service, "foreground_busy", return_value=True):
            service.advance()
            self.assertEqual(service.workers, {})
        with patch.object(service, "_sleep_wake_at", return_value=self.clock.now() + timedelta(hours=1)):
            service.advance()
            self.assertEqual(service.workers, {})
        self.assertEqual(service.review_status(context)["due_at"], pending["due_at"])
        with patch.object(service, "_idle_skip_reason", return_value="idle_no_change") as idle:
            service.advance()
            self.assertEqual((await service.workers[context.key])["state"], "succeeded")
            idle.assert_not_called()
        self.assertEqual(service._read_scheduled_cycle(context)["next_at"], original_next_at)
        self.assertIsNone(service.review_status(context)["due_at"])

    async def test_aborted_claim_rolls_back_and_old_round_preserves_dialogue_reschedule(self):
        _, app, context, _ = await self._ready_state(automatic=False)
        service = app.state_maintenance
        service.review_command(context, action="set", after_minutes=10)
        self.clock.advance(timedelta(minutes=10))
        before = service.review_status(context)
        plan = stage_state_maintenance(service)
        launch, _ = plan.scan()
        self.assertIsNotNone(launch)
        self.assertIsNotNone(service.review_status(context)["retry_at"])
        plan.cleanup()
        self.assertEqual(service.review_status(context), before)

        entered, release = asyncio.Event(), asyncio.Event()

        async def respond(_):
            entered.set()
            await release.wait()
            return answered(encode(dict(state_data(), review_after_minutes=30)))

        self.model_behavior = respond
        await advance_state_maintenance_async(service)
        worker = service.workers[context.key]
        try:
            await asyncio.wait_for(entered.wait(), 10)
            rescheduled = service.review_command(context, action="set", after_minutes=60)["payload"]
        finally:
            release.set()
        self.assertEqual((await worker)["state"], "succeeded")
        self.assertEqual(service.review_status(context)["due_at"], rescheduled["due_at"])
        self.model_behavior = lambda env: asyncio.sleep(0,
            result=answered(encode(dict(state_data(), review_after_minutes=30))))
        self.assertEqual((await service.run(context, "原角色人格提示", "reschedule-from-model"))["state"], "succeeded")
        self.assertEqual(service.review_status(context)["due_at"], stamp(self.clock.now() + timedelta(minutes=30)))

    async def test_cycle_maintenance_prompt_sends_single_phase_and_no_duplicate_six_phase_settings(self):
        _, app, context, _ = await self._ready_state(
            cycle_enabled=True,
            cycle_mode="six_phase",
            cycle_initialization="first_day",
            cycle_expression_prompt="保持安静陪伴",
        )
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(cycle=assertion()))))
        first = await app.state_maintenance.run(context, "原角色人格提示", "init-cycle")
        self.assertEqual(first["state"], "succeeded", first)

        # Advance into follicular phase (day 7 of 28) and run maintenance again.
        self.clock.advance(timedelta(days=6))
        second = await app.state_maintenance.run(context, "原角色人格提示", "follicular-cycle")
        self.assertEqual(second["state"], "succeeded", second)

        envelope = self.called[-1].original
        for hint in PHASE_HINTS.values():
            self.assertNotIn(hint, envelope.instruction)
            self.assertNotIn(hint, envelope.user_instruction)

        basis = json.loads(next(m.payload for m in envelope.context.materials if m.purpose == "maintenance_basis"))
        self.assertEqual(basis["cycle_timeline"]["phase"], "follicular")
        self.assertEqual(basis["cycle_phase_hint"], PHASE_HINTS["follicular"])
        self.assertIn("phase_expression", basis["cycle_timeline"])
        self.assertNotIn("phase_expression", basis["previous_simulation"]["cycle_timeline"])
        self.assertEqual(basis["settings"]["cycle_expression_prompt"], "保持安静陪伴")
        for phase in cycle.PHASES:
            for suffix in ("energy", "mood", "prompt"):
                self.assertNotIn(f"cycle_{phase}_{suffix}", basis["settings"])

        for index, guidance in enumerate(("沿用角色当下的实际感受。", "")):
            with patch.object(app.state_maintenance.system_prompts, "overrides",
                              return_value={"state_cycle": guidance}):
                result = await app.state_maintenance.run(context, "原角色人格提示", f"cycle-override-{index}")
            self.assertEqual(result["state"], "succeeded", result)
            envelope = self.called[-1].original
            basis = json.loads(next(m.payload for m in envelope.context.materials if m.purpose == "maintenance_basis"))
            self.assertEqual(basis["cycle_timeline"]["phase"], "follicular")
            self.assertIsNone(basis["cycle_phase_hint"])
            self.assertFalse(basis["cycle_unknown_phase"])
            if guidance:
                self.assertIn(guidance, envelope.instruction + "\n" + envelope.user_instruction)

    async def test_offloaded_state_maintenance_reaps_failure_with_5min_retry_backoff(self):
        _, app, context, _ = await self._ready_state()
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=30)), schedule_key),
            )
        row_before = self.runtime.read_one(
            "SELECT revision FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )

        async def fail_run(*_args, **_kwargs):
            return {
                "task_id": "state-task-synthetic",
                "state": "failed",
                "reason": "worker_error",
                "code": "provider_request_failed",
                "http_status": 429,
                "provider": "provider-a/primary",
                "fallback_attempted": False,
            }

        worker = asyncio.create_task(fail_run())
        await worker
        app.state_maintenance.workers[context.key] = worker
        app.state_maintenance.worker_schedules[context.key] = (schedule_key, row_before["revision"])

        await advance_state_maintenance_async(app.state_maintenance)

        row = self.runtime.read_one(
            "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        self.assertIsNotNone(row)
        saved = json.loads(row["result_json"])
        self.assertEqual(saved["state"], "failed")
        self.assertTrue(saved["retryable"])
        self.assertEqual(saved["code"], "provider_request_failed")
        self.assertEqual(saved["http_status"], 429)
        self.assertEqual(saved["provider"], "provider-a/primary")
        self.assertFalse(saved["fallback_attempted"])
        expected_retry = self.clock.now() + timedelta(minutes=5)
        actual_next = datetime.fromisoformat(row["next_at"])
        self.assertEqual(actual_next, expected_retry)

    async def test_stale_failed_worker_reap_preserves_newer_manual_queued_maintain(self):
        _, app, context, manager = await self._ready_state()
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=30)), schedule_key),
            )
        row_before = self.runtime.read_one(
            "SELECT revision FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )

        async def fail_run(*_args, **_kwargs):
            return {
                "task_id": "state-task-stale",
                "state": "failed",
                "reason": "worker_error",
                "code": "provider_request_failed",
                "http_status": 503,
                "provider": "provider-a/primary",
                "fallback_attempted": True,
            }

        worker = asyncio.create_task(fail_run())
        await worker
        app.state_maintenance.workers[context.key] = worker
        app.state_maintenance.worker_schedules[context.key] = (schedule_key, row_before["revision"])

        # While the old worker is finishing, operator triggers manual "立即更新".
        status = manager.status(self.core).unwrap()["state"]
        cmd = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-while-worker-failing",
                "expected_revision": status["revision"],
                "view_token": status["maintain_token"],
            },
        )
        self.assertTrue(cmd.is_success, cmd.failure)
        queued_row = self.runtime.read_one(
            "SELECT next_at, revision, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        self.assertEqual(queued_row["revision"], row_before["revision"] + 1)

        # Reaping the stale worker must NOT overwrite state="queued" or push next_at to +5 min.
        reaped = app.state_maintenance.collect_reaped_workers()
        app.state_maintenance.persist_reaped_workers(reaped)

        after = self.runtime.read_one(
            "SELECT next_at, revision, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        self.assertEqual(after["revision"], queued_row["revision"])
        self.assertEqual(after["next_at"], queued_row["next_at"])
        self.assertEqual(json.loads(after["result_json"])["state"], "queued")

    async def test_offload_stage_cleanup_and_external_ownership_preserve_reaped_updates_for_retry(self):
        _, app, context, _ = await self._ready_state()
        schedule_key = role_schedule_key(context)
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now() + timedelta(minutes=30)), schedule_key),
            )
        row_before = self.runtime.read_one(
            "SELECT revision FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )

        async def fail_run(*_args, **_kwargs):
            return {
                "task_id": "state-task-retry",
                "state": "failed",
                "reason": "worker_error",
                "code": "provider_request_failed",
                "http_status": 429,
                "provider": "provider-a/primary",
                "fallback_attempted": False,
            }

        worker = asyncio.create_task(fail_run())
        await worker
        app.state_maintenance.workers[context.key] = worker
        app.state_maintenance.worker_schedules[context.key] = (schedule_key, row_before["revision"])

        # 1) Simulate batch abort / transient SQLite lock: stage pops worker, then cleanup rolls back updates.
        plan = stage_state_maintenance(app.state_maintenance)
        self.assertIsNotNone(plan)
        self.assertIsNotNone(plan.cleanup)
        self.assertEqual(app.state_maintenance.workers, {})
        with patch.object(
            app.state_maintenance, "persist_reaped_workers", side_effect=sqlite3.OperationalError("database is locked")
        ):
            with self.assertRaises(sqlite3.OperationalError):
                plan.scan()
        plan.cleanup()

        # 2) Simulate external_ownership active causing early exit in scan(); apply() requeues updates.
        class _ActiveExternalOwner:
            def active(self, _domain):
                return "external-owner"

        with patch("companion_v2.external_ownership.registry_for", return_value=_ActiveExternalOwner()):
            plan2 = stage_state_maintenance(app.state_maintenance)
            scanned = plan2.scan()
            plan2.apply(scanned)
        row_mid = self.runtime.read_one(
            "SELECT result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        self.assertIsNone(row_mid["result_json"])

        # 3) Once lock & external ownership clear, the queued reaped failure and +5 min backoff persist intact.
        await advance_state_maintenance_async(app.state_maintenance)
        row_final = self.runtime.read_one(
            "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ?",
            (schedule_key,),
        )
        saved = json.loads(row_final["result_json"])
        self.assertEqual(saved["state"], "failed")
        self.assertTrue(saved["retryable"])
        self.assertEqual(saved["http_status"], 429)
        self.assertEqual(datetime.fromisoformat(row_final["next_at"]), self.clock.now() + timedelta(minutes=5))

    async def test_maintain_command_survives_unrelated_policy_revision_churn_and_marks_queued(self):
        _, app, context, manager = await self._ready_state()
        status_before = manager.status(self.core).unwrap()
        state = status_before["state"]
        self.assertIn("maintain_token", state)

        # Simulate unrelated policy_revision churn (e.g. another subject's tier updated).
        from companion_v2.identity_policy.models import AuthorizationTier
        self.policy.set_tier(
            self.standard.subject,
            AuthorizationTier.IMPORTANT,
            expected_revision=self.policy.revision,
            observed_at=self.clock.now(),
        )
        fresh_status = manager.status(self.core).unwrap()
        self.assertNotEqual(fresh_status["state"]["view_token"], state["view_token"])
        self.assertEqual(fresh_status["state"]["maintain_token"], state["maintain_token"])

        result = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-after-policy-bump",
                "expected_revision": state["revision"],
                "view_token": state["maintain_token"],
            },
        )
        self.assertTrue(result.is_success, result.failure)
        self.assertEqual(result.unwrap()["state"], "scheduled")

        row = self.runtime.read_one(
            "SELECT next_at, result_json FROM role_state_schedules WHERE context_key = ?",
            (role_schedule_key(context),),
        )
        saved = json.loads(row["result_json"])
        self.assertEqual(saved["state"], "queued")
        self.assertEqual(saved["operation_id"], result.unwrap()["operation_id"])
        self.assertLessEqual(datetime.fromisoformat(row["next_at"]), self.clock.now())

        # Foreign operator must still be rejected with state_view_stale.
        other = self.person("other-admin", AuthorizationTier.CORE)
        denied = manager.command(
            other,
            {
                "action": "maintain",
                "operation_key": "foreign-maintain",
                "expected_revision": state["revision"],
                "view_token": state["maintain_token"],
            },
        )
        self.assertIsNotNone(denied.failure)
        self.assertEqual(denied.failure.code, "state_view_stale")

    async def test_provider_failure_metadata_propagates_to_state_and_planning_results(self):
        _, app, context, _ = await self._ready_state()
        diagnostics = ResponseDiagnostics(
            failure=ModelFailure.TRANSPORT,
            error_type="ClientError",
            status_code=429,
            completion_present=False,
        )
        self.model_behavior = lambda env: asyncio.sleep(
            0,
            result=ProviderResponse(
                "unknown",
                failure=ModelFailure.TRANSPORT,
                diagnostics=diagnostics,
            ),
        )
        outcome = await app.state_maintenance.run(context, "原角色人格提示", "fail-429")
        self.assertEqual(outcome["state"], "failed")
        self.assertEqual(outcome["code"], "provider_request_failed")
        self.assertEqual(outcome["http_status"], 429)
        self.assertIn("provider", outcome)
        self.assertIs(outcome["fallback_attempted"], False)

        summary = read_task_failure_summary(self.runtime, outcome["task_id"])
        self.assertEqual(summary["code"], "provider_request_failed")
        self.assertEqual(summary["http_status"], 429)
        self.assertIs(summary["fallback_attempted"], False)

        # Verify planning_observation.task_result propagates the same safe fields.
        report = planning_observation.task_result(app.calendar_planning, context, outcome["task_id"])
        self.assertIsNotNone(report)
        self.assertEqual(report["code"], "provider_request_failed")
        self.assertEqual(report["http_status"], 429)
        self.assertEqual(report["provider"], outcome["provider"])
        self.assertIs(report["fallback_attempted"], False)


if __name__ == "__main__":
    unittest.main()
