"""Comprehensive tests for hybrid multimodal trigger gating (voice, stickers, proactive T2I).

Covers:
- Tier 1 (0ms) hard suppressors: code blocks, stack traces, technical troubleshooting,
  serious conflict / grief, lengthy structured explanations, and non-visual abstract
  proactive thoughts.
- Explicit user request preservation: explicit voice, singing, sticker, and image
  requests are NEVER blocked (while explicit text-only requests are respected).
- Tier 2 (3-mode engine: ``auto_jev`` / ``llm`` / ``rules_only``):
  * Laya ``reply_form`` (``text``/``voice``/``text_voice``/``image``) & ``reply_style``
    wired cleanly into ``core_reply_voice`` and ``core_reply_reaction_delivery``.
  * ``sticker_appropriate`` runs BEFORE sticker Embedding + VLM ``_review``
    (proving VLM review & embedding calls are skipped on serious/code/rejected turns).
  * ``visual_scene_worthy`` runs BEFORE proactive T2I quota reservation and dispatch.
  * ``auto_jev`` uses Laya/JEV when configured and silently falls back to Tier 1 when
    disabled/unconfigured/unavailable; ``llm`` reuses the existing Task Model Router;
    ``rules_only`` runs 0ms rules with zero extra model calls.
- Configuration validation & persistence in ``conversation.presentation``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock

from tests import astrbot_data_root  # noqa: F401 - isolate SDK before host imports
from astrbot.core.message.components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import LLMResponse

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_reaction_delivery import (
    inject_core_reaction_instruction,
    observe_core_reaction_response,
    prepare_core_reaction_message,
)
from astrbot_host.core_reply_voice import (
    apply_multimodal_voice_gate,
    observe_core_voice_response,
    prepare_core_reply_voice_message,
    static_voice_reply_policy,
    voice_turn_note,
)
from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.multimodal_gate import (
    MULTIMODAL_GATE_DEFAULTS,
    MULTIMODAL_GATE_ENGINES,
    detect_suppressor_signals,
    evaluate_sticker_gate,
    evaluate_sticker_turn_gate,
    evaluate_visual_scene_gate,
    evaluate_visual_scene_tier1,
    evaluate_voice_delivery_gate,
    evaluate_voice_turn_gate,
    is_explicit_image_request,
    is_explicit_sticker_request,
    is_explicit_voice_request,
    is_text_only_request,
    resolve_gate_engine,
)
from companion_v2.conversation.reply_settings import (
    GROUP as REPLY_GROUP,
    ReplyConfigurationOwner,
    configuration_fields as reply_configuration_fields,
    target_for as reply_target_for,
    validate as validate_reply_settings,
)
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.decision.prototype_router import (
    OFFLINE_MULTIMODAL_INTENT_ROUTES,
    OFFLINE_VISUAL_SALIENCE_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.decision.turn_intent_bundle import parse_turn_intent_bundle
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.proactive.generated_images import ProactiveImages
from companion_v2.storage.runtime import StorageRuntime
from tests.multi_host_support import MultiFixture
from tests.test_semantic_integration import SemanticPort, animation


class _FakeEvent:
    def __init__(self):
        self.extra = {}
        self.sent = []
        self.send = self._send
        self.send_streaming = None

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    async def _send(self, message, *args, **kwargs):
        self.sent.append(message)
        return True


async def _allow(*_args, **_kwargs):
    return True


def _base_reply_values(**extra):
    fields = reply_configuration_fields(SegmentationPolicy(), False, 0.0, VoiceReplyPolicy())
    values = {field.field_id.removeprefix(REPLY_GROUP + "."): field.default for field in fields}
    values.update(extra)
    return values


class Tier1SuppressorAndExplicitRequestTests(unittest.TestCase):
    @staticmethod
    def _intent_router() -> SemanticPrototypeRouter:
        routes = [r.name for r in OFFLINE_MULTIMODAL_INTENT_ROUTES]
        dim = len(routes)
        anchors = {}
        for idx, name in enumerate(routes):
            vec = [0.0] * dim
            vec[idx] = 1.0
            anchors[name] = (vec,)
        return SemanticPrototypeRouter.from_anchor_vectors(
            OFFLINE_MULTIMODAL_INTENT_ROUTES,
            anchors,
            threshold=0.60,
            min_margin=0.05,
        )

    @staticmethod
    def _visual_router() -> SemanticPrototypeRouter:
        return SemanticPrototypeRouter.from_anchor_vectors(
            OFFLINE_VISUAL_SALIENCE_ROUTES,
            {
                "visual_concrete": ([1.0, 0.0],),
                "abstract_logistical": ([0.0, 1.0],),
            },
            threshold=0.60,
            min_margin=0.05,
        )

    def test_tier1_detects_all_five_hard_suppressor_categories(self):
        self.assertIn("code_block", detect_suppressor_signals(user_text="```python\nprint(1)\n```"))
        self.assertIn(
            "stack_trace",
            detect_suppressor_signals(
                user_text='Traceback (most recent call last):\n  File "app.py", line 12, in main\nValueError: bad',
            ),
        )
        # Zero-wordlist: natural-language serious/conflict routes via TurnIntentBundle or PrototypeRouter,
        # while acute self-harm / suicide crisis (A-class) is always enforced unconditionally.
        serious_bundle = parse_turn_intent_bundle({"turn_posture": "serious"})
        distressed_bundle = parse_turn_intent_bundle({"turn_posture": "distressed"})
        self.assertIn(
            "serious_conflict",
            detect_suppressor_signals(
                user_text="我们谈谈吧，我很生气，别拿表情包敷衍我。",
                turn_intent_bundle=serious_bundle,
            ),
        )
        self.assertIn(
            "serious_conflict",
            detect_suppressor_signals(
                user_text="外婆昨晚住院抢救了，我现在很难受。",
                turn_intent_bundle=distressed_bundle,
            ),
        )
        self.assertIn(
            "serious_conflict",
            detect_suppressor_signals(user_text="我真的不想活了，好绝望"),
        )
        # Offline SemanticPrototypeRouter serious_conflict vector also suppresses without wordlists.
        router = self._intent_router()
        routes = [r.name for r in OFFLINE_MULTIMODAL_INTENT_ROUTES]
        serious_vec = [1.0 if r == "serious_conflict" else 0.0 for r in routes]
        self.assertIn(
            "serious_conflict",
            detect_suppressor_signals(
                user_text="我们认真谈谈这件事",
                prototype_router=router,
                query_vector=serious_vec,
            ),
        )
        structured_reply = (
            "原因如下，建议按下面步骤逐条排查：\n"
            "1. 检查配置文件里的端口映射和环境变量是否一致，确认没有被其他进程占用。\n"
            "2. 查看服务启动日志中的异常堆栈，定位首次抛出错误的模块与调用链。\n"
            "3. 核对数据库连接池与超时阈值设置，避免高并发场景下出现连接耗尽。\n"
            "4. 验证权限与依赖版本兼容性，最后重启服务并观察健康检查输出是否恢复正常。"
        )
        self.assertIn(
            "lengthy_structured_explanation",
            detect_suppressor_signals(reply_text=structured_reply),
        )

    def test_tier1_avoids_false_positives_on_casual_chat_and_policy_disclaimers(self):
        for casual in (
            "哈哈哈哈笑死我了，今晚吃拉面吗？",
            "早安呀，今天阳光好暖和！",
            "刚买到一杯超好喝的抹茶拿铁～",
        ):
            self.assertEqual(detect_suppressor_signals(user_text=casual, reply_text="听起来好棒呀！"), ())
        # Policy disclaimer inside reaction intent ("不适合严肃、悲伤、冲突语境") must NOT self-trigger.
        self.assertEqual(
            detect_suppressor_signals(
                intent_text="适合轻松、友好、自然日常互动的表情图片；不适合严肃、悲伤、冲突或边界语境。",
            ),
            (),
        )

    def test_explicit_user_requests_are_preserved_and_text_only_is_respected(self):
        voice_bundle = parse_turn_intent_bundle({"media_request": "voice"})
        sing_bundle = parse_turn_intent_bundle({"media_request": "voice_sing"})
        text_only_bundle = parse_turn_intent_bundle({"media_request": "text_only"})
        sticker_bundle = parse_turn_intent_bundle({"media_request": "sticker", "sticker_pref_signal": "explicit_request"})
        opt_out_bundle = parse_turn_intent_bundle({"media_request": "none", "sticker_pref_signal": "opt_out"})
        image_bundle = parse_turn_intent_bundle({"media_request": "image_gen"})
        none_bundle = parse_turn_intent_bundle({"media_request": "none"})

        self.assertTrue(is_explicit_voice_request("发语音给我听呀", turn_intent_bundle=voice_bundle))
        self.assertTrue(is_explicit_voice_request("唱一首歌给我听", turn_intent_bundle=sing_bundle))
        self.assertTrue(is_explicit_voice_request("Please send a voice message!", turn_intent_bundle=voice_bundle))
        # Without authoritative bundle or prototype match, zero-wordlist gates Fail Open (False).
        self.assertFalse(is_explicit_voice_request("```python\ntts_provider = 'voice'\n```\n帮我看下报错"))
        self.assertFalse(is_explicit_voice_request("发语音给我听呀"))
        # Negated / text-only requests suppress voice & stickers.
        self.assertTrue(is_text_only_request("这次只用文字回复，别发语音", turn_intent_bundle=text_only_bundle))
        self.assertFalse(is_explicit_voice_request("这次只用文字回复，别发语音", turn_intent_bundle=text_only_bundle))
        self.assertFalse(is_explicit_voice_request("别发语音，我开会呢", turn_intent_bundle=none_bundle))
        self.assertTrue(is_explicit_sticker_request("来发个表情包斗图", turn_intent_bundle=sticker_bundle))
        self.assertFalse(is_explicit_sticker_request("别发表情包了", turn_intent_bundle=opt_out_bundle))
        self.assertTrue(is_explicit_image_request("帮我画一张窗边热茶的插画", turn_intent_bundle=image_bundle))
        self.assertFalse(is_explicit_image_request("不要画图，纯文字说明就行", turn_intent_bundle=text_only_bundle))

        # Offline SemanticPrototypeRouter also routes voice/sticker/image/text_only cleanly.
        router = self._intent_router()
        routes = [r.name for r in OFFLINE_MULTIMODAL_INTENT_ROUTES]
        vec_for = lambda name: [1.0 if r == name else 0.0 for r in routes]
        self.assertTrue(is_explicit_voice_request("说给我听", prototype_router=router, query_vector=vec_for("voice_request")))
        self.assertTrue(is_text_only_request("打字就行", prototype_router=router, query_vector=vec_for("text_only")))
        self.assertTrue(is_explicit_sticker_request("发张表情包", prototype_router=router, query_vector=vec_for("sticker_request")))
        self.assertTrue(is_explicit_image_request("画一张图", prototype_router=router, query_vector=vec_for("image_request")))

    def test_explicit_voice_request_never_blocked_even_with_code_or_serious_context(self):
        policy = VoiceReplyPolicy(trigger_mode="adaptive")
        gate = evaluate_voice_turn_gate(
            user_text="帮我看下这段代码报错，然后发语音给我讲一下：\n```python\nraise ValueError('x')\n```",
            policy=policy,
            laya_decision={"status": "ok", "applied_decision": {"reply_form": "text", "reply_style": "serious"}},
            turn_intent_bundle=parse_turn_intent_bundle({"media_request": "voice", "turn_posture": "serious"}),
            engine="auto_jev",
            random_flip=True,
        )
        self.assertTrue(gate.allow)
        self.assertEqual(gate.tier, "explicit_override")
        self.assertEqual(gate.reason, "explicit_voice_request")

    def test_visual_scene_tier1_skips_abstract_thoughts_and_allows_visual_scenes(self):
        abstract = evaluate_visual_scene_tier1(
            thought_text="提醒对方记得按时吃药，并核对一下明天的待办日程安排",
            purpose="reminder",
        )
        self.assertFalse(abstract.allow)
        self.assertEqual(abstract.tier, "tier1_rule")

        # Compose JSON hitchhike visual_worthy=False / True is authoritative.
        abstract_compose = evaluate_visual_scene_tier1(
            thought_text="梳理沟通方式和关系边界的反思总结",
            prompt_text="梳理沟通方式与关系边界的思考总结",
            visual_worthy=False,
        )
        self.assertFalse(abstract_compose.allow)
        self.assertEqual(abstract_compose.tier, "compose_schema")

        # Offline 2-class SemanticPrototypeRouter classifies abstract vs concrete visual scenes.
        v_router = self._visual_router()
        abstract_proto = evaluate_visual_scene_tier1(
            thought_text="梳理沟通方式和关系边界的反思总结",
            prompt_text="梳理沟通方式与关系边界的思考总结",
            prototype_router=v_router,
            query_vector=[0.0, 1.0],
        )
        self.assertFalse(abstract_proto.allow)
        self.assertEqual(abstract_proto.tier, "prototype_router")

        visual_zh = evaluate_visual_scene_tier1(
            thought_text="夕阳照在靠窗的木桌上，有一杯热茶和打开的书",
            prompt_text="窗边的书和热茶，暖光水彩插画",
            prototype_router=v_router,
            query_vector=[1.0, 0.0],
        )
        self.assertTrue(visual_zh.allow)
        self.assertEqual(visual_zh.reason, "visual_scene_salient")

        visual_en = evaluate_visual_scene_tier1(
            prompt_text="cozy bedroom window at sunset with warm light and a steaming cup of coffee",
            visual_worthy=True,
        )
        self.assertTrue(visual_en.allow)

        diag = evaluate_visual_scene_tier1(
            thought_text="提醒吃药",
            prompt_text="提醒吃药",
            diagnostic=True,
        )
        self.assertTrue(diag.allow)
        self.assertEqual(diag.tier, "explicit_override")


class VoiceLayaReplyFormAndDeliveryGateTests(unittest.IsolatedAsyncioTestCase):
    def test_daily_voice_filter_and_text_only_survive_laya_promotion(self):
        configured = VoiceReplyPolicy(daily_voice_probability=0, gate_prompt="问候：晚安")
        prepared = {
            "turn_id": "turn",
            "text": "普通聊天",
            "voice_reply_policy": None,
            "configured_voice_reply_policy": configured,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text_voice"}},
        }
        self.assertEqual(apply_multimodal_voice_gate(prepared)["reason"], "daily_voice_probability")
        self.assertIsNone(prepared["voice_reply_policy"])
        prepared.update(text="晚安，只用文字", voice_reply_policy=configured,
                        laya_turn_bundle=parse_turn_intent_bundle({"media_request": "text_only"}))
        self.assertEqual(apply_multimodal_voice_gate(prepared)["reason"], "user_text_only_request")
        self.assertIsNone(prepared["voice_reply_policy"])
        self.assertEqual(evaluate_voice_turn_gate(policy=configured, user_text="晚安").tier, "gate_prompt")
    def test_laya_reply_form_wires_into_voice_policy_without_mutating_static_prefix(self):
        configured = VoiceReplyPolicy(
            trigger_mode="adaptive",
            generation_mode="model_tag",
            delivery_mode="voice_only",
        )
        # 1) reply_form="text_voice" activates voice even if initial roll was None,
        #    and relaxes voice_only -> voice_and_text so both text & voice are sent.
        prepared = {
            "text": "顺便跟我说说今天发生了啥",
            "voice_reply_policy": None,
            "configured_voice_reply_policy": configured,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text_voice"}},
        }
        note = voice_turn_note(prepared)
        self.assertIsNotNone(prepared["voice_reply_policy"])
        self.assertEqual(prepared["voice_reply_policy"].delivery_mode, "voice_and_text")
        self.assertIs(static_voice_reply_policy(prepared), configured)
        self.assertIn("本轮语音可用", note)

        # 2) reply_form="text" suppresses random voice flip cleanly.
        prepared_text = {
            "text": "随便聊聊",
            "voice_reply_policy": configured,
            "configured_voice_reply_policy": configured,
            "voice_random_flip": True,
            "multimodal_gate_engine": "auto_jev",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text"}},
        }
        note_text = voice_turn_note(prepared_text)
        self.assertIsNone(prepared_text["voice_reply_policy"])
        self.assertIs(static_voice_reply_policy(prepared_text), configured)
        self.assertIn("本轮不使用语音回复", note_text)

        # 3) rules_only ignores Laya reply_form="text" and keeps active voice policy.
        prepared_rules = {
            "text": "随便聊聊",
            "voice_reply_policy": configured,
            "configured_voice_reply_policy": configured,
            "voice_random_flip": True,
            "multimodal_gate_engine": "rules_only",
            "laya_decision": {"status": "ok", "applied_decision": {"reply_form": "text"}},
        }
        apply_multimodal_voice_gate(prepared_rules)
        self.assertIs(prepared_rules["voice_reply_policy"], configured)

    async def test_voice_delivery_suppresses_tts_on_stack_trace_but_honors_explicit_request(self):
        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="plain")
        stack_reply = (
            'Traceback (most recent call last):\n'
            '  File "main.py", line 42, in run\n'
            'RuntimeError: connection refused on port 8080'
        )

        # Case A: Non-explicit voice turn with stack trace -> TTS skipped!
        event_suppressed = _FakeEvent()
        prepared_suppressed = {
            "context": object(),
            "text": "刚才发生了什么？",
            "voice_reply_policy": policy,
            "multimodal_gate_engine": "auto_jev",
        }
        renderer_calls = []

        async def renderer(_ctx, text, **_opts):
            renderer_calls.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        prepare_core_reply_event(event_suppressed, prepared_suppressed, authorize=_allow)
        out = await prepare_core_reply_voice_message(
            event_suppressed,
            prepared_suppressed,
            MessageChain(chain=[Plain(stack_reply)]),
            renderer=renderer,
            delivery=None,
            authorize=_allow,
        )
        self.assertEqual(renderer_calls, [])
        self.assertFalse(any(isinstance(part, Record) for part in out.chain))
        diag = event_suppressed.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_reply_diagnostics"][0]
        self.assertEqual(diag["state"], "multimodal_gate_suppressed")
        self.assertEqual(diag["gate_reason"], "stack_trace")

        # Case B: User EXPLICITLY asked for voice -> TTS runs!
        event_explicit = _FakeEvent()
        prepared_explicit = {
            "context": object(),
            "text": "发条语音给我念一下报错摘要",
            "voice_reply_policy": policy,
            "voice_explicit_request": True,
            "multimodal_gate_engine": "auto_jev",
        }
        prepare_core_reply_event(event_explicit, prepared_explicit, authorize=_allow)
        out_explicit = await prepare_core_reply_voice_message(
            event_explicit,
            prepared_explicit,
            MessageChain(chain=[Plain(stack_reply)]),
            renderer=renderer,
            delivery=None,
            authorize=_allow,
        )
        self.assertEqual(len(renderer_calls), 1)
        self.assertTrue(any(isinstance(part, Record) for part in out_explicit.chain))


class StickerGateModesAndVlmSkipTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()
        self.semantic = self.app.semantics
        self.semantic.gateway.port = SemanticPort()
        settings = self.semantic.store.settings()
        self.semantic.store.configure(
            {"reactions_trigger_probability": 1.0, "reactions_cooldown_seconds": 0, "vision_review": True},
            settings["revision"],
        )
        self.event_counter = 0

    async def _prepare_turn(
        self, *, user_text="你好", reply_text="你好呀！", laya_decision=None, turn_intent_bundle=None, engine="auto_jev"
    ):
        self.event_counter += 1
        event = self.event(identifier=f"gate-reaction-{self.event_counter}", text=user_text)
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = (await self.controller.prepare_core_reply(event)).unwrap()
        prepared["multimodal_gate_engine"] = engine
        if laya_decision is not None:
            prepared["laya_decision"] = laya_decision
        if turn_intent_bundle is not None:
            prepared["turn_intent_bundle"] = turn_intent_bundle
        context = prepared["context"]
        self.semantic.reactions.import_image(
            self.semantic.ensure_reaction_catalog(context),
            animation(),
            {"name": "挥手", "description": "友好挥手", "intents": "打招呼 问候 开心"},
        )
        prepare_core_reply_event(
            event,
            prepared,
            authorize=lambda current: self.controller.authorize_core_reply(event, current),
            prepare_send=lambda current, message, authorize, idx, count: prepare_core_reaction_message(
                event, message, authorize=authorize, segment_index=idx, segment_count=count
            ),
        )
        req = NS(system_prompt="当前角色", func_tool=None)
        inject_core_reaction_instruction(event, req, self.semantic, prepared["turn_id"])
        return event, prepared, context

    async def test_vlm_review_and_embedding_skipped_on_serious_conflict_and_code_turns(self):
        # Spy on embedding search AND VLM _review
        search_spy = AsyncMock(wraps=self.semantic.search.search)
        review_spy = AsyncMock(wraps=self.semantic.reactions._review)
        self.semantic.search.search = search_spy
        self.semantic.reactions._review = review_spy

        # 1) Turn-level suppression on serious conflict user message (via TurnIntentBundle)
        event_conflict, _prepared_c, _ctx_c = await self._prepare_turn(
            user_text="我们谈谈，我很生气，不要敷衍我！",
            turn_intent_bundle=parse_turn_intent_bundle({"turn_posture": "serious"}),
        )
        core_c = event_conflict.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertFalse(core_c["_reaction_reply"]["enabled"])
        self.assertEqual(core_c["_reaction_reply"]["reason"], "multimodal_gate:serious_conflict")
        self.assertEqual(search_spy.await_count, 0)
        self.assertEqual(review_spy.await_count, 0)

        # 2) Post-reply suppression when user asked casually but reply contains fenced code + stack trace
        event_code, prepared_code, _ctx_code = await self._prepare_turn(user_text="帮我看看这啥情况")
        core_code = event_code.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertTrue(core_code["_reaction_reply"]["enabled"])
        code_reply = (
            "这里有个语法和类型问题：\n```python\ndef run(x):\n    return x + 1\n```\n"
            "报错 `TypeError: can only concatenate str` 就是传入了字符串。"
            '<pc_reaction_expression>{"intent":"耐心讲解代码问题"}</pc_reaction_expression>'
        )
        response = NS(role="assistant", is_chunk=False, tools_call_name=[], completion_text=code_reply)
        observe_core_reaction_response(event_code, response)
        activate_core_reply_delivery_guard(event_code)
        await event_code.send(MessageChain(chain=[Plain(response.completion_text)]))
        self.assertEqual(search_spy.await_count, 0)
        self.assertEqual(review_spy.await_count, 0)
        self.assertTrue(core_code["_reaction_reply"]["reason"].startswith("multimodal_gate:"))
        self.assertEqual(len(event_code.sent), 1)

        # 3) Direct ReactionLibrary._select / search_native call with distressed TurnIntentBundle skips VLM _review!
        payload = await self.semantic.reactions.search_native(
            prepared_code["context"],
            prepared_code["turn_id"],
            "direct-gate-test",
            "安慰一下",
            user_text="爷爷刚进 ICU 抢救，我整个人都慌了",
            turn_intent_bundle=parse_turn_intent_bundle({"turn_posture": "distressed"}),
        )
        self.assertEqual(payload["items"], [])
        self.assertEqual(search_spy.await_count, 0)
        self.assertEqual(review_spy.await_count, 0)

    async def test_three_modes_auto_jev_llm_and_rules_only_before_vlm_review(self):
        event, prepared, context = await self._prepare_turn(user_text="今天好开心呀", engine="auto_jev")
        search_spy = AsyncMock(wraps=self.semantic.search.search)
        review_spy = AsyncMock(wraps=self.semantic.reactions._review)
        self.semantic.search.search = search_spy
        self.semantic.reactions._review = review_spy

        # Mode 1a: auto_jev -> JEV says "inappropriate" -> 0 embedding, 0 VLM review!
        jev_reject = NS(
            classify_multimodal_gate=AsyncMock(return_value={"status": "ok", "sticker_appropriate": "inappropriate"}),
        )
        res_reject = await self.semantic.reactions.search_native(
            context, prepared["turn_id"], "jev-reject", "回应问候",
            user_text="随便聊聊", reply_text="好的知道了。",
            gate_engine="auto_jev", laya_service=jev_reject,
        )
        self.assertEqual(res_reject["items"], [])
        self.assertEqual(jev_reject.classify_multimodal_gate.await_count, 1)
        self.assertEqual(search_spy.await_count, 0)
        self.assertEqual(review_spy.await_count, 0)

        # Mode 1b: auto_jev when JEV is unconfigured/disabled -> silent fallback to Tier 1 (allows casual turn!)
        jev_disabled = NS(
            store=NS(raw=lambda: {"enabled": False, "mode": "jev", "endpoint": ""}),
            classify_multimodal_gate=AsyncMock(side_effect=AssertionError("disabled JEV must not be called")),
        )
        decision_fallback = await evaluate_sticker_gate(
            user_text="早安呀", reply_text="早安！", intent_text="友好挥手",
            engine="auto_jev", laya_service=jev_disabled,
        )
        self.assertTrue(decision_fallback.allow)
        self.assertEqual(decision_fallback.reason, "jev_unavailable_tier1_fallback")
        self.assertEqual(jev_disabled.classify_multimodal_gate.await_count, 0)

        # Mode 2: llm -> reuses Task Model Router and skips VLM review when light LLM rejects!
        routed_calls = []

        async def fake_llm_caller(**kwargs):
            routed_calls.append(kwargs)
            return {"appropriate": False, "reason": "语气偏克制，不附图更自然"}

        res_llm = await self.semantic.reactions.search_native(
            context, prepared["turn_id"], "llm-reject", "友好挥手",
            user_text="嗯", reply_text="明白了，按你说的来。",
            gate_engine="llm", llm_caller=fake_llm_caller,
        )
        self.assertEqual(res_llm["items"], [])
        self.assertEqual(len(routed_calls), 1)
        self.assertEqual(routed_calls[0]["max_tokens"], 64)
        self.assertEqual(search_spy.await_count, 0)
        self.assertEqual(review_spy.await_count, 0)

        # Mode 3: rules_only -> zero JEV calls, zero LLM calls, proceeds to retrieval on casual turn!
        res_rules = await self.semantic.reactions.search_native(
            context, prepared["turn_id"], "rules-allow", "友好挥手",
            user_text="早安呀！", reply_text="早安，祝你今天开心！",
            gate_engine="rules_only",
            laya_service=NS(classify_multimodal_gate=AsyncMock(side_effect=AssertionError("no JEV in rules_only"))),
            llm_caller=AsyncMock(side_effect=AssertionError("no LLM in rules_only")),
        )
        self.assertEqual(len(res_rules["items"]), 1)
        self.assertGreaterEqual(search_spy.await_count, 1)

    async def test_laya_reply_form_gates_reaction_turn_cleanly(self):
        # reply_form="voice" suppresses random sticker on voice-only turn
        event_voice, _p, _c = await self._prepare_turn(
            user_text="早安呀",
            laya_decision={"status": "ok", "applied_decision": {"reply_form": "voice"}},
        )
        core_v = event_voice.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertFalse(core_v["_reaction_reply"]["enabled"])
        self.assertEqual(core_v["_reaction_reply"]["reason"], "multimodal_gate:laya_reply_form_voice")

        # reply_style="serious" suppresses random sticker
        gate_serious = evaluate_sticker_turn_gate(
            user_text="这件事我想认真跟你说一下",
            laya_decision={"status": "ok", "applied_decision": {"reply_style": "serious", "reply_form": "text"}},
            engine="auto_jev",
        )
        self.assertFalse(gate_serious.allow)
        self.assertEqual(gate_serious.reason, "laya_reply_style_serious")


class ProactiveT2IVisualSceneGateTests(unittest.IsolatedAsyncioTestCase):
    def _make_proactive_images(self, *, proactive_enabled=True, probability=1.0, max_daily=3):
        runtime = MagicMock()
        images = ProactiveImages(runtime)
        images.port = NS(
            role_image_route=lambda _ctx: True,
            generate_role_image=AsyncMock(return_value=NS(state="failed", images=(), effect="not_committed", error_code="stub")),
        )
        images.quota = NS(
            admit_proactive_message=MagicMock(),
            reserve_proactive_message=MagicMock(return_value="slot-1"),
            release_proactive_message=MagicMock(),
        )
        return images, {"proactive_enabled": proactive_enabled, "proactive_probability": probability, "proactive_max_daily": max_daily}

    async def test_preflight_and_generate_skip_quota_reservation_on_non_visual_or_gate_reject(self):
        from unittest.mock import patch

        images, fake_settings = self._make_proactive_images()
        context = NS(
            scope=ScopeRef("inst-1", "onebot", ScopeKind.PRIVATE, "peer-1",
                           bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1"),
            role_binding=NS(role=SubjectRef("inst-1", SubjectKind.BOT, "role-1")),
        )
        now = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        run = NS(
            task=NS(spec=NS(context=context)),
            supervisor=NS(now=lambda: now),
            validate=MagicMock(),
            begin_effect=MagicMock(),
        )

        with patch("companion_v2.proactive.generated_images.effective_settings", return_value=fake_settings):
            # 1) Tier 1 preflight skips non-visual abstract reminder BEFORE probability/quota!
            with self.assertRaises(TaskError) as ctx_err:
                images.check(
                    context, now, "req-1",
                    thought_text="提醒对方按时吃药和整理明天的日程待办",
                    purpose="reminder",
                )
            self.assertIn("non_visual", ctx_err.exception.code)
            images.quota.admit_proactive_message.assert_not_called()

            # 2) Tier 2 auto_jev "skip" stops BEFORE quota.reserve_proactive_message and port.generate_role_image!
            jev_skip = NS(
                classify_multimodal_gate=AsyncMock(return_value={"status": "ok", "visual_scene_worthy": "skip"}),
            )
            status_jev, generated_jev = await images.generate(
                run,
                "contact-1",
                "靠窗的木桌上有一杯热茶和打开的书，柔和光线",
                "req-2",
                thought_text="午后阳光不错",
                body_text="下午茶时间到啦",
                purpose="life",
                gate_engine="auto_jev",
                laya_service=jev_skip,
            )
            self.assertIsNone(generated_jev)
            self.assertEqual(status_jev["state"], "skipped")
            self.assertEqual(status_jev["code"], "proactive_image_jev_visual_scene_skip")
            images.quota.reserve_proactive_message.assert_not_called()
            images.port.generate_role_image.assert_not_called()

            # 3) Tier 2 llm "worthy": false stops BEFORE quota reservation and T2I dispatch!
            llm_skip = AsyncMock(return_value={"worthy": False, "reason": "画面信息太单薄"})
            status_llm, generated_llm = await images.generate(
                run,
                "contact-2",
                "窗边的木桌与咖啡杯，暖色调",
                "req-3",
                thought_text="刚泡好咖啡",
                body_text="泡了杯咖啡。",
                purpose="life",
                gate_engine="llm",
                llm_caller=llm_skip,
            )
            self.assertIsNone(generated_llm)
            self.assertEqual(status_llm["state"], "skipped")
            self.assertEqual(status_llm["code"], "proactive_image_llm_visual_scene_skip")
            images.quota.reserve_proactive_message.assert_not_called()
            images.port.generate_role_image.assert_not_called()

            # 4) Tier 1 visual scene in rules_only proceeds cleanly to T2I port (0 JEV/LLM calls)!
            status_ok, _ = await images.generate(
                run,
                "contact-3",
                "窗边的木桌上放着一杯热茶和打开的书，夕阳暖光",
                "req-4",
                thought_text="窗边夕阳好美",
                body_text="夕阳照在书桌上了。",
                purpose="life",
                gate_engine="rules_only",
                laya_service=NS(classify_multimodal_gate=AsyncMock(side_effect=AssertionError("no JEV in rules_only"))),
                llm_caller=AsyncMock(side_effect=AssertionError("no LLM in rules_only")),
            )
            self.assertEqual(images.port.generate_role_image.await_count, 1)
            self.assertEqual(status_ok["code"], "stub")


class LayaJevMultimodalTransportAndConfigTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_jev_client_and_service_classify_multimodal_gate_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root / "runtime", installation_id="inst-1")
            try:
                store = LayaSettingsStore(root)
                current = store.read()
                store.update(
                    current["revision"],
                    {"enabled": True, "mode": "jev", "endpoint": "https://jev.example.test/v1"},
                )
                captured_payloads = []

                class _FakeJevClient(LayaDecisionClient):
                    async def _post(self, model_state: str, questions: dict, *, timeout_seconds=None) -> str:
                        captured_payloads.append({"state": model_state, "questions": questions, "timeout": timeout_seconds})
                        q_key = next(iter(questions))
                        choice = "inappropriate" if q_key == "sticker_appropriate" else "skip"
                        inner = json.dumps({"answers": {q_key: {"type": "choice", "choice": choice}}}, ensure_ascii=False)
                        return json.dumps({"choices": [{"message": {"content": inner}}]}, ensure_ascii=False)

                service = LayaDecisionService(
                    store,
                    runtime=runtime,
                    origin_key="origin-test",
                    client_factory=_FakeJevClient,
                )

                # Verify sticker_appropriate over JEV transport
                r1 = await service.classify_multimodal_gate(
                    {"user_text": "我们认真谈谈", "reply_text": "好的，我认真听你说。"},
                    question_key="sticker_appropriate",
                    timeout_seconds=1.2,
                )
                self.assertEqual(r1["status"], "ok")
                self.assertEqual(r1["sticker_appropriate"], "inappropriate")
                self.assertEqual(r1["mode"], "jev")

                # Verify visual_scene_worthy over JEV transport
                r2 = await service.classify_multimodal_gate(
                    {"purpose": "chat", "thought_text": "问问在干嘛", "prompt_text": "聊天问候"},
                    question_key="visual_scene_worthy",
                    timeout_seconds=1.2,
                )
                self.assertEqual(r2["status"], "ok")
                self.assertEqual(r2["visual_scene_worthy"], "skip")
                self.assertEqual(len(captured_payloads), 2)
                self.assertIn("sticker_appropriate", captured_payloads[0]["questions"])
                self.assertIn("visual_scene_worthy", captured_payloads[1]["questions"])

                # Verify evaluate_visual_scene_gate integrates directly with LayaDecisionService
                v_gate = await evaluate_visual_scene_gate(
                    thought_text="窗边夕阳好美",
                    prompt_text="窗边暖光与热茶",
                    engine="auto_jev",
                    laya_service=service,
                )
                self.assertFalse(v_gate.allow)
                self.assertEqual(v_gate.tier, "tier2_jev")
                self.assertEqual(v_gate.reason, "jev_visual_scene_skip")
            finally:
                runtime.close()

    def test_reply_settings_validates_and_persists_multimodal_gate_engine(self):
        for engine in sorted(MULTIMODAL_GATE_ENGINES):
            validate_reply_settings(_base_reply_values(multimodal_gate_engine=engine))
        with self.assertRaises(ConfigurationError):
            validate_reply_settings(_base_reply_values(multimodal_gate_engine="invalid_mode"))

        with tempfile.TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "runtime", installation_id="inst-1")
            try:
                owner = ReplyConfigurationOwner(runtime)
                fields = reply_configuration_fields(SegmentationPolicy(), False, 0.0, VoiceReplyPolicy())
                scope = ScopeRef("inst-1", "onebot", ScopeKind.PRIVATE, "peer-1",
                                 bot_id="bot-1", account_id="acc-1", conversation_id="conv-1", session_id="sess-1")
                role = SubjectRef("inst-1", SubjectKind.BOT, "role-1")
                context = NS(scope=scope, role_binding=NS(role=role))
                role_target = ConfigTarget("inst-1", ConfigLayer.ROLE, role, bot_id="bot-1")
                win_target = reply_target_for(context)

                # Default is auto_jev
                snap = owner.read(win_target, fields)
                self.assertEqual(snap.fields[REPLY_GROUP + ".multimodal_gate_engine"].value, "auto_jev")
                self.assertEqual(resolve_gate_engine(runtime, context), "auto_jev")

                # Role-level update propagates cleanly to window & resolve_gate_engine
                owner.write(
                    role_target,
                    fields,
                    changes={REPLY_GROUP + ".multimodal_gate_engine": "llm"},
                    reset=(),
                    expected_revision=owner.read(role_target, fields).revision,
                    observed_at=datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc),
                )
                self.assertEqual(resolve_gate_engine(runtime, context), "llm")

                # Window-level override works independently
                owner.write(
                    win_target,
                    fields,
                    changes={REPLY_GROUP + ".multimodal_gate_engine": "rules_only"},
                    reset=(),
                    expected_revision=owner.read(win_target, fields).revision,
                    observed_at=datetime(2026, 12, 2, 10, 1, tzinfo=timezone.utc),
                )
                self.assertEqual(resolve_gate_engine(runtime, context), "rules_only")
            finally:
                runtime.close()

    def test_resolve_gate_engine_honors_per_media_fields(self):
        for field in ("voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"):
            self.assertEqual(resolve_gate_engine(prepared={field: "rules_only"}, field=field), "rules_only")
        self.assertEqual(
            resolve_gate_engine(prepared={"voice_gate_engine": "rules_only"}, field="sticker_gate_engine"),
            MULTIMODAL_GATE_DEFAULTS["sticker_gate_engine"],
        )

    def test_resolve_gate_engine_keeps_legacy_engine_for_media_fields(self):
        prepared = {"multimodal_gate_engine": "llm"}
        for field in ("voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"):
            self.assertEqual(resolve_gate_engine(prepared=prepared, field=field), "llm")
        for field in ("voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"):
            prepared = {"multimodal_gate_engine": "llm", field: "bogus"}
            self.assertEqual(resolve_gate_engine(prepared=prepared, field=field), "llm")

    def test_reply_settings_validates_per_media_gate_engines(self):
        validate_reply_settings(_base_reply_values(
            voice_gate_engine="rules_only",
            sticker_gate_engine="llm",
            visual_gate_engine="auto_jev",
        ))
        with self.assertRaises(ConfigurationError):
            validate_reply_settings(_base_reply_values(
                voice_gate_engine="rules_only",
                sticker_gate_engine="llm",
                visual_gate_engine="bogus",
            ))

    async def test_llm_mode_reuses_task_model_router_primary_and_fallback_providers(self):
        analyze_calls = []

        async def fake_analyze(identifier, prompt, images=(), *, max_tokens=1400, fallback_identifier="", timeout_seconds=None):
            analyze_calls.append({
                "identifier": identifier,
                "fallback": fallback_identifier,
                "images": images,
                "max_tokens": max_tokens,
                "timeout_seconds": timeout_seconds,
            })
            return {"appropriate": False, "reason": "克制纯文字更自然"}

        router = NS(
            profiles={"role.expression.review": object(), "proactive.judge": object()},
            selected_route=lambda ctx, kind, req, at=None: (
                "fast-light-provider" if kind == "role.expression.review" else "judge-provider",
                "light-model",
                (
                    NS(binding=NS(provider="fast-light-provider" if kind == "role.expression.review" else "judge-provider")),
                    NS(binding=NS(provider="backup-provider")),
                ),
            ),
        )
        fake_app = NS(
            gateway=NS(router=router),
            semantics=NS(gateway=NS(port=NS(analyze=fake_analyze))),
            now=lambda: datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc),
        )
        gate = await evaluate_sticker_gate(
            user_text="嗯好的",
            reply_text="收到啦。",
            intent_text="点头",
            engine="llm",
            application=fake_app,
            context=object(),
        )
        self.assertFalse(gate.allow)
        self.assertEqual(gate.tier, "tier2_llm")
        self.assertEqual(gate.reason, "llm_sticker_inappropriate")
        self.assertEqual(len(analyze_calls), 1)
        self.assertEqual(analyze_calls[0]["identifier"], "fast-light-provider")
        self.assertEqual(analyze_calls[0]["fallback"], "backup-provider")
        self.assertEqual(analyze_calls[0]["images"], ())
        self.assertEqual(analyze_calls[0]["max_tokens"], 64)

    def test_long_multi_paragraph_stories_and_split_markers_are_never_suppressed(self):
        from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER

        # 1. 700+ char 4-bubble pure bedtime story carrying internal bubble-split markers (6 raw newlines).
        paragraphs = [
            "夜里已经很安静了，窗外的风声轻轻拂过玻璃，台灯把房间角落染成一层柔和的暖黄色。这时候窝在温暖的被窝里，把白天的琐碎全都放到明天再想，整个人都会慢慢松弛下来。",
            "说起来刚才整理房间的时候，我随手翻到一本夹着旧书签的曲谱，纸页边缘微微卷起，还带着一点晒过太阳后的木质香气，让人突然想起冬天傍晚坐在琴房里练琴的感觉。",
            "其实平时总是嘴硬说早点休息别熬夜，可真正到了安静下来的零点，听着窗外偶尔驶过的远车声，反而觉得有人一起慢慢聊几句日常小事也挺安心的。",
            "好啦，故事先讲到这里吧。把被角拉严实一点，闭上眼睛慢慢调整呼吸，剩下的梦就留给今晚的星光陪你接着往下走，晚安。",
        ]
        story_with_splits = f"\n{LLM_SEGMENT_MARKER}\n".join(paragraphs)
        self.assertGreater(len(story_with_splits), 360)
        self.assertGreaterEqual(story_with_splits.count("\n"), 6)
        self.assertEqual(detect_suppressor_signals(reply_text=story_with_splits), ())

        always_policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")
        decision_splits = evaluate_voice_delivery_gate(
            user_text="讲一个长一点的睡前小故事吧",
            reply_text=story_with_splits,
            policy=always_policy,
            authored_spans=True,
        )
        self.assertTrue(decision_splits.allow, decision_splits)

        # 2. 6-paragraph pure emotional story (> 700 chars, no split markers, even mentioning "首先"/"最后").
        long_story = "\n".join([
            "首先其实我也没有真的困到立刻就睡着，只是窝在窗边发了会儿呆，看着远处的路灯在夜色里一盏一盏暗下去，思绪也跟着慢慢静了下来，连刚才心里那点小焦躁都消散了不少。",
            "晚上的空气凉凉的，拉上厚窗帘之后屋里立刻安静得只剩下床头时钟轻轻走动的声音，偶尔有一阵微风掠过窗沿，吹得玻璃轻轻响了一下，莫名让人觉得踏实又安心。",
            "白天总是被各种零碎计划、待办清单和此起彼伏的消息推着往前赶，忙起来连抬头看看天空的时间都没有，反而是这种什么都不用急着处理的深夜，才让人有机会好好喘一口气。",
            "刚才去厨房泡了一杯温热的洋甘菊茶，捧在手里暖乎乎的，细细的水汽顺着杯口慢慢升起来，在暖黄色的台灯光里一点点散开，屋里立刻飘起一股淡淡的草木清香。",
            "如果你这会儿也还在床上翻来覆去睡不着，不如就把手机屏幕朝下扣在床头柜上，把被角仔细拉严实，听着轻轻的呼吸声和安静的夜色，慢慢把脑子里的杂念全都放空。",
            "最后还是要小声催你早点闭眼休息啦，今晚就别再反复回想白天的烦恼了，等这一觉安安稳稳睡到天亮，明天醒来肯定会是个阳光正好、心情明朗的好日子，晚安。",
        ])
        self.assertGreater(len(long_story), 450)
        self.assertGreaterEqual(long_story.count("\n"), 5)
        self.assertEqual(detect_suppressor_signals(reply_text=long_story), ())
        decision_long = evaluate_voice_delivery_gate(
            user_text="陪我多聊几句吧",
            reply_text=long_story,
            policy=always_policy,
            authored_spans=True,
        )
        self.assertTrue(decision_long.allow, decision_long)

    def test_genuine_structured_document_geometry_remains_suppressed(self):
        # 1. >=3 Markdown headings document (>= 120 chars).
        headings_doc = (
            "## 背景说明\n这里详细介绍整体模块边界以及当前服务组件之间的核心依赖关系和调用顺序。\n"
            "## 处理流程\n请求进入网关之后会先校验所有边界参数与权限上下文，再交由后台执行器逐项异步处理。\n"
            "## 验证方法\n最后通过完整的自动化回归测试集逐条核对输出结果与监控指标是否与预期完全一致。"
        )
        self.assertIn("lengthy_structured_explanation", detect_suppressor_signals(reply_text=headings_doc))

        # 2. >=4 bullet/numbered list items.
        bullet_doc = (
            "整理后的清单如下：\n"
            "- 第一项需要核对配置里的连接地址与超时参数是否完整匹配当前环境。\n"
            "- 第二项需要确认日志目录具备写入权限并清理历史归档释放空间。\n"
            "- 第三项需要核验依赖版本一致性并执行本地冒烟回归测试。\n"
            "- 第四项需要确认监控告警通道畅通后再安排正式发布。"
        )
        self.assertIn("lengthy_structured_explanation", detect_suppressor_signals(reply_text=bullet_doc))

        # 3. Markdown table (>= 120 chars).
        table_doc = (
            "| 项目 | 状态 | 备注说明 |\n"
            "| --- | --- | --- |\n"
            "| 连接池 | 正常 | 当前保持默认并发上限与健康探测间隔，运行平稳无需人工干预。 |\n"
            "| 缓存层 | 正常 | 命中率持续稳定且无明显淘汰抖动，常规巡检继续观察即可。 |\n"
            "| 队列层 | 正常 | 消费延迟保持在目标阈值之内，无积压或重试风暴告警。 |"
        )
        self.assertIn("lengthy_structured_explanation", detect_suppressor_signals(reply_text=table_doc))

        # 4. JSON configuration block.
        json_doc = (
            "配置示例参考下面这段结构：\n"
            "{\n"
            '  "host": "127.0.0.1",\n'
            '  "port": 8080,\n'
            '  "timeout": 180,\n'
            '  "retries": 1,\n'
            '  "mode": "strict"\n'
            "}\n"
            "保存后重启服务即可加载最新的运行参数并生效。"
        )
        self.assertIn("lengthy_structured_explanation", detect_suppressor_signals(reply_text=json_doc))

        # 5. Authored prose with a short fenced code example still preserves authored_prose_with_code_example.
        prose_and_code = (
            "把这一行配置加上就行啦，改完记得重启一下哦：\n"
            "```python\n"
            "timeout = 180\n"
            "```"
        )
        policy = VoiceReplyPolicy(trigger_mode="adaptive", generation_mode="model_tag")
        res = evaluate_voice_delivery_gate(
            user_text="这个参数怎么配",
            reply_text=prose_and_code,
            policy=policy,
            authored_spans=True,
        )
        self.assertTrue(res.allow, res)
        self.assertEqual(res.reason, "authored_prose_with_code_example")


if __name__ == "__main__":
    unittest.main()
