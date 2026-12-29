# -*- coding: utf-8 -*-
"""A1 纯策略与提示注入测试：口语节奏层。"""
import unittest

from companion_v2.conversation.voice_prosody import (
    NEUTRAL_SHAPE, ProsodySettings, Shape, choose_shape, coerce_shape,
    direction_emotion, parse_prosody, rhythm_hint, shape_from_policy, tidy_speech_node,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from astrbot_host.core_reply_voice import voice_turn_note
from astrbot_host.core_reply_voice_authoring import _build_repair_messages


class ParseProsodyTests(unittest.TestCase):
    def test_defaults_are_off_and_neutral(self):
        settings = parse_prosody({})
        self.assertFalse(settings.enabled)
        self.assertTrue(settings.rhythm)
        self.assertTrue(settings.tidy)
        self.assertFalse(settings.shape_enabled)
        self.assertTrue(settings.emotion_shape)
        for code in ("zh", "ja", "en"):
            self.assertEqual(settings.shape_for(code), NEUTRAL_SHAPE)

    def test_invalid_numeric_and_eq_fall_back_to_neutral(self):
        settings = parse_prosody({
            "voice_prosody_enabled": True,
            "voice_prosody_zh_pitch": 9.0,
            "voice_prosody_zh_tempo": "fast",
            "voice_prosody_zh_eq": "equalizer=f=10:g=99",
            "voice_prosody_ja_pitch": float("nan"),
            "voice_prosody_ja_tempo": True,
            "voice_prosody_en_pitch": 1.04,
            "voice_prosody_en_tempo": 0.95,
            "voice_prosody_en_eq": "WARM",
            "voice_prosody_shape_enabled": "false",
        })
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.shape_for("zh"), NEUTRAL_SHAPE)
        self.assertEqual(settings.shape_for("ja"), NEUTRAL_SHAPE)
        self.assertFalse(settings.shape_enabled)
        self.assertEqual(settings.shape_for("en"), Shape(1.04, 0.95, "warm"))

    def test_none_or_non_mapping_is_safe(self):
        self.assertFalse(parse_prosody(None).enabled)
        self.assertFalse(parse_prosody("bad").enabled)  # type: ignore[arg-type]


class RhythmHintTests(unittest.TestCase):
    def test_hint_requires_enabled_and_rhythm(self):
        self.assertEqual(rhythm_hint(ProsodySettings(), "zh"), "")
        self.assertEqual(rhythm_hint(ProsodySettings(enabled=True, rhythm=False), "zh"), "")
        self.assertEqual(rhythm_hint(ProsodySettings(enabled=True), "unknown"), "")
        self.assertEqual(rhythm_hint(None, "zh"), "")

    def test_hint_is_language_specific_single_block(self):
        settings = ProsodySettings(enabled=True)
        zh = rhythm_hint(settings, "zh")
        ja = rhythm_hint(settings, "ja")
        en = rhythm_hint(settings, "en")
        self.assertIn("中文：", zh)
        self.assertNotIn("日语：", zh)
        self.assertIn("日语：", ja)
        self.assertNotIn("中文：", ja)
        self.assertTrue(en.startswith("语音口语节奏（仅本轮朗读）："))
        self.assertEqual(zh.count("语音口语节奏（仅本轮朗读）："), 1)

    def test_hint_has_no_forced_stutter_or_stage_tags(self):
        zh = rhythm_hint(ProsodySettings(enabled=True), "zh")
        self.assertIn("不强加拖音、结巴或固定句尾", zh)
        self.assertIn("保持原意", zh)


class TidySpeechNodeTests(unittest.TestCase):
    def test_collapses_long_ellipsis_and_tilde(self):
        self.assertEqual(tidy_speech_node("我………我再想想。"), "我……我再想想。")
        self.assertEqual(tidy_speech_node("好呀~~~"), "好呀~")
        self.assertEqual(tidy_speech_node("嗯……"), "嗯……")

    def test_keeps_single_and_explicit_punctuation(self):
        for text in ("真的…？", "好呀~", "等等！！！", "3.14 到 4.0", "他说：「好。」", ""):
            self.assertEqual(tidy_speech_node(text), text)

    def test_protects_code_and_urls(self):
        self.assertEqual(tidy_speech_node("看 https://a.cn/~~~ 这里"), "看 https://a.cn/~~~ 这里")
        self.assertEqual(tidy_speech_node("`a~~~b` 和 `x………y`"), "`a~~~b` 和 `x………y`")

    def test_idempotent(self):
        once = tidy_speech_node("好………呀~~~~")
        self.assertEqual(once, tidy_speech_node(once))
        self.assertEqual(tidy_speech_node(""), "")
        self.assertIsNone(tidy_speech_node(None))


class ChooseShapeTests(unittest.TestCase):
    def _settings(self, **kw):
        base = dict(enabled=True, shape_enabled=True, shapes=(("zh", Shape(1.0, 0.98, "off")),))
        base.update(kw)
        return ProsodySettings(**base)

    def test_disabled_returns_neutral(self):
        self.assertEqual(choose_shape(None, "zh"), NEUTRAL_SHAPE)
        self.assertEqual(choose_shape(ProsodySettings(), "zh"), NEUTRAL_SHAPE)
        self.assertEqual(choose_shape(self._settings(enabled=False), "zh"), NEUTRAL_SHAPE)
        self.assertEqual(choose_shape(self._settings(shape_enabled=False), "zh"), NEUTRAL_SHAPE)

    def test_language_profile_and_unknown_language(self):
        self.assertEqual(choose_shape(self._settings(), "zh"), Shape(1.0, 0.98, "off"))
        self.assertEqual(choose_shape(self._settings(), "fr"), NEUTRAL_SHAPE)

    def test_scene_and_local_rate(self):
        settings = self._settings()
        for scene in ("singing", "asmr", "unknown"):
            self.assertEqual(choose_shape(settings, "zh", scene=scene), NEUTRAL_SHAPE)
        self.assertEqual(choose_shape(settings, "zh", local_rate=True), Shape(1.0, 1.0, "off"))

    def test_single_cue_override_respects_explicit_profile(self):
        settings = ProsodySettings(
            enabled=True, shape_enabled=True, emotion_shape=True,
            shapes=(("zh", Shape(1.0, 1.0, "off")), ("ja", Shape(1.01, 1.0, "off"))),
        )
        self.assertEqual(choose_shape(settings, "zh", cues=("excited",)), Shape(1.015, 1.02, "off"))
        self.assertEqual(choose_shape(settings, "zh", cues=("calm",)), Shape(1.0, 0.985, "off"))
        self.assertEqual(choose_shape(settings, "ja", cues=("excited",)), Shape(1.01, 1.0, "off"))
        self.assertEqual(choose_shape(settings, "zh", cues=("excited", "calm")),
                         Shape(1.0, 1.0, "off"))
        self.assertEqual(choose_shape(settings, "zh", cues=()), NEUTRAL_SHAPE)

    def test_emotion_explicitly_off(self):
        settings = ProsodySettings(enabled=True, shape_enabled=True, emotion_shape=False, shapes=(("zh", Shape(1.0, 0.98, "off")),))
        self.assertEqual(choose_shape(settings, "zh", cues=("excited",)), Shape(1.0, 0.98, "off"))


class PolicyFieldTests(unittest.TestCase):
    def test_new_fields_default_off(self):
        policy = VoiceReplyPolicy()
        self.assertFalse(policy.prosody_enabled)
        self.assertFalse(policy.prosody_shape_enabled)
        self.assertTrue(policy.prosody_emotion_shape)
        self.assertEqual(policy.prosody_zh_pitch, 1.0)
        self.assertEqual(policy.prosody_zh_eq, "off")
        self.assertEqual(rhythm_hint(shape_from_policy(policy), "zh"), "")

    def test_invalid_values_coerce_to_neutral(self):
        policy = VoiceReplyPolicy(prosody_enabled="yes", prosody_zh_pitch=2.0,
                                  prosody_zh_tempo=0.1, prosody_ja_eq="bad")
        self.assertFalse(policy.prosody_enabled)
        self.assertEqual(policy.prosody_zh_pitch, 1.0)
        self.assertEqual(policy.prosody_zh_tempo, 1.0)
        self.assertEqual(policy.prosody_ja_eq, "off")

    def test_registry_accepts_multipliers_above_one_and_legacy_settings(self):
        from companion_v2.conversation import reply_settings
        policy = VoiceReplyPolicy(prosody_enabled=True, prosody_zh_pitch=1.02, prosody_ja_tempo=1.03)
        fields = reply_settings.configuration_fields(reply_settings.SegmentationPolicy(), False, 0, policy)
        by_name = {field.field_id.rsplit(".", 1)[-1]: field for field in fields}
        for lang in ("zh", "ja", "en"):
            for key, low, high in (("pitch", 0.96, 1.04), ("tempo", 0.95, 1.05)):
                field = by_name[f"voice_prosody_{lang}_{key}"]
                self.assertEqual(field.validate(low), low)
                self.assertEqual(field.validate(high), high)
        legacy = {name: field.default for name, field in by_name.items() if not name.startswith("voice_prosody_")}
        reply_settings.validate(legacy)
        self.assertFalse(reply_settings.voice_policy(legacy).prosody_enabled)

    def test_snapshot_reads_policy_fields(self):
        policy = VoiceReplyPolicy(prosody_enabled=True, prosody_zh_tempo=0.98)
        settings = shape_from_policy(policy)
        self.assertTrue(settings.enabled)
        self.assertEqual(settings.shape_for("zh"), Shape(1.0, 0.98, "off"))


class PromptInjectionTests(unittest.TestCase):
    def test_turn_note_contains_one_hint_when_enabled(self):
        policy = VoiceReplyPolicy(prosody_enabled=True, language="zh", generation_mode="model_tag")
        note = voice_turn_note({"configured_voice_reply_policy": policy,
                                "voice_reply_policy": policy})
        self.assertEqual(note.count("语音口语节奏（仅本轮朗读）："), 1)
        self.assertIn("中文：", note)

    def test_turn_note_unchanged_when_disabled(self):
        policy = VoiceReplyPolicy(language="zh")
        note = voice_turn_note({"configured_voice_reply_policy": policy,
                                "voice_reply_policy": policy})
        self.assertNotIn("语音口语节奏", note)

    def test_disabled_tag_modes_keep_original_instructions(self):
        for mode, expected in (
            ("adaptive", "本轮语音可用：可按语境自主决定是否输出语音标签。"),
            ("always", "本轮语音可用：请按系统语音规则输出语音标签。"),
            ("request", "本轮已命中语音请求：请按系统语音规则输出语音标签。"),
        ):
            policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode=mode)
            note = voice_turn_note({"configured_voice_reply_policy": policy, "voice_reply_policy": policy})
            self.assertEqual(note, expected)

    def test_asmr_always_skips_rhythm_in_turn_and_repair(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", prosody_enabled=True,
                                  asmr_enabled=True, asmr_mode="always")
        note = voice_turn_note({"configured_voice_reply_policy": policy, "voice_reply_policy": policy})
        self.assertNotIn("语音口语节奏", note)
        repair = _build_repair_messages({"prepared": {}}, policy, ["你好"])
        self.assertNotIn("语音口语节奏", repair[0].content)

    def test_turn_note_uses_turn_language_override(self):
        static = VoiceReplyPolicy(prosody_enabled=True, language="zh", generation_mode="model_tag")
        active = VoiceReplyPolicy(prosody_enabled=True, language="ja", generation_mode="model_tag")
        note = voice_turn_note({"configured_voice_reply_policy": static,
                                "voice_reply_policy": active})
        self.assertIn("日语：", note)
        self.assertNotIn("中文：", note)

    def test_repair_prompt_contains_single_hint(self):
        policy = VoiceReplyPolicy(prosody_enabled=True, language="zh")
        messages = _build_repair_messages({"prepared": {}}, policy, ["你好"])
        content = messages[0].content
        self.assertEqual(content.count("语音口语节奏（仅本轮朗读）："), 1)
        self.assertIn("中文：", content)
        self.assertIn("segments", content)

    def test_plain_text_turn_gets_no_hint(self):
        policy = VoiceReplyPolicy(prosody_enabled=True, language="zh")
        self.assertFalse(policy.uses_model_tags)
        note = voice_turn_note({"configured_voice_reply_policy": policy,
                                "voice_reply_policy": policy})
        self.assertNotIn("语音口语节奏", note)

    def test_repair_prompt_unchanged_when_disabled(self):
        policy = VoiceReplyPolicy(language="zh")
        messages = _build_repair_messages({"prepared": {}}, policy, ["你好"])
        self.assertNotIn("语音口语节奏", messages[0].content)


class DirectionEmotionTests(unittest.TestCase):
    def test_exact_alias_with_tone_prefix_like_qingsheng_anwei(self):
        self.assertEqual(direction_emotion("轻声安慰"), "gentle")
        self.assertEqual(direction_emotion("轻声安慰地"), "gentle")
        self.assertEqual(direction_emotion("带着轻声安慰"), "gentle")
        self.assertEqual(direction_emotion("轻声安慰的语气"), "gentle")
        self.assertEqual(direction_emotion("带着轻声安慰的语气"), "gentle")
        self.assertEqual(direction_emotion("温柔安慰"), "gentle")
        self.assertEqual(direction_emotion("温柔安慰地"), "gentle")
        self.assertEqual(direction_emotion("轻声"), "")
        self.assertEqual(direction_emotion("轻声，开心"), "excited")

    def test_newline_and_non_string_fall_back_without_raising(self):
        self.assertEqual(direction_emotion("开心\n开心"), "")
        self.assertEqual(direction_emotion("开心\n"), "excited")
        self.assertEqual(direction_emotion(""), "")
        self.assertEqual(direction_emotion(None), "")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
