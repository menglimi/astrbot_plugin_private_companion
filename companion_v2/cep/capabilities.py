"""Pure-domain capability contracts for CEP v2.5 unified capabilities.

This module intentionally has ZERO ``astrbot`` and ZERO ``astrbot_host`` imports.
All contracts are pure Python stdlib, JSON-serializable, explicitly versioned,
plugin-agnostic, and forward-compatible (unknown optional metadata fields are
safely ignored so future CEP v2.6 / v3.0 extensions never fail on CEP v2.5 hosts).

Unified capabilities defined here:
- ``decision.infer``: Shared Laya / JEV / GD2 decision inference broker.
- ``media.vision.read``: Shared vision caption lookup & publication cache.
- ``media.image.generate``: Unified role-consistent image generation & routing.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import json
import math
import numbers
import re
import struct
from threading import RLock
from typing import Any


CEP_CAPABILITIES_PROTOCOL_VERSION = "2.5"
DECISION_INFER_SCHEMA_VERSION = "cep.decision_infer.v2.5"
VISION_CAPTION_SCHEMA_VERSION = "cep.vision_caption.v2.5"
ROLE_IMAGE_GENERATE_SCHEMA_VERSION = "cep.role_image.v2.5"

EXTENSION_CAPABILITY_DECISION_INFER = "decision.infer"
EXTENSION_CAPABILITY_MEDIA_VISION_READ = "media.vision.read"
EXTENSION_CAPABILITY_MEDIA_VISION_WRITE = "media.vision.write"
# Backward-compatible alias for canonical CEP v2 "image.generate" capability.
EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE = "media.image.generate"

CEP_V25_UNIFIED_CAPABILITIES: frozenset[str] = frozenset({
    EXTENSION_CAPABILITY_DECISION_INFER,
    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
    "image.generate",
})

# Generous defaults & bounds (respecting slow/thinking decision models and rich scenes).
DEFAULT_DECISION_INFER_TIMEOUT_SECONDS: float = 30.0
MIN_DECISION_INFER_TIMEOUT_SECONDS: float = 1.0
MAX_DECISION_INFER_TIMEOUT_SECONDS: float = 180.0
MAX_DECISION_PROMPT_CHARS: int = 120_000
MAX_DECISION_SYSTEM_PROMPT_CHARS: int = 32_000
MAX_DECISION_IMAGES: int = 8
MAX_DECISION_IMAGE_BYTES: int = 6 * 1024 * 1024
MAX_DECISION_TOTAL_IMAGE_BYTES: int = 16 * 1024 * 1024
MAX_DECISION_IMAGE_PIXELS: int = 16_000_000
_MAX_DECISION_IMAGE_B64_CHARS: int = ((MAX_DECISION_IMAGE_BYTES + 2) // 3) * 4 + 256
ALLOWED_DECISION_IMAGE_MIMES: frozenset[str] = frozenset({
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/gif",
})
MAX_DECISION_PURPOSE_CHARS: int = 96
MAX_DECISION_HEAD_ID_CHARS: int = 96
MAX_DECISION_JSON_SCHEMA_BYTES: int = 32 * 1024
MAX_DECISION_JSON_SCHEMA_PROPERTIES: int = 64
MAX_DECISION_JSON_SCHEMA_DEPTH: int = 8
ALLOWED_IMAGE_RESOLUTIONS: frozenset[str] = frozenset({"low", "medium", "high"})

MAX_VISION_CAPTION_CHARS: int = 1000
MAX_VISION_TAGS: int = 24
MAX_VISION_TAG_CHARS: int = 48
MAX_VISION_LOCATOR_CHARS: int = 160

MAX_ROLE_IMAGE_PROMPT_CHARS: int = 16_384
MAX_ROLE_IMAGE_NEGATIVE_CHARS: int = 8_192
MAX_ROLE_IMAGE_ROUTE_CHARS: int = 64
MAX_ROLE_IMAGE_CALLER_TAG_CHARS: int = 96
MAX_ROLE_IMAGE_MODEL_CHARS: int = 160
MAX_ROLE_IMAGE_REQUEST_ID_CHARS: int = 128
MAX_ROLE_IMAGE_EXTRA_REFS: int = 8
ALLOWED_ROLE_IMAGE_ASPECT_RATIOS: tuple[str, ...] = (
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "9:16",
    "16:9",
)

# Structured non-fatal error codes returned across capability bridges.
ERROR_UNAUTHORIZED = "unauthorized"
ERROR_INVALID_REQUEST = "invalid_request"
ERROR_LAYA_NOT_CONFIGURED = "laya_not_configured"
ERROR_CIRCUIT_OPEN = "circuit_open"
ERROR_DECISION_TIMEOUT = "decision_timeout"
ERROR_PAYLOAD_TOO_LARGE = "payload_too_large"
ERROR_MULTIMODAL_UNSUPPORTED = "multimodal_unsupported"
ERROR_LAYA_AUTH_FAILED = "laya_auth_failed"
ERROR_DECISION_FAILED = "decision_failed"
ERROR_VISION_CACHE_UNAVAILABLE = "vision_cache_unavailable"
ERROR_IMAGE_PROVIDER_UNAVAILABLE = "image_provider_unavailable"
ERROR_IMAGE_GENERATION_FAILED = "image_generation_failed"

_HEAD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")
_HEX_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX_MD5_RE = re.compile(r"^[0-9a-f]{32}$")
_ROUTE_ALIAS_MAP: dict[str, str] = {
    "auto": "",
    "default": "",
    "novelai": "nai",
    "nai": "nai",
    "comfy": "comfyui",
    "comfy_ui": "comfyui",
    "comfyui": "comfyui",
    "sd-webui": "sd_webui",
    "sdwebui": "sd_webui",
    "sd_webui": "sd_webui",
    "official": "official",
    "online": "official",
}


class CapabilityValidationError(ValueError):
    """Raised when a pure-domain capability request fails contract validation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = str(code or ERROR_INVALID_REQUEST)
        self.message = str(message or code or ERROR_INVALID_REQUEST)


def _has_control_chars(text: str, *, allow_newlines: bool = False) -> bool:
    for ch in text:
        code = ord(ch)
        if code == 0 or code == 127:
            return True
        if code < 32 and not (allow_newlines and ch in ("\n", "\r", "\t")):
            return True
    return False


def _clean_identifier(value: Any, *, field_name: str, max_len: int = 128, required: bool = False) -> str:
    if value is None or value == "":
        if required:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} is required")
        return ""
    if not isinstance(value, str):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must be a string")
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must not be blank")
        return ""
    if len(cleaned) > max_len or _has_control_chars(cleaned, allow_newlines=False):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} is invalid or exceeds {max_len} chars")
    return cleaned


def _clean_text(
    value: Any,
    *,
    field_name: str,
    max_len: int,
    required: bool = False,
) -> str:
    if value is None:
        if required:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} is required")
        return ""
    if not isinstance(value, str):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must be a string")
    if "\x00" in value:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must not contain NUL bytes")
    if len(value) > max_len:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} exceeds {max_len} chars")
    if required and not value.strip():
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must not be blank")
    return value


def _clean_bool(value: Any, *, field_name: str, default: bool) -> bool:
    if value is None:
        return default
    if type(value) is not bool:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must be a boolean")
    return value


def _clean_timeout(value: Any, *, default: float = DEFAULT_DECISION_INFER_TIMEOUT_SECONDS) -> float:
    if value is None:
        return float(default)
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "timeout_seconds must be a finite number")
    num = float(value)
    if not math.isfinite(num) or num < MIN_DECISION_INFER_TIMEOUT_SECONDS or num > MAX_DECISION_INFER_TIMEOUT_SECONDS:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"timeout_seconds must be between {MIN_DECISION_INFER_TIMEOUT_SECONDS} and {MAX_DECISION_INFER_TIMEOUT_SECONDS}",
        )
    return round(num, 3)


def _count_json_schema_properties(node: Any, *, depth: int = 0) -> int:
    if depth > MAX_DECISION_JSON_SCHEMA_DEPTH:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"json_schema nesting depth exceeds limit of {MAX_DECISION_JSON_SCHEMA_DEPTH}",
        )
    if isinstance(node, Mapping):
        total = 0
        props = node.get("properties")
        if isinstance(props, Mapping):
            total += len(props)
            if total > MAX_DECISION_JSON_SCHEMA_PROPERTIES:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"json_schema properties count exceeds limit of {MAX_DECISION_JSON_SCHEMA_PROPERTIES}",
                )
        for v in node.values():
            total += _count_json_schema_properties(v, depth=depth + 1)
            if total > MAX_DECISION_JSON_SCHEMA_PROPERTIES:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"json_schema properties count exceeds limit of {MAX_DECISION_JSON_SCHEMA_PROPERTIES}",
                )
        return total
    if isinstance(node, list):
        total = 0
        for item in node:
            total += _count_json_schema_properties(item, depth=depth + 1)
            if total > MAX_DECISION_JSON_SCHEMA_PROPERTIES:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"json_schema properties count exceeds limit of {MAX_DECISION_JSON_SCHEMA_PROPERTIES}",
                )
        return total
    return 0


def _clean_json_object(value: Any, *, field_name: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must be a JSON object")
    plain = dict(value)
    try:
        serialized = json.dumps(plain, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"{field_name} must be JSON-serializable") from exc
    if len(serialized.encode("utf-8")) > MAX_DECISION_JSON_SCHEMA_BYTES:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"{field_name} exceeds {MAX_DECISION_JSON_SCHEMA_BYTES} bytes limit",
        )
    _count_json_schema_properties(plain)
    return plain


def _clean_tags(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        items = list(raw)
    else:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "tags must be a sequence of strings")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            continue
        tag = " ".join(item.replace("\x00", "").split()).strip()
        if not tag or len(tag) > MAX_VISION_TAG_CHARS:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(tag)
        if len(cleaned) >= MAX_VISION_TAGS:
            break
    return tuple(cleaned)


def normalize_preferred_image_route(value: Any) -> str:
    """Normalize an optional ``preferred_route`` value (``auto`` -> ``""``)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "preferred_route must be a string")
    raw = value.strip()
    if not raw:
        return ""
    if len(raw) > MAX_ROLE_IMAGE_ROUTE_CHARS or _has_control_chars(raw, allow_newlines=False):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "preferred_route is invalid")
    lowered = raw.casefold()
    if lowered in _ROUTE_ALIAS_MAP:
        return _ROUTE_ALIAS_MAP[lowered]
    return raw


def _inspect_raster_image_bytes(raw: bytes) -> tuple[str, int, int] | None:
    """Validate raster image magic bytes and return ``(canonical_mime, width, height)`` using stdlib only."""
    if not raw or len(raw) < 10:
        return None
    # PNG
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24 and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        return ("image/png", int(w), int(h)) if (w > 0 and h > 0) else None
    # GIF
    if raw[:6] in (b"GIF87a", b"GIF89a") and len(raw) >= 10:
        w, h = struct.unpack("<HH", raw[6:10])
        return ("image/gif", int(w), int(h)) if (w > 0 and h > 0) else None
    # WEBP (VP8 / VP8L / VP8X)
    if len(raw) >= 30 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        chunk = raw[12:16]
        if chunk == b"VP8 " and raw[23:26] == b"\x9d\x01\x2a":
            w = struct.unpack("<H", raw[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", raw[28:30])[0] & 0x3FFF
            return ("image/webp", int(w), int(h)) if (w > 0 and h > 0) else None
        if chunk == b"VP8L" and raw[20] == 0x2F:
            bits = struct.unpack("<I", raw[21:25])[0]
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return ("image/webp", int(w), int(h)) if (w > 0 and h > 0) else None
        if chunk == b"VP8X":
            w = int.from_bytes(raw[24:27], "little") + 1
            h = int.from_bytes(raw[27:30], "little") + 1
            return ("image/webp", int(w), int(h)) if (w > 0 and h > 0) else None
        return None
    # JPEG
    if raw[:2] == b"\xff\xd8":
        pos = 2
        total = len(raw)
        while pos < total:
            while pos < total and raw[pos] == 0xFF:
                pos += 1
            if pos >= total:
                break
            marker = raw[pos]
            pos += 1
            if marker in (0xD8, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if marker in (0xD9, 0xDA):
                break
            if pos + 2 > total:
                break
            seg_len = struct.unpack(">H", raw[pos:pos + 2])[0]
            if seg_len < 2 or pos + seg_len > total:
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if seg_len < 7:
                    return None
                h, w = struct.unpack(">HH", raw[pos + 3:pos + 7])
                return ("image/jpeg", int(w), int(h)) if (w > 0 and h > 0) else None
            pos += seg_len
    return None


def _parse_inline_image_data_uri(uri: Any) -> tuple[str, str]:
    if not isinstance(uri, str):
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image payload must be an inline base64 data URI")
    raw = uri.strip()
    lower = raw.lower()
    if not lower.startswith("data:") or ";base64," not in lower:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            "external URLs and non-base64 image URIs are not allowed in decision.infer",
        )
    split_idx = lower.index(";base64,")
    mime = raw[5:split_idx].strip().lower()
    b64_part = raw[split_idx + len(";base64,"):]
    return mime, b64_part


def _validate_decision_image_item(item: Any) -> tuple[Any, int]:
    """Validate and canonicalize a single ``decision.infer`` inline image item."""
    explicit_res: str | None = None
    if isinstance(item, str):
        mime, b64_part = _parse_inline_image_data_uri(item)
    elif isinstance(item, Mapping):
        if item.get("uri") not in (None, "") or item.get("url") not in (None, ""):
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                "remote or local uri/url references are not allowed in decision.infer images",
            )
        raw_type = str(item.get("type") or "").strip().lower()
        if raw_type not in {"", "image", "image_url"}:
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                f"unsupported media block type '{raw_type}' in decision.infer images",
            )
        raw_res = item.get("resolution")
        if raw_res is not None and str(raw_res).strip():
            clean_res = str(raw_res).strip().lower()
            if clean_res not in ALLOWED_IMAGE_RESOLUTIONS:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"image resolution must be one of {sorted(ALLOWED_IMAGE_RESOLUTIONS)}",
                )
            explicit_res = clean_res
        if "data_url" in item and item.get("data_url") not in (None, ""):
            mime, b64_part = _parse_inline_image_data_uri(item.get("data_url"))
        elif "image_url" in item and item.get("image_url") not in (None, ""):
            img_url = item.get("image_url")
            if isinstance(img_url, str):
                mime, b64_part = _parse_inline_image_data_uri(img_url)
            elif isinstance(img_url, Mapping):
                mime, b64_part = _parse_inline_image_data_uri(img_url.get("url"))
            else:
                raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image_url must be an inline base64 data URI")
        elif isinstance(item.get("inline_data"), Mapping):
            inline = item["inline_data"]
            if inline.get("uri") not in (None, "") or inline.get("url") not in (None, ""):
                raise CapabilityValidationError(ERROR_INVALID_REQUEST, "inline_data may not specify uri/url")
            mime = str(inline.get("mime_type") or inline.get("mimeType") or "").strip().lower()
            b64_part = inline.get("data")
            if explicit_res is None and inline.get("resolution") not in (None, ""):
                clean_res = str(inline.get("resolution")).strip().lower()
                if clean_res not in ALLOWED_IMAGE_RESOLUTIONS:
                    raise CapabilityValidationError(
                        ERROR_INVALID_REQUEST,
                        f"image resolution must be one of {sorted(ALLOWED_IMAGE_RESOLUTIONS)}",
                    )
                explicit_res = clean_res
        else:
            mime = str(item.get("mime_type") or item.get("mimeType") or "").strip().lower()
            b64_part = item.get("base64") if item.get("base64") not in (None, "") else item.get("data")
    else:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            "decision.infer images entries must be inline base64 data URIs or image mappings",
        )

    if mime not in ALLOWED_DECISION_IMAGE_MIMES:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"unsupported image mime_type '{mime or '<empty>'}'; only inline raster image/* payloads are allowed",
        )
    if not isinstance(b64_part, str) or not b64_part.strip():
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image base64 payload must be a non-empty string")
    compact_b64 = re.sub(r"\s+", "", b64_part)
    if len(compact_b64) > _MAX_DECISION_IMAGE_B64_CHARS:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"image payload exceeds {MAX_DECISION_IMAGE_BYTES} bytes limit",
        )
    try:
        raw_bytes = base64.b64decode(compact_b64, validate=True)
    except Exception as exc:
        raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image base64 payload is invalid") from exc
    if not raw_bytes or len(raw_bytes) > MAX_DECISION_IMAGE_BYTES:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"image payload exceeds {MAX_DECISION_IMAGE_BYTES} bytes limit",
        )
    inspected = _inspect_raster_image_bytes(raw_bytes)
    if inspected is None:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            "image payload is not a valid PNG/JPEG/WebP/GIF raster image",
        )
    detected_mime, width, height = inspected
    if width <= 0 or height <= 0 or (width * height) > MAX_DECISION_IMAGE_PIXELS:
        raise CapabilityValidationError(
            ERROR_INVALID_REQUEST,
            f"image dimensions {width}x{height} exceed {MAX_DECISION_IMAGE_PIXELS} pixel limit",
        )
    if explicit_res is not None:
        return (
            {
                "type": "image",
                "mime_type": detected_mime,
                "data": compact_b64,
                "resolution": explicit_res,
            },
            len(raw_bytes),
        )
    return (f"data:{detected_mime};base64,{compact_b64}", len(raw_bytes))


# ---------------------------------------------------------------------------
# 1. decision.infer contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DecisionInferRequest:
    """Pure-domain request for unified ``decision.infer`` (Laya/JEV/GD2 broker)."""

    head_id: str
    prompt: str = ""
    system_prompt: str = ""
    json_schema: dict[str, Any] | None = None
    images: tuple[Any, ...] = ()
    timeout_seconds: float = DEFAULT_DECISION_INFER_TIMEOUT_SECONDS
    purpose: str = "extension_decision"
    lane: str = ""
    image_resolution: str | None = None
    schema_version: str = DECISION_INFER_SCHEMA_VERSION

    def validate(self) -> "DecisionInferRequest":
        head = _clean_identifier(self.head_id, field_name="head_id", max_len=MAX_DECISION_HEAD_ID_CHARS, required=True)
        if not _HEAD_ID_RE.match(head):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "head_id contains unsupported characters")
        prompt = _clean_text(self.prompt, field_name="prompt", max_len=MAX_DECISION_PROMPT_CHARS, required=False)
        system_prompt = _clean_text(
            self.system_prompt,
            field_name="system_prompt",
            max_len=MAX_DECISION_SYSTEM_PROMPT_CHARS,
            required=False,
        )
        if not prompt.strip() and not system_prompt.strip():
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "either prompt or system_prompt is required")
        schema = _clean_json_object(self.json_schema, field_name="json_schema")
        raw_images = self.images
        if raw_images is None:
            images: tuple[Any, ...] = ()
        elif isinstance(raw_images, (list, tuple)):
            if len(raw_images) > MAX_DECISION_IMAGES:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"images count exceeds limit of {MAX_DECISION_IMAGES}",
                )
            normalized_images: list[Any] = []
            total_img_bytes = 0
            for item in raw_images:
                norm_item, item_bytes = _validate_decision_image_item(item)
                total_img_bytes += item_bytes
                if total_img_bytes > MAX_DECISION_TOTAL_IMAGE_BYTES:
                    raise CapabilityValidationError(
                        ERROR_INVALID_REQUEST,
                        f"total images payload exceeds {MAX_DECISION_TOTAL_IMAGE_BYTES} bytes limit",
                    )
                normalized_images.append(norm_item)
            images = tuple(normalized_images)
        else:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "images must be a list or tuple")
        timeout = _clean_timeout(self.timeout_seconds)
        purpose = _clean_identifier(
            self.purpose or "extension_decision",
            field_name="purpose",
            max_len=MAX_DECISION_PURPOSE_CHARS,
            required=True,
        )
        lane = _clean_identifier(self.lane, field_name="lane", max_len=64, required=False)
        res = _clean_identifier(self.image_resolution, field_name="image_resolution", max_len=16, required=False).lower()
        if res and res not in ALLOWED_IMAGE_RESOLUTIONS:
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                f"image_resolution must be one of {sorted(ALLOWED_IMAGE_RESOLUTIONS)}",
            )
        version = _clean_identifier(
            self.schema_version or DECISION_INFER_SCHEMA_VERSION,
            field_name="schema_version",
            max_len=64,
            required=False,
        ) or DECISION_INFER_SCHEMA_VERSION
        return DecisionInferRequest(
            head_id=head,
            prompt=prompt,
            system_prompt=system_prompt,
            json_schema=schema,
            images=images,
            timeout_seconds=timeout,
            purpose=purpose,
            lane=lane,
            image_resolution=res or None,
            schema_version=version,
        )

    @classmethod
    def from_mapping(cls, raw: "DecisionInferRequest | Mapping[str, Any]") -> "DecisionInferRequest":
        """Build and validate from a dataclass or Mapping (ignores unknown future fields)."""
        if isinstance(raw, cls):
            return raw.validate()
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "decision.infer request must be a mapping")
        return cls(
            head_id=raw.get("head_id", ""),
            prompt=raw.get("prompt", ""),
            system_prompt=raw.get("system_prompt", ""),
            json_schema=raw.get("json_schema"),
            images=raw.get("images") if raw.get("images") is not None else (),
            timeout_seconds=raw.get("timeout_seconds", DEFAULT_DECISION_INFER_TIMEOUT_SECONDS),
            purpose=raw.get("purpose") or "extension_decision",
            lane=raw.get("lane") or "",
            image_resolution=raw.get("image_resolution"),
            schema_version=raw.get("schema_version") or DECISION_INFER_SCHEMA_VERSION,
        ).validate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "head_id": self.head_id,
            "prompt": self.prompt,
            "system_prompt": self.system_prompt,
            "json_schema": self.json_schema,
            "images": list(self.images),
            "timeout_seconds": self.timeout_seconds,
            "purpose": self.purpose,
            "lane": self.lane,
            "image_resolution": self.image_resolution,
        }


@dataclass(frozen=True)
class DecisionInferResult:
    """Pure-domain structured response from ``decision.infer``."""

    ok: bool
    parsed_json: Any = None
    raw_text: str = ""
    provider_used: str = ""
    latency_ms: int = 0
    degraded: bool = False
    error_code: str = ""
    error_detail: str = ""
    head_id: str = ""
    schema_version: str = DECISION_INFER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": bool(self.ok),
            "parsed_json": self.parsed_json,
            "raw_text": self.raw_text,
            "provider_used": self.provider_used,
            "latency_ms": int(self.latency_ms),
            "degraded": bool(self.degraded),
            "error_code": self.error_code,
            "error_detail": self.error_detail,
            "head_id": self.head_id,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "DecisionInferResult":
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "DecisionInferResult requires a mapping")
        return cls(
            ok=bool(raw.get("ok", False)),
            parsed_json=raw.get("parsed_json"),
            raw_text=str(raw.get("raw_text") or ""),
            provider_used=str(raw.get("provider_used") or ""),
            latency_ms=int(raw.get("latency_ms") or 0),
            degraded=bool(raw.get("degraded", False)),
            error_code=str(raw.get("error_code") or ""),
            error_detail=str(raw.get("error_detail") or ""),
            head_id=str(raw.get("head_id") or ""),
            schema_version=str(raw.get("schema_version") or DECISION_INFER_SCHEMA_VERSION),
        )


def _schema_property_to_laya_question(
    prop_name: str,
    prop_schema: Mapping[str, Any],
    *,
    fallback_instructions: str,
    prefer_noul: bool,
) -> dict[str, Any]:
    """Translate one JSON Schema property descriptor into a Laya head spec."""
    desc = str(prop_schema.get("description") or prop_schema.get("instructions") or fallback_instructions).strip()
    if not desc:
        desc = f"Evaluate field '{prop_name}' strictly from the provided state."
    if isinstance(prop_schema.get("criteria"), Mapping) and prop_schema["criteria"]:
        qtype = str(prop_schema.get("type") or "choice").strip().lower()
        if qtype not in ("choice", "noul", "score", "boolean"):
            qtype = "choice"
        if qtype == "boolean":
            qtype = "noul" if prefer_noul else "choice"
        return {
            "type": qtype,
            "instructions": desc,
            "criteria": {str(k): str(v) for k, v in prop_schema["criteria"].items()},
        }
    enum_vals = prop_schema.get("enum")
    if isinstance(enum_vals, Sequence) and not isinstance(enum_vals, (str, bytes)) and len(enum_vals) >= 1:
        criteria = {str(v): str(v) for v in enum_vals}
        return {"type": "choice", "instructions": desc, "criteria": criteria}
    ptype = str(prop_schema.get("type") or "").strip().lower()
    if ptype in ("boolean", "noul"):
        if prefer_noul:
            return {
                "type": "noul",
                "instructions": desc,
                "criteria": {"true": "满足该条件 / 是", "false": "不满足该条件 / 否"},
            }
        return {
            "type": "choice",
            "instructions": desc,
            "criteria": {"yes": "满足该条件 / 是", "no": "不满足该条件 / 否"},
        }
    if ptype in ("number", "integer", "score"):
        return {
            "type": "score",
            "instructions": desc,
            "criteria": {
                "low": str(prop_schema.get("minimum", "0")),
                "high": str(prop_schema.get("maximum", "1")),
            },
        }
    return {
        "type": "choice",
        "instructions": desc,
        "criteria": {"yes": "适用或满足", "no": "不适用或不满足"},
    }


def build_laya_questions_from_request(
    request: DecisionInferRequest,
    *,
    prefer_noul: bool = False,
) -> tuple[str, dict[str, dict[str, Any]], str]:
    """Translate a validated ``DecisionInferRequest`` into ``(state, questions, mode)``.

    Returns:
      - ``state``: Bounded textual material sent to Laya / JEV / GD2.
      - ``questions``: Laya-compatible ``{head_name: question_spec}`` dict.
      - ``mode``: One of ``"multi_questions"``, ``"object_schema"``, ``"single_head"``.
    """
    req = request.validate()
    sys_prompt = req.system_prompt.strip()
    user_prompt = req.prompt.strip()
    if sys_prompt and user_prompt:
        state_text = f"{sys_prompt}\n\n{user_prompt}"
    else:
        state_text = user_prompt or sys_prompt

    instructions = sys_prompt or f"Evaluate decision head '{req.head_id}' strictly from the provided context."
    schema = req.json_schema

    if isinstance(schema, Mapping):
        # Mode 1: Caller provided explicit Laya questions map {"questions": {...}}
        raw_questions = schema.get("questions")
        if isinstance(raw_questions, Mapping) and raw_questions:
            questions: dict[str, dict[str, Any]] = {}
            for q_name, q_spec in raw_questions.items():
                clean_name = _clean_identifier(str(q_name), field_name="question_id", max_len=96, required=True)
                if not isinstance(q_spec, Mapping):
                    raise CapabilityValidationError(ERROR_INVALID_REQUEST, f"question '{clean_name}' must be an object")
                questions[clean_name] = _schema_property_to_laya_question(
                    clean_name,
                    q_spec,
                    fallback_instructions=instructions,
                    prefer_noul=prefer_noul,
                )
            return state_text, questions, "multi_questions"

        # Mode 2: Standard JSON Schema object {"type": "object", "properties": {...}}
        props = schema.get("properties")
        if str(schema.get("type") or "").strip().lower() == "object" and isinstance(props, Mapping) and props:
            questions = {}
            for prop_name, prop_spec in props.items():
                if not isinstance(prop_spec, Mapping):
                    continue
                clean_prop = _clean_identifier(str(prop_name), field_name="property", max_len=96, required=True)
                questions[clean_prop] = _schema_property_to_laya_question(
                    clean_prop,
                    prop_spec,
                    fallback_instructions=instructions,
                    prefer_noul=prefer_noul,
                )
            if questions:
                return state_text, questions, "object_schema"

        # Mode 3: Single head JSON schema (enum / criteria / boolean / score)
        spec = _schema_property_to_laya_question(
            req.head_id,
            schema,
            fallback_instructions=instructions,
            prefer_noul=prefer_noul,
        )
        return state_text, {req.head_id: spec}, "single_head"

    # Mode 4: No schema -> clean binary decision head for head_id
    default_spec = _schema_property_to_laya_question(
        req.head_id,
        {"type": "boolean", "description": instructions},
        fallback_instructions=instructions,
        prefer_noul=prefer_noul,
    )
    return state_text, {req.head_id: default_spec}, "single_head"


def _extract_scalar_answer(raw_answer: Any, *, prop_schema: Mapping[str, Any] | None = None) -> tuple[Any, float | None]:
    """Extract a clean scalar value and optional confidence from one Laya head answer."""
    if not isinstance(raw_answer, Mapping):
        return raw_answer, None

    confidence: float | None = None
    for c_key in ("answer_confidence", "confidence"):
        c_val = raw_answer.get(c_key)
        if not isinstance(c_val, bool) and isinstance(c_val, numbers.Real) and math.isfinite(float(c_val)):
            confidence = max(0.0, min(1.0, float(c_val)))
            break

    ptype = str((prop_schema or {}).get("type") or "").strip().lower()
    if isinstance(raw_answer.get("value"), bool):
        return raw_answer["value"], confidence
    if "score" in raw_answer and not isinstance(raw_answer["score"], bool) and isinstance(raw_answer["score"], numbers.Real):
        return float(raw_answer["score"]), confidence
    if "choice" in raw_answer:
        choice = raw_answer["choice"]
        if confidence is None and isinstance(raw_answer.get("probabilities"), Mapping):
            prob = raw_answer["probabilities"].get(choice)
            if not isinstance(prob, bool) and isinstance(prob, numbers.Real) and math.isfinite(float(prob)):
                confidence = max(0.0, min(1.0, float(prob)))
        if ptype in ("boolean", "noul") and isinstance(choice, str):
            norm = choice.strip().lower()
            if norm in ("yes", "true", "1"):
                return True, confidence
            if norm in ("no", "false", "0"):
                return False, confidence
        return choice, confidence
    if "probability" in raw_answer and isinstance(raw_answer["probability"], numbers.Real):
        prob = float(raw_answer["probability"])
        return prob >= 0.5, max(prob, 1.0 - prob) if confidence is None else confidence
    if "value" in raw_answer:
        return raw_answer["value"], confidence
    return dict(raw_answer), confidence


def parse_laya_answers_for_request(
    request: DecisionInferRequest,
    raw_answers: Mapping[str, Any],
    *,
    mapping_mode: str = "single_head",
) -> dict[str, Any]:
    """Convert raw Laya ``answers`` into a clean caller-oriented ``parsed_json`` object."""
    answers = dict(raw_answers) if isinstance(raw_answers, Mapping) else {}
    if mapping_mode == "object_schema" and isinstance(request.json_schema, Mapping):
        props = request.json_schema.get("properties")
        props_map = props if isinstance(props, Mapping) else {}
        parsed: dict[str, Any] = {}
        for key, ans in answers.items():
            p_schema = props_map.get(key) if isinstance(props_map.get(key), Mapping) else None
            val, _conf = _extract_scalar_answer(ans, prop_schema=p_schema)
            parsed[str(key)] = val
        return parsed

    if mapping_mode == "multi_questions":
        summary: dict[str, Any] = {}
        confidences: dict[str, float] = {}
        for key, ans in answers.items():
            val, conf = _extract_scalar_answer(ans)
            summary[str(key)] = val
            if conf is not None:
                confidences[str(key)] = conf
        return {
            "head_id": request.head_id,
            "values": summary,
            "confidences": confidences,
            "answers": answers,
        }

    head_answer = answers.get(request.head_id)
    if head_answer is None and len(answers) == 1:
        head_answer = next(iter(answers.values()))
    prop_schema = request.json_schema if isinstance(request.json_schema, Mapping) else {"type": "boolean"}
    val, conf = _extract_scalar_answer(head_answer, prop_schema=prop_schema)
    out: dict[str, Any] = {
        "head_id": request.head_id,
        "value": val,
        "answers": answers,
    }
    if isinstance(head_answer, Mapping) and "choice" in head_answer:
        out["choice"] = head_answer["choice"]
    if conf is not None:
        out["confidence"] = conf
    return out


def is_payload_too_large_error(
    code: str,
    detail: str = "",
    *,
    http_status: int | None = None,
) -> bool:
    """Return True when an upstream error signals HTTP 413 / oversized request payload."""
    if http_status == 413:
        return True
    norm_code = str(code or "").strip().lower()
    if norm_code in (ERROR_PAYLOAD_TOO_LARGE, "laya_payload_too_large", "request_entity_too_large"):
        return True
    lowered = str(detail or "").lower()
    return (
        bool(re.search(r"\b413\b", lowered))
        or "payload too large" in lowered
        or "request entity too large" in lowered
        or "entity too large" in lowered
        or "body too large" in lowered
    )


def trim_state_for_payload_retry(state_text: str, *, factor: float = 0.65, min_chars: int = 512) -> str:
    """Trim an oversized decision state while preserving opening framing and newest tail."""
    text = str(state_text or "")
    target = max(min_chars, int(len(text) * max(0.2, min(0.9, float(factor)))))
    if len(text) <= target:
        return text
    head_len = max(128, int(target * 0.45))
    tail_len = max(128, target - head_len - 16)
    return text[:head_len].rstrip() + "\n...[trimmed]...\n" + text[-tail_len:].lstrip()


# ---------------------------------------------------------------------------
# 2. media.vision.read contracts (aligned with vision.caption.* schema)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VisionCaptionLookupRequest:
    """Pure-domain lookup request for shared ``media.vision.read`` cache."""

    image_sha256: str = ""
    md5: str = ""
    message_id: str = ""
    group_id: str = ""
    scope_key: str = ""
    schema_version: str = VISION_CAPTION_SCHEMA_VERSION

    def validate(self) -> "VisionCaptionLookupRequest":
        sha = _clean_identifier(self.image_sha256, field_name="image_sha256", max_len=64, required=False).lower()
        if sha and not _HEX_SHA256_RE.match(sha):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image_sha256 must be a 64-char hex digest")
        md5_val = _clean_identifier(self.md5, field_name="md5", max_len=32, required=False).lower()
        if md5_val and not _HEX_MD5_RE.match(md5_val):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "md5 must be a 32-char hex digest")
        msg_id = _clean_identifier(self.message_id, field_name="message_id", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        group_id = _clean_identifier(self.group_id, field_name="group_id", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        scope_key = _clean_identifier(self.scope_key, field_name="scope_key", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        if scope_key and group_id and scope_key != group_id:
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                "conflicting scope_key and group_id values",
            )
        if not (sha or md5_val or msg_id):
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                "at least one of image_sha256, md5, or message_id is required",
            )
        version = _clean_identifier(
            self.schema_version or VISION_CAPTION_SCHEMA_VERSION,
            field_name="schema_version",
            max_len=64,
            required=False,
        ) or VISION_CAPTION_SCHEMA_VERSION
        return VisionCaptionLookupRequest(
            image_sha256=sha,
            md5=md5_val,
            message_id=msg_id,
            group_id=group_id,
            scope_key=scope_key,
            schema_version=version,
        )

    @classmethod
    def from_mapping(cls, raw: "VisionCaptionLookupRequest | Mapping[str, Any]") -> "VisionCaptionLookupRequest":
        """Build and validate from dataclass or Mapping (accepts ``sha256`` alias and ignores unknown fields)."""
        if isinstance(raw, cls):
            return raw.validate()
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "media.vision.read lookup request must be a mapping")
        sha = raw.get("image_sha256") or raw.get("sha256") or ""
        return cls(
            image_sha256=sha,
            md5=raw.get("md5") or "",
            message_id=raw.get("message_id") or "",
            group_id=raw.get("group_id") or "",
            scope_key=raw.get("scope_key") or "",
            schema_version=raw.get("schema_version") or VISION_CAPTION_SCHEMA_VERSION,
        ).validate()

    def matches(self, result: VisionCaptionResult) -> bool:
        """A message may contain several images. Never substitute a sibling's caption."""
        if not result.hit:
            return False
        if self.image_sha256 and result.sha256 != self.image_sha256:
            return False
        if self.md5 and (not self.image_sha256 or result.md5):
            return self.md5 == result.md5
        return True

    def to_cep_query(self) -> dict[str, Any]:
        """Convert to the host ``vision.caption.lookup`` query dictionary."""
        return {
            "sha256": self.image_sha256,
            "image_sha256": self.image_sha256,
            "md5": self.md5,
            "message_id": self.message_id,
            "group_id": self.group_id,
            "scope_key": self.scope_key or self.group_id,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "image_sha256": self.image_sha256,
            "md5": self.md5,
            "message_id": self.message_id,
            "group_id": self.group_id,
            "scope_key": self.scope_key,
        }


@dataclass(frozen=True)
class VisionCaptionPublishRequest:
    """Pure-domain request to publish a reusable image caption into the shared vision cache."""

    caption: str
    image_sha256: str = ""
    md5: str = ""
    message_id: str = ""
    group_id: str = ""
    scope_key: str = ""
    tags: tuple[str, ...] = ()
    asset_id: str = ""
    source_model: str = ""
    dhash64: str = ""
    is_sticker: bool = False
    is_animated: bool = False
    overwrite: bool = False
    schema_version: str = VISION_CAPTION_SCHEMA_VERSION

    def validate(self) -> "VisionCaptionPublishRequest":
        caption = _clean_text(self.caption, field_name="caption", max_len=MAX_VISION_CAPTION_CHARS, required=True).strip()
        sha = _clean_identifier(self.image_sha256, field_name="image_sha256", max_len=64, required=False).lower()
        if sha and not _HEX_SHA256_RE.match(sha):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "image_sha256 must be a 64-char hex digest")
        md5_val = _clean_identifier(self.md5, field_name="md5", max_len=32, required=False).lower()
        if md5_val and not _HEX_MD5_RE.match(md5_val):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "md5 must be a 32-char hex digest")
        msg_id = _clean_identifier(self.message_id, field_name="message_id", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        group_id = _clean_identifier(self.group_id, field_name="group_id", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        scope_key = _clean_identifier(self.scope_key, field_name="scope_key", max_len=MAX_VISION_LOCATOR_CHARS, required=False)
        if scope_key and group_id and scope_key != group_id:
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                "conflicting scope_key and group_id values",
            )
        if not (sha or md5_val or msg_id):
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                "at least one of image_sha256, md5, or message_id is required to publish a caption",
            )
        tags = _clean_tags(self.tags)
        asset_id = _clean_identifier(self.asset_id, field_name="asset_id", max_len=160, required=False) or sha or md5_val or msg_id
        source_model = _clean_identifier(self.source_model, field_name="source_model", max_len=160, required=False)
        dhash64 = _clean_identifier(self.dhash64, field_name="dhash64", max_len=32, required=False).lower()
        is_sticker = _clean_bool(self.is_sticker, field_name="is_sticker", default=False)
        is_animated = _clean_bool(self.is_animated, field_name="is_animated", default=False)
        overwrite = _clean_bool(self.overwrite, field_name="overwrite", default=False)
        version = _clean_identifier(
            self.schema_version or VISION_CAPTION_SCHEMA_VERSION,
            field_name="schema_version",
            max_len=64,
            required=False,
        ) or VISION_CAPTION_SCHEMA_VERSION
        return VisionCaptionPublishRequest(
            caption=caption,
            image_sha256=sha,
            md5=md5_val,
            message_id=msg_id,
            group_id=group_id,
            scope_key=scope_key,
            tags=tags,
            asset_id=asset_id,
            source_model=source_model,
            dhash64=dhash64,
            is_sticker=is_sticker,
            is_animated=is_animated,
            overwrite=overwrite,
            schema_version=version,
        )

    @classmethod
    def from_mapping(cls, raw: "VisionCaptionPublishRequest | Mapping[str, Any]") -> "VisionCaptionPublishRequest":
        if isinstance(raw, cls):
            return raw.validate()
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "publish_vision_caption payload must be a mapping")
        sha = raw.get("image_sha256") or raw.get("sha256") or ""
        return cls(
            caption=raw.get("caption", ""),
            image_sha256=sha,
            md5=raw.get("md5") or "",
            message_id=raw.get("message_id") or "",
            group_id=raw.get("group_id") or "",
            scope_key=raw.get("scope_key") or "",
            tags=raw.get("tags") if raw.get("tags") is not None else (),
            asset_id=raw.get("asset_id") or "",
            source_model=raw.get("source_model") or raw.get("caption_model_key") or "",
            dhash64=raw.get("dhash64") or "",
            is_sticker=raw.get("is_sticker", False),
            is_animated=raw.get("is_animated", False),
            overwrite=raw.get("overwrite", False),
            schema_version=raw.get("schema_version") or VISION_CAPTION_SCHEMA_VERSION,
        ).validate()


@dataclass(frozen=True)
class VisionCaptionResult:
    """Pure-domain structured response from ``media.vision.read``."""

    hit: bool = False
    caption: str = ""
    tags: tuple[str, ...] = ()
    asset_id: str = ""
    cached_at: str = ""
    source_model: str = ""
    sha256: str = ""
    md5: str = ""
    dhash64: str = ""
    thumb_path: str = ""
    caption_status: str = ""
    error_code: str = ""
    error_detail: str = ""
    schema_version: str = VISION_CAPTION_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "hit": bool(self.hit),
            "caption": self.caption,
            "tags": list(self.tags),
            "asset_id": self.asset_id,
            "cached_at": self.cached_at,
            "source_model": self.source_model,
            "sha256": self.sha256,
            "md5": self.md5,
            "dhash64": self.dhash64,
            "thumb_path": self.thumb_path,
            "caption_status": self.caption_status,
            "error_code": self.error_code,
            "error_detail": self.error_detail,
        }

    def to_image_observation(self, *, message_id: str = "") -> dict[str, Any]:
        """Emit the standard ``companion.vision-caption.v1`` event payload shape."""
        tag_set = {t.casefold() for t in self.tags}
        return {
            "schema_version": "companion.vision-caption.v1",
            "sha256": self.sha256,
            "md5": self.md5,
            "dhash64": self.dhash64,
            "caption": self.caption,
            "caption_status": self.caption_status or ("ready" if self.caption else "pending"),
            "caption_model_key": self.source_model,
            "source_model": self.source_model,
            "asset_id": self.asset_id,
            "cached_at": self.cached_at,
            "tags": list(self.tags),
            "thumb_path": self.thumb_path,
            "is_sticker": "sticker" in tag_set,
            "is_animated": "animated" in tag_set,
            "message_id": message_id,
        }

    @classmethod
    def from_cep_observation(cls, raw: Mapping[str, Any]) -> "VisionCaptionResult":
        """Normalize ``vision.caption.lookup`` / ``companion.vision-caption.v1`` payloads."""
        if not isinstance(raw, Mapping):
            return cls(hit=False)
        found_flag = raw.get("hit") if "hit" in raw else raw.get("found", False)
        caption = str(raw.get("caption") or "").strip()
        status = str(raw.get("caption_status") or ("ready" if caption else "")).strip()
        hit = bool(found_flag) and (bool(caption) or status == "ready")
        if not hit:
            return cls(hit=False, caption_status=status)

        tags_list: list[str] = list(_clean_tags(raw.get("tags")))
        if raw.get("is_sticker") is True and "sticker" not in {t.casefold() for t in tags_list}:
            tags_list.append("sticker")
        if raw.get("is_animated") is True and "animated" not in {t.casefold() for t in tags_list}:
            tags_list.append("animated")

        sha = str(raw.get("sha256") or raw.get("image_sha256") or "").strip().lower()
        md5_val = str(raw.get("md5") or "").strip().lower()
        asset_id = str(raw.get("asset_id") or sha or md5_val or raw.get("message_id") or "").strip()
        cached_at = str(raw.get("cached_at") or raw.get("updated_at") or raw.get("received_at") or "").strip()
        source_model = str(raw.get("source_model") or raw.get("caption_model_key") or "").strip()
        raw_thumb = str(raw.get("thumb_path") or "").strip()
        # Never leak raw host filesystem paths through pure-domain vision observations.
        if raw_thumb and ("/" in raw_thumb or "\\" in raw_thumb or ":" in raw_thumb):
            raw_thumb = ""
        return cls(
            hit=True,
            caption=caption,
            tags=tuple(tags_list),
            asset_id=asset_id,
            cached_at=cached_at,
            source_model=source_model,
            sha256=sha,
            md5=md5_val,
            dhash64=str(raw.get("dhash64") or "").strip().lower(),
            thumb_path=raw_thumb,
            caption_status=status or "ready",
        )


_VisionKey = tuple[str, str, str]


class VisionCaptionCache:
    """Bounded per-host cache shared by the extension API facades."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._entries: OrderedDict[_VisionKey, VisionCaptionResult] = OrderedDict()
        self._aliases: OrderedDict[_VisionKey, _VisionKey | None] = OrderedDict()

    @staticmethod
    def _key(scope: str, sha256: str, md5: str, message_id: str) -> _VisionKey:
        if sha256:
            return scope, "sha256", sha256
        if md5:
            return scope, "md5", md5
        return scope, "message", message_id

    def lookup(self, req: VisionCaptionLookupRequest, *, effective_scope: str) -> VisionCaptionResult | None:
        key = self._key(effective_scope, req.image_sha256, req.md5, req.message_id)
        with self._lock:
            # An explicit message-level summary takes precedence over a single-image alias.
            if key not in self._entries:
                key = self._aliases.get(key)
            if key is None:
                return None
            result = self._entries.get(key)
            if result is None or not req.matches(result):
                return None
            self._entries.move_to_end(key)
            return result

    def store(self, result: VisionCaptionResult, *, effective_scope: str, message_id: str = "") -> None:
        if not effective_scope or not (result.sha256 or result.md5 or message_id):
            return
        key = self._key(effective_scope, result.sha256, result.md5, message_id)
        with self._lock:
            self._entries[key] = result
            self._entries.move_to_end(key)
            if result.sha256 and result.md5:
                alias = (effective_scope, "md5", result.md5)
                self._aliases[alias] = key
                self._aliases.move_to_end(alias)
            if message_id and key[1] != "message":
                alias = (effective_scope, "message", message_id)
                # Multiple distinct images make a message-only lookup ambiguous.
                previous = self._aliases.get(alias, key)
                self._aliases[alias] = key if previous == key else None
                self._aliases.move_to_end(alias)
            while len(self._entries) > 512:
                expired, _ = self._entries.popitem(last=False)
                for alias in [a for a, target in self._aliases.items() if target == expired]:
                    del self._aliases[alias]
            while len(self._aliases) > 1024:
                self._aliases.popitem(last=False)

    def clear(self) -> int:
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            self._aliases.clear()
            return count


# ---------------------------------------------------------------------------
# 3. media.image.generate contracts (unified role image routing)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ImageRouteDescriptor:
    """Redacted metadata for one configured image generation route (zero credentials/URLs)."""

    route_id: str
    kind: str
    label: str
    operations: tuple[str, ...] = ()
    supports_edit: bool = False
    prompt_mode: str = "natural"

    def to_dict(self) -> dict[str, Any]:
        return {
            "route_id": self.route_id,
            "kind": self.kind,
            "label": self.label,
            "operations": list(self.operations),
            "supports_edit": bool(self.supports_edit),
            "prompt_mode": self.prompt_mode,
        }


@dataclass(frozen=True)
class RoleImageGenerateRequest:
    """Pure-domain request for unified role-consistent ``media.image.generate``."""

    role_id: str
    scene_prompt: str
    preferred_route: str = "auto"
    include_identity_refs: bool = True
    include_daily_outfit_ref: bool = True
    aspect_ratio: str = ""
    caller_tag: str = ""
    negative_prompt: str = ""
    request_id: str = ""
    attempt: int = 1
    model: str = ""
    extra_references: tuple[dict[str, Any], ...] = ()
    schema_version: str = ROLE_IMAGE_GENERATE_SCHEMA_VERSION

    def validate(self) -> "RoleImageGenerateRequest":
        role_id = _clean_identifier(self.role_id, field_name="role_id", max_len=160, required=True)
        scene_prompt = _clean_text(
            self.scene_prompt,
            field_name="scene_prompt",
            max_len=MAX_ROLE_IMAGE_PROMPT_CHARS,
            required=True,
        ).strip()
        preferred_route = normalize_preferred_image_route(self.preferred_route)
        include_identity = _clean_bool(self.include_identity_refs, field_name="include_identity_refs", default=True)
        include_outfit = _clean_bool(self.include_daily_outfit_ref, field_name="include_daily_outfit_ref", default=True)
        aspect_ratio = _clean_identifier(self.aspect_ratio, field_name="aspect_ratio", max_len=16, required=False)
        if aspect_ratio and aspect_ratio not in ALLOWED_ROLE_IMAGE_ASPECT_RATIOS:
            raise CapabilityValidationError(
                ERROR_INVALID_REQUEST,
                f"aspect_ratio must be one of {list(ALLOWED_ROLE_IMAGE_ASPECT_RATIOS)}",
            )
        caller_tag = _clean_identifier(
            self.caller_tag,
            field_name="caller_tag",
            max_len=MAX_ROLE_IMAGE_CALLER_TAG_CHARS,
            required=False,
        )
        negative_prompt = _clean_text(
            self.negative_prompt,
            field_name="negative_prompt",
            max_len=MAX_ROLE_IMAGE_NEGATIVE_CHARS,
            required=False,
        )
        request_id = _clean_identifier(
            self.request_id,
            field_name="request_id",
            max_len=MAX_ROLE_IMAGE_REQUEST_ID_CHARS,
            required=False,
        )
        if type(self.attempt) is not int or self.attempt < 1 or self.attempt > 100:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "attempt must be an integer between 1 and 100")
        model = _clean_identifier(self.model, field_name="model", max_len=MAX_ROLE_IMAGE_MODEL_CHARS, required=False)
        raw_extra = self.extra_references
        if raw_extra is None:
            extra_refs: tuple[dict[str, Any], ...] = ()
        elif isinstance(raw_extra, (list, tuple)):
            if len(raw_extra) > MAX_ROLE_IMAGE_EXTRA_REFS:
                raise CapabilityValidationError(
                    ERROR_INVALID_REQUEST,
                    f"extra_references exceeds limit of {MAX_ROLE_IMAGE_EXTRA_REFS}",
                )
            normalized_refs: list[dict[str, Any]] = []
            for item in raw_extra:
                if not isinstance(item, Mapping):
                    raise CapabilityValidationError(ERROR_INVALID_REQUEST, "each extra reference must be a mapping")
                normalized_refs.append(dict(item))
            extra_refs = tuple(normalized_refs)
        else:
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "extra_references must be a list or tuple")
        version = _clean_identifier(
            self.schema_version or ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
            field_name="schema_version",
            max_len=64,
            required=False,
        ) or ROLE_IMAGE_GENERATE_SCHEMA_VERSION
        return RoleImageGenerateRequest(
            role_id=role_id,
            scene_prompt=scene_prompt,
            preferred_route=preferred_route or "auto",
            include_identity_refs=include_identity,
            include_daily_outfit_ref=include_outfit,
            aspect_ratio=aspect_ratio,
            caller_tag=caller_tag,
            negative_prompt=negative_prompt,
            request_id=request_id,
            attempt=self.attempt,
            model=model,
            extra_references=extra_refs,
            schema_version=version,
        )

    @classmethod
    def from_mapping(cls, raw: "RoleImageGenerateRequest | Mapping[str, Any]") -> "RoleImageGenerateRequest":
        """Build and validate from dataclass or Mapping (accepts ``prompt`` alias and ignores unknown fields)."""
        if isinstance(raw, cls):
            return raw.validate()
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "media.image.generate request must be a mapping")
        scene_prompt = raw.get("scene_prompt") if raw.get("scene_prompt") is not None else raw.get("prompt", "")
        return cls(
            role_id=raw.get("role_id", ""),
            scene_prompt=scene_prompt,
            preferred_route=raw.get("preferred_route") if raw.get("preferred_route") is not None else "auto",
            include_identity_refs=raw.get("include_identity_refs", True),
            include_daily_outfit_ref=raw.get("include_daily_outfit_ref", True),
            aspect_ratio=raw.get("aspect_ratio") or "",
            caller_tag=raw.get("caller_tag") or "",
            negative_prompt=raw.get("negative_prompt") or "",
            request_id=raw.get("request_id") or "",
            attempt=raw.get("attempt", 1),
            model=raw.get("model") or "",
            extra_references=raw.get("extra_references") if raw.get("extra_references") is not None else (),
            schema_version=raw.get("schema_version") or ROLE_IMAGE_GENERATE_SCHEMA_VERSION,
        ).validate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "role_id": self.role_id,
            "scene_prompt": self.scene_prompt,
            "preferred_route": self.preferred_route,
            "include_identity_refs": bool(self.include_identity_refs),
            "include_daily_outfit_ref": bool(self.include_daily_outfit_ref),
            "aspect_ratio": self.aspect_ratio,
            "caller_tag": self.caller_tag,
            "negative_prompt": self.negative_prompt,
            "request_id": self.request_id,
            "attempt": int(self.attempt),
            "model": self.model,
        }


@dataclass(frozen=True)
class RoleImageGenerateResult:
    """Pure-domain structured response from ``media.image.generate``."""

    ok: bool
    image_path: str = ""
    route_used: str = ""
    refs_attached: tuple[str, ...] = ()
    error_code: str = ""
    artifact_id: str = ""
    status: str = ""
    model: str = ""
    retryable: bool = False
    error_detail: str = ""
    schema_version: str = ROLE_IMAGE_GENERATE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": bool(self.ok),
            "image_path": self.image_path,
            "route_used": self.route_used,
            "refs_attached": list(self.refs_attached),
            "error_code": self.error_code,
            "artifact_id": self.artifact_id,
            "status": self.status,
            "model": self.model,
            "retryable": bool(self.retryable),
            "error_detail": self.error_detail,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "RoleImageGenerateResult":
        if not isinstance(raw, Mapping):
            raise CapabilityValidationError(ERROR_INVALID_REQUEST, "RoleImageGenerateResult requires a mapping")
        refs = raw.get("refs_attached") or ()
        return cls(
            ok=bool(raw.get("ok", False)),
            image_path=str(raw.get("image_path") or ""),
            route_used=str(raw.get("route_used") or ""),
            refs_attached=tuple(str(r) for r in refs if isinstance(r, str) and r),
            error_code=str(raw.get("error_code") or ""),
            artifact_id=str(raw.get("artifact_id") or ""),
            status=str(raw.get("status") or ""),
            model=str(raw.get("model") or ""),
            retryable=bool(raw.get("retryable", False)),
            error_detail=str(raw.get("error_detail") or ""),
            schema_version=str(raw.get("schema_version") or ROLE_IMAGE_GENERATE_SCHEMA_VERSION),
        )


def select_role_image_route(
    preferred_route: str,
    routes: Sequence[Mapping[str, Any]],
    *,
    default_route: str = "",
) -> str:
    """Resolve ``preferred_route`` (``auto`` / ``nai`` / ``official`` / explicit ID) against configured routes."""
    normalized = normalize_preferred_image_route(preferred_route)
    entries = [r for r in routes if isinstance(r, Mapping) and isinstance(r.get("route_id"), str) and r["route_id"]]
    route_ids = [str(r["route_id"]) for r in entries]
    if not normalized:
        if default_route and (not route_ids or default_route in route_ids):
            return default_route
        return route_ids[0] if route_ids else ""

    if normalized in route_ids:
        return normalized

    lowered = normalized.casefold()
    # Exact case-insensitive route_id match
    ci_exact = [rid for rid in route_ids if rid.casefold() == lowered]
    if len(ci_exact) == 1:
        return ci_exact[0]

    # Short online endpoint ID match (e.g. "gemini-3" -> "online:gemini-3")
    short_matches = [rid for rid in route_ids if rid.startswith("online:") and rid[7:].casefold() == lowered]
    if len(short_matches) == 1:
        return short_matches[0]

    # Semantic alias "official": prefer an enabled online route named "official", else first enabled online route.
    if lowered == "official":
        online_entries = [r for r in entries if str(r.get("kind") or "") == "online" or str(r["route_id"]).startswith("online:")]
        for item in online_entries:
            rid = str(item["route_id"]).casefold()
            label = str(item.get("label") or "").casefold()
            if "official" in rid or "official" in label or "官方" in label:
                return str(item["route_id"])
        if online_entries:
            return str(online_entries[0]["route_id"])
        return "official"

    # Match by kind (e.g. "nai", "comfyui", "sd_webui")
    kind_matches = [str(r["route_id"]) for r in entries if str(r.get("kind") or "").casefold() == lowered]
    if kind_matches:
        return kind_matches[0]

    return normalized


__all__ = [
    "ALLOWED_DECISION_IMAGE_MIMES",
    "ALLOWED_IMAGE_RESOLUTIONS",
    "ALLOWED_ROLE_IMAGE_ASPECT_RATIOS",
    "CEP_CAPABILITIES_PROTOCOL_VERSION",
    "CEP_V25_UNIFIED_CAPABILITIES",
    "CapabilityValidationError",
    "DECISION_INFER_SCHEMA_VERSION",
    "DEFAULT_DECISION_INFER_TIMEOUT_SECONDS",
    "DecisionInferRequest",
    "DecisionInferResult",
    "ERROR_CIRCUIT_OPEN",
    "ERROR_DECISION_FAILED",
    "ERROR_DECISION_TIMEOUT",
    "ERROR_IMAGE_GENERATION_FAILED",
    "ERROR_IMAGE_PROVIDER_UNAVAILABLE",
    "ERROR_INVALID_REQUEST",
    "ERROR_LAYA_AUTH_FAILED",
    "ERROR_LAYA_NOT_CONFIGURED",
    "ERROR_MULTIMODAL_UNSUPPORTED",
    "ERROR_PAYLOAD_TOO_LARGE",
    "ERROR_UNAUTHORIZED",
    "ERROR_VISION_CACHE_UNAVAILABLE",
    "EXTENSION_CAPABILITY_DECISION_INFER",
    "EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE",
    "EXTENSION_CAPABILITY_MEDIA_VISION_READ",
    "EXTENSION_CAPABILITY_MEDIA_VISION_WRITE",
    "ImageRouteDescriptor",
    "MAX_DECISION_HEAD_ID_CHARS",
    "MAX_DECISION_IMAGE_BYTES",
    "MAX_DECISION_IMAGE_PIXELS",
    "MAX_DECISION_IMAGES",
    "MAX_DECISION_JSON_SCHEMA_BYTES",
    "MAX_DECISION_JSON_SCHEMA_DEPTH",
    "MAX_DECISION_JSON_SCHEMA_PROPERTIES",
    "MAX_DECISION_PROMPT_CHARS",
    "MAX_DECISION_PURPOSE_CHARS",
    "MAX_DECISION_SYSTEM_PROMPT_CHARS",
    "MAX_DECISION_TOTAL_IMAGE_BYTES",
    "MAX_ROLE_IMAGE_CALLER_TAG_CHARS",
    "MAX_ROLE_IMAGE_EXTRA_REFS",
    "MAX_ROLE_IMAGE_MODEL_CHARS",
    "MAX_ROLE_IMAGE_NEGATIVE_CHARS",
    "MAX_ROLE_IMAGE_PROMPT_CHARS",
    "MAX_ROLE_IMAGE_REQUEST_ID_CHARS",
    "MAX_ROLE_IMAGE_ROUTE_CHARS",
    "MAX_VISION_CAPTION_CHARS",
    "MAX_VISION_LOCATOR_CHARS",
    "MAX_VISION_TAGS",
    "MAX_VISION_TAG_CHARS",
    "MIN_DECISION_INFER_TIMEOUT_SECONDS",
    "ROLE_IMAGE_GENERATE_SCHEMA_VERSION",
    "RoleImageGenerateRequest",
    "RoleImageGenerateResult",
    "VISION_CAPTION_SCHEMA_VERSION",
    "VisionCaptionLookupRequest",
    "VisionCaptionPublishRequest",
    "VisionCaptionResult",
    "build_laya_questions_from_request",
    "is_payload_too_large_error",
    "normalize_preferred_image_route",
    "parse_laya_answers_for_request",
    "select_role_image_route",
    "trim_state_for_payload_retry",
]
