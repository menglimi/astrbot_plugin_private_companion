# -*- coding: utf-8 -*-
"""扩展与普通语音共用声学边界。"""
from __future__ import annotations

import pytest

from astrbot_host.audio import voice_shape as vs
from companion_v2.conversation.voice_prosody import Shape


@pytest.mark.parametrize("pitch", [1.08, 1.12, 1.16, 1.2, 0.95])
def test_invalid_pitch_is_neutral(pitch):
    assert vs._plan_from(Shape(pitch, 1.0, "off")).is_neutral


def test_max_pitch_is_valid():
    plan = vs._plan_from(Shape(1.04, 1.0, "off"))
    assert not plan.is_neutral and plan.pitch == 1.04


def test_slow_tempo_still_valid():
    plan = vs._plan_from(Shape(1.0, 0.95, "off"))
    assert not plan.is_neutral and plan.tempo == 0.95
