"""Inline historical image budget governance, 640px/128px layered decay, and VisualByteCache.

Pure-domain module (zero AstrBot / host imports). Combines:
1. ``ImageHistoryBudgetPolicy`` for ``LocalModelGateway`` inline byte weighting.
2. ``LayeredImageBudgetPolicy`` + ``VisualByteCache`` + ``DeferredImageRegistry``
   + ``apply_layered_image_budget`` for tiered historical visual downscaling
   (recent active images at 640px–1024px, older thumbnails at 128px, evicted
   images degraded to lossless text without ever triggering PIL/Base64 encode),
   automatic stripping of redundant long VLM captions on images already sent as
   real pixels, and 5-tier ``context_media`` performance tuning integration.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import io
import math
from pathlib import Path
import re
import threading
from typing import Any
from uuid import uuid4

from companion_v2.conversation.media.models import (
    ImageDecodeBoundsError,
    open_bounded_image,
)


DEFAULT_MAX_INLINE_IMAGES = 4
DEFAULT_MAX_INLINE_BYTES = 6 * 1024 * 1024
DEFAULT_PER_IMAGE_BASE_ESTIMATE = 16384
DEFAULT_BYTES_PER_ESTIMATE_UNIT = 64

# Tiered historical multi-image visual budget constants.
DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT = 3
DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT = 3
DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 640
MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 256
MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 1024
DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 128
MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 64
MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 256
DEFERRED_IMAGE_URI_PREFIX = "pc-deferred-image://"
_LAYERED_ENCODE_CACHE_MAX = 512
VISUAL_BYTE_CACHE_MAX_BYTES = 64 * 1024 * 1024  # 64 MiB default bounded LRU byte budget

_DATA_IMAGE_URI_RE = re.compile(
    r"^data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\r\n]+)$",
    re.IGNORECASE,
)

# Matches inline VLM image caption placeholders (Chinese/English/vision-cache styles)
# so redundant long VLM descriptions are stripped when the image itself is sent as
# real pixels in the same prompt, while preserving captions on evicted images.
_INLINE_IMAGE_PLACEHOLDER_RE = re.compile(
    r"(?:"
    r"\[(?:图片|图像描述|图片内容|图片描述|视觉摘要|表情包|Image(?:\s+caption)?)(?:\s*\d+)?(?:\s*[:：]\s*[^\]\r\n]*)?\]"
    r"|【(?:图片|图像描述|图片内容|图片描述|视觉摘要|表情包)(?:\s*\d+)?(?:\s*[:：]\s*[^】\r\n]*)?】"
    r")",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ImageHistoryBudgetPolicy:
    """Bounded budget for inline images forwarded on the model wire.

    Like ``CeilingRetryPolicy``, this policy is injected on ``LocalModelGateway``
    with safe defaults so pinned ``StagingConfiguration`` hashes remain
    unaffected while preventing historical high-resolution images from
    accumulating unboundedly across multimodal turns.
    """

    enabled: bool = True
    max_inline_images: int = DEFAULT_MAX_INLINE_IMAGES
    max_inline_bytes: int = DEFAULT_MAX_INLINE_BYTES
    keep_latest_turn_images: bool = True
    per_image_base_estimate: int = DEFAULT_PER_IMAGE_BASE_ESTIMATE
    bytes_per_estimate_unit: int = DEFAULT_BYTES_PER_ESTIMATE_UNIT

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("image history budget needs an explicit switch")
        if type(self.max_inline_images) is not int or not 0 <= self.max_inline_images <= 64:
            raise ValueError("max_inline_images must be between 0 and 64")
        if type(self.max_inline_bytes) is not int or not 0 <= self.max_inline_bytes <= 256 * 1024 * 1024:
            raise ValueError("max_inline_bytes must be a bounded nonnegative byte count")
        if type(self.keep_latest_turn_images) is not bool:
            raise ValueError("keep_latest_turn_images must be an explicit boolean")
        if type(self.per_image_base_estimate) is not int or not 0 <= self.per_image_base_estimate <= 1_000_000:
            raise ValueError("per_image_base_estimate must be bounded")
        if type(self.bytes_per_estimate_unit) is not int or not 1 <= self.bytes_per_estimate_unit <= 1_000_000:
            raise ValueError("bytes_per_estimate_unit must be a positive integer")


def rendered_image_bytes(image) -> int:
    """Return raw byte length for one rendered prompt image or video frame."""
    descriptor = getattr(image, "descriptor", None)
    byte_count = getattr(descriptor, "byte_count", None)
    if type(byte_count) is int and byte_count >= 0:
        return byte_count
    data = getattr(image, "data_base64", "")
    if isinstance(data, str) and data:
        padding = 2 if data.endswith("==") else 1 if data.endswith("=") else 0
        return max(0, (len(data) * 3) // 4 - padding)
    return 0


def select_inline_image_indices(
    entries,
    policy: ImageHistoryBudgetPolicy | None = None,
    *,
    current_parent_source_id: str | None = None,
    current_parent_source_ids=None,
) -> frozenset[int]:
    """Return the indices of rendered image entries that stay inline."""
    active = ImageHistoryBudgetPolicy() if policy is None else policy
    if not entries:
        return frozenset()
    if not active.enabled:
        return frozenset(item[0] for item in entries)
    if active.max_inline_images <= 0:
        return frozenset()

    current_parents: set[str] = set()
    if isinstance(current_parent_source_id, str) and current_parent_source_id:
        current_parents.add(current_parent_source_id)
    if current_parent_source_ids is not None:
        for identifier in current_parent_source_ids:
            if isinstance(identifier, str) and identifier:
                current_parents.add(identifier)

    groups = []
    group_positions = {}
    for item in entries:
        idx = item[0]
        parent_id = item[1]
        size = max(0, int(item[2]))
        is_current = bool(item[3])
        group_key = item[4] if len(item) >= 5 else idx
        pos = group_positions.get(group_key)
        if pos is None:
            group_positions[group_key] = len(groups)
            groups.append({
                "indices": [idx],
                "parent_ids": {parent_id},
                "bytes": size,
                "is_current": is_current,
            })
        else:
            group = groups[pos]
            group["indices"].append(idx)
            group["parent_ids"].add(parent_id)
            group["bytes"] += size
            group["is_current"] = group["is_current"] or is_current

    latest_groups = []
    older_groups = []
    if active.keep_latest_turn_images:
        if current_parents:
            for group in groups:
                if group["is_current"] or bool(group["parent_ids"] & current_parents):
                    latest_groups.append(group)
                else:
                    older_groups.append(group)
        else:
            newest_parent = entries[-1][1]
            for group in groups:
                if group["is_current"] or newest_parent in group["parent_ids"]:
                    latest_groups.append(group)
                else:
                    older_groups.append(group)
    else:
        older_groups = list(groups)

    kept = set()
    kept_count = 0
    kept_bytes = 0

    for group in latest_groups:
        kept.update(group["indices"])
        kept_count += len(group["indices"])
        kept_bytes += group["bytes"]

    for group in reversed(older_groups):
        group_count = len(group["indices"])
        if kept_count >= active.max_inline_images:
            break
        if kept_count + group_count > active.max_inline_images:
            continue
        if kept_bytes + group["bytes"] > active.max_inline_bytes:
            continue
        kept.update(group["indices"])
        kept_count += group_count
        kept_bytes += group["bytes"]

    return frozenset(kept)


def estimate_inline_image_weight(
    image_count: int,
    image_bytes: int = 0,
    policy: ImageHistoryBudgetPolicy | None = None,
) -> int:
    """Combine per-image baseline with actual inline byte weight."""
    active = ImageHistoryBudgetPolicy() if policy is None else policy
    count = max(0, int(image_count))
    total_bytes = max(0, int(image_bytes))
    if count == 0 and total_bytes == 0:
        return 0
    byte_weight = (
        (total_bytes + active.bytes_per_estimate_unit - 1) // active.bytes_per_estimate_unit
        if total_bytes > 0 else 0
    )
    return active.per_image_base_estimate * count + byte_weight


# ---------------------------------------------------------------------------
# Pure-domain layered multi-image budget + VisualByteCache + lazy encoding
# ---------------------------------------------------------------------------


class VisualByteCache:
    """Thread-safe byte-bounded LRU cache for downscaled/encoded wire images."""

    def __init__(
        self,
        *,
        max_bytes: int = VISUAL_BYTE_CACHE_MAX_BYTES,
        max_entries: int = _LAYERED_ENCODE_CACHE_MAX,
    ) -> None:
        self.max_bytes = max(1024, int(max_bytes))
        self.max_entries = max(1, int(max_entries))
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[str, int], tuple[tuple[str, int, int, int], int]] = OrderedDict()
        self._current_bytes = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    @staticmethod
    def _estimate_entry_bytes(value: tuple[str, int, int, int]) -> int:
        data_url, _w, _h, raw_bytes = value
        return max(len(data_url.encode("ascii", errors="ignore")), max(0, int(raw_bytes)))

    @property
    def current_bytes(self) -> int:
        with self._lock:
            return self._current_bytes

    def get(self, key: tuple[str, int], default=None):
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                self._misses += 1
                return default
            self._hits += 1
            self._entries.move_to_end(key)
            return item[0]

    def __setitem__(self, key: tuple[str, int], value: tuple[str, int, int, int]) -> None:
        size = self._estimate_entry_bytes(value)
        with self._lock:
            existing = self._entries.pop(key, None)
            if existing is not None:
                self._current_bytes -= existing[1]
            if size > self.max_bytes:
                return
            self._entries[key] = (value, size)
            self._current_bytes += size
            self._entries.move_to_end(key)
            while (
                len(self._entries) > self.max_entries
                or self._current_bytes > self.max_bytes
            ) and self._entries:
                _, (_, evicted_size) = self._entries.popitem(last=False)
                self._current_bytes = max(0, self._current_bytes - evicted_size)
                self._evictions += 1

    def move_to_end(self, key: tuple[str, int]) -> None:
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)

    def popitem(self, last: bool = True):
        with self._lock:
            key, (val, size) = self._entries.popitem(last=last)
            self._current_bytes = max(0, self._current_bytes - size)
            self._evictions += 1
            return key, val

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._current_bytes = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def update_max_bytes(self, max_bytes: int) -> None:
        """Hot-resize byte budget from 5-tier performance tuning, evicting LRU tail if needed."""
        new_cap = max(1024, int(max_bytes))
        with self._lock:
            self.max_bytes = new_cap
            while self._current_bytes > self.max_bytes and self._entries:
                _, (_, evicted_size) = self._entries.popitem(last=False)
                self._current_bytes = max(0, self._current_bytes - evicted_size)
                self._evictions += 1

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._entries),
                "current_bytes": self._current_bytes,
                "max_bytes": self.max_bytes,
                "max_entries": self.max_entries,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
            }


_LAYERED_ENCODE_CACHE = VisualByteCache()


def resize_visual_byte_cache_mb(cache_mb: int) -> int:
    """Resize the process-wide LRU visual byte cache in megabytes (returns new max_bytes)."""
    max_bytes = max(1, int(cache_mb)) * 1024 * 1024
    _LAYERED_ENCODE_CACHE.update_max_bytes(max_bytes)
    return max_bytes


def clear_visual_byte_cache() -> None:
    """Clear the process-wide bounded LRU visual byte cache."""
    _LAYERED_ENCODE_CACHE.clear()


def visual_byte_cache_stats() -> dict[str, int]:
    """Return telemetry for the process-wide bounded LRU visual byte cache."""
    return _LAYERED_ENCODE_CACHE.stats()


@dataclass(frozen=True)
class LayeredImageBudgetPolicy:
    """Configuration for tiered multi-image decay, caption deduplication, and lazy encoding."""

    enabled: bool = True
    active_image_limit: int = DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT
    thumbnail_image_limit: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT
    active_max_edge: int = DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
    thumbnail_max_edge: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE
    strip_redundant_vlm_captions: bool = True

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("layered_image_decay_enabled must be a boolean")
        if type(self.active_image_limit) is not int or not 0 <= self.active_image_limit <= 32:
            raise ValueError("active_image_limit must be an integer in 0..32")
        if type(self.thumbnail_image_limit) is not int or not 0 <= self.thumbnail_image_limit <= 32:
            raise ValueError("thumbnail_image_limit must be an integer in 0..32")
        if (
            type(self.active_max_edge) is not int
            or not MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= self.active_max_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        ):
            raise ValueError(
                f"layered_image_active_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE}..{MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE}"
            )
        if (
            type(self.thumbnail_max_edge) is not int
            or not MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE <= self.thumbnail_max_edge <= MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE
        ):
            raise ValueError(
                f"thumbnail_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}..{MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}"
            )
        if type(self.strip_redundant_vlm_captions) is not bool:
            raise ValueError("strip_redundant_vlm_captions must be a boolean")

    @property
    def total_image_limit(self) -> int:
        return self.active_image_limit + self.thumbnail_image_limit


def active_layered_image_budget_policy(config: Any = None) -> LayeredImageBudgetPolicy:
    """Resolve ``LayeredImageBudgetPolicy`` from 5-tier ``context_media`` tuning + explicit config."""
    from companion_v2.storage.tuning_config import (
        active_layered_image_active_limit,
        active_layered_image_active_max_edge,
        active_layered_image_thumbnail_limit,
    )

    tuning_active_limit = active_layered_image_active_limit(default=DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT)
    tuning_active_edge = active_layered_image_active_max_edge(default=DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE)
    tuning_thumb_limit = active_layered_image_thumbnail_limit(default=DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT)

    if isinstance(config, LayeredImageBudgetPolicy):
        return config
    if type(config) is bool:
        return LayeredImageBudgetPolicy(
            enabled=config,
            active_image_limit=tuning_active_limit,
            thumbnail_image_limit=tuning_thumb_limit,
            active_max_edge=tuning_active_edge,
        )
    if not isinstance(config, Mapping):
        return LayeredImageBudgetPolicy(
            enabled=True,
            active_image_limit=tuning_active_limit,
            thumbnail_image_limit=tuning_thumb_limit,
            active_max_edge=tuning_active_edge,
        )
    media = config.get("media") if isinstance(config.get("media"), Mapping) else {}
    raw_enabled = media.get("layered_image_decay_enabled", True)
    enabled = raw_enabled if type(raw_enabled) is bool else True

    raw_edge = media.get("layered_image_active_max_edge")
    active_edge = (
        raw_edge
        if (
            type(raw_edge) is int
            and MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= raw_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        )
        else tuning_active_edge
    )
    raw_active_limit = media.get("layered_image_active_limit")
    active_limit = (
        raw_active_limit
        if (type(raw_active_limit) is int and 0 <= raw_active_limit <= 32)
        else tuning_active_limit
    )
    raw_thumb_limit = media.get("layered_image_thumbnail_limit")
    thumb_limit = (
        raw_thumb_limit
        if (type(raw_thumb_limit) is int and 0 <= raw_thumb_limit <= 32)
        else tuning_thumb_limit
    )
    return LayeredImageBudgetPolicy(
        enabled=enabled,
        active_image_limit=active_limit,
        thumbnail_image_limit=thumb_limit,
        active_max_edge=active_edge,
    )


def parse_layered_image_budget_policy(
    config: Any = None,
    *,
    strict: bool = False,
) -> LayeredImageBudgetPolicy:
    """Parse ``media.layered_image_decay_enabled`` and edge/limit settings from config."""
    if isinstance(config, LayeredImageBudgetPolicy):
        return config
    if type(config) is bool:
        return LayeredImageBudgetPolicy(enabled=config)
    if not isinstance(config, Mapping):
        return active_layered_image_budget_policy(None) if not strict else LayeredImageBudgetPolicy()
    media = config.get("media")
    if media is None:
        return active_layered_image_budget_policy(None) if not strict else LayeredImageBudgetPolicy()
    if not isinstance(media, Mapping):
        if strict:
            raise ValueError("media config section must be a mapping")
        return active_layered_image_budget_policy(None)

    raw_enabled = media.get("layered_image_decay_enabled", True)
    raw_active_edge = media.get("layered_image_active_max_edge", DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE)
    if strict:
        if type(raw_enabled) is not bool:
            raise ValueError("media.layered_image_decay_enabled must be a boolean")
        if type(raw_active_edge) is not int:
            raise ValueError("media.layered_image_active_max_edge must be an integer")
        return LayeredImageBudgetPolicy(
            enabled=raw_enabled,
            active_max_edge=raw_active_edge,
        )
    return active_layered_image_budget_policy(config)


@dataclass(frozen=True, slots=True)
class DeferredImagePlaceholder:
    """Lightweight placeholder deferring PIL resize & Base64 encoding until budget selection."""

    image_id: str
    source: bytes | Path | Callable[[], bytes] = field(repr=False)
    mime_type: str = "image/jpeg"
    description: str = ""
    width: int | None = None
    height: int | None = None
    uri: str = ""

    def load_bytes(self) -> bytes:
        src = self.source
        if isinstance(src, (bytes, bytearray)):
            return bytes(src)
        if isinstance(src, Path):
            return src.read_bytes()
        if callable(src):
            data = src()
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("deferred image loader must return bytes")
            return bytes(data)
        raise TypeError("unsupported deferred image source")


class DeferredImageRegistry:
    """Per-request registry mapping lightweight ``pc-deferred-image://`` URIs to placeholders."""

    def __init__(self) -> None:
        self._items: dict[str, DeferredImagePlaceholder] = {}

    def register(
        self,
        source: bytes | Path | Callable[[], bytes],
        *,
        image_id: str = "",
        mime_type: str = "image/jpeg",
        description: str = "",
        width: int | None = None,
        height: int | None = None,
    ) -> str:
        token = uuid4().hex
        uri = f"{DEFERRED_IMAGE_URI_PREFIX}{token}"
        self._items[uri] = DeferredImagePlaceholder(
            image_id=image_id or token,
            source=source,
            mime_type=mime_type,
            description=description,
            width=width,
            height=height,
            uri=uri,
        )
        return uri

    def get(self, uri: str) -> DeferredImagePlaceholder | None:
        return self._items.get(uri)

    def __len__(self) -> int:
        return len(self._items)


_ACTIVE_DEFERRED_IMAGE_REGISTRY: ContextVar[DeferredImageRegistry | None] = ContextVar(
    "_companion_v2_deferred_image_registry",
    default=None,
)


@contextmanager
def deferred_image_scope(registry: DeferredImageRegistry | None = None):
    """Bind a :class:`DeferredImageRegistry` for the current request/projection scope."""
    active = registry if registry is not None else DeferredImageRegistry()
    token = _ACTIVE_DEFERRED_IMAGE_REGISTRY.set(active)
    try:
        yield active
    finally:
        _ACTIVE_DEFERRED_IMAGE_REGISTRY.reset(token)


@dataclass(frozen=True)
class LayeredImageBudgetStats:
    """Observability metrics for one layered multi-image budget pass."""

    total_images: int = 0
    hd_images: int = 0
    thumbnail_images: int = 0
    evicted_images: int = 0
    captions_stripped: int = 0
    captions_restored: int = 0
    pil_downscale_calls: int = 0
    pil_encode_calls: int = 0
    evicted_pil_encode_calls: int = 0
    lazy_loads_performed: int = 0
    lazy_loads_skipped: int = 0
    output_image_bytes: int = 0
    estimated_tokens_after: int = 0
    changed: bool = False


def estimate_visual_tokens(width: int, height: int) -> int:
    """Estimate vision tokens using the standard 512px tile budget (85 + 170 * tiles)."""
    if width <= 0 or height <= 0:
        return 0
    tiles_x = max(1, math.ceil(width / 512))
    tiles_y = max(1, math.ceil(height / 512))
    return 85 + 170 * tiles_x * tiles_y


def strip_redundant_image_captions(
    text: str,
    *,
    keep_indices: frozenset[int] = frozenset(),
) -> tuple[str, int]:
    """Strip inline VLM image caption placeholders except those retained by index."""
    if not text:
        return text, 0
    matches = list(_INLINE_IMAGE_PLACEHOLDER_RE.finditer(text))
    if not matches:
        return text, 0
    pieces: list[str] = []
    cursor = 0
    stripped = 0
    for idx, match in enumerate(matches):
        pieces.append(text[cursor:match.start()])
        if idx in keep_indices:
            pieces.append(match.group(0))
        else:
            stripped += 1
        cursor = match.end()
    pieces.append(text[cursor:])
    if not stripped:
        return text, 0
    raw = "".join(pieces)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in raw.splitlines()]
    collapsed: list[str] = []
    for line in lines:
        if line:
            collapsed.append(line)
        elif collapsed and collapsed[-1] != "":
            collapsed.append("")
    while collapsed and collapsed[-1] == "":
        collapsed.pop()
    return "\n".join(collapsed), stripped


def format_evicted_image_caption(description: str = "") -> str:
    """Format a lossless text placeholder for an image evicted beyond the visual quota."""
    cleaned = " ".join(str(description or "").split()).strip()
    if not cleaned:
        return "[图片]"
    if cleaned.startswith(("[图片", "【图片", "[图像描述", "【图像描述")):
        return cleaned
    return f"[图片：{cleaned}]"


def _detect_image_mime(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def downscale_image_bytes(raw: bytes, max_dimension: int) -> tuple[bytes, str]:
    """Pure-domain Pillow downscaler preserving aspect ratio (never upscales).

    Oversized, bomb-like, or undecodable inputs fall back to the original bytes
    after header inspection only. Callers exposing bytes to a model wire must
    validate them first.
    """
    mime = _detect_image_mime(raw)
    if max_dimension <= 0:
        return raw, mime
    try:
        from PIL import Image as PILImage
    except Exception:
        return raw, mime
    try:
        with open_bounded_image(raw, image_module=PILImage) as img:
            width, height = img.size
            if max(width, height) <= max_dimension:
                return raw, mime
            resized = img.copy()
            resized.thumbnail((max_dimension, max_dimension))
            out = io.BytesIO()
            fmt = "PNG" if resized.mode in ("RGBA", "LA", "P") else "JPEG"
            if fmt == "JPEG" and resized.mode != "RGB":
                resized = resized.convert("RGB")
            resized.save(out, format=fmt)
            data = out.getvalue()
            if data:
                return data, ("image/png" if fmt == "PNG" else "image/jpeg")
    except Exception:
        pass
    return raw, mime


def _probe_image_size(raw: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image as PILImage

        with open_bounded_image(raw, image_module=PILImage) as img:
            return int(img.size[0]), int(img.size[1])
    except Exception:
        return None


def _validate_materialized_image(raw: bytes) -> tuple[int, int]:
    """Validate a wire image header before any passthrough, cache, or resize."""
    try:
        from PIL import Image as PILImage
    except ImportError as exc:
        raise ImageDecodeBoundsError("Pillow is required to validate image bytes") from exc
    try:
        with open_bounded_image(raw, image_module=PILImage) as image:
            return int(image.size[0]), int(image.size[1])
    except ImageDecodeBoundsError:
        raise
    except (OSError, SyntaxError, ValueError) as exc:
        raise ImageDecodeBoundsError(
            f"image header could not be validated safely: {type(exc).__name__}"
        ) from exc


def _decode_data_uri(uri: str) -> tuple[bytes, str] | None:
    match = _DATA_IMAGE_URI_RE.fullmatch(uri.strip())
    if match is None:
        return None
    mime = match.group(1).lower()
    payload = match.group(2)
    try:
        return base64.b64decode(payload, validate=False), mime
    except Exception:
        return None


def _msg_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _clone_part_with_text(part: Any, text: str) -> Any:
    if isinstance(part, Mapping):
        cloned = dict(part)
        cloned["text"] = text
        return cloned
    model_copy = getattr(part, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"text": text})
        private = getattr(part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return part


def _default_make_text_part(sample_message: Any, text: str) -> Any:
    return {"type": "text", "text": text}


def _default_make_image_part(
    sample_message: Any,
    original_part: Any,
    data_url: str,
    *,
    image_id: str | None = None,
) -> Any:
    if isinstance(original_part, Mapping):
        img_obj = original_part.get("image_url")
        updated_img = dict(img_obj) if isinstance(img_obj, Mapping) else {}
        updated_img["url"] = data_url
        if image_id and "id" not in updated_img:
            updated_img["id"] = image_id
        cloned = dict(original_part)
        cloned["type"] = "image_url"
        cloned["image_url"] = updated_img
        return cloned
    model_copy = getattr(original_part, "model_copy", None)
    inner = getattr(original_part, "image_url", None)
    inner_copy = getattr(inner, "model_copy", None) if inner is not None else None
    if callable(model_copy) and callable(inner_copy):
        updated_inner = inner_copy(update={"url": data_url})
        cloned = model_copy(update={"image_url": updated_inner})
        private = getattr(original_part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    entry: dict[str, Any] = {"url": data_url}
    if image_id:
        entry["id"] = image_id
    return {"type": "image_url", "image_url": entry}


def _clone_message_content(message: Any, content: Any) -> Any:
    if isinstance(message, Mapping):
        cloned = dict(message)
        cloned["content"] = content
        return cloned
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"content": content})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


clone_part_with_text = _clone_part_with_text
clone_message_content = _clone_message_content


def _extract_image_part_info(
    part: Any,
    registry: DeferredImageRegistry | None,
) -> tuple[bool, str, DeferredImagePlaceholder | None, str]:
    """Identify an image content part and return ``(is_image, url, placeholder, description)``."""
    if isinstance(part, DeferredImagePlaceholder):
        return True, part.uri, part, part.description
    if _msg_attr(part, "type") != "image_url":
        return False, "", None, ""
    image_url = _msg_attr(part, "image_url")
    if isinstance(image_url, str):
        url = image_url
        desc = str(_msg_attr(part, "description", "") or _msg_attr(part, "caption", "") or "")
    else:
        url = str(_msg_attr(image_url, "url", "") or "")
        desc = str(
            _msg_attr(part, "description", "")
            or _msg_attr(part, "caption", "")
            or _msg_attr(image_url, "description", "")
            or _msg_attr(image_url, "caption", "")
            or ""
        )
    placeholder = None
    if url.startswith(DEFERRED_IMAGE_URI_PREFIX) and registry is not None:
        placeholder = registry.get(url)
        if placeholder is not None and not desc:
            desc = placeholder.description
    return True, url, placeholder, desc


def _materialize_retained_image(
    *,
    url: str,
    placeholder: DeferredImagePlaceholder | None,
    max_edge: int,
    use_cache: bool,
    downscaler: Callable[[bytes, int], tuple[bytes, str]] = downscale_image_bytes,
    cache: VisualByteCache | None = None,
) -> tuple[str, int, int, int, bool, bool, bool] | None:
    """Materialize one retained image at ``max_edge`` (0 = no downscale).

    ``None`` means the bytes failed header validation and must be replaced by a
    text caption; unsafe originals are never returned to the model wire.
    """
    active_cache = _LAYERED_ENCODE_CACHE if cache is None else cache
    did_lazy_load = False
    raw: bytes | None = None
    mime = "image/jpeg"
    known_dims: tuple[int, int] | None = None
    original_data_url: str | None = None

    if placeholder is not None:
        raw = placeholder.load_bytes()
        did_lazy_load = True
        mime = placeholder.mime_type or mime
        if (
            type(placeholder.width) is int
            and type(placeholder.height) is int
            and placeholder.width > 0
            and placeholder.height > 0
        ):
            known_dims = (placeholder.width, placeholder.height)
    else:
        decoded = _decode_data_uri(url)
        if decoded is None:
            est_edge = max_edge if max_edge > 0 else DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
            return url, est_edge, est_edge, len(url.encode("utf-8")), False, False, False
        raw, mime = decoded
        original_data_url = url

    try:
        header_dims = _validate_materialized_image(raw)
    except ImageDecodeBoundsError:
        return None
    known_dims = header_dims

    if max_edge <= 0 or (known_dims is not None and max(known_dims) <= max_edge):
        if original_data_url is not None:
            return original_data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load
        encoded_b64 = base64.b64encode(raw).decode("ascii")
        data_url = f"data:{mime};base64,{encoded_b64}"
        return data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load

    digest_key = (hashlib.sha256(raw).hexdigest(), max_edge)
    if use_cache:
        cached = active_cache.get(digest_key)
        if cached is not None:
            active_cache.move_to_end(digest_key)
            c_url, c_w, c_h, c_bytes = cached
            return c_url, c_w, c_h, c_bytes, False, False, did_lazy_load

    scaled_bytes, scaled_mime = downscaler(raw, max_edge)
    did_pil_encode = scaled_bytes is not raw
    if did_pil_encode:
        try:
            scaled_dims = _validate_materialized_image(scaled_bytes)
        except ImageDecodeBoundsError:
            return None
    else:
        scaled_dims = known_dims
    if not did_pil_encode and original_data_url is not None:
        result = (original_data_url, known_dims[0], known_dims[1], len(raw))
    else:
        encoded_b64 = base64.b64encode(scaled_bytes).decode("ascii")
        result = (
            f"data:{scaled_mime};base64,{encoded_b64}",
            scaled_dims[0],
            scaled_dims[1],
            len(scaled_bytes),
        )

    if use_cache:
        active_cache[digest_key] = result

    return result[0], result[1], result[2], result[3], True, did_pil_encode, did_lazy_load


@dataclass(frozen=True, slots=True)
class _PlannedImageSlot:
    msg_index: int
    part_index: int
    slot_in_message: int
    url: str
    placeholder: DeferredImagePlaceholder | None
    description: str
    tier: str  # "hd" | "thumbnail" | "evicted" | "passthrough"
    max_edge: int


def apply_layered_image_budget(
    messages: Sequence[Any],
    *,
    policy: LayeredImageBudgetPolicy | Mapping[str, Any] | bool | None = None,
    registry: DeferredImageRegistry | None = None,
    use_cache: bool = True,
    downscaler: Callable[[bytes, int], tuple[bytes, str]] = downscale_image_bytes,
    cache: VisualByteCache | None = None,
    make_text_part: Callable[[Any, str], Any] | None = None,
    make_image_part: Callable[..., Any] | None = None,
) -> tuple[list[Any], LayeredImageBudgetStats]:
    """Apply copy-on-write tiered resolution decay, VLM caption stripping, and lazy encoding.

    Never mutates ``messages`` or any contained message/part objects.
    Evicted images beyond the visual quota are NEVER loaded, decoded, resized,
    or Base64-encoded (0 PIL encode calls).
    """
    if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)) or not messages:
        return list(messages) if isinstance(messages, Sequence) and not isinstance(messages, (str, bytes)) else [], LayeredImageBudgetStats()

    resolved_policy = parse_layered_image_budget_policy(policy, strict=False)
    active_registry = registry if registry is not None else _ACTIVE_DEFERRED_IMAGE_REGISTRY.get()
    text_factory = make_text_part or _default_make_text_part
    image_factory = make_image_part or _default_make_image_part

    discovered: list[tuple[int, int, int, str, DeferredImagePlaceholder | None, str]] = []
    has_deferred = False
    for msg_index, message in enumerate(messages):
        if _msg_attr(message, "role") == "system":
            continue
        content = _msg_attr(message, "content")
        if not isinstance(content, list):
            continue
        slot_in_msg = 0
        for part_index, part in enumerate(content):
            is_img, url, placeholder, desc = _extract_image_part_info(part, active_registry)
            if not is_img:
                continue
            if placeholder is not None:
                has_deferred = True
            discovered.append((msg_index, part_index, slot_in_msg, url, placeholder, desc))
            slot_in_msg += 1

    if not discovered:
        return list(messages), LayeredImageBudgetStats()

    if not resolved_policy.enabled and not has_deferred:
        return list(messages), LayeredImageBudgetStats(total_images=len(discovered))

    total_images = len(discovered)
    by_message: dict[int, list[_PlannedImageSlot]] = {}
    hd_count = 0
    thumb_count = 0
    evicted_count = 0
    lazy_loads_skipped = 0

    for order_idx, (msg_index, part_index, slot_in_msg, url, placeholder, desc) in enumerate(discovered):
        recency_rank = total_images - order_idx
        if not resolved_policy.enabled:
            tier = "passthrough"
            max_edge = 0
        elif recency_rank <= resolved_policy.active_image_limit:
            tier = "hd"
            max_edge = resolved_policy.active_max_edge
            hd_count += 1
        elif recency_rank <= resolved_policy.total_image_limit:
            tier = "thumbnail"
            max_edge = resolved_policy.thumbnail_max_edge
            thumb_count += 1
        else:
            tier = "evicted"
            max_edge = 0
            evicted_count += 1
            if placeholder is not None:
                lazy_loads_skipped += 1
        by_message.setdefault(msg_index, []).append(
            _PlannedImageSlot(
                msg_index=msg_index,
                part_index=part_index,
                slot_in_message=slot_in_msg,
                url=url,
                placeholder=placeholder,
                description=desc,
                tier=tier,
                max_edge=max_edge,
            )
        )

    projected = list(messages)
    captions_stripped = 0
    captions_restored = 0
    pil_downscale_calls = 0
    pil_encode_calls = 0
    lazy_loads_performed = 0
    output_image_bytes = 0
    estimated_tokens_after = 0
    any_changed = False

    for msg_index, msg_slots in by_message.items():
        message = messages[msg_index]
        content = _msg_attr(message, "content")
        assert isinstance(content, list)
        slot_by_part_index = {slot.part_index: slot for slot in msg_slots}
        evicted_slot_indices = frozenset(
            slot.slot_in_message for slot in msg_slots if slot.tier == "evicted"
        )
        evicted_slots = [slot for slot in msg_slots if slot.tier == "evicted"]
        kept_slots = [slot for slot in msg_slots if slot.tier != "evicted"]

        inline_placeholder_count = 0
        for part in content:
            if _msg_attr(part, "type") == "text":
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str):
                    inline_placeholder_count += len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))

        new_parts: list[Any] = []
        msg_changed = False
        inline_cursor = 0

        for part_index, part in enumerate(content):
            slot = slot_by_part_index.get(part_index)
            if slot is not None:
                if slot.tier == "evicted":
                    msg_changed = True
                    continue
                materialized = _materialize_retained_image(
                    url=slot.url,
                    placeholder=slot.placeholder,
                    max_edge=slot.max_edge,
                    use_cache=use_cache,
                    downscaler=downscaler,
                    cache=cache,
                )
                if materialized is None:
                    if slot.tier == "hd":
                        hd_count = max(0, hd_count - 1)
                    elif slot.tier == "thumbnail":
                        thumb_count = max(0, thumb_count - 1)
                    evicted_count += 1
                    new_parts.append(
                        text_factory(message, format_evicted_image_caption(slot.description))
                    )
                    msg_changed = True
                    continue
                (
                    materialized_url,
                    out_w,
                    out_h,
                    out_bytes,
                    did_downscale,
                    did_encode,
                    did_lazy,
                ) = materialized
                if did_downscale:
                    pil_downscale_calls += 1
                if did_encode:
                    pil_encode_calls += 1
                if did_lazy:
                    lazy_loads_performed += 1
                output_image_bytes += out_bytes
                estimated_tokens_after += estimate_visual_tokens(out_w, out_h)

                if slot.placeholder is not None or materialized_url != slot.url:
                    image_id = slot.placeholder.image_id if slot.placeholder is not None else None
                    new_parts.append(image_factory(message, part, materialized_url, image_id=image_id))
                    msg_changed = True
                else:
                    new_parts.append(part)
                continue

            if (
                resolved_policy.enabled
                and resolved_policy.strip_redundant_vlm_captions
                and kept_slots
                and _msg_attr(part, "type") == "text"
            ):
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str):
                    local_matches = len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))
                    if local_matches:
                        local_keep = frozenset(
                            local_idx
                            for local_idx in range(local_matches)
                            if (inline_cursor + local_idx) in evicted_slot_indices
                            or (inline_cursor + local_idx) >= len(msg_slots)
                        )
                        inline_cursor += local_matches
                        cleaned_text, stripped_here = strip_redundant_image_captions(
                            part_text, keep_indices=local_keep,
                        )
                        if stripped_here:
                            captions_stripped += stripped_here
                            msg_changed = True
                            if cleaned_text:
                                new_parts.append(_clone_part_with_text(part, cleaned_text))
                            continue
            new_parts.append(part)

        if evicted_slots:
            retained_inline_for_evicted = sum(
                1 for idx in range(inline_placeholder_count) if idx in evicted_slot_indices
            )
            if retained_inline_for_evicted >= len(evicted_slots):
                captions_restored += len(evicted_slots)
            else:
                captions_restored += retained_inline_for_evicted
                missing_slots = [
                    slot
                    for slot in evicted_slots
                    if slot.slot_in_message >= inline_placeholder_count
                ]
                if not missing_slots:
                    missing_slots = evicted_slots[retained_inline_for_evicted:]
                restored_lines = [format_evicted_image_caption(slot.description) for slot in missing_slots]
                if restored_lines:
                    restored_block = "\n".join(restored_lines)
                    captions_restored += len(restored_lines)
                    merged = False
                    for idx in range(len(new_parts) - 1, -1, -1):
                        if _msg_attr(new_parts[idx], "type") == "text":
                            existing_text = str(_msg_attr(new_parts[idx], "text") or "")
                            combined = f"{existing_text}\n{restored_block}" if existing_text.strip() else restored_block
                            new_parts[idx] = _clone_part_with_text(new_parts[idx], combined)
                            merged = True
                            break
                    if not merged:
                        new_parts.insert(0, text_factory(message, restored_block))
                    msg_changed = True

        if not new_parts:
            fallback_text = (
                "\n".join(format_evicted_image_caption(s.description) for s in evicted_slots)
                if evicted_slots
                else "[图片]"
            )
            new_parts.append(text_factory(message, fallback_text))
            msg_changed = True

        if msg_changed:
            projected[msg_index] = _clone_message_content(message, new_parts)
            any_changed = True

    stats = LayeredImageBudgetStats(
        total_images=total_images,
        hd_images=hd_count,
        thumbnail_images=thumb_count,
        evicted_images=evicted_count,
        captions_stripped=captions_stripped,
        captions_restored=captions_restored,
        pil_downscale_calls=pil_downscale_calls,
        pil_encode_calls=pil_encode_calls,
        evicted_pil_encode_calls=0,
        lazy_loads_performed=lazy_loads_performed,
        lazy_loads_skipped=lazy_loads_skipped,
        output_image_bytes=output_image_bytes,
        estimated_tokens_after=estimated_tokens_after,
        changed=any_changed,
    )
    return projected, stats


__all__ = [
    "DEFAULT_BYTES_PER_ESTIMATE_UNIT",
    "DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT",
    "DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE",
    "DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT",
    "DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE",
    "DEFAULT_MAX_INLINE_BYTES",
    "DEFAULT_MAX_INLINE_IMAGES",
    "DEFAULT_PER_IMAGE_BASE_ESTIMATE",
    "DEFERRED_IMAGE_URI_PREFIX",
    "DeferredImagePlaceholder",
    "DeferredImageRegistry",
    "ImageHistoryBudgetPolicy",
    "LayeredImageBudgetPolicy",
    "LayeredImageBudgetStats",
    "MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE",
    "MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE",
    "MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE",
    "MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE",
    "VISUAL_BYTE_CACHE_MAX_BYTES",
    "VisualByteCache",
    "_ACTIVE_DEFERRED_IMAGE_REGISTRY",
    "_LAYERED_ENCODE_CACHE",
    "active_layered_image_budget_policy",
    "apply_layered_image_budget",
    "clear_visual_byte_cache",
    "clone_message_content",
    "clone_part_with_text",
    "deferred_image_scope",
    "downscale_image_bytes",
    "estimate_inline_image_weight",
    "estimate_visual_tokens",
    "format_evicted_image_caption",
    "parse_layered_image_budget_policy",
    "rendered_image_bytes",
    "resize_visual_byte_cache_mb",
    "select_inline_image_indices",
    "strip_redundant_image_captions",
    "visual_byte_cache_stats",
]
