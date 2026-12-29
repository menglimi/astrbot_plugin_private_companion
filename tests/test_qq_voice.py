import asyncio
from base64 import b64decode, b64encode
from io import BytesIO
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import wave

from astrbot_host.audio.qq_voice import (
    MAX_CONCURRENCY,
    is_qq_voice_platform,
    normalize_qq_voice_base64,
    wrap_qq_voice_renderer,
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
        for name in ("aiocqhttp", "QQ", "onebot_v11", "NapCat", "qq_official", "qq_official_webhook",
                     "onebot_qq", "aiocqhttp_2", "napcat-main", "qq_bot",
                     "qq1", "qq2", "qqbot", "onebot11", "onebotv11", "aiocqhttp2", "napcat1"):
            with self.subTest(name=name):
                self.assertTrue(is_qq_voice_platform(name))
        self.assertTrue(is_qq_voice_platform("custom_bot", platform_type="aiocqhttp"))
        self.assertFalse(is_qq_voice_platform("custom_qq_name", platform_type="discord"))
        self.assertFalse(is_qq_voice_platform("discord"))
        self.assertFalse(is_qq_voice_platform("qqmusic"))

    async def test_bounded_concurrency_and_timeout_budget(self):
        source = _wav_bytes(sample_rate=48000, channels=2)
        normalized = _wav_bytes(sample_rate=24000, channels=1)
        payload = "base64://" + b64encode(source).decode("ascii")
        in_flight = 0
        max_seen = 0

        async def slow_runner(*args, **kwargs):
            nonlocal in_flight, max_seen
            in_flight += 1
            max_seen = max(max_seen, in_flight)
            try:
                await asyncio.sleep(0.03)
                return SimpleNamespace(returncode=0, stdout=normalized)
            finally:
                in_flight -= 1

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=slow_runner):
            results = await asyncio.gather(*(normalize_qq_voice_base64(payload) for _ in range(5)))

        self.assertLessEqual(max_seen, MAX_CONCURRENCY)
        self.assertTrue(all(item != payload for item in results))

        async def hang_runner(*args, **kwargs):
            await asyncio.sleep(1.0)
            return SimpleNamespace(returncode=0, stdout=normalized)

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=hang_runner):
            self.assertEqual(await normalize_qq_voice_base64(payload, timeout_s=0.05), payload)

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary") as resolve:
            self.assertEqual(await normalize_qq_voice_base64(payload, timeout_s=0.0), payload)
            resolve.assert_not_called()

    async def test_render_chunk_respects_budget_and_custom_instance_id(self):
        from astrbot_host import core_reply_voice as crv

        source = _wav_bytes(sample_rate=48000, channels=2)
        normalized = _wav_bytes(sample_rate=24000, channels=1)
        raw_payload = "base64://" + b64encode(source).decode("ascii")
        norm_payload = "base64://" + b64encode(normalized).decode("ascii")

        async def fake_renderer(*args, **kwargs):
            await asyncio.sleep(0.02)
            return {"type": "record", "data": {"file": raw_payload}}

        event = SimpleNamespace(unified_msg_origin="onebot_qq:FriendMessage:1", get_extra=lambda *a, **k: None)
        ctx = SimpleNamespace(scope=SimpleNamespace(platform="onebot_qq"))
        policy = VoiceReplyPolicy(generation_mode="model_tag", qq_voice_normalize=True)

        norm_mock = AsyncMock(return_value=norm_payload)
        with patch.object(crv, "tts_wait_budget", return_value=2.0), \
             patch.object(crv, "normalize_qq_voice_base64", norm_mock):
            record, _ = await crv._render_chunk(
                event, ctx, "你好。", policy, kind="FriendMessage", singing=False,
                renderer=fake_renderer, segment_index=0, segment_count=1, whole=True,
                deadline=time.monotonic() + 1.5,
            )
        self.assertEqual(record.file, norm_payload)
        self.assertLessEqual(norm_mock.await_args.kwargs["timeout_s"], 1.5)

        # If synthesis consumed the remaining deadline, normalization is skipped cleanly.
        clock = [100.0]

        async def slow_renderer(*args, **kwargs):
            clock[0] += 0.06
            return {"type": "record", "data": {"file": raw_payload}}

        norm_skip = AsyncMock(return_value=norm_payload)
        with patch.object(crv.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(crv, "tts_wait_budget", return_value=1.0), \
             patch.object(crv, "normalize_qq_voice_base64", norm_skip):
            record2, _ = await crv._render_chunk(
                event, ctx, "你好。", policy, kind="FriendMessage", singing=False,
                renderer=slow_renderer, segment_index=0, segment_count=1, whole=True,
                deadline=clock[0] + 0.05,
            )
        self.assertEqual(record2.file, raw_payload)
        norm_skip.assert_not_awaited()

    async def test_proactive_voice_wrapper_normalizes_when_enabled(self):
        source = _wav_bytes(sample_rate=48000, channels=2)
        normalized = _wav_bytes(sample_rate=24000, channels=1)
        raw_payload = "base64://" + b64encode(source).decode("ascii")
        norm_payload = "base64://" + b64encode(normalized).decode("ascii")

        async def base_renderer(task_context, text, *, instructions=None, timeout_seconds=30, **kwargs):
            return {"type": "record", "data": {"file": raw_payload}}

        wrapped = wrap_qq_voice_renderer(
            base_renderer,
            should_normalize=lambda ctx: getattr(ctx, "enabled", False),
            platform_type_for_context=lambda ctx: getattr(ctx, "ptype", ""),
        )
        qq_ctx = SimpleNamespace(enabled=True, ptype="aiocqhttp", scope=SimpleNamespace(platform="custom_bot"))
        with patch("astrbot_host.audio.qq_voice.normalize_qq_voice_base64", AsyncMock(return_value=norm_payload)) as norm:
            out = await wrapped(qq_ctx, "早安", timeout_seconds=5.0)
        self.assertEqual(out["data"]["file"], norm_payload)
        self.assertLessEqual(norm.await_args.kwargs["timeout_s"], 5.0)

        off_ctx = SimpleNamespace(enabled=False, ptype="aiocqhttp", scope=SimpleNamespace(platform="custom_bot"))
        with patch("astrbot_host.audio.qq_voice.normalize_qq_voice_base64", AsyncMock()) as norm_off:
            out_off = await wrapped(off_ctx, "早安")
        self.assertEqual(out_off["data"]["file"], raw_payload)
        norm_off.assert_not_awaited()

        dc_ctx = SimpleNamespace(enabled=True, ptype="discord", scope=SimpleNamespace(platform="custom_qq"))
        with patch("astrbot_host.audio.qq_voice.normalize_qq_voice_base64", AsyncMock()) as norm_dc:
            out_dc = await wrapped(dc_ctx, "早安")
        self.assertEqual(out_dc["data"]["file"], raw_payload)
        norm_dc.assert_not_awaited()

        async def async_enabled(ctx):
            return getattr(ctx, "enabled", False)

        wrapped_async = wrap_qq_voice_renderer(
            base_renderer,
            should_normalize=async_enabled,
            platform_type_for_context=lambda ctx: getattr(ctx, "ptype", ""),
        )
        with patch("astrbot_host.audio.qq_voice.normalize_qq_voice_base64", AsyncMock(return_value=norm_payload)) as norm_a:
            out_a = await wrapped_async(qq_ctx, "早安", timeout_seconds=4.0)
        self.assertEqual(out_a["data"]["file"], norm_payload)
        norm_a.assert_awaited_once()

    async def test_semaphore_wait_deducts_ffmpeg_budget_and_handles_non_weakref_loop(self):
        from astrbot_host.audio import qq_voice as qv

        source = _wav_bytes(sample_rate=48000, channels=2)
        normalized = _wav_bytes(sample_rate=24000, channels=1)
        payload = "base64://" + b64encode(source).decode("ascii")

        seen_timeouts = []
        gate = asyncio.Event()
        holders_ready = 0
        holders_started = asyncio.Event()

        async def blocking_runner(*args, **kwargs):
            nonlocal holders_ready
            seen_timeouts.append(kwargs["timeout"])
            if holders_ready < MAX_CONCURRENCY:
                holders_ready += 1
                if holders_ready == MAX_CONCURRENCY:
                    holders_started.set()
                await gate.wait()
            return SimpleNamespace(returncode=0, stdout=normalized)

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=blocking_runner):
            holders = [asyncio.create_task(normalize_qq_voice_base64(payload, timeout_s=2.0)) for _ in range(MAX_CONCURRENCY)]
            await holders_started.wait()
            waiter = asyncio.create_task(normalize_qq_voice_base64(payload, timeout_s=0.45))
            await asyncio.sleep(0.12)
            gate.set()
            results = await asyncio.gather(*holders, waiter)

        self.assertTrue(all(r != payload for r in results))
        self.assertEqual(len(seen_timeouts), MAX_CONCURRENCY + 1)
        self.assertLess(seen_timeouts[-1], 0.40)

        # asyncio.TimeoutError is logged as a timeout (Py3.10+ compatible).
        async def timeout_runner(*args, **kwargs):
            raise asyncio.TimeoutError()

        with patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=timeout_runner), \
             self.assertLogs(qv.logger.name, level="INFO") as logs:
            self.assertEqual(await normalize_qq_voice_base64(payload, timeout_s=0.5), payload)
        self.assertTrue(any("timed out" in msg for msg in logs.output))

        # Event loops without weakref support (e.g. uvloop) fall back cleanly and prune closed loops.
        class _NoWeakRefLoop:
            __slots__ = ("closed",)

            def __init__(self, closed=False):
                self.closed = closed

            def is_closed(self):
                return self.closed

        loop_a = _NoWeakRefLoop()
        loop_b = _NoWeakRefLoop()
        try:
            sem_a1 = qv._loop_semaphore(loop_a)
            sem_a2 = qv._loop_semaphore(loop_a)
            self.assertIs(sem_a1, sem_a2)
            loop_a.closed = True
            sem_b = qv._loop_semaphore(loop_b)
            self.assertIsNot(sem_a1, sem_b)
            self.assertNotIn(id(loop_a), qv._fallback_limits)
        finally:
            qv._fallback_limits.pop(id(loop_a), None)
            qv._fallback_limits.pop(id(loop_b), None)

    async def test_multi_session_passive_voice_stays_fail_open_and_proactive_respects_toggle(self):
        from astrbot_host import core_reply_voice as crv
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.conversation.reply_settings import GROUP

        source = _wav_bytes(sample_rate=48000, channels=2)
        raw_payload = "base64://" + b64encode(source).decode("ascii")

        # Passive _render_chunk with unwrapped renderer must NOT double-run FFmpeg on failure
        # and must keep synthesized audio when tight budget leaves no room for normalization.
        async def raw_renderer(context, chunk, **kwargs):
            await asyncio.sleep(0.04)
            return {"type": "record", "data": {"file": raw_payload}}

        event = SimpleNamespace(unified_msg_origin="aiocqhttp:FriendMessage:1", get_extra=lambda *a, **k: None)
        ctx = SimpleNamespace(scope=SimpleNamespace(platform="aiocqhttp"), actor=object())
        policy = VoiceReplyPolicy(generation_mode="model_tag", qq_voice_normalize=True)

        ffmpeg_calls = 0

        async def failing_ffmpeg(*args, **kwargs):
            nonlocal ffmpeg_calls
            ffmpeg_calls += 1
            return SimpleNamespace(returncode=1, stdout=b"")

        with patch.object(crv, "tts_wait_budget", return_value=2.0), \
             patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=failing_ffmpeg):
            record, _ = await crv._render_chunk(
                event, ctx, "你好。", policy, kind="FriendMessage", singing=False,
                renderer=raw_renderer, segment_index=0, segment_count=1, whole=True,
            )
        self.assertEqual(record.file, raw_payload)
        self.assertEqual(ffmpeg_calls, 1)

        # Even if TTS finishes right before the chunk budget expires, slow FFmpeg must fail open
        # without cancelling or discarding the synthesized TTS audio.
        async def slow_ffmpeg(*args, **kwargs):
            await asyncio.sleep(0.5)
            return SimpleNamespace(returncode=0, stdout=b"")

        with patch.object(crv, "tts_wait_budget", return_value=0.08), \
             patch("astrbot_host.audio.qq_voice.resolve_media_binary", return_value="ffmpeg"), \
             patch("astrbot_host.audio.qq_voice.run_managed_subprocess_async", side_effect=slow_ffmpeg):
            record_tight, _ = await crv._render_chunk(
                event, ctx, "你好。", policy, kind="FriendMessage", singing=False,
                renderer=raw_renderer, segment_index=0, segment_count=1, whole=True,
            )
        self.assertEqual(record_tight.file, raw_payload)

        # Proactive toggle reads GROUP.voice_qq_voice_normalize directly even when passive voice_enabled=False
        # across both MultiHostSession and AstrBotStagingController.
        from astrbot_host.controller import AstrBotStagingController

        snapshot_store = SimpleNamespace(
            snapshot=lambda actor, tc, now: SimpleNamespace(
                values={
                    GROUP + ".voice_enabled": False,
                    GROUP + ".voice_qq_voice_normalize": True,
                }
            )
        )
        fake_session = object.__new__(MultiHostSession)
        fake_session.now = lambda: None
        fake_session.settings = SimpleNamespace(common=SimpleNamespace(voice_reply_policy=VoiceReplyPolicy()))
        fake_session.application = SimpleNamespace(reply_settings=snapshot_store)
        self.assertTrue(await fake_session._proactive_qq_voice_normalize_enabled(ctx))

        fake_controller = object.__new__(AstrBotStagingController)
        fake_controller.now = lambda: None
        fake_controller.settings = SimpleNamespace(voice_reply_policy=VoiceReplyPolicy())
        fake_controller.session = SimpleNamespace(application=SimpleNamespace(reply_settings=snapshot_store))
        self.assertTrue(await fake_controller._proactive_qq_voice_normalize_enabled(ctx))
