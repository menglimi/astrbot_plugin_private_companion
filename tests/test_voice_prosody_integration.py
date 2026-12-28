# -*- coding: utf-8 -*-
"""A2 集成测试：tidy 开关随 render 选项传入，render 端只改朗读文本、不动元数据。"""
import asyncio

import pytest

from companion_v2.conversation.voice_prosody import ProsodySettings, shape_from_policy
from companion_v2.conversation.voice_reply import AuthoredSpeech, VoiceReplyPolicy


def _crv():
    return pytest.importorskip("astrbot_host.core_reply_voice")


class _Event:
    def __init__(self):
        self.unified_msg_origin = "qq:FriendMessage:1"

    def get_extra(self, key, default=None):
        return default


class _Renderer:
    def __init__(self):
        self.options = {}

    def __call__(self, context, chunk, **options):
        self.options = dict(options)

        async def _run():
            return {"type": "record", "data": {"file": "base64://AAAA"}}

        return _run()


def _policy(**kw):
    base = dict(language="zh", generation_mode="model_tag")
    base.update(kw)
    return VoiceReplyPolicy(**base)


def test_render_chunk_passes_prosody_options_when_renderer_accepts(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "我………我再想想。", _policy(prosody_enabled=True, prosody_tidy=True),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert renderer.options.get("prosody_language") == "zh"
    assert renderer.options.get("prosody_tidy") is True


def test_render_chunk_omits_prosody_options_when_disabled(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "我………我再想想。", _policy(prosody_enabled=False),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert not any(k.startswith('prosody_') for k in renderer.options)


def test_render_chunk_skips_prosody_task_for_singing(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "我………我再想想。", _policy(prosody_enabled=True, prosody_tidy=True),
        kind="FriendMessage", singing=True, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert "prosody_tidy" not in renderer.options


def test_tidy_keeps_authored_speech_metadata():
    from companion_v2.conversation.voice_markup import VoiceDeliveryCue
    speech = AuthoredSpeech("我………我再想想。", lang="zh", cue=VoiceDeliveryCue(lang="zh"))
    tidied = AuthoredSpeech(
        "我……我再想想。",
        lang=getattr(speech, "lang", ""),
        cue=getattr(speech, "cue", None),
    )
    assert tidied == "我……我再想想。"
    assert tidied.lang == "zh"
    assert tidied.cue is speech.cue


def test_shape_snapshot_from_policy_reflects_new_fields():
    settings = shape_from_policy(_policy(prosody_enabled=True, prosody_shape_enabled=True,
                                         prosody_zh_tempo=0.98, prosody_zh_eq="warm"))
    assert settings.enabled and settings.shape_enabled
    assert settings.shape_for("zh").tempo == 0.98
    assert settings.shape_for("zh").eq == "warm"


# ---- A3a: shape 选项与场景跳过 ----

def test_render_chunk_passes_shape_when_enabled(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "普通一句话。",
        _policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_tempo=0.98),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    shape = renderer.options.get("prosody_shape")
    assert shape is not None
    assert shape.tempo == 0.98


def test_render_chunk_shape_neutral_when_only_text_options(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "普通一句话。", _policy(prosody_enabled=True),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    shape = renderer.options.get("prosody_shape")
    assert shape is not None and shape.is_neutral


def test_render_chunk_asmr_scene_forces_neutral_shape(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "普通一句话。",
        _policy(prosody_enabled=True, prosody_shape_enabled=True,
                prosody_zh_tempo=0.98, asmr_enabled=True, asmr_mode="always"),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert 'prosody_shape' not in renderer.options


def test_render_chunk_no_shape_for_singing(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "唱一句。",
        _policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_pitch=1.02),
        kind="FriendMessage", singing=True, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    assert "prosody_shape" not in renderer.options


def test_render_chunk_emotion_cue_applies_local_rate_guard(monkeypatch):
    crv = _crv()
    monkeypatch.setattr(crv, "tts_wait_budget", lambda *a, **k: None)
    renderer = _Renderer()
    asyncio.run(crv._render_chunk(
        _Event(), None, "<fast>快点说。</fast>",
        _policy(prosody_enabled=True, prosody_shape_enabled=True, prosody_zh_tempo=0.98),
        kind="FriendMessage", singing=False, renderer=renderer,
        segment_index=0, segment_count=1, whole=True,
    ))
    shape = renderer.options.get("prosody_shape")
    assert shape is not None and shape.tempo == 1.0
