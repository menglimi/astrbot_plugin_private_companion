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
        _Context(fake), UMO, plugin_id="test_voice", segment_ref="s", language="zh",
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
               "pitch_factor": 1.03, "tempo_factor": 1.0}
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


@pytest.mark.parametrize("invalid", [
    {"v": 2}, {"v": True}, {"segment_ref": "other"}, {"level": True},
    {"drama_cues": "pause"}, {"drama_cues": ["untrusted"]}, {"drama_cues": ["pause"] * 3},
    {"pitch_factor": 1.08}, {"pitch_factor": float("nan")}, {"pitch_factor": True},
])
def test_invalid_reply_declined(invalid):
    fake = _FakeExt({"v": 1, "segment_ref": "s", **invalid})
    assert _run(fake, allow_pitch=True) is None


@pytest.mark.parametrize("eligible", [False, "yes", None])
def test_eligibility_must_explicitly_opt_in(eligible):
    fake = _FakeExt(eligible=eligible)
    if eligible is None:
        fake.eligible_v1 = None
    assert _run(fake) is None
    assert fake.calls == 0


def test_no_extension():
    assert _run(None) is None


def test_instance_changed_during_eligibility_does_not_receive_speech():
    class Reloaded(_FakeExt):
        async def eligible_v1(self, *args):
            self._terminated = True
            return True

    fake = Reloaded()
    assert _run(fake) is None
    assert not fake.calls


def test_one_deadline_for_both_calls():
    class Slow(_FakeExt):
        async def eligible_v1(self, *args):
            await asyncio.sleep(0.035)
            return True

        async def suggest_v1(self, request):
            await asyncio.sleep(0.035)
            return {"v": 1, "segment_ref": "s"}

    assert _run(Slow()) is None
