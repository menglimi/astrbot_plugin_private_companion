"""Read only the authorized role's local avatar for public identity surfaces."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import sqlite3

from PIL import Image, ImageOps, UnidentifiedImageError

from companion_v2.conversation.media.models import open_bounded_image
from companion_v2.role_profile.configuration import (
    MAX_AVATAR_BYTES,
    RoleProfileConfigurationOwner,
    configuration_fields,
    target_for,
)
from companion_v2.storage.runtime import StorageOpenError

MAX_PUBLIC_AVATAR_BYTES = max(MAX_AVATAR_BYTES, 1024 * 1024)
MAX_PUBLIC_AVATAR_PIXELS = 4096 * 4096
_ALLOWED_DATA_URL_MIMES: dict[str, tuple[str, str]] = {
    "image/jpeg": ("image/jpeg", "JPEG"),
    "image/jpg": ("image/jpeg", "JPEG"),
    "image/png": ("image/png", "PNG"),
    "image/webp": ("image/webp", "WEBP"),
}
_FORBIDDEN_SNIFF_TOKENS = (
    b"<svg",
    b"<!doctype",
    b"<html",
    b"<script",
    b"javascript:",
)
_FIELD = next(field for field in configuration_fields() if field.field_id == "role.profile.avatar_data_url")


def detect_raster_mime(raw: bytes) -> tuple[str, str] | None:
    """Return ``(canonical_mime, pillow_format)`` for real JPEG, PNG, or WEBP bytes."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 12:
        return None
    head = bytes(raw[:512]).lstrip().lower()
    if head.startswith((b"<", b"<?xml")) or any(token in head for token in _FORBIDDEN_SNIFF_TOKENS):
        return None
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "JPEG"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "PNG"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", "WEBP"
    return None


def decode_raster_avatar_data_url(
    value: object,
    *,
    max_bytes: int = MAX_PUBLIC_AVATAR_BYTES,
    max_dimension: int = 384,
) -> tuple[bytes, str] | None:
    """Safely validate, decode, and sanitize a JPEG/PNG/WEBP avatar data URL.

    Explicitly rejects SVG, XML/HTML, MIME-spoofed payloads, decompression bombs,
    and oversized inputs.
    """
    if type(value) is not str or not value.startswith("data:"):
        return None
    header, separator, encoded = value.partition(",")
    if not separator or not header.lower().endswith(";base64"):
        return None
    declared_raw = header[5:-7].strip().lower()
    mime_spec = _ALLOWED_DATA_URL_MIMES.get(declared_raw)
    if mime_spec is None:
        return None
    canonical_mime, pillow_format = mime_spec
    max_b64_chars = ((max_bytes + 2) // 3) * 4
    if not encoded or len(encoded) > max_b64_chars:
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not raw or len(raw) > max_bytes:
        return None
    detected = detect_raster_mime(raw)
    if detected is None or detected[0] != canonical_mime:
        return None
    try:
        with open_bounded_image(
            raw,
            image_module=Image,
            formats=(pillow_format,),
            max_pixels=MAX_PUBLIC_AVATAR_PIXELS,
        ) as image:
            width, height = image.size
            if pillow_format == "JPEG":
                image.draft("RGB", (max_dimension, max_dimension))
            image.load()
            clean = ImageOps.exif_transpose(image)
            clean.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
            if pillow_format == "JPEG":
                clean = clean.convert("RGB")
                clean.info.clear()
                output = io.BytesIO()
                clean.save(output, format="JPEG", quality=90)
            elif pillow_format == "PNG":
                clean = clean.convert("RGBA") if clean.mode in ("RGBA", "LA", "PA", "P") else clean.convert("RGB")
                clean.info.clear()
                output = io.BytesIO()
                clean.save(output, format="PNG", optimize=True)
            else:
                clean = clean.convert("RGBA") if clean.mode in ("RGBA", "LA", "PA", "P") else clean.convert("RGB")
                clean.info.clear()
                output = io.BytesIO()
                clean.save(output, format="WEBP", quality=90)
            result = output.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return None
    if not result or len(result) > max_bytes:
        return None
    return result, canonical_mime


def _thumbnail(value: str) -> bytes:
    decoded = decode_raster_avatar_data_url(value, max_bytes=MAX_PUBLIC_AVATAR_BYTES, max_dimension=384)
    return decoded[0] if decoded is not None else b""


def public_avatar(runtime, context) -> dict[str, str | bool]:
    """Missing or unreadable data must never clear an extension's last good copy."""
    try:
        owner = RoleProfileConfigurationOwner(runtime)
        snapshot = owner.read_local(target_for(context), (_FIELD,))
        avatar = snapshot.fields[_FIELD.field_id]
        if not avatar.explicit:
            return {}
        if avatar.value == "":
            return {"avatar_removed": True}
        decoded = decode_raster_avatar_data_url(avatar.value, max_bytes=MAX_PUBLIC_AVATAR_BYTES, max_dimension=384)
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError, sqlite3.Error, StorageOpenError):
        return {}
    if decoded is None:
        return {}
    image, mime = decoded
    if not image or len(image) > 1024 * 1024:
        return {}
    return {
        "avatar_data_url": f"data:{mime};base64," + base64.b64encode(image).decode("ascii"),
        "avatar_version": hashlib.sha256(image).hexdigest(),
    }
