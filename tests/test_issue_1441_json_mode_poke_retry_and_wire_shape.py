"""Tests for Issue #1441: json_object mode, poke_reply wire retry, controlled plain-text fallback, and wire_shape diagnostics."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest

from companion_v2.adapters.astrbot.model_wire import (
    ModelWire,
    decode_text_response,
    salvage_clean_plain_text,
)
from companion_v2.adapters.astrbot.response_diagnostics import observe_completion
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.pokes import PokeReplyModel, poke_reply_profile
from companion_v2.execution.models import TaskError, TaskSpec, digest
from companion_v2.execution.runner import TaskRun
from companion_v2.expression.style_service import ExpressionStyleService, expression_learning_profile
from companion_v2.foundation.refs import AudienceRef, ScopeKind
from companion_v2.model_gateway.failures import ModelFailure
from companion_v2.model_gateway.models import Amount, ModelEnvelope, ProviderResponse
from companion_v2.model_gateway.response_diagnostics import (
    WIRE_SHAPES,
    ResponseDiagnostics,
    ResponseTextSummary,
    checked_response_diagnostics,
    classify_wire_shape,
)
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.model_gateway.service import BACKGROUND_WIRE_RETRY_FORMATS
from companion_v2.proactive.persona_judge import judge_request
from companion_v2.proactive.prompts import request_for as proactive_request_for
from companion_v2.proactive.staged_prompts import write_request_for as staged_write_request_for
from tests.native_adapter_support import completion
from tests.test_astrbot_native import NativeFixture
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_model_gateway import ModelFixture
from tests.test_role_tool_loop import answered


UTC = timezone.utc


class WireShapeDiagnosticsTests(unittest.TestCase):
    def test_classify_wire_shape_covers_all_required_enums_without_body_retention(self):
        self.assertEqual(classify_wire_shape(""), "empty")
        self.assertEqual(classify_wire_shape("   \n\t "), "empty")
        self.assertEqual(classify_wire_shape("刚泡好茶，怎么突然戳我呀？"), "plain_text")
        self.assertEqual(classify_wire_shape('```json\n{"text": "在呢"}\n```'), "fenced_json")
        self.assertEqual(classify_wire_shape('好的：\n```json\n{"text": "在呢"}\n```'), "fenced_json")
        self.assertEqual(classify_wire_shape('{"text": "刚说到一半就被截断'), "partial_json")
        self.assertEqual(classify_wire_shape('说明 {"text": "半截'), "partial_json")
        self.assertEqual(classify_wire_shape('["a", "b"]'), "non_object_json")
        self.assertEqual(classify_wire_shape('"just a json string"'), "non_object_json")
        self.assertEqual(classify_wire_shape("42"), "non_object_json")
        self.assertEqual(classify_wire_shape('{"text": "合法对象"}'), "json_object")
        self.assertIsNone(classify_wire_shape(None))
        self.assertTrue({"empty", "plain_text", "fenced_json", "partial_json", "non_object_json"}.issubset(WIRE_SHAPES))

    def test_response_diagnostics_validates_and_roundtrips_wire_shape(self):
        private_body = "秘密私聊内容不应该出现在诊断里"
        comp = completion(private_body)
        diag = observe_completion(comp)
        self.assertEqual(diag.wire_shape, "plain_text")
        record = diag.to_record()
        self.assertEqual(record["wire_shape"], "plain_text")
        self.assertNotIn(private_body, json.dumps(record, ensure_ascii=False))
        self.assertEqual(checked_response_diagnostics(json.dumps(record)), record)

        # Older v2 records without wire_shape still deserialize cleanly.
        legacy = dict(record)
        legacy.pop("wire_shape")
        restored = checked_response_diagnostics(json.dumps(legacy))
        self.assertIsNotNone(restored)
        self.assertIsNone(restored["wire_shape"])

        # Reject private/arbitrary wire_shape strings or wire_shape when completion_present=False.
        with self.assertRaises(ValueError):
            ResponseDiagnostics(True, "stop", "raw_observed", wire_shape=private_body)
        with self.assertRaises(ValueError):
            ResponseDiagnostics(False, wire_shape="plain_text")


class JsonObjectRequestDeclarationTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (
            poke_reply_profile("primary"),
            expression_learning_profile("primary"),
        )
        self.registry = FieldRegistry(version="issue-1441.v1", fields=configuration_fields(self.profiles))

    async def test_all_four_structured_background_tasks_declare_json_object(self):
        host_instance = await self.start(self.host())
        app = host_instance.application
        trigger = host_instance.inbound.ingest(self.event("seed-1441"), capability="text").unwrap()
        ctx = TaskContext_from(self.important, trigger.runtime_scope.persona, SCOPE)

        # 1) proactive_contact (prompts.py + staged_prompts.py)
        opportunity = NS(opportunity_id="opp-1441", opened_at=NOW)
        thought = NS(summary="刚泡好茶顺口问一声", opportunity=opportunity)
        intent = NS(purpose="greeting", thought=thought)
        job_stub = NS(
            cause_id="cause-1",
            context=ctx,
            role_instruction="你是温柔自然的冬马和纱。",
            observed_at=NOW,
            intent=intent,
            interaction=None,
            automatic_origin={},
            diagnostic_origin={},
            administrator_test=False,
            diagnostic_source_backed=False,
            diagnostic_image_intent=False,
            diagnostic_generated_image=False,
            voice_policy=None,
            plan={"angle": "问候", "facts": [], "avoid": []},
        )
        from companion_v2.proactive.configuration import GROUP as PROACTIVE_GROUP, configuration_fields as proactive_fields

        default_proactive_values = {
            field.field_id.removeprefix(PROACTIVE_GROUP + "."): field.default
            for field in proactive_fields()
        }
        prefs = NS(
            observed_at=NOW,
            dedup_applies=lambda *_a, **_kw: False,
            values=default_proactive_values,
        )
        contact_req = proactive_request_for(job_stub, (), prefs)
        self.assertEqual(contact_req.output_format, "proactive_contact")
        self.assertEqual(contact_req.response_format, "json_object")

        staged_req = staged_write_request_for(
            contact_req, job_stub, (), prefs,
            reactions_available=False, voice_available=False, poke_available=False, extra_instruction="",
        )
        self.assertEqual(staged_req.output_format, "proactive_contact")
        self.assertEqual(staged_req.response_format, "json_object")

        # 2) proactive_judge (persona_judge.py)
        judge_req = judge_request({
            "cause_id": "judge-1",
            "context": ctx,
            "role_instruction": "你是温柔自然的冬马和纱。",
            "observed_at": NOW,
            "purpose": "greeting",
            "body": "刚练完琴，你忙完了没？",
            "at": NOW.isoformat(),
            "confidence": 0.9,
            "note": "",
            "timezone_mode": "follow_user",
        })
        self.assertEqual(judge_req.output_format, "proactive_contact")
        self.assertEqual(judge_req.response_format, "json_object")

        # 3) role_expression_learning (style_service.py)
        style_req = ExpressionStyleService._request(NS(), {
            "request_key": "expr-req-1",
            "context": ctx,
            "at": NOW,
            "instruction": "你是温柔自然的冬马和纱。",
            "sample_document": {"count": 1},
            "catalogue": [{"id": "s1", "text": "哈哈真的假的"}],
            "policy": NS(learning_mode="balanced"),
        }, [], 2)
        self.assertEqual(style_req.output_format, "role_expression_learning")
        self.assertEqual(style_req.response_format, "json_object")

        # 4) poke_reply (pokes.py)
        self.assertIn("poke_reply", BACKGROUND_WIRE_RETRY_FORMATS)
        self.model_behavior = lambda env: asyncio.sleep(0, result=answered("在呢！"))
        reply = await app.poke_reply_model.reply(ctx, "你是温柔自然的冬马和纱。", "poke-1441-1")
        self.assertEqual(reply, "在呢！")
        poke_req = self.called[-1].original
        self.assertEqual(poke_req.output_format, "poke_reply")
        self.assertEqual(poke_req.response_format, "json_object")

    async def test_poke_reply_wire_decode_failure_retries_once_and_succeeds(self):
        host_instance = await self.start(self.host())
        app = host_instance.application
        trigger = host_instance.inbound.ingest(self.event("seed-poke-retry"), capability="text").unwrap()
        ctx = TaskContext_from(self.important, trigger.runtime_scope.persona, SCOPE)

        envelopes = []

        async def flaky_wire(envelope):
            envelopes.append(envelope)
            if len(envelopes) == 1:
                return ProviderResponse(
                    "unknown",
                    usage=Amount(15, 30),
                    receipt_ref="poke-wire-fail-1",
                    failure=ModelFailure.WIRE_DECODE,
                    diagnostics=ResponseDiagnostics(
                        True,
                        "stop",
                        "contract_rejected",
                        raw=ResponseTextSummary.from_text("刚泡好茶，怎么啦？"),
                        failure=ModelFailure.WIRE_DECODE,
                        wire_shape="plain_text",
                    ),
                    response_format_downgraded=False,
                )
            return answered("刚泡好茶，怎么啦？")

        self.model_behavior = flaky_wire
        with self.assertLogs("companion_v2.model_gateway.service", level="WARNING") as captured:
            reply = await app.poke_reply_model.reply(ctx, "你是温柔自然的冬马和纱。", "poke-retry-1441")
        self.assertEqual(reply, "刚泡好茶，怎么啦？")
        self.assertEqual(len(envelopes), 2)
        self.assertEqual(envelopes[0].plain_text_fallback_mode, "")
        self.assertEqual(envelopes[1].plain_text_fallback_mode, "poke_reply")
        self.assertIn("校验错误", envelopes[1].original.user_instruction)
        joined_logs = "\n".join(captured.output)
        self.assertIn("wire_shape=plain_text", joined_logs)
        self.assertNotIn("刚泡好茶", joined_logs)


class NativePokeDowngradeAndControlledFallbackTests(NativeFixture, unittest.IsolatedAsyncioTestCase):
    async def test_poke_reply_json_object_downgrade_and_controlled_plain_text_fallback(self):
        # 1) Decode accepts both compact {"text": "..."} and legacy {"action": "text", "text": ..., "claims": [...]}.
        wire = ModelWire([], (), {}, {}, output_format="poke_reply")
        d1, _ = decode_text_response('{"text": "哼，干嘛又戳我？"}', wire)
        self.assertEqual(d1.text, "哼，干嘛又戳我？")
        d2, _ = decode_text_response(
            '{"action":"text","text":"在呢。","claims":[{"id":"c1","kind":"subjective","statement":"在呢。","evidence":null}]}',
            wire,
        )
        self.assertEqual(d2.text, "在呢。")

        # 2) Relay rejects response_format -> auto-downgrades and decodes JSON cleanly.
        base_env = await self.envelope()
        poke_req = replace(
            base_env.original,
            output_format="poke_reply",
            response_format="json_object",
            instruction="自然简短回复。",
        )

        async def reject_rf_then_json(payload, _tools):
            if "response_format" in payload:
                raise TypeError("unexpected keyword argument 'response_format'")
            return completion('{"text": "刚放下琴谱呢，怎么啦？"}')

        self.native.provider.client.state.behavior = reject_rf_then_json
        res_ok = await self.native_model.generate(replace(base_env, original=poke_req))
        self.assertEqual(res_ok.status, "generated")
        self.assertTrue(res_ok.response_format_downgraded)
        self.assertEqual(res_ok.draft.text, "刚放下琴谱呢，怎么啦？")
        self.assertEqual(res_ok.diagnostics.wire_shape, "json_object")

        # 3) Round 0 (plain_text_fallback_mode="") rejects plain text with wire_shape="plain_text".
        self.native.provider.client.state.behavior = lambda payload, _tools: asyncio.sleep(
            0, result=completion("刚把耳机摘下来，干嘛戳我？"),
        )
        res_r0 = await self.native_model.generate(replace(base_env, original=poke_req, plain_text_fallback_mode=""))
        self.assertEqual(res_r0.status, "unknown")
        self.assertEqual(res_r0.failure, ModelFailure.WIRE_DECODE)
        self.assertEqual(res_r0.diagnostics.wire_shape, "plain_text")

        # 4) Post-retry round (plain_text_fallback_mode="poke_reply") salvages clean plain prose!
        res_r1 = await self.native_model.generate(
            replace(base_env, original=poke_req, plain_text_fallback_mode="poke_reply"),
        )
        self.assertEqual(res_r1.status, "generated")
        self.assertEqual(res_r1.draft.text, "刚把耳机摘下来，干嘛戳我？")
        self.assertEqual(res_r1.diagnostics.parse_state, "salvaged")

        # 5) Safety guards: broken JSON, control tags, refusal, length-cut are NEVER salvaged.
        self.assertIsNone(salvage_clean_plain_text('{"text": "残缺', mode="poke_reply"))
        self.assertIsNone(salvage_clean_plain_text("<pc_skip/>", mode="poke_reply"))
        self.assertIsNone(salvage_clean_plain_text("好的 <pc_meta>{}</pc_meta>", mode="poke_reply"))
        self.assertIsNone(salvage_clean_plain_text("skip", mode="proactive_contact"))
        self.assertIsNone(salvage_clean_plain_text("作为AI助手我无法满足", mode="poke_reply", refusal_terms=("作为AI助手",)))
        self.assertEqual(salvage_clean_plain_text("[SKIP]", mode="poke_reply").text, "[SKIP]")

        pw = salvage_clean_plain_text("对了，明天好像降温，记得加件外套。", mode="proactive_write")
        self.assertEqual(json.loads(pw.text), {"text": "对了，明天好像降温，记得加件外套。"})
        pc = salvage_clean_plain_text("对了，明天好像降温，记得加件外套。", mode="proactive_contact")
        self.assertEqual(json.loads(pc.text)["decision"], "send")
        self.assertEqual(json.loads(pc.text)["text"], "对了，明天好像降温，记得加件外套。")


def TaskContext_from(actor, role_binding, scope):
    from companion_v2.execution.models import TaskContext

    return TaskContext(actor, role_binding, AudienceRef(scope, (actor.subject,)))


if __name__ == "__main__":
    unittest.main()
