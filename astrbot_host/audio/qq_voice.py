# -*- coding: utf-8 -*-
"""QQ 语音条出站音频规格对齐。

部分 QQ 协议端在转换高采样率或双声道语音时可能失真。
按需在出站前将音频规整成 24 kHz 单声道 16-bit PCM WAV。

约定：
- SILK 与已经合规的 24 kHz 单声道 WAV 原样放行，不合规的才走一次 FFmpeg。
- FFmpeg 缺失、超时、解码失败或输出异常，一律返回原音频，绝不阻断语音。
"""
from __future__ import annotations

import asyncio
import base64
from functools import wraps
import inspect
import logging
import math
import re
import time
from weakref import WeakKeyDictionary

from ..subprocess_kit import resolve_media_binary, run_managed_subprocess_async
from .voice_shape import _finalize_streamed_wav, _read_wav_info

QQ_VOICE_SAMPLE_RATE = 24000
QQ_VOICE_PLATFORMS = frozenset({
    "aiocqhttp", "qq", "onebot", "onebot_v11", "qq_official", "qq_official_webhook", "napcat",
})
_QQ_VOICE_TOKEN_RE = re.compile(r"(?:aiocqhttp|onebot(?:v\d+)?|napcat|qq(?:official)?)(?:\d+|bot\d*)?")
NORMALIZE_TIMEOUT_S = 8.0
MAX_AUDIO_BYTES = 10_000_000
MAX_CONCURRENCY = 2

_limits: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()
_fallback_limits: dict[int, tuple[asyncio.AbstractEventLoop, asyncio.Semaphore]] = {}
logger = logging.getLogger("[CompanionV2][qq_voice]")


def _loop_semaphore(loop: asyncio.AbstractEventLoop) -> asyncio.Semaphore:
    try:
        sem = _limits.get(loop)
        if sem is None:
            sem = _limits[loop] = asyncio.Semaphore(MAX_CONCURRENCY)
        return sem
    except TypeError:
        for key in [
            k for k, (stored_loop, _) in _fallback_limits.items()
            if callable(getattr(stored_loop, "is_closed", None)) and stored_loop.is_closed()
        ]:
            _fallback_limits.pop(key, None)
        entry = _fallback_limits.get(id(loop))
        if entry is not None and entry[0] is loop:
            return entry[1]
        sem = asyncio.Semaphore(MAX_CONCURRENCY)
        _fallback_limits[id(loop)] = (loop, sem)
        return sem


def is_qq_voice_platform(name: str, *, platform_type: str = "") -> bool:
    """该平台是否按 QQ 语音条的 SILK 规格解码。"""
    ptype = str(platform_type or "").strip().lower()
    if ptype:
        return ptype in QQ_VOICE_PLATFORMS
    folded = str(name or "").strip().lower()
    if not folded:
        return False
    if folded in QQ_VOICE_PLATFORMS:
        return True
    tokens = [tok for tok in re.split(r"[^a-z0-9]+", folded) if tok]
    return any(_QQ_VOICE_TOKEN_RE.fullmatch(tok) is not None for tok in tokens)


def _is_qq_wav(data: bytes) -> bool:
    info = _read_wav_info(data)
    return info is not None and info[:3] == (1, 2, QQ_VOICE_SAMPLE_RATE)


async def _to_qq_voice_wav(data: bytes, *, timeout_s: float = NORMALIZE_TIMEOUT_S) -> bytes | None:
    exe = resolve_media_binary("ffmpeg")
    if not exe:
        logger.info("[qq_voice] ffmpeg unavailable, leaving audio untouched")
        return None
    result = await run_managed_subprocess_async(
        exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
        "-i", "pipe:0",
        "-map_metadata", "-1",
        "-ac", "1",
        "-ar", str(QQ_VOICE_SAMPLE_RATE),
        "-acodec", "pcm_s16le",
        # FFmpeg 达到 -fs 仍可成功退出，多留一字节以识别被截断的输出。
        "-fs", str(MAX_AUDIO_BYTES + 1),
        "-f", "wav", "pipe:1",
        timeout=timeout_s,
        input_bytes=data,
        stderr=asyncio.subprocess.DEVNULL,
    )
    if result.returncode != 0 or not result.stdout or len(result.stdout) > MAX_AUDIO_BYTES:
        return None
    converted = _finalize_streamed_wav(result.stdout)
    return converted if _is_qq_wav(converted) else None


async def normalize_qq_voice_base64(file_value: str, *, timeout_s: float = NORMALIZE_TIMEOUT_S) -> str:
    """把 ``base64://`` 语音规整成 24 kHz 单声道 WAV；任何异常或超时都返回原值。"""
    if not isinstance(file_value, str) or not file_value.startswith("base64://"):
        return file_value
    if timeout_s is None:
        effective_timeout = NORMALIZE_TIMEOUT_S
    elif type(timeout_s) is bool or not isinstance(timeout_s, (int, float)):
        return file_value
    else:
        effective_timeout = min(float(timeout_s), NORMALIZE_TIMEOUT_S)
    if not math.isfinite(effective_timeout) or effective_timeout <= 0:
        return file_value
    if len(file_value) - len("base64://") > (MAX_AUDIO_BYTES + 2) // 3 * 4:
        return file_value
    try:
        data = base64.b64decode(file_value[len("base64://"):], validate=True)
    except ValueError:
        return file_value
    if not data or len(data) > MAX_AUDIO_BYTES or data.startswith((b"\x02#!SILK_V3", b"#!SILK_V3")):
        return file_value
    try:
        if _is_qq_wav(data):
            return file_value
        loop = asyncio.get_running_loop()
        sem = _loop_semaphore(loop)
        deadline = time.monotonic() + effective_timeout

        async def _run():
            async with sem:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                return await _to_qq_voice_wav(data, timeout_s=remaining)

        converted = await asyncio.wait_for(_run(), timeout=effective_timeout)
    except asyncio.CancelledError:
        raise
    except (TimeoutError, asyncio.TimeoutError):
        logger.info("[qq_voice] normalization timed out (timeout_s=%.2f), keeping original", effective_timeout)
        return file_value
    except Exception as error:
        logger.info("[qq_voice] normalization unavailable: %s", type(error).__name__)
        return file_value
    if not converted:
        return file_value
    return "base64://" + base64.b64encode(converted).decode("ascii")


def wrap_qq_voice_renderer(renderer, *, should_normalize, platform_type_for_context=None):
    """Wrap a host voice renderer to optionally normalize proactive QQ voice bubbles within budget."""

    @wraps(renderer)
    async def wrapped(task_context, text, *args, **kwargs):
        started = time.monotonic()
        segment = await renderer(task_context, text, *args, **kwargs)
        if not isinstance(segment, dict) or segment.get("type") != "record":
            return segment
        data = segment.get("data")
        file_value = data.get("file") if isinstance(data, dict) else None
        if not isinstance(file_value, str) or not file_value.startswith("base64://"):
            return segment
        try:
            enabled_result = should_normalize(task_context)
            if inspect.isawaitable(enabled_result):
                enabled_result = await enabled_result
            enabled = bool(enabled_result)
        except Exception:
            enabled = False
        if not enabled:
            return segment
        scope = getattr(task_context, "scope", None)
        scope_platform = str(getattr(scope, "platform", "") or "")
        platform_type = ""
        if callable(platform_type_for_context):
            try:
                platform_type = str(platform_type_for_context(task_context) or "")
            except Exception:
                platform_type = ""
        if not is_qq_voice_platform(scope_platform, platform_type=platform_type):
            return segment
        timeout_raw = kwargs.get("timeout_seconds")
        if (
            not isinstance(timeout_raw, bool)
            and isinstance(timeout_raw, (int, float))
            and math.isfinite(float(timeout_raw))
            and float(timeout_raw) > 0
        ):
            remaining = float(timeout_raw) - (time.monotonic() - started)
            if remaining <= 0:
                return segment
            normalized = await normalize_qq_voice_base64(file_value, timeout_s=remaining)
        else:
            normalized = await normalize_qq_voice_base64(file_value)
        if normalized == file_value:
            return segment
        return {**segment, "data": {**data, "file": normalized}}

    return wrapped
