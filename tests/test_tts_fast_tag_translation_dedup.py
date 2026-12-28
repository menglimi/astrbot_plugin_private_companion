"""Regression tests for fast-mode (model_tag) TTS translation deduplication,
non-voice turn cleanup, authoring repair span alignment, and Together payload splitting."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
import json
from types import SimpleNamespace as NS
import unittest

from tests import test_astrbot_staging_host as _host_import  # noqa: F401 - isolate AstrBot SDK
from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.agent.tool import ToolSet
from astrbot.core.message.components import Plain, Record
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import LLMResponse, ProviderRequest, TokenUsage

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_media_prompt import finalize_core_reply_media_prompt
from astrbot_host.core_reply_native_send import SendMessageToUserTool
from astrbot_host.core_reply_segmentation import _StreamingVoiceProtocolFilter, prepare_core_reply_segmentation
from astrbot_host.core_reply_voice import (
    _captured_speech,
    capture_core_voice_message,
    clean_core_voice_response_text,
    observe_core_voice_response,
    prepare_core_reply_voice_message,
    voice_turn_note,
)
from astrbot_host.core_reply_voice_authoring import (
    bind_core_voice_authoring,
    restore_core_voice_authoring,
)
from astrbot_host.native_extensions.together.speech_methods import TogetherSpeechMethods
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_markup import visible_speech
from companion_v2.conversation.voice_reply import (
    VoiceReplyPolicy,
    _has_chinese_translation,
    detected_speech_language,
    planned_speech,
    separate_spoken,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.system_prompts import catalog
from tests.test_core_reply_voice import FakeEvent


class PromptAlignmentTests(unittest.TestCase):
    """Foreign translation/bilingual prompts must never contradict themselves."""

    def test_foreign_translation_prompt_removes_chinese_tag_contradiction(self):
        for language, sample_foreign in (("ja", "分かった、あとで確認するよ"), ("en", "Got it, I'll check later")):
            with self.subTest(language=language):
                policy = VoiceReplyPolicy(
                    generation_mode="model_tag",
                    trigger_mode="always",
                    language=language,
                    foreign_text_mode="translation",
                )
                instruction = policy.instruction
                self.assertNotIn("<pc_tts>晚安，早点休息呀。</pc_tts>", instruction)
                self.assertIn("禁止先写一遍中文正文", instruction)
                self.assertIn("不加括号", instruction)
                self.assertIn("反例（禁止）", instruction)
                self.assertIn(sample_foreign, instruction)
                self.assertIn("每个语音标签后紧接", instruction)
                self.assertIn("完整对应", instruction)

    def test_foreign_bilingual_prompt_forbids_leading_duplicate_and_labels(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            language="ja",
            foreign_text_mode="bilingual",
        )
        instruction = policy.instruction
        self.assertNotIn("<pc_tts>晚安，早点休息呀。</pc_tts>", instruction)
        self.assertIn("不要在标签前重复写一遍相同中文", instruction)
        self.assertIn("不加括号", instruction)

    def test_chinese_and_custom_override_prompts_remain_compatible(self):
        zh_policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", language="zh")
        self.assertIn(catalog.VOICE_RULES, zh_policy.instruction)
        custom = zh_policy.instruction_with_rules("自定义语音规则")
        self.assertIn("自定义语音规则", custom)
        self.assertNotIn("<pc_tts>", custom)


class FastTagTranslationDedupTests(unittest.TestCase):
    """Core parser coverage across A1-A4, B1, C1-C5, E1-E2, F1-F14 and negative redlines."""

    ja_tr = VoiceReplyPolicy(
        trigger_mode="always", generation_mode="model_tag", language="ja", foreign_text_mode="translation",
    )
    en_tr = VoiceReplyPolicy(
        trigger_mode="always", generation_mode="model_tag", language="en", foreign_text_mode="translation",
    )
    ja_bi = VoiceReplyPolicy(
        trigger_mode="always", generation_mode="model_tag", language="ja", foreign_text_mode="bilingual",
    )
    zh = VoiceReplyPolicy(
        trigger_mode="always", generation_mode="model_tag", language="zh", foreign_text_mode="translation",
    )

    def test_translation_turn_asks_for_one_visible_answer(self):
        for policy in (self.ja_tr, self.en_tr, self.zh, self.ja_bi):
            note = voice_turn_note({"voice_reply_policy": policy})
            self.assertEqual("同一意思只答一次" in note, policy in (self.ja_tr, self.en_tr))

    def test_shortened_translation_matches_on_both_sides_of_voice_boundary(self):
        first = "视频我这边没加载出来，可你说的“片尾”…导演大人自己也说了只是测试嘛。"
        shorter = "视频我这边没加载出来，不过老大都说是测试了嘛。"
        speech = "動画は見られなかったけど、テストだったんだよね。"
        tag = f'<pc_tts lang="ja">{speech}</pc_tts>'
        for source, expected in (
            (first + "\n\n" + tag + shorter, first),
            (first + tag + "\n\n" + shorter, first),
            (tag + first + "\n\n" + shorter, first),
            (first + tag + shorter.rstrip("。") + "！！", first),
            (first + tag + shorter + "发张截图吧。", first + "发张截图吧。"),
            (tag + first + "\n\n" + shorter + "\n再试试吧。", first + "\n再试试吧。"),
            (first + tag + first, first),
        ):
            with self.subTest(source=source):
                self.assertEqual(separate_spoken(source, self.ja_tr), (expected, ((0, speech),)))
                for step in (1, 7, len(source)):
                    stream = _StreamingVoiceProtocolFilter(self.ja_tr)
                    parts = [stream.feed(source[i:i + step]) for i in range(0, len(source), step)]
                    self.assertEqual(("".join(parts) + stream.finish()).strip(), expected)
                    self.assertEqual(stream.visible_text.strip(), expected)
                    self.assertEqual(stream.voice_spans(), ((0, speech, "ja", False),))

    def test_same_opening_preserves_corrections_separate_tags_and_other_targets(self):
        opening = "视频我这边没加载出来，"
        tag = '<pc_tts lang="ja">テストだよ。</pc_tts>'
        for original, followup in (
            ("导演说今天是第2次测试。", "导演说今天是第3次测试。"),
            ("导演说今天是测试。", "导演说今天不是测试。"),
            ("导演说今天是测试。", "导演说今天是测试吗？"),
            ("导演说大家今天继续做测试。", "明天继续做测试。"),
            ("导演说今天是测试。", "请再发一次。"),
        ):
            first, second = opening + original, opening + followup
            source = first + tag + second
            self.assertEqual(separate_spoken(source, self.ja_tr)[0], first + second)
            stream = _StreamingVoiceProtocolFilter(self.ja_tr)
            self.assertEqual("".join(stream.feed(c) for c in source) + stream.finish(), first + second)

        line = opening + "麻烦发张截图吧。"
        for source in (
            tag + line + "\n\n" + tag + line,
            f'<pc_reply slot="1">{line}</pc_reply><pc_reply slot="2">{tag}{line}</pc_reply>',
            f'<pc_tts style="sing">テストだよ。</pc_tts>{line}\n\n{line}',
            tag + line + f"\n\n`{line}`",
        ):
            self.assertEqual(separate_spoken(source, self.ja_tr)[0].count(line), 2)
            stream = _StreamingVoiceProtocolFilter(self.ja_tr)
            events = stream.feed_routed(source) + stream.finish_routed()
            self.assertEqual("".join(value for kind, value in events if kind == "text").count(line), 2)

    def test_a1_variants_dedup_preceding_prose_and_trailing_translation(self):
        cases = (
            (
                "A1_exact",
                self.ja_tr,
                "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>今天辛苦啦，早点休息吧。",
                "今天辛苦啦，早点休息吧。",
                ((0, "今日もお疲れ様、ゆっくり休んでね。"),),
            ),
            (
                "A1b_punct",
                self.ja_tr,
                "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>今天辛苦啦，早点休息吧！",
                "今天辛苦啦，早点休息吧。",
                ((0, "今日もお疲れ様、ゆっくり休んでね。"),),
            ),
            (
                "A1c_newline",
                self.ja_tr,
                "今天辛苦啦，早点休息吧。\n<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>\n今天辛苦啦，早点休息吧。",
                "今天辛苦啦，早点休息吧。",
                ((0, "今日もお疲れ様、ゆっくり休んでね。"),),
            ),
            (
                "A1d_paraphrase",
                self.ja_tr,
                "今天辛苦啦，早点休息呀。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>今天也辛苦了，好好休息吧。",
                "今天辛苦啦，早点休息呀。",
                ((0, "今日もお疲れ様、ゆっくり休んでね。"),),
            ),
            (
                "A1e_pc_voice",
                self.ja_tr,
                "晚安，早点休息。<pc_voice>おやすみ、ゆっくり休んでね。</pc_voice>晚安，早点休息。",
                "晚安，早点休息。",
                ((0, "おやすみ、ゆっくり休んでね。"),),
            ),
            (
                "A1f_en_translation",
                self.en_tr,
                "晚安，早点休息呀。<pc_tts>Good night, get some rest.</pc_tts>晚安，早点休息呀。",
                "晚安，早点休息呀。",
                ((0, "Good night, get some rest."),),
            ),
        )
        for name, policy, source, expected_vis, expected_spans in cases:
            with self.subTest(name=name):
                visible, spans = separate_spoken(source, policy)
                self.assertEqual(visible, expected_vis)
                self.assertEqual(spans, expected_spans)

    def test_a2_preceding_chinese_without_trailing_translation_never_leaks_foreign_text(self):
        source = "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>"
        visible, spans = separate_spoken(source, self.ja_tr)
        self.assertEqual(visible, "今天辛苦啦，早点休息吧。")
        self.assertEqual(spans, ((0, "今日もお疲れ様、ゆっくり休んでね。"),))
        # Span must sit strictly inside the visible segment so delivery captures it.
        core = {"_voice_authored": {"visible": visible, "spans": spans, "cursor": 0, "used": set()}}
        self.assertEqual(_captured_speech(core, visible), "今日もお疲れ様、ゆっくり休んでね。")

    def test_a3_multi_segment_trailing_appendix_rebinds_in_translation_mode(self):
        translated_appendix = (
            "第一句你好呀。\n第二句早点睡。\n"
            "<pc_tts>こんにちは。</pc_tts>第一句你好呀。\n"
            "<pc_tts>おやすみ。</pc_tts>第二句早点睡。"
        )
        visible, spans = separate_spoken(translated_appendix, self.ja_tr)
        self.assertEqual(visible, "第一句你好呀。\n第二句早点睡。")
        self.assertEqual(spans, ((0, "こんにちは。"), (8, "おやすみ。")))

        bare_appendix = (
            f"第一句你好呀。\n{LLM_SEGMENT_MARKER}\n第二句早点睡。\n"
            "<pc_tts>こんにちは。</pc_tts>\n<pc_tts>おやすみ。</pc_tts>"
        )
        vis_bare, spans_bare = separate_spoken(bare_appendix, self.ja_tr)
        parts = SegmentationPolicy(enabled=True, llm_controlled=True).parts(vis_bare)
        self.assertEqual(parts, ("第一句你好呀。\n", "第二句早点睡。"))
        self.assertEqual(planned_speech(vis_bare, parts, spans_bare, self.ja_tr), ("こんにちは。", "おやすみ。"))

    def test_a4_prefix_and_suffix_around_duplicated_clause_are_preserved(self):
        exact = (
            "先喝口水吧。今天辛苦啦，早点休息吧。"
            "<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>"
            "今天辛苦啦，早点休息吧。明天见。"
        )
        vis, spans = separate_spoken(exact, self.ja_tr)
        self.assertEqual(vis, "先喝口水吧。今天辛苦啦，早点休息吧。明天见。")
        self.assertEqual(spans, ((6, "今日もお疲れ様、ゆっくり休んでね。"),))

        paraphrase = (
            "先喝口水吧。今天辛苦啦，早点休息呀。"
            "<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>"
            "今天也辛苦了，好好休息吧。明天见。"
        )
        vis_p, spans_p = separate_spoken(paraphrase, self.ja_tr)
        self.assertEqual(vis_p, "先喝口水吧。今天辛苦啦，早点休息呀。明天见。")
        self.assertEqual(spans_p, ((6, "今日もお疲れ様、ゆっくり休んでね。"),))

    def test_b1_bilingual_dedups_leading_chinese_and_keeps_anchored_foreign_span(self):
        source = "晚安，好好休息。<pc_tts>おやすみ、ゆっくり休んでね。</pc_tts>晚安，好好休息。"
        visible, spans = separate_spoken(source, self.ja_bi)
        self.assertEqual(visible, "おやすみ、ゆっくり休んでね。晚安，好好休息。")
        self.assertEqual(spans, ((0, "おやすみ、ゆっくり休んでね。"),))
        self.assertTrue(visible[spans[0][0]:].startswith(visible_speech(spans[0][1])))

    def test_c1_to_c5_short_chinese_translations_are_recognized(self):
        for phrase in ("嗯嗯", "哈哈", "明白", "收到", "加油", "太棒", "当然", "好嘞", "行"):
            with self.subTest(phrase=phrase):
                self.assertTrue(_has_chinese_translation(phrase, speech="うんうん"))
        for source, expected_vis, expected_speech in (
            ("<pc_tts>うんうん</pc_tts>嗯嗯", "嗯嗯", "うんうん"),
            ("<pc_tts>あはは</pc_tts>哈哈", "哈哈", "あはは"),
            ("<pc_tts>わかった</pc_tts>明白", "明白", "わかった"),
            ("嗯嗯<pc_tts>うんうん</pc_tts>嗯嗯", "嗯嗯", "うんうん"),
            ("<pc_tts>はい</pc_tts>行", "行", "はい"),
        ):
            with self.subTest(source=source):
                visible, spans = separate_spoken(source, self.ja_tr)
                self.assertEqual(visible, expected_vis)
                self.assertEqual(spans, ((0, expected_speech),))

    def test_e1_e2_and_f1_to_f9_labels_parens_multi_seg_and_directions(self):
        cases = (
            ("E1_zh_both", self.zh, "晚安，早点休息呀。<pc_tts>晚安，早点休息呀。</pc_tts>晚安，早点休息呀。", "晚安，早点休息呀。", ((0, "晚安，早点休息呀。"),)),
            ("E2_zh_tail", self.zh, "<pc_tts>晚安，早点休息呀。</pc_tts>晚安，早点休息呀。", "晚安，早点休息呀。", ((0, "晚安，早点休息呀。"),)),
            ("F1_paren", self.ja_tr, "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>（今天辛苦啦，早点休息吧。）", "今天辛苦啦，早点休息吧。", ((0, "今日もお疲れ様、ゆっくり休んでね。"),)),
            ("F2_label", self.ja_tr, "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>\n翻译：今天辛苦啦，早点休息吧。", "今天辛苦啦，早点休息吧。", ((0, "今日もお疲れ様、ゆっくり休んでね。"),)),
            ("F3_zh_paren", self.zh, "今天辛苦啦，早点休息吧。<pc_tts>今天辛苦啦，早点休息吧。</pc_tts>（今天辛苦啦，早点休息吧。）", "今天辛苦啦，早点休息吧。", ((0, "今天辛苦啦，早点休息吧。"),)),
            ("F3b_zh_paren_keeps_next", self.zh, "<pc_tts>晚安。</pc_tts>（晚安。）明天见。", "晚安。明天见。", ((0, "晚安。"),)),
            ("F4_interleaved_multi", self.ja_tr, "第一句你好呀。<pc_tts>こんにちは。</pc_tts>第一句你好呀。\n第二句早点睡。<pc_tts>おやすみ。</pc_tts>第二句早点睡。", "第一句你好呀。\n第二句早点睡。", ((0, "こんにちは。"), (8, "おやすみ。"))),
            ("F5_vocative_paraphrase", self.ja_tr, "宝贝今天辛苦啦，早点休息吧~<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>今天也辛苦了，早点休息哦。", "宝贝今天辛苦啦，早点休息吧~", ((0, "今日もお疲れ様、ゆっくり休んでね。"),)),
            ("F8_seg_marker_before_tag", self.ja_tr, f"今天辛苦啦。{LLM_SEGMENT_MARKER}<pc_tts>今日もお疲れ様。</pc_tts>今天辛苦啦。", "今天辛苦啦。", ((0, "今日もお疲れ様。"),)),
            ("F9_bracket_direction", self.ja_tr, "今天辛苦啦，早点休息吧。<pc_tts>[温柔]今日もお疲れ様、ゆっくり休んでね。</pc_tts>今天辛苦啦，早点休息吧。", "今天辛苦啦，早点休息吧。", ((0, "[温柔]今日もお疲れ様、ゆっくり休んでね。"),)),
            ("F13_zh_multi_preceding", self.zh, "第一句。<pc_tts>第一句。</pc_tts>\n第二句。<pc_tts>第二句。</pc_tts>", "第一句。\n第二句。", ((0, "第一句。"), (5, "第二句。"))),
        )
        for name, policy, source, expected_vis, expected_spans in cases:
            with self.subTest(name=name):
                visible, spans = separate_spoken(source, policy)
                self.assertEqual(visible, expected_vis)
                self.assertEqual(spans, expected_spans)

    def test_negative_preservation_redlines_never_drop_distinct_prose(self):
        cases = (
            ("F6_distinct_short", "先喝口水吧。<pc_tts>おやすみ。</pc_tts>晚安。", "先喝口水吧。晚安。", ((6, "おやすみ。"),)),
            ("F7_distinct_long", "代码我已经改好了，链接发给你了。<pc_tts>おやすみ。</pc_tts>晚安。", "代码我已经改好了，链接发给你了。晚安。", ((16, "おやすみ。"),)),
            ("F10_intentional_repeat_two_tags", "<pc_tts>ありがとう。</pc_tts>谢谢。\n<pc_tts>ありがとう。</pc_tts>谢谢。", "谢谢。\n谢谢。", ((0, "ありがとう。"), (4, "ありがとう。"))),
            ("F11_negation_flip", "我喜欢你。<pc_tts>好きじゃないよ。</pc_tts>我不喜欢你。", "我喜欢你。我不喜欢你。", ((5, "好きじゃないよ。"),)),
            ("F12_question_flip", "你喜欢我。<pc_tts>私のこと好き？</pc_tts>你喜欢我吗？", "你喜欢我。你喜欢我吗？", ((5, "私のこと好き？"),)),
            ("F14_no_steal_prev_translation", "<pc_tts>Hello.</pc_tts>你好。<pc_tts>Goodbye.</pc_tts>", "你好。Goodbye.", ((0, "Hello."), (3, "Goodbye."))),
            ("N1_shared_today", "今天天气真好。<pc_tts>今日は暖かい服を着てね。</pc_tts>今天记得多穿衣服。", "今天天气真好。今天记得多穿衣服。", ((7, "今日は暖かい服を着てね。"),)),
            ("N2_shared_prefix", "我今天去吃火锅了。<pc_tts>今日は川辺に行きたいな。</pc_tts>我今天想去江边吹吹风。", "我今天去吃火锅了。我今天想去江边吹吹风。", ((9, "今日は川辺に行きたいな。"),)),
            ("N9_shared_noun", "我已经把文件发给你了。<pc_tts>ファイルを確認してね。</pc_tts>你记得查收一下文件哦。", "我已经把文件发给你了。你记得查收一下文件哦。", ((11, "ファイルを確認してね。"),)),
            ("N10_continuation", "先休息一会儿吧。<pc_tts>休んだらまた続けよう。</pc_tts>休息完我们再继续。", "先休息一会儿吧。休息完我们再继续。", ((8, "休んだらまた続けよう。"),)),
        )
        for name, source, expected_vis, expected_spans in cases:
            with self.subTest(name=name):
                visible, spans = separate_spoken(source, self.ja_tr)
                self.assertEqual(visible, expected_vis)
                self.assertEqual(spans, expected_spans)


class NonVoiceTurnAndPostCleanupTests(unittest.TestCase):
    """Non-voice turns with configured model_tag policy and post-voice cleanup safety net."""

    def test_d1_to_d3_non_voice_turn_uses_configured_policy_without_synthesizing(self):
        ja_static = VoiceReplyPolicy(
            trigger_mode="always", generation_mode="model_tag", language="ja", foreign_text_mode="translation",
        )
        zh_static = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", language="zh")
        cases = (
            ("D1_ja_tr", ja_static, "<pc_tts>おやすみ。</pc_tts>晚安。", "晚安。"),
            ("D2_zh_dup", zh_static, "晚安。<pc_tts>晚安。</pc_tts>", "晚安。"),
            ("D3_ja_tr_both", ja_static, "晚安。<pc_tts>おやすみ。</pc_tts>晚安。", "晚安。"),
        )
        for name, configured, source, expected in cases:
            with self.subTest(name=name, stage="observe"):
                event = FakeEvent()
                event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
                    "prepared": {
                        "event_ref": f"non-voice-{name}",
                        "voice_reply_policy": None,
                        "configured_voice_reply_policy": configured,
                    }
                })
                response = LLMResponse(role="assistant", completion_text=source)
                observe_core_voice_response(event, response)
                self.assertEqual(response.completion_text, expected)
                self.assertNotIn("_voice_authored", event.get_extra(CORE_REPLY_CONTEXT_EXTRA))

            with self.subTest(name=name, stage="capture_message"):
                event = FakeEvent()
                event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
                    "prepared": {
                        "event_ref": f"non-voice-msg-{name}",
                        "voice_reply_policy": None,
                        "configured_voice_reply_policy": configured,
                    }
                })
                cleaned = capture_core_voice_message(event, MessageChain(chain=[Plain(source)]))
                self.assertEqual(cleaned.get_plain_text(), expected)
                self.assertNotIn("_voice_authored", event.get_extra(CORE_REPLY_CONTEXT_EXTRA))

    def test_post_voice_cleanup_dedups_plain_mode_and_remaps_authored_spans(self):
        event = FakeEvent()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": {"event_ref": "post-clean", "voice_reply_policy": None},
        })
        # Even without any voice policy, stripping a stray tag that separated two identical
        # halves is caught by the post-voice cleanup safety net.
        response = LLMResponse(
            role="assistant",
            completion_text="今天辛苦啦，早点休息吧。<pc_tts></pc_tts>今天辛苦啦，早点休息吧。",
        )
        observe_core_voice_response(event, response)
        removed = clean_core_voice_response_text(event, response)
        self.assertEqual(removed, 1)
        self.assertEqual(response.completion_text, "今天辛苦啦，早点休息吧。")

        # When _voice_authored is present and post-voice halving trims the second half,
        # span offsets anchored in the trimmed second half remap cleanly into the kept copy.
        event2 = FakeEvent()
        doubled = "今天辛苦啦，早点休息吧。今天辛苦啦，早点休息吧。"
        event2.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "_voice_authored": {
                "visible": doubled,
                "spans": ((12, "今日もお疲れ様、ゆっくり休んでね。"),),
                "cursor": 0,
                "used": set(),
            }
        })
        response2 = LLMResponse(role="assistant", completion_text=doubled)
        removed2 = clean_core_voice_response_text(event2, response2)
        self.assertEqual(removed2, 1)
        self.assertEqual(response2.completion_text, "今天辛苦啦，早点休息吧。")
        self.assertEqual(
            _captured_speech(event2.get_extra(CORE_REPLY_CONTEXT_EXTRA), response2.completion_text),
            "今日もお疲れ様、ゆっくり休んでね。",
        )


class _RepairProvider:
    provider_config = {"id": "core-reply-provider"}

    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def get_model(self):
        return "core-reply-model"

    async def text_chat(self, **kwargs):
        self.calls.append({"contexts": deepcopy(kwargs["contexts"]), "func_tool": kwargs["func_tool"]})
        output = self.outputs.pop(0)
        return LLMResponse(role="assistant", completion_text=output, usage=TokenUsage(input_other=50, output=10))


class _RepairHooks(BaseAgentRunHooks):
    async def on_agent_done(self, run_context, response):
        event = run_context.context.event
        observe_core_voice_response(event, response)
        restore_core_voice_authoring(event)


def _voice_plan(*speeches):
    return json.dumps(
        {"segments": [{"index": i, "speech": s} for i, s in enumerate(speeches, 1)]},
        ensure_ascii=False,
    )


class AuthoringRepairWrongLanguageTests(unittest.IsolatedAsyncioTestCase):
    """Wrong-language repair must strip raw tags before building plan['visible'] so spans never drop."""

    async def test_wrong_language_tagged_draft_repairs_and_delivers_repaired_japanese_audio(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy(
            generation_mode="model_tag", segment_mode="each", language="ja", foreign_text_mode="translation",
        )
        prepared = {
            "context": object(),
            "event_id": "repair-lang-1",
            "event_ref": "repair-lang-1",
            "channel": "private",
            "native_input": NS(text="今天怎么样"),
            "voice_reply_policy": policy,
            "voice_provider_instruction": "",
        }
        rendered = []

        async def render(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def allow(*_):
            return Outcome.success(True)

        async def prepare(current, message, check, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=render, delivery=None,
                authorize=check, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=allow, prepare_send=prepare)
        prepare_core_reply_segmentation(event)
        provider = _RepairProvider(
            "<pc_tts>你好呀，今天怎么样？</pc_tts>你好呀，今天怎么样？",
            _voice_plan("こんにちは、今日はどう？"),
        )
        req = ProviderRequest(
            prompt="今天怎么样",
            system_prompt="角色身份",
            func_tool=ToolSet(tools=[SendMessageToUserTool()]),
        )
        runner = ToolLoopAgentRunner()
        run = NS(context=NS(event=event), messages=[])
        await runner.reset(
            provider=provider, request=req, run_context=run, tool_executor=None, agent_hooks=_RepairHooks(),
        )
        finalize_core_reply_media_prompt(event, run)
        bind_core_voice_authoring(event, runner)
        async for _ in runner.step():
            pass
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain(runner.final_llm_resp.completion_text)]))

        # Repair LLM must receive clean visible text (without raw <pc_tts> markup).
        self.assertEqual(len(provider.calls), 2)
        repair_payload = json.loads(provider.calls[1]["contexts"][1].content)
        self.assertEqual(repair_payload["segments"], [{"index": 1, "text": "你好呀，今天怎么样？"}])
        # Final delivered text is deduplicated and repaired Japanese audio is actually synthesized.
        self.assertEqual(rendered, ["こんにちは、今日はどう？"])
        self.assertEqual([[type(part) for part in msg.chain] for msg in event.sent], [[Plain], [Record]])
        self.assertEqual(event.sent[0].get_plain_text(), "你好呀，今天怎么样？")

    async def test_wrong_language_multi_segment_tagged_draft_aligns_every_segment(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy(
            generation_mode="model_tag", segment_mode="each", language="ja", foreign_text_mode="translation",
        )
        prepared = {
            "context": object(),
            "event_id": "repair-lang-2",
            "event_ref": "repair-lang-2",
            "channel": "private",
            "native_input": NS(text="跟我说晚安"),
            "voice_reply_policy": policy,
            "voice_provider_instruction": "",
            "segmentation_settings": {**asdict(SegmentationPolicy(min_segment_chars=2)), "part_gap_ms": 0},
        }
        rendered = []

        async def render(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def allow(*_):
            return Outcome.success(True)

        async def prepare(current, message, check, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=render, delivery=None,
                authorize=check, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=allow, prepare_send=prepare)
        prepare_core_reply_segmentation(event)
        provider = _RepairProvider(
            "第一句晚安。<pc_tts>第一句晚安。</pc_tts>第一句晚安。明天见。",
            _voice_plan("おやすみ。", "また明日。"),
        )
        req = ProviderRequest(prompt="跟我说晚安", system_prompt="角色身份", func_tool=ToolSet(tools=[]))
        runner = ToolLoopAgentRunner()
        run = NS(context=NS(event=event), messages=[])
        await runner.reset(
            provider=provider, request=req, run_context=run, tool_executor=None, agent_hooks=_RepairHooks(),
        )
        finalize_core_reply_media_prompt(event, run)
        bind_core_voice_authoring(event, runner)
        async for _ in runner.step():
            pass
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain(runner.final_llm_resp.completion_text)]))

        self.assertEqual([m.get_plain_text() for m in event.sent if m.get_plain_text()], ["第一句晚安。", "明天见。"])
        self.assertEqual(rendered, ["おやすみ。", "また明日。"])


class TogetherSplitTtsPayloadTests(unittest.TestCase):
    """Together direct-speech payload splitting supports pc_voice and deduplicates repeated translations."""

    def test_split_tts_payload_dedups_and_supports_tag_variants(self):
        cases = (
            (
                "standard_ja",
                "<pc_tts>おやすみ。</pc_tts>晚安。",
                ("おやすみ。", "晚安。"),
            ),
            (
                "duplicated_zh_around_ja",
                "晚安，好好休息呀。<pc_tts>おやすみ、ゆっくり休んでね。</pc_tts>晚安，好好休息呀。",
                ("おやすみ、ゆっくり休んでね。", "晚安，好好休息呀。"),
            ),
            (
                "pc_voice_duplicated",
                "晚安，好好休息呀。<pc_voice>おやすみ、ゆっくり休んでね。</pc_voice>晚安，好好休息呀。",
                ("おやすみ、ゆっくり休んでね。", "晚安，好好休息呀。"),
            ),
            (
                "fullwidth_pc_tts",
                "晚安，好好休息呀。＜pc_tts＞おやすみ、ゆっくり休んでね。＜/pc_tts＞晚安，好好休息呀。",
                ("おやすみ、ゆっくり休んでね。", "晚安，好好休息呀。"),
            ),
            (
                "bare_trailing_foreign",
                "今天辛苦啦，早点休息吧。<pc_tts>今日もお疲れ様、ゆっくり休んでね。</pc_tts>",
                ("今日もお疲れ様、ゆっくり休んでね。", "今天辛苦啦，早点休息吧。"),
            ),
            (
                "ttts_typo",
                "晚安，好好休息呀。<ttts>おやすみ。</ttts>晚安，好好休息呀。",
                ("おやすみ。", "晚安，好好休息呀。"),
            ),
            (
                "tag_only_fallback_strips_cues",
                "<pc_tts>[soft]おやすみ。</pc_tts>",
                ("[soft]おやすみ。", "おやすみ。"),
            ),
            (
                "non_chinese_visible_preserved",
                "<pc_tts>おやすみ。</pc_tts>Good night.",
                ("おやすみ。", "Good night."),
            ),
            (
                "plain_without_tags",
                "今天一起看星星吧。",
                ("今天一起看星星吧。", "今天一起看星星吧。"),
            ),
        )
        for name, raw, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(TogetherSpeechMethods._split_tts_payload(raw), expected)


class StreamingVoiceRestatementDedupTests(unittest.TestCase):
    """Streaming _StreamingVoiceProtocolFilter matches batch separate_spoken() on post-tag restatements."""

    ja_tr = VoiceReplyPolicy(
        trigger_mode="always",
        generation_mode="model_tag",
        language="ja",
        foreign_text_mode="translation",
        segment_mode="whole",
        conversion_scope="full",
        direction_mode="fishaudio",
    )
    zh = VoiceReplyPolicy(
        trigger_mode="always",
        generation_mode="model_tag",
        language="zh",
        foreign_text_mode="translation",
        segment_mode="whole",
        conversion_scope="full",
        direction_mode="fishaudio",
    )
    ja_bi = VoiceReplyPolicy(
        trigger_mode="always",
        generation_mode="model_tag",
        language="ja",
        foreign_text_mode="bilingual",
        segment_mode="whole",
        conversion_scope="full",
        direction_mode="fishaudio",
    )

    @staticmethod
    def _run_stream(policy, source, step):
        filt = _StreamingVoiceProtocolFilter(policy)
        out = [filt.feed(source[i:i + step]) for i in range(0, len(source), step)]
        out.append(filt.finish())
        return "".join(out), filt.voice_spans(), filt.visible_text

    def test_incident_1348_zh_inside_ja_translation_dedups_across_chunk_sizes(self):
        source = (
            "<pc_tts>突然说什么呢</pc_tts>突然说什么呢\n"
            f"{LLM_SEGMENT_MARKER}\n"
            "<pc_tts>外面确实有人这么叫过，不过归根结底也只是每天多练了多少的差距罢了</pc_tts>"
            "外面确实有人这么叫过，不过归根结底也只是每天多练了多少的差距罢了"
        )
        expected = (
            "突然说什么呢\n"
            f"{LLM_SEGMENT_MARKER}\n"
            "外面确实有人这么叫过，不过归根结底也只是每天多练了多少的差距罢了"
        )
        batch_vis, batch_spans = separate_spoken(source, self.ja_tr)
        self.assertEqual(batch_vis, expected)
        self.assertEqual([detected_speech_language(sp) for _, sp in batch_spans], ["zh", "zh"])
        for step in (1, 4, 7, len(source)):
            with self.subTest(step=step):
                stream_vis, stream_spans, visible_text = self._run_stream(self.ja_tr, source, step)
                self.assertEqual(stream_vis, expected)
                self.assertEqual(visible_text, expected)
                self.assertEqual([detected_speech_language(sp) for _, sp, _, _ in stream_spans], ["zh", "zh"])

    def test_streaming_and_batch_dedup_variants_in_ja_translation(self):
        cases = (
            ("cue_and_punct", "<pc_tts>[sigh] 突然说什么呢。</pc_tts>突然说什么呢", "突然说什么呢。"),
            ("explicit_zh_lang", '<pc_tts lang="zh">突然说什么呢</pc_tts>突然说什么呢', "突然说什么呢"),
            ("parenthesized", "<pc_tts>突然说什么呢</pc_tts>（突然说什么呢）", "突然说什么呢"),
            ("label_prefixed", "<pc_tts>突然说什么呢</pc_tts>翻译：突然说什么呢", "突然说什么呢"),
            ("newline_copy", "<pc_tts>突然说什么呢</pc_tts>\n突然说什么呢", "突然说什么呢"),
            ("short_two_chars", "<pc_tts>干嘛</pc_tts>干嘛", "干嘛"),
            (
                "punct_before_split_marker",
                f"<pc_tts>突然说什么呢。</pc_tts>突然说什么呢\n{LLM_SEGMENT_MARKER}\n下一句",
                f"突然说什么呢。\n{LLM_SEGMENT_MARKER}\n下一句",
            ),
            ("fallback_foreign_ja_dup", "<pc_tts>何言ってるの</pc_tts>何言ってるの", "何言ってるの"),
            ("fallback_foreign_en_dup", "<pc_tts>Hello</pc_tts>Hello", "Hello"),
        )
        for name, source, expected in cases:
            with self.subTest(name=name):
                batch_vis, _ = separate_spoken(source, self.ja_tr)
                self.assertEqual(batch_vis.strip(), expected)
                for step in (1, 4, len(source)):
                    stream_vis, _, _ = self._run_stream(self.ja_tr, source, step)
                    self.assertEqual(stream_vis, expected)

    def test_non_translation_modes_dedup_post_tag_restatement(self):
        cases = (
            ("zh_exact", self.zh, "<pc_tts>突然说什么呢</pc_tts>突然说什么呢", "突然说什么呢"),
            ("zh_paren_with_next", self.zh, "<pc_tts>晚安。</pc_tts>（晚安。）明天见。", "晚安。明天见。"),
            ("ja_bilingual_dup", self.ja_bi, "<pc_tts>おやすみ</pc_tts>おやすみ", "おやすみ"),
            ("ja_bilingual_trans", self.ja_bi, "<pc_tts>おやすみ</pc_tts>晚安", "おやすみ晚安"),
        )
        for name, policy, source, expected in cases:
            with self.subTest(name=name):
                batch_vis, _ = separate_spoken(source, policy)
                self.assertEqual(batch_vis, expected)
                for step in (1, 4, len(source)):
                    stream_vis, _, _ = self._run_stream(policy, source, step)
                    self.assertEqual(stream_vis, expected)

    def test_distinct_chinese_continuation_preserved_with_fast_fail(self):
        cases = (
            ("diff_zh_after_zh_tag", "<pc_tts>突然说什么呢</pc_tts>不过也无所谓吧", "突然说什么呢不过也无所谓吧"),
            ("comma_continuation_lang_zh", '<pc_tts lang="zh">突然说什么呢</pc_tts>，不过无所谓', "突然说什么呢，不过无所谓"),
            (
                "split_two_zh_tags",
                f"<pc_tts>突然说什么呢</pc_tts>\n{LLM_SEGMENT_MARKER}\n<pc_tts>下一句</pc_tts>",
                f"突然说什么呢\n{LLM_SEGMENT_MARKER}\n下一句",
            ),
            ("shared_prefix_diverges", "<pc_tts>今天天气真好</pc_tts>今天天气真糟糕", "今天天气真好今天天气真糟糕"),
        )
        for name, source, expected in cases:
            with self.subTest(name=name):
                batch_vis, _ = separate_spoken(source, self.ja_tr)
                self.assertEqual(batch_vis, expected)
                for step in (1, 4, len(source)):
                    stream_vis, _, _ = self._run_stream(self.ja_tr, source, step)
                    self.assertEqual(stream_vis, expected)

        # Fast-fail latency check: first mismatching char flushes immediately without waiting for finish().
        filt = _StreamingVoiceProtocolFilter(self.ja_tr)
        self.assertEqual(filt.feed("<pc_tts>突然说什么呢</pc_tts>"), "突然说什么呢")
        self.assertEqual(filt.feed("不"), "不")
        self.assertEqual(filt.feed("过算了") + filt.finish(), "过算了")


if __name__ == "__main__":
    unittest.main()
