"""Pure-domain Epoch Checkpoint Batch Freezing for KV-Cache-preserving wire projection.

Replaces turn-by-turn in-place history rewriting (which destroys 100K+ token
KV-Cache prefixes every turn for ~2-10 KB of local savings) with monotonic
Epoch watermarks:

1. **Tool Result Epoch Watermark**:
   Completed tool outputs in ``[0, tool_epoch_end)`` stay deterministically
   folded identically across every turn. Newly completed tool outputs in
   ``[tool_epoch_end, N)`` remain strictly append-only (byte-identical) until
   accumulated unfrozen condensable tool output crosses ``min_batch_chars``
   (default 24,000 chars) or ``min_batch_items`` (default 6 items), at which
   point ``tool_epoch_end`` advances once in a single batch checkpoint.

2. **Image Budget Epoch Watermark**:
   Historical images in ``[0, image_epoch_end)`` are frozen once at a
   checkpoint (uniformly evicted to captions independent of future turns).
   Newly appended messages in ``[image_epoch_end, N)`` remain strictly
   append-only (uniformly encoded once without turn-by-turn thumbnail
   rewrites) until unfrozen images exceed ``total_image_limit`` across at
   least 2 historical image messages, at which point ``image_epoch_end``
   advances once in a single batch checkpoint leaving ``retain_tail_images``
   fresh images in the live epoch.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import hashlib
import json
from typing import Any


DEFAULT_TOOL_EPOCH_MIN_CHARS = 24_000
DEFAULT_TOOL_EPOCH_MIN_ITEMS = 6
DEFAULT_IMAGE_EPOCH_HYSTERESIS = 6
WIRE_EPOCH_METADATA_NS = "wire_epoch:v1:"


def epoch_prefix_digest(fingerprints: Sequence[str], up_to: int) -> str:
    """Compute a deterministic SHA-256 digest over ``fingerprints[:up_to]``."""
    end = max(0, min(len(fingerprints), int(up_to)))
    if end == 0:
        return ""
    hasher = hashlib.sha256()
    for fp in fingerprints[:end]:
        hasher.update(fp.encode("utf-8", errors="replace"))
        hasher.update(b"\x1f")
    return hasher.hexdigest()[:32]


@dataclass
class WireEpochWatermark:
    """Per-session monotonic compaction watermarks for tool folding and images."""

    tool_epoch_end: int = 0
    tool_epoch_prefix_hash: str = ""
    image_epoch_end: int = 0
    image_epoch_prefix_hash: str = ""
    tool_epoch_advances: int = 0
    image_epoch_advances: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_epoch_end": int(self.tool_epoch_end),
            "tool_epoch_prefix_hash": str(self.tool_epoch_prefix_hash or ""),
            "image_epoch_end": int(self.image_epoch_end),
            "image_epoch_prefix_hash": str(self.image_epoch_prefix_hash or ""),
            "tool_epoch_advances": int(self.tool_epoch_advances),
            "image_epoch_advances": int(self.image_epoch_advances),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "WireEpochWatermark":
        if not isinstance(data, dict):
            return cls()
        def _nonneg_int(key: str) -> int:
            raw = data.get(key, 0)
            return raw if type(raw) is int and raw >= 0 else 0

        return cls(
            tool_epoch_end=_nonneg_int("tool_epoch_end"),
            tool_epoch_prefix_hash=str(data.get("tool_epoch_prefix_hash") or "")[:64],
            image_epoch_end=_nonneg_int("image_epoch_end"),
            image_epoch_prefix_hash=str(data.get("image_epoch_prefix_hash") or "")[:64],
            tool_epoch_advances=_nonneg_int("tool_epoch_advances"),
            image_epoch_advances=_nonneg_int("image_epoch_advances"),
        )

    def encode_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))


def resolve_tool_epoch_boundary(
    completed_fingerprints: Sequence[str],
    *,
    candidate_indices_and_chars: Sequence[tuple[int, int]],
    watermark: WireEpochWatermark,
    min_batch_chars: int = DEFAULT_TOOL_EPOCH_MIN_CHARS,
    min_batch_items: int = DEFAULT_TOOL_EPOCH_MIN_ITEMS,
) -> tuple[int, bool]:
    """Return ``(freeze_end_exclusive, advanced)`` for completed-turn tool condensation.

    - Only tool messages at index ``< freeze_end_exclusive`` are folded.
    - Existing frozen range ``[0, watermark.tool_epoch_end)`` is verified via
      prefix hash so session resets/rebases cleanly restart at 0.
    - When both ``min_batch_chars <= 0`` and ``min_batch_items <= 0``, behaves
      as immediate per-turn condensation (``freeze_end = len(completed_fingerprints)``).
    """
    total = len(completed_fingerprints)
    if total == 0:
        changed = bool(watermark.tool_epoch_end or watermark.tool_epoch_prefix_hash)
        watermark.tool_epoch_end = 0
        watermark.tool_epoch_prefix_hash = ""
        return 0, changed

    if min_batch_chars <= 0 and min_batch_items <= 0:
        return total, False

    cur_end = watermark.tool_epoch_end
    reset_occurred = False
    if cur_end > 0:
        if (
            cur_end > total
            or epoch_prefix_digest(completed_fingerprints, cur_end) != watermark.tool_epoch_prefix_hash
        ):
            cur_end = 0
            watermark.tool_epoch_end = 0
            watermark.tool_epoch_prefix_hash = ""
            reset_occurred = True

    unfrozen_items = 0
    unfrozen_chars = 0
    for idx, chars in candidate_indices_and_chars:
        if idx >= cur_end:
            unfrozen_items += 1
            unfrozen_chars += max(0, int(chars))

    should_advance = (
        (min_batch_chars > 0 and unfrozen_chars >= min_batch_chars)
        or (min_batch_items > 0 and unfrozen_items >= min_batch_items)
    )
    if should_advance:
        watermark.tool_epoch_end = total
        watermark.tool_epoch_prefix_hash = epoch_prefix_digest(completed_fingerprints, total)
        watermark.tool_epoch_advances += 1
        return total, True
    return cur_end, reset_occurred


def resolve_image_epoch_boundary(
    message_fingerprints: Sequence[str],
    *,
    image_counts_per_msg: Sequence[int],
    total_image_limit: int,
    watermark: WireEpochWatermark,
    hysteresis: int = DEFAULT_IMAGE_EPOCH_HYSTERESIS,
    retain_tail_images: int | None = None,
    max_freeze_end: int | None = None,
) -> tuple[int, bool]:
    """Return ``(image_freeze_end_exclusive, changed)`` for historical image epochs.

    Messages at index ``< image_freeze_end_exclusive`` are frozen once to caption
    placeholders (independent of future messages). Messages at index
    ``>= image_freeze_end_exclusive`` remain strictly append-only until their
    cumulative image count exceeds ``total_image_limit`` (strictly honoring the
    configured limit without overflowing upstream provider budgets), then batch-
    freezes older turns down to ``retain_tail_images`` while guaranteeing at
    least the most recent historical image message stays in the live tail.
    """
    total = len(message_fingerprints)
    if total == 0 or len(image_counts_per_msg) != total:
        changed = bool(watermark.image_epoch_end or watermark.image_epoch_prefix_hash)
        watermark.image_epoch_end = 0
        watermark.image_epoch_prefix_hash = ""
        return 0, changed

    limit = max(0, int(total_image_limit))
    cap_end = total if max_freeze_end is None else max(0, min(total, int(max_freeze_end)))

    cur_end = watermark.image_epoch_end
    reset_occurred = False
    if cur_end > 0:
        if (
            cur_end > cap_end
            or epoch_prefix_digest(message_fingerprints, cur_end) != watermark.image_epoch_prefix_hash
        ):
            cur_end = 0
            watermark.image_epoch_end = 0
            watermark.image_epoch_prefix_hash = ""
            reset_occurred = True

    unfrozen_images = sum(max(0, int(c)) for c in image_counts_per_msg[cur_end:])
    unfrozen_hist_img_msgs = sum(1 for c in image_counts_per_msg[cur_end:cap_end] if int(c) > 0)
    if unfrozen_images <= limit or unfrozen_hist_img_msgs < 2:
        return cur_end, reset_occurred

    keep_images = (
        max(1, limit - max(1, int(hysteresis)))
        if retain_tail_images is None
        else max(0, int(retain_tail_images))
    )
    tail_images = 0
    kept_img_msgs = 0
    new_end = cap_end
    for idx in range(total - 1, cur_end - 1, -1):
        count = max(0, int(image_counts_per_msg[idx]))
        if count > 0 and idx < cap_end:
            if kept_img_msgs > 0 and tail_images + count > keep_images:
                new_end = idx + 1
                break
            tail_images += count
            kept_img_msgs += 1
            new_end = idx
        elif idx < cap_end:
            new_end = idx
        else:
            tail_images += count

    new_end = max(cur_end, min(cap_end, new_end))
    if new_end <= cur_end:
        return cur_end, reset_occurred

    watermark.image_epoch_end = new_end
    watermark.image_epoch_prefix_hash = epoch_prefix_digest(message_fingerprints, new_end)
    watermark.image_epoch_advances += 1
    return new_end, True


__all__ = [
    "DEFAULT_IMAGE_EPOCH_HYSTERESIS",
    "DEFAULT_TOOL_EPOCH_MIN_CHARS",
    "DEFAULT_TOOL_EPOCH_MIN_ITEMS",
    "WIRE_EPOCH_METADATA_NS",
    "WireEpochWatermark",
    "epoch_prefix_digest",
    "resolve_image_epoch_boundary",
    "resolve_tool_epoch_boundary",
]
