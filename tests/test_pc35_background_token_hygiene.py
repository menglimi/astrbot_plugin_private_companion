"""Regression tests for PR pc-35: background token hygiene, KV-8 prefix stability, and fencing."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

from companion_v2.adapters.astrbot.model_wire import (
    WIRE_PER_MESSAGE_OVERHEAD,
    WIRE_PROTOCOL_BASE_OVERHEAD,
    ModelWire,
    build_wire,
    estimate_wire_tokens,
)
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.native_observations import NativeConversationObservations
from companion_v2.conversation.reset import ConversationWindow, reset_window
from companion_v2.host.tick_offload import advance_state_maintenance_async
from companion_v2.execution.models import (
    Lane,
    ProviderBinding,
    SideEffect,
    TaskDefinition,
    TaskError,
    TaskRegistration,
    TaskResult,
    digest,
    encode,
    stamp,
)
from companion_v2.execution.runner import (
    DEFAULT_BACKGROUND_CHECK_INTERVAL,
    DEFAULT_FOREGROUND_CHECK_INTERVAL,
    ExactTaskRunner,
)
from companion_v2.expression import learning, style_service
from companion_v2.expression.style_service import PENDING_REVIEW_BACKPRESSURE_LIMIT
from companion_v2.model_gateway.cache_diagnostics import estimated_text_tokens
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.model_gateway.output_defaults import (
    COMPACT_STRUCTURED_OUTPUT_TOKENS,
    HEAVY_STRUCTURED_OUTPUT_TOKENS,
    default_output_tokens,
)
from companion_v2.proactive.service import (
    PRE_COMPOSE_SKIP_REPEAT_THRESHOLD,
    plan_profile,
)
from companion_v2.role_work.growth.models import GrowthKind, GrowthState, RoleGrowthRecord
from companion_v2.role_work.state import cycle
from companion_v2.role_work.state.cycle_prompts import PHASE_HINTS
from companion_v2.role_work.state.maintenance import (
    DIALOGUE_REFRESH_DEBOUNCE_SECONDS,
    _maintenance_settings,
)
from companion_v2.role_work.state.ownership import role_schedule_key
from tests.proactive_support import ContactFixture
from tests import test_expression_v1_pipeline as expression_pipeline
from tests.test_expression_learning_trim import ExpressionLearningTrimTests as _TrimFixture
from tests.test_expression_v1_pipeline import ExpressionFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW
from tests.test_role_cycle import assertion as cycle_assertion
from tests.test_role_mood import mood_data
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


class StateMaintenanceHygieneTests(StateFixture, unittest.IsolatedAsyncioTestCase):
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

    async def test_dialogue_deduplication_settings_pruning_and_single_intervention_dialogue(self):
        _, app, context, _ = await self.ready(mood_enabled=True)
        observations = NativeConversationObservations(app.messages)
        observations.capture_together(
            context, observation_id="nat-1", event_id="nat-1",
            text="今天刚忙完，准备去泡杯茶。", at=self.clock.now(), kind="input",
        )
        self.clock.advance(timedelta(seconds=2))
        observations.capture_together(
            context, observation_id="nat-2", event_id="nat-2",
            text="那趁热慢慢喝。", at=self.clock.now(), kind="assistant",
        )

        # Periodic round: native dialogue already lives in maintenance_basis.recent_dialogue,
        # so reported_conversation must NOT repeat the same source_id 2x-3x, while sources stay intact.
        job = app.state_maintenance.prepare(context, "原角色人格提示", "dedupe-periodic")
        reported = [m for m in job["materials"] if m.purpose == "reported_conversation"]
        self.assertEqual(reported, [])
        self.assertEqual(len(job["recent_dialogue"]), 2)
        self.assertTrue(job["sources"], "evidence sources must stay intact for validation")

        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data())))
        result = await app.state_maintenance.run(context, "原角色人格提示", "dedupe-periodic")
        self.assertEqual(result["state"], "succeeded", result)
        materials = self.called[-1].original.context.materials
        basis = json.loads(next(m.payload for m in materials if m.purpose == "maintenance_basis"))
        self.assertNotIn("intervention_dialogue", basis)
        self.assertEqual([m for m in materials if m.purpose == "intervention_dialogue"], [])

        # Settings pruning strips UI/scheduling/mood-knob/expression-prompt noise while keeping core switches.
        settings_doc = basis["settings"]
        for noisy_key in (
            "home_show_energy",
            "home_only_special_health",
            "typing_enabled",
            "typing_refresh_seconds",
            "planning_enabled",
            "planning_timezone",
            "daily_state_patrol_enabled",
            "maintenance_minutes",
            "maintenance_grant_scope",
            "mood_update_probability",
            "mood_interest_window_minutes",
            "mood_decay_half_life_minutes",
            "energy_expression_prompt",
        ):
            self.assertNotIn(noisy_key, settings_doc)
        self.assertTrue(settings_doc["enabled"])
        self.assertTrue(settings_doc["mood_enabled"])

        # Intervention round: intervention_dialogue appears ONCE as its dedicated PromptMaterial.
        from companion_v2.identity_policy.models import AuthorizationTier
        self.identity.issue_grant(
            grant_id="state-intervene-dedupe", subject=context.actor.subject,
            scope=context.scope, capability="role.state.intervene",
            tier=AuthorizationTier.STANDARD, valid_from=NOW,
            expected_revision=self.identity.revision,
        )
        res_int = await app.state_maintenance.run(
            context, "原角色人格提示", "dedupe-intervention", intervention=True,
        )
        self.assertEqual(res_int["state"], "succeeded", res_int)
        int_materials = self.called[-1].original.context.materials
        int_basis = json.loads(next(m.payload for m in int_materials if m.purpose == "maintenance_basis"))
        self.assertNotIn("intervention_dialogue", int_basis)
        int_dialogue_mats = [m for m in int_materials if m.purpose == "intervention_dialogue"]
        self.assertEqual(len(int_dialogue_mats), 1)
        self.assertEqual([m for m in int_materials if m.purpose == "reported_conversation"], [])

    async def test_kv8_system_instruction_byte_identical_across_volatile_rounds(self):
        _, app, context, manager = await self.ready(
            mood_enabled=True,
            mood_update_probability=1.0,
            cycle_enabled=True,
            cycle_mode="six_phase",
            cycle_initialization="first_day",
        )
        self.grant(context.actor, context.scope, "role.growth.read")

        # Round 1: axes_initialized=False, day 1 (menstrual), no skills.
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(mood=mood_data(joy=8), cycle=cycle_assertion())))
        )
        r1 = await app.state_maintenance.run(context, "原角色人格提示", "kv8-r1")
        self.assertEqual(r1["state"], "succeeded", r1)

        # Round 2: axes_initialized=True, day 7 (follicular), mood hold (probability=0), confirmed skill added.
        self.clock.advance(timedelta(days=6))
        self.configure(manager, mood_update_probability=0.0)
        source = self.source(app, context, "skill-kv8")
        owner = app.role_growth_context.reader.owner(context)
        record = RoleGrowthRecord(
            growth_id="kv8-skill", owner=owner, scope=context.scope, kind=GrowthKind.SKILL,
            title="手冲咖啡", description="慢慢练萃取。", progress_note="稳定出品。",
            sources=(source,), created_at=self.clock.now(), updated_at=self.clock.now(),
            proposed_by=context.actor.subject,
        )
        app.role_growth.add(record)
        app.role_growth.confirm(
            "kv8-skill", owner=owner, scope=context.scope, expected_revision=1,
            operation_id="confirm-kv8-skill", actor=context.actor.subject,
            observed_at=self.clock.now(),
        )
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(mood=mood_data(joy=8, description="很放松"), cycle=cycle_assertion())))
        )
        r2 = await app.state_maintenance.run(context, "原角色人格提示", "kv8-r2")
        self.assertEqual(r2["state"], "succeeded", r2)

        # Round 3: day 15 (ovulation), mood open (probability=1.0), intervention=True.
        self.clock.advance(timedelta(days=8))
        self.configure(manager, mood_update_probability=1.0)
        from companion_v2.identity_policy.models import AuthorizationTier
        self.identity.issue_grant(
            grant_id="kv8-intervene", subject=context.actor.subject,
            scope=context.scope, capability="role.state.intervene",
            tier=AuthorizationTier.STANDARD, valid_from=NOW,
            expected_revision=self.identity.revision,
        )
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=answered(encode(state_data(mood=mood_data(joy=7, description="平静"), cycle=cycle_assertion())))
        )
        r3 = await app.state_maintenance.run(context, "原角色人格提示", "kv8-r3", intervention=True)
        self.assertEqual(r3["state"], "succeeded", r3)

        # Wire-level system message MUST be 100% byte-identical across all 3 volatile rounds!
        wires = [build_wire(env) for env in self.called]
        system_messages = [w.messages[0]["content"] for w in wires]
        self.assertEqual(system_messages[0], system_messages[1])
        self.assertEqual(system_messages[1], system_messages[2])
        for hint in PHASE_HINTS.values():
            self.assertNotIn(hint, system_messages[0])

        # Volatile round hints & bounds live in user message (maintenance_basis + round_guidance).
        user_docs = [json.loads(w.messages[1]["content"]) for w in wires]
        basis_r2 = json.loads(next(m["text"] for m in user_docs[1]["materials"] if m["purpose"] == "maintenance_basis"))
        self.assertEqual(basis_r2["cycle_phase_hint"], PHASE_HINTS["follicular"])
        self.assertFalse(basis_r2["mood_settlement"]["numbers_may_move"])
        self.assertIn("allowed", basis_r2["mood_settlement"])
        self.assertTrue(basis_r2["skills_context"]["available"])
        self.assertNotIn(PHASE_HINTS["follicular"], user_docs[1]["round_guidance"])
        self.assertIn("本轮不做情绪数值更新", user_docs[1]["round_guidance"])
        self.assertIn("获授权私聊引发的角色状态复核", user_docs[2]["round_guidance"])

    async def test_debounce_240s_sliding_quiet_window_and_manual_bypass(self):
        _, app, context, manager = await self.ready()
        self.assertEqual(DIALOGUE_REFRESH_DEBOUNCE_SECONDS, 240)
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=66))))

        # Schedule is due right now, but user just sent a message -> defer by 240s.
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        app.state_maintenance.note_input(context, "burst-1")
        app.state_maintenance.advance()
        self.assertEqual(self.called, [])
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row["next_at"], stamp(self.clock.now() + timedelta(seconds=240)))

        # Another message arrives 120s later -> quiet window slides out another 240s.
        self.clock.advance(timedelta(seconds=120))
        app.state_maintenance.note_input(context, "burst-2")
        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        app.state_maintenance.advance()
        self.assertEqual(self.called, [])
        row2 = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row2["next_at"], stamp(self.clock.now() + timedelta(seconds=240)))

        # Manual "maintain" command ("queued") MUST bypass the 240s debounce immediately.
        status = manager.status(self.core).unwrap()["state"]
        cmd = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "manual-bypass-debounce",
                "expected_revision": status["revision"],
                "view_token": status["maintain_token"],
            },
        )
        self.assertTrue(cmd.is_success, cmd.failure)
        app.state_maintenance.advance()
        await self.until(lambda: app.role_state.records.get(context, "current") is not None)
        self.assertEqual(len(self.called), 1)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 66)

    async def test_dispatched_non_intervention_call_finishes_on_benign_new_input_and_marks_trailing_refresh(self):
        _, app, context, _ = await self.ready()
        schedule_key = role_schedule_key(context)
        observations = NativeConversationObservations(app.messages)
        observations.capture_together(
            context, observation_id="early-msg", event_id="early-msg",
            text="刚起床伸了个懒腰。", at=self.clock.now(), kind="input",
        )

        # While the paid non-intervention HTTP call is already in flight, a benign new message arrives
        # (and is NOT actively holding a foreground reply).
        async def respond_with_midflight_input(envelope):
            self.clock.advance(timedelta(seconds=3))
            observations.capture_together(
                context, observation_id="midflight-msg", event_id="midflight-msg",
                text="顺便去倒了杯水。", at=self.clock.now(), kind="input",
            )
            app.state_maintenance.note_input(context, "midflight-msg")
            # Force a validation poll while dispatched (same check ExactTaskRunner runs).
            task_id = next(iter(app.state_maintenance._dispatched))
            spec = app.tasks.read(context, task_id).unwrap().spec
            self.assertTrue(app.state_maintenance.validate(spec, self.clock.now()).is_success)
            return answered(encode(state_data(energy=77)))

        self.model_behavior = respond_with_midflight_input
        result = await app.state_maintenance.run(context, "原角色人格提示", "in-flight-benign")
        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 77)
        # Trailing refresh was scheduled at <= now + 240s, and the midflight message remains unsettled!
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertLessEqual(row["next_at"], stamp(self.clock.now() + timedelta(seconds=240)))
        next_job = app.state_maintenance.prepare(context, "原角色人格提示", "trailing-check")
        self.assertEqual([item["observation_id"] for item in next_job["recent_dialogue"]], ["midflight-msg"])

    async def test_tick_offload_enforces_240s_sliding_debounce_and_manual_queued_bypass(self):
        _, app, context, manager = await self.ready()
        schedule_key = role_schedule_key(context)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered(encode(state_data(energy=58))))

        with self.runtime.transaction() as connection:
            connection.execute(
                "UPDATE role_state_schedules SET next_at = ? WHERE context_key = ?",
                (stamp(self.clock.now()), schedule_key),
            )
        app.state_maintenance.note_input(context, "tick-burst-1")
        await advance_state_maintenance_async(app.state_maintenance)
        self.assertEqual(self.called, [])
        row = self.runtime.read_one(
            "SELECT next_at FROM role_state_schedules WHERE context_key = ?", (schedule_key,),
        )
        self.assertEqual(row["next_at"], stamp(self.clock.now() + timedelta(seconds=240)))

        # Manual "maintain" command ("queued") bypasses the 240s quiet window on the tick_offload path too.
        status = manager.status(self.core).unwrap()["state"]
        cmd = manager.command(
            self.core,
            {
                "action": "maintain",
                "operation_key": "tick-offload-manual-bypass",
                "expected_revision": status["revision"],
                "view_token": status["maintain_token"],
            },
        )
        self.assertTrue(cmd.is_success, cmd.failure)
        await advance_state_maintenance_async(app.state_maintenance)
        await self.until(lambda: app.role_state.records.get(context, "current") is not None)
        self.assertEqual(len(self.called), 1)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 58)

    async def test_window_reset_during_dispatched_non_intervention_call_hard_fences_state_inputs_changed(self):
        _, app, context, _ = await self.ready()
        observations = NativeConversationObservations(app.messages)
        observations.capture_together(
            context, observation_id="pre-reset-msg", event_id="pre-reset-msg",
            text="刚才有点累，先歇会儿。", at=self.clock.now(), kind="input",
        )

        validation_code = None

        async def respond_after_window_reset(_envelope):
            nonlocal validation_code
            self.clock.advance(timedelta(seconds=2))
            reset_window(
                self.runtime,
                ConversationWindow.from_scope(context.scope),
                reset_id="midflight-reset",
                at=self.clock.now(),
            )
            task_id = next(iter(app.state_maintenance._dispatched))
            spec = app.tasks.read(context, task_id).unwrap().spec
            outcome = app.state_maintenance.validate(spec, self.clock.now())
            validation_code = outcome.failure.code if outcome.failure is not None else None
            return answered(encode(state_data(energy=19)))

        self.model_behavior = respond_after_window_reset
        result = await app.state_maintenance.run(context, "原角色人格提示", "in-flight-reset")
        self.assertEqual(validation_code, "state_inputs_changed")
        self.assertNotEqual(result["state"], "succeeded")
        self.assertIsNone(app.role_state.records.get(context, "current"))


class EstimatorDefaultsAndRunnerTests(unittest.TestCase):
    def test_cjk_wire_estimator_replaces_utf8_byte_overestimation(self):
        cjk_text = "今天下午在阳台看了一会儿云，顺手整理了书架上的旧笔记。" * 200
        wire = ModelWire(
            messages=[
                {"role": "system", "content": "保持自然陪伴。"},
                {"role": "user", "content": cjk_text},
            ],
            tools=(),
            aliases={},
            evidence={},
        )
        utf8_bytes = len(cjk_text.encode("utf-8"))
        approx_tokens = estimated_text_tokens(cjk_text)
        estimate = wire.input_estimate()
        self.assertGreater(estimate, approx_tokens)
        # Roughly ~1.2x heuristic tokens + protocol overhead, far below raw UTF-8 byte inflation (~3x-5x).
        self.assertLess(estimate, int(approx_tokens * 1.5) + WIRE_PROTOCOL_BASE_OVERHEAD + 2 * WIRE_PER_MESSAGE_OVERHEAD + 100)
        self.assertLess(estimate, utf8_bytes // 2)
        self.assertEqual(estimate_wire_tokens(""), 0)

    def test_structured_output_defaults_use_realistic_tiers_and_keep_larger_explicit_base(self):
        self.assertEqual(default_output_tokens("role.state.maintain", 2048), COMPACT_STRUCTURED_OUTPUT_TOKENS)
        self.assertEqual(default_output_tokens("proactive.compose", 2048), COMPACT_STRUCTURED_OUTPUT_TOKENS)
        self.assertEqual(default_output_tokens("calendar.plan", 2048), COMPACT_STRUCTURED_OUTPUT_TOKENS)
        self.assertEqual(default_output_tokens("role.expression.learn", 2048), HEAVY_STRUCTURED_OUTPUT_TOKENS)
        self.assertEqual(default_output_tokens("memory.reflect", 2048), HEAVY_STRUCTURED_OUTPUT_TOKENS)
        # Explicit larger host base is preserved, never lowered.
        self.assertEqual(default_output_tokens("role.state.maintain", 24000), 24000)
        self.assertEqual(default_output_tokens("role.expression.learn", 24000), 24000)

    def test_exact_task_runner_defaults_to_0_5s_for_background_and_0_05s_for_foreground(self):
        class _FakeSupervisor:
            def __init__(self, registrations):
                self.registrations = registrations

        async def _noop(_run):
            return TaskResult("succeeded")

        bg_def = TaskDefinition(
            "role.state.maintain", "role.state", "role.state.maintain", Lane.BACKGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding("role.state", "local", "1", "bg"),
            timeout_seconds=60,
        )
        fg_def = TaskDefinition(
            "conversation.reply", "conversation", "conversation.reply", Lane.FOREGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding("conversation", "local", "1", "fg"),
            timeout_seconds=60,
        )
        supervisor = _FakeSupervisor({
            "role.state.maintain": TaskRegistration(bg_def, lambda spec, at: True),
            "conversation.reply": TaskRegistration(fg_def, lambda spec, at: True),
        })
        bg_runner = ExactTaskRunner(supervisor, frozenset({"role.state.maintain"}), _noop)
        fg_runner = ExactTaskRunner(supervisor, frozenset({"conversation.reply"}), _noop)
        custom_runner = ExactTaskRunner(supervisor, frozenset({"role.state.maintain"}), _noop, check_interval=0.1)
        self.assertEqual(bg_runner.check_interval, DEFAULT_BACKGROUND_CHECK_INTERVAL)
        self.assertEqual(bg_runner.check_interval, 0.5)
        self.assertEqual(fg_runner.check_interval, DEFAULT_FOREGROUND_CHECK_INTERVAL)
        self.assertEqual(fg_runner.check_interval, 0.05)
        self.assertEqual(custom_runner.check_interval, 0.1)


class ExpressionSalvageTests(unittest.TestCase):
    def _signal(self, **overrides):
        base = {
            "dimension": "punctuation",
            "observation": "喜欢用短句停顿回应",
            "proposal": "自然用短句接话",
            "confidence": 0.8,
            "expression": {
                "kind": "grammar",
                "situation": "日常简短接话时",
                "pattern": "先应一声再补一句短说明",
                "avoid": "长篇解释时",
            },
            "applicability": {
                "channels": ["private"],
                "relationship_stages": ["any"],
                "emotion_gates": ["any"],
                "intent": "any",
                "keywords": ["日常"],
            },
            "evidence_handles": ["sample:a"],
        }
        base.update(overrides)
        return base

    def test_partial_salvage_normalizes_minor_overshoots_while_keeping_strict_safety(self):
        payload = {
            "summary": "总结：" + ("很长的描述" * 50),
            "notes": "harmless extra top-level key",
            "signals": [
                self._signal(
                    observation="有效候选：" + ("细节" * 100),
                    extra_advisory="ignored under tolerance",
                    evidence_handles=["sample:a", "sample:a"],
                    applicability={
                        "channels": ["private", "private"],
                        "relationship_stages": ["any"],
                        "emotion_gates": ["any"],
                        "intent": "any",
                        "keywords": ["日常", "日常", "闲聊"],
                        "note": "extra applicability key",
                    },
                ),
                self._signal(observation="编造证据必须拒绝", evidence_handles=["sample:fabricated"]),
            ],
        }
        parsed = style_service.parse_output(
            json.dumps(payload, ensure_ascii=False),
            allowed_evidence={"sample:a"},
            default_channels=("private",),
            limit=4,
        )
        self.assertLessEqual(len(parsed.summary), learning.MAX_SUMMARY_CHARS)
        self.assertEqual(len(parsed.signals), 1)
        self.assertEqual(parsed.signals[0].evidence_handles, ("sample:a",))
        self.assertLessEqual(len(parsed.signals[0].observation), learning.MAX_OBSERVATION_CHARS)
        self.assertEqual(len(parsed.rejected_signals), 1)
        self.assertEqual(parsed.rejected_signals[0].reason, "invalid_evidence")

        # Strict mode (tolerate_invalid_signals=False) keeps rejecting extra keys & overlong summary.
        with self.assertRaises(learning.ExpressionOutputParseError):
            learning.parse_output(payload, allowed_evidence={"sample:a"}, tolerate_invalid_signals=False)


class ExpressionPendingBackpressureTests(ExpressionFixture, HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.expression_profiles()
        self.model_behavior = self.expression_model

    async def test_pending_review_backlog_blocks_automatic_learning_until_reviewed(self):
        host = await self.start()
        app = host.application
        context = await expression_pipeline.ExpressionReplyPipelineTests.seed(self, host, prompt="原角色人格提示")
        self.configure_expression(app, {"private_learning_enabled": True})
        rows = _TrimFixture.seed_rules(
            self, app, context, count=PENDING_REVIEW_BACKPRESSURE_LIMIT, state_for=lambda _i: "pending",
        )
        service = app.expression_style

        # With >= 20 usable pending signals, prepare() and _scan() backpressure without calling the model.
        self.assertIsNone(service.prepare(context, "原角色人格提示", self.clock.now()))
        result = service.results[service._work_key(context)]
        self.assertEqual(result["state"], "pending_review_backlog")
        self.assertEqual(result["pending"], PENDING_REVIEW_BACKPRESSURE_LIMIT)
        self.assertEqual(result["limit"], PENDING_REVIEW_BACKPRESSURE_LIMIT)
        self.assertFalse(service._scan(context, "原角色人格提示", self.clock.now()))
        self.assertEqual(
            [item for item in self.called if item.original.output_format == "role_expression_learning"],
            [],
        )

        # Reviewing one pending rule (pending drops from 20 -> 19) lifts backpressure immediately.
        with app.runtime.transaction() as connection:
            connection.execute(
                "UPDATE expression_style_signals SET state = 'adopted' WHERE signal_id = ?",
                (rows[0],),
            )
        job = service.prepare(context, "原角色人格提示", self.clock.now())
        self.assertIsNotNone(job)


class ProactivePreComposeGateTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    async def test_foreground_busy_skips_before_compose_llm_call(self):
        app = await self.enabled()
        with patch("companion_v2.conversation.native_turns.foreground_busy", return_value=True):
            task = (await self.contact(app, self.opportunity("busy-skip"))).unwrap().task
        self.assertEqual(task.state, "succeeded")
        self.assertEqual(self.called, [], "pre-compose gate must avoid spending any LLM call")
        self.assertEqual(self.sent, [])
        row = self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task.task_id,),
        )
        doc = json.loads(row["record_json"])
        self.assertEqual((doc["decision"], doc["skip_reason"], doc["pre_compose_gate"]),
                         ("skip", "foreground_busy", "foreground_busy"))

    async def test_unwired_persona_judge_skips_before_compose_llm_call(self):
        app = await self.enabled()
        self.settings(app, {"enable_llm_proactive_persona_judge": True}).unwrap()
        task = (await self.contact(app, self.opportunity("unwired-judge"))).unwrap().task
        self.assertEqual(task.state, "succeeded")
        self.assertEqual(self.called, [], "unwired persona judge must skip BEFORE compose LLM call")
        row = self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task.task_id,),
        )
        doc = json.loads(row["record_json"])
        self.assertEqual(doc["decision"], "skip")
        self.assertEqual(doc["skip_reason"], "persona_review")
        self.assertEqual(doc["pre_compose_gate"], "judge_profile_unavailable")
        self.assertEqual(doc["judge"]["failure"], "judge_profile_unavailable")

    async def test_repeated_voluntary_skips_cooldown_suppresses_compose_until_new_user_input(self):
        app = await self.enabled()
        self.settings(app, {"automatic_enabled": True, "max_contacts_24h": 10}).unwrap()
        origin = {"role_hash": digest("这是原角色人格，保持自然。")}

        # Seed two consecutive voluntary chat skips via model_decision.
        self.model_behavior = lambda _env: asyncio.sleep(
            0, result=answered('{"decision":"skip","text":"","skip_reason":"no_natural_opening"}')
        )
        with patch.object(app.contact_schedule, "validate_origin"):
            for index in range(PRE_COMPOSE_SKIP_REPEAT_THRESHOLD):
                self.clock.advance(timedelta(minutes=5))
                opp = self.opportunity(f"vol-skip-{index}")
                intent = self.intent(opp, purpose="chat", identifier=f"chat-{index}")
                res = await app.proactive.contact(
                    self.contact_context(), opp, (intent,),
                    role_instruction="这是原角色人格，保持自然。",
                    selection_seed=f"vol-skip-{index}",
                    automatic_origin=origin,
                )
                self.assertTrue(res.is_success, res.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD)

            # Third and fourth voluntary chats with no new user input stay suppressed (no skip-call oscillation).
            for extra_index in (3, 4):
                self.clock.advance(timedelta(minutes=5))
                opp_skip = self.opportunity(f"vol-skip-{extra_index}")
                intent_skip = self.intent(opp_skip, purpose="chat", identifier=f"chat-{extra_index}")
                res_skip = await app.proactive.contact(
                    self.contact_context(), opp_skip, (intent_skip,),
                    role_instruction="这是原角色人格，保持自然。",
                    selection_seed=f"vol-skip-{extra_index}",
                    automatic_origin=origin,
                )
                self.assertTrue(res_skip.is_success, res_skip.failure)
                self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD,
                                 "repeated voluntary skip must NOT burn another compose LLM call")
                doc_skip = json.loads(self.runtime.read_one(
                    "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                    (res_skip.unwrap().task.task_id,),
                )["record_json"])
                self.assertEqual((doc_skip["decision"], doc_skip["skip_reason"], doc_skip["pre_compose_gate"]),
                                 ("skip", "pre_compose_skip_cooldown", "recent_skip_cooldown"))

            # Administrator diagnostic test MUST bypass pre-compose cooldown AND must NOT clear it!
            self.model_behavior = lambda _env: asyncio.sleep(
                0, result=answered('{"decision":"send","text":"测试消息正常发送。"}')
            )
            opp_admin = self.opportunity("admin-bypass")
            intent_admin = self.intent(opp_admin, purpose="chat", identifier="chat-admin")
            res_admin = await app.proactive.contact(
                self.contact_context(), opp_admin, (intent_admin,),
                role_instruction="这是原角色人格，保持自然。",
                selection_seed="admin-bypass",
                administrator_test=True,
            )
            self.assertTrue(res_admin.is_success, res_admin.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD + 1)
            await self.delivery_state(app, res_admin.unwrap().task.task_id, "delivered")

            # Right after administrator_test send, automatic voluntary chat MUST STILL be in cooldown!
            self.clock.advance(timedelta(minutes=2))
            opp_after_admin = self.opportunity("vol-still-cooled-after-admin")
            intent_after_admin = self.intent(opp_after_admin, purpose="chat", identifier="chat-after-admin")
            res_after_admin = await app.proactive.contact(
                self.contact_context(), opp_after_admin, (intent_after_admin,),
                role_instruction="这是原角色人格，保持自然。",
                selection_seed="vol-still-cooled-after-admin",
                automatic_origin=origin,
            )
            self.assertTrue(res_after_admin.is_success, res_after_admin.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD + 1,
                             "administrator_test send must never clear automatic skip cooldown")
            doc_after_admin = json.loads(self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE task_id = ?",
                (res_after_admin.unwrap().task.task_id,),
            )["record_json"])
            self.assertEqual(doc_after_admin["skip_reason"], "pre_compose_skip_cooldown")

            # A fresh user input clears the pre-compose skip cooldown for subsequent automatic opportunities.
            self.clock.advance(timedelta(minutes=1))
            observations = NativeConversationObservations(app.messages)
            observations.capture_together(
                self.contact_context(), observation_id="fresh-user-msg", event_id="fresh-user-msg",
                text="我回来啦！", at=self.clock.now(), kind="input",
            )
            self.clock.advance(timedelta(minutes=1))
            opp4 = self.opportunity("vol-after-user-input")
            intent4 = self.intent(opp4, purpose="chat", identifier="chat-4")
            res4 = await app.proactive.contact(
                self.contact_context(), opp4, (intent4,),
                role_instruction="这是原角色人格，保持自然。",
                selection_seed="vol-after-user-input",
                automatic_origin=origin,
            )
            self.assertTrue(res4.is_success, res4.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD + 2)

    async def test_event_triggers_bypass_voluntary_skip_cooldown(self):
        app = await self.enabled()
        self.settings(app, {"automatic_enabled": True, "max_contacts_24h": 10}).unwrap()
        origin = {"role_hash": digest("这是原角色人格，保持自然。")}

        self.model_behavior = lambda _env: asyncio.sleep(
            0, result=answered('{"decision":"skip","text":"","skip_reason":"no_natural_opening"}')
        )
        with patch.object(app.contact_schedule, "validate_origin"):
            for index in range(PRE_COMPOSE_SKIP_REPEAT_THRESHOLD):
                self.clock.advance(timedelta(minutes=5))
                opp = self.opportunity(f"care-skip-{index}")
                intent = self.intent(opp, purpose="care", identifier=f"care-{index}")
                res = await app.proactive.contact(
                    self.contact_context(), opp, (intent,),
                    role_instruction="这是原角色人格，保持自然。",
                    selection_seed=f"care-skip-{index}",
                    automatic_origin=origin,
                )
                self.assertTrue(res.is_success, res.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD)

            # Plain voluntary care is suppressed by cooldown, while health_event (care) bypasses cooldown!
            self.clock.advance(timedelta(minutes=5))
            opp_plain = self.opportunity("care-voluntary-suppressed")
            res_plain = await app.proactive.contact(
                self.contact_context(), opp_plain, (self.intent(opp_plain, purpose="care", identifier="care-plain"),),
                role_instruction="这是原角色人格，保持自然。",
                selection_seed="care-voluntary-suppressed",
                automatic_origin=origin,
            )
            self.assertTrue(res_plain.is_success, res_plain.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD)

            self.model_behavior = lambda _env: asyncio.sleep(
                0, result=answered('{"decision":"send","text":"今天记得多喝点温水，别太累啦。"}')
            )
            self.clock.advance(timedelta(minutes=2))
            opp_health = self.opportunity("care-health-event")
            res_health = await app.proactive.contact(
                self.contact_context(), opp_health, (self.intent(opp_health, purpose="care", identifier="care-health"),),
                role_instruction="这是原角色人格，保持自然。",
                selection_seed="care-health-event",
                automatic_origin={**origin, "health_event": {"kind": "care"}},
            )
            self.assertTrue(res_health.is_success, res_health.failure)
            self.assertEqual(len(self.called), PRE_COMPOSE_SKIP_REPEAT_THRESHOLD + 1,
                             "event-driven *_event triggers must never be suppressed by voluntary cooldown")


if __name__ == "__main__":
    unittest.main()
