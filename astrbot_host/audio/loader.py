"""Frozen network/base64 locators only; cancellable native decoding in a child."""

import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys

from companion_v2.adapters.astrbot.native import NativeAudioLocator
from companion_v2.conversation.media.audio.models import AudioDescriptor, CapturedAudio, MAX_AUDIO_BYTES, MAX_WAVE_BYTES
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES
from companion_v2.execution.models import TaskError
from companion_v2.runtime.windows_job_object import attach_process_to_host_job
from ..media import fetch_image as fetch_public_attachment
from ..subprocess_kit import spawn_managed_subprocess_async


DECODE_TIMEOUT = 8
DECODE_ERRORS = frozenset({"host_audio_invalid", "host_audio_format_unsupported", "host_audio_limit",
                           "host_audio_decoder_unavailable"})


def _b64decode_strict(encoded: str) -> bytes:
    return base64.b64decode(encoded, validate=True)


async def decode_audio(content, position):
    if not 0 < len(content) <= MAX_AUDIO_BYTES:
        raise TaskError("host_audio_limit", "voice exceeds the intake byte budget")
    managed = await spawn_managed_subprocess_async(
        sys.executable, "-X", "utf8", "-m", "astrbot_host.audio.worker",
        cwd=Path(__file__).resolve().parents[2],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        host_job_attacher=attach_process_to_host_job,
    )
    process = managed.process
    try:
        output, _ = await asyncio.wait_for(process.communicate(content), DECODE_TIMEOUT)
        if len(output) > MAX_WAVE_BYTES + 2048:
            raise ValueError("worker response exceeded its budget")
        header, _, waveform = output.partition(b"\n")
        data = json.loads(header)
        if process.returncode:
            code = data.get("error")
            raise TaskError(code if code in DECODE_ERRORS else "host_audio_invalid", "voice could not be decoded completely")
        return CapturedAudio(AudioDescriptor(**{**data, "position": position}), content, waveform)
    except asyncio.TimeoutError:
        raise TaskError("host_audio_decode_timeout", "voice decoding exceeded its bounded preparation time") from None
    finally:
        # Cancellation and timeout must reap the decoder process tree before capture ends.
        if process.returncode is None:
            await managed.terminate_tree(wait_timeout=3.0)
        else:
            await managed.finalize(wait_zero_timeout=1.5)


async def load_native_audio(locator):
    if type(locator) is not NativeAudioLocator:
        raise TaskError("host_audio_location_invalid", "voice requires a frozen original component")
    try:
        value = locator.locator
        if value.startswith("base64://"):
            encoded = value[9:]
            if len(encoded) > (MAX_AUDIO_BYTES + 2) // 3 * 4:
                raise TaskError("host_audio_limit", "voice exceeds the intake byte budget")
            content = await asyncio.to_thread(_b64decode_strict, encoded)
        else:
            # The existing public attachment transport enforces this same byte
            # ceiling and checks redirects plus the actual connector DNS result.
            assert MAX_AUDIO_BYTES == MAX_IMAGE_BYTES
            content = await fetch_public_attachment(value)
        return await decode_audio(content, locator.position)
    except TaskError as error:
        if error.code.startswith("host_image_"):
            raise TaskError(error.code.replace("host_image_", "host_audio_", 1), "original voice attachment is unavailable") from None
        raise
    except Exception:
        raise TaskError("host_audio_fetch_failed", "original voice could not be prepared") from None
