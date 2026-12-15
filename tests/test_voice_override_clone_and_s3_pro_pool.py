"""Voice-side regressions from upstream ea80c0a2: override-clone refcounting,
FishAudio character/reference-id exclusion, shared Breeze probe cache, pooled
S3 Pro client with retry, and transient primary-TTS MiMo fallback.

Extracted from upstream tests/test_worker_fault_isolation_and_windows_subproc.py;
the subprocess/job-object, game, media and Together cases are not ported.
"""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch
import wave

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot data path


class TtsBreezeVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_tts_10_concurrent_overrides_zero_session_closed_and_mimo_fallback(self):
        from astrbot_host.voice import NativeVoiceReply, _provider_with_overrides

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tmp_dir = tmp.name

        class _FakeClient:
            def __init__(self):
                self.closed = False

            async def close(self):
                self.closed = True

        class _FakeProvider:
            def __init__(self, config, settings):
                self.provider_config = dict(config)
                self.provider_settings = dict(settings)
                self.client = _FakeClient()

            async def get_audio(self, text):
                await asyncio.sleep(0.03)
                if self.client is None or self.client.closed:
                    raise RuntimeError("Session is closed")
                p = Path(tmp_dir) / f"b4_tts_{os.getpid()}_{id(self)}.wav"
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    w.writeframes(b"\x00\x00" * 160)
                p.write_bytes(buf.getvalue())
                return str(p)

        proto = _FakeProvider({"type": "fishaudio_tts_api", "model": "s2-pro", "fishaudio-tts-character": "old"}, {})
        # Verify FishAudio reference_id clears stale character
        cloned_ref = _provider_with_overrides(proto, voice="0123456789abcdef0123456789abcdef")
        self.assertEqual(cloned_ref.provider_config["fishaudio-tts-reference-id"], "0123456789abcdef0123456789abcdef")
        self.assertEqual(cloned_ref.provider_config["fishaudio-tts-character"], "")

        context = NS(
            get_provider_by_id=lambda _id: proto,
            get_all_tts_providers=lambda: [proto],
        )
        task = NS(scope=NS(kind=NS(value="private"), platform="test", session_id="u1"))
        reply = NativeVoiceReply(context)

        with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp_dir):
            results = await asyncio.gather(*[
                reply.render(task, f"第{i}句", provider_id="p1", voice_override=f"voice_{i}")
                for i in range(10)
            ])
        self.assertEqual(sum(1 for r in results if r and r.get("type") == "record"), 10)

        # Transient primary error -> MiMo fallback
        class _BrokenPrimary:
            provider_config = {"type": "other_tts", "model": "m1"}
            provider_settings = {}

            async def get_audio(self, _text):
                raise asyncio.TimeoutError("primary timeout")

        class _WorkingMimo:
            async def get_audio(self, _text):
                p = Path(tmp_dir) / f"b4_mimo_{os.getpid()}.wav"
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                    w.writeframes(b"\x00\x00" * 160)
                p.write_bytes(buf.getvalue())
                return str(p)

        ctx2 = NS(get_provider_by_id=lambda _id: _BrokenPrimary(), get_all_tts_providers=lambda: [])
        with patch("astrbot_host.voice._configured_tts_provider", return_value=_BrokenPrimary()), \
                patch("astrbot_host.voice._find_mimo_voice_clone", return_value=_WorkingMimo()), \
                patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp_dir):
            fallback_res = await NativeVoiceReply(ctx2).render(task, "你好", provider_id="p1")
        self.assertIsNotNone(fallback_res)
        self.assertEqual(fallback_res["type"], "record")

    async def test_breeze_transient_probe_error_does_not_lock_mlx_and_clones_share_probe(self):
        from astrbot.core.provider.register import provider_cls_map
        from astrbot_host import breeze_provider as bp
        from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE
        from astrbot_host.voice import _provider_with_overrides

        bp._LOCAL_PROBE_CACHE.pop("http://127.0.0.1:8000/v1", None)
        bp.ensure_breeze_provider()
        provider_cls = provider_cls_map[BREEZE_PROVIDER_TYPE].cls_type

        class _FlakyProbeSession:
            def __init__(self):
                self.calls = 0
                self.closed = False

            def get(self, url, **_kw):
                self.calls += 1
                if self.calls == 1:
                    raise asyncio.TimeoutError("startup race")

                class _Resp:
                    status = 200

                    class content:
                        @staticmethod
                        async def iter_chunked(_n):
                            yield b'{"frame_rate": 12.5, "model_digest": "ok"}'

                    async def __aenter__(self):
                        return self

                    async def __aexit__(self, *a):
                        return False

                return _Resp()

        provider = provider_cls({"type": BREEZE_PROVIDER_TYPE, "api_base": "http://127.0.0.1:8000/v1", "api_key": ""}, {})
        session = _FlakyProbeSession()
        provider.client = session
        # First call times out -> falls back to MLX for this turn, does NOT permanently lock!
        self.assertEqual(await provider._probe_local(), bp.LOCAL_IMPL_MLX)
        self.assertIsNone(provider._local_impl)
        # Second call succeeds -> discovers official!
        self.assertEqual(await provider._probe_local(), bp.LOCAL_IMPL_OFFICIAL)
        self.assertEqual(session.calls, 2)
        # Cloned provider with per-turn instructions shares session & probe cache (0 extra GET /model!)
        clone = _provider_with_overrides(provider, instructions="轻一点说话。")
        self.assertIs(clone._shared_client_owner, provider)
        self.assertEqual(await clone._probe_local(), bp.LOCAL_IMPL_OFFICIAL)
        self.assertEqual(session.calls, 2)
        # Closed session triggers recreation check
        class _FreshSession:
            closed = False

            async def close(self):
                self.closed = True

        session.closed = True
        with patch("aiohttp.ClientSession", return_value=_FreshSession()):
            new_sess = await provider._session()
            self.assertIsNot(new_sess, session)


    async def test_fish_audio_s3_pro_pools_client_and_retries_503(self):
        import httpx
        from astrbot_host.fish_audio import close_s3_pro_client, synthesize_s3_pro

        created_clients = 0
        calls = 0
        statuses = [503, 200, 200, 200, 200, 200]

        def handle(request):
            nonlocal calls
            status = statuses[calls]
            calls += 1
            return httpx.Response(status, headers={"content-type": "audio/wav"}, content=b"RIFFwavdata")

        real_cls = httpx.AsyncClient

        def factory(**kwargs):
            nonlocal created_clients
            created_clients += 1
            return real_cls(transport=httpx.MockTransport(handle), **kwargs)

        class _Req:
            def model_dump(self, **_kw):
                return {"reference_id": "abc"}

        provider = NS(
            api_base="https://api.fish.audio/v1",
            proxy="",
            timeout=10,
            headers={"authorization": "Bearer k"},
            _generate_request=AsyncMock(return_value=_Req()),
        )
        with patch("httpx.AsyncClient", side_effect=factory), \
                patch("astrbot_host.fish_audio.asyncio.sleep", new_callable=AsyncMock):
            try:
                for _ in range(5):
                    audio = await synthesize_s3_pro(
                        provider, "hello", model="s3-pro", language="zh", max_bytes=1024 * 1024
                    )
                    self.assertEqual(audio, b"RIFFwavdata")
            finally:
                await close_s3_pro_client(provider)

        self.assertEqual(created_clients, 1, "S3 Pro must reuse one pooled httpx.AsyncClient")
        self.assertEqual(calls, 6, "503 must retry once and succeed, plus 4 more calls")

    async def test_s3_pro_pool_closes_replaced_and_evicted_clients_and_ignores_dead_loops(self):
        import weakref

        from astrbot_host import fish_audio
        from astrbot_host.voice import _close_override_clone

        class _Client:
            def __init__(self, **_kwargs):
                self.is_closed = False

            async def aclose(self):
                self.is_closed = True

        provider = NS(api_base="https://api.fish.audio/v1", proxy="", timeout=10)
        first, ephemeral = fish_audio._get_or_create_s3_pro_client(provider, _Client)
        self.assertFalse(ephemeral)
        self.assertIs(fish_audio._get_or_create_s3_pro_client(provider, _Client)[0], first)

        # A transport change replaces the pooled client and closes the old one.
        provider.timeout = 20
        second, _ = fish_audio._get_or_create_s3_pro_client(provider, _Client)
        self.assertIsNot(second, first)
        await asyncio.sleep(0)
        self.assertTrue(first.is_closed)

        # An entry bound to another (now closed) loop is never handed back, even
        # if the key matches; its client is dropped, not awaited on a dead loop.
        other_loop = asyncio.new_event_loop()
        other_loop.close()
        stale = _Client()
        provider._s3_pro_client_entry = (
            provider._s3_pro_client_entry[0], weakref.ref(other_loop), stale)
        third, _ = fish_audio._get_or_create_s3_pro_client(provider, _Client)
        self.assertIsNot(third, stale)
        await asyncio.sleep(0)
        self.assertFalse(stale.is_closed)

        # Evicting an S3 Pro override clone closes the clone's pooled client.
        clone = NS(api_base="https://api.fish.audio/v1", proxy="", timeout=10)
        clone_client, _ = fish_audio._get_or_create_s3_pro_client(clone, _Client)
        _close_override_clone(clone)
        await asyncio.sleep(0)
        self.assertTrue(clone_client.is_closed)
        self.assertIsNone(clone._s3_pro_client_entry)

        await fish_audio.close_s3_pro_client(provider)
        self.assertTrue(third.is_closed)


    async def test_voice_transient_error_mimo_fallback_preserves_mimo_config_and_fish_cues(self):
        from astrbot_host.voice import MimoVoiceConfig, NativeVoiceReply

        spoken_seen = []

        class _FailingFishS1:
            provider_config = {"type": "fishaudio_tts_api", "model": "s1"}
            provider_settings = {}

            async def get_audio(self, text):
                spoken_seen.append(text)
                raise RuntimeError("transient fish outage")

        mimo_calls = []
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "mimo.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * 80)

            class _FakeMimo:
                async def get_audio(self, _text):
                    return str(wav_path)

            def fake_find_mimo(context, scope, *, tool_name=None, voice_name=None, style_prompt=None):
                mimo_calls.append((tool_name, voice_name, style_prompt))
                return _FakeMimo()

            ctx = NS(get_provider_by_id=lambda _id: _FailingFishS1(), get_all_tts_providers=lambda: [])
            reply = NativeVoiceReply(
                ctx,
                mimo_config=MimoVoiceConfig(
                    tool_name="custom_mimo_tool",
                    voice_name="default_voice",
                    style_prompt="gentle",
                ),
            )
            task = NS(scope=NS(kind=NS(value="private"), platform="test", session_id="u-fuse"))
            with patch("astrbot_host.voice._configured_tts_provider", return_value=_FailingFishS1()), \
                    patch("astrbot_host.voice._find_mimo_voice_clone", side_effect=fake_find_mimo), \
                    patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmp):
                res = await reply.render(
                    task,
                    "[laugh] 你好呀",
                    provider_id="fish1",
                    mimo_voice_name="override_voice",
                    mimo_style_prompt="cheerful",
                )

        self.assertIsNotNone(res)
        self.assertEqual(res["type"], "record")
        # #1145 FishAudio S1 cue normalization ran on primary path before transient failure.
        self.assertEqual(spoken_seen, ["(laughing) 你好呀"])
        # #1145 MiMo settings forwarded intact when P18 transient fallback triggers.
        self.assertEqual(mimo_calls, [("custom_mimo_tool", "override_voice", "cheerful")])

