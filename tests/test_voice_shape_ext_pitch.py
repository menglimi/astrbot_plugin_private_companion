# -*- coding: utf-8 -*-
"""声学扩展通道的 max_pitch 放行测试（回归）。"""
from __future__ import annotations

import pytest

from astrbot_host.audio import voice_shape as vs
from companion_v2.conversation.voice_prosody import Shape


def test_default_max_pitch_blocks_extended():
    assert vs._plan_from(Shape(1.08, 1.0, "off")).is_neutral


def test_max_pitch_opt_in_allows_extended():
    plan = vs._plan_from(Shape(1.08, 1.0, "off"), max_pitch=1.16)
    assert not plan.is_neutral and plan.pitch == 1.08


def test_max_pitch_rejects_beyond_ceiling():
    assert vs._plan_from(Shape(1.2, 1.0, "off"), max_pitch=1.16).is_neutral


def test_slow_tempo_still_valid():
    plan = vs._plan_from(Shape(1.0, 0.95, "off"), max_pitch=1.16)
    assert not plan.is_neutral and plan.tempo == 0.95
