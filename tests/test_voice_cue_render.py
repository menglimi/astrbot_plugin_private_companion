# -*- coding: utf-8 -*-
"""A2 标签兼容测试：按模型族渲染表演控制，未知方括号不误删，非 Fish 模型不泄漏。

对应 04 §7 用例 08-10 的纯函数部分（合成请求捕获另见 integration 测试）。
"""
import unittest

from astrbot_host.voice import _prosody_family_for, render_cues_for


class RenderCuesS1Tests(unittest.TestCase):
    def test_s1_known_chinese_cues_become_parens(self):
        self.assertEqual(
            render_cues_for("s1", "[轻笑]你好呀，[叹气]唉。"),
            "(chuckling)你好呀，(sighing)唉。",
        )

    def test_s1_leaves_unknown_brackets_alone(self):
        text = "看看数组[0]和[A组]。"
        self.assertEqual(render_cues_for("s1", text), text)

    def test_s1_keeps_existing_parens(self):
        text = "(laugh)好呀 (soft tone)注意"
        self.assertEqual(render_cues_for("s1", text), text)


class RenderCuesS2PlusTests(unittest.TestCase):
    def test_s2_converts_paren_cues_to_brackets(self):
        self.assertEqual(
            render_cues_for("s2", "(laugh)好呀 (soft tone)注意（普通说明）(break)"),
            "[laugh]好呀 [soft]注意（普通说明）[pause]",
        )

    def test_drama_and_s3_same_as_s2(self):
        text = "(laugh)好呀 (soft tone)注意"
        expected = "[laugh]好呀 [soft]注意"
        for family in ("s2", "drama_3", "s3_pro"):
            with self.subTest(family=family):
                self.assertEqual(render_cues_for(family, text), expected)

    def test_s2_keeps_chinese_brackets_and_unknown(self):
        text = "[轻笑]你好，[A组]看看"
        self.assertEqual(render_cues_for("s2", text), text)


class RenderCuesPlainTests(unittest.TestCase):
    def test_plain_strips_known_cues(self):
        self.assertEqual(render_cues_for("plain", "[轻笑]你好呀，[叹气]唉。"), "你好呀，唉。")

    def test_plain_strips_paren_cues(self):
        self.assertEqual(render_cues_for("plain", "(laugh)好呀 (soft tone)注意"), "好呀 注意")

    def test_plain_keeps_unknown_brackets_and_paren_prose(self):
        text = "看看数组[0]和[A组]，(普通说明)留着。"
        self.assertEqual(render_cues_for("plain", text), text)

    def test_plain_unwraps_paired_local_tags_keeping_words(self):
        self.assertEqual(
            render_cues_for("plain", "<soft>别急。</soft>慢慢来。"),
            "别急。慢慢来。",
        )

    def test_plain_respects_attributes_and_literal_spans(self):
        text = '<slow rate="0.9">别急</slow><pause time="1s"/>[A组]。'
        self.assertEqual(render_cues_for("plain", text), "别急[A组]。")
        literal = "`[兴奋] <fast>示例</fast>` 和 [轻笑](https://example.org)"
        self.assertEqual(render_cues_for("plain", literal), literal)

    def test_plain_drops_stray_local_tag_marks(self):
        self.assertEqual(render_cues_for("plain", "别急。<whisper>慢慢来。"), "别急。慢慢来。")


class RenderCuesBreezeTests(unittest.TestCase):
    def test_breeze_keeps_its_chinese_bracket_cues(self):
        text = "[轻笑]你好，[叹气]唉。"
        self.assertEqual(render_cues_for("breeze", text), text)


class FamilyClassificationTests(unittest.TestCase):
    def test_families(self):
        self.assertEqual(_prosody_family_for("fishaudio_tts_api", "s1"), "s1")
        self.assertEqual(_prosody_family_for("fishaudio_tts_api", "s2.1-pro-free"), "s2")
        self.assertEqual(_prosody_family_for("fishaudio_tts_api", "drama-3"), "drama_3")
        self.assertEqual(_prosody_family_for("fishaudio_tts_api", "s3-pro"), "s3_pro")
        self.assertEqual(_prosody_family_for("breezeblue_tts", "whatever"), "breeze")
        self.assertEqual(_prosody_family_for("mimo_tts_api", "mimo-v2.5-tts-voiceclone"), "plain")
        self.assertEqual(_prosody_family_for("", ""), "plain")


if __name__ == "__main__":
    unittest.main()
