import asyncio
import io
import wave
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from astrbot_host import voice
from astrbot_host.audio import voice_shape as dsp
from companion_v2.conversation import reply_settings as rs
from companion_v2.conversation import voice_prosody as vp
from companion_v2.foundation.refs import ScopeKind
from tests.test_voice_shape import _sine, requires_ffmpeg
from tests.test_voice_prosody_integration import _policy, _Event, _Renderer, _crv


@pytest.mark.parametrize('label,key', zip(
    ('轻快雀跃', '温柔地', '轻声，带点害羞和别扭', '委屈', '悲伤', '紧张', '撒娇', '平静'),
    ('excited', 'gentle', 'shy', 'hurt', 'sad', 'nervous', 'playful', 'calm')))
def test_zh(label, key):
    msg = f'[{label}]你好'
    assert vp.extract_emotion_cues(msg) == (key,)
    assert voice.render_cues_for('plain', msg) == '你好'
    assert voice.render_cues_for('drama_3', msg) == msg


@pytest.mark.parametrize('msg', ['我好兴奋', '数组[0]', '你好[兴奋]呀', '[兴奋]你好[难过]呀',
                                 '[不兴奋]你好', '[兴奋](url)', '`[兴奋]`', '[兴奋]'])
def test_no_trigger(msg):
    assert not vp.extract_emotion_cues(msg)


def test_tidy_and_guard():
    assert vp.tidy_speech_node('我………`a~~~` ~~删除~~ 好~~~') == '我……`a~~~` ~~删除~~ 好~'
    settings = vp.shape_from_policy(_policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_tempo=.98))
    assert vp.choose_shape(settings, 'zh', cues=('calm',)).tempo == .965
    assert vp.choose_shape(settings, 'zh', cues=('excited',), local_rate=True).tempo == 1
    assert vp.choose_shape(settings, 'zh', cues=('sad',)).tempo == .96
    assert vp.choose_shape(settings, 'zh', cues=('excited', 'sad')).tempo == .98


def test_policy_roundtrip():
    p = _policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_tempo=.98)
    assert rs.voice_policy(rs.voice_settings(p)).prosody_zh_tempo == .98


def test_auto_normal(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, 'tts_wait_budget', lambda *a, **k: None)
    renderer = _Renderer()
    policy = _policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_tempo=.98,
                     asmr_enabled=True, asmr_mode='auto')
    asyncio.run(crv._render_chunk(_Event(), None, '[轻快雀跃]你好', policy, kind='FriendMessage',
                singing=False, renderer=renderer, segment_index=0, segment_count=1, whole=True))
    assert renderer.options['prosody_shape'] == vp.Shape(1.015, 1.0)


@pytest.mark.parametrize('enabled', [True, False])
def test_bridge(monkeypatch, enabled):
    context = NS(get_using_tts_provider=lambda _: None, get_all_tts_providers=lambda: [], get_config=lambda *_: {})
    task = NS(scope=NS(kind=ScopeKind.PRIVATE, platform='qq', session_id='test'))
    provider = object()
    monkeypatch.setattr(voice, '_find_mimo_voice_clone', lambda *a, **kw: provider)
    renderer = voice.NativeVoiceReply(context)
    renderer._synthesize = AsyncMock(return_value=b'audio')
    msg = '[轻快雀跃]<soft>你好</soft>[A组]'
    assert asyncio.run(renderer.render(task, msg, prosody_controls=enabled))
    assert renderer._synthesize.await_args.args[1] == ('你好[A组]' if enabled else msg)


@requires_ffmpeg
def test_slowest_supported_tempo():
    src = _sine()
    out = asyncio.run(dsp.shape_or_original(src, vp.Shape(tempo=.95)))
    with wave.open(io.BytesIO(out)) as w:
        assert abs(w.getnframes()/w.getframerate() - 3/.95) < .06
    assert not dsp.is_shapeable_wav(src[:-100])


def test_queue_limit_timeout_and_cancel(monkeypatch):
    async def run():
        src = _sine(sec=.2)
        active = 0
        async def block(*args):
            nonlocal active
            active += 1
            try:
                await asyncio.sleep(3)
            finally:
                active -= 1
        monkeypatch.setattr(dsp, '_run_ffmpeg', block)
        async def submit(timeout):
            return await dsp.shape_or_original(src, vp.Shape(tempo=.98), timeout_s=timeout)
        jobs = [asyncio.create_task(submit(2)) for _ in range(2)]
        await asyncio.sleep(.02)
        assert active == 2
        assert await submit(.03) is src
        for job in jobs:
            job.cancel()
        results = await asyncio.gather(*jobs, return_exceptions=True)
        assert all(isinstance(e, asyncio.CancelledError) for e in results)
        assert active == 0
        assert await submit(.02) is src
        assert active == 0
    asyncio.run(run())


def test_cancel_reaps_child(monkeypatch):
    from companion_v2.foundation import subprocess_kit

    async def run():
        started = asyncio.Event()

        async def communicate(_):
            started.set()
            await asyncio.Event().wait()

        child = NS(returncode=None, communicate=communicate)
        managed = NS(process=child, terminate_tree=AsyncMock(), finalize=AsyncMock())
        monkeypatch.setattr(dsp, "resolve_media_binary", lambda _: "ffmpeg")
        monkeypatch.setattr(subprocess_kit, "spawn_managed_subprocess_async", AsyncMock(return_value=managed))
        job = asyncio.create_task(dsp._run_ffmpeg(b'', 'anull'))
        await asyncio.wait_for(started.wait(), 1)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        managed.terminate_tree.assert_awaited()
    asyncio.run(run())


def test_missing_ffmpeg_returns_original(monkeypatch):
    monkeypatch.setattr(dsp, "resolve_media_binary", lambda _: None)
    src = _sine(sec=.2)
    assert asyncio.run(dsp.shape_or_original(src, vp.Shape(tempo=.98))) is src
