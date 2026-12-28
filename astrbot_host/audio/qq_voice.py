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
import logging

from ..subprocess_kit import resolve_media_binary, run_managed_subprocess_async
from .voice_shape import _finalize_streamed_wav, _read_wav_info

QQ_VOICE_SAMPLE_RATE = 24000
QQ_VOICE_PLATFORMS = frozenset({
    "aiocqhttp", "qq", "onebot", "onebot_v11", "qq_official", "qq_official_webhook", "napcat",
})
NORMALIZE_TIMEOUT_S = 8.0
MAX_AUDIO_BYTES = 10_000_000

logger = logging.getLogger("[CompanionV2][qq_voice]")


def is_qq_voice_platform(name: str) -> bool:
    """该平台是否按 QQ 语音条的 SILK 规格解码。"""
    return str(name or "").strip().lower() in QQ_VOICE_PLATFORMS


def _is_qq_wav(data: bytes) -> bool:
    info = _read_wav_info(data)
    return info is not None and info[:3] == (1, 2, QQ_VOICE_SAMPLE_RATE)


async def _to_qq_voice_wav(data: bytes) -> bytes | None:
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
        timeout=NORMALIZE_TIMEOUT_S,
        input_bytes=data,
        stderr=asyncio.subprocess.DEVNULL,
    )
    if result.returncode != 0 or not result.stdout or len(result.stdout) > MAX_AUDIO_BYTES:
        return None
    converted = _finalize_streamed_wav(result.stdout)
    return converted if _is_qq_wav(converted) else None


async def normalize_qq_voice_base64(file_value: str) -> str:
    """把 ``base64://`` 语音规整成 24 kHz 单声道 WAV；任何异常都返回原值。"""
    if not isinstance(file_value, str) or not file_value.startswith("base64://"):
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
        converted = await _to_qq_voice_wav(data)
    except Exception as error:
        logger.info("[qq_voice] normalization unavailable: %s", type(error).__name__)
        return file_value
    if not converted:
        return file_value
    return "base64://" + base64.b64encode(converted).decode("ascii")
