# -*- coding: utf-8 -*-
"""A 侧通用语音扩展接口测试（离线，不调用真实 TTS）。"""
from __future__ import annotations

import asyncio

import pytest


def _ext():
    return pytest.importorskip("astrbot_host.voice_extensions")


UMO = "qq:FriendMessage:u1"


class _FakeExt:
    def __init__(self, reply=None, eligible=True):
        self.reply = reply
        self.eligible = eligible
        self.calls = 0

    async def eligible_v1(self, scope_ref, version=1):
        return self.eligible

    async def suggest_v1(self, request):
        self.calls += 1
        return self.reply


class _Meta:
    activated = True

    def __init__(self, inst):
        self.star_cls = inst


class _Context:
    def __init__(self, inst=None):
        self._meta = _Meta(inst) if inst else None

    def get_registered_star(self, name):
        return self._meta


def test_no_extension_returns_none():
    ext = _ext()
    assert ext.find_extension(_Context()) is None
    result = asyncio.run(ext.request_suggestion(
        _Context(), UMO, segment_ref="s", language="zh",
        speech_text="你好", provider_model="drama-3"))
    assert result is None


def test_suggestion_is_returned_once():
    ext = _ext()
    fake = _FakeExt({"v": 1, "segment_ref": "s", "level": 1, "drama_cues": ["shaky_breath"]})
    result = asyncio.run(ext.request_suggestion(
        _Context(fake), UMO, segment_ref="s", language="zh",
        speech_text="你好", provider_model="drama-3"))
    assert result["drama_cues"] == ["shaky_breath"]
    assert fake.calls == 1


def test_ineligible_extension_skips():
    ext = _ext()
    fake = _FakeExt({"v": 1}, eligible=False)
    assert asyncio.run(ext.request_suggestion(
        _Context(fake), UMO, segment_ref="s", language="zh",
        speech_text="你好", provider_model="drama-3")) is None
    assert fake.calls == 0


def test_scope_ref_is_stable_and_opaque():
    ext = _ext()
    a = ext.scope_ref(UMO)
    b = ext.scope_ref(UMO)
    assert a == b and "u1" not in a and len(a) == 24


class _CueHost:
    pass


def test_apply_extension_cues_boundaries():
    import ast
    src = open("astrbot_host/voice.py", encoding="utf-8").read()
    fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_apply_extension_cues"]
    ns = {"_EXT_CUES": {"shaky_breath": "[shaky breath]", "breathing": "[breathing]", "gasp": "[gasp]"}}
    exec(compile(ast.Module(body=fn, type_ignores=[]), "x", "exec"), ns)
    apply = ns["_apply_extension_cues"]
    assert apply("我……我还可以。继续说。", ["shaky_breath"]) == "我……[shaky breath]我还可以。继续说。"
    assert apply("没有标点的一整句", ["breathing"]) == "[breathing]没有标点的一整句"
    assert apply("第一句。第二句。", ["breathing", "gasp"]) == "第一句。[breathing]第二句。[gasp]"


class _NS:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def test_extension_cues_survive_prosody_controls(tmp_path):
    """prosody_controls 与 extension_cues 同时开启时 cue 不能被覆盖。"""
    import wave, io
    from astrbot_host.voice import NativeVoiceReply

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"\x00\x00" * 24000)
    wav = tmp_path / "out.wav"
    wav.write_bytes(buf.getvalue())
    sent = []

    async def get_audio(text):
        sent.append(text)
        return str(wav)

    provider = _NS(
        id="fish-drama",
        provider_config={"type": "fishaudio_tts_api", "model": "drama-3"},
        get_model=lambda: "drama-3",
        get_audio=get_audio,
    )
    context = _NS(
        get_provider_by_id=lambda pid: provider if pid == "fish-drama" else None,
        get_all_tts_providers=lambda: [provider],
    )
    task = _NS(scope=_NS(kind=__import__("companion_v2.foundation.refs", fromlist=["ScopeKind"]).ScopeKind.PRIVATE,
                         platform="qq", session_id="u1"))
    from unittest.mock import patch
    with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=str(tmp_path)):
        result = asyncio.run(NativeVoiceReply(context).render(
            task, "你好呀。", provider_id="fish-drama",
            prosody_controls=True,
            extension_cues=["soft_breath"],
        ))
    assert result is not None
    assert "[soft breath]" in sent[0], sent
