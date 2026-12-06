"""Regression tests for group participation tool omission and pre-seal Laya style narrowing."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_context import (
    _window_static_contract_features,
    build_core_reply_prompt,
    has_narrow_expression_style_candidates,
)
from astrbot_host.core_reply_decision import (
    build_lightweight_pre_gate_prompt,
    extract_style_laya_decision,
    group_admission_pre_gate_active,
    group_admission_settled,
    parse_lightweight_pre_gate_decision,
    prepare_core_reply_decision,
)
from astrbot_host.core_reply_perception import (
    _compact_group_participation_hint,
    _group_participation_hint,
    build_static_contract,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_telemetry import _request_signature
from astrbot_host.core_reply_tools import (
    LEAN_GROUP_INSTRUCTION,
    LEAN_GROUP_SETTLED_INSTRUCTION,
    close_core_reply_tools,
    inject_core_reply_tools,
    native_tool_name,
)
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.conversation.participation_prompts import (
    STATIC_GROUP_PARTICIPATION_RULES,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
)
from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, configuration_fields, target_for
from companion_v2.decision.contract import CONFIGURABLE_DECISION_FIELDS
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import digest, encode, stamp
from companion_v2.expression.configuration import (
    ExpressionConfigurationOwner,
    ExpressionLearningSettings,
    GROUP as EXPR_GROUP,
    configuration_fields as expression_fields,
    target_for as expression_target_for,
)
from companion_v2.foundation.refs import ScopeKind
from tests.group_host_support import GroupFixture, group_config
from tests.test_main_no_reply import ENTRY


def laya_result(overrides=None):
    values = {
        "turn_state": "complete",
        "action": "reply",
        "reply_intent": "answer",
        "reply_style": "normal",
        "reply_form": "text",
        "segment_mode": "single",
        "tool_need": "none",
        **(overrides or {}),
    }
    return {
        "answers": {key: {"type": "choice", "choice": value} for key, value in values.items() if key != "reason_codes"},
        "model": "multilingual",
        "usage": {"input_tokens": 12, "output_tokens": 7},
    }


CHOOSE_TOOL_NAME = native_tool_name("group.participation.choose")


def _extract_context_payload(request) -> dict:
    for part in getattr(request, "extra_user_content_parts", ()) or ():
        text = getattr(part, "text", "")
        if isinstance(text, str) and text.startswith("<companion_v2_context>"):
            raw = text.removeprefix("<companion_v2_context>").removesuffix("</companion_v2_context>").strip()
            return json.loads(raw)
    return {}


class LightweightPreGateParserTests(unittest.TestCase):
    def test_parses_compact_and_fenced_json_and_rejects_invalid_actions(self):
        self.assertEqual(parse_lightweight_pre_gate_decision({"action": "reply"}), {"action": "reply"})
        self.assertEqual(
            parse_lightweight_pre_gate_decision('```json\n{"action":"interject","reply_style":"brief"}\n```'),
            {"action": "interject", "reply_style": "brief"},
        )
        self.assertEqual(parse_lightweight_pre_gate_decision({"mode": "skip"}), {"action": "silent"})
        self.assertEqual(parse_lightweight_pre_gate_decision({"mode": "reply"}), {"action": "reply"})
        self.assertIsNone(parse_lightweight_pre_gate_decision({"action": "unknown_action"}))
        self.assertIsNone(parse_lightweight_pre_gate_decision("not json at all"))
        self.assertIsNone(parse_lightweight_pre_gate_decision({"status": "failed", "decision": {"action": "reply"}}))

    def test_pre_gate_prompt_stays_compact_and_json_bounded(self):
        prompt = build_lightweight_pre_gate_prompt({
            "user_text": "大家周末有空吗？",
            "candidate_reason": "question",
            "speaker_id": "200",
            "group_participation_policy": {"question_enabled": True, "interjection_enabled": False},
            "recent_group_messages": [{"speaker_id": "201", "text": "周末去公园"}],
        })
        self.assertIn("reply|interject|clarify|wait|silent", prompt)
        self.assertIn("大家周末有空吗", prompt)
        self.assertLess(len(prompt), 1200)


class ExpressionStyleNarrowingUnitTests(unittest.TestCase):
    @staticmethod
    def _rule_contribution(signal_id: str, *, intent: str, proposal: str):
        payload = json.dumps({
            "signal_id": signal_id,
            "basis": "adopted_dialogue_expression",
            "dimension": "diction",
            "proposal": proposal,
            "applicability": {
                "channels": ["private", "group"],
                "relationship_stages": ["any"],
                "emotion_gates": ["any"],
                "intent": intent,
                "keywords": [],
            },
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return ContextContribution(
            "expression-style:" + signal_id,
            "role.expression",
            "expression_style_rule",
            ContributionState.READY,
            payload,
        )

    def _build_prompt_with_rules(self, laya_decision):
        rules = (
            self._rule_contribution("sig-comfort", intent="comfort", proposal="温柔安抚并轻拍一下"),
            self._rule_contribution("sig-play", intent="play", proposal="用俏皮反问调侃收尾"),
            self._rule_contribution("sig-question", intent="question", proposal="先给结论再简短补充"),
        )
        summary = ContextContribution(
            "expression-style-context",
            "role.expression",
            "expression_style_context",
            ContributionState.READY,
            json.dumps({
                "context_at": "2026-11-21T12:00:00+00:00",
                "rules_available": 3,
                "rules_injected": 0,
                "selection_partial": True,
                "learning_mode": "balanced",
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        policy = ExpressionLearningSettings.from_values({
            "private_application_enabled": True,
            "group_application_enabled": True,
            "rules_per_turn": 2,
        })

        class _StubStyleOwner:
            def capture(self, _ctx, _at, *, policy=None):
                return {
                    "state": "ready",
                    "references": [{"signal_id": f"sig-{name}", "run_id": "run-1"}
                                   for name in ("comfort", "play", "question")],
                    "rules_per_turn": 2,
                }

            def contributions(self, _snap, _ctx, _at, *, policy=None, on_injection=None, candidate_pool=False):
                if candidate_pool:
                    return (summary, *rules)
                if on_injection is not None:
                    on_injection(("sig-comfort", "sig-play"))
                return (summary, rules[0], rules[1])

        messages = NS(
            role_profile_context=None,
            acquaintance=NS(card_contribution=lambda *_args, **_kwargs: None),
            knowledge=None,
            proactive_inspirations=None,
            relationship_profile_context=None,
            memory_context=None,
            relationship_context=None,
            life_context=None,
            role_growth_context=None,
            role_self_review_context=None,
            open_items_context=None,
            role_state_context=None,
            expression_style_context=_StubStyleOwner(),
            cross_window_context=None,
            sent_messages=None,
        )
        application = NS(
            messages=messages,
            runtime=None,
            tools=NS(group_participation=None),
            router=NS(profiles={}),
            reply_settings=NS(snapshot=lambda *_args, **_kwargs: NS(values={
                "reply.style_prompt": "",
                "reply.prompt_style_mode": "balanced",
                "reply.enable_humanized_expression": False,
                "reply.humanized_expression_prompt": "",
            })),
            perception_settings=NS(capture=lambda _ctx, _at: {"settings": {
                "guidance": "", "calendar_timezone": "Asia/Shanghai", "calendar_enabled": False,
                "health_enabled": False, "platform_enabled": False, "model_route_enabled": False,
                "configured_modalities_enabled": False,
            }}),
            background_history=None,
            memory=None,
        )
        context = NS(
            scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="u-1", installation_id="inst",
                     platform="onebot", bot_id="bot-1", account_id="100",
                     conversation_id="conv-1", session_id="sess-1"),
            key="priv:u-1",
            actor=NS(principal=NS(native_account_id="200"), subject=NS(subject_id="sub-200")),
            role_binding=NS(role=NS(subject_id="role-1")),
        )
        native_input = NS(text="测试输入", event_id="evt-style-1",
                          at=datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc))
        with patch("companion_v2.expression.configuration.read_settings", return_value=policy):
            return build_core_reply_prompt(
                application, context, native_input,
                at=datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc),
                laya_decision=laya_decision,
            )

    def test_narrows_rules_by_reply_intent_and_reply_style_and_falls_back_when_unavailable(self):
        # Answer intent surfaces sig-question (3rd in rotation) and drops comfort/play.
        answer_prompt = self._build_prompt_with_rules({"reply_intent": "answer", "reply_style": "normal"})
        self.assertEqual(answer_prompt.expression_signal_ids, ("sig-question",))
        self.assertIn("sig-question", answer_prompt.context_instruction)
        self.assertNotIn("sig-comfort", answer_prompt.context_instruction)
        self.assertNotIn("sig-play", answer_prompt.context_instruction)
        expr_block = next(b for b in answer_prompt.context_blocks if b.get("title") == "表达习惯参考")
        ctx_material = next(m["content"] for m in expr_block["materials"] if m["kind"] == "expression_style_context")
        self.assertEqual(ctx_material["rules_injected"], 1)
        self.assertTrue(ctx_material["selection_partial"])

        # Playful reply_style unlocks play/tease rules even under summarize intent.
        playful_prompt = self._build_prompt_with_rules({
            "status": "ok",
            "decision": {"reply_intent": "summarize", "reply_style": "playful"},
            "enabled_fields": {"reply_intent": True, "reply_style": True},
        })
        self.assertEqual(playful_prompt.expression_signal_ids, ("sig-play",))
        self.assertIn("sig-play", playful_prompt.context_instruction)
        self.assertNotIn("sig-comfort", playful_prompt.context_instruction)

        # Zero matching rules omits the entire expression_style block cleanly.
        empty_prompt = self._build_prompt_with_rules({"reply_intent": "summarize", "reply_style": "serious"})
        self.assertEqual(empty_prompt.expression_signal_ids, ())
        self.assertNotIn("expression_style", empty_prompt.sections)
        self.assertNotIn("表达习惯参考", empty_prompt.context_instruction)

        # Disabled/unavailable Laya preserves original rotation fallback.
        for unavailable in (None, {"status": "skipped", "reason": "laya_disabled"}, {"status": "failed"}):
            with self.subTest(unavailable=unavailable):
                fallback_prompt = self._build_prompt_with_rules(unavailable)
                self.assertEqual(fallback_prompt.expression_signal_ids, ("sig-comfort", "sig-play"))
                self.assertNotIn("sig-question", fallback_prompt.context_instruction)

    def test_extract_style_laya_decision_respects_enabled_fields(self):
        self.assertIsNone(extract_style_laya_decision({
            "status": "ok",
            "decision": {"reply_intent": "comfort", "reply_style": "playful"},
            "enabled_fields": {"reply_intent": False, "reply_style": False},
        }))
        self.assertEqual(extract_style_laya_decision({
            "status": "ok",
            "decision": {"reply_intent": "comfort", "reply_style": "playful"},
            "enabled_fields": {"reply_intent": False, "reply_style": True},
        }), {"reply_style": "playful"})


class GroupToolOmissionAndPreSealIntegrationTests(GroupFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = self.make_controller(group_config(group_delivery_mode="onebot_group"))
        self.app = await self.start_host()
        self.addAsyncCleanup(close_core_reply_tools, self.app)
        self.plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        self.plugin.staging = self.controller
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        self.enabled, self.prediction, self.calls = True, laya_result(), []

        def resolver(context):
            store = LayaSettingsStore(
                self.root / "decision-config",
                context.scope.native_scope_id,
                context.role_binding.role.subject_id,
            )
            store.update(store.raw()["revision"], {
                "enabled": self.enabled,
                "decision_fields": self.fields,
                "turn_intent_bundle_enabled": False,
            })
            return LayaDecisionService(
                store, runtime=self.app.runtime, origin_key=context.key, client_factory=LayaDecisionClient,
            )

        self.app.attach_laya_decision(resolver)

        def predict(state, questions):
            self.calls.append((json.loads(state)["facts"], deepcopy(questions)))
            if isinstance(self.prediction, Exception):
                raise self.prediction
            return self.prediction

        cuda_available = patch("astrbot_host.laya_client._cuda_available", return_value=True)
        cuda_available.start()
        self.addCleanup(cuda_available.stop)
        mocked = patch("astrbot_host.laya_client._local_predict", side_effect=predict)
        mocked.start()
        self.addCleanup(mocked.stop)

        self.group_context = (
            await self.controller.observe_group_early(self.group_event(identifier="setup-group-align"))
        ).unwrap()
        self._write_reply_settings(self.group_context, group_wakeup_question_enabled=True)

    def _write_reply_settings(self, context, **changes):
        common = self.controller.settings.common
        fields = configuration_fields(common.segmentation, common.streaming, common.policy.part_gap_seconds)
        owner, target = ReplyConfigurationOwner(self.app.runtime), target_for(context)
        owner.write(
            target, fields,
            changes={"conversation.presentation." + key: value for key, value in changes.items()},
            reset=(), expected_revision=owner.read(target, fields).revision,
            observed_at=self.clock.now(),
        )

    async def _flush(self):
        observer = self.controller.session.core_reply_observations
        while observer._pending:
            await asyncio.gather(*tuple(observer._pending), return_exceptions=False)

    def _incoming_group(self, identifier: str, text: str, *, mention=False, reply_to_bot=False, sender="200"):
        event = self.group_event(identifier=identifier, text=text, sender=sender)
        event.is_wake = event.is_at_or_wake_command = False
        if mention:
            event.message_obj.message.insert(0, NS(type="At", qq="100"))
        if reply_to_bot:
            event.message_obj.message.insert(0, NS(type="Reply", id="bot-msg-1", sender_id="100"))
        return event

    async def _run_full_request(self, event):
        await self.plugin.receive_companion_message(event)
        await self._flush()
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = core["prepared"] if isinstance(core, dict) else None
        req = NS(
            model="test-model",
            system_prompt="固定群聊人格设定。",
            prompt=getattr(event, "message_str", getattr(event, "text", "")),
            contexts=[],
            func_tool=None,
            extra_user_content_parts=[],
        )
        if prepared is not None and not (prepared.get("laya_decision") or {}).get("suppress_reply"):
            await self.plugin.prepare_companion_core_request(event, req)
        return prepared, req

    def _seed_adopted_style_rules(self, context, rules: list[tuple[str, str, str]]):
        """Insert adopted self-contained shared-pack rules for ``context``."""
        channel = context.scope.kind.value
        owner = digest(self.app.expression_samples.role_owner(context))
        scope = digest(context.scope)
        now_s = stamp(self.clock.now())
        run_id = f"expression-run:shared:{channel}:{digest([owner, scope, now_s])[:8]}"
        sample = {
            "version": "expression.sample.v1",
            "source_kind": "shared_pack",
            "opened_at": now_s,
            "closed_at": now_s,
            "handles": [],
            "characters": 0,
        }
        with self.app.runtime.transaction() as connection:
            connection.execute(
                """INSERT INTO expression_style_runs VALUES
                (?, ?, ?, ?, ?, '测试风格包', 'pending', ?, NULL)""",
                (run_id, owner, scope, encode(sample), digest(encode(sample)), now_s),
            )
            for index, (signal_id, intent, proposal) in enumerate(rules):
                applicability = json.dumps({
                    "channels": [channel],
                    "relationship_stages": ["any"],
                    "emotion_gates": ["any"],
                    "intent": intent,
                    "keywords": [],
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                connection.execute(
                    """INSERT INTO expression_style_signals
                    (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, confidence,
                     evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal,
                     applicability_json)
                    VALUES (?, ?, ?, ?, 'diction', ?, ?, 0.85, '[]', 'adopted', ?, ?, 'operator', 'adopt', ?, ?)""",
                    (signal_id, run_id, owner, scope, f"观察-{intent}", proposal,
                     now_s, now_s, index, applicability),
                )
        expr_owner = ExpressionConfigurationOwner(self.app.runtime)
        expr_target = expression_target_for(context)
        expr_fields = expression_fields()
        snap = expr_owner.read(expr_target, expr_fields)
        expr_owner.write(
            expr_target, expr_fields,
            changes={
                EXPR_GROUP + ".private_application_enabled": True,
                EXPR_GROUP + ".group_application_enabled": True,
                EXPR_GROUP + ".rules_per_turn": 2,
            },
            reset=(), expected_revision=snap.revision, observed_at=self.clock.now(),
        )

    async def test_group_tool_omitted_when_laya_settles_and_preserved_when_undecided(self):
        # 1. Laya settles reply -> group.participation.choose omitted in full/standard/lean.
        for profile in ("full", "standard", "lean"):
            with self.subTest(settled_profile=profile):
                self._write_reply_settings(self.group_context, group_tool_profile=profile)
                self.enabled = True
                self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
                self.prediction = laya_result({"action": "reply", "reply_style": "brief"})
                event = self._incoming_group(f"settled-{profile}", "谁知道如何修复这个错误？")
                prepared, req = await self._run_full_request(event)
                self.assertTrue(group_admission_settled(prepared))
                self.assertEqual(prepared["laya_decision"]["admission_settled_by"], "laya")
                names = [tool.name for tool in req.func_tool.tools]
                self.assertNotIn(CHOOSE_TOOL_NAME, names)
                self.assertIn(STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED, req.system_prompt)
                self.assertNotIn("choose(mode=skip)", req.system_prompt)
                if profile == "lean":
                    self.assertIn(LEAN_GROUP_SETTLED_INSTRUCTION, req.system_prompt)
                    self.assertNotIn(LEAN_GROUP_INSTRUCTION, req.system_prompt)
                ctx_payload = _extract_context_payload(req)
                self.assertTrue(ctx_payload["group_participation_hint"]["admission_settled"])
                self.assertEqual(ctx_payload["group_participation_hint"]["settled_action"], "reply")
                self.clock.advance(timedelta(minutes=5))

        # 2. Laya disabled -> undecided -> group.participation.choose MUST be preserved.
        self._write_reply_settings(self.group_context, group_tool_profile="lean")
        self.enabled = False
        event_off = self._incoming_group("undecided-laya-off", "谁知道如何修复这个错误？")
        prepared_off, req_off = await self._run_full_request(event_off)
        self.assertFalse(group_admission_settled(prepared_off))
        names_off = [tool.name for tool in req_off.func_tool.tools]
        self.assertIn(CHOOSE_TOOL_NAME, names_off)
        self.assertIn(STATIC_GROUP_PARTICIPATION_RULES, req_off.system_prompt)
        self.assertIn(LEAN_GROUP_INSTRUCTION, req_off.system_prompt)
        self.clock.advance(timedelta(minutes=5))

        # 3. Laya enabled but action field disabled -> undecided -> tool preserved.
        self.enabled = True
        self.fields = {**dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True), "action": False}
        self.prediction = laya_result({"action": "silent", "reply_style": "brief"})
        event_no_action = self._incoming_group("undecided-action-off", "谁知道如何修复这个错误？")
        prepared_na, req_na = await self._run_full_request(event_no_action)
        self.assertFalse(group_admission_settled(prepared_na))
        self.assertIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_na.func_tool.tools])
        self.clock.advance(timedelta(minutes=5))

        # 4. Laya enabled with action=True, transient failure -> tool preserved as fallback,
        #    while compact hint carries choose_skip_fallback=True.
        self.enabled = True
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        self.prediction = RuntimeError("transient backend failure")
        event_fail = self._incoming_group("undecided-laya-fail", "谁知道如何修复这个错误？")
        prepared_fail, req_fail = await self._run_full_request(event_fail)
        self.assertFalse(group_admission_settled(prepared_fail))
        self.assertEqual(prepared_fail["laya_decision"]["status"], "failed")
        self.assertIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_fail.func_tool.tools])
        fail_payload = _extract_context_payload(req_fail)
        self.assertTrue(fail_payload["group_participation_hint"].get("choose_skip_fallback"))

    async def test_lightweight_pre_gate_fallback_settles_when_laya_off_and_never_blocks_mention(self):
        self.enabled = False
        self._write_reply_settings(self.group_context, group_tool_profile="standard")
        gate_calls = []

        class _StubPreGate:
            def __init__(self, reply_value):
                self.reply_value = reply_value

            async def decide(self, facts):
                gate_calls.append(facts)
                return self.reply_value

        # 1. Pre-gate returns reply -> settles admission & omits group.participation.choose.
        self.app.group_pre_gate_resolver = lambda _ctx: _StubPreGate('```json\n{"action":"reply"}\n```')
        event_reply = self._incoming_group("pregate-reply", "谁知道如何修复这个错误？")
        prepared_reply, req_reply = await self._run_full_request(event_reply)
        self.assertEqual(len(gate_calls), 1)
        self.assertTrue(group_admission_settled(prepared_reply))
        self.assertEqual(prepared_reply["laya_decision"]["admission_settled_by"], "lightweight_pre_gate")
        self.assertNotIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_reply.func_tool.tools])
        self.clock.advance(timedelta(seconds=2))

        # 2. Pre-gate returns silent -> suppresses non-@ turn cleanly.
        self.app.group_pre_gate_resolver = lambda _ctx: _StubPreGate({"action": "silent"})
        event_silent = self._incoming_group("pregate-silent", "谁知道如何修复这个错误？")
        prepared_silent, _ = await self._run_full_request(event_silent)
        self.assertTrue(prepared_silent["laya_decision"]["suppress_reply"])
        self.assertTrue(event_silent.call_llm)
        self.clock.advance(timedelta(seconds=2))

        # 3. Explicit @mention MUST NEVER invoke pre-gate or be suppressed.
        before_mention = len(gate_calls)
        event_mention = self._incoming_group("pregate-mention", "帮我看下这个", mention=True)
        prepared_mention, req_mention = await self._run_full_request(event_mention)
        self.assertEqual(len(gate_calls), before_mention)
        self.assertFalse(prepared_mention["laya_decision"]["suppress_reply"])
        self.assertTrue(event_mention.is_at_or_wake_command)
        self.assertTrue(group_admission_settled(prepared_mention))
        self.assertNotIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_mention.func_tool.tools])
        self.clock.advance(timedelta(seconds=2))

        # 4. Reply-to-bot MUST NEVER invoke pre-gate or be suppressed.
        before_quote = len(gate_calls)
        event_quote = self._incoming_group("pregate-quote", "继续讲讲", reply_to_bot=True)
        prepared_quote, req_quote = await self._run_full_request(event_quote)
        self.assertEqual(len(gate_calls), before_quote)
        self.assertFalse(prepared_quote["laya_decision"]["suppress_reply"])
        self.assertTrue(event_quote.is_at_or_wake_command)
        self.assertTrue(group_admission_settled(prepared_quote))
        self.assertNotIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_quote.func_tool.tools])
        self.clock.advance(timedelta(seconds=2))

        # 5. Pre-gate failure/garbage fails open and preserves group.participation.choose.
        self.app.group_pre_gate_resolver = lambda _ctx: _StubPreGate("garbage output")
        event_bad = self._incoming_group("pregate-garbage", "谁知道如何修复这个错误？")
        prepared_bad, req_bad = await self._run_full_request(event_bad)
        self.assertFalse(prepared_bad["laya_decision"]["suppress_reply"])
        self.assertFalse(group_admission_settled(prepared_bad))
        self.assertIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_bad.func_tool.tools])

    async def test_kv_cache_prefix_invariant_across_settled_mention_quote_and_fallback_turns(self):
        self._write_reply_settings(self.group_context, group_tool_profile="lean")
        self.enabled = True
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)

        # Turn 1: non-@ Laya reply
        self.prediction = laya_result({"action": "reply", "reply_intent": "answer"})
        _, req_reply = await self._run_full_request(self._incoming_group("kv-1", "谁知道如何修复这个错误？"))
        self.clock.advance(timedelta(seconds=2))

        # Turn 2: explicit @mention (even if Laya prediction is silent, @mention never suppressed)
        self.prediction = laya_result({"action": "silent"})
        prepared_mention, req_mention = await self._run_full_request(
            self._incoming_group("kv-2", "帮我看看", mention=True))
        self.assertFalse(prepared_mention["laya_decision"]["suppress_reply"])
        self.clock.advance(timedelta(seconds=2))

        # Turn 3: reply-to-bot (never suppressed)
        self.prediction = laya_result({"action": "silent"})
        prepared_quote, req_quote = await self._run_full_request(
            self._incoming_group("kv-3", "继续说", reply_to_bot=True))
        self.assertFalse(prepared_quote["laya_decision"]["suppress_reply"])
        self.clock.advance(timedelta(seconds=2))

        # Turn 4: non-@ Laya interject
        self.prediction = laya_result({"action": "interject", "reply_style": "playful"})
        _, req_interject = await self._run_full_request(self._incoming_group("kv-4", "谁知道如何修复这个错误？"))
        self.clock.advance(timedelta(seconds=2))

        # Turn 5: rare transient Laya failure fallback
        self.prediction = RuntimeError("timeout")
        _, req_fallback = await self._run_full_request(self._incoming_group("kv-5", "谁知道如何修复这个错误？"))

        sigs = [_request_signature(req) for req in (req_reply, req_mention, req_quote, req_interject, req_fallback)]
        # Static system_prompt hash MUST stay 100% byte-identical across EVERY turn including fallback!
        self.assertEqual(len({sig["system_hash"] for sig in sigs}), 1)
        # Settled turns (non-@ reply, @mention, reply-to-bot, interject) share an identical tools_hash
        # without group.participation.choose.
        settled_tool_hashes = {sig["tools_hash"] for sig in sigs[:4]}
        self.assertEqual(len(settled_tool_hashes), 1)
        for req in (req_reply, req_mention, req_quote, req_interject):
            self.assertNotIn(CHOOSE_TOOL_NAME, [tool.name for tool in req.func_tool.tools])
        # Rare failure fallback re-mounts group.participation.choose safely without mutating system_prompt.
        self.assertIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_fallback.func_tool.tools])
        self.assertEqual(req_reply.system_prompt, req_fallback.system_prompt)
        # Omitting group.participation.choose measurably shrinks serialized tool schema size & token estimate.
        self.assertLess(sigs[0]["tool_bytes"], sigs[4]["tool_bytes"])
        self.assertLess(sigs[0]["tool_est_tokens"], sigs[4]["tool_est_tokens"])

        # When Laya is disabled (no pre-gate), tools_hash and system_hash stay invariant across
        # non-@, @mention, and reply-to-bot turns with group.participation.choose preserved.
        self.enabled = False
        self.clock.advance(timedelta(minutes=5))
        _, req_off_q = await self._run_full_request(self._incoming_group("kv-off-1", "谁知道如何修复这个错误？"))
        self.clock.advance(timedelta(minutes=5))
        _, req_off_at = await self._run_full_request(self._incoming_group("kv-off-2", "帮我看看", mention=True))
        self.clock.advance(timedelta(minutes=5))
        _, req_off_qt = await self._run_full_request(self._incoming_group("kv-off-3", "继续讲", reply_to_bot=True))
        off_sigs = [_request_signature(req) for req in (req_off_q, req_off_at, req_off_qt)]
        self.assertEqual(len({sig["system_hash"] for sig in off_sigs}), 1)
        self.assertEqual(len({sig["tools_hash"] for sig in off_sigs}), 1)
        for req in (req_off_q, req_off_at, req_off_qt):
            self.assertIn(CHOOSE_TOOL_NAME, [tool.name for tool in req.func_tool.tools])

    async def test_preseal_laya_narrows_group_and_private_expression_style_without_double_call(self):
        # 1. Group non-@ turn with narrow-intent style rules:
        #    Laya runs ONCE, narrows expression_style BEFORE sealing, AND settles group admission.
        self._seed_adopted_style_rules(self.group_context, [
            ("grp-sig-comfort", "comfort", "温和安慰群友"),
            ("grp-sig-play", "play", "轻松玩梗调侃"),
            ("grp-sig-question", "question", "直接分点解答问题"),
        ])
        self.assertTrue(has_narrow_expression_style_candidates(
            self.app, self.group_context, self.clock.now()))
        self.calls.clear()
        self.enabled = True
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        self.prediction = laya_result({"action": "reply", "reply_intent": "answer", "reply_style": "normal"})
        event_group = self._incoming_group("preseal-group-answer", "谁知道如何修复这个错误？")
        prepared_group, req_group = await self._run_full_request(event_group)
        # Exactly ONE Laya call for BOTH pre-seal style narrowing AND group admission!
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(prepared_group["expression_signal_ids"], ("grp-sig-question",))
        self.assertIn("grp-sig-question", prepared_group["prompt_instruction"])
        self.assertNotIn("grp-sig-comfort", prepared_group["prompt_instruction"])
        self.assertNotIn("grp-sig-play", prepared_group["prompt_instruction"])
        self.assertTrue(group_admission_settled(prepared_group))
        self.assertNotIn(CHOOSE_TOOL_NAME, [tool.name for tool in req_group.func_tool.tools])
        self.clock.advance(timedelta(seconds=2))

        # 2. Group @mention turn with narrow-intent style rules:
        #    Runs lightweight 2-head reply_intent/reply_style ONLY (no action head!),
        #    narrows style rules cleanly, and NEVER suppresses @mention even if mock says action=silent.
        self.calls.clear()
        self.prediction = laya_result({"action": "silent", "reply_intent": "comfort", "reply_style": "brief"})
        event_mention = self._incoming_group("preseal-group-mention", "今天好累啊", mention=True)
        prepared_mention, req_mention = await self._run_full_request(event_mention)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(set(self.calls[0][1]), {"reply_intent", "reply_style"})
        self.assertFalse(prepared_mention["laya_decision"]["suppress_reply"])
        self.assertEqual(prepared_mention["laya_decision"]["reason"], "explicit_mention")
        self.assertEqual(prepared_mention["expression_signal_ids"], ("grp-sig-comfort",))
        self.assertIn("grp-sig-comfort", prepared_mention["prompt_instruction"])
        self.assertNotIn("grp-sig-question", prepared_mention["prompt_instruction"])
        self.assertEqual(req_group.system_prompt, req_mention.system_prompt)
        self.clock.advance(timedelta(seconds=2))

        # 3. Private chat turn with narrow-intent style rules:
        #    Runs lightweight 2-head reply_intent/reply_style ONLY (no action head!),
        #    narrows style rules BEFORE sealing, and never suppresses private replies.
        private_event_init = self.event(identifier="priv-style-init", text="你好")
        priv_prepared_init = (await self.controller.prepare_core_reply(private_event_init)).unwrap()
        await self._flush()
        priv_ctx = priv_prepared_init["context"]
        self._seed_adopted_style_rules(priv_ctx, [
            ("priv-sig-comfort", "comfort", "私聊轻声安抚"),
            ("priv-sig-play", "play", "私聊俏皮打趣"),
            ("priv-sig-question", "question", "私聊直给答案"),
        ])
        self.calls.clear()
        self.prediction = laya_result({"action": "silent", "reply_intent": "comfort", "reply_style": "brief"})
        self.clock.advance(timedelta(seconds=2))
        private_event = self.event(identifier="priv-style-comfort", text="今天有点难过")
        prepared_priv, req_priv = await self._run_full_request(private_event)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(set(self.calls[0][1]), {"reply_intent", "reply_style"})
        self.assertFalse(prepared_priv["laya_decision"]["suppress_reply"])
        self.assertEqual(prepared_priv["laya_decision"]["reason"], "private_default_reply")
        self.assertEqual(prepared_priv["expression_signal_ids"], ("priv-sig-comfort",))
        self.assertIn("priv-sig-comfort", prepared_priv["prompt_instruction"])
        self.assertNotIn("priv-sig-play", prepared_priv["prompt_instruction"])
        self.assertNotIn("priv-sig-question", prepared_priv["prompt_instruction"])

        # 4. Private turn when Laya yields zero matching rules keeps static system_prompt byte-identical.
        self.calls.clear()
        self.prediction = laya_result({"reply_intent": "summarize", "reply_style": "serious"})
        self.clock.advance(timedelta(seconds=2))
        private_event_none = self.event(identifier="priv-style-none", text="帮我总结一下")
        prepared_none, req_none = await self._run_full_request(private_event_none)
        self.assertEqual(prepared_none["expression_signal_ids"], ())
        self.assertNotIn("expression_style", prepared_none["context_sections"])
        self.assertEqual(
            _request_signature(req_priv)["system_hash"],
            _request_signature(req_none)["system_hash"],
        )

    async def test_any_intent_only_rules_incur_zero_preseal_laya_calls_on_private_and_mention(self):
        # Only intent="any" rules -> has_narrow_expression_style_candidates is False -> 0 Laya calls.
        self._seed_adopted_style_rules(self.group_context, [
            ("grp-any-1", "any", "通用轻快语气"),
        ])
        self.assertFalse(has_narrow_expression_style_candidates(
            self.app, self.group_context, self.clock.now()))
        self.calls.clear()
        self.enabled = True
        self.fields = dict.fromkeys(CONFIGURABLE_DECISION_FIELDS, True)
        event_mention = self._incoming_group("any-only-mention", "在吗", mention=True)
        prepared_m, _ = await self._run_full_request(event_mention)
        self.assertEqual(self.calls, [])
        self.assertEqual(prepared_m["expression_signal_ids"], ("grp-any-1",))

        priv_init = (await self.controller.prepare_core_reply(
            self.event(identifier="any-only-priv-init", text="你好"))).unwrap()
        await self._flush()
        self._seed_adopted_style_rules(priv_init["context"], [
            ("priv-any-1", "any", "私聊通用语气"),
        ])
        self.calls.clear()
        self.clock.advance(timedelta(minutes=5))
        prepared_p, _ = await self._run_full_request(
            self.event(identifier="any-only-priv", text="今天天气不错"))
        self.assertEqual(self.calls, [])
        self.assertEqual(prepared_p["expression_signal_ids"], ("priv-any-1",))


class HintAndStaticContractUnitTests(unittest.TestCase):
    def test_settled_and_unsettled_hints_and_contracts(self):
        settled_prepared = {
            "channel": "group",
            "group_admission": {"mentioned": False, "reason": "reply_follow_up"},
            "laya_decision": {"status": "ok", "applied_decision": {"action": "reply"}, "admission_settled": True},
        }
        unsettled_prepared = {
            "channel": "group",
            "group_admission": {"mentioned": False, "reason": "reply_follow_up"},
            "laya_decision": {"status": "skipped", "reason": "laya_disabled", "admission_settled": False},
        }
        settled_verbose = _group_participation_hint(settled_prepared)
        self.assertNotIn("group.participation.choose", settled_verbose)
        self.assertNotIn("选择 skip", settled_verbose)
        unsettled_verbose = _group_participation_hint(unsettled_prepared)
        self.assertIn("group.participation.choose", unsettled_verbose)

        settled_compact = _compact_group_participation_hint(settled_prepared, pre_settled_contract=True)
        self.assertTrue(settled_compact["admission_settled"])
        self.assertEqual(settled_compact["settled_action"], "reply")
        self.assertNotIn("choose_skip_fallback", settled_compact)

        fallback_compact = _compact_group_participation_hint(unsettled_prepared, pre_settled_contract=True)
        self.assertTrue(fallback_compact["choose_skip_fallback"])
        self.assertIn("group.participation.choose(mode=skip)", fallback_compact["instruction"])

        pre_settled_contract, _, _ = build_static_contract(
            ScopeKind.GROUP, {"group_core": True, "group_admission_pre_settled": True},
        )
        self.assertIn(STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED, pre_settled_contract)
        self.assertNotIn("group.participation.choose", pre_settled_contract)

        default_contract, _, _ = build_static_contract(
            ScopeKind.GROUP, {"group_core": True, "group_admission_pre_settled": False},
        )
        self.assertIn(STATIC_GROUP_PARTICIPATION_RULES, default_contract)
        self.assertIn("group.participation.choose", default_contract)


if __name__ == "__main__":
    unittest.main()
