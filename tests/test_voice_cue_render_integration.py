# -*- coding: utf-8 -*-
"""A2 集成测试：合成请求捕获——非 Fish 模型收到的朗读文本不含表演控制。"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import wave

from companion_v2.conversation.voice_reply import AuthoredSpeech
from companion_v2.foundation.refs import ScopeKind

from astrbot_host.voice import NativeVoiceReply


def _tiny_wav_bytes() -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x00" * 1600)
    return buffer.getvalue()


class PlainProviderCueStrippingTests(unittest.IsolatedAsyncioTestCase):
    async def test_plain_provider_does_not_receive_known_cue_markers(self):
        with TemporaryDirectory(prefix="companion-plain-cues-") as tmp:
            wav = Path(tmp) / "out.wav"
            wav.write_bytes(_tiny_wav_bytes())
            sent = []

            async def get_audio(text):
                sent.append(text)
                return str(wav)

            provider = NS(
                id="mimo-tts",
                provider_config={"type": "mimo_tts_api", "model": "mimo-v2.5-tts-voiceclone"},
                get_model=lambda: "mimo-v2.5-tts-voiceclone",
                get_audio=get_audio,
            )
            context = NS(
                get_provider_by_id=lambda pid: provider if pid == "mimo-tts" else None,
                get_all_tts_providers=lambda: [provider],
            )
            task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="u1"))
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp):
                res = await NativeVoiceReply(context).render(
                    task,
                    AuthoredSpeech("[轻笑]你好呀，[叹气]看看数组[0]吧。", lang="zh"),
                    provider_id="mimo-tts", prosody_controls=True,
                )
            self.assertIsNotNone(res)
            self.assertEqual(sent, ["你好呀，看看数组[0]吧。"])

    async def test_plain_provider_keeps_unknown_bracket_prose(self):
        with TemporaryDirectory(prefix="companion-plain-prose-") as tmp:
            wav = Path(tmp) / "out.wav"
            wav.write_bytes(_tiny_wav_bytes())
            sent = []

            async def get_audio(text):
                sent.append(text)
                return str(wav)

            provider = NS(
                id="edge-tts",
                provider_config={"type": "edge_tts", "model": ""},
                get_model=lambda: "",
                get_audio=get_audio,
            )
            context = NS(
                get_provider_by_id=lambda pid: provider if pid == "edge-tts" else None,
                get_all_tts_providers=lambda: [provider],
            )
            task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform="qq", session_id="u1"))
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp):
                res = await NativeVoiceReply(context).render(
                    task,
                    "第[A组]的数组[0]都在这里。",
                    provider_id="edge-tts",
                )
            self.assertIsNotNone(res)
            self.assertEqual(sent, ["第[A组]的数组[0]都在这里。"])


if __name__ == "__main__":
    unittest.main()
