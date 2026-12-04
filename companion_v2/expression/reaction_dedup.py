"""Multi-tier caption-safe perceptual deduplication engine for reaction stickers.

Zero third-party runtime dependencies beyond Pillow (already required by the host),
with optional NumPy acceleration and a deterministic pure-Python fallback.

Cascade summary:
  - Tier 0: Exact SHA-256 across all catalog buckets (enabled, awaiting_confirmation,
            disabled) and active dedup tombstones.
  - Tier 1: Alpha-normalized dual 64-bit perceptual hashes (32x32 DCT pHash +
            9x8 gradient dHash) with aspect-ratio gating and 3-keyframe median
            hashing for animated GIF/WebP/APNG stickers.
  - Tier 2: Caption-safe 64x64 RGB tile verifier (global MAE, 8x8-tile
            max_block_mae, full NCC, and center-70% NCC) that separates true
            visual duplicates (QQ JPEG re-compression, PNG/WebP/JPG transcoding,
            resizes) from caption-edited meme variants ("同底图换字表情包") by >20x.
  - Animated protection: An animated sticker is never silently dropped because of
            a static image match; it is surfaced as a soft match instead.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
import math
import zlib

from PIL import Image, ImageOps

try:
    import numpy as _NP
except Exception:  # pragma: no cover - optional acceleration
    _NP = None


DEDUP_MODES = ("perceptual", "exact_only")
DEFAULT_DEDUP_MODE = "perceptual"

THUMB_SIZE = 64
TILE_GRID = 8
TILE_SIZE = THUMB_SIZE // TILE_GRID  # 8x8 pixels per tile
THUMB_RAW_BYTES = THUMB_SIZE * THUMB_SIZE * 3
THUMB_ZLIB_MAGIC = b"Z64\x00"
MIN_PERCEPTUAL_SIDE = 8

# Tier 1 / Tier 2 calibrated thresholds
HARD_PHASH_MAX = 6
HARD_DHASH_MAX = 6
HARD_ASPECT_RATIO_MAX = 1.08
HARD_MAE_MAX = 0.025
HARD_MAX_BLOCK_MAE_MAX = 0.055
HARD_NCC_MIN = 0.985

TIER1_HARD_CANDIDATE_MAX = 10
SOFT_PHASH_MAX = 12
SOFT_DHASH_MAX = 12
SOFT_RECALL_MAX = 14
SOFT_ASPECT_RATIO_MAX = 1.25
SOFT_NCC_MIN = 0.85
SOFT_CENTER_NCC_MIN = 0.85
SOFT_CAPTION_MAE_MAX = 0.14
SOFT_CAPTION_NCC_MIN = 0.70

# Tombstone TTL policy (seconds)
TOMBSTONE_TTL_VLM_REJECTED = 30 * 86400
TOMBSTONE_TTL_MANUAL_REJECT = 180 * 86400
TOMBSTONE_TTL_MANUAL_DELETE = 180 * 86400
TOMBSTONE_REASONS = frozenset({"manual_reject", "manual_delete", "vlm_rejected"})

SIMILAR_KIND_LABELS = {
    "animated_replaces_static": "动图版本可替换静图",
    "static_matches_animated": "与库内动图首帧相似",
    "caption_variant": "疑似同底图换字变体",
    "similar_visual": "疑似视觉相似",
}

_METADATA_FIELDS = ("name", "description", "visible_text", "tags", "emotions", "intents")


def _build_dct8_basis() -> tuple[tuple[float, ...], ...]:
    """Precompute the first 8 rows of the orthonormal 32-point DCT-II basis."""
    n = 32
    rows: list[tuple[float, ...]] = []
    for u in range(8):
        scale = math.sqrt(1.0 / n) if u == 0 else math.sqrt(2.0 / n)
        rows.append(tuple(scale * math.cos(((2 * x + 1) * u * math.pi) / (2.0 * n)) for x in range(n)))
    return tuple(rows)


_DCT8_BASIS_PY = _build_dct8_basis()
_DCT8_BASIS_NP = _NP.asarray(_DCT8_BASIS_PY, dtype=_NP.float64) if _NP is not None else None


def parse_hash64(value: int | str) -> int:
    """Parse a 64-bit unsigned perceptual hash from int or 16-char hex string."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value & ((1 << 64) - 1)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned.startswith("0x"):
            cleaned = cleaned[2:]
        return int(cleaned, 16) & ((1 << 64) - 1)
    raise ValueError("invalid 64-bit hash value")


def format_hash64(value: int | str) -> str:
    """Format a 64-bit unsigned perceptual hash as a 16-char lowercase hex string."""
    return f"{parse_hash64(value):016x}"


def hamming_distance(left: int | str, right: int | str) -> int:
    """Return Hamming distance (0..64) between two 64-bit perceptual hashes."""
    return (parse_hash64(left) ^ parse_hash64(right)).bit_count()


def encode_thumb64(raw_rgb: bytes) -> bytes:
    """Losslessly compress a 64x64x3 RGB buffer (~12KB -> ~1.5-4KB)."""
    raw = bytes(raw_rgb)
    if len(raw) != THUMB_RAW_BYTES:
        raise ValueError(f"expected {THUMB_RAW_BYTES} raw RGB bytes, got {len(raw)}")
    return THUMB_ZLIB_MAGIC + zlib.compress(raw, level=6)


def decode_thumb64(blob: bytes | bytearray | memoryview) -> bytes:
    """Decode either compressed (Z64\\0) or raw 64x64x3 RGB thumbnail bytes."""
    raw = bytes(blob)
    if raw.startswith(THUMB_ZLIB_MAGIC):
        decompressed = zlib.decompress(raw[len(THUMB_ZLIB_MAGIC):])
        if len(decompressed) != THUMB_RAW_BYTES:
            raise ValueError("corrupted compressed thumb64 payload")
        return decompressed
    if len(raw) == THUMB_RAW_BYTES:
        return raw
    raise ValueError("invalid thumb64 payload length")


def _sample_three(items):
    """Deterministically sample up to 3 keyframes: first, middle, last."""
    n = len(items)
    if n <= 0:
        return ()
    if n == 1:
        return (items[0],)
    if n == 2:
        return (items[0], items[1])
    return (items[0], items[n // 2], items[-1])


def _composite_white_rgb(image: Image.Image) -> Image.Image:
    """Composite any alpha/transparency onto pure white so PNG/WebP match white-bg JPEG."""
    try:
        image = ImageOps.exif_transpose(image)
    except Exception:
        pass
    has_alpha = (
        "A" in image.getbands()
        or image.mode in ("RGBA", "LA", "PA", "RGBa")
        or (image.mode == "P" and "transparency" in image.info)
        or "transparency" in image.info
    )
    if has_alpha:
        rgba = image.convert("RGBA")
        white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white_bg, rgba).convert("RGB")
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def _compute_phash_numpy(gray32_bytes: bytes) -> int:
    arr = _NP.frombuffer(gray32_bytes, dtype=_NP.uint8).reshape((32, 32)).astype(_NP.float64)
    dct8 = _DCT8_BASIS_NP @ arr @ _DCT8_BASIS_NP.T
    flat = dct8.reshape(64).tolist()
    ac_sorted = sorted(flat[1:])
    median = ac_sorted[31]  # exact middle of 63 AC coefficients
    bits = 0
    for idx in range(1, 64):
        if flat[idx] > median:
            bits |= 1 << idx
    return bits


def _compute_phash_python(gray32_bytes: bytes) -> int:
    basis = _DCT8_BASIS_PY
    # Row transform: tmp[u][col] = sum_row basis[u][row] * pixel[row][col]
    tmp = [[0.0] * 32 for _ in range(8)]
    for u in range(8):
        b_u = basis[u]
        out_u = tmp[u]
        for row in range(32):
            weight = b_u[row]
            row_offset = row * 32
            for col in range(32):
                out_u[col] += weight * gray32_bytes[row_offset + col]
    # Column transform: dct[u][v] = sum_col tmp[u][col] * basis[v][col]
    flat: list[float] = []
    for u in range(8):
        row_u = tmp[u]
        for v in range(8):
            b_v = basis[v]
            total = 0.0
            for col in range(32):
                total += row_u[col] * b_v[col]
            flat.append(total)
    ac_sorted = sorted(flat[1:])
    median = ac_sorted[31]
    bits = 0
    for idx in range(1, 64):
        if flat[idx] > median:
            bits |= 1 << idx
    return bits


def compute_phash(rgb_image: Image.Image) -> int:
    """Compute 64-bit 32x32 DCT perceptual hash from an RGB image."""
    gray = rgb_image.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
    raw = gray.tobytes()
    if _NP is not None and _DCT8_BASIS_NP is not None:
        return _compute_phash_numpy(raw)
    return _compute_phash_python(raw)


def compute_dhash(rgb_image: Image.Image) -> int:
    """Compute 64-bit 9x8 horizontal gradient difference hash from an RGB image."""
    gray = rgb_image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = gray.tobytes()
    bits = 0
    bit_index = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            if pixels[offset + col + 1] > pixels[offset + col]:
                bits |= 1 << bit_index
            bit_index += 1
    return bits


def compute_thumb64_rgb(rgb_image: Image.Image) -> bytes:
    """Compute compressed 64x64 RGB thumbnail used by the Tier 2 tile verifier."""
    thumb = rgb_image.resize((THUMB_SIZE, THUMB_SIZE), Image.Resampling.LANCZOS)
    if thumb.mode != "RGB":
        thumb = thumb.convert("RGB")
    return encode_thumb64(thumb.tobytes())


def _compare_thumbs_numpy(raw_a: bytes, raw_b: bytes) -> TileComparison:
    arr_a = _NP.frombuffer(raw_a, dtype=_NP.uint8).reshape((THUMB_SIZE, THUMB_SIZE, 3)).astype(_NP.float32) * (1.0 / 255.0)
    arr_b = _NP.frombuffer(raw_b, dtype=_NP.uint8).reshape((THUMB_SIZE, THUMB_SIZE, 3)).astype(_NP.float32) * (1.0 / 255.0)
    diff = _NP.abs(arr_a - arr_b)
    mae = float(diff.mean())
    blocks = diff.reshape((TILE_GRID, TILE_SIZE, TILE_GRID, TILE_SIZE, 3))
    max_block_mae = float(blocks.mean(axis=(1, 3, 4)).max())

    def _ncc(x, y, local_mae: float) -> float:
        xc = x - x.mean()
        yc = y - y.mean()
        denom = float(_NP.sqrt((xc * xc).sum() * (yc * yc).sum()))
        if denom < 1e-12:
            return 1.0 if local_mae <= 0.005 else 0.0
        val = float((xc * yc).sum()) / denom
        return max(-1.0, min(1.0, val))

    ncc = _ncc(arr_a, arr_b, mae)
    # Central ~70% crop (pixels 10..54 -> 44x44) catches framed variants cleanly.
    center_a = arr_a[10:54, 10:54, :]
    center_b = arr_b[10:54, 10:54, :]
    center_mae = float(_NP.abs(center_a - center_b).mean())
    center_ncc = _ncc(center_a, center_b, center_mae)
    return TileComparison(mae=mae, max_block_mae=max_block_mae, ncc=ncc, center_ncc=center_ncc)


def _compare_thumbs_python(raw_a: bytes, raw_b: bytes) -> TileComparison:
    inv = 1.0 / 255.0
    total_abs = 0.0
    sum_a = 0.0
    sum_b = 0.0
    tile_sums = [0.0] * (TILE_GRID * TILE_GRID)

    center_abs = 0.0
    center_sum_a = 0.0
    center_sum_b = 0.0
    center_count = 44 * 44 * 3

    idx = 0
    for y in range(THUMB_SIZE):
        ty = (y // TILE_SIZE) * TILE_GRID
        in_cy = 10 <= y < 54
        for x in range(THUMB_SIZE):
            tile_idx = ty + (x // TILE_SIZE)
            in_center = in_cy and (10 <= x < 54)
            tile_acc = 0.0
            for _ in range(3):
                va = raw_a[idx] * inv
                vb = raw_b[idx] * inv
                d = abs(va - vb)
                total_abs += d
                tile_acc += d
                sum_a += va
                sum_b += vb
                if in_center:
                    center_abs += d
                    center_sum_a += va
                    center_sum_b += vb
                idx += 1
            tile_sums[tile_idx] += tile_acc

    mae = total_abs / THUMB_RAW_BYTES
    tile_elems = TILE_SIZE * TILE_SIZE * 3
    max_block_mae = max(t / tile_elems for t in tile_sums)

    mean_a = sum_a / THUMB_RAW_BYTES
    mean_b = sum_b / THUMB_RAW_BYTES
    c_mean_a = center_sum_a / center_count
    c_mean_b = center_sum_b / center_count

    num = den_a = den_b = 0.0
    c_num = c_den_a = c_den_b = 0.0
    idx = 0
    for y in range(THUMB_SIZE):
        in_cy = 10 <= y < 54
        for x in range(THUMB_SIZE):
            in_center = in_cy and (10 <= x < 54)
            for _ in range(3):
                va = raw_a[idx] * inv
                vb = raw_b[idx] * inv
                da = va - mean_a
                db = vb - mean_b
                num += da * db
                den_a += da * da
                den_b += db * db
                if in_center:
                    cda = va - c_mean_a
                    cdb = vb - c_mean_b
                    c_num += cda * cdb
                    c_den_a += cda * cda
                    c_den_b += cdb * cdb
                idx += 1

    denom = math.sqrt(den_a * den_b)
    if denom < 1e-12:
        ncc = 1.0 if mae <= 0.005 else 0.0
    else:
        ncc = max(-1.0, min(1.0, num / denom))

    center_mae = center_abs / center_count
    c_denom = math.sqrt(c_den_a * c_den_b)
    if c_denom < 1e-12:
        center_ncc = 1.0 if center_mae <= 0.005 else 0.0
    else:
        center_ncc = max(-1.0, min(1.0, c_num / c_denom))

    return TileComparison(mae=mae, max_block_mae=max_block_mae, ncc=ncc, center_ncc=center_ncc)


@dataclass(frozen=True)
class TileComparison:
    mae: float
    max_block_mae: float
    ncc: float
    center_ncc: float


def compare_thumbs_rgb(blob_a: bytes, blob_b: bytes) -> TileComparison:
    """Compare two compressed/raw 64x64 RGB thumbnails across MAE, 8x8 tile max MAE, and NCC."""
    raw_a = decode_thumb64(blob_a)
    raw_b = decode_thumb64(blob_b)
    if _NP is not None:
        return _compare_thumbs_numpy(raw_a, raw_b)
    return _compare_thumbs_python(raw_a, raw_b)


@dataclass(frozen=True)
class ReactionFingerprint:
    sha256: str
    phash: int
    dhash: int
    thumb64_rgb: bytes
    aspect_ratio: float
    is_animated: bool = False
    keyframe_hashes: tuple[tuple[int, int], ...] = ()
    width: int = 0
    height: int = 0

    @property
    def phash_hex(self) -> str:
        return format_hash64(self.phash)

    @property
    def dhash_hex(self) -> str:
        return format_hash64(self.dhash)

    @property
    def fingerprint_key(self) -> str:
        return self.sha256

    @property
    def keyframe_hashes_json(self) -> str:
        if not self.keyframe_hashes:
            return "[]"
        payload = [{"phash": format_hash64(ph), "dhash": format_hash64(dh)} for ph, dh in self.keyframe_hashes]
        return json.dumps(payload, separators=(",", ":"))

    @classmethod
    def from_row(cls, row) -> "ReactionFingerprint":
        raw_kf = row["keyframe_hashes_json"] if "keyframe_hashes_json" in row.keys() else "[]"
        keyframe_hashes: list[tuple[int, int]] = []
        if isinstance(raw_kf, str) and raw_kf.strip():
            try:
                parsed = json.loads(raw_kf)
            except (TypeError, ValueError):
                parsed = []
            if isinstance(parsed, list):
                for entry in parsed:
                    if isinstance(entry, dict) and "phash" in entry and "dhash" in entry:
                        try:
                            keyframe_hashes.append((parse_hash64(entry["phash"]), parse_hash64(entry["dhash"])))
                        except ValueError:
                            continue
        aspect = float(row["aspect_ratio"]) if "aspect_ratio" in row.keys() and row["aspect_ratio"] else 1.0
        animated = bool(row["is_animated"]) if "is_animated" in row.keys() else False
        return cls(
            sha256=str(row["sha256"]),
            phash=parse_hash64(row["phash"]),
            dhash=parse_hash64(row["dhash"]),
            thumb64_rgb=bytes(row["thumb64_rgb"]),
            aspect_ratio=aspect if math.isfinite(aspect) and aspect > 0 else 1.0,
            is_animated=animated,
            keyframe_hashes=tuple(keyframe_hashes),
        )


@dataclass(frozen=True)
class DedupMatch:
    item_id: str | None
    title: str
    match_tier: str
    kind: str
    similarity: float
    phash_distance: int
    dhash_distance: int
    mae: float
    max_block_mae: float
    ncc: float
    is_hard: bool
    is_tombstone: bool = False
    tombstone_reason: str = ""
    fingerprint_key: str = ""

    def to_similar_entry(self) -> dict:
        return {
            "id": self.item_id or "",
            "title": self.title or "未命名",
            "similarity": round(self.similarity, 4),
            "kind": self.kind,
            "label": SIMILAR_KIND_LABELS.get(self.kind, "疑似相似"),
        }


@dataclass(frozen=True)
class DedupDecision:
    action: str  # "allow" | "skip_duplicate" | "skip_tombstone"
    match: DedupMatch | None
    similar_items: tuple[dict, ...]
    fingerprint: ReactionFingerprint


def compute_fingerprint_from_bytes(
    content: bytes,
    *,
    frame_contents: tuple[bytes, ...] | list[bytes] | None = None,
    sha256: str = "",
    is_animated: bool | None = None,
    width: int = 0,
    height: int = 0,
) -> ReactionFingerprint:
    """Compute a complete alpha-normalized perceptual fingerprint from raw image bytes."""
    raw = bytes(content)
    digest_hex = sha256 or hashlib.sha256(raw).hexdigest()

    if frame_contents:
        sampled_frames = _sample_three(tuple(frame_contents))
        kf_hashes: list[tuple[int, int]] = []
        primary_thumb: bytes | None = None
        w, h = int(width or 0), int(height or 0)
        for idx, frame_bytes in enumerate(sampled_frames):
            with Image.open(io.BytesIO(frame_bytes)) as frame_img:
                rgb = _composite_white_rgb(frame_img)
                if idx == 0:
                    if w <= 0 or h <= 0:
                        w, h = rgb.size
                    primary_thumb = compute_thumb64_rgb(rgb)
                kf_hashes.append((compute_phash(rgb), compute_dhash(rgb)))
        animated_flag = bool(is_animated) if is_animated is not None else len(frame_contents) > 1
        primary_ph, primary_dh = kf_hashes[0]
        aspect_ratio = (w / h) if (w > 0 and h > 0) else 1.0
        return ReactionFingerprint(
            sha256=digest_hex,
            phash=primary_ph,
            dhash=primary_dh,
            thumb64_rgb=primary_thumb or encode_thumb64(bytes(THUMB_RAW_BYTES)),
            aspect_ratio=aspect_ratio,
            is_animated=animated_flag,
            keyframe_hashes=tuple(kf_hashes) if animated_flag else (),
            width=w,
            height=h,
        )

    with Image.open(io.BytesIO(raw)) as img:
        n_frames = int(getattr(img, "n_frames", 1) or 1)
        container_animated = bool(getattr(img, "is_animated", False)) or n_frames > 1
        animated_flag = bool(is_animated) if is_animated is not None else container_animated
        if animated_flag and n_frames > 1:
            indices = sorted({0, n_frames // 2, n_frames - 1})
            kf_hashes = []
            primary_thumb = None
            w, h = int(width or 0), int(height or 0)
            for pos, frame_idx in enumerate(indices):
                img.seek(frame_idx)
                rgb = _composite_white_rgb(img)
                if pos == 0:
                    if w <= 0 or h <= 0:
                        w, h = rgb.size
                    primary_thumb = compute_thumb64_rgb(rgb)
                kf_hashes.append((compute_phash(rgb), compute_dhash(rgb)))
            primary_ph, primary_dh = kf_hashes[0]
            aspect_ratio = (w / h) if (w > 0 and h > 0) else 1.0
            return ReactionFingerprint(
                sha256=digest_hex,
                phash=primary_ph,
                dhash=primary_dh,
                thumb64_rgb=primary_thumb or encode_thumb64(bytes(THUMB_RAW_BYTES)),
                aspect_ratio=aspect_ratio,
                is_animated=True,
                keyframe_hashes=tuple(kf_hashes),
                width=w,
                height=h,
            )

        img.seek(0)
        rgb = _composite_white_rgb(img)
        w = int(width or rgb.width)
        h = int(height or rgb.height)
        aspect_ratio = (w / h) if (w > 0 and h > 0) else 1.0
        ph = compute_phash(rgb)
        dh = compute_dhash(rgb)
        thumb = compute_thumb64_rgb(rgb)
        return ReactionFingerprint(
            sha256=digest_hex,
            phash=ph,
            dhash=dh,
            thumb64_rgb=thumb,
            aspect_ratio=aspect_ratio,
            is_animated=animated_flag,
            keyframe_hashes=((ph, dh),) if animated_flag else (),
            width=w,
            height=h,
        )


def compute_fingerprint(captured) -> ReactionFingerprint:
    """Compute fingerprint from a CapturedImage or CapturedAnimation, reusing extracted frames."""
    descriptor = captured.descriptor
    frames = getattr(captured, "frames", None)
    if frames:
        frame_count = int(getattr(descriptor, "frame_count", len(frames)) or len(frames))
        is_animated = frame_count > 1 or len(frames) > 1
        return compute_fingerprint_from_bytes(
            captured.content,
            frame_contents=tuple(frame.content for frame in frames),
            sha256=descriptor.content_hash,
            is_animated=is_animated,
            width=descriptor.width,
            height=descriptor.height,
        )
    return compute_fingerprint_from_bytes(
        captured.content,
        sha256=descriptor.content_hash,
        is_animated=False,
        width=descriptor.width,
        height=descriptor.height,
    )


def _aspect_ratio_diff(left: float, right: float) -> float:
    a = left if left > 0 and math.isfinite(left) else 1.0
    b = right if right > 0 and math.isfinite(right) else 1.0
    return max(a / b, b / a)


def _keyframe_median_distances(
    left_frames: tuple[tuple[int, int], ...],
    right_frames: tuple[tuple[int, int], ...],
) -> tuple[int, int]:
    """Compare sampled keyframes (first/mid/last) and return median (pHash, dHash) distances."""
    na, nb = len(left_frames), len(right_frames)
    if na == nb:
        pairs = list(zip(left_frames, right_frames))
    else:
        pairs = [
            (left_frames[0], right_frames[0]),
            (left_frames[na // 2], right_frames[nb // 2]),
            (left_frames[-1], right_frames[-1]),
        ]
    ph_dists = sorted(hamming_distance(a[0], b[0]) for a, b in pairs)
    dh_dists = sorted(hamming_distance(a[1], b[1]) for a, b in pairs)
    mid = len(pairs) // 2
    return ph_dists[mid], dh_dists[mid]


def _compute_similarity_score(ph_dist: int, mae: float, ncc: float, center_ncc: float) -> float:
    corr = max(0.0, max(ncc, center_ncc))
    hash_sim = max(0.0, 1.0 - min(ph_dist, 32) / 32.0)
    mae_sim = max(0.0, 1.0 - min(mae, 1.0))
    return round(max(0.0, min(1.0, corr * 0.65 + hash_sim * 0.20 + mae_sim * 0.15)), 4)


def compare_fingerprints(
    candidate: ReactionFingerprint,
    target: ReactionFingerprint,
    *,
    target_item_id: str | None = None,
    target_title: str = "",
    is_tombstone: bool = False,
    tombstone_reason: str = "",
    fingerprint_key: str = "",
    allow_soft: bool = True,
) -> DedupMatch | None:
    """Compare two reaction fingerprints through Tier 0, Tier 1, and Tier 2."""
    # Tier 0: Exact SHA-256
    if candidate.sha256 and target.sha256 and candidate.sha256 == target.sha256:
        return DedupMatch(
            item_id=target_item_id,
            title=target_title,
            match_tier="tombstone_exact" if is_tombstone else "exact_sha256",
            kind="exact_bytes",
            similarity=1.0,
            phash_distance=0,
            dhash_distance=0,
            mae=0.0,
            max_block_mae=0.0,
            ncc=1.0,
            is_hard=True,
            is_tombstone=is_tombstone,
            tombstone_reason=tombstone_reason,
            fingerprint_key=fingerprint_key or target.fingerprint_key,
        )

    # Degenerate micro-images (< 8x8 px, e.g. 1x1/2x2 placeholders) lack spatial structure
    # for 9x8 dHash / 32x32 DCT perceptual matching; exact SHA-256 Tier 0 still applies above.
    if (
        (candidate.width > 0 and candidate.height > 0 and min(candidate.width, candidate.height) < MIN_PERCEPTUAL_SIDE)
        or (target.width > 0 and target.height > 0 and min(target.width, target.height) < MIN_PERCEPTUAL_SIDE)
    ):
        return None

    ar_diff = _aspect_ratio_diff(candidate.aspect_ratio, target.aspect_ratio)
    max_ar = SOFT_ASPECT_RATIO_MAX if (allow_soft and not is_tombstone) else HARD_ASPECT_RATIO_MAX
    if ar_diff > max_ar:
        return None

    # Tier 1: Perceptual hash recall (median keyframes for GIF vs GIF)
    if (
        candidate.is_animated
        and target.is_animated
        and candidate.keyframe_hashes
        and target.keyframe_hashes
    ):
        ph_dist, dh_dist = _keyframe_median_distances(candidate.keyframe_hashes, target.keyframe_hashes)
    else:
        ph_dist = hamming_distance(candidate.phash, target.phash)
        dh_dist = hamming_distance(candidate.dhash, target.dhash)

    recall_limit = SOFT_RECALL_MAX if (allow_soft and not is_tombstone) else TIER1_HARD_CANDIDATE_MAX
    if ph_dist > recall_limit and dh_dist > recall_limit:
        return None

    # Tier 2: Caption-safe 64x64 RGB tile verification
    tc = compare_thumbs_rgb(candidate.thumb64_rgb, target.thumb64_rgb)
    similarity = _compute_similarity_score(ph_dist, tc.mae, tc.ncc, tc.center_ncc)

    passes_hard = (
        ar_diff <= HARD_ASPECT_RATIO_MAX
        and ph_dist <= HARD_PHASH_MAX
        and dh_dist <= HARD_DHASH_MAX
        and tc.mae <= HARD_MAE_MAX
        and tc.max_block_mae <= HARD_MAX_BLOCK_MAE_MAX
        and tc.ncc >= HARD_NCC_MIN
    )

    # Animated vs static protection: never auto-drop an animated sticker due to a static match!
    if candidate.is_animated != target.is_animated:
        if is_tombstone or not allow_soft:
            return None
        if passes_hard or (
            ar_diff <= 1.15
            and (ph_dist <= TIER1_HARD_CANDIDATE_MAX or dh_dist <= TIER1_HARD_CANDIDATE_MAX)
            and (tc.ncc >= SOFT_NCC_MIN or tc.center_ncc >= SOFT_CENTER_NCC_MIN or tc.mae <= 0.08)
        ):
            kind = "animated_replaces_static" if candidate.is_animated else "static_matches_animated"
            return DedupMatch(
                item_id=target_item_id,
                title=target_title,
                match_tier="animated_vs_static",
                kind=kind,
                similarity=similarity,
                phash_distance=ph_dist,
                dhash_distance=dh_dist,
                mae=tc.mae,
                max_block_mae=tc.max_block_mae,
                ncc=tc.ncc,
                is_hard=False,
                is_tombstone=False,
                fingerprint_key=target.fingerprint_key,
            )
        return None

    if passes_hard:
        return DedupMatch(
            item_id=target_item_id,
            title=target_title,
            match_tier="tombstone_perceptual" if is_tombstone else "perceptual_hard",
            kind="exact_visual",
            similarity=similarity,
            phash_distance=ph_dist,
            dhash_distance=dh_dist,
            mae=tc.mae,
            max_block_mae=tc.max_block_mae,
            ncc=tc.ncc,
            is_hard=True,
            is_tombstone=is_tombstone,
            tombstone_reason=tombstone_reason,
            fingerprint_key=fingerprint_key or target.fingerprint_key,
        )

    if is_tombstone or not allow_soft:
        return None

    # Soft match check (catches caption-edited variants and lightly framed duplicates
    # without false-matching unrelated flat/solid-color images where NCC == 0).
    passes_soft = (
        (ph_dist <= SOFT_PHASH_MAX or dh_dist <= SOFT_DHASH_MAX)
        and (
            tc.ncc >= SOFT_NCC_MIN
            or tc.center_ncc >= SOFT_CENTER_NCC_MIN
            or (
                ph_dist <= TIER1_HARD_CANDIDATE_MAX
                and dh_dist <= TIER1_HARD_CANDIDATE_MAX
                and ar_diff <= 1.15
                and tc.mae <= SOFT_CAPTION_MAE_MAX
                and tc.ncc >= SOFT_CAPTION_NCC_MIN
            )
        )
    ) or (
        ph_dist <= SOFT_RECALL_MAX
        and dh_dist <= SOFT_RECALL_MAX
        and (tc.ncc >= SOFT_NCC_MIN or tc.center_ncc >= SOFT_CENTER_NCC_MIN)
    )
    if not passes_soft:
        return None

    if (
        ph_dist <= 8
        and dh_dist <= 8
        and ar_diff <= HARD_ASPECT_RATIO_MAX
        and tc.max_block_mae > HARD_MAX_BLOCK_MAE_MAX
    ):
        kind = "caption_variant"
    else:
        kind = "similar_visual"

    return DedupMatch(
        item_id=target_item_id,
        title=target_title,
        match_tier="perceptual_soft",
        kind=kind,
        similarity=similarity,
        phash_distance=ph_dist,
        dhash_distance=dh_dist,
        mae=tc.mae,
        max_block_mae=tc.max_block_mae,
        ncc=tc.ncc,
        is_hard=False,
        is_tombstone=False,
        fingerprint_key=target.fingerprint_key,
    )


def _is_micro_fingerprint(fp: ReactionFingerprint) -> bool:
    """Return True for degenerate <8x8 micro-images excluded from perceptual matching."""
    return fp.width > 0 and fp.height > 0 and min(fp.width, fp.height) < MIN_PERCEPTUAL_SIDE


def _fingerprint_phash_values(fp: ReactionFingerprint) -> tuple[int, ...]:
    """Return all 64-bit pHashes participating in compare_fingerprints (primary + keyframes)."""
    if fp.is_animated and fp.keyframe_hashes:
        seen = {fp.phash}
        values = [fp.phash]
        for kf_ph, _ in fp.keyframe_hashes:
            if kf_ph not in seen:
                seen.add(kf_ph)
                values.append(kf_ph)
        return tuple(values)
    return (fp.phash,)


def _fingerprint_dhash_values(fp: ReactionFingerprint) -> tuple[int, ...]:
    """Return all 64-bit dHashes participating in compare_fingerprints (primary + keyframes)."""
    if fp.is_animated and fp.keyframe_hashes:
        seen = {fp.dhash}
        values = [fp.dhash]
        for _, kf_dh in fp.keyframe_hashes:
            if kf_dh not in seen:
                seen.add(kf_dh)
                values.append(kf_dh)
        return tuple(values)
    return (fp.dhash,)


def _hamming_masks_up_to(width: int, radius: int) -> tuple[int, ...]:
    """Precompute all bit-flip masks of Hamming weight 0..radius for a *width*-bit band."""
    masks = [0]
    if radius >= 1:
        for b in range(width):
            masks.append(1 << b)
    if radius >= 2:
        for hi in range(1, width):
            bhi = 1 << hi
            for lo in range(hi):
                masks.append(bhi | (1 << lo))
    if radius >= 3:
        for hi in range(2, width):
            bhi = 1 << hi
            for mid in range(1, hi):
                bhim = bhi | (1 << mid)
                for lo in range(mid):
                    masks.append(bhim | (1 << lo))
    return tuple(masks)


def _half_masks_by_msb(width: int, radius: int) -> tuple[tuple[int, ...], ...]:
    """Group non-zero bit-flip masks (weight 1..radius) by MSB position.

    For any band key ``k`` and mask ``m`` with MSB ``hi``, ``(k ^ m) > k`` holds
    if and only if bit ``hi`` of ``k`` is ``0``. Iterating only those groups visits
    every unordered key pair within band radius *radius* exactly once.
    """
    groups: list[list[int]] = [[] for _ in range(width)]
    if radius >= 1:
        for b in range(width):
            groups[b].append(1 << b)
    if radius >= 2:
        for hi in range(1, width):
            bhi = 1 << hi
            for lo in range(hi):
                groups[hi].append(bhi | (1 << lo))
    if radius >= 3:
        for hi in range(2, width):
            bhi = 1 << hi
            for mid in range(1, hi):
                bhim = bhi | (1 << mid)
                for lo in range(mid):
                    groups[hi].append(bhim | (1 << lo))
    return tuple(tuple(group) for group in groups)


def _build_mih_band_plan(
    widths: tuple[int, ...],
    radii: tuple[int, ...],
    max_distance: int,
) -> tuple[tuple[int, int, int, int, tuple[int, ...], tuple[tuple[int, ...], ...]], ...]:
    """Build and verify a Pigeonhole-complete Multi-Index Hashing (MIH) band plan.

    Returns tuples of ``(shift, bitmask, width, radius, all_masks, half_masks_by_msb)``.
    Exact recall proof: if a pair missed every band, its Hamming distance would be at
    least ``sum(r + 1 for r in radii)``, which is strictly greater than *max_distance*.
    """
    if sum(widths) != 64:
        raise ValueError("MIH band widths must partition all 64 bits")
    if len(widths) != len(radii):
        raise ValueError("MIH band widths and radii must match in length")
    if sum(r + 1 for r in radii) <= max_distance:
        raise ValueError("MIH band radii violate Pigeonhole exact-recall bound")
    plan = []
    shift = 0
    for width, radius in zip(widths, radii):
        bmask = (1 << width) - 1
        plan.append((
            shift,
            bmask,
            width,
            radius,
            _hamming_masks_up_to(width, radius),
            _half_masks_by_msb(width, radius),
        ))
        shift += width
    return tuple(plan)


# Exact-recall MIH plans verified by Pigeonhole Principle:
# - Hard-only pHash (<= 6): 4x16-bit bands, radii (1, 1, 1, 0) -> 2+2+2+1 = 7 > 6.
# - Soft pHash (<= 14, also covers <= 12): 6 bands (12, 12, 12, 10, 9, 9), radii (2, 2, 2, 1, 1, 1) -> 3*3+3*2 = 15 > 14.
# - Soft dHash (<= 12): 6 bands (14, 10, 10, 10, 10, 10), radii (2, 1, 1, 1, 1, 1) -> 3+5*2 = 13 > 12.
_MIH_HARD_PHASH_PLAN = _build_mih_band_plan((16, 16, 16, 16), (1, 1, 1, 0), HARD_PHASH_MAX)
_MIH_SOFT_PHASH_PLAN = _build_mih_band_plan((12, 12, 12, 10, 9, 9), (2, 2, 2, 1, 1, 1), SOFT_RECALL_MAX)
_MIH_SOFT_DHASH_PLAN = _build_mih_band_plan((14, 10, 10, 10, 10, 10), (2, 1, 1, 1, 1, 1), SOFT_DHASH_MAX)


class HammingMIHIndex:
    """Exact pure-Python Multi-Index Hashing (MIH) pre-filter for ReactionFingerprint.

    Indexes Tier 0 exact SHA-256 digests alongside 64-bit pHash / dHash bands
    (including all animated keyframe hashes) so ``query()`` returns a mathematically
    complete superset of every target for which ``compare_fingerprints()`` can match.
    """

    def __init__(self, *, allow_soft: bool = True):
        self.allow_soft = bool(allow_soft)
        self._sha_buckets: dict[str, list[int]] = {}
        self._ph_plan = _MIH_SOFT_PHASH_PLAN if self.allow_soft else _MIH_HARD_PHASH_PLAN
        self._ph_radius = SOFT_RECALL_MAX if self.allow_soft else HARD_PHASH_MAX
        self._ph_tables: tuple[dict[int, int | list[int]], ...] = tuple({} for _ in self._ph_plan)
        self._ph_slot_items: list[int] = []
        self._ph_slot_hashes: list[int] = []
        if self.allow_soft:
            self._dh_plan = _MIH_SOFT_DHASH_PLAN
            self._dh_radius = SOFT_DHASH_MAX
            self._dh_tables: tuple[dict[int, int | list[int]], ...] = tuple({} for _ in self._dh_plan)
            self._dh_slot_items: list[int] = []
            self._dh_slot_hashes: list[int] = []
        else:
            self._dh_plan = ()
            self._dh_radius = 0
            self._dh_tables = ()
            self._dh_slot_items = []
            self._dh_slot_hashes = []

    @classmethod
    def build(cls, fingerprints, *, allow_soft: bool = True) -> "HammingMIHIndex":
        index = cls(allow_soft=allow_soft)
        for item_index, fp in enumerate(fingerprints):
            index.add(item_index, fp)
        return index

    def add(self, item_index: int, fp: ReactionFingerprint) -> None:
        if fp.sha256:
            bucket = self._sha_buckets.get(fp.sha256)
            if bucket is None:
                self._sha_buckets[fp.sha256] = [item_index]
            else:
                bucket.append(item_index)
        if _is_micro_fingerprint(fp):
            return

        for ph in _fingerprint_phash_values(fp):
            slot = len(self._ph_slot_items)
            self._ph_slot_items.append(item_index)
            self._ph_slot_hashes.append(ph)
            for (shift, bmask, _w, _r, _all_m, _half_m), tbl in zip(self._ph_plan, self._ph_tables):
                key = (ph >> shift) & bmask
                cur = tbl.get(key)
                if cur is None:
                    tbl[key] = slot
                elif type(cur) is int:
                    tbl[key] = [cur, slot]
                else:
                    cur.append(slot)

        if self.allow_soft:
            for dh in _fingerprint_dhash_values(fp):
                slot = len(self._dh_slot_items)
                self._dh_slot_items.append(item_index)
                self._dh_slot_hashes.append(dh)
                for (shift, bmask, _w, _r, _all_m, _half_m), tbl in zip(self._dh_plan, self._dh_tables):
                    key = (dh >> shift) & bmask
                    cur = tbl.get(key)
                    if cur is None:
                        tbl[key] = slot
                    elif type(cur) is int:
                        tbl[key] = [cur, slot]
                    else:
                        cur.append(slot)

    @staticmethod
    def _probe_tables(
        query_hashes: tuple[int, ...],
        plan,
        tables,
        slot_items: list[int],
        slot_hashes: list[int],
        max_dist: int,
        hits: set[int],
    ) -> None:
        for qh in query_hashes:
            for (shift, bmask, _w, _r, all_masks, _half_m), tbl in zip(plan, tables):
                if not tbl:
                    continue
                key = (qh >> shift) & bmask
                get = tbl.get
                for mask in all_masks:
                    bucket = get(key ^ mask)
                    if bucket is None:
                        continue
                    if type(bucket) is int:
                        if (qh ^ slot_hashes[bucket]).bit_count() <= max_dist:
                            hits.add(slot_items[bucket])
                    else:
                        for slot in bucket:
                            if (qh ^ slot_hashes[slot]).bit_count() <= max_dist:
                                hits.add(slot_items[slot])

    def query(self, fp: ReactionFingerprint) -> list[int]:
        """Return sorted distinct indexed item positions that may match *fp*."""
        hits: set[int] = set()
        if fp.sha256:
            sha_hits = self._sha_buckets.get(fp.sha256)
            if sha_hits:
                hits.update(sha_hits)
        if _is_micro_fingerprint(fp):
            return sorted(hits)

        if self._ph_slot_hashes:
            self._probe_tables(
                _fingerprint_phash_values(fp),
                self._ph_plan,
                self._ph_tables,
                self._ph_slot_items,
                self._ph_slot_hashes,
                self._ph_radius,
                hits,
            )
        if self.allow_soft and self._dh_slot_hashes:
            self._probe_tables(
                _fingerprint_dhash_values(fp),
                self._dh_plan,
                self._dh_tables,
                self._dh_slot_items,
                self._dh_slot_hashes,
                self._dh_radius,
                hits,
            )
        return sorted(hits)


def _emit_hash_bucket_matches(
    pairs: set[tuple[int, int]],
    bi,
    oi,
    ha: int,
    hb: int,
    bh,
    oh,
) -> None:
    """Resolve item index pairs for matching raw hashes inside multi-item buckets."""
    if type(bh) is int:
        ia = bi
        for idx_b, y in enumerate(oh):
            if y == hb:
                ib = oi[idx_b]
                if ia != ib:
                    pairs.add((ia, ib) if ia < ib else (ib, ia))
        return
    if type(oh) is int:
        ib = oi
        for idx_a, x in enumerate(bh):
            if x == ha:
                ia = bi[idx_a]
                if ia != ib:
                    pairs.add((ia, ib) if ia < ib else (ib, ia))
        return
    for idx_a, x in enumerate(bh):
        if x == ha:
            ia = bi[idx_a]
            for idx_b, y in enumerate(oh):
                if y == hb:
                    ib = oi[idx_b]
                    if ia != ib:
                        pairs.add((ia, ib) if ia < ib else (ib, ia))


def _mih_sweep_all_pairs(
    slot_items: list[int],
    slot_hashes: list[int],
    plan,
    max_dist: int,
    pairs: set[tuple[int, int]],
) -> None:
    """Exact all-pairs Hamming pre-filter via hash-direct single-insert + half-mask sweeps."""
    n_slots = len(slot_hashes)
    if n_slots < 2:
        return

    for shift, bmask, width, radius, _all_masks, half_masks in plan:
        use_array = n_slots >= 512 and width <= 14
        if use_array:
            size = 1 << width
            tbl_h: list[int | list[int] | None] = [None] * size
            tbl_i: list[int | list[int] | None] = [None] * size
            keys: list[int] = []
            for s in range(n_slots):
                h = slot_hashes[s]
                item = slot_items[s]
                k = (h >> shift) & bmask
                cur = tbl_h[k]
                if cur is None:
                    tbl_h[k] = h
                    tbl_i[k] = item
                    keys.append(k)
                elif type(cur) is int:
                    tbl_h[k] = [cur, h]
                    tbl_i[k] = [tbl_i[k], item]
                else:
                    cur.append(h)
                    tbl_i[k].append(item)

            if radius == 0:
                for k in keys:
                    bh = tbl_h[k]
                    if type(bh) is list:
                        bi = tbl_i[k]
                        nb = len(bh)
                        for a in range(nb - 1):
                            ha = bh[a]
                            for b_i in range(a + 1, nb):
                                if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                    ia, ib = bi[a], bi[b_i]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                continue

            if radius == 1:
                for k in keys:
                    bh = tbl_h[k]
                    if type(bh) is int:
                        inv = (~k) & bmask
                        while inv:
                            lsb = inv & -inv
                            inv ^= lsb
                            nk = k ^ lsb
                            oh = tbl_h[nk]
                            if oh is None:
                                continue
                            if type(oh) is int:
                                if (bh ^ oh).bit_count() <= max_dist:
                                    ia, ib = tbl_i[k], tbl_i[nk]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                            else:
                                for hb in oh:
                                    if (bh ^ hb).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], bh, hb, bh, oh)
                    else:
                        nb = len(bh)
                        for a in range(nb - 1):
                            ha = bh[a]
                            for b_i in range(a + 1, nb):
                                if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                    bi = tbl_i[k]
                                    ia, ib = bi[a], bi[b_i]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                        inv = (~k) & bmask
                        while inv:
                            lsb = inv & -inv
                            inv ^= lsb
                            nk = k ^ lsb
                            oh = tbl_h[nk]
                            if oh is None:
                                continue
                            if type(oh) is int:
                                for ha in bh:
                                    if (ha ^ oh).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], ha, oh, bh, oh)
                            else:
                                for ha in bh:
                                    for hb in oh:
                                        if (ha ^ hb).bit_count() <= max_dist:
                                            _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], ha, hb, bh, oh)
                continue

            # radius >= 2 (array table)
            for k in keys:
                bh = tbl_h[k]
                if type(bh) is int:
                    inv = (~k) & bmask
                    while inv:
                        lsb = inv & -inv
                        hi = lsb.bit_length() - 1
                        inv ^= lsb
                        for mask in half_masks[hi]:
                            nk = k ^ mask
                            oh = tbl_h[nk]
                            if oh is None:
                                continue
                            if type(oh) is int:
                                if (bh ^ oh).bit_count() <= max_dist:
                                    ia, ib = tbl_i[k], tbl_i[nk]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                            else:
                                for hb in oh:
                                    if (bh ^ hb).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], bh, hb, bh, oh)
                else:
                    nb = len(bh)
                    for a in range(nb - 1):
                        ha = bh[a]
                        for b_i in range(a + 1, nb):
                            if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                bi = tbl_i[k]
                                ia, ib = bi[a], bi[b_i]
                                if ia != ib:
                                    pairs.add((ia, ib) if ia < ib else (ib, ia))
                    inv = (~k) & bmask
                    while inv:
                        lsb = inv & -inv
                        hi = lsb.bit_length() - 1
                        inv ^= lsb
                        for mask in half_masks[hi]:
                            nk = k ^ mask
                            oh = tbl_h[nk]
                            if oh is None:
                                continue
                            if type(oh) is int:
                                for ha in bh:
                                    if (ha ^ oh).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], ha, oh, bh, oh)
                            else:
                                for ha in bh:
                                    for hb in oh:
                                        if (ha ^ hb).bit_count() <= max_dist:
                                            _emit_hash_bucket_matches(pairs, tbl_i[k], tbl_i[nk], ha, hb, bh, oh)
        else:
            dict_h: dict[int, int | list[int]] = {}
            dict_i: dict[int, int | list[int]] = {}
            for s in range(n_slots):
                h = slot_hashes[s]
                item = slot_items[s]
                k = (h >> shift) & bmask
                cur = dict_h.get(k)
                if cur is None:
                    dict_h[k] = h
                    dict_i[k] = item
                elif type(cur) is int:
                    dict_h[k] = [cur, h]
                    dict_i[k] = [dict_i[k], item]
                else:
                    cur.append(h)
                    dict_i[k].append(item)
            get_h = dict_h.get

            if radius == 0:
                for k, bh in dict_h.items():
                    if type(bh) is list:
                        bi = dict_i[k]
                        nb = len(bh)
                        for a in range(nb - 1):
                            ha = bh[a]
                            for b_i in range(a + 1, nb):
                                if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                    ia, ib = bi[a], bi[b_i]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                continue

            if radius == 1:
                for k, bh in dict_h.items():
                    if type(bh) is int:
                        inv = (~k) & bmask
                        while inv:
                            lsb = inv & -inv
                            inv ^= lsb
                            nk = k ^ lsb
                            oh = get_h(nk)
                            if oh is None:
                                continue
                            if type(oh) is int:
                                if (bh ^ oh).bit_count() <= max_dist:
                                    ia, ib = dict_i[k], dict_i[nk]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                            else:
                                for hb in oh:
                                    if (bh ^ hb).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], bh, hb, bh, oh)
                    else:
                        nb = len(bh)
                        for a in range(nb - 1):
                            ha = bh[a]
                            for b_i in range(a + 1, nb):
                                if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                    bi = dict_i[k]
                                    ia, ib = bi[a], bi[b_i]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                        inv = (~k) & bmask
                        while inv:
                            lsb = inv & -inv
                            inv ^= lsb
                            nk = k ^ lsb
                            oh = get_h(nk)
                            if oh is None:
                                continue
                            if type(oh) is int:
                                for ha in bh:
                                    if (ha ^ oh).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], ha, oh, bh, oh)
                            else:
                                for ha in bh:
                                    for hb in oh:
                                        if (ha ^ hb).bit_count() <= max_dist:
                                            _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], ha, hb, bh, oh)
                continue

            # radius >= 2 (dict table, small N)
            for k, bh in dict_h.items():
                if type(bh) is int:
                    inv = (~k) & bmask
                    while inv:
                        lsb = inv & -inv
                        hi = lsb.bit_length() - 1
                        inv ^= lsb
                        for mask in half_masks[hi]:
                            nk = k ^ mask
                            oh = get_h(nk)
                            if oh is None:
                                continue
                            if type(oh) is int:
                                if (bh ^ oh).bit_count() <= max_dist:
                                    ia, ib = dict_i[k], dict_i[nk]
                                    if ia != ib:
                                        pairs.add((ia, ib) if ia < ib else (ib, ia))
                            else:
                                for hb in oh:
                                    if (bh ^ hb).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], bh, hb, bh, oh)
                else:
                    nb = len(bh)
                    for a in range(nb - 1):
                        ha = bh[a]
                        for b_i in range(a + 1, nb):
                            if (ha ^ bh[b_i]).bit_count() <= max_dist:
                                bi = dict_i[k]
                                ia, ib = bi[a], bi[b_i]
                                if ia != ib:
                                    pairs.add((ia, ib) if ia < ib else (ib, ia))
                    inv = (~k) & bmask
                    while inv:
                        lsb = inv & -inv
                        hi = lsb.bit_length() - 1
                        inv ^= lsb
                        for mask in half_masks[hi]:
                            nk = k ^ mask
                            oh = get_h(nk)
                            if oh is None:
                                continue
                            if type(oh) is int:
                                for ha in bh:
                                    if (ha ^ oh).bit_count() <= max_dist:
                                        _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], ha, oh, bh, oh)
                            else:
                                for ha in bh:
                                    for hb in oh:
                                        if (ha ^ hb).bit_count() <= max_dist:
                                            _emit_hash_bucket_matches(pairs, dict_i[k], dict_i[nk], ha, hb, bh, oh)


def _find_mih_candidate_pairs(
    entries: list[dict],
    *,
    allow_soft: bool,
) -> list[tuple[int, int]]:
    """Return sorted ``(i, j)`` (``i < j``) candidate pairs with 100% exact recall."""
    n = len(entries)
    if n < 2:
        return []

    pairs: set[tuple[int, int]] = set()
    sha_buckets: dict[str, list[int]] = {}
    ph_slot_items: list[int] = []
    ph_slot_hashes: list[int] = []
    dh_slot_items: list[int] = []
    dh_slot_hashes: list[int] = []

    for idx, entry in enumerate(entries):
        fp: ReactionFingerprint = entry["fingerprint"]
        if fp.sha256:
            bucket = sha_buckets.get(fp.sha256)
            if bucket is None:
                sha_buckets[fp.sha256] = [idx]
            else:
                bucket.append(idx)
        if _is_micro_fingerprint(fp):
            continue
        for ph in _fingerprint_phash_values(fp):
            ph_slot_items.append(idx)
            ph_slot_hashes.append(ph)
        if allow_soft:
            for dh in _fingerprint_dhash_values(fp):
                dh_slot_items.append(idx)
                dh_slot_hashes.append(dh)

    for bucket in sha_buckets.values():
        nb = len(bucket)
        if nb >= 2:
            for a in range(nb - 1):
                ia = bucket[a]
                for b_i in range(a + 1, nb):
                    pairs.add((ia, bucket[b_i]))

    if allow_soft:
        _mih_sweep_all_pairs(ph_slot_items, ph_slot_hashes, _MIH_SOFT_PHASH_PLAN, SOFT_RECALL_MAX, pairs)
        _mih_sweep_all_pairs(dh_slot_items, dh_slot_hashes, _MIH_SOFT_DHASH_PLAN, SOFT_DHASH_MAX, pairs)
    else:
        _mih_sweep_all_pairs(ph_slot_items, ph_slot_hashes, _MIH_HARD_PHASH_PLAN, HARD_PHASH_MAX, pairs)

    return sorted(pairs)


def evaluate_dedup(
    candidate: ReactionFingerprint,
    catalog_entries,
    tombstone_entries=(),
    *,
    mode: str = DEFAULT_DEDUP_MODE,
    max_similar: int = 3,
    catalog_index: HammingMIHIndex | None = None,
    tombstone_index: HammingMIHIndex | None = None,
) -> DedupDecision:
    """Evaluate a candidate against all catalog fingerprints and active tombstones.

    *catalog_entries* is an iterable of ``(item_id, title, ReactionFingerprint)``.
    *tombstone_entries* is an iterable of ``(fingerprint_key, reason, ReactionFingerprint)``.
    Optional *catalog_index* / *tombstone_index* (built via ``HammingMIHIndex.build``)
    accelerate repeated candidate evaluations against large catalogs with 100% exact recall.
    """
    effective_mode = mode if mode in DEDUP_MODES else DEFAULT_DEDUP_MODE

    if catalog_index is not None:
        cat_seq = catalog_entries if isinstance(catalog_entries, (list, tuple)) else tuple(catalog_entries)
        cat_subset = [cat_seq[idx] for idx in catalog_index.query(candidate)]
    else:
        cat_subset = catalog_entries

    if tombstone_index is not None:
        tomb_seq = tombstone_entries if isinstance(tombstone_entries, (list, tuple)) else tuple(tombstone_entries)
        tomb_subset = [tomb_seq[idx] for idx in tombstone_index.query(candidate)]
    else:
        tomb_subset = tombstone_entries

    # Tier 0: Exact SHA-256 across all catalog buckets first
    for item_id, title, fp in cat_subset:
        if candidate.sha256 and fp.sha256 == candidate.sha256:
            match = DedupMatch(
                item_id=item_id,
                title=title,
                match_tier="exact_sha256",
                kind="exact_bytes",
                similarity=1.0,
                phash_distance=0,
                dhash_distance=0,
                mae=0.0,
                max_block_mae=0.0,
                ncc=1.0,
                is_hard=True,
                is_tombstone=False,
                fingerprint_key=fp.fingerprint_key,
            )
            return DedupDecision("skip_duplicate", match, (), candidate)

    # Tier 0: Exact SHA-256 across active tombstones
    for fp_key, reason, fp in tomb_subset:
        if candidate.sha256 and fp.sha256 == candidate.sha256:
            match = DedupMatch(
                item_id=None,
                title="",
                match_tier="tombstone_exact",
                kind="exact_bytes",
                similarity=1.0,
                phash_distance=0,
                dhash_distance=0,
                mae=0.0,
                max_block_mae=0.0,
                ncc=1.0,
                is_hard=True,
                is_tombstone=True,
                tombstone_reason=reason,
                fingerprint_key=fp_key,
            )
            return DedupDecision("skip_tombstone", match, (), candidate)

    if effective_mode == "exact_only":
        return DedupDecision("allow", None, (), candidate)

    # Tier 1 + Tier 2 across catalog fingerprints
    best_hard: DedupMatch | None = None
    soft_matches: list[DedupMatch] = []
    for item_id, title, fp in cat_subset:
        match = compare_fingerprints(
            candidate,
            fp,
            target_item_id=item_id,
            target_title=title,
            is_tombstone=False,
            allow_soft=True,
        )
        if match is None:
            continue
        if match.is_hard:
            if best_hard is None or (match.mae, -match.similarity) < (best_hard.mae, -best_hard.similarity):
                best_hard = match
        else:
            soft_matches.append(match)

    if best_hard is not None:
        return DedupDecision("skip_duplicate", best_hard, (), candidate)

    # Tier 1 + Tier 2 across active tombstones (hard duplicates only)
    best_tombstone: DedupMatch | None = None
    for fp_key, reason, fp in tomb_subset:
        match = compare_fingerprints(
            candidate,
            fp,
            is_tombstone=True,
            tombstone_reason=reason,
            fingerprint_key=fp_key,
            allow_soft=False,
        )
        if match is not None and match.is_hard:
            if best_tombstone is None or match.mae < best_tombstone.mae:
                best_tombstone = match

    if best_tombstone is not None:
        return DedupDecision("skip_tombstone", best_tombstone, (), candidate)

    soft_matches.sort(key=lambda m: (-m.similarity, m.mae, m.item_id or ""))
    similar_items = tuple(m.to_similar_entry() for m in soft_matches[:max(0, int(max_similar))])
    return DedupDecision("allow", None, similar_items, candidate)


def is_inflight_duplicate(
    candidate: ReactionFingerprint,
    inflight_fingerprints,
    *,
    mode: str = DEFAULT_DEDUP_MODE,
) -> bool:
    """Return True if *candidate* matches any currently in-flight fingerprint."""
    effective_mode = mode if mode in DEDUP_MODES else DEFAULT_DEDUP_MODE
    for active_fp in inflight_fingerprints:
        if candidate.sha256 and active_fp.sha256 == candidate.sha256:
            return True
        if effective_mode == "perceptual":
            match = compare_fingerprints(candidate, active_fp, allow_soft=False)
            if match is not None and match.is_hard:
                return True
    return False


def _metadata_quality_score(payload: dict) -> int:
    score = 0
    for field in _METADATA_FIELDS:
        if str(payload.get(field) or "").strip():
            score += 2
    manual = payload.get("manual_fields")
    if isinstance(manual, (list, tuple)):
        score += len(manual)
    analysis = str(payload.get("analysis") or "")
    if analysis in ("manual", "analyzed", "auto_reviewed", "legacy_imported"):
        score += 2
    return score


def _item_summary(entry: dict, *, usage_count: int = 0, affinity_score: int = 0) -> dict:
    payload = entry["payload"] or {}
    descriptor = payload.get("descriptor") if isinstance(payload.get("descriptor"), dict) else {}
    width = int(descriptor.get("width") or entry["fingerprint"].width or 0)
    height = int(descriptor.get("height") or entry["fingerprint"].height or 0)
    byte_count = int(descriptor.get("byte_count") or 0)
    title = str(payload.get("name") or "").strip() or "未命名"
    return {
        "id": entry["id"],
        "revision": int(entry["revision"]),
        "enabled": bool(entry["enabled"]),
        "awaiting_confirmation": bool(entry["awaiting_confirmation"]),
        "title": title,
        "width": width,
        "height": height,
        "resolution": f"{width}×{height}" if width > 0 and height > 0 else "",
        "byte_count": byte_count,
        "is_animated": bool(entry["fingerprint"].is_animated),
        "usage_count": int(usage_count),
        "affinity_score": int(affinity_score),
        "metadata_score": _metadata_quality_score(payload),
        "collection_source": str(payload.get("collection_source") or "manual"),
    }


def _keep_rank_key(entry: dict, *, usage_count: int, affinity_score: int, order_index: int) -> tuple:
    payload = entry["payload"] or {}
    descriptor = payload.get("descriptor") if isinstance(payload.get("descriptor"), dict) else {}
    width = int(descriptor.get("width") or entry["fingerprint"].width or 0)
    height = int(descriptor.get("height") or entry["fingerprint"].height or 0)
    byte_count = int(descriptor.get("byte_count") or 0)
    return (
        1 if entry["enabled"] else 0,
        1 if entry["fingerprint"].is_animated else 0,
        usage_count + max(0, affinity_score),
        usage_count,
        _metadata_quality_score(payload),
        width * height,
        byte_count,
        -order_index,
    )


def scan_catalog_duplicates(
    entries: list[dict],
    *,
    usage_counts: dict[str, int] | None = None,
    affinity_scores: dict[str, int] | None = None,
    include_similar: bool = True,
    max_similar_pairs: int = 30,
    ignored_pairs=None,
) -> dict:
    """Scan an owner's reaction catalog for pending-vs-library and intra-library duplicates.

    Uses a pure-Python Multi-Index Hashing (MIH) Hamming pre-filter with 100% exact
    recall across Tier 0 SHA-256, Tier 1 pHash/dHash (including animated keyframes),
    and Tier 2 tile verification.

    Each element of *entries* must have keys:
    ``id``, ``revision``, ``enabled``, ``payload``, ``fingerprint`` (ReactionFingerprint).
    """
    usage = usage_counts or {}
    affinity = affinity_scores or {}
    ignored = (
        frozenset((min(str(a), str(b)), max(str(a), str(b))) for a, b in ignored_pairs)
        if ignored_pairs
        else frozenset()
    )

    normalized: list[dict] = []
    for idx, entry in enumerate(entries):
        payload = entry.get("payload") if isinstance(entry.get("payload"), dict) else {}
        awaiting = (
            payload.get("collection_state") == "awaiting_confirmation"
            and not bool(entry.get("enabled"))
        )
        normalized.append({
            "id": str(entry["id"]),
            "revision": int(entry["revision"]),
            "enabled": bool(entry["enabled"]),
            "awaiting_confirmation": awaiting,
            "payload": payload,
            "fingerprint": entry["fingerprint"],
            "order": idx,
        })

    enabled_items = [e for e in normalized if e["enabled"]]
    disabled_items = [e for e in normalized if not e["enabled"] and not e["awaiting_confirmation"]]
    awaiting_items = [e for e in normalized if e["awaiting_confirmation"]]
    library_items = enabled_items + disabled_items

    # 1. Pending (awaiting_confirmation) duplicates vs existing library, then vs earlier pending items.
    awaiting_duplicates: list[dict] = []
    similar_pairs: list[dict] = []
    seen_similar_pairs: set[tuple[str, str]] = set()
    matched_awaiting_ids: set[str] = set()

    def _record_similar(a: dict, b: dict, match: DedupMatch):
        if not include_similar or len(similar_pairs) >= max_similar_pairs:
            return
        pair_key = (min(a["id"], b["id"]), max(a["id"], b["id"]))
        if pair_key in ignored or pair_key in seen_similar_pairs:
            return
        seen_similar_pairs.add(pair_key)
        similar_pairs.append({
            "left": _item_summary(a, usage_count=usage.get(a["id"], 0), affinity_score=affinity.get(a["id"], 0)),
            "right": _item_summary(b, usage_count=usage.get(b["id"], 0), affinity_score=affinity.get(b["id"], 0)),
            "kind": match.kind,
            "label": SIMILAR_KIND_LABELS.get(match.kind, "疑似相似"),
            "similarity": round(match.similarity, 4),
            "phash_distance": match.phash_distance,
            "dhash_distance": match.dhash_distance,
            "max_block_mae": round(match.max_block_mae, 4),
        })

    if awaiting_items and library_items:
        library_index = HammingMIHIndex.build(
            (lib["fingerprint"] for lib in library_items),
            allow_soft=include_similar,
        )
        for awaiting in awaiting_items:
            best_target = None
            best_match: DedupMatch | None = None
            for lib_idx in library_index.query(awaiting["fingerprint"]):
                lib = library_items[lib_idx]
                match = compare_fingerprints(
                    awaiting["fingerprint"],
                    lib["fingerprint"],
                    target_item_id=lib["id"],
                    target_title=str(lib["payload"].get("name") or ""),
                    allow_soft=include_similar,
                )
                if match is None:
                    continue
                if match.is_hard:
                    if best_match is None or (
                        0 if lib["enabled"] else 1,
                        match.mae,
                        -match.similarity,
                    ) < (
                        0 if best_target["enabled"] else 1,
                        best_match.mae,
                        -best_match.similarity,
                    ):
                        best_target = lib
                        best_match = match
                else:
                    _record_similar(awaiting, lib, match)
            if best_target is not None and best_match is not None:
                matched_awaiting_ids.add(awaiting["id"])
                awaiting_duplicates.append({
                    "awaiting": _item_summary(awaiting),
                    "matched": _item_summary(
                        best_target,
                        usage_count=usage.get(best_target["id"], 0),
                        affinity_score=affinity.get(best_target["id"], 0),
                    ),
                    "match_tier": best_match.match_tier,
                    "similarity": round(best_match.similarity, 4),
                    "phash_distance": best_match.phash_distance,
                    "dhash_distance": best_match.dhash_distance,
                    "mae": round(best_match.mae, 5),
                    "max_block_mae": round(best_match.max_block_mae, 5),
                    "ncc": round(best_match.ncc, 5),
                })

    # Also detect duplicates among remaining awaiting items themselves (keep best/earliest).
    remaining_awaiting = [e for e in awaiting_items if e["id"] not in matched_awaiting_ids]
    if len(remaining_awaiting) > 1:
        kept_awaiting: list[dict] = []
        kept_index = HammingMIHIndex(allow_soft=include_similar)
        for awaiting in remaining_awaiting:
            best_target = None
            best_match = None
            for prior_idx in kept_index.query(awaiting["fingerprint"]):
                prior = kept_awaiting[prior_idx]
                match = compare_fingerprints(
                    awaiting["fingerprint"],
                    prior["fingerprint"],
                    target_item_id=prior["id"],
                    target_title=str(prior["payload"].get("name") or ""),
                    allow_soft=include_similar,
                )
                if match is None:
                    continue
                if match.is_hard:
                    if best_match is None or match.mae < best_match.mae:
                        best_target = prior
                        best_match = match
                else:
                    _record_similar(awaiting, prior, match)
            if best_target is not None and best_match is not None:
                matched_awaiting_ids.add(awaiting["id"])
                awaiting_duplicates.append({
                    "awaiting": _item_summary(awaiting),
                    "matched": _item_summary(best_target),
                    "match_tier": best_match.match_tier,
                    "similarity": round(best_match.similarity, 4),
                    "phash_distance": best_match.phash_distance,
                    "dhash_distance": best_match.dhash_distance,
                    "mae": round(best_match.mae, 5),
                    "max_block_mae": round(best_match.max_block_mae, 5),
                    "ncc": round(best_match.ncc, 5),
                })
            else:
                kept_index.add(len(kept_awaiting), awaiting["fingerprint"])
                kept_awaiting.append(awaiting)

    # 2. Intra-library duplicate clusters (inside enabled items) via MIH pre-filter + Union-Find.
    parent = {e["id"]: e["id"] for e in enabled_items}
    pair_matches: dict[tuple[str, str], DedupMatch] = {}

    def _find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(x: str, y: str):
        rx, ry = _find(x), _find(y)
        if rx != ry:
            parent[ry] = rx

    if len(enabled_items) > 1:
        for i, j in _find_mih_candidate_pairs(enabled_items, allow_soft=include_similar):
            left = enabled_items[i]
            right = enabled_items[j]
            match = compare_fingerprints(
                left["fingerprint"],
                right["fingerprint"],
                target_item_id=right["id"],
                target_title=str(right["payload"].get("name") or ""),
                allow_soft=include_similar,
            )
            if match is None:
                continue
            if match.is_hard:
                _union(left["id"], right["id"])
                pair_matches[(left["id"], right["id"])] = match
                pair_matches[(right["id"], left["id"])] = match
            else:
                _record_similar(left, right, match)

    clusters: dict[str, list[dict]] = {}
    for entry in enabled_items:
        clusters.setdefault(_find(entry["id"]), []).append(entry)

    library_duplicate_groups: list[dict] = []
    for members in clusters.values():
        if len(members) < 2:
            continue
        ranked = sorted(
            members,
            key=lambda e: _keep_rank_key(
                e,
                usage_count=usage.get(e["id"], 0),
                affinity_score=affinity.get(e["id"], 0),
                order_index=e["order"],
            ),
            reverse=True,
        )
        keep_entry = ranked[0]
        keep_summary = _item_summary(
            keep_entry,
            usage_count=usage.get(keep_entry["id"], 0),
            affinity_score=affinity.get(keep_entry["id"], 0),
        )
        removals: list[dict] = []
        for dup in ranked[1:]:
            match = pair_matches.get((keep_entry["id"], dup["id"]))
            if match is None:
                match = compare_fingerprints(
                    dup["fingerprint"],
                    keep_entry["fingerprint"],
                    target_item_id=keep_entry["id"],
                    allow_soft=False,
                )
            dup_summary = _item_summary(
                dup,
                usage_count=usage.get(dup["id"], 0),
                affinity_score=affinity.get(dup["id"], 0),
            )
            dup_summary.update({
                "match_tier": match.match_tier if match else "perceptual_hard",
                "similarity": round(match.similarity, 4) if match else 1.0,
                "phash_distance": match.phash_distance if match else 0,
                "dhash_distance": match.dhash_distance if match else 0,
                "mae": round(match.mae, 5) if match else 0.0,
                "max_block_mae": round(match.max_block_mae, 5) if match else 0.0,
                "ncc": round(match.ncc, 5) if match else 1.0,
            })
            removals.append(dup_summary)
        library_duplicate_groups.append({
            "group_id": keep_entry["id"],
            "keep": keep_summary,
            "remove": removals,
        })

    library_duplicate_groups.sort(key=lambda g: (-len(g["remove"]), g["group_id"]))
    similar_pairs.sort(key=lambda p: (-p["similarity"], p["left"]["id"], p["right"]["id"]))

    return {
        "total_scanned": len(normalized),
        "awaiting_duplicates": awaiting_duplicates,
        "library_duplicate_groups": library_duplicate_groups,
        "similar_pairs": similar_pairs,
    }
