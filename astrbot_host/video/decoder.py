"""Decode one verified local MP4 and retain only declared sample PNGs."""

import hashlib
import io
import math
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor
from companion_v2.conversation.media.video.models import (
    CapturedVideo,
    VideoDescriptor,
    VideoFrameDescriptor,
    MAX_DECODE_PIXELS,
    MAX_FRAME_SIDE,
    MAX_TURN_VIDEO_MS,
    MAX_VIDEO_BYTES,
    selected_indices,
)
from companion_v2.runtime.windows_job_object import attach_process_to_host_job
from ..subprocess_kit import SafeTemporaryDirectory, resolve_media_binary, run_managed_subprocess_sync
from .container import inspect_container, invalid


MAX_FALLBACK_VIDEO_BYTES = 18 * 1024 * 1024
DEFAULT_FALLBACK_TOTAL_TIMEOUT_S = 16.0
_FALLBACK_STEP_TIMEOUT_S = 8.0
_FALLBACK_POLL_INTERVAL_S = 0.1


@dataclass(frozen=True)
class FallbackFrameDescriptor:
    index: int
    start_ms: int | None
    image: ImageDescriptor


@dataclass(frozen=True)
class FallbackVideoDescriptor:
    position: int
    mime_type: str
    byte_count: int
    content_hash: str
    width: int
    height: int
    frame_count: int
    duration_ms: int
    declared_audio_tracks: int
    frames: tuple[FallbackFrameDescriptor, ...]
    timing: str
    decoder: str


@dataclass(frozen=True)
class FallbackSampledVideo:
    descriptor: FallbackVideoDescriptor
    content: bytes
    frames: tuple[CapturedImage, ...]


def _decoded_dimensions_compatible(decoded_size: tuple[int, int], movie) -> bool:
    """Validate decoded frame size against container dimensions with SAR/DAR & 2px tolerance."""
    dw, dh = int(decoded_size[0]), int(decoded_size[1])
    mw, mh = int(movie.width), int(movie.height)
    if dw <= 0 or dh <= 0 or dw > 4096 or dh > 4096:
        return False
    if dw * dh * movie.frame_count > MAX_DECODE_PIXELS:
        return False
    for cw, ch in ((mw, mh), (mh, mw)):
        if abs(dw - cw) <= 2 and abs(dh - ch) <= 2:
            return True
        if abs(dh - ch) <= 2 and 0.25 <= (dw / max(1, cw)) <= 4.0:
            return True
        if abs(dw - cw) <= 2 and 0.25 <= (dh / max(1, ch)) <= 4.0:
            return True
    return False


def relative_times(values, duration):
    if (not values or any(not math.isfinite(v) or v < 0 for v in values)
            or any(left > right for left, right in zip(values, values[1:]))
            or len(values) > 1 and values[-1] == values[0]):
        return None
    result = [round(v - values[0]) for v in values]
    return result if result[-1] <= duration else None


def _ffmpeg_binary():
    return resolve_media_binary("ffmpeg")


def _decode_with_ffmpeg(movie, selected, directory):
    binary = _ffmpeg_binary()
    if binary is None:
        invalid("host_video_decoder_unavailable")
    output = Path(directory) / "sample_%02d.png"
    expression = "+".join(f"eq(n\\,{index})" for index in selected)
    cmd_base = [
        binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "2",
        "-i", str(Path(directory) / "original.mp4"), "-vf", "select=" + expression,
    ]
    try:
        result = run_managed_subprocess_sync(
            [*cmd_base, "-fps_mode", "passthrough", "-frames:v", str(len(selected)), str(output)],
            timeout=8,
            host_job_attacher=attach_process_to_host_job,
        )
        if result.returncode and b"fps_mode" in (result.stderr or b""):
            result = run_managed_subprocess_sync(
                [*cmd_base, "-vsync", "0", "-frames:v", str(len(selected)), str(output)],
                timeout=8,
                host_job_attacher=attach_process_to_host_job,
            )
    except (OSError, subprocess.TimeoutExpired):
        invalid("host_video_decoder_unavailable")
    if result.returncode:
        invalid("host_video_format_unsupported")
    frames = []
    decoded_size = None
    for position in range(len(selected)):
        path = Path(directory) / f"sample_{position + 1:02d}.png"
        if not path.is_file():
            invalid("host_video_incomplete")
        try:
            with Image.open(path) as decoded:
                decoded.load()
                if (not _decoded_dimensions_compatible(decoded.size, movie)
                        or (decoded_size is not None and decoded_size != decoded.size)):
                    invalid("host_video_format_unsupported")
                decoded_size = decoded.size
                frame = decoded.convert("RGB")
                frame.thumbnail((MAX_FRAME_SIDE, MAX_FRAME_SIDE), Image.Resampling.LANCZOS)
                encoded = io.BytesIO()
                frame.save(encoded, format="PNG", compress_level=6)
                data = encoded.getvalue()
                image = ImageDescriptor(position, "image/png", frame.width, frame.height,
                                        len(data), hashlib.sha256(data).hexdigest())
                frames.append(CapturedImage(image, data))
        except OSError:
            invalid("host_video_invalid")
    return tuple(frames), decoded_size or (movie.width, movie.height)


def inspect_video(content, position, *, scratch=None, max_selected_frames=None):
    if type(content) is not bytes or not 0 < len(content) <= MAX_VIDEO_BYTES:
        invalid("host_video_limit")
    movie = inspect_container(content)
    try:
        import cv2
    except (ImportError, OSError):
        cv2 = None
    selected = (
        selected_indices(movie.frame_count)
        if max_selected_frames is None
        else selected_indices(movie.frame_count, max_frames=max_selected_frames)
    )
    frames, times, decoded_size = [], [], None
    # Only our bounded bytes get a generated local path. Network component
    # paths, covers and external MP4 data references never reach OpenCV.
    with (SafeTemporaryDirectory(prefix="v2-video-decode-") if scratch is None else nullcontext(scratch)) as directory:
        path = Path(directory) / "original.mp4"
        path.write_bytes(content)
        if cv2 is None:
            frames, ff_size = _decode_with_ffmpeg(movie, selected, directory)
            descriptors = tuple(VideoFrameDescriptor(index, None, frame.descriptor)
                                for index, frame in zip(selected, frames))
            descriptor = VideoDescriptor(position, "video/mp4", len(content), hashlib.sha256(content).hexdigest(),
                ff_size[0], ff_size[1], movie.frame_count, movie.duration_ms, movie.audio_tracks, descriptors,
                "unknown", "ffmpeg:external")
            return CapturedVideo(descriptor, content, frames)
        cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
        try:
            if not cap.isOpened():
                invalid("host_video_decoder_unavailable")
            cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
            for index in range(movie.frame_count + 1):
                success, frame = cap.read()
                if not success:
                    if index != movie.frame_count:
                        invalid("host_video_incomplete")
                    break
                if index == movie.frame_count:
                    invalid("host_video_incomplete")
                height, width = frame.shape[:2]
                if (len(frame.shape) != 3 or frame.shape[2] != 3 or frame.dtype.name != "uint8"
                        or not _decoded_dimensions_compatible((width, height), movie)
                        or decoded_size is not None and decoded_size != (width, height)):
                    invalid("host_video_format_unsupported")
                decoded_size = width, height
                times.append(cap.get(cv2.CAP_PROP_POS_MSEC))
                if index in selected:
                    scale = min(1, MAX_FRAME_SIDE / max(width, height))
                    if scale < 1:
                        frame = cv2.resize(frame, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
                    ok, png = cv2.imencode(".png", frame, [cv2.IMWRITE_PNG_COMPRESSION, 6])
                    if not ok:
                        invalid()
                    data = png.tobytes()
                    image = ImageDescriptor(len(frames), "image/png", frame.shape[1], frame.shape[0], len(data), hashlib.sha256(data).hexdigest())
                    frames.append(CapturedImage(image, data))
        finally:
            cap.release()
    starts = relative_times(times, movie.duration_ms)
    descriptors = tuple(VideoFrameDescriptor(index, starts[index] if starts is not None else None, frame.descriptor)
                        for index, frame in zip(selected, frames))
    descriptor = VideoDescriptor(position, "video/mp4", len(content), hashlib.sha256(content).hexdigest(),
        *decoded_size, movie.frame_count, movie.duration_ms, movie.audio_tracks, descriptors,
        "decoder_elapsed_ms" if starts is not None else "unknown", "opencv:" + cv2.__version__)
    return CapturedVideo(descriptor, content, tuple(frames))


def _kill_ffmpeg_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass
    try:
        process.wait(timeout=1.5)
    except Exception:
        pass


@contextmanager
def _safe_temp_dir(prefix: str):
    """TemporaryDirectory wrapper resilient to transient Windows WinError 32 file locks."""
    directory = tempfile.mkdtemp(prefix=prefix)
    try:
        yield directory
    finally:
        for delay in (0.0, 0.05, 0.15):
            if delay:
                time.sleep(delay)
            try:
                shutil.rmtree(directory)
                break
            except FileNotFoundError:
                break
            except PermissionError:
                continue
            except OSError:
                break
        else:
            shutil.rmtree(directory, ignore_errors=True)


def _run_ffmpeg_bounded(
    cmd: list[str],
    *,
    deadline: float,
    cancel_event: threading.Event | None = None,
    step_timeout_s: float = _FALLBACK_STEP_TIMEOUT_S,
) -> int:
    """Run ffmpeg bounded by a shared wall-clock deadline and cooperative cancel event."""
    if cancel_event is not None and cancel_event.is_set():
        invalid("host_video_decoder_unavailable")
    remaining = deadline - time.monotonic()
    if remaining <= 0.05:
        invalid("host_video_decoder_unavailable")
    step_deadline = min(deadline, time.monotonic() + max(0.05, float(step_timeout_s)))
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(cmd, **kwargs)
        attach_process_to_host_job(process)
    except OSError:
        invalid("host_video_decoder_unavailable")
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_ffmpeg_tree(process)
                invalid("host_video_decoder_unavailable")
            left = step_deadline - time.monotonic()
            if left <= 0:
                _kill_ffmpeg_tree(process)
                invalid("host_video_decoder_unavailable")
            try:
                return process.wait(timeout=min(_FALLBACK_POLL_INTERVAL_S, left))
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        _kill_ffmpeg_tree(process)
        raise


def _encode_fallback_png(dst_path: Path, movie, slot: int, ts: float):
    try:
        with Image.open(dst_path) as decoded:
            decoded.load()
            if sorted(decoded.size) != sorted((movie.width, movie.height)):
                invalid("host_video_format_unsupported")
            frame = decoded.convert("RGB")
            frame.thumbnail((MAX_FRAME_SIDE, MAX_FRAME_SIDE), Image.Resampling.LANCZOS)
            encoded = io.BytesIO()
            frame.save(encoded, format="PNG", compress_level=6)
            data = encoded.getvalue()
            image = ImageDescriptor(
                slot,
                "image/png",
                frame.width,
                frame.height,
                len(data),
                hashlib.sha256(data).hexdigest(),
            )
            return CapturedImage(image, data), int(round(ts * 1000))
    except OSError:
        invalid("host_video_invalid")


def _decode_fallback_batch(
    binary: str,
    src_path: Path,
    targets: list[tuple[int, float, Path]],
    *,
    deadline: float,
    cancel_event: threading.Event | None = None,
) -> None:
    """Extract all requested keyframes in a single multi-input ``-ss`` ffmpeg invocation."""
    if not targets:
        return
    cmd = [binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "2"]
    for _slot, ts, _dst_path in targets:
        cmd.extend(["-ss", f"{max(0.0, float(ts)):.3f}", "-i", str(src_path)])
    for input_idx, (_slot, _ts, dst_path) in enumerate(targets):
        if dst_path.exists():
            try:
                dst_path.unlink()
            except OSError:
                pass
        cmd.extend(["-map", f"{input_idx}:v:0", "-frames:v", "1", "-y", str(dst_path)])
    _run_ffmpeg_bounded(cmd, deadline=deadline, cancel_event=cancel_event, step_timeout_s=deadline - time.monotonic())


def _decode_fallback_frame_at_time(
    binary,
    src_path,
    dst_path,
    seek_seconds,
    movie,
    position,
    *,
    deadline: float | None = None,
    cancel_event: threading.Event | None = None,
):
    """Extract one bounded PNG keyframe using fast ffmpeg input seeking (``-ss``)."""
    effective_deadline = (
        deadline if deadline is not None else time.monotonic() + _FALLBACK_STEP_TIMEOUT_S
    )
    attempts = [max(0.0, float(seek_seconds))]
    if attempts[0] > 0.5:
        attempts.append(max(0.0, attempts[0] - 0.5))
    for ts in attempts:
        if dst_path.exists():
            try:
                dst_path.unlink()
            except OSError:
                pass
        returncode = _run_ffmpeg_bounded(
            [
                binary,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-threads",
                "2",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(src_path),
                "-frames:v",
                "1",
                "-y",
                str(dst_path),
            ],
            deadline=effective_deadline,
            cancel_event=cancel_event,
        )
        if returncode == 0 and dst_path.is_file() and dst_path.stat().st_size > 0:
            return _encode_fallback_png(dst_path, movie, position, ts)
    invalid("host_video_incomplete")


def sample_fallback_video_frames(
    content,
    position,
    *,
    max_bytes=MAX_FALLBACK_VIDEO_BYTES,
    max_duration_ms=MAX_TURN_VIDEO_MS,
    total_timeout_s: float = DEFAULT_FALLBACK_TOTAL_TIMEOUT_S,
    cancel_event: threading.Event | None = None,
    scratch=None,
    max_selected_frames: int | None = None,
):
    """Extract up to ``max_selected_frames`` (default ``MAX_SELECTED_FRAMES``) keyframes via bounded ffmpeg ``-ss`` seek.

    Used only as a fallback when native video understanding failed and the MP4
    exceeds the local full-frame OpenCV budget (e.g. 120s..180s, >3600 frames,
    or 12MB..18MB) while remaining within bounded container security, turn
    wall-clock budget, and cooperative cancellation limits.
    """
    if type(content) is not bytes or not 0 < len(content) <= int(max_bytes):
        invalid("host_video_limit")
    budget_s = float(total_timeout_s)
    if budget_s <= 0 or (cancel_event is not None and cancel_event.is_set()):
        invalid("host_video_decoder_unavailable")
    deadline = time.monotonic() + budget_s
    movie = inspect_container(
        content,
        max_duration_ms=max_duration_ms,
        enforce_decode_budget=False,
    )
    binary = _ffmpeg_binary()
    if binary is None:
        invalid("host_video_decoder_unavailable")
    selected = (
        selected_indices(movie.frame_count)
        if max_selected_frames is None
        else selected_indices(movie.frame_count, max_frames=max_selected_frames)
    )
    duration_s = max(0.0, movie.duration_ms / 1000.0)
    max_seek_s = max(0.0, duration_s - 0.1) if duration_s > 0.2 else 0.0
    frames = []
    descriptors = []
    with (_safe_temp_dir(prefix="v2-video-seek-") if scratch is None else nullcontext(scratch)) as directory:
        src_path = Path(directory) / "original.mp4"
        src_path.write_bytes(content)
        denom = max(1, movie.frame_count - 1)
        targets: list[tuple[int, float, Path]] = []
        for slot, frame_index in enumerate(selected):
            ratio = frame_index / denom if movie.frame_count > 1 else 0.0
            target_s = ratio * max_seek_s
            dst_path = Path(directory) / f"seek_{slot + 1:02d}.png"
            targets.append((slot, target_s, dst_path))

        # Primary pass: extract all timestamps in one multi-input keyframe-seek ffmpeg call.
        _decode_fallback_batch(
            binary, src_path, targets, deadline=deadline, cancel_event=cancel_event,
        )

        for (slot, target_s, dst_path), frame_index in zip(targets, selected):
            if cancel_event is not None and cancel_event.is_set():
                invalid("host_video_decoder_unavailable")
            if dst_path.is_file() and dst_path.stat().st_size > 0:
                captured, start_ms = _encode_fallback_png(dst_path, movie, slot, target_s)
            else:
                retry_s = max(0.0, target_s - 0.5) if target_s > 0.5 else 0.0
                captured, start_ms = _decode_fallback_frame_at_time(
                    binary,
                    src_path,
                    dst_path,
                    retry_s,
                    movie,
                    slot,
                    deadline=deadline,
                    cancel_event=cancel_event,
                )
            frames.append(captured)
            descriptors.append(FallbackFrameDescriptor(frame_index, start_ms, captured.descriptor))
    descriptor = FallbackVideoDescriptor(
        position=position,
        mime_type="video/mp4",
        byte_count=len(content),
        content_hash=hashlib.sha256(content).hexdigest(),
        width=movie.width,
        height=movie.height,
        frame_count=movie.frame_count,
        duration_ms=movie.duration_ms,
        declared_audio_tracks=movie.audio_tracks,
        frames=tuple(descriptors),
        timing="unknown",
        decoder="ffmpeg:seek",
    )
    return FallbackSampledVideo(descriptor, content, tuple(frames))
