"""Breeze 审计修复回归：共享语音规则、Breeze 方向模板与路由诊断方向字段。"""

import asyncio

import pytest

from astrbot_host.breeze_audio import BREEZE_PROVIDER_TYPE
from astrbot_host.core_reply_perception import _tts_route
from companion_v2.system_prompts.catalog import (
    VOICE_RULES,
    VOICE_RULES_FOREIGN_TRANSLATION,
    _VOICE_RULES_SHARED,
)


class _Event:
    unified_msg_origin = "probe:FriendMessage:local"


class _Provider:
    def __init__(self, provider_type, model="breeze-tts-2"):
        self.provider_config = {"type": provider_type, "model": model}
        self._model = model

    def get_model(self):
        return self._model


class _Context:
    def __init__(self, provider):
        self._provider = provider

    def get_config(self, **_kwargs):
        return {}

    def get_using_tts_provider_async(self, **_kwargs):
        return self._provider


def _route(provider):
    return asyncio.run(_tts_route(_Context(provider), _Event(), {}))


def test_shared_voice_rules_stay_neutral_about_pause_tags():
    # 共享规则同时喂给 FishAudio / IndexTTS2，不能替 Breeze 授权 [停顿] 写法。
    assert "[停顿]" not in _VOICE_RULES_SHARED
    assert "[pause]" in _VOICE_RULES_SHARED
    assert _VOICE_RULES_SHARED in VOICE_RULES
    assert _VOICE_RULES_SHARED in VOICE_RULES_FOREIGN_TRANSLATION


@pytest.mark.parametrize("provider, expected", [
    (_Provider(BREEZE_PROVIDER_TYPE), {"breeze_directions": True, "drama_3_directions": False}),
    (_Provider("fishaudio_tts_api", "drama-3"), {"breeze_directions": False, "drama_3_directions": True}),
    # 没解析到 Provider 时两个方向字段都必须是 false，而不是缺键。
    (None, {"breeze_directions": False, "drama_3_directions": False}),
])
def test_tts_route_direction_fields(provider, expected):
    route = _route(provider)
    assert {key: route[key] for key in expected} == expected
