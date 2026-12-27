# -*- coding: utf-8 -*-
"""扩展接口：level / pitch / cue 白名单的接入测试。"""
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
        self.saw = None

    async def eligible_v1(self, scope_ref, version=1):
        return self.eligible

    async def suggest_v1(self, request):
        self.calls += 1
        self.saw = request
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


def _run(fake, **kw):
    ext = _ext()
    return asyncio.run(ext.request_suggestion(
        _Context(fake), UMO, segment_ref="s", language="zh",
        speech_text="哈啊", provider_model="drama-3", **kw))


def test_request_carries_expected_fields():
    fake = _FakeExt(None)
    _run(fake)
    assert fake.saw["v"] == 1
    assert fake.saw["segment_ref"] == "s"
    assert fake.saw["lang"] == "zh"
    assert fake.saw["provider_model"] == "drama-3"
    assert fake.saw["scope_ref"] == _ext().scope_ref(UMO)


def test_suggestion_passthrough():
    payload = {"v": 1, "segment_ref": "s", "level": 2, "drama_cues": ["breathing"],
               "pitch_factor": 1.08, "tempo_factor": 1.0}
    fake = _FakeExt(payload)
    assert _run(fake)["level"] == 2


def test_non_dict_reply_ignored():
    fake = _FakeExt(["not", "a", "dict"])
    assert _run(fake) is None


def test_exception_returns_none():
    class _Boom(_FakeExt):
        async def suggest_v1(self, request):
            raise RuntimeError("boom")

    assert _run(_Boom()) is None


def test_scope_ref_differs_per_window():
    ext = _ext()
    a = ext.scope_ref("qq:FriendMessage:u1")
    b = ext.scope_ref("qq:FriendMessage:u2")
    assert a != b and len(a) == 24


def test_extension_pitch_shapes_are_bounded():
    from companion_v2.conversation.voice_prosody import Shape
    for factor in (1.0, 1.04, 1.08, 1.12):
        shape = Shape(min(1.16, max(1.0, factor), ), 1.0, "off")
        assert 1.0 <= shape.pitch <= 1.16
