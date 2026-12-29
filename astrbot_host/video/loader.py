"""Video network capture and disposable decoder lifetime; no event-loop decoding."""

import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from companion_v2.adapters.astrbot.native import NativeVideoLocator
from companion_v2.conversation.media.models import CapturedImage, MAX_TURN_BYTES
from companion_v2.conversation.media.video.models import CapturedVideo, VideoDescriptor, MAX_VIDEO_BYTES
from companion_v2.execution.models import TaskError
from companion_v2.runtime.windows_job_object import attach_process_to_host_job
from ..media import fetch_attachment
from ..subprocess_kit import (
    SafeTemporaryDirectory,
    spawn_managed_subprocess_async,
)


DECODE_TIMEOUT = 12
DECODE_ERRORS = frozenset({"host_video_invalid", "host_video_format_unsupported", "host_video_limit",
    "host_video_external_reference", "host_video_decoder_unavailable", "host_video_incomplete", "video_manifest_invalid"})


def _limit_error(message: str, *, subcode: str = "size_limit") -> TaskError:
    err = TaskError("host_video_limit", message)
    err.subcode = subcode
    return err


async def decode_video(content, position, *, max_selected_frames=None):
    if type(content) is not bytes or not 0 < len(content) <= MAX_VIDEO_BYTES:
        raise _limit_error("video exceeds its intake byte budget", subcode="size_limit")
    # The parent owns this directory so a killed native decoder cannot leave
    # an ungoverned original recording behind on disk. SafeTemporaryDirectory
    # tolerates transient Windows handle release delays without masking errors.
    with SafeTemporaryDirectory(prefix="v2-video-worker-") as scratch:
        return await _decode(content, position, scratch, max_selected_frames=max_selected_frames)


async def _decode(content, position, scratch, *, max_selected_frames=None):
    worker_args = [sys.executable, "-X", "utf8", "-m", "astrbot_host.video.worker", scratch]
    if max_selected_frames is not None:
        worker_args.append(str(int(max_selected_frames)))
    managed = await spawn_managed_subprocess_async(
        *worker_args,
        cwd=Path(__file__).resolve().parents[2],
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        host_job_attacher=attach_process_to_host_job,
    )
    process = managed.process
    try:
        output, _ = await asyncio.wait_for(process.communicate(content), DECODE_TIMEOUT)
        if len(output) > MAX_TURN_BYTES + 8192:
            raise _limit_error("video frames exceed their bounded retention budget", subcode="budget_limit")
        header, _, pixels = output.partition(b"\n")
        data = json.loads(header)
        if process.returncode:
            code = data.get("error")
            err = TaskError(code if code in DECODE_ERRORS else "host_video_invalid", "video could not be prepared completely")
            subcode = data.get("subcode")
            if isinstance(subcode, str) and subcode in {"duration_limit", "resolution_limit", "budget_limit", "size_limit", "table_limit"}:
                err.subcode = subcode
            raise err
        descriptor = VideoDescriptor.restore({**data, "position": position})
        frames, offset = [], 0
        for frame in descriptor.frames:
            end = offset + frame.image.byte_count
            frames.append(CapturedImage(frame.image, pixels[offset:end]))
            offset = end
        if offset != len(pixels):
            raise TaskError("video_content_changed", "video decoder returned undeclared frame bytes")
        return CapturedVideo(descriptor, content, tuple(frames))
    except asyncio.TimeoutError:
        raise TaskError("host_video_decode_timeout", "video decoding exceeded its bounded preparation time") from None
    finally:
        if process.returncode is None:
            await managed.terminate_tree(wait_timeout=3.0)
        else:
            await managed.finalize(wait_zero_timeout=1.5)


async def load_native_video(locator, *, max_selected_frames=None):
    return await decode_video(
        await fetch_native_video_bytes(locator),
        locator.position,
        max_selected_frames=max_selected_frames,
    )


def _b64decode_strict(encoded: str) -> bytes:
    return base64.b64decode(encoded, validate=True)


async def fetch_native_video_bytes(locator, *, maximum_bytes=MAX_VIDEO_BYTES):
    """Fetch a frozen host component once; native models need no frame decoder."""
    if type(locator) is not NativeVideoLocator:
        raise TaskError("host_video_location_invalid", "video needs its frozen original component")
    limit = max(1, int(maximum_bytes))
    try:
        value = locator.locator
        if value.startswith("base64://"):
            encoded = value[9:]
            if len(encoded) > (limit + 2) // 3 * 4:
                raise _limit_error("video exceeds its intake byte budget", subcode="size_limit")
            content = await asyncio.to_thread(_b64decode_strict, encoded)
        else:
            content = await fetch_attachment(value, maximum_bytes=limit)
        if not 0 < len(content) <= limit:
            raise _limit_error("video exceeds its intake byte budget", subcode="size_limit")
        return content
    except TaskError as error:
        if error.code.startswith("host_image_"):
            raise TaskError(error.code.replace("host_image_", "host_video_", 1), "original video attachment is unavailable") from None
        raise
    except Exception:
        raise TaskError("host_video_fetch_failed", "original video could not be prepared") from None


async def fetch_placeholder_ref_video_bytes(url, *, maximum_bytes=50 * 1024 * 1024):
    """Download a remote video ``ref`` through the host SSRF-safe attachment fetcher."""
    if not isinstance(url, str) or not url.strip():
        raise TaskError("host_video_location_invalid", "video ref must be a public HTTP(S) URL")
    limit = max(1024, int(maximum_bytes))
    try:
        content = await fetch_attachment(url.strip(), maximum_bytes=limit)
        if not 0 < len(content) <= limit:
            raise _limit_error("video exceeds its download byte budget", subcode="size_limit")
        return content
    except TaskError as error:
        if error.code.startswith("host_image_"):
            raise TaskError(error.code.replace("host_image_", "host_video_", 1), "video attachment could not be downloaded") from None
        raise
    except Exception:
        raise TaskError("host_video_fetch_failed", "video attachment could not be downloaded") from None


async def load_host_resolved_video(value, position):
    return await decode_video(await read_host_resolved_video_bytes(value), position)


async def read_host_resolved_video_bytes(value, *, maximum_bytes=MAX_VIDEO_BYTES):
    """Read only a video path that AstrBot resolved into its event temp directory."""
    from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

    limit = max(1, int(maximum_bytes))
    try:
        root = Path(get_astrbot_temp_path()).resolve(strict=True)
        path = Path(value).resolve(strict=True)
        path.relative_to(root)
        if not path.is_file():
            raise ValueError("not a regular file")
    except (OSError, TypeError, ValueError):
        raise TaskError("host_video_location_invalid", "video is not a resolved host attachment") from None

    def read():
        with path.open("rb") as stream:
            return stream.read(limit + 1)

    content = await asyncio.to_thread(read)
    if not 0 < len(content) <= limit:
        raise _limit_error("video exceeds its intake byte budget", subcode="size_limit")
    return content
