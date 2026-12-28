from base64 import b64decode, b64encode
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import wave

from astrbot_host.audio.qq_voice import (
    is_qq_voice_platform,
    normalize_qq_voice_base64,
)
from companion_v2.conversation.reply_settings import voice_policy, voice_settings
from companion_v2.conversation.voice_reply import VoiceReplyPolicy


def _wav_bytes(*, sample_rate, channels, frames=240):
    buffer = BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(channels)
        stream.setsampwidth(2)
        stream.setframerate(sample_rate)
        stream.writeframes(b"\0\0" * frames * channels)
    return buffer.getvalue()


class QQVoiceNormalizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_policy_defaults_off_and_round_trips_through_settings(self):
        self.assertFalse(VoiceReplyPolicy().qq_voice_normalize)

        loaded = voice_policy({"voice_enabled": True, "voice_qq_voice_normalize": True})
        self.assertTrue(loaded.qq_voice_normalize)
        self.assertTrue(voice_settings(loaded)["voice_qq_voice_normalize"])

        legacy = voice_policy({"voice_enabled": True})
        self.assertFalse(legacy.qq_voice_normalize)

    async def test_noncompliant_audio_is_converted_to_qq_format(self):
        source = _wav_bytes(sample_rate=48000, channels=2)
        normalized = _wav_bytes(sample_rate=24000, channels=1)
        runner = AsyncMock(return_value=SimpleNamespace(returncode=0, stdout=normalized))
        payload = "base64://" + b64encode(source).decode("ascii")

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", runner):
            result = await normalize_qq_voice_base64(payload)

        self.assertNotEqual(result, payload)
        converted = b64decode(result[len("base64://"):])
        with wave.open(BytesIO(converted), "rb") as stream:
            self.assertEqual((stream.getframerate(), stream.getnchannels(), stream.getsampwidth()),
                             (24000, 1, 2))
        runner.assert_awaited_once()
        self.assertEqual(runner.await_args.kwargs["input_bytes"], source)
        self.assertIn("-ac", runner.await_args.args)
        self.assertIn("-ar", runner.await_args.args)

    async def test_compliant_silk_and_wav_are_unchanged_and_failures_fall_back(self):
        compliant = "base64://" + b64encode(_wav_bytes(sample_rate=24000, channels=1)).decode("ascii")
        silk = "base64://" + b64encode(b"#!SILK_V3\x00audio").decode("ascii")
        with patch("astrbot_host.audio.qq_voice.resolve_media_binary") as resolve:
            self.assertEqual(await normalize_qq_voice_base64(compliant), compliant)
            self.assertEqual(await normalize_qq_voice_base64(silk), silk)
            resolve.assert_not_called()

        original = "base64://" + b64encode(b"unsupported audio").decode("ascii")
        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", side_effect=RuntimeError("offline")):
            self.assertEqual(await normalize_qq_voice_base64(original), original)

    async def test_invalid_or_truncated_ffmpeg_output_keeps_original(self):
        original = "base64://" + b64encode(_wav_bytes(sample_rate=48000, channels=2)).decode("ascii")
        wav = _wav_bytes(sample_rate=24000, channels=1)
        for output in (b"not a WAV", wav[:-2], _wav_bytes(sample_rate=24000, channels=2)):
            runner = AsyncMock(return_value=SimpleNamespace(returncode=0, stdout=output))
            with self.subTest(size=len(output)), \
                 patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
                 patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", runner):
                self.assertEqual(await normalize_qq_voice_base64(original), original)
                runner.assert_awaited_once()

    def test_platform_aliases_match_the_qq_delivery_set(self):
        for name in ("aiocqhttp", "QQ", "onebot_v11", "NapCat", "qq_official", "qq_official_webhook"):
            with self.subTest(name=name):
                self.assertTrue(is_qq_voice_platform(name))
        self.assertFalse(is_qq_voice_platform("discord"))
