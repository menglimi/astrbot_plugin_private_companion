# -*- coding: utf-8 -*-
"""QQ 语音条出站音频规格对齐。

QQ 客户端固定按 SILK v3 24 kHz 单声道解码语音条。AstrBot 把 ``Record`` 交给协议端时
统一转成 WAV，但不收敛采样率和声道：插件给出 44.1 kHz 或双声道时，到 SILK 编码那一
步就会变调、发闷或出电音。这里在出站前先把音频规整成 24 kHz 单声道 16-bit PCM WAV。

约定：
- SILK 与已经合规的 24 kHz 单声道 WAV 原样放行，不合规的才走一次 FFmpeg。
- FFmpeg 缺失、超时、解码失败或输出异常，一律返回原音频，绝不阻断语音。
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import wave

from ..subprocess_kit import resolve_media_binary, run_managed_subprocess_async
from .voice_shape import _finalize_streamed_wav

QQ_VOICE_SAMPLE_RATE = 24000
# 与 asmr_dsp.QQ_MONO_SAFE_PLATFORMS 保持同一组平台，避免额外拉入 numpy 依赖。
QQ_VOICE_PLATFORMS = frozenset({
    "aiocqhttp", "qq", "onebot", "onebot_v11", "qq_official", "napcat",
})
NORMALIZE_TIMEOUT_S = 8.0
MAX_AUDIO_BYTES = 10_000_000

logger = logging.getLogger("[CompanionV2][qq_voice]")


def is_qq_voice_platform(name: str) -> bool:
    """该平台是否按 QQ 语音条的 SILK 规格解码。"""
    return str(name or "").strip().lower() in QQ_VOICE_PLATFORMS


def _already_qq_voice(data: bytes) -> bool:
    """SILK，或已是 24 kHz 单声道 16-bit PCM WAV，都无需再转。"""
    if data.startswith(b"\x02#!SILK_V3") or data.startswith(b"#!SILK_V3"):
        return True
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return False
    try:
        with wave.open(io.BytesIO(data), "rb") as stream:
            return (stream.getcomptype() == "NONE"
                    and stream.getframerate() == QQ_VOICE_SAMPLE_RATE
                    and stream.getnchannels() == 1
                    and stream.getsampwidth() == 2)
    except (EOFError, wave.Error, ValueError, OSError):
        return False


async def _to_qq_voice_wav(data: bytes) -> bytes | None:
    exe = resolve_media_binary("ffmpeg")
    if not exe:
        logger.info("[qq_voice] ffmpeg unavailable, leaving audio untouched")
        return None
    try:
        result = await run_managed_subprocess_async(
            exe, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", "pipe:0",
            "-map_metadata", "-1",
            "-ac", "1",
            "-ar", str(QQ_VOICE_SAMPLE_RATE),
            "-acodec", "pcm_s16le",
            "-fs", str(MAX_AUDIO_BYTES),
            "-f", "wav", "pipe:1",
            timeout=NORMALIZE_TIMEOUT_S,
            input_bytes=data,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except Exception as error:
        logger.info("[qq_voice] ffmpeg failed: %s", error)
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    return _finalize_streamed_wav(result.stdout)


async def normalize_qq_voice_base64(file_value: str) -> str:
    """把 ``base64://`` 语音规整成 24 kHz 单声道 WAV；任何异常都返回原值。"""
    if not isinstance(file_value, str) or not file_value.startswith("base64://"):
        return file_value
    try:
        data = base64.b64decode(file_value[len("base64://"):])
    except Exception:
        return file_value
    if not data or len(data) > MAX_AUDIO_BYTES or _already_qq_voice(data):
        return file_value
    converted = await _to_qq_voice_wav(data)
    if not converted:
        return file_value
    return "base64://" + base64.b64encode(converted).decode("ascii")
