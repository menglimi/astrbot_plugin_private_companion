"""Read image manifests and validate static originals from generated image receipts."""

from hashlib import sha256
from io import BytesIO

from PIL import Image

from companion_v2.execution.models import TaskError

from .animation import AnimationDescriptor, FrameDescriptor
from .models import (
    MAX_IMAGE_BYTES,
    MAX_SOURCE_IMAGE_PIXELS,
    MIME_TYPES,
    ImageDescriptor,
    open_bounded_image,
    validate_image_decode_bounds,
)


# Native original limits, before fitting into a particular delivery channel.
MAX_ORIGINAL_BYTES = 50 * 1024 * 1024
MAX_ORIGINAL_PIXELS = MAX_SOURCE_IMAGE_PIXELS


def image_descriptor(data):
    if "frames" not in data:
        return ImageDescriptor(**data)
    frames = tuple(FrameDescriptor(**{**frame, "image": ImageDescriptor(**frame["image"])}) for frame in data["frames"])
    return AnimationDescriptor(**{**data, "frames": frames})


def check_static_frame(image):
    """Reject non-static originals and oversized canvases before pixel decoding."""
    if (Image.MIME.get(image.format) not in MIME_TYPES
            or getattr(image, "is_animated", False) or getattr(image, "n_frames", 1) != 1):
        raise ValueError("expected a bounded single-frame image")
    try:
        validate_image_decode_bounds(image, max_pixels=MAX_ORIGINAL_PIXELS)
    except ValueError as error:
        raise ValueError("expected a bounded single-frame image") from error


def verify_static_original(metadata, raw, operation_id, *, max_bytes=MAX_ORIGINAL_BYTES, decode=False):
    """Check the actual image, even if a reader reports a single-frame receipt."""
    try:
        if (not isinstance(metadata, dict) or not operation_id or metadata.get("operation_id") != operation_id
                or type(raw) is not bytes or not 0 < len(raw) <= max_bytes
                or any(type(metadata.get(key)) is not int for key in ("width", "height", "frame_count"))
                or metadata["frame_count"] != 1
                or type(metadata.get("size_bytes", len(raw))) is not int
                or metadata.get("size_bytes", len(raw)) != len(raw)
                or metadata.get("sha256") != sha256(raw).hexdigest()):
            raise ValueError("invalid receipt")
        with open_bounded_image(raw, image_module=Image, max_pixels=MAX_ORIGINAL_PIXELS) as image:
            check_static_frame(image)
            if (image.size != (metadata["width"], metadata["height"])
                    or Image.MIME[image.format] != metadata.get("media_type")):
                raise ValueError("image metadata mismatch")
            image.verify()
        if decode:
            with open_bounded_image(raw, image_module=Image, max_pixels=MAX_ORIGINAL_PIXELS) as image:
                image.load()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise TaskError("image_content_changed", "image does not match its static receipt") from error


def fit_outfit_image_budget(original: dict) -> tuple[bytes, str, int, int, str]:
    """Ensure outfit photo bytes fit within ``MAX_IMAGE_BYTES`` (5 MiB) for proactive sharing."""
    content = original["content"]
    mime_type = original["mime_type"]
    width = original["width"]
    height = original["height"]
    content_hash = original["content_hash"]
    if len(content) <= MAX_IMAGE_BYTES:
        return content, mime_type, width, height, content_hash
    with open_bounded_image(content, image_module=Image, max_pixels=MAX_ORIGINAL_PIXELS) as img:
        check_static_frame(img)
        img.load()
        has_alpha = "A" in img.getbands() or "transparency" in img.info
        candidates: list[tuple[bytes, str]] = []
        for quality in (92, 85, 78):
            try:
                buf = BytesIO()
                img.convert("RGBA" if has_alpha else "RGB").save(buf, format="WEBP", quality=quality, method=4)
                data = buf.getvalue()
                if len(data) <= MAX_IMAGE_BYTES:
                    candidates.append((data, "image/webp"))
                    break
            except Exception:
                break
        if not candidates:
            rgb = img.convert("RGB")
            for quality in (92, 85, 78, 70):
                buf = BytesIO()
                rgb.save(buf, format="JPEG", quality=quality, optimize=True)
                data = buf.getvalue()
                if len(data) <= MAX_IMAGE_BYTES:
                    candidates.append((data, "image/jpeg"))
                    break
        if not candidates:
            # Last resort: downscale cleanly while preserving aspect ratio.
            scaled = img.convert("RGB")
            for max_edge in (2048, 1600, 1280):
                copy_img = scaled.copy()
                copy_img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                buf = BytesIO()
                copy_img.save(buf, format="JPEG", quality=85, optimize=True)
                data = buf.getvalue()
                if len(data) <= MAX_IMAGE_BYTES:
                    return (
                        data,
                        "image/jpeg",
                        copy_img.width,
                        copy_img.height,
                        sha256(data).hexdigest(),
                    )
            raise TaskError("contact_outfit_oversized", "outfit image exceeds proactive share byte limit")
        encoded, encoded_mime = candidates[0]
        return encoded, encoded_mime, img.width, img.height, sha256(encoded).hexdigest()
