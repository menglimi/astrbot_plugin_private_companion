"""Tests for BAML-style SAP tolerant JSON repair and bounded background validation retries."""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from zoneinfo import ZoneInfo

from companion_v2.adapters.astrbot.model_wire import ModelWire, decode_text_response
from companion_v2.agenda.planning import planning_profile
from companion_v2.agenda.planning_output import decode as decode_planning, parse_output, planning_schema_hint
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    ModelDraft,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.execution.models import encode
from companion_v2.execution.sap_json_repair import (
    MAX_VALIDATION_FEEDBACK_CHARS,
    SapParseResult,
    coerce_to_schema_hint,
    extract_best_json_object,
    format_validation_feedback,
    parse_json_dict_tolerant,
    parse_json_value_tolerant,
    validate_against_schema_hint,
)
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import Amount, ProviderResponse
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.model_gateway.service import (
    BackgroundValidationError,
    MAX_BACKGROUND_VALIDATION_RETRIES,
)
from companion_v2.persona_craft.json_extract import extract_json_object
from companion_v2.role_work.growth.progress import growth_progress_profile
from companion_v2.role_work.state.maintenance import StateMaintenance
from tests.native_adapter_support import NativeFixture, completion
from tests.test_calendar_planning import output as plan_item
from tests.test_management_access import NOW
from tests.test_role_state import StateFixture, state_data
from tests.test_role_tool_loop import answered


REPO_ROOT = Path(__file__).resolve().parents[1]


def _downgraded_answer(text: str) -> ProviderResponse:
    return ProviderResponse(
        "generated",
        ModelDraft(text, ()),
        Amount(15, 40),
        "downgraded-usage",
        response_format_downgraded=True,
    )


class SapJsonRepairUnitTests(unittest.TestCase):
    def test_strips_fences_think_blocks_and_chatter_with_trailing_commas(self):
        raw = (
            "<think>checking fields {\"draft\": 1,}</think>\n"
            "Sure, here is the structured payload:\n"
            "```json\n"
            '{"title": "Evening walk", "tags": ["calm", "outdoor",], "ok": true,}\n'
            "```\n"
            "Let me know if you need adjustments."
        )
        result = parse_json_dict_tolerant(raw)
        self.assertIsInstance(result, SapParseResult)
        self.assertTrue(result.ok)
        self.assertTrue(result.repaired)
        self.assertIn("removed_trailing_comma", result.repairs)
        self.assertEqual(
            result.value,
            {"title": "Evening walk", "tags": ["calm", "outdoor"], "ok": True},
        )

    def test_repairs_truncated_braces_brackets_strings_and_dangling_entries(self):
        cases = (
            ('{"mood": "calm", "energy": 80', {"mood": "calm", "energy": 80}),
            ('{"mood": "calm", "note": "reading a bo', {"mood": "calm", "note": "reading a bo"}),
            ('{"mood": "calm", "note": "trailing slash\\', {"mood": "calm", "note": "trailing slash"}),
            ('{"mood": "calm", "next_k', {"mood": "calm"}),
            ('{"mood": "calm", "next_k"', {"mood": "calm"}),
            ('{"mood": "calm", "next_key": ', {"mood": "calm"}),
            ('{"mood": "calm", "flag": tr', {"mood": "calm"}),
            ('{"items": [{"a": 1}, {"b": "x"', {"items": [{"a": 1}, {"b": "x"}]}),
            ('```json\n{"mood": "calm", "busy": "rest', {"mood": "calm", "busy": "rest"}),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                parsed = parse_json_dict_tolerant(raw)
                self.assertTrue(parsed.ok, parsed)
                self.assertTrue(parsed.truncated, parsed)
                self.assertEqual(parsed.value, expected)

    def test_repairs_single_quotes_without_breaking_apostrophes_in_double_quotes(self):
        raw = """{'greeting': 'hello', "message": "don't worry, it's fine", 'escaped': 'it\\'s okay', 'nested': {'ok': True}}"""
        parsed = parse_json_dict_tolerant(raw)
        self.assertTrue(parsed.ok, parsed)
        self.assertIn("converted_single_quotes", parsed.repairs)
        self.assertIn("normalized_literals", parsed.repairs)
        self.assertEqual(
            parsed.value,
            {
                "greeting": "hello",
                "message": "don't worry, it's fine",
                "escaped": "it's okay",
                "nested": {"ok": True},
            },
        )

    def test_repairs_unquoted_keys_python_js_literals_and_comments(self):
        raw = (
            "{\n"
            "  // line comment\n"
            "  title: \"Morning coffee\",\n"
            "  /* block comment */\n"
            "  url: \"https://example.com/path\",\n"
            "  active: True,\n"
            "  archived: False,\n"
            "  note: None,\n"
            "  extra: undefined,\n"
            "}"
        )
        parsed = parse_json_dict_tolerant(raw)
        self.assertTrue(parsed.ok, parsed)
        self.assertIn("quoted_unquoted_keys", parsed.repairs)
        self.assertIn("normalized_literals", parsed.repairs)
        self.assertIn("stripped_comments", parsed.repairs)
        self.assertEqual(
            parsed.value,
            {
                "title": "Morning coffee",
                "url": "https://example.com/path",
                "active": True,
                "archived": False,
                "note": None,
                "extra": None,
            },
        )

    def test_repairs_unambiguous_unescaped_inner_double_quotes(self):
        raw = '{"text": "She said "hello" to me", "btn": "点击"确定"按钮", "dialog": "He said "hi, friend" today", "ok": true}'
        parsed = parse_json_dict_tolerant(raw)
        self.assertTrue(parsed.ok, parsed)
        self.assertIn("escaped_inner_quotes", parsed.repairs)
        self.assertEqual(
            parsed.value,
            {
                "text": 'She said "hello" to me',
                "btn": '点击"确定"按钮',
                "dialog": 'He said "hi, friend" today',
                "ok": True,
            },
        )

    def test_selects_best_schema_conforming_dict_among_multiple_objects_and_coerces_types(self):
        raw = (
            'Scratchpad: {"step": 1, "note": "thinking"}\n'
            'Candidate 2: {"title": "Sketch", "minutes": "45", "score": "0.85", "urgent": "false", "active": "true"}\n'
            'Footer: {"meta": "end"}'
        )
        hint = {
            "type": "object",
            "required": ["title", "minutes"],
            "additionalProperties": False,
            "properties": {
                "title": {"type": "string"},
                "minutes": {"type": "integer", "minimum": 1},
                "score": {"type": "number"},
                "urgent": {"type": "boolean"},
                "active": {"type": "boolean"},
            },
        }
        parsed = parse_json_dict_tolerant(raw, schema_hint=hint)
        self.assertTrue(parsed.ok, parsed)
        self.assertEqual(parsed.validation_errors, ())
        self.assertEqual(
            parsed.value,
            {"title": "Sketch", "minutes": 45, "score": 0.85, "urgent": False, "active": True},
        )
        self.assertEqual(extract_best_json_object(raw, schema_hint=hint), parsed.value)

    def test_coercion_never_turns_booleans_into_integers(self):
        hint = {"type": "object", "properties": {"minutes": {"type": "integer"}}}
        coerced, repairs = coerce_to_schema_hint({"minutes": True}, hint)
        self.assertIs(coerced["minutes"], True)
        self.assertEqual(repairs, ())
        errors = validate_against_schema_hint(coerced, hint)
        self.assertTrue(errors)
        self.assertIn("expected integer", errors[0])

    def test_cleanly_rejects_garbage_placeholders_duplicate_keys_and_nonfinite(self):
        for garbage in ("", "   ", "plain text with no json", "{称呼}", "{{split_marker}}", ":::"):
            with self.subTest(garbage=garbage):
                res = parse_json_dict_tolerant(garbage)
                self.assertFalse(res.ok, res)
                self.assertIsNone(extract_best_json_object(garbage))

        self.assertFalse(parse_json_dict_tolerant('{"a": 1, "a": 2}', reject_duplicate_keys=True).ok)
        self.assertFalse(parse_json_dict_tolerant("{'a': 1, 'a': 2}", reject_duplicate_keys=True).ok)
        self.assertFalse(parse_json_dict_tolerant('{"a": NaN}', reject_nonfinite=True).ok)
        self.assertFalse(parse_json_dict_tolerant('{"a": Infinity}', reject_nonfinite=True).ok)

    def test_parse_json_value_tolerant_supports_arrays_and_feedback_is_bounded(self):
        res = parse_json_value_tolerant("Result: [{'a': 1,}, {'b': True}]")
        self.assertTrue(res.ok, res)
        self.assertEqual(res.value, [{"a": 1}, {"b": True}])

        long_errors = [f"$.field_{i}: " + ("x" * 200) for i in range(10)]
        feedback = format_validation_feedback(long_errors)
        self.assertLessEqual(len(feedback), MAX_VALIDATION_FEEDBACK_CHARS)
        self.assertIn("$.field_0", feedback)


class SapExtractorIntegrationTests(NativeFixture, unittest.IsolatedAsyncioTestCase):
    def test_persona_craft_extract_json_object_recovers_malformed_and_keeps_strict_guards(self):
        # Single quotes + unquoted keys + trailing comma + apostrophe inside double quotes
        raw = (
            "<think>草稿 {称呼} {\"debug\": 1}</think>\n"
            "整理结果如下：\n"
            "```json\n"
            "{sections: {'identity': \"don't change tone\", 'style': '简洁',}, notes: ['已核对',],}\n"
            "```\n"
            "附注：{完毕}"
        )
        parsed = extract_json_object(raw)
        self.assertEqual(
            parsed,
            {"sections": {"identity": "don't change tone", "style": "简洁"}, "notes": ["已核对"]},
        )

        # Truncated closing brace recovery
        truncated = '{"sections": {"identity": "冷静"}, "notes": ["保留原句"'
        self.assertEqual(
            extract_json_object(truncated),
            {"sections": {"identity": "冷静"}, "notes": ["保留原句"]},
        )

        # Strict guards still hold: duplicate keys, NaN, and garbage still raise ValueError
        for bad in ('{"a": 1, "a": 2}', "{'a': 1, 'a': 2}", '{"a": NaN}', "no json at all"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                extract_json_object(bad)

    def test_planning_output_recovers_malformed_json_and_preserves_truncation_contracts(self):
        job = {
            "mode": "daily",
            "slot": "daily:Asia/Shanghai:2026-09-21",
            "at": NOW,
            "end": NOW + timedelta(hours=12),
            "settings": {"planning_max_items": 8, "planning_timezone": "Asia/Shanghai"},
            "goal_refs": {},
            "calendar_refs": {},
            "existing": set(),
        }
        start_iso = (NOW + timedelta(hours=1)).astimezone(ZoneInfo("Asia/Shanghai")).isoformat()
        raw = (
            '思考草稿：{"step": 1}\n'
            "```json\n"
            "{items: [{'title': '午后散步', 'start': '" + start_iso + "', 'minutes': '35', 'detail': \"don't rush\",},],}\n"
            "```\n"
            "已排好。"
        )
        items, rejected = parse_output(raw, job)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0][0]["title"], "午后散步")
        self.assertEqual(items[0][0]["duration_minutes"], 35)
        self.assertEqual(rejected, ())

        # Malformed + truncated daily list still keeps complete item and drops incomplete tail cleanly
        malformed_truncated = (
            "计划：{items: [{'title': '练琴', 'start': '" + start_iso + "', 'minutes': 40}, {'title': '半截"
        )
        salvaged_items, salvaged_rejected = parse_output(malformed_truncated, job)
        self.assertEqual([item[0]["title"] for item in salvaged_items], ["练琴"])
        self.assertEqual(salvaged_rejected, ())

        # Unfinished empty items array is still refused (never inferred as empty plan)
        with self.assertRaises(Exception):
            parse_output('{"items":[', job)

        # Schema hint helper covers all modes
        self.assertEqual(planning_schema_hint("refine")["required"], ["detail"])
        self.assertEqual(planning_schema_hint("intervention")["required"], ["changes"])
        self.assertIn("outfit_prompt", planning_schema_hint("daily", include_outfit=True)["properties"])
        self.assertEqual(decode_planning("{detail: '准备泡茶',}"), {"detail": "准备泡茶"})

    def test_state_maintenance_parse_state_output_recovers_sap_flaws(self):
        raw = (
            'Note: {"debug": true}\n'
            "```json\n"
            "{energy: '72', hunger: '不饿', health: \"don't feel tired\", sleep: '清醒', "
            "busy: '看书', mood: '平静', location: '书房', cycle: None, presence: '阅读中', "
            "online_mode: 'online', conditions: [],}\n"
            "```"
        )
        parsed = StateMaintenance.parse_state_output(raw)
        self.assertEqual(parsed["energy"], 72)
        self.assertEqual(parsed["health"], "don't feel tired")
        self.assertIsNone(parsed["cycle"])

        # Truncated closing brace on role state also recovers cleanly
        truncated = encode(state_data(energy=66, busy="整理书桌"))[:-1]
        self.assertEqual(StateMaintenance.parse_state_output(truncated)["energy"], 66)

    async def test_model_wire_and_provider_salvage_background_and_flag_downgrade_while_keeping_chat_strict(self):
        # Background calendar_planning / role_state decode_text_response salvages SAP flaws
        for fmt in ("calendar_planning", "role_state"):
            wire = ModelWire([], (), {}, {}, output_format=fmt)
            draft, calls = decode_text_response("结果：\n```json\n{items: [],}\n```", wire)
            self.assertEqual(json.loads(draft.text), {"items": []})
            self.assertEqual(calls, ())

        # Conversation requires valid JSON. The existing unique-object extractor may strip prose.
        conv_wire = ModelWire([], (), {}, {}, output_format="conversation")
        with self.assertRaises(ValueError):
            decode_text_response('说明：{action:"text","text":"你好","claims":[{"id":"c1","kind":"subjective","statement":"你好","evidence":null}]}', conv_wire)

        # Provider sets response_format_downgraded=True when relay rejects response_format
        envelope = await self.envelope()
        request = replace(
            envelope.original,
            output_format="role_state",
            response_format="json_object",
            instruction="维护角色数据，只输出 JSON。",
        )

        async def reject_rf(payload, _tools):
            if "response_format" in payload:
                raise TypeError("unexpected keyword argument 'response_format'")
            return completion("好的：\n```json\n{energy: 80,}\n```")

        self.native.provider.client.state.behavior = reject_rf
        result = await self.native_model.generate(replace(envelope, original=request))
        self.assertEqual(result.status, "generated")
        self.assertTrue(result.response_format_downgraded)
        self.assertEqual(result.diagnostics.parse_state, "salvaged")
        self.assertEqual(json.loads(result.draft.text), {"energy": 80})


class CalendarBackgroundValidationRetryTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            planning_profile("primary", max_output_tokens=100),
            growth_progress_profile("primary", max_output_tokens=100),
        )
        self.registry = FieldRegistry(version="sap-planning-tests", fields=configuration_fields(self.profiles))

    async def ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, calendar_enabled=True, planning_enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "这是原角色，喜欢阅读也愿意休息。")
        app.calendar_planning.next_checks[context.key] = NOW + timedelta(days=1)
        return app, context, manager

    async def plan(self, app, context, *, slot="manual-day", mode="daily"):
        return await app.calendar_planning.run(
            context,
            app.state_maintenance.bindings[context.key][1],
            mode=mode,
            slot=slot,
        )

    async def test_planning_retries_once_with_error_feedback_on_schema_validation_failure(self):
        app, context, _ = await self.ready()
        seen_envelopes = []

        async def respond(envelope):
            seen_envelopes.append(envelope)
            if len(seen_envelopes) == 1:
                # Valid JSON object, but fails domain validation (negative minutes & bad timestamp)
                return answered(json.dumps({
                    "items": [{"title": "坏计划", "start": "not-a-time", "minutes": -10}],
                }, ensure_ascii=False))
            return answered(json.dumps({"items": [plan_item(self.clock.now())]}, ensure_ascii=False))

        self.model_behavior = respond
        result = await self.plan(app, context, slot="retry-schema-ok")

        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(result["saved"], 1)
        self.assertEqual(len(seen_envelopes), 2)
        # Static system instruction stays identical across retry; concise error feedback lives in user_instruction
        self.assertEqual(seen_envelopes[0].original.instruction, seen_envelopes[1].original.instruction)
        self.assertIn("校验错误", seen_envelopes[1].original.user_instruction)
        self.assertIn("no usable plan item", seen_envelopes[1].original.user_instruction)

        # Round 0 call was discarded with WIRE_DECODE and round 1 succeeded
        rows = self.runtime.read_all(
            "SELECT position, state FROM model_calls ORDER BY position", (),
        )
        self.assertEqual([(r["position"], r["state"]) for r in rows], [(0, "discarded"), (2, "generated")])

    async def test_planning_does_not_retry_when_sap_repairs_first_pass_cleanly(self):
        app, context, _ = await self.ready()
        valid = plan_item(self.clock.now())
        malformed_but_repairable = (
            "好的，今天这样安排：\n```json\n"
            f"{{items: [{{'title': '{valid['title']}', 'start': '{valid['start']}', 'minutes': '{valid['minutes']}',}},],}}\n"
            "```"
        )
        self.model_behavior = lambda env: asyncio.sleep(0, result=_downgraded_answer(malformed_but_repairable))
        result = await self.plan(app, context, slot="sap-no-retry")

        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(result["saved"], 1)
        self.assertEqual(len(self.called), 1)

    async def test_planning_downgraded_unparseable_retries_once_and_caps_strictly_at_one(self):
        app, context, _ = await self.ready()
        self.model_behavior = lambda env: asyncio.sleep(
            0, result=_downgraded_answer("Sorry, I cannot format JSON right now.")
        )
        result = await self.plan(app, context, slot="downgraded-cap-1")

        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["code"], "planning_output_invalid")
        # Strictly 1 initial attempt + 1 retry = 2 total calls
        self.assertEqual(len(self.called), 2)
        self.assertIn("校验错误", self.called[1].original.user_instruction)
        states = [row["state"] for row in self.runtime.read_all("SELECT state FROM model_calls ORDER BY position", ())]
        self.assertEqual(states, ["discarded", "discarded"])


class StateBackgroundValidationRetryTests(StateFixture, unittest.IsolatedAsyncioTestCase):
    async def ready(self):
        host, app, context, manager = self.setup_state()
        self.configure(manager, enabled=True)
        await self.start(host)
        app.state_maintenance.bind(context, "原角色人格提示")
        return host, app, context, manager

    async def test_state_maintenance_retries_once_on_schema_error_and_succeeds(self):
        _, app, context, _ = await self.ready()
        attempts = []

        async def respond(envelope):
            attempts.append(envelope)
            if len(attempts) == 1:
                # Valid JSON object, but missing required fields & energy out of range
                return answered(json.dumps({"energy": 999, "mood": "平静"}, ensure_ascii=False))
            return answered(encode(state_data(energy=77, busy="泡茶看书")))

        self.model_behavior = respond
        result = await app.state_maintenance.run(context, "原角色人格提示", "state-retry-ok")

        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 77)
        self.assertEqual(attempts[0].original.instruction, attempts[1].original.instruction)
        self.assertIn("校验错误", attempts[1].original.user_instruction)

    async def test_state_maintenance_does_not_retry_when_sap_repairs_first_pass_cleanly(self):
        _, app, context, _ = await self.ready()
        raw = (
            "当前状态：\n```json\n"
            "{energy: '68', hunger: '不饿', health: '良好', sleep: '清醒', "
            "busy: \"don't disturb\", mood: '平静', location: '客厅', cycle: None, "
            "presence: '读书中', online_mode: 'online', conditions: [],}\n"
            "```"
        )
        self.model_behavior = lambda env: asyncio.sleep(0, result=_downgraded_answer(raw))
        result = await app.state_maintenance.run(context, "原角色人格提示", "state-sap-ok")

        self.assertEqual(result["state"], "succeeded", result)
        self.assertEqual(len(self.called), 1)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 68)
        self.assertEqual(app.role_state.read(context)["values"]["busy"], "don't disturb")

    async def test_state_maintenance_downgraded_retry_caps_strictly_at_one_and_preserves_previous_state(self):
        _, app, context, _ = await self.ready()
        app.role_state.write(context, data=state_data(energy=55), expected_revision=0, operation_key="seed-cap")
        self.model_behavior = lambda env: asyncio.sleep(0, result=_downgraded_answer("not valid json at all"))

        result = await app.state_maintenance.run(context, "原角色人格提示", "state-downgraded-cap")

        self.assertEqual(result["state"], "failed")
        self.assertEqual(len(self.called), 2)
        self.assertEqual(app.role_state.read(context)["revision"], 1)
        self.assertEqual(app.role_state.read(context)["values"]["energy"], 55)

    async def test_strict_json_schema_without_downgrade_does_not_retry_while_downgraded_does(self):
        _, app, context, _ = await self.ready()
        schema_json = encode({"type": "object", "required": ["energy"], "properties": {"energy": {"type": "integer"}}})

        # Case 1: strict json_schema active (response_format_downgraded=False) -> NO retry
        def _run_for(task_id: str):
            from companion_v2.execution.models import Lane, TaskSpec, digest
            from companion_v2.execution.runner import TaskRun
            job = app.state_maintenance.prepare(context, "原角色人格提示", task_id)
            app.state_maintenance.pending[task_id] = job
            self.addCleanup(app.state_maintenance.pending.pop, task_id, None)
            app.tasks.submit(TaskSpec(
                task_id, context, "role.state.maintain", digest(job), task_id,
                job["at"], job["at"] + timedelta(minutes=3),
            )).unwrap()
            claim = app.tasks.claim_task(context, task_id).unwrap().claim
            app.tasks.begin(claim).unwrap()
            task = app.tasks.read(context, task_id).unwrap()
            return TaskRun(app.tasks, claim, task)

        def _always_fail_validator(_completion):
            raise BackgroundValidationError(ValueError("bad schema"), "energy missing", parsed_json=True)

        strict_req = PromptRequest(
            BackgroundPromptTrigger("strict-1", context.actor.principal, context.scope, self.clock.now()),
            "原角色人格提示",
            SealedForegroundContext((), (), ()),
            "只输出 JSON",
            context.role_binding,
            output_format="role_state",
            response_format="json_schema",
            response_schema_json=schema_json,
        )
        from companion_v2.execution.models import TaskResult
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered('{"wrong": 1}'))
        run1 = _run_for("strict-no-retry")
        with self.assertRaises(ValueError):
            await app.gateway.generate_with_validation_retry(
                run1,
                strict_req,
                _always_fail_validator,
                max_validation_retries=MAX_BACKGROUND_VALIDATION_RETRIES,
            )
        app.tasks.finish(run1.claim, TaskResult("failed")).unwrap()
        self.assertEqual(len(self.called), 1)

        # Case 2: json_schema requested, but provider downgraded -> retries ONCE
        self.called.clear()
        self.model_behavior = lambda env: asyncio.sleep(0, result=_downgraded_answer('{"wrong": 1}'))
        run2 = _run_for("strict-downgraded-retry")
        with self.assertRaises(ValueError):
            await app.gateway.generate_with_validation_retry(
                run2,
                replace(strict_req, event=BackgroundPromptTrigger(
                    "strict-2", context.actor.principal, context.scope, self.clock.now(),
                )),
                _always_fail_validator,
                max_validation_retries=MAX_BACKGROUND_VALIDATION_RETRIES,
            )
        app.tasks.finish(run2.claim, TaskResult("failed")).unwrap()
        self.assertEqual(len(self.called), 2)

    async def test_wire_level_downgraded_format_retry_counts_toward_single_retry_cap(self):
        _, app, context, _ = await self.ready()
        calls = []

        async def respond(envelope):
            calls.append(envelope)
            if len(calls) == 1:
                return ProviderResponse(
                    "unknown",
                    usage=Amount(12, 30),
                    failure=ModelFailure.WIRE_DECODE,
                    receipt_ref="wire-bad-1",
                    response_format_downgraded=True,
                )
            # Second attempt returns schema-invalid JSON; MUST NOT trigger a 3rd call!
            return _downgraded_answer('{"energy": 999}')

        self.model_behavior = respond
        result = await app.state_maintenance.run(context, "原角色人格提示", "wire-plus-domain-cap")

        self.assertEqual(result["state"], "failed")
        self.assertEqual(len(calls), 2)
        self.assertIn("校验错误", calls[1].original.user_instruction)

    async def test_interactive_foreground_chat_is_strictly_forbidden_from_validation_retry(self):
        _, app, context, _ = await self.ready()
        from companion_v2.execution.models import Lane, TaskSpec, digest
        from companion_v2.execution.runner import TaskRun

        job = app.state_maintenance.prepare(context, "原角色人格提示", "guard-check")
        app.state_maintenance.pending["guard-check"] = job
        self.addCleanup(app.state_maintenance.pending.pop, "guard-check", None)
        app.tasks.submit(TaskSpec(
            "guard-check", context, "role.state.maintain", digest(job), "guard-check",
            job["at"], job["at"] + timedelta(minutes=3),
        )).unwrap()
        claim = app.tasks.claim_task(context, "guard-check").unwrap().claim
        app.tasks.begin(claim).unwrap()
        bg_run = TaskRun(app.tasks, claim, app.tasks.read(context, "guard-check").unwrap())

        # Conversation output_format is hard-rejected
        conv_req = PromptRequest(
            BackgroundPromptTrigger("conv-reject", context.actor.principal, context.scope, self.clock.now()),
            "原角色人格提示",
            SealedForegroundContext((), (), ()),
            "聊天",
            context.role_binding,
            output_format="conversation",
            response_format="text",
        )
        with self.assertRaises(ValueError):
            await app.gateway.generate_with_validation_retry(bg_run, conv_req, lambda c: c)

        # max_validation_retries > 1 is hard-rejected
        bg_req = PromptRequest(
            BackgroundPromptTrigger("cap-reject", context.actor.principal, context.scope, self.clock.now()),
            "原角色人格提示",
            SealedForegroundContext((), (), ()),
            "状态",
            context.role_binding,
            output_format="role_state",
            response_format="json_object",
        )
        with self.assertRaises(ValueError):
            await app.gateway.generate_with_validation_retry(bg_run, bg_req, lambda c: c, max_validation_retries=2)

        # Verify foreground generation & core_reply modules never call generate_with_validation_retry
        foreground_paths = [
            REPO_ROOT / "companion_v2" / "conversation" / "generation.py",
            *sorted((REPO_ROOT / "astrbot_host").glob("core_reply*.py")),
        ]
        for path in foreground_paths:
            source = path.read_text(encoding="utf-8-sig")
            self.assertNotIn(
                "generate_with_validation_retry",
                source,
                f"interactive foreground module must not use background validation retry: {path.name}",
            )


class CompanionV2PurityTests(unittest.TestCase):
    def test_sap_module_and_modified_companion_v2_files_have_zero_host_imports(self):
        checked_files = (
            "companion_v2/execution/sap_json_repair.py",
            "companion_v2/persona_craft/json_extract.py",
            "companion_v2/agenda/planning_output.py",
            "companion_v2/agenda/planning.py",
            "companion_v2/role_work/state/maintenance.py",
            "companion_v2/model_gateway/models.py",
            "companion_v2/model_gateway/service.py",
            "companion_v2/adapters/astrbot/model_wire.py",
            "companion_v2/adapters/astrbot/provider.py",
        )
        for rel in checked_files:
            path = REPO_ROOT / rel
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name == "astrbot"
                            or alias.name.startswith("astrbot.")
                            or alias.name == "astrbot_host"
                            or alias.name.startswith("astrbot_host."),
                            f"forbidden host import {alias.name!r} in {rel}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module == "astrbot"
                        or node.module.startswith("astrbot.")
                        or node.module == "astrbot_host"
                        or node.module.startswith("astrbot_host."),
                        f"forbidden host import {node.module!r} in {rel}",
                    )

        # sap_json_repair.py must use strictly Python stdlib (zero third-party deps)
        sap_path = REPO_ROOT / "companion_v2" / "execution" / "sap_json_repair.py"
        sap_tree = ast.parse(sap_path.read_text(encoding="utf-8-sig"), filename=str(sap_path))
        stdlib = sys.stdlib_module_names
        for node in ast.walk(sap_tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    self.assertIn(top, stdlib, f"non-stdlib import {alias.name!r} in sap_json_repair.py")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                self.assertIn(top, stdlib, f"non-stdlib import {node.module!r} in sap_json_repair.py")


if __name__ == "__main__":
    unittest.main()
