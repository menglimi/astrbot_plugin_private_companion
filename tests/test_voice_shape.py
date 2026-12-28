# -*- coding: utf-8 -*-
"""声学微调测试：WAV 解析、pitch/tempo/EQ、失败回原音、跳过规则。"""
from __future__ import annotations

import array
import asyncio
import io
import math
import struct
import unittest
import wave

from astrbot_host.audio.voice_shape import (
    ShapePlan, _build_af, is_shapeable_wav, shape_or_original,
)
from astrbot_host.subprocess_kit import resolve_media_binary

requires_ffmpeg = unittest.skipUnless(resolve_media_binary("ffmpeg"), "real audio processing requires FFmpeg")


def _sine(freq=440, sr=24000, sec=3.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(
            struct.pack("<h", int(0.2 * 32767 * math.sin(2 * math.pi * freq * i / sr)))
            for i in range(int(sr * sec))
        ))
    return buf.getvalue()


def _freq(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
    a = array.array("h")
    a.frombytes(raw)
    zc = sum(1 for i in range(1, len(a)) if (a[i - 1] < 0) != (a[i] < 0))
    return zc / (2.0 * (n / sr))


class ShapeAudioTests(unittest.TestCase):
    @requires_ffmpeg
    def test_pitch_shifts_frequency(self):
        a = _sine(440)
        out = asyncio.run(shape_or_original(a, ShapePlan(pitch=1.04)))
        self.assertNotEqual(out, a)
        self.assertAlmostEqual(_freq(out), 440 * 1.04, delta=440 * 1.04 * 0.01)

    @requires_ffmpeg
    def test_tempo_shortens_duration(self):
        a = _sine(440)
        out = asyncio.run(shape_or_original(a, ShapePlan(tempo=1.05)))
        with wave.open(io.BytesIO(out), "rb") as w:
            dur = w.getnframes() / w.getframerate()
        self.assertAlmostEqual(dur, 3.0 / 1.05, delta=0.06)

    @requires_ffmpeg
    def test_eq_warm_changes_samples(self):
        a = _sine(440)
        out = asyncio.run(shape_or_original(a, ShapePlan(eq="warm")))
        self.assertNotEqual(out, a)

    def test_neutral_returns_original_identity(self):
        a = _sine(440)
        self.assertIs(asyncio.run(shape_or_original(a, ShapePlan())), a)

    def test_invalid_input_returns_original(self):
        b = b"not a wav" * 10
        self.assertIs(asyncio.run(shape_or_original(b, ShapePlan(pitch=1.02))), b)

    def test_too_long_wav_skipped(self):
        a = _sine(440, sec=31.0)
        self.assertFalse(is_shapeable_wav(a))
        self.assertIs(asyncio.run(shape_or_original(a, ShapePlan(pitch=1.02))), a)

    @requires_ffmpeg
    def test_stereo_wav_supported(self):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"".join(
                struct.pack("<hh", int(0.2 * 32767 * math.sin(2 * math.pi * 440 * i / 24000)),
                            int(0.2 * 32767 * math.sin(2 * math.pi * 440 * i / 24000)))
                for i in range(24000)
            ))
        a = buf.getvalue()
        self.assertTrue(is_shapeable_wav(a))
        out = asyncio.run(shape_or_original(a, ShapePlan(pitch=1.02)))
        self.assertNotEqual(out, a)


class ShapePlanTests(unittest.TestCase):
    def test_af_builder(self):
        self.assertEqual(_build_af(ShapePlan(1.04, 1.0, "off")), "rubberband=pitch=1.0400:tempo=1.0000")
        self.assertEqual(_build_af(ShapePlan(1.0, 0.98, "warm")),
                         "rubberband=pitch=1.0000:tempo=0.9800,equalizer=f=180:t=q:w=1:g=1")
        self.assertEqual(_build_af(ShapePlan()), "")

    def test_plan_coerces_bad_values(self):
        from astrbot_host.audio.voice_shape import _plan_from
        self.assertEqual(_plan_from(ShapePlan(9.0, 1.0, "off")).pitch, 1.0)
        self.assertEqual(_plan_from({"pitch": float("nan"), "tempo": True, "eq": "evil"}).eq, "off")
        self.assertTrue(_plan_from({"pitch": 1.0, "tempo": 1.0, "eq": "off"}).is_neutral)


if __name__ == "__main__":
    unittest.main()
