# -*- coding: utf-8 -*-
"""普通语音的声学微调（A3a）：WAV 解析 + FFmpeg rubberband / equalizer。

只处理成功合成、可完整解析的 16-bit PCM WAV；其余格式、特殊场景、
中性参数、超限或任何失败都原样返回输入音频，不重试合成、不新增有损编码。
"""
from __future__ import annotations

import asyncio
import io
import logging
import shutil
import struct
import wave
from dataclasses import dataclass

# 允许处理的音频上限（秒）与子进程时间上限（秒）。
MAX_SHAPE_SECONDS = 30.0
SHAPE_TIMEOUT_S = 3.0
MAX_CHANNELS = 2
MAX_CONCURRENCY = 2

# 预定义 EQ：只认这两个名字，其它一律当作 off。
_EQ_FILTERS = {
    "off": "",
    "warm": "equalizer=f=180:t=q:w=1:g=1",
}

from weakref import WeakKeyDictionary
_limits = WeakKeyDictionary()

logger = logging.getLogger("[CompanionV2][prosody]")


@dataclass(frozen=True)
class ShapePlan:
    pitch: float = 1.0
    tempo: float = 1.0
    eq: str = "off"

    @property
    def is_neutral(self) -> bool:
        return abs(self.pitch - 1.0) < 1e-6 and abs(self.tempo - 1.0) < 1e-6 and self.eq == "off"


def _plan_from(value, *, max_pitch: float = 1.04) -> ShapePlan:
    """把 prosody.Shape 或 dict 归一成 ShapePlan；非法一律中性。

    ``max_pitch`` 默认沿用普通声学校验上限；只有受控的扩展通道可以放宽。
    """
    if value is None:
        return ShapePlan()
    pitch = getattr(value, "pitch", None)
    tempo = getattr(value, "tempo", None)
    eq = getattr(value, "eq", None)
    if isinstance(value, dict):
        pitch = value.get("pitch", 1.0)
        tempo = value.get("tempo", 1.0)
        eq = value.get("eq", "off")
    if any(type(v) not in (float, int, type(None)) for v in (pitch, tempo)):
        return ShapePlan()
    try:
        pitch = float(pitch if pitch is not None else 1.0)
        tempo = float(tempo if tempo is not None else 1.0)
    except (TypeError, ValueError, OverflowError):
        return ShapePlan()
    if not (0.96 <= pitch <= max_pitch) or not (0.95 <= tempo <= 1.05):
        return ShapePlan()
    eq = str(eq or "off").strip().casefold()
    if eq not in _EQ_FILTERS:
        eq = "off"
    return ShapePlan(pitch, tempo, eq)


def _read_wav_info(audio: bytes) -> tuple[int, int, int, int] | None:
    """返回 (channels, sampwidth, framerate, nframes)；非 16-bit PCM WAV 返回 None。"""
    if not isinstance(audio, (bytes, bytearray)) or len(audio) < 44:
        return None
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return None
    try:
        with wave.open(io.BytesIO(audio), "rb") as stream:
            channels = stream.getnchannels()
            sampwidth = stream.getsampwidth()
            framerate = stream.getframerate()
            nframes = stream.getnframes()
            comptype = stream.getcomptype()
            if framerate not in (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000):
                return None
            if len(audio) > 10_000_000 or nframes * sampwidth * channels > len(audio):
                return None
            if len(stream.readframes(nframes)) != nframes * channels * sampwidth:
                return None
    except (EOFError, wave.Error, struct.error, ValueError, OSError):
        return None
    if comptype != "NONE" or sampwidth != 2:
        return None
    if channels < 1 or channels > MAX_CHANNELS or framerate <= 0 or nframes <= 0:
        return None
    return channels, sampwidth, framerate, nframes


def is_shapeable_wav(audio: bytes) -> bool:
    """合格输入：可解析、16-bit PCM、1-2 声道、且不超过 30 秒。"""
    info = _read_wav_info(audio)
    if info is None:
        return False
    channels, _sampwidth, framerate, nframes = info
    if nframes / float(framerate) > MAX_SHAPE_SECONDS:
        return False
    return True


def _build_af(plan: ShapePlan) -> str:
    parts = []
    if abs(plan.pitch - 1.0) > 1e-6 or abs(plan.tempo - 1.0) > 1e-6:
        parts.append(f"rubberband=pitch={plan.pitch:.4f}:tempo={plan.tempo:.4f}")
    eq = _EQ_FILTERS.get(plan.eq, "")
    if eq:
        parts.append(eq)
    return ",".join(parts)


async def _run_ffmpeg(audio, af):
    exe = shutil.which('ffmpeg')
    if not exe:
        return None
    proc = await asyncio.create_subprocess_exec(
        exe, '-hide_banner', '-loglevel', 'error', '-f', 'wav', '-i', 'pipe:0',
        '-af', af, '-fs', '10000000', '-f', 'wav', '-acodec', 'pcm_s16le', 'pipe:1',
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    task = asyncio.create_task(proc.communicate(audio))
    try:
        out, _ = await asyncio.shield(task)
        return out if proc.returncode == 0 else None
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await asyncio.gather(task, return_exceptions=True)
        await proc.wait()


def _fix_streamed_wav_header(out: bytes) -> bytes:
    """ffmpeg 写往 pipe 的 wav 无法回填长度：把 RIFF 大小与 data 大小按实际字节修正。

    nframes 的占位值（0x7fffffff）会让 wave 读到 2147483647 帧，必须按数据区实际大小重写。
    """
    if len(out) < 44 or out[:4] != b"RIFF" or out[8:12] != b"WAVE":
        return out
    # 找 data chunk。
    pos = 12
    while pos + 8 <= len(out):
        cid = out[pos:pos + 4]
        csize = struct.unpack_from("<I", out, pos + 4)[0]
        if cid == b"data":
            payload_start = pos + 8
            payload = len(out) - payload_start
            buf = bytearray(out)
            struct.pack_into("<I", buf, 4, len(out) - 8)
            struct.pack_into("<I", buf, pos + 4, payload)
            return bytes(buf)
        if pos + 8 + csize > len(out):
            break
        pos += 8 + (csize + (csize & 1))
    return out


def _validate_output(original, out, tempo=1.0):
    if not out or len(out) > 10_000_000:
        return None
    out = _fix_streamed_wav_header(out)
    before, after = _read_wav_info(original), _read_wav_info(out)
    if not before or not after or before[:3] != after[:3]:
        return None
    expected = before[3] / tempo
    # 容差同时覆盖两件事：rubberband 的边界补齐，以及部分编码器按帧块取整。
    tol = max(256, expected * .05)
    if abs(after[3] - expected) > tol:
        logger.info('[prosody] shape reject frames expected=%.0f got=%d tol=%.0f',
                    expected, after[3], tol)
        return None
    return out


async def shape_or_original(audio: bytes, shape, *, timeout_s=SHAPE_TIMEOUT_S,
                            max_pitch: float = 1.04) -> bytes:
    loop = asyncio.get_running_loop()
    start = loop.time()
    plan = _plan_from(shape, max_pitch=max_pitch)
    fmt = 'wav' if audio[:4] == b'RIFF' else 'other'
    def finish(result, reason):
        logger.info('[prosody] shape %s format=%s pitch=%s tempo=%s eq=%s in_bytes=%d out_bytes=%d elapsed_ms=%d',
                    reason, fmt, plan.pitch, plan.tempo, plan.eq, len(audio), len(result),
                    int((loop.time() - start) * 1000))
        return result
    if plan.is_neutral:
        return audio
    if not is_shapeable_wav(audio):
        return finish(audio, 'skip_unshapeable')
    sem = _limits.get(loop)
    if sem is None:
        sem = _limits[loop] = asyncio.Semaphore(MAX_CONCURRENCY)

    async def process():
        async with sem:
            return await _run_ffmpeg(bytes(audio), _build_af(plan))
    try:
        out = await asyncio.wait_for(process(), min(timeout_s, SHAPE_TIMEOUT_S))
        if not out:
            return finish(audio, 'ffmpeg_failed')
        valid = _validate_output(audio, out, plan.tempo)
        return finish(valid, 'applied') if valid else finish(audio, 'invalid_output')
    except asyncio.CancelledError:
        raise
    except asyncio.TimeoutError:
        return finish(audio, 'timeout')
    except Exception:
        return finish(audio, 'exception')
