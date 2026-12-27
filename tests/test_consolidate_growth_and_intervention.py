"""Regression tests for P1-C3 (batched growth progress) and P1-C4 (combined state+calendar intervention)."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from companion_v2.agenda.models import Schedule
from companion_v2.agenda.planning import KIND as PLANNING_KIND, planning_profile
from companion_v2.agenda.planning_output import planning_schema_hint
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.execution.models import TaskContext, TaskError, digest, encode
from companion_v2.foundation.refs import AudienceRef
from companion_v2.identity_policy.interventions import CALENDAR_INTERVENTION, STATE_INTERVENTION
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.role_work.combined_intervention import (
    COMBINED_INTERVENTION_INSTRUCTION,
    execute_both_interventions,
    parse_combined_intervention_output,
    prepare_combined_calendar_job,
)
from companion_v2.role_work.growth.management import RoleGrowthManagement
from companion_v2.role_work.growth.progress import (
    BATCH_LIMIT,
    BATCH_PROMPT,
    growth_progress_profile,
    parse_batch_progress,
)
from companion_v2.role_work.growth.progress_management import GrowthProgressManagement
from companion_v2.role_work.journal.models import JournalContext, JournalDraft, JournalKey, JournalKind
from companion_v2.role_work.models import RoleActivity, RoleActivityState
from companion_v2.role_work.state.maintenance import KIND as STATE_KIND, state_profile
from companion_v2.role_work.state.management import StateManagement
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_role_state import calendar_data
from tests.test_role_tool_loop import answered


class GrowthProgressBatchConsolidationTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (growth_progress_profile("primary", max_output_tokens=512),)
        self.registry = FieldRegistry(
            version="growth-progress-batch.v1",
            fields=configuration_fields(self.profiles),
        )

    async def setup_growth(self):
        host = await self.start()
        app = host.application
        source = host.inbound.ingest(self.event("growth-source"), capability="text").unwrap().source
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        app.state_maintenance.bind(context, "原角色人格提示")
        manager = RoleGrowthManagement(app.role_growth)
        token = manager.list(operator=self.core, context=context).unwrap()["create_token"]
        proposed = manager.create(
            operator=self.core,
            context=context,
            view_token=token,
            operation_key="growth-proposal",
            kind="goal",
            title="练习水彩",
            description="记录练习过程。",
            sources=(source,),
        ).unwrap()["item"]
        active = manager.command(
            operator=self.core,
            context=context,
            growth_id=proposed["growth_id"],
            expected_revision=proposed["revision"],
            view_token=proposed["view_token"],
            operation_key="growth-confirm",
            action="confirm",
        ).unwrap()["item"]
        return app, context, manager, active, source

    @staticmethod
    def complete(app, context, identifier="walk"):
        activity = app.role_life.add_activity(RoleActivity(
            identifier,
            context.role_binding.role.subject_id,
            context.scope,
            app.now(),
            RoleActivityState.ACTIVE,
            description="到河边写生",
        ))
        operation_id = "complete-" + identifier
        app.role_life.transition_activity(
            activity.activity_id,
            owner=activity.owner,
            expected_revision=activity.revision,
            state=RoleActivityState.COMPLETED,
            operation_id=operation_id,
            observed_at=app.now(),
            checkpoint="记录了桥边的颜色。",
        )
        return operation_id

    async def test_batch_reviews_multiple_receipts_in_single_call_with_per_operation_idempotency(self):
        app, context, manager, first_target, source = await self.setup_growth()
        token = manager.list(operator=self.core, context=context).unwrap()["create_token"]
        proposed2 = manager.create(
            operator=self.core,
            context=context,
            view_token=token,
            operation_key="growth-proposal-2",
            kind="goal",
            title="整理阅读摘录",
            description="记下读完后的感受。",
            sources=(source,),
        ).unwrap()["item"]
        second_target = manager.command(
            operator=self.core,
            context=context,
            growth_id=proposed2["growth_id"],
            expected_revision=proposed2["revision"],
            view_token=proposed2["view_token"],
            operation_key="growth-confirm-2",
            action="confirm",
        ).unwrap()["item"]

        op1 = self.complete(app, context, "sketch-1")
        op2 = self.complete(app, context, "walk-2")
        op3 = self.complete(app, context, "sketch-3")
        key = JournalKey(app.life_context.owner(context), JournalKind.DIARY, NOW.date().isoformat())
        app.role_journal.save(
            JournalDraft(JournalContext(key, context.scope, "UTC"), body="今天整理了几页笔记。"),
            expected_revision=0,
            operation_id="journal-save-batch",
            observed_at=app.now(),
        )

        seen_payloads = []

        async def respond(envelope):
            self.assertEqual(envelope.original.output_format, "role_growth_progress")
            self.assertIn("completed_receipts", envelope.original.instruction)
            material = json.loads(envelope.original.context.materials[0].payload)
            seen_payloads.append(material)
            return answered(json.dumps({
                "matches": [
                    {
                        "operation_id": op1,
                        "growth_id": first_target["growth_id"],
                        "progress_note": "第一张河边写生把色调层次稳住了。",
                    },
                    {
                        "operation_id": "journal-save-batch",
                        "growth_id": second_target["growth_id"],
                        "progress_note": "保留了一篇新的整理记录。",
                    },
                ]
            }, ensure_ascii=False))

        self.model_behavior = respond
        app.growth_progress.next_checks.clear()
        app.growth_progress.advance()
        await self.until(lambda: app.growth_progress.results.get(context.key, {}).get("state") == "succeeded")

        growth_calls = [c for c in self.called if c.original.output_format == "role_growth_progress"]
        self.assertEqual(len(growth_calls), 1)
        self.assertEqual(len(seen_payloads[0]["completed_receipts"]), 4)
        self.assertEqual(
            {item["operation_id"] for item in seen_payloads[0]["completed_receipts"]},
            {op1, op2, op3, "journal-save-batch"},
        )

        # All 4 receipts got persisted in role_growth_progress_reviews: 2 pending + 2 skipped.
        rows = app.runtime.read_all(
            "SELECT receipt_operation_id, growth_id, state, progress_note FROM role_growth_progress_reviews",
            (),
        )
        by_op = {row["receipt_operation_id"]: row for row in rows}
        self.assertEqual(set(by_op), {op1, op2, op3, "journal-save-batch"})
        self.assertEqual(by_op[op1]["state"], "pending")
        self.assertEqual(by_op[op1]["growth_id"], first_target["growth_id"])
        self.assertEqual(by_op[op2]["state"], "skipped")
        self.assertEqual(by_op[op3]["state"], "skipped")
        self.assertEqual(by_op["journal-save-batch"]["state"], "pending")
        self.assertEqual(by_op["journal-save-batch"]["growth_id"], second_target["growth_id"])

        # Pending items are visible in GrowthProgressManagement.
        pending = GrowthProgressManagement(app).list(operator=self.core, context=context).unwrap()["items"]
        self.assertEqual(len(pending), 2)

        # Per-operation_id idempotency: individual run() and subsequent advance() never re-call model.
        for stream, op_id in (("activity", op1), ("activity", op2), ("journal", "journal-save-batch")):
            report = await app.growth_progress.run(context, "原角色人格提示", stream, op_id)
            self.assertEqual(report["state"], "already_attempted")
        app.growth_progress.next_checks.clear()
        app.growth_progress.advance()
        self.assertEqual(len([c for c in self.called if c.original.output_format == "role_growth_progress"]), 1)

    async def test_batch_caps_window_at_batch_limit_and_drains_remainder_next_window(self):
        app, context, _, active, _ = await self.setup_growth()
        total = BATCH_LIMIT + 2
        ops = [self.complete(app, context, f"act-{index}") for index in range(total)]

        batch_sizes = []

        async def respond(envelope):
            material = json.loads(envelope.original.context.materials[0].payload)
            batch_sizes.append(len(material["completed_receipts"]))
            first_op = material["completed_receipts"][0]["operation_id"]
            return answered(json.dumps({
                "matches": [{
                    "operation_id": first_op,
                    "growth_id": active["growth_id"],
                    "progress_note": "阶段性写生手感更稳了一些。",
                }]
            }, ensure_ascii=False))

        self.model_behavior = respond
        # First window processes BATCH_LIMIT (10) receipts in 1 call.
        app.growth_progress.next_checks.clear()
        app.growth_progress.advance()
        await self.until(lambda: len(batch_sizes) == 1 and not app.growth_progress.workers)
        self.assertEqual(batch_sizes, [BATCH_LIMIT])

        # Second window drains remaining 2 receipts in 1 call.
        app.growth_progress.next_checks.clear()
        app.growth_progress.advance()
        await self.until(lambda: len(batch_sizes) == 2 and not app.growth_progress.workers)
        self.assertEqual(batch_sizes, [BATCH_LIMIT, 2])

        reviewed_ops = {
            row["receipt_operation_id"]
            for row in app.runtime.read_all("SELECT receipt_operation_id FROM role_growth_progress_reviews", ())
        }
        self.assertEqual(reviewed_ops, set(ops))

    def test_parse_batch_progress_enforces_unique_operations_and_per_receipt_target_bounds(self):
        self.assertEqual(
            parse_batch_progress(
                '{"matches":[]}',
                receipt_operations=("op-1", "op-2"),
                target_references={"g-1"},
            ),
            {},
        )
        # Reject duplicate operation_id.
        with self.assertRaises(TaskError):
            parse_batch_progress(
                json.dumps({
                    "matches": [
                        {"operation_id": "op-1", "growth_id": "g-1", "progress_note": "a"},
                        {"operation_id": "op-1", "growth_id": "g-1", "progress_note": "b"},
                    ]
                }),
                receipt_operations=("op-1", "op-2"),
                target_references={"g-1"},
            )
        # Reject unknown operation_id.
        with self.assertRaises(TaskError):
            parse_batch_progress(
                json.dumps({
                    "matches": [{"operation_id": "op-unknown", "growth_id": "g-1", "progress_note": "a"}]
                }),
                receipt_operations=("op-1",),
                target_references={"g-1"},
            )
        # Reject target not yet active at receipt's occurred_at.
        with self.assertRaises(TaskError):
            parse_batch_progress(
                json.dumps({
                    "matches": [{"operation_id": "op-1", "growth_id": "g-later", "progress_note": "a"}]
                }),
                receipt_operations=("op-1", "op-2"),
                target_references={"g-early", "g-later"},
                valid_targets_by_operation={"op-1": {"g-early"}, "op-2": {"g-early", "g-later"}},
            )

    async def test_batch_carries_per_receipt_eligible_growth_ids_when_target_creation_staggers(self):
        app, context, manager, first_target, source = await self.setup_growth()
        # op1 completes BEFORE second_target exists.
        op1 = self.complete(app, context, "early-sketch")
        self.clock.advance(timedelta(minutes=10))

        token = manager.list(operator=self.core, context=context).unwrap()["create_token"]
        proposed2 = manager.create(
            operator=self.core,
            context=context,
            view_token=token,
            operation_key="growth-proposal-late",
            kind="goal",
            title="夜间练字",
            description="睡前写一页钢笔字。",
            sources=(source,),
        ).unwrap()["item"]
        second_target = manager.command(
            operator=self.core,
            context=context,
            growth_id=proposed2["growth_id"],
            expected_revision=proposed2["revision"],
            view_token=proposed2["view_token"],
            operation_key="growth-confirm-late",
            action="confirm",
        ).unwrap()["item"]

        # op2 completes AFTER second_target exists.
        self.clock.advance(timedelta(minutes=5))
        op2 = self.complete(app, context, "late-sketch")

        captured = []

        async def respond(envelope):
            self.assertIn("eligible_growth_ids", envelope.original.instruction)
            captured.append(json.loads(envelope.original.context.materials[0].payload))
            return answered(json.dumps({
                "matches": [
                    {
                        "operation_id": op1,
                        "growth_id": first_target["growth_id"],
                        "progress_note": "早期写生稳住了过渡。",
                    },
                    {
                        "operation_id": op2,
                        "growth_id": second_target["growth_id"],
                        "progress_note": "后半程补练了一段笔画节奏。",
                    },
                ]
            }, ensure_ascii=False))

        self.model_behavior = respond
        app.growth_progress.next_checks.clear()
        app.growth_progress.advance()
        await self.until(lambda: app.growth_progress.results.get(context.key, {}).get("state") == "succeeded")

        self.assertEqual(len(captured), 1)
        by_op = {item["operation_id"]: item for item in captured[0]["completed_receipts"]}
        self.assertEqual(by_op[op1]["eligible_growth_ids"], [first_target["growth_id"]])
        self.assertEqual(
            set(by_op[op2]["eligible_growth_ids"]),
            {first_target["growth_id"], second_target["growth_id"]},
        )


class CombinedStateCalendarInterventionTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            state_profile("primary", max_output_tokens=512),
            planning_profile("primary", max_output_tokens=512),
        )
        self.registry = FieldRegistry(
            version="combined-intervention.v1",
            fields=configuration_fields(self.profiles),
        )

    async def _setup_both_domains(self, *, grant_calendar=True):
        host = self.host()
        app = host.application
        # Exercise intervention ordering without the initial periodic refresh
        # taking the same role's state revision between the two fallback steps.
        scanner = patch.object(app.state_maintenance, "advance")
        scanner.start()
        self.addCleanup(scanner.stop)
        await self.start(host)
        context = TaskContext(
            self.important,
            self.identity.resolve_role(SCOPE, observed_at=NOW).unwrap(),
            AudienceRef(SCOPE, (self.important.subject,)),
        )
        instruction = "这是原角色，作息规律，身体不舒服时会主动放慢节奏。"
        app.state_maintenance.bind(context, instruction)
        manager = StateManagement(app, context)
        status = manager.status(self.core).unwrap()
        manager.command(
            self.core,
            dict(
                action="configure",
                operation_key="enable-state-and-calendar",
                edit_token=status["edit_token"],
                role_edit_token=status["role_edit_token"],
                changes={"enabled": True, "calendar_enabled": True, "mood_enabled": False},
            ),
        ).unwrap()

        # Grant STATE_INTERVENTION (and optionally CALENDAR_INTERVENTION).
        capabilities = [STATE_INTERVENTION]
        if grant_calendar:
            capabilities.append(CALENDAR_INTERVENTION)
        for index, capability in enumerate(capabilities):
            self.identity.issue_grant(
                grant_id=f"grant-both-{index}",
                subject=self.important.subject,
                scope=context.scope,
                capability=capability,
                tier=AuthorizationTier.STANDARD,
                valid_from=NOW,
                expected_revision=self.identity.revision,
            )

        # Create one existing accepted role_plan 2 hours from NOW.
        plan_start = app.now() + timedelta(hours=2)
        existing_plan = calendar_data(
            kind="role_plan",
            title="下午整理画册",
            detail="按顺序挑几张临摹参考",
            schedule=json.loads(encode(Schedule(plan_start, "Asia/Shanghai"))),
        )
        created = app.calendar.command(
            context,
            identifier="plan-sketch-1",
            action="create",
            expected_revision=0,
            operation_key="create-plan-sketch-1",
            data=existing_plan,
        )
        accepted = app.calendar.command(
            context,
            identifier="plan-sketch-1",
            action="accept",
            expected_revision=created["revision"],
            operation_key="accept-plan-sketch-1",
            operator=self.core,
        )
        return app, context, instruction, accepted, plan_start

    @staticmethod
    def _state_payload(*, energy=45, health="有点低烧发冷", health_level="strained"):
        return {
            "energy": energy,
            "hunger": "胃口一般",
            "health": health,
            "sleep": "有点犯困想早点歇着",
            "busy": "空下来了",
            "mood": "略疲惫但安心",
            "location": "书房",
            "cycle": None,
            "presence": "休息中",
            "online_mode": "online",
            "conditions": [],
            "health_level": health_level,
            "sleep_level": "sleepy",
            "busy_level": "free",
        }

    async def test_combined_intervention_updates_both_state_and_calendar_in_single_llm_call(self):
        app, context, instruction, accepted, plan_start = await self._setup_both_domains()
        moved_start = (plan_start + timedelta(hours=1)).astimezone(ZoneInfo("Asia/Shanghai")).isoformat()

        seen_requests = []

        async def model(envelope):
            seen_requests.append(envelope.original)
            return answered(json.dumps({
                "state": self._state_payload(),
                "calendar_changes": [{
                    "action": "move",
                    "id": "plan-sketch-1",
                    "revision": accepted["revision"],
                    "sequence": 0,
                    "start": moved_start,
                }],
            }, ensure_ascii=False))

        self.model_behavior = model
        outcomes = await execute_both_interventions(
            app, context, instruction, "both-req-1", expected_input_epoch=0,
        )

        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["state"], "succeeded")
        # Strictly 1 single LLM call instead of 2 concurrent calls!
        self.assertEqual(len(seen_requests), 1)
        req = seen_requests[0]
        self.assertEqual(req.output_format, "role_state")
        self.assertEqual(req.response_format, "json_object")
        self.assertEqual(json.loads(req.response_schema_json), {
            "type": "object",
            "required": ["state", "calendar_changes"],
            "additionalProperties": False,
            "properties": {
                "state": app.state_maintenance._STATE_RESPONSE_SCHEMA,
                "calendar_changes": planning_schema_hint("intervention")["properties"]["changes"],
            },
        })
        self.assertIn(COMBINED_INTERVENTION_INSTRUCTION, req.user_instruction)
        purposes = {m.purpose for m in req.context.materials}
        self.assertIn("maintenance_basis", purposes)
        self.assertIn("planning_material", purposes)

        # Verify BOTH state and calendar committed cleanly!
        state_record = app.role_state.read(context)
        self.assertEqual(state_record["values"]["energy"], 45)
        self.assertEqual(state_record["values"]["health"], "有点低烧发冷")
        occurrences = app.calendar.occurrences(
            context,
            start=app.now(),
            end=app.now() + timedelta(hours=6),
        )["items"]
        self.assertEqual(len(occurrences), 1)
        self.assertEqual(datetime.fromisoformat(occurrences[0]["start"]), plan_start + timedelta(hours=1))
        cal_result = app.calendar_planning.results[context.key]
        self.assertTrue(cal_result.get("combined"))
        self.assertEqual(cal_result.get("saved"), 1)

    async def test_followup_assistant_bubble_does_not_supersede_combined_intervention(self):
        from companion_v2.conversation import native_history
        from companion_v2.execution.models import stamp

        app, context, instruction, _, _ = await self._setup_both_domains()
        captured_at = app.now()
        original = native_history.dialogue
        rechecked = set()

        def dialogue(messages, target, at, **kwargs):
            items = original(messages, target, at, **kwargs)
            if kwargs.get("limit") == 16 and kwargs.get("max_chars") == 8000 and at > captured_at:
                rechecked.add(kwargs["start"])
                if kwargs["end"] > stamp(captured_at):
                    return (*items, {"observation_id": "second", "content_hash": "hash", "speaker": "assistant"})
            return items

        async def model(envelope):
            self.clock.advance(timedelta(seconds=2))
            return answered(json.dumps({"state": self._state_payload(), "calendar_changes": []}))

        self.model_behavior = model
        with patch.object(native_history, "dialogue", dialogue):
            outcomes = await execute_both_interventions(
                app, context, instruction, "split-reply", expected_input_epoch=0,
            )
        self.assertEqual([item["state"] for item in outcomes], ["succeeded"])
        self.assertEqual(len(rechecked), 2)
        self.assertEqual(app.calendar_planning.results[context.key]["saved"], 0)

    async def test_combined_degradation_falls_back_sequentially_state_then_calendar(self):
        app, context, instruction, accepted, plan_start = await self._setup_both_domains()
        new_start = (plan_start + timedelta(hours=1)).astimezone(ZoneInfo("Asia/Shanghai")).isoformat()

        call_order = []
        calendar_seen_energy = []

        async def model(envelope):
            fmt = envelope.original.output_format
            if fmt == "role_state" and COMBINED_INTERVENTION_INSTRUCTION in envelope.original.user_instruction:
                call_order.append("combined")
                # Degraded combined output: wrong top-level shape -> triggers sequential fallback!
                return answered('{"unexpected_key": true}')
            if fmt == "role_state":
                call_order.append("state")
                return answered(json.dumps(self._state_payload(energy=38, health="头晕想歇着"), ensure_ascii=False))
            if fmt == "calendar_planning":
                call_order.append("calendar")
                plan_mat = json.loads(
                    next(m.payload for m in envelope.original.context.materials if m.purpose == "planning_material")
                )
                calendar_seen_energy.append((plan_mat.get("role_state") or {}).get("energy"))
                return answered(json.dumps({
                    "changes": [{
                        "action": "refine",
                        "id": "plan-sketch-1",
                        "revision": accepted["revision"],
                        "sequence": 0,
                        "detail": "改成靠在沙发上随便翻两页，不勉强临摹。",
                    }]
                }, ensure_ascii=False))
            raise AssertionError(f"unexpected format {fmt}")

        self.model_behavior = model
        discard = app.gateway.ledger.discard
        with patch.object(app.gateway.ledger, "discard", wraps=discard) as discard_spy:
            outcomes = await execute_both_interventions(
                app, context, instruction, "both-req-fallback", expected_input_epoch=0,
            )
        self.assertEqual(discard_spy.call_count, 1)
        self.assertTrue(discard_spy.call_args.args[0])

        self.assertEqual(call_order, ["combined", "state", "calendar"])
        self.assertEqual([item["state"] for item in outcomes], ["succeeded", "succeeded"])
        # Because fallback runs sequentially (state -> calendar), calendar sees updated energy=38!
        self.assertEqual(calendar_seen_energy, [38])
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 38)
        occurrences = app.calendar.occurrences(
            context, start=app.now(), end=app.now() + timedelta(hours=6),
        )["items"]
        self.assertIn("不勉强临摹", occurrences[0]["detail"])

    async def test_combined_intervention_respects_calendar_authorization(self):
        app, context, instruction, _, _ = await self._setup_both_domains(grant_calendar=False)
        with self.assertRaises(TaskError):
            prepare_combined_calendar_job(app, context, instruction, "unauth-req", expected_input_epoch=0)

        called = []

        async def fail_if_called(envelope):
            called.append(envelope)
            return answered("{}")

        self.model_behavior = fail_if_called
        outcomes = await execute_both_interventions(
            app, context, instruction, "unauth-both", expected_input_epoch=0,
        )
        self.assertEqual(called, [])
        self.assertEqual(len(outcomes), 1)
        self.assertIsInstance(outcomes[0], TaskError)
        self.assertEqual(outcomes[0].code, "role_intervention_permission_required")

    async def test_combined_intervention_stops_without_fallback_on_superseded_epoch(self):
        app, context, instruction, _, _ = await self._setup_both_domains(grant_calendar=True)
        app.state_maintenance._input_epochs[context.key] = 5
        called = []

        async def fail_if_called(envelope):
            called.append(envelope)
            return answered("{}")

        self.model_behavior = fail_if_called
        outcomes = await execute_both_interventions(
            app, context, instruction, "stale-epoch-req", expected_input_epoch=4,
        )
        self.assertEqual(called, [])
        self.assertEqual(len(outcomes), 1)
        self.assertIsInstance(outcomes[0], TaskError)
        self.assertEqual(outcomes[0].code, "planning_inputs_changed")

    def test_parse_combined_intervention_output_rejects_malformed_envelopes(self):
        for bad in ("not json", "[]", '{"state":{}}', '{"state":[],"calendar_changes":[]}'):
            with self.assertRaises(TaskError) as err:
                parse_combined_intervention_output(bad, calendar_job={})
            self.assertEqual(err.exception.code, "combined_intervention_output_invalid")

    def test_combined_state_normalization_is_owned_by_state_maintenance(self):
        with self.assertRaises(TypeError):
            parse_combined_intervention_output('{"state": {}, "calendar_changes": []}',
                                               calendar_job={}, normalize_state=False)

    def test_sequential_fallback_never_amplifies_provider_outage_or_unknown_usage(self):
        from companion_v2.role_work.combined_intervention import _should_fallback_sequential

        # Explicit contract/schema/conflict degradation codes trigger sequential fallback.
        for degrade_outcome in (
            {"state": "failed", "code": "combined_intervention_output_invalid"},
            {"state": "failed", "code": "planning_output_invalid"},
            {"state": "failed", "reason": "role_state_contract"},
            {"state": "failed", "code": "model_output_truncated"},
            {"state": "failed", "code": "calendar_revision_conflict"},
            TaskError("combined_intervention_unavailable", "unattached"),
        ):
            self.assertTrue(_should_fallback_sequential(degrade_outcome), degrade_outcome)

        # Real V2 gateway/budget/permission/lifecycle errors and unknown faults NEVER amplify.
        for stop_outcome in (
            {"state": "succeeded"},
            {"state": "deferred", "retry_at": "2026-09-21T01:00:00+00:00"},
            {"state": "unknown", "code": "model_usage_unknown"},
            {"state": "cancelled", "code": "task_cancellation_requested"},
            {"state": "failed", "code": "combined_intervention_output_invalid", "replayed": True},
            {"state": "failed", "code": "provider_request_rejected", "http_status": 429},
            {"state": "failed", "code": "model_timeout"},
            {"state": "failed", "code": "model_transport_failed"},
            {"state": "failed", "code": "model_budget_exhausted"},
            {"state": "failed", "code": "model_budget_soft_deferred"},
            {"state": "failed", "code": "model_provider_unavailable"},
            {"state": "failed", "code": "provider_auth_rejected"},
            {"state": "failed", "code": "task_attempt_expired"},
            {"state": "failed", "code": "state_inputs_changed"},
            TaskError("model_timeout", "timed out"),
            TaskError("model_transport_failed", "connection reset"),
            TaskError("model_budget_exhausted", "over budget"),
            TaskError("role_intervention_permission_required", "missing grant"),
            TaskError("permission_changed", "grant revoked"),
            TaskError("calendar_disabled", "calendar off"),
            TaskError("role_state_disabled", "state off"),
            TaskError("planning_inputs_changed", "superseded"),
            RuntimeError("unexpected transport fault"),
        ):
            self.assertFalse(_should_fallback_sequential(stop_outcome), stop_outcome)

    async def test_core_reply_observations_dispatches_both_via_combined_intervention(self):
        from astrbot_host.core_reply_observations import CoreReplyObservations

        app, context, instruction, _, _ = await self._setup_both_domains()
        session = NS(
            application=app,
            runtime=app.runtime,
            now=app.now,
            authorize=Mock(),
        )
        obs = CoreReplyObservations(session)
        app.laya_decision_resolver = lambda _ctx: NS(
            classify_intervention=AsyncMock(return_value={"status": "ok", "intervention_need": "both"}),
        )
        dialogue = [{"observation_id": "o1", "content_hash": "h1", "speaker": "user", "text": "早点休息吧"}]
        ticket = object()
        obs._intervention_latest[context.key] = ticket

        with (
            patch.object(obs, "_resting", return_value=False),
            patch.object(obs, "_intervention_inputs", return_value=(dialogue, "早点休息吧")),
            patch.object(app.state_maintenance, "foreground_busy", return_value=False),
            patch(
                "companion_v2.role_work.combined_intervention.execute_both_interventions",
                new=AsyncMock(return_value=[{"state": "succeeded"}]),
            ) as combined_mock,
            patch.object(app.state_maintenance, "run", new=AsyncMock()) as state_run_mock,
            patch.object(app.calendar_planning, "run_intervention", new=AsyncMock()) as cal_run_mock,
        ):
            await obs._classify_intervention(context, ticket)
            combined_mock.assert_awaited_once()
            self.assertFalse(
                any(call.kwargs.get("intervention") for call in state_run_mock.await_args_list)
            )
            cal_run_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
