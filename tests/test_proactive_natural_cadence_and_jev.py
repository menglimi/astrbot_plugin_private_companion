"""Comprehensive tests for Proactive Natural Cadence (Tier 1), 3-Mode Semantic Assist
(auto_jev / llm / rules_only), Casual IM Style Mode, De-Gang Seeds & KV-Cache Invariant.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from time import perf_counter
from types import SimpleNamespace
import unittest

from astrbot_host.laya_client import LayaDecisionClient
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.decision.service import LayaDecisionService
from companion_v2.decision.store import LayaSettingsStore
from companion_v2.model_gateway.models import Amount, LocalProvider, ProviderBinding, ProviderResponse
from companion_v2.model_gateway.routing import configuration_fields
from companion_v2.proactive import (
    calendar_events,
    events,
    greetings,
    growth_events,
    meal_events,
    outfit_events,
    prompts,
    scheduling,
)
from companion_v2.proactive.cadence import (
    CADENCE_INSTRUCTION,
    ProactiveCadenceAssistant,
    analyze_recent_cadence,
    ends_with_question,
    opens_with_gang,
    validate_choice_answer_float32_safe,
)
from companion_v2.proactive.configuration import GROUP, configuration_fields as proactive_config_fields
from companion_v2.proactive.prompt_templates import (
    CASUAL_IM_EXPRESSION_INSTRUCTION,
    CASUAL_IM_LENGTH_INSTRUCTION,
    CLASSIC_EXPRESSION_INSTRUCTION,
    CLASSIC_LENGTH_INSTRUCTION,
    effective_template,
)
from companion_v2.proactive.service import persona_judge_profile, plan_profile
from companion_v2.system_prompts import background_rules
from tests.proactive_support import ContactFixture
from tests.test_role_tool_loop import answered


class _FakeLayaService:
    def __init__(self, responses: dict[str, dict] | None = None, *, error: Exception | None = None):
        self.responses = dict(responses or {})
        self.error = error
        self.calls: list[dict] = []

    async def classify_choice(self, head, question, state, *, allowed_choices, timeout_seconds=None):
        self.calls.append({
            "head": head,
            "question": question,
            "state": json.loads(state),
            "allowed_choices": tuple(allowed_choices),
            "timeout_seconds": timeout_seconds,
        })
        if self.error is not None:
            raise self.error
        return self.responses.get(head, {"status": "skipped", "reason": "unmatched"})


class _FakeDecisionProvider:
    """Mimics AstrBot's SystemOneDecisionProvider, including optional float32 strict-error fallback."""

    def __init__(self, *, ask_answers=None, ask_error: Exception | None = None, http_body: dict | None = None):
        self.ask_answers = ask_answers
        self.ask_error = ask_error
        self.base_url = "https://decision.test/v1/systemone"
        self.model = "jev-latest"
        self.ask_calls: list[dict] = []
        self.http_calls: list[dict] = []
        self._http_body = http_body
        self.client = SimpleNamespace(post=self._post)

    async def _post(self, url, *, json=None):
        self.http_calls.append({"url": url, "json": json})
        body = self._http_body or {}
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

    async def ask(self, questions, state=None):
        self.ask_calls.append({"questions": questions, "state": state})
        if self.ask_error is not None:
            raise self.ask_error
        return self.ask_answers or {}


class Tier1CadenceTelemetryTests(unittest.TestCase):
    def test_empty_history_produces_neutral_telemetry(self):
        telemetry = analyze_recent_cadence(())
        self.assertEqual(telemetry.sample_count, 0)
        self.assertEqual(telemetry.recent_openers, ())
        self.assertEqual(telemetry.recent_question_ending_count, 0)
        self.assertEqual(telemetry.recent_gang_opener_count, 0)
        self.assertEqual(telemetry.recent_avg_chars, 0.0)
        self.assertEqual(telemetry.consecutive_long_count, 0)
        self.assertFalse(telemetry.forbid_question_ending)
        self.assertFalse(telemetry.forbid_gang_opener)
        self.assertIsNone(telemetry.soft_target_chars)
        self.assertEqual(telemetry.directives, ())
        self.assertEqual(telemetry.allowed_postures, ("drop_fragment", "share_thought", "light_question"))

    def test_recent_question_ending_allows_single_question_and_bans_consecutive_or_excessive_questions(self):
        single_question = (
            {"owner": GROUP, "delivered_at": "2026-10-01T08:00:00+00:00", "text": "窗外云很好看。"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": "今天午饭想吃什么？~"},
        )
        single_telemetry = analyze_recent_cadence(single_question)
        self.assertTrue(ends_with_question("今天午饭想吃什么？~"))
        self.assertTrue(ends_with_question("are you free?"))
        self.assertTrue(single_telemetry.last_ended_with_question)
        self.assertFalse(single_telemetry.forbid_question_ending)
        self.assertEqual(single_telemetry.recent_question_ending_count, 1)
        self.assertIn("light_question", single_telemetry.allowed_postures)

        # Two consecutive question endings trigger forbid_question_ending.
        two_consecutive = (
            {"owner": GROUP, "delivered_at": "2026-10-01T08:00:00+00:00", "text": "早饭吃了吗？"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": "今天午饭想吃什么？~"},
        )
        telemetry = analyze_recent_cadence(two_consecutive)
        self.assertTrue(telemetry.last_ended_with_question)
        self.assertTrue(telemetry.forbid_question_ending)
        self.assertEqual(telemetry.recent_question_ending_count, 2)
        self.assertNotIn("light_question", telemetry.allowed_postures)
        self.assertTrue(any("禁止以问号" in item for item in telemetry.directives))

        # A non-question send after a question keeps light_question open.
        relaxed = analyze_recent_cadence((
            {"owner": GROUP, "delivered_at": "2026-10-01T07:00:00+00:00", "text": "早上好呀，睡得好吗？"},
            {"owner": GROUP, "delivered_at": "2026-10-01T09:00:00+00:00", "text": "路边那棵桂花开了。"},
        ))
        self.assertFalse(relaxed.forbid_question_ending)
        self.assertIn("light_question", relaxed.allowed_postures)

    def test_recent_gang_opener_forbids_gang_variants_including_fillers(self):
        for sample in (
            "刚看到一只橘猫。",
            "刚才路过面包店。",
            "刚刚雨停了。",
            "对了，刚看到一只橘猫。",
            "嗯…刚烤好的吐司好香。",
            "我刚泡好一杯茶。",
        ):
            with self.subTest(sample=sample):
                self.assertTrue(opens_with_gang(sample))
        self.assertFalse(opens_with_gang("窗外突然下太阳雨了。"))
        self.assertFalse(opens_with_gang("路边的桂花香得离谱。"))

        telemetry = analyze_recent_cadence((
            {"owner": GROUP, "delivered_at": "2026-10-01T09:00:00+00:00", "text": "窗外云很厚。"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": "对了，刚才路过花店。"},
        ))
        self.assertEqual(telemetry.recent_gang_opener_count, 1)
        self.assertTrue(telemetry.forbid_gang_opener)
        self.assertTrue(any("禁止以「刚」「刚才」「刚刚」起头" in item for item in telemetry.directives))

    def test_long_recent_average_pulls_soft_target_to_8_22_and_skips_alert(self):
        long_a = "今天下午在书桌前整理了半天手账本，顺便把之前买的小贴纸按颜色分类摆好了，看着整整齐齐的心情变亮堂了不少，连窗台也顺手擦干净了，还泡了一杯热腾腾的乌龙茶慢慢喝完，趁着光线正好又翻了几页之前夹着干花的旧笔记本。"
        long_b = "楼下的风吹过来带了一点桂花香味，窗帘被掀起来一角，阳光落在桌面边缘的时候突然觉得时间慢下来了，忍不住盯着发了好一会儿呆，耳边还能听见远处树叶沙沙作响的轻柔声音，整个人都跟着放松下来不想急着做什么。"
        history = (
            {"owner": GROUP, "delivered_at": "2026-10-01T09:00:00+00:00", "text": "短句一条。"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": long_a},
            {"owner": GROUP, "delivered_at": "2026-10-01T11:00:00+00:00", "text": long_b},
        )
        telemetry = analyze_recent_cadence(history, purpose="chat")
        self.assertGreater(telemetry.recent_avg_chars, 65.0)
        self.assertEqual(telemetry.consecutive_long_count, 2)
        self.assertEqual(telemetry.soft_target_chars, (8, 22))
        self.assertTrue(any("8–22" in item for item in telemetry.directives))

        alert_telemetry = analyze_recent_cadence(history, purpose="environment", official_alert=True)
        self.assertIsNone(alert_telemetry.soft_target_chars)

    def test_multi_bubble_round_grouping_and_fast_local_execution(self):
        history = (
            {"owner": "other.owner", "delivered_at": "2026-10-01T08:00:00+00:00", "text": "刚忽略这条非主动消息？"},
            {"owner": GROUP, "delivered_at": "2026-10-01T09:00:00+00:00", "text": "先发第一段", "_history_round": "r1"},
            {"owner": GROUP, "delivered_at": "2026-10-01T09:00:02+00:00", "text": "补一句结尾", "_history_round": "r1"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": "窗外风好大。", "_history_round": "r2"},
        )
        started = perf_counter()
        for _ in range(50):
            telemetry = analyze_recent_cadence(history)
        elapsed_ms = (perf_counter() - started) * 1000 / 50
        self.assertEqual(telemetry.sample_count, 2)
        self.assertFalse(telemetry.forbid_gang_opener)
        self.assertFalse(telemetry.forbid_question_ending)
        self.assertLess(elapsed_ms, 5.0)


class ExpressionStyleAndDeGangSeedsTests(unittest.TestCase):
    def test_casual_im_default_vs_classic_full_and_custom_override(self):
        casual_expr = effective_template({"proactive_expression_style": "casual_im"}, "expression_prompt")
        casual_len = effective_template({"proactive_expression_style": "casual_im"}, "length_prompt")
        self.assertEqual(casual_expr, CASUAL_IM_EXPRESSION_INSTRUCTION)
        self.assertEqual(casual_len, CASUAL_IM_LENGTH_INSTRUCTION)
        self.assertIn("5–25", casual_expr)
        self.assertIn("{chars} 字以内", casual_len)
        self.assertNotIn("无需压成一句", casual_len)
        self.assertNotIn("保留必要的解释和段落", casual_len)

        # Even if a legacy database stored CLASSIC defaults, casual_im swaps seamlessly.
        legacy_stored = {
            "proactive_expression_style": "casual_im",
            "expression_prompt": CLASSIC_EXPRESSION_INSTRUCTION,
            "length_prompt": CLASSIC_LENGTH_INSTRUCTION,
        }
        self.assertEqual(effective_template(legacy_stored, "expression_prompt"), CASUAL_IM_EXPRESSION_INSTRUCTION)
        self.assertEqual(effective_template(legacy_stored, "length_prompt"), CASUAL_IM_LENGTH_INSTRUCTION)

        # classic_full restores legacy fuller narration 100%.
        classic_expr = effective_template({"proactive_expression_style": "classic_full"}, "expression_prompt")
        classic_len = effective_template({"proactive_expression_style": "classic_full"}, "length_prompt")
        self.assertEqual(classic_expr, CLASSIC_EXPRESSION_INSTRUCTION)
        self.assertEqual(classic_len, CLASSIC_LENGTH_INSTRUCTION)
        self.assertIn("保留必要的解释和段落。无需压成一句", classic_len)

        # Explicit custom operator prompt always wins over both styles.
        custom = {
            "proactive_expression_style": "casual_im",
            "expression_prompt": "自定义主动表达风格。",
            "length_prompt": "自定义上限 {chars} 字。",
        }
        self.assertEqual(effective_template(custom, "expression_prompt"), "自定义主动表达风格。")
        self.assertEqual(effective_template(custom, "length_prompt"), "自定义上限 {chars} 字。")

    def test_defaults_and_de_gang_seeds_and_judge_guidance(self):
        field_map = {f.field_id: f for f in proactive_config_fields()}
        self.assertEqual(field_map[GROUP + ".proactive_expression_style"].default, "casual_im")
        self.assertEqual(field_map[GROUP + ".proactive_cadence_engine"].default, "auto_jev")
        self.assertEqual(field_map[GROUP + ".writing_history_material_limit"].default, 5)
        self.assertEqual(field_map[GROUP + ".proactive_expression_style"].validate("classic_full"), "classic_full")
        self.assertEqual(field_map[GROUP + ".proactive_cadence_engine"].validate("llm"), "llm")
        self.assertEqual(field_map[GROUP + ".proactive_cadence_engine"].validate("rules_only"), "rules_only")
        with self.assertRaises(Exception):
            field_map[GROUP + ".proactive_expression_style"].validate("unknown_style")
        with self.assertRaises(Exception):
            field_map[GROUP + ".proactive_cadence_engine"].validate("unknown_engine")

        # Judge guidance neutralized "刚" examples and added formulaic wording check.
        self.assertNotIn("对了，刚看到一只橘猫", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertNotIn("嗯…刚烤好的吐司好香", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("刚/刚才/刚刚", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("rewrite", background_rules.PROACTIVE_JUDGE_GUIDANCE)

        # Check upstream event source files do not keep the repetitive hardcoded "刚" seed prompts.
        import inspect
        self.assertNotIn("角色刚写完一段", inspect.getsource(events))
        self.assertNotIn("刚完成了一段真实阅读", inspect.getsource(events))
        self.assertNotIn("角色一项长期目标刚刚确认达成", inspect.getsource(growth_events))
        self.assertNotIn("角色在练习的技能上刚记下一条真实进展", inspect.getsource(growth_events))
        self.assertNotIn("双方此前约定的时间段刚刚走完", inspect.getsource(calendar_events))
        self.assertNotIn("角色刚完成今天的穿搭图", inspect.getsource(outfit_events))
        self.assertNotIn("角色刚醒来约", inspect.getsource(greetings))
        self.assertNotIn("角色刚把书桌上散落的纸页整理好", inspect.getsource(scheduling))
        self.assertNotIn("角色刚写下一句短句", inspect.getsource(scheduling))
        self.assertNotIn("从角色自己刚吃到", inspect.getsource(meal_events))
        self.assertNotIn("刚忙完的一点日常", prompts.PURPOSE_INSTRUCTIONS["meal"])


class Tier2SemanticAssistUnitTests(unittest.IsolatedAsyncioTestCase):
    def test_float32_safe_choice_validation(self):
        # Float32 probabilities summing to 0.9999998 or 1.0000002 must be accepted.
        self.assertEqual(
            validate_choice_answer_float32_safe(
                {"choice": "drop_fragment", "probabilities": {"drop_fragment": 0.6234121, "share_thought": 0.3765877}},
                ("drop_fragment", "share_thought"),
            ),
            "drop_fragment",
        )
        self.assertEqual(
            validate_choice_answer_float32_safe(
                SimpleNamespace(choice="ai_formulaic", probabilities={"natural_human": 0.1200001, "ai_formulaic": 0.8800001}),
                ("natural_human", "ai_formulaic"),
            ),
            "ai_formulaic",
        )
        # Reject unknown choices, NaN, or wildly non-unit sums.
        self.assertIsNone(validate_choice_answer_float32_safe({"choice": "light_question"}, ("drop_fragment", "share_thought")))
        self.assertIsNone(validate_choice_answer_float32_safe(
            {"choice": "drop_fragment", "probabilities": {"drop_fragment": float("nan"), "share_thought": 0.5}},
            ("drop_fragment", "share_thought"),
        ))
        self.assertIsNone(validate_choice_answer_float32_safe(
            {"choice": "drop_fragment", "probabilities": {"drop_fragment": 0.2, "share_thought": 0.2}},
            ("drop_fragment", "share_thought"),
        ))

    async def test_auto_jev_enforces_tier1_bans_and_only_polishes_ai_formulaic(self):
        assistant = ProactiveCadenceAssistant()
        telemetry = analyze_recent_cadence((
            {"owner": GROUP, "delivered_at": "2026-10-01T09:50:00+00:00", "text": "午休困不困？"},
            {"owner": GROUP, "delivered_at": "2026-10-01T10:00:00+00:00", "text": "刚才吃饭了吗？"},
        ))
        self.assertTrue(telemetry.forbid_question_ending)
        self.assertTrue(telemetry.forbid_gang_opener)

        # Even if a misbehaving JEV mock returns light_question, Tier-1 ban blocks it.
        bad_laya = _FakeLayaService({"proactive_posture": {"status": "ok", "choice": "light_question"}})
        pick_bad = await assistant.select_posture(
            telemetry, engine="auto_jev", purpose="chat", thought="想聊聊云", laya_service=bad_laya,
        )
        self.assertIsNone(pick_bad.posture)
        self.assertNotIn("light_question", bad_laya.calls[0]["question"]["criteria"])

        # Valid posture + natural_human fast-pass -> 0 LLM calls.
        llm_calls = []

        async def fake_llm(**kwargs):
            llm_calls.append(kwargs)
            return json.dumps({"text": "路边橘猫晒太阳晒得快化了。"}, ensure_ascii=False)

        good_laya = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "drop_fragment"},
            "proactive_ai_flavor": {"status": "ok", "choice": "natural_human"},
        })
        pick_ok = await assistant.select_posture(
            telemetry, engine="auto_jev", purpose="chat", thought="看到橘猫",
            laya_service=good_laya, llm_caller=fake_llm,
        )
        self.assertEqual(pick_ok.posture, "drop_fragment")
        self.assertEqual(pick_ok.source, "jev_laya")

        screen_natural = await assistant.screen_and_polish_draft(
            "路边橘猫晒太阳晒得快化了。", telemetry, engine="auto_jev", purpose="chat",
            posture="drop_fragment", laya_service=good_laya, llm_caller=fake_llm,
        )
        self.assertFalse(screen_natural.polished)
        self.assertEqual(screen_natural.verdict, "natural_human")
        self.assertEqual(len(llm_calls), 0)

        # Flagged ai_formulaic -> at most ONE concise polish trim, preserving protected_statements.
        flag_laya = _FakeLayaService({
            "proactive_ai_flavor": {"status": "ok", "choice": "ai_formulaic"},
        })
        screen_ai = await assistant.screen_and_polish_draft(
            "刚才路过街角的时候，因为阳光特别好所以我忍不住停下来看了好久，路边橘猫晒太阳晒得快化了，你今天过得开心吗？",
            telemetry, engine="auto_jev", purpose="chat", posture="drop_fragment",
            protected_statements=("路边橘猫",),
            laya_service=flag_laya, llm_caller=fake_llm,
        )
        self.assertTrue(screen_ai.polished)
        self.assertEqual(screen_ai.text, "路边橘猫晒太阳晒得快化了。")
        self.assertEqual(len(llm_calls), 1)

    async def test_auto_jev_astrbot_systemone_provider_and_float32_fallback(self):
        assistant = ProactiveCadenceAssistant()
        telemetry = analyze_recent_cadence(())

        # Direct DecisionProvider.ask() path.
        direct_provider = _FakeDecisionProvider(ask_answers={
            "proactive_posture": SimpleNamespace(
                choice="share_thought",
                probabilities={"drop_fragment": 0.2, "share_thought": 0.65, "light_question": 0.15},
            ),
        })
        pick = await assistant.select_posture(
            telemetry, engine="auto_jev", purpose="life", thought="阳台风很舒服",
            decision_provider=direct_provider,
        )
        self.assertEqual(pick.posture, "share_thought")
        self.assertEqual(pick.source, "jev_astrbot")
        self.assertEqual(len(direct_provider.ask_calls), 1)

        # Float32 strict-tolerance error on SystemOneDecisionProvider.ask() triggers safe float32 fallback.
        float32_provider = _FakeDecisionProvider(
            ask_error=RuntimeError("System One endpoint returned an invalid choice answer for proactive_posture: sum=0.9999998"),
            http_body={
                "answers": {
                    "proactive_posture": {
                        "type": "choice",
                        "choice": "drop_fragment",
                        "probabilities": {
                            "drop_fragment": 0.6234121,
                            "share_thought": 0.2765877,
                            "light_question": 0.1000000,
                        },
                        "confidence": 0.6234121,
                    }
                }
            },
        )
        pick_f32 = await assistant.select_posture(
            telemetry, engine="auto_jev", purpose="chat", thought="小碎片",
            decision_provider=float32_provider,
        )
        self.assertEqual(pick_f32.posture, "drop_fragment")
        self.assertEqual(pick_f32.source, "jev_astrbot")
        self.assertEqual(len(float32_provider.http_calls), 1)

    async def test_auto_jev_offline_or_timeout_never_spends_paid_llm_tokens(self):
        assistant = ProactiveCadenceAssistant()
        telemetry = analyze_recent_cadence(())
        llm_calls = []

        async def paid_llm(**kwargs):
            llm_calls.append(kwargs)
            return '{"posture":"drop_fragment"}'

        offline_laya = _FakeLayaService(error=TimeoutError("jev timed out"))
        offline_provider = _FakeDecisionProvider(ask_error=ConnectionError("offline"))
        pick = await assistant.select_posture(
            telemetry, engine="auto_jev", purpose="chat", thought="念头",
            laya_service=offline_laya, decision_provider=offline_provider, llm_caller=paid_llm,
        )
        self.assertIsNone(pick.posture)
        self.assertEqual(pick.source, "rules_only")
        self.assertEqual(len(llm_calls), 0)

        polished = await assistant.screen_and_polish_draft(
            "窗外太阳雨下得真突然。", telemetry, engine="auto_jev", purpose="chat",
            laya_service=offline_laya, decision_provider=offline_provider, llm_caller=paid_llm,
        )
        self.assertFalse(polished.polished)
        self.assertEqual(polished.verdict, "unavailable")
        self.assertEqual(len(llm_calls), 0)

    async def test_rules_only_never_calls_jev_or_llm(self):
        assistant = ProactiveCadenceAssistant()
        telemetry = analyze_recent_cadence(())
        live_laya = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "drop_fragment"},
            "proactive_ai_flavor": {"status": "ok", "choice": "ai_formulaic"},
        })
        llm_calls = []

        async def paid_llm(**kwargs):
            llm_calls.append(kwargs)
            return '{"text":"不应调用"}'

        pick = await assistant.select_posture(
            telemetry, engine="rules_only", purpose="chat", thought="念头",
            laya_service=live_laya, llm_caller=paid_llm,
        )
        res = await assistant.screen_and_polish_draft(
            "原文不变。", telemetry, engine="rules_only", purpose="chat",
            laya_service=live_laya, llm_caller=paid_llm,
        )
        self.assertIsNone(pick.posture)
        self.assertFalse(res.polished)
        self.assertEqual(len(live_laya.calls), 0)
        self.assertEqual(len(llm_calls), 0)

    async def test_laya_client_classify_choice_float32_safe_over_jev_transport(self):
        client = LayaDecisionClient(mode="jev", endpoint="https://gateway.test/v1", api_key="k")
        f32_envelope = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "answers": {
                            "proactive_ai_flavor": {
                                "type": "choice",
                                "choice": "natural_human",
                                "probabilities": {"natural_human": 0.7123456, "ai_formulaic": 0.2876542},
                            }
                        }
                    })
                }
            }]
        }

        async def fake_post(model_state, questions, *, timeout_seconds=None):
            return json.dumps(f32_envelope)

        client._post = fake_post
        choice = await client.classify_choice(
            "proactive_ai_flavor",
            {"type": "choice", "instructions": "判自然度", "criteria": {"natural_human": "自然", "ai_formulaic": "AI味"}},
            '{"draft":"云像棉花糖"}',
            allowed_choices=("natural_human", "ai_formulaic"),
        )
        self.assertEqual(choice, "natural_human")


class ProactiveCadenceEndToEndPipelineTests(ContactFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.light_judge_calls = []

        async def light_judge_generate(envelope):
            self.light_judge_calls.append(envelope)
            if self.light_judge_behavior is not None:
                return await self.light_judge_behavior(envelope)
            return answered('{"verdict":"natural_human"}')

        self.light_judge_behavior = None
        self.light_judge_provider = LocalProvider(
            ProviderBinding("model.text", "light_judge", "1", "light-judge-model"),
            ("text",),
            2048,
            lambda _envelope: Amount(100, 100),
            light_judge_generate,
        )
        self.providers = (*self.providers, self.light_judge_provider)
        self.profiles += (
            plan_profile("primary", max_output_tokens=100),
            persona_judge_profile("light_judge", max_output_tokens=512),
        )
        self.registry = FieldRegistry(version="contact-cadence-test.v1", fields=configuration_fields(self.profiles))

    async def test_kv_cache_static_system_prompt_across_divergent_cadence_and_postures(self):
        app = await self.enabled()
        self.settings(app, {
            "dedup_enabled": False,
            "max_contacts_24h": 20,
            "proactive_expression_style": "casual_im",
            "proactive_cadence_engine": "auto_jev",
        }).unwrap()
        laya = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "light_question"},
            "proactive_ai_flavor": {"status": "ok", "choice": "natural_human"},
        })
        app.attach_laya_decision(lambda _ctx: laya)

        # Turn 1a & 1b: two consecutive long question turns so Turn 2 triggers ALL three Tier-1 rules
        # (2-consecutive-? ban, 刚 ban, >35 avg -> 8-22 soft target)!
        long_q_1a = (
            "今天下午路过街角书店的时候发现橱窗换成了秋天主题的陈列，灯光暖融融的特别好看，门口还摆了一排银杏叶书签和手绘明信片，你最近有空去那边转转吗？"
        )
        long_q_gang = (
            "刚才往回走的时候又看见书店二楼露台亮起了暖黄色的小串灯，风吹过风铃叮当响，连空气里都有烘焙咖啡豆的香气，我站在楼下多看了好一会儿，你平时会逛独立书店吗？"
        )
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": long_q_1a}, ensure_ascii=False)
        ))
        task1a = (await self.contact(app, self.opportunity("cadence-turn-1a"))).unwrap().task
        await self.delivery_state(app, task1a.task_id, "delivered")
        self.advance(app, 10)

        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": long_q_gang}, ensure_ascii=False)
        ))
        task1 = (await self.contact(app, self.opportunity("cadence-turn-1"))).unwrap().task
        await self.delivery_state(app, task1.task_id, "delivered")
        self.advance(app, 10)

        # Turn 2: history now triggers ALL three Tier-1 rules (? ban, 刚 ban, >35 avg -> 8-22 soft target)
        # AND posture switches to drop_fragment!
        laya.responses["proactive_posture"] = {"status": "ok", "choice": "drop_fragment"}
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "晚风把云吹成了粉色。"}, ensure_ascii=False)
        ))
        task2 = (await self.contact(app, self.opportunity("cadence-turn-2"))).unwrap().task
        await self.delivery_state(app, task2.task_id, "delivered")

        req1 = self.called[0].original
        req2 = self.called[-1].original
        # KV-cache invariant: system prompt (`instruction`) MUST be byte-for-byte identical!
        self.assertEqual(req1.instruction, req2.instruction)
        self.assertIn("5–25", req1.user_instruction)
        self.assertNotIn("禁止以问号", req2.instruction)
        self.assertNotIn("极短碎碎念", req2.instruction)

        # Dynamic cadence directives & posture live strictly in user-side contact_intent & user_instruction!
        intent2 = json.loads(
            next(m.payload for m in req2.context.materials if m.purpose == "contact_intent")
        )
        cadence2 = intent2["cadence"]
        self.assertTrue(cadence2["forbid_question_ending"])
        self.assertTrue(cadence2["forbid_gang_opener"])
        self.assertEqual(cadence2["soft_target_chars"], {"min": 8, "max": 22})
        self.assertEqual(cadence2["posture"], "drop_fragment")
        self.assertIn(CADENCE_INSTRUCTION, req2.user_instruction)

    async def test_classic_style_keeps_full_writing_after_long_delivered_messages(self):
        app = await self.enabled()
        self.settings(app, {
            "dedup_enabled": False,
            "max_contacts_24h": 20,
            "proactive_expression_style": "classic_full",
            "proactive_cadence_engine": "auto_jev",
        }).unwrap()
        laya = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "drop_fragment"},
            "proactive_ai_flavor": {"status": "ok", "choice": "ai_formulaic"},
        })
        app.attach_laya_decision(lambda _ctx: laya)

        first = "刚才经过旧书店，看见橱窗里好多旅行笔记，纸角被阳光晒成了暖黄色。你还记得那本手绘地图吗？"
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": first}, ensure_ascii=False)
        ))
        first_task = (await self.contact(app, self.opportunity("classic-first"))).unwrap().task
        await self.delivery_state(app, first_task.task_id, "delivered")
        self.advance(app, 10)

        draft = "风从窗缝里溜了进来。我倚着窗台，把那几张没来得及寄出的明信片重新排了一遍，最后选出画着灯塔的那一张。"
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": draft}, ensure_ascii=False)
        ))
        next_task = (await self.contact(app, self.opportunity("classic-next"))).unwrap().task
        await self.delivery_state(app, next_task.task_id, "delivered")

        request = self.called[-1].original
        intent = json.loads(next(m.payload for m in request.context.materials if m.purpose == "contact_intent"))
        cadence = intent["cadence"]
        self.assertGreater(cadence["recent_avg_chars"], 35)
        self.assertTrue(cadence["forbid_gang_opener"])
        self.assertNotIn("soft_target_chars", cadence)
        self.assertNotIn("posture", cadence)
        self.assertEqual(self.sent[-1].text, draft)
        self.assertEqual(self.light_judge_calls, [])

    async def test_auto_jev_natural_fast_pass_vs_ai_formulaic_single_polish_via_router(self):
        app = await self.enabled()
        self.settings(app, {
            "dedup_enabled": False,
            "max_contacts_24h": 20,
            "proactive_cadence_engine": "auto_jev",
        }).unwrap()

        # Case A: JEV flags natural_human -> 0 polish LLM calls!
        laya_natural = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "drop_fragment"},
            "proactive_ai_flavor": {"status": "ok", "choice": "natural_human"},
        })
        app.attach_laya_decision(lambda _ctx: laya_natural)
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "云被夕阳烤成橘子色了。"}, ensure_ascii=False)
        ))
        task_a = (await self.contact(app, self.opportunity("jev-natural"))).unwrap().task
        await self.delivery_state(app, task_a.task_id, "delivered")
        self.assertEqual(len(self.called), 1)
        self.assertEqual(len(self.light_judge_calls), 0)
        self.assertEqual(self.sent[-1].text, "云被夕阳烤成橘子色了。")

        self.advance(app, 10)
        # Case B: JEV flags ai_formulaic -> triggers AT MOST ONE concise polish via proactive.judge route!
        laya_ai = _FakeLayaService({
            "proactive_posture": {"status": "ok", "choice": "share_thought"},
            "proactive_ai_flavor": {"status": "ok", "choice": "ai_formulaic"},
        })
        app.attach_laya_decision(lambda _ctx: laya_ai)
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({
                "decision": "send",
                "text": "其实我一直觉得傍晚的风特别能抚平一天的疲惫，顺手分享给你，希望也能带给你一点轻松的好心情呀。",
            }, ensure_ascii=False)
        ))
        self.light_judge_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"text": "傍晚的风吹着真舒服。"}, ensure_ascii=False)
        ))
        task_b = (await self.contact(app, self.opportunity("jev-ai-flag"))).unwrap().task
        await self.delivery_state(app, task_b.task_id, "delivered")
        self.assertEqual(len(self.light_judge_calls), 1)
        self.assertEqual(self.sent[-1].text, "傍晚的风吹着真舒服。")
        saved = json.loads(self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task_b.task_id,)
        )["record_json"])
        self.assertTrue(saved["cadence"]["polished"])
        self.assertEqual(saved["cadence"]["flavor_verdict"], "ai_formulaic")

    async def test_auto_jev_without_jev_configured_spends_zero_extra_llm_tokens(self):
        app = await self.enabled()
        self.settings(app, {"dedup_enabled": False, "proactive_cadence_engine": "auto_jev"}).unwrap()
        # No laya_decision_resolver and no decision_provider_resolver attached!
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "风吹得树叶沙沙响。"}, ensure_ascii=False)
        ))
        task = (await self.contact(app, self.opportunity("jev-missing"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")
        self.assertEqual(len(self.called), 1)
        self.assertEqual(len(self.light_judge_calls), 0)
        self.assertEqual(self.sent[-1].text, "风吹得树叶沙沙响。")

    async def test_llm_mode_reuses_task_model_router_proactive_judge_provider(self):
        app = await self.enabled()
        self.settings(app, {
            "dedup_enabled": False,
            "proactive_cadence_engine": "llm",
        }).unwrap()
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({
                "decision": "send",
                "text": "想把今天这份难得的宁静和窗外微凉的秋风一起分享给你，你那边现在是什么感觉呢？",
            }, ensure_ascii=False)
        ))

        async def judge_router_handler(envelope):
            purposes = {m.purpose for m in envelope.original.context.materials}
            if "cadence_posture" in purposes:
                return answered('{"posture":"drop_fragment"}')
            if "cadence_screen_and_polish" in purposes:
                return answered(json.dumps({
                    "verdict": "ai_formulaic",
                    "text": "窗外的秋风凉丝丝的，好舒服。",
                }, ensure_ascii=False))
            return answered('{"verdict":"natural_human"}')

        self.light_judge_behavior = judge_router_handler
        task = (await self.contact(app, self.opportunity("llm-router-mode"))).unwrap().task
        await self.delivery_state(app, task.task_id, "delivered")

        # Compose ran on primary (1 call); posture + screen_and_polish reused proactive.judge router (2 calls on light_judge)!
        self.assertEqual(len(self.called), 1)
        self.assertEqual(len(self.light_judge_calls), 2)
        self.assertEqual(self.sent[-1].text, "窗外的秋风凉丝丝的，好舒服。")
        compose_intent = json.loads(
            next(m.payload for m in self.called[0].original.context.materials if m.purpose == "contact_intent")
        )
        self.assertEqual(compose_intent["cadence"]["posture"], "drop_fragment")

    async def test_two_stage_defaults_to_five_writing_history_items_and_forwards_cadence(self):
        app = await self.enabled()
        self.settings(app, {
            "dedup_enabled": False,
            "max_contacts_24h": 20,
            "generation_mode": "two_stage",
            "cache_sharing_proactive": False,
            "proactive_cadence_engine": "rules_only",
        }).unwrap()
        self.assertEqual(self.preferences(app).values["writing_history_material_limit"], 5)

        # Deliver 4 proactive sends first.
        async def staged_writer(envelope):
            if envelope.original.output_format == "proactive_plan":
                return answered('{"decision":"send","decision_confidence":0.9,"angle":"聊生活","facts":[],"avoid":[]}')
            return answered(json.dumps({"text": f"测试消息序号 {len(self.called)}？"}, ensure_ascii=False))

        self.model_behavior = staged_writer
        for idx in range(4):
            t = (await self.contact(app, self.opportunity(f"two-stage-hist-{idx}"))).unwrap().task
            await self.delivery_state(app, t.task_id, "delivered")
            self.advance(app, 5)

        t5 = (await self.contact(app, self.opportunity("two-stage-hist-final"))).unwrap().task
        await self.delivery_state(app, t5.task_id, "delivered")
        final_write_req = self.called[-1].original
        history_items = [
            m for m in final_write_req.context.materials
            if m.purpose in ("confirmed_background_message", "dedup_candidate")
        ]
        # Previously capped at 2; now sees all 4 recent sends (up to new default 5)!
        self.assertEqual(len(history_items), 4)
        self.assertIn(CADENCE_INSTRUCTION, final_write_req.user_instruction)
        self.assertNotIn(CADENCE_INSTRUCTION, final_write_req.instruction)

    async def test_tier1_cadence_survives_dialogue_crowding_history_budget(self):
        # Fill dialogue rounds so merged prompt budget (limit=2) prefers recent user dialogue over background history.
        from companion_v2.conversation.flow import ConversationPolicy
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app2 = host.application
        self.settings(app2, {
            "enabled": True,
            "dedup_enabled": False,
            "max_contacts_24h": 20,
            "generation_history_limit": 2,
            "proactive_cadence_engine": "rules_only",
        }).unwrap()
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "刚才喝奶茶了吗？"}, ensure_ascii=False)
        ))
        c1 = (await self.contact(app2, self.opportunity("cadence-crowd-a"))).unwrap().task
        await self.delivery_state(app2, c1.task_id, "delivered")
        self.advance(app2, 2)
        for idx in range(2):
            self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(f"回复 {idx}"))
            batch = host.receive(self.event(f"crowd-u-{idx}", text=f"用户聊天 {idx}")).unwrap()
            await self.done(app2, batch)
            self.advance(app2, 2)
        self.model_behavior = lambda _env: asyncio.sleep(0, result=answered(
            json.dumps({"decision": "send", "text": "窗台的小花开了一朵。"}, ensure_ascii=False)
        ))
        c2 = (await self.contact(app2, self.opportunity("cadence-crowd-b"))).unwrap().task
        await self.delivery_state(app2, c2.task_id, "delivered")
        compose_req = self.called[-1].original
        intent = json.loads(
            next(m.payload for m in compose_req.context.materials if m.purpose == "contact_intent")
        )
        self.assertIn("cadence", intent)
        self.assertEqual(intent["cadence"]["recent_question_ending_count"], 1)
        self.assertFalse(intent["cadence"]["forbid_question_ending"])
        self.assertTrue(intent["cadence"]["forbid_gang_opener"])

    async def test_passive_reply_path_has_zero_cadence_overhead(self):
        from companion_v2.conversation.flow import ConversationPolicy
        host = await self.start(self.host(policy=ConversationPolicy(0, 0, 180, 0)))
        app = host.application
        batch = host.receive(self.event("passive-hello", text="在吗")).unwrap()
        await self.done(app, batch)
        reply_req = self.called[0].original
        self.assertNotIn("contact_intent", {m.purpose for m in reply_req.context.materials})
        self.assertNotIn(CADENCE_INSTRUCTION, reply_req.instruction)
        self.assertNotIn(CADENCE_INSTRUCTION, reply_req.user_instruction)


if __name__ == "__main__":
    unittest.main()
