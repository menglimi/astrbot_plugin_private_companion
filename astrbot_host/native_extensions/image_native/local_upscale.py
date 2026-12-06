"""Optional, bounded local enlargement before immutable artifact publication.

Lanczos is ordinary resampling. ncnn requires an administrator-installed
Real-ESRGAN-ncnn-vulkan executable and models; nothing is downloaded here.
"""
from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path
import subprocess
import tempfile

from PIL import Image

from companion_v2.conversation.media.models import (
    MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, MAX_TURN_BYTES, MAX_TURN_IMAGES,
)
from ...subprocess_kit import SafeTemporaryDirectory, spawn_managed_subprocess_async
from .types import MAX_ARTIFACT_BYTES, NativeImageError, inspect_image

logger = logging.getLogger(__name__)
MODELS = ("realesrgan-x4plus", "realesrgan-x4plus-anime")
NCNN_SCALE = 4
MAX_NCNN_INTERMEDIATE_PIXELS = 64_000_000
DEFAULTS = {"mode": "off", "target_long_edge": 2048, "timeout_seconds": 60,
            "executable": "", "models_dir": "", "model": MODELS[0]}


def configuration(value=None) -> dict:
    """Strict global contract, shared by execution and configuration saves."""
    if value is None:
        value = {}
    if not isinstance(value, dict) or value.keys() - DEFAULTS.keys():
        raise NativeImageError("invalid_configuration")
    result = {**DEFAULTS, **value}
    if (type(result["mode"]) is not str or result["mode"] not in {"off", "lanczos", "ncnn"}
            or type(result["target_long_edge"]) is not int or not 1 <= result["target_long_edge"] <= 4096
            or type(result["timeout_seconds"]) is not int or not 1 <= result["timeout_seconds"] <= 300
            or type(result["model"]) is not str or result["model"] not in MODELS):
        raise NativeImageError("invalid_configuration")
    for key in ("executable", "models_dir"):
        text = result[key]
        if (type(text) is not str or len(text) > 2048 or any(ord(char) < 32 for char in text)
                or (text and not Path(text).is_absolute())):
            raise NativeImageError("invalid_configuration")
    if result["mode"] == "ncnn" and (not result["executable"] or not result["models_dir"]):
        raise NativeImageError("invalid_configuration")
    return result


def _encode_within_budget(image: Image.Image, *, has_alpha: bool, max_bytes: int) -> bytes:
    """Encode resized image as PNG, gracefully falling back to WebP/JPEG if > max_bytes."""
    output = io.BytesIO()
    image.save(output, format="PNG")
    data = output.getvalue()
    if len(data) <= max_bytes:
        return data
    opt = io.BytesIO()
    image.save(opt, format="PNG", optimize=True)
    opt_data = opt.getvalue()
    if len(opt_data) <= max_bytes:
        return opt_data
    try:
        webp = io.BytesIO()
        image.save(webp, format="WEBP", quality=92, method=4)
        webp_data = webp.getvalue()
        if len(webp_data) <= max_bytes:
            return webp_data
    except Exception:
        pass
    if not has_alpha:
        try:
            jpg = io.BytesIO()
            image.convert("RGB").save(jpg, format="JPEG", quality=94, optimize=True)
            jpg_data = jpg.getvalue()
            if len(jpg_data) <= max_bytes:
                return jpg_data
        except Exception:
            pass
    return opt_data if len(opt_data) < len(data) else data


def _resize(raw: bytes, size: tuple[int, int]) -> bytes:
    with Image.open(io.BytesIO(raw)) as image:
        image.load()
        has_alpha = "A" in image.getbands() or "transparency" in image.info
        resize_mode = "RGBA" if has_alpha else "RGB"
        if image.mode != resize_mode:
            image = image.convert(resize_mode)
        image = image.resize(size, Image.Resampling.LANCZOS)
        return _encode_within_budget(image, has_alpha=has_alpha, max_bytes=MAX_IMAGE_BYTES)


def _ncnn_resources(config):
    executable, models = Path(config["executable"]), Path(config["models_dir"])
    return (executable.is_file() and models.is_dir()
            and all((models / (config["model"] + suffix)).is_file() for suffix in (".param", ".bin")))


def _read_ncnn_output(path):
    if not path.is_file():
        return None, "output_invalid"
    with path.open("rb") as stream:
        candidate = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(candidate) > MAX_ARTIFACT_BYTES:
        return None, "output_budget"
    return candidate, "applied"


async def _run_ncnn(raw, size, config):
    if not await asyncio.to_thread(_ncnn_resources, config):
        return None, "resources_missing"
    with SafeTemporaryDirectory(prefix="image-upscale-") as temporary:
        source, target = Path(temporary) / "input.png", Path(temporary) / "output.png"
        await asyncio.to_thread(source.write_bytes, raw)
        # Fixed argv only; no shell, user arguments, GPU override or model download.
        managed = await spawn_managed_subprocess_async(
            config["executable"], "-i", str(source), "-o", str(target),
            "-m", config["models_dir"], "-n", config["model"], "-s", str(NCNN_SCALE),
            "-t", "128", "-j", "1:1:1", "-f", "png",
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        process = managed.process
        try:
            await asyncio.wait_for(process.wait(), config["timeout_seconds"])
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            await managed.terminate_tree(wait_timeout=3.0)
            if isinstance(exc, asyncio.CancelledError):
                raise
            return None, "timeout"
        else:
            await managed.finalize(wait_zero_timeout=1.5)
        if process.returncode != 0:
            return None, "process_failed"
        # The x4 PNG is an intermediate artifact. Apply the message byte budget
        # after resizing it to the requested dimensions.
        candidate, status = await asyncio.to_thread(_read_ncnn_output, target)
        if candidate is None:
            return None, status
        info = await asyncio.to_thread(inspect_image, candidate, max_pixels=MAX_NCNN_INTERMEDIATE_PIXELS)
        if info["frame_count"] != 1:
            return None, "output_budget"
        if info["width"] < size[0] or info["height"] < size[1]:
            return None, "output_invalid"
        # x4 models have a fixed native scale; fit the requested long edge.
        if (info["width"], info["height"]) != size:
            candidate = await asyncio.to_thread(_resize, candidate, size)
        return candidate, "applied"


def _summary(info):
    return {key: info[key] for key in ("sha256", "width", "height", "size_bytes")}


async def postprocess(images: tuple[bytes, ...], operation: str, value=None):
    """Return originals on any optional processing failure; cancellation propagates."""
    config = configuration(value)
    infos = await asyncio.to_thread(lambda: [inspect_image(raw) for raw in images])
    outputs, records = list(images), []
    total = sum(map(len, images))
    for index, (raw, info) in enumerate(zip(images, infos)):
        record = {"mode": config["mode"], "status": "off", "input": _summary(info),
                  "output": _summary(info)}
        records.append(record)
        if operation != "generate":
            record["status"] = "operation_skipped"
            continue
        if config["mode"] == "off":
            continue
        if info["frame_count"] != 1:
            record["status"] = "animation_skipped"
            continue
        width, height = info["width"], info["height"]
        edge = config["target_long_edge"]
        if max(width, height) >= edge:
            record["status"] = "already_large"
            continue
        size = (max(1, round(width * edge / max(width, height))),
                max(1, round(height * edge / max(width, height))))
        if (len(images) > MAX_TURN_IMAGES or total > MAX_TURN_BYTES
                or size[0] * size[1] > MAX_IMAGE_PIXELS
                or (config["mode"] == "ncnn" and width * height * NCNN_SCALE ** 2 > MAX_NCNN_INTERMEDIATE_PIXELS)):
            record["status"] = "output_budget"
            continue
        try:
            if config["mode"] == "lanczos":
                candidate = await asyncio.to_thread(_resize, raw, size)
                status = "applied"
            else:
                candidate, status = await _run_ncnn(raw, size, config)
            record["status"] = status
            if candidate is None:
                continue
            candidate_info = await asyncio.to_thread(inspect_image, candidate)
            if (len(candidate) > MAX_IMAGE_BYTES or total - len(raw) + len(candidate) > MAX_TURN_BYTES
                    or candidate_info["width"] * candidate_info["height"] > MAX_IMAGE_PIXELS
                    or candidate_info["frame_count"] != 1
                    or (candidate_info["width"], candidate_info["height"]) != size):
                record["status"] = "output_budget"
                continue
            outputs[index] = candidate
            total += len(candidate) - len(raw)
            record["output"] = _summary(candidate_info)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Do not expose paths, subprocess output, image contents or exception text.
            record["status"] = "processing_failed"
    failures = {item["status"] for item in records if item["status"] in {
        "output_budget", "output_invalid", "resources_missing", "process_failed", "timeout", "processing_failed",
    }}
    if failures:
        logger.warning("[CompanionV2] 本地放大保留原图 mode=%s reasons=%s",
                       config["mode"], ",".join(sorted(failures)))
    return tuple(outputs), {"version": 1, "images": records}
