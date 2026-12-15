"""Focused unit tests for FishAudio S1/S2/S3 Pro cues, MiMo Voice passthrough, and AST segmentation."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import wave

import httpx
import ormsgpack

from companion_v2.conversation.segment_control import (
    LLM_SEGMENT_MARKER,
    markdown_ast_available,
    protected_ranges,
)
from companion_v2.conversation.segment_control import _MarkdownIt as segment_control_markdown_it
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import AuthoredSpeech, VoiceReplyPolicy
from companion_v2.foundation.refs import ScopeKind

from astrbot_host.fish_audio import (
    DRAMA_DIRECTION,
    S1_DIRECTION,
    S2_DIRECTION,
    S3_PRO_DIRECTION,
    fish_model_family,
    normalize_fish_emotion_cues,
    provider_direction,
)
from astrbot_host.voice import MimoVoiceConfig, NativeVoiceReply


def _tiny_wav_bytes() -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x00" * 1600)
    return buffer.getvalue()


class FishAudioFamilyAndCueTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _provider(model: str, provider_type: str = "fishaudio_tts_api"):
        return NS(
            id="fish-1",
            provider_config={"type": provider_type, "model": model},
            get_model=lambda: model,
        )

    @staticmethod
    def _context(provider):
        return NS(
            get_provider_by_id=lambda pid: provider if pid == provider.id else None,
            get_all_tts_providers=lambda: [provider],
            get_using_tts_provider_async=None,
            get_using_tts_provider=None,
        )

    def test_model_family_classification(self):
        self.assertEqual(fish_model_family("s1"), "s1")
        self.assertEqual(fish_model_family("speech-1.5"), "s1")
        self.assertEqual(fish_model_family("speech-1.6"), "s1")
        self.assertEqual(fish_model_family("s2-pro"), "s2")
        self.assertEqual(fish_model_family("s2.1-pro"), "s2")
        self.assertEqual(fish_model_family("s2.1-pro-free"), "s2")
        self.assertEqual(fish_model_family("drama-3"), "drama_3")
        self.assertEqual(fish_model_family("s3-pro"), "s3_pro")
        self.assertEqual(fish_model_family("s3-pro-free"), "s3_pro")
        self.assertEqual(fish_model_family("unknown-v0"), "")

    async def test_direction_dispatches_accurately_for_auto_and_forced_fishaudio_modes(self):
        for mode in ("auto", "fishaudio"):
            policy = VoiceReplyPolicy(generation_mode="model_tag", provider_id="fish-1", direction_mode=mode)
            with self.subTest(mode=mode):
                self.assertEqual(
                    await provider_direction(self._context(self._provider("s1")), policy, "umo"),
                    S1_DIRECTION,
                )
                for s2_model in ("s2-pro", "s2.1-pro", "s2.1-pro-free"):
                    self.assertEqual(
                        await provider_direction(self._context(self._provider(s2_model)), policy, "umo"),
                        S2_DIRECTION,
                    )
                self.assertEqual(
                    await provider_direction(self._context(self._provider("drama-3")), policy, "umo"),
                    DRAMA_DIRECTION,
                )
                self.assertEqual(
                    await provider_direction(self._context(self._provider("s3-pro")), policy, "umo"),
                    S3_PRO_DIRECTION,
                )
        policy_auto = VoiceReplyPolicy(generation_mode="model_tag", provider_id="fish-1", direction_mode="auto")
        policy_forced = VoiceReplyPolicy(generation_mode="model_tag", provider_id="fish-1", direction_mode="fishaudio")
        self.assertEqual(
            await provider_direction(self._context(self._provider("custom-unrecognized")), policy_auto, "umo"),
            "",
        )
        self.assertEqual(
            await provider_direction(self._context(self._provider("custom-unrecognized")), policy_forced, "umo"),
            DRAMA_DIRECTION,
        )

    async def test_overrides_and_off_mode(self):
        policy_auto = VoiceReplyPolicy(generation_mode="model_tag", provider_id="fish-1", direction_mode="auto")
        self.assertEqual(
            await provider_direction(
                self._context(self._provider("s1")), policy_auto, "umo", overrides={"voice_s1": "自定义S1"}
            ),
            "自定义S1",
        )
        self.assertEqual(
            await provider_direction(
                self._context(self._provider("s2.1-pro")), policy_auto, "umo", overrides={"voice_s2": "自定义S2"}
            ),
            "自定义S2",
        )
        policy_off = VoiceReplyPolicy(generation_mode="model_tag", provider_id="fish-1", direction_mode="off")
        self.assertEqual(await provider_direction(self._context(self._provider("s1")), policy_off, "umo"), "")
        self.assertEqual(await provider_direction(self._context(self._provider("s2.1-pro")), policy_off, "umo"), "")

    def test_cue_normalization_across_s1_s2_and_s3_pro_preserves_plain_prose(self):
        self.assertEqual(
            normalize_fish_emotion_cues("[轻笑]好呀，[叹气]看看数组[0]吧。[pause]", "s1"),
            "(chuckling)好呀，(sighing)看看数组[0]吧。(break)",
        )
        for model in ("s2.1-pro", "s3-pro", "s3-pro-free", "drama-3"):
            with self.subTest(model=model):
                self.assertEqual(
                    normalize_fish_emotion_cues(
                        "(laugh)好呀，［叹气］(soft tone)注意（普通说明）(break)", model
                    ),
                    "[laugh]好呀，[叹气][soft]注意（普通说明）[pause]",
                )
        self.assertEqual(normalize_fish_emotion_cues("[laugh] hello (sigh)", "other"), "[laugh] hello (sigh)")

    async def test_native_voice_reply_normalizes_fish_s1_and_s2_cues_before_synthesis(self):
        with TemporaryDirectory(prefix="companion-fish-s1s2-") as tmp:
            wav_path = Path(tmp) / "out.wav"
            wav_path.write_bytes(b"RIFFsynthetic-audio")
            sent = []

            async def get_audio(text):
                sent.append(text)
                return str(wav_path)

            for model, raw, expected in (
                ("s1", "[轻笑]早安呀[温柔地]", "(chuckling)早安呀(soft tone)"),
                ("s2.1-pro", "(laugh)早安呀［叹气］(soft tone)", "[laugh]早安呀[叹气][soft]"),
            ):
                sent.clear()
                provider = NS(
                    id="fish-tts",
                    provider_config={"type": "fishaudio_tts_api", "model": model},
                    get_model=lambda m=model: m,
                    get_audio=get_audio,
                )
                context = NS(
                    get_provider_by_id=lambda pid, p=provider: p if pid == "fish-tts" else None,
                    get_all_tts_providers=lambda p=provider: [p],
                )
                task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="u1"))
                with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp):
                    res = await NativeVoiceReply(context).render(task, raw, provider_id="fish-tts")
                self.assertIsNotNone(res)
                self.assertEqual(sent, [expected])

    async def test_native_voice_reply_normalizes_s3_pro_cues_and_preserves_language(self):
        from astrbot.core.provider.sources.fishaudio_tts_api_source import ProviderFishAudioTTSAPI

        audio = _tiny_wav_bytes()
        provider = ProviderFishAudioTTSAPI({
            "id": "fish-s3",
            "type": "fishaudio_tts_api",
            "provider_type": "text_to_speech",
            "api_key": "synthetic-key",
            "api_base": "https://api.fish.audio/v1",
            "model": "s3-pro",
            "fishaudio-tts-reference-id": "f3a2b90078d54a65af4b95f63bc7798e",
        }, {})
        context = NS(get_provider_by_id=lambda _: provider, get_all_tts_providers=lambda: [provider])
        task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="u1"))
        sent = []

        def handle(request):
            sent.append(request)
            return httpx.Response(200, headers={"content-type": "audio/wav"}, content=audio)

        speech = AuthoredSpeech("(laugh)大丈夫。［叹气］(soft tone)<soft>ゆっくり休んでね。", lang="ja")
        client = httpx.AsyncClient(base_url=provider.api_base, transport=httpx.MockTransport(handle))
        with patch("httpx.AsyncClient", return_value=client):
            result = await NativeVoiceReply(context).render(task, speech, provider_id="fish-s3")
        self.assertIsNotNone(result)
        self.assertEqual(result["type"], "record")
        self.assertEqual(len(sent), 1)
        body = ormsgpack.unpackb(sent[0].content)
        self.assertEqual(body["language"], "ja")
        self.assertEqual(body["text"], "[laugh]大丈夫。[叹气][soft]<soft>ゆっくり休んでね。</soft>")


class MimoVoicePassthroughTests(unittest.IsolatedAsyncioTestCase):
    async def test_mimo_voice_name_and_style_prompt_passthrough(self):
        with TemporaryDirectory(prefix="companion-mimo-ext-") as tmp:
            wav = Path(tmp) / "mimo.wav"
            wav.write_bytes(b"RIFFsynthetic-audio")
            captured = []

            class FakeMimoPlugin:
                async def synthesize_text(
                    self, text, *, voice_name=None, context="", style_prompt="", user_id="", group_id="", split=False
                ):
                    captured.append({
                        "text": text, "voice_name": voice_name, "context": context,
                        "style_prompt": style_prompt, "user_id": user_id, "group_id": group_id,
                    })
                    return str(wav)

            plugin = FakeMimoPlugin()
            tool = NS(handler=plugin.synthesize_text)
            manager = NS(get_tool=lambda name: tool if name == "custom_mimo_tts" else None)
            context = NS(
                get_using_tts_provider=lambda _: None,
                get_provider_by_id=lambda _: None,
                get_all_tts_providers=lambda: [],
                get_llm_tool_manager=lambda: manager,
                get_config=lambda _umo="": {
                    "tts_mimo_tool_name": "custom_mimo_tts",
                    "tts_mimo_voice_name": "温柔甜妹",
                    "tts_mimo_style_prompt": "轻柔带笑意",
                },
            )
            task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="1001"))
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp), \
                    patch("astrbot_host.voice.get_astrbot_data_path", return_value=tmp):
                res = await NativeVoiceReply(context).render(task, "晚安呀")
            self.assertIsNotNone(res)
            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0]["voice_name"], "温柔甜妹")
            self.assertEqual(captured[0]["context"], "轻柔带笑意")
            self.assertEqual(captured[0]["style_prompt"], "轻柔带笑意")

            # Per-turn overrides take precedence over configured MiMo settings.
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp), \
                    patch("astrbot_host.voice.get_astrbot_data_path", return_value=tmp):
                res2 = await NativeVoiceReply(context).render(
                    task, "早安", voice_override="元气学妹", instructions="轻快活泼"
                )
            self.assertIsNotNone(res2)
            self.assertEqual(captured[1]["voice_name"], "元气学妹")
            self.assertEqual(captured[1]["style_prompt"], "轻快活泼")

    def test_mimo_config_mapping_defaults_and_limits(self):
        cfg = MimoVoiceConfig.from_mapping({"mimo": {"tool_name": "my_mimo", "voice_name": "小晴", "style_prompt": "温柔"}})
        self.assertEqual(cfg.tool_name, "my_mimo")
        self.assertEqual(cfg.voice_name, "小晴")
        self.assertEqual(cfg.style_prompt, "温柔")
        self.assertEqual(MimoVoiceConfig.from_mapping(None), MimoVoiceConfig())


class MarkdownAstSegmentationTests(unittest.TestCase):
    def test_ast_protects_strikethrough_fences_lists_links_tables_and_quotes(self):
        self.assertTrue(markdown_ast_available())
        policy = SegmentationPolicy(
            enabled=True, llm_controlled=False, rules_enabled=True,
            threshold=2000, min_segment_chars=1, max_segments=8,
        )

        # Strikethrough with sentence-ending punctuation inside must never be torn!
        strike = "今天先不写这个了。~~其实我很想写完。而且超级开心！~~下周再继续吧。"
        self.assertEqual(policy.parts(strike), (strike,))

        # Multi-line strikethrough must also remain intact.
        multiline_strike = "~~第一行划掉。\n第二行也划掉！~~"
        self.assertEqual(policy.parts(multiline_strike), (multiline_strike,))

        # Ordinary single/double tilde prose without paired strikethrough splits normally!
        plain_tilde = "早安呀~\n\n今晚一起吃火锅吧！\n\n晚安~~"
        plain_parts = policy.parts(plain_tilde)
        self.assertGreaterEqual(len(plain_parts), 2)
        self.assertEqual("".join(plain_parts), plain_tilde)

        # Table stays intact in one bubble while prose around it splits cleanly.
        table = (
            "给你整理好了对比表。\n\n"
            "| 方案 | 特点 | 说明 |\n"
            "| --- | --- | --- |\n"
            "| 方案一 | 速度快。 | 适合日常！ |\n"
            "| 方案二 | 精度高？ | 适合长文。 |\n\n"
            "你看看喜欢哪一种？"
        )
        parts = policy.parts(table)
        self.assertEqual("".join(parts), table)
        table_parts = [p for p in parts if "| 方案一 |" in p]
        self.assertEqual(len(table_parts), 1)
        self.assertIn("| 方案二 |", table_parts[0])

        # Loose list with blank lines stays atomic.
        loose_list = "- 第一条，写完啦。\n\n- 第二条，也在这里！\n\n- 第三条，别拆散？"
        self.assertEqual(policy.parts(loose_list), (loose_list,))

        # Multi-paragraph blockquote stays atomic.
        multi_quote = "> 第一段引用。\n>\n> 第二段引用！"
        self.assertEqual(policy.parts(multi_quote), (multi_quote,))

        # Nested 4-backtick code fence stays atomic.
        nested_fence = "````markdown\n```python\nprint('hi。')\n```\n````"
        self.assertEqual(policy.parts(nested_fence), (nested_fence,))

        # Markdown link with punctuation and nested parentheses in URL stays atomic.
        wiki_link = "看看这个词条：[Python。介绍！](https://zh.wikipedia.org/wiki/Python_(语言))，很有意思。"
        self.assertEqual(policy.parts(wiki_link), (wiki_link,))

    def test_regex_fallback_protects_strikethrough_tables_and_fences(self):
        table = "| A | B |\n| --- | --- |\n| 一。 | 二！ |"
        strike = "前文。~~删除线里。带标点！~~后文。"
        fenced = f"```python\n{LLM_SEGMENT_MARKER}\nprint('hi。')\n```"

        self.assertEqual(protected_ranges(table, explicit=False, use_ast=False), ((0, len(table)),))
        self.assertEqual(protected_ranges(strike, explicit=False, use_ast=False), ((0, len(strike)),))
        self.assertEqual(protected_ranges("晚安呀~", explicit=False, use_ast=False), ())
        self.assertEqual(protected_ranges("晚安~~", explicit=False, use_ast=False), ())

        with patch("companion_v2.conversation.segment_control._MarkdownIt", None):
            self.assertFalse(markdown_ast_available())
            policy = SegmentationPolicy(
                enabled=True, llm_controlled=True, rules_enabled=True,
                threshold=500, min_segment_chars=1, max_segments=6,
            )
            self.assertEqual(policy.parts(table), (table,))
            self.assertEqual(policy.parts(strike), (strike,))
            self.assertEqual(policy.parts(fenced), (fenced.replace(LLM_SEGMENT_MARKER, ""),))

    def test_telegram_spoiler_stays_in_one_bubble_and_stray_pipe_still_splits(self):
        # AstrBot sends Telegram text as MarkdownV2, where ||…|| is a live spoiler.
        policy = SegmentationPolicy(
            enabled=True, llm_controlled=False, rules_enabled=True, rule_mode="sentences",
            threshold=300, min_segment_chars=4,
        )
        spoiler = "秘密是 ||明天去游乐园！不要告诉别人。|| 好吗？"
        pipe = "第一句很长很长。第二句 a | b 也挺长的。第三句呢还长。"
        for ast in (True, False):
            with self.subTest(ast=ast), patch(
                    "companion_v2.conversation.segment_control._MarkdownIt",
                    segment_control_markdown_it if ast else None):
                self.assertEqual(policy.parts(spoiler), (spoiler,))
                if ast:
                    self.assertEqual(len(policy.parts(pipe)), 3)


if __name__ == "__main__":
    unittest.main()
