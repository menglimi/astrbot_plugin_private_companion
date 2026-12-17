"""Tests for #1385 (audit-safe abandonment of stuck unknown journal triggers) and #1305 (adaptive timeouts)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.persona_workshop_api import (
    DRAFT_TEXT_TIMEOUT_SECONDS,
    PREFIX as PERSONA_PREFIX,
    PersonaWorkshopWebAPI,
    WORKSHOP_MAX_TIMEOUT_SECONDS,
    WORKSHOP_MIN_TIMEOUT_SECONDS,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import TaskContext, TaskError
from companion_v2.foundation.refs import AudienceRef, OperationRef, RoleOwnerRef, VersionRef
from companion_v2.model_gateway.models import ProviderResponse
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.journal import (
    JournalContext,
    JournalDraft,
    JournalKey,
    JournalKind,
    JournalOrigin,
)
from companion_v2.role_work.journal.writing import (
    DIARY_KIND,
    JOURNAL_BUDGET_SECONDS,
    JOURNAL_MARGIN_SECONDS,
    JOURNAL_MAX_BUDGET_SECONDS,
    writing_profiles,
)
from tests import test_relationship_management_host as support
from tests.native_adapter_support import completion
from tests.test_host_application import HostFixture
from tests.test_management_access import ROLE, SCOPE
from tests.test_persona_workshop_api import PersonaWorkshopFixture
from tests.test_role_journal_triggers import JournalTriggerFixture
from tests.test_role_journal_writing import body as journal_body
from tests.test_role_life_api import LifeAPITests
from tests.test_role_tool_loop import answered


def _all_model_calls(runtime) -> list[dict]:
    rows = runtime.read_all("SELECT * FROM model_calls ORDER BY call_id", ())
    return [dict(row) for row in rows]


class UnknownJournalTriggerAbandonTests(JournalTriggerFixture, unittest.IsolatedAsyncioTestCase):
    async def test_abandon_unknown_diary_preserves_model_calls_and_unlocks_new_generation(self):
        await self.setup_triggers()
        self.activities(2)

        async def unknown_model(_envelope):
            return ProviderResponse("unknown")

        self.model_behavior = unknown_model
        first = (await self.daily()).unwrap()
        self.assertEqual(first.state, "unknown", first)
        self.assertFalse(first.retryable)
        self.assertTrue(first.abandonable)

        # Snapshot entire model_calls ledger before any unlock action.
        calls_before = _all_model_calls(self.runtime)
        self.assertEqual(len(calls_before), 1)
        self.assertEqual(calls_before[0]["state"], "unknown")
        self.assertTrue(calls_before[0]["finished_at"])

        # 1. Plain automatic daily() MUST NOT silently retry.
        auto_again = (await self.daily()).unwrap()
        self.assertEqual((auto_again.operation_id, auto_again.state, auto_again.replayed),
                         (first.operation_id, "unknown", True))
        self.assertEqual(len(self.called), 1)

        # 2. Explicit retry BEFORE explicit abandon is still blocked.
        premature = await self.daily(retry_of=first.operation_id, retry_id="too-early")
        self.assertFalse(premature.is_success)
        self.assertEqual(premature.failure.code, "journal_trigger_unresolved")

        # 3. Guard: if a child task is still running, abandonment is rejected.
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE execution_tasks SET state = 'running' WHERE task_id = ?",
                (first.writing_task_id,),
            )
        with self.assertRaises(TaskError) as running_err:
            self.app.journal_triggers.abandon_unknown(
                self.task_context, self.target(), first.operation_id, operator_id="admin",
            )
        self.assertEqual(running_err.exception.code, "journal_trigger_running")
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE execution_tasks SET state = 'uncertain' WHERE task_id = ?",
                (first.writing_task_id,),
            )

        # 4. Guard: if the original model_call is still dispatched before deadline, reject.
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE model_calls SET state = 'dispatched', finished_at = NULL WHERE call_id = ?",
                (calls_before[0]["call_id"],),
            )
        with self.assertRaises(TaskError) as inflight_err:
            self.app.journal_triggers.abandon_unknown(
                self.task_context, self.target(), first.operation_id, operator_id="admin",
            )
        self.assertEqual(inflight_err.exception.code, "journal_trigger_call_in_flight")
        # Restore exact original model_calls row.
        with self.runtime.transaction() as conn:
            conn.execute(
                "UPDATE model_calls SET state = ?, finished_at = ? WHERE call_id = ?",
                (calls_before[0]["state"], calls_before[0]["finished_at"], calls_before[0]["call_id"]),
            )

        # 5. Valid explicit abandonment transitions to audit-terminal abandoned_unknown.
        abandoned = self.app.journal_triggers.abandon_unknown(
            self.task_context, self.target(), first.operation_id, operator_id="admin",
        )
        self.assertEqual(abandoned["operation_id"], first.operation_id)
        self.assertEqual(abandoned["state"], "abandoned_unknown")
        self.assertTrue(abandoned["retryable"])
        self.assertFalse(abandoned["already_abandoned"])
        self.assertEqual(abandoned["preserved_model_calls"], [calls_before[0]["call_id"]])

        # Idempotent re-abandon returns same result cleanly.
        re_abandoned = self.app.journal_triggers.abandon_unknown(
            self.task_context, self.target(), first.operation_id, operator_id="admin",
        )
        self.assertEqual(re_abandoned["state"], "abandoned_unknown")
        self.assertTrue(re_abandoned["already_abandoned"])

        # Original model_calls billing ledger MUST be 100% untouched.
        self.assertEqual(_all_model_calls(self.runtime), calls_before)

        # 6. Automatic daily() MUST STILL NOT silently auto-retry after abandonment!
        self.model_behavior = self.prose
        auto_after = (await self.daily()).unwrap()
        self.assertEqual((auto_after.operation_id, auto_after.state, auto_after.replayed),
                         (first.operation_id, "abandoned_unknown", True))
        self.assertEqual(len(self.called), 1)

        # 7. Explicit retry after abandonment unlocks one fresh generation and succeeds!
        retried = (await self.daily(retry_of=first.operation_id, retry_id="manual-after-abandon")).unwrap()
        self.assertNotEqual(retried.operation_id, first.operation_id)
        self.assertEqual(retried.state, "written", retried)
        saved = self.app.role_journal.get(self.target().key)
        self.assertIsNotNone(saved)
        self.assertEqual(saved.draft.body, "只记下一点今天的感受。")

        # Original model_calls row is still bit-for-bit identical alongside the new call.
        calls_after = _all_model_calls(self.runtime)
        self.assertEqual(len(calls_after), 2)
        original_after = next(row for row in calls_after if row["call_id"] == calls_before[0]["call_id"])
        self.assertEqual(original_after, calls_before[0])

    async def test_abandon_unknown_rejects_when_target_date_already_has_written_body(self):
        await self.setup_triggers()
        self.activities(1)

        async def unknown_model(_envelope):
            return ProviderResponse("unknown")

        self.model_behavior = unknown_model
        stuck = (await self.daily()).unwrap()
        self.assertEqual(stuck.state, "unknown")

        # Persist an active journal entry for that date manually.
        target = self.target()
        draft = JournalDraft(target, body="当天已落盘正文。", origin=JournalOrigin.MANUAL)
        self.app.role_journal.save(draft, expected_revision=0, operation_id="manual-save-body")

        with self.assertRaises(TaskError) as err:
            self.app.journal_triggers.abandon_unknown(
                self.task_context, target, stuck.operation_id, operator_id="admin",
            )
        self.assertEqual(err.exception.code, "journal_already_written")


class LifeAPIUnknownTriggerAbandonTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = support.RelationshipManagementHostTests.asyncSetUp
    request = LifeAPITests.request

    async def test_admin_abandon_unknown_trigger_command_validates_token_and_unlocks_diary(self):
        (await self.controller.initialize_profile()).unwrap()
        status = (await self.request())["data"]
        cfg = {
            "action": "configure",
            "operation_key": "enable-life",
            "changes": {"enabled": True, "diary_enabled": False},
            "edit_token": status["edit_token"],
        }
        self.assertEqual((await self.request(data=cfg))["status"], "ok")
        (await self.controller.start()).unwrap()

        # Simulate a timeout/disconnect leading to an unknown model call during diary writing.
        async def fail_timeout(_payload, _client):
            raise TimeoutError("simulated upstream hang")

        self.native.provider.client.state.behavior = fail_timeout
        status = (await self.request())["data"]
        first = await self.request(data={
            "action": "diary",
            "operation_key": "stuck-diary-1",
            "view_token": status["view_token"],
        })
        self.assertEqual(first["status"], "ok", first)
        self.assertEqual(first["data"]["state"], "unknown", first)
        stuck_op_id = first["data"]["operation_id"]

        runtime = self.controller.session.application.runtime
        calls_before = _all_model_calls(runtime)
        self.assertGreaterEqual(len(calls_before), 1)

        # Status surfaces abandonable=True on the stuck unknown trigger.
        status_unknown = (await self.request())["data"]
        trigger_row = next(
            row for row in status_unknown["receipts"] if row.get("operation_id") == stuck_op_id
        )
        self.assertEqual(trigger_row["state"], "unknown")
        self.assertFalse(trigger_row["retryable"])
        self.assertTrue(trigger_row["abandonable"])

        # Wrong view_token is rejected.
        bad_token = await self.request(data={
            "action": "abandon_unknown_trigger",
            "operation_key": "abandon-bad-token",
            "view_token": "0" * 64,
            "operation_id": stuck_op_id,
        })
        self.assertEqual(bad_token["status"], "error")
        self.assertEqual(bad_token["data"]["code"], "life_view_stale")

        # Valid admin command marks operation as abandoned_unknown without touching model_calls.
        abandoned = await self.request(data={
            "action": "abandon_unknown_trigger",
            "operation_key": "abandon-ok-1",
            "view_token": status_unknown["view_token"],
            "operation_id": stuck_op_id,
        })
        self.assertEqual(abandoned["status"], "ok", abandoned)
        self.assertEqual(abandoned["data"]["state"], "abandoned_unknown")
        self.assertTrue(abandoned["data"]["retryable"])
        self.assertEqual(_all_model_calls(runtime), calls_before)

        # Restore working model and issue manual diary command — it automatically chains off
        # the abandoned_unknown trigger and writes the day's diary cleanly!
        async def good_model(payload, _client):
            text = json.dumps(payload, ensure_ascii=False)
            if "parent_journal" in text:
                return completion(json.dumps(
                    {"summary": "今天重新写下了日记。", "dream_fragments": [], "continuity": ""},
                    ensure_ascii=False,
                ))
            return completion(json.dumps(
                {"body": "断流解锁后终于把今天的感受写完。", "form": "随记", "recall": None, "afterglow": ""},
                ensure_ascii=False,
            ))

        self.native.provider.client.state.behavior = good_model
        status_after_abandon = (await self.request())["data"]
        rerun = await self.request(data={
            "action": "diary",
            "operation_key": "diary-after-abandon",
            "view_token": status_after_abandon["view_token"],
        })
        self.assertEqual(rerun["status"], "ok", rerun)
        self.assertEqual(rerun["data"]["state"], "written", rerun)
        self.assertNotEqual(rerun["data"]["operation_id"], stuck_op_id)

        # Original model_calls entries remain 100% unmodified.
        calls_after = _all_model_calls(runtime)
        by_id = {row["call_id"]: row for row in calls_after}
        for original in calls_before:
            self.assertEqual(by_id[original["call_id"]], original)


class JournalWritingAdaptiveTimeoutTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += writing_profiles("primary", max_output_tokens=100)
        self.registry = FieldRegistry(version="host.journal.v1", fields=configuration_fields(self.profiles))
        self.owner = RoleOwnerRef(SCOPE.installation_id, SCOPE.bot_id, ROLE.subject_id)

    async def setup_writer(self, **host_options):
        self.host_instance = await self.start(self.host(**host_options))
        self.app = self.host_instance.application
        self.writer = self.app.journal_writer
        self.journal = self.app.role_journal
        self.trigger = self.host_instance.inbound.ingest(self.event("journal-trigger"), capability="text").unwrap()
        self.task_context = TaskContext(self.important, self.trigger.runtime_scope.persona,
                                       AudienceRef(SCOPE, (self.important.subject,)))

        async def model(_envelope):
            return answered(journal_body())

        self.model_behavior = model

    def target(self, day="2026-09-21", kind=JournalKind.DIARY):
        return JournalContext(JournalKey(self.owner, kind, day), SCOPE, "Asia/Shanghai")

    async def write(self, *, target=None, request="write", **changes):
        return await self.writer.write(
            self.task_context, self.trigger, target or self.target(),
            role_instruction="保留的角色人格", request_id=request, **changes,
        )

    async def test_configured_timeout_480s_propagates_to_task_deadline_and_model_gateway(self):
        self.profiles = tuple(
            replace(profile, timeout_seconds=480) if profile.kind == DIARY_KIND else profile
            for profile in self.profiles
        )
        self.registry = FieldRegistry(version="host.journal.480", fields=configuration_fields(self.profiles))
        await self.setup_writer()

        resolved_audits: list[dict] = []
        original_resolve = self.app.gateway.router.resolve

        def spy_resolve(run, request, **kwargs):
            plan = original_resolve(run, request, **kwargs)
            resolved_audits.append(dict(plan.audit))
            return plan

        with patch.object(self.app.gateway.router, "resolve", side_effect=spy_resolve):
            result = (await self.write(request="write-480")).unwrap()
        self.assertEqual(result.task.state, "succeeded")
        expected_budget = min(JOURNAL_MAX_BUDGET_SECONDS, max(JOURNAL_BUDGET_SECONDS, 480 + JOURNAL_MARGIN_SECONDS))
        self.assertEqual(expected_budget, 510)

        # Verify task deadline_at reflects dynamic 510s budget (not hardcoded 360s).
        task_row = self.runtime.read_one(
            "SELECT created_at, deadline_at FROM execution_tasks WHERE task_id = ?",
            (result.task.task_id,),
        )
        self.assertIsNotNone(task_row)
        task_budget = (
            datetime.fromisoformat(task_row["deadline_at"]) - datetime.fromisoformat(task_row["created_at"])
        ).total_seconds()
        self.assertAlmostEqual(task_budget, 510.0, delta=1.0)

        # Verify router plan carries exact 480s timeout without 360s truncation.
        self.assertEqual(len(resolved_audits), 1)
        self.assertEqual(resolved_audits[0]["timeout_seconds"], 480)

    async def test_journal_budget_respects_floor_360_and_ceiling_600(self):
        await self.setup_writer()
        # Default configured profile has 330s -> 330+30 = 360.
        self.assertEqual(
            self.writer._task_budget_seconds(DIARY_KIND, self.task_context, self.clock.now()),
            JOURNAL_BUDGET_SECONDS,
        )
        profile = self.app.gateway.router.profiles[DIARY_KIND]
        target = ConfigTarget(
            self.task_context.scope.installation_id,
            ConfigLayer.WINDOW,
            self.task_context.role_binding.role,
            self.task_context.scope,
        )
        field_id = profile.group + ".timeout_seconds"
        self.grant(self.important, self.task_context.scope, "configuration.write")

        def set_timeout(seconds: int, op_key: str) -> None:
            snap = self.app.configuration.read(
                self.task_context.actor, target=target, group_id=profile.group, observed_at=self.clock.now(),
            ).unwrap()
            op = OperationRef(
                op_key, "configuration", target.authorization_scope, VersionRef(op_key, 1), op_key,
            )
            self.app.configuration.patch(
                self.task_context.actor,
                target=target,
                group_id=profile.group,
                operation=op,
                expected_edit_token=snap.edit_token,
                changes={field_id: seconds},
                observed_at=self.clock.now(),
            ).unwrap()

        # Dynamic config override to 480s -> 480+30 = 510s.
        set_timeout(480, "set-diary-480")
        self.assertEqual(
            self.writer._task_budget_seconds(DIARY_KIND, self.task_context, self.clock.now()),
            510,
        )
        # Override via configuration to 600s -> capped at 600.
        set_timeout(600, "set-diary-600")
        self.assertEqual(
            self.writer._task_budget_seconds(DIARY_KIND, self.task_context, self.clock.now()),
            JOURNAL_MAX_BUDGET_SECONDS,
        )
        # Override to 120s -> floored at 360.
        set_timeout(120, "set-diary-120")
        self.assertEqual(
            self.writer._task_budget_seconds(DIARY_KIND, self.task_context, self.clock.now()),
            JOURNAL_BUDGET_SECONDS,
        )


class PersonaWorkshopAdaptiveTimeoutTests(PersonaWorkshopFixture):
    async def test_provider_timeout_480_propagates_to_capabilities_tryouts_and_style_rules(self):
        # Configure timeout=480 on the host provider BEFORE initialize() so the bound
        # AstrBotTextProvider records the exact initial config fingerprint.
        self.native.provider.provider_config["timeout"] = 480
        await self.initialize()
        default_provider = self.controller.session.model.native
        default_id = self.controller.session.model.provider_id

        tryout_payload = json.dumps({
            "scenarios": [
                {"id": sid, "options": [
                    {"text": "答复一", "tag": "贴合"},
                    {"text": "答复二", "tag": "变体"},
                    {"text": "答复三", "tag": "对照"},
                ]}
                for sid in ("everyday", "comfort", "closeness", "boundary", "misunderstanding", "praise")
            ]
        }, ensure_ascii=False)
        style_payload = json.dumps({"text": "简短自然。", "examples": "例句一。例句二。"}, ensure_ascii=False)

        fast_provider = NS(
            provider_config={"id": "fast-p", "model": "fast-model", "timeout": 15},  # Clamped to 60
            text_chat=AsyncMock(return_value=NS(completion_text=tryout_payload)),
        )
        huge_provider = NS(
            provider_config={"id": "huge-p", "model": "huge-model", "timeout": 900},  # Clamped to 480
            text_chat=AsyncMock(return_value=NS(completion_text=tryout_payload)),
        )
        plain_provider = NS(
            provider_config={"id": "plain-p", "model": "plain-model"},  # Falls back to 180
            text_chat=AsyncMock(return_value=NS(completion_text=tryout_payload)),
        )
        self.controller.native_types = NS(provider=None)
        self.controller.context.get_all_providers = lambda: [
            default_provider, fast_provider, huge_provider, plain_provider,
        ]

        status = await self.state()
        self.assertEqual(status["limits"]["timeout_seconds"], 480)
        self.assertEqual(status["limits"]["min_timeout_seconds"], WORKSHOP_MIN_TIMEOUT_SECONDS)
        self.assertEqual(status["limits"]["max_timeout_seconds"], WORKSHOP_MAX_TIMEOUT_SECONDS)
        caps = status["capabilities"]
        self.assertEqual(caps["default_timeout_seconds"], 480)
        self.assertEqual(caps["min_timeout_seconds"], 60)
        self.assertEqual(caps["max_timeout_seconds"], 480)
        self.assertEqual(caps["provider_timeouts"][default_id], 480)
        self.assertEqual(caps["provider_timeouts"]["fast-p"], 60)
        self.assertEqual(caps["provider_timeouts"]["huge-p"], 480)
        self.assertEqual(caps["provider_timeouts"]["plain-p"], DRAFT_TEXT_TIMEOUT_SECONDS)

        # Dedicated capabilities endpoint returns the same contract and enforces auth.
        caps_res = await self.get(PERSONA_PREFIX + "/capabilities")
        self.assertEqual(caps_res["status"], "ok", caps_res)
        self.assertEqual(caps_res["data"], caps)
        unauth = await self.get(PERSONA_PREFIX + "/capabilities", username="")
        self.assertEqual(unauth["status"], "error")
        self.assertEqual(unauth["data"]["code"], "dashboard_identity_required")

        # Verify tryouts and style_rules pass the resolved timeout to _run_cancellable_job.
        recorded_timeouts: list[tuple[str, float]] = []
        original_run = PersonaWorkshopWebAPI._run_cancellable_job

        async def spy_run(controller, *, username, request_id, operation, timeout_seconds, runner):
            recorded_timeouts.append((operation, timeout_seconds))
            return await original_run(
                controller,
                username=username,
                request_id=request_id,
                operation=operation,
                timeout_seconds=timeout_seconds,
                runner=runner,
            )

        with patch.object(PersonaWorkshopWebAPI, "_run_cancellable_job", side_effect=spy_run), \
             patch.object(default_provider, "text_chat", AsyncMock(side_effect=[
                 NS(completion_text=tryout_payload),
                 NS(completion_text=style_payload),
             ])):
            res_try = await self.post_tryouts({"persona_id": "original", "draft_text": "角色谨慎。"})
            self.assertEqual(res_try["status"], "ok", res_try)
            res_style = await self.post_style_rules({
                "persona_id": "original",
                "draft_text": "角色谨慎。",
                "selections": [{"scene_id": "everyday", "text": "答复一"}],
            })
            self.assertEqual(res_style["status"], "ok", res_style)
            res_fast = await self.post_tryouts({
                "persona_id": "original",
                "draft_text": "角色谨慎。",
                "provider_id": "fast-p",
            })
            self.assertEqual(res_fast["status"], "ok", res_fast)
            res_huge = await self.post_tryouts({
                "persona_id": "original",
                "draft_text": "角色谨慎。",
                "provider_id": "huge-p",
            })
            self.assertEqual(res_huge["status"], "ok", res_huge)
            res_plain = await self.post_tryouts({
                "persona_id": "original",
                "draft_text": "角色谨慎。",
                "provider_id": "plain-p",
            })
            self.assertEqual(res_plain["status"], "ok", res_plain)

        self.assertEqual(recorded_timeouts, [
            ("tryouts", 480),
            ("style_rules", 480),
            ("tryouts", 60),
            ("tryouts", 480),
            ("tryouts", DRAFT_TEXT_TIMEOUT_SECONDS),
        ])


if __name__ == "__main__":
    unittest.main()
