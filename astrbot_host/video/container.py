"""Bounded, self-contained MP4 sample tables before opening a native demuxer.

This verifies declared byte ranges and video samples, not codec authenticity or
every bit of an audio stream. Fragmented movies and external data references need
their own decoder contract; they are not silently treated as complete files.
"""

from dataclasses import dataclass
import struct

from companion_v2.conversation.media.video.models import MAX_DECODE_FRAMES, MAX_DECODE_PIXELS, MAX_VIDEO_MS
from companion_v2.execution.models import TaskError


# Structural sample/chunk table safety ceiling for remote/native video paths
# (30 min @ 60 fps = 108,000 samples), preventing unbounded memory allocation
# from malformed containers without imposing the local OpenCV 3600-frame cap.
MAX_CONTAINER_TABLE_ENTRIES = 108000
MAX_CONTAINER_TABLE_CEILING = 216000
SUPPORTED_MP4_VIDEO_FOURCCS = frozenset((b"avc1", b"avc3", b"hvc1", b"hev1", b"mp4v"))


@dataclass(frozen=True)
class Mp4FastPathProbe:
    """Lightweight pure-Python MP4 box probe used to gate zero-subprocess passthrough."""

    duration_s: float | None = None
    video_fourcc: bytes | None = None
    fragmented: bool = False
    has_moov: bool = False
    has_video_stts: bool = False


_DEFAULT_INVALID_MESSAGES = {
    "host_video_invalid": "video container structure is incomplete or malformed",
    "host_video_format_unsupported": "video container format or codec is unsupported",
    "host_video_external_reference": "video container contains external data references",
    "host_video_limit": "video exceeds its declared media budget",
    "host_video_duration_limit": "video duration exceeds configured limit",
    "host_video_resolution_limit": "video resolution exceeds supported limit",
    "host_video_budget_limit": "video frame or pixel count exceeds decode budget",
    "host_video_decoder_unavailable": "video decoder is unavailable or timed out",
    "host_video_incomplete": "video stream could not be decoded completely",
}


def invalid(code="host_video_invalid", message=None, *, subcode=None):
    detail = message or _DEFAULT_INVALID_MESSAGES.get(code) or _DEFAULT_INVALID_MESSAGES["host_video_invalid"]
    err = TaskError(code, detail)
    err.subcode = str(subcode or code)
    raise err


def _is_all_zero_padding(data, start, end) -> bool:
    """Zero-copy trailing-zero check with O(1) first-byte rejection."""
    if start >= end:
        return True
    if data[start] != 0:
        return False
    if isinstance(data, (bytes, bytearray)):
        return data.count(0, start, end) == (end - start)
    return all(b == 0 for b in memoryview(data)[start:end])


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int
    end: int


def boxes(data, start, end, *, allow_trailing_zeros=False):
    result = []
    while start < end:
        if allow_trailing_zeros and _is_all_zero_padding(data, start, end):
            break
        if start + 8 > end or len(result) >= 4096:
            invalid()
        size, kind = struct.unpack_from(">I4s", data, start)
        header = 8
        if size == 1:
            if start + 16 > end:
                invalid()
            size, = struct.unpack_from(">Q", data, start + 8)
            header = 16
        elif size == 0:
            if kind != b"mdat":
                invalid()
            size = end - start
        if size < header or start + size > end:
            invalid()
        result.append(Box(kind, start + header, start + size))
        start += size
    return tuple(result)


def child(data, parent, kind):
    matches = [b for b in boxes(data, parent.start, parent.end) if b.kind == kind]
    if len(matches) != 1:
        invalid()
    return matches[0]


def u32(data, offset, end):
    if offset + 4 > end:
        invalid()
    return struct.unpack_from(">I", data, offset)[0]


def entries(data, box, width, *, maximum=MAX_DECODE_FRAMES):
    if box.end - box.start < 8 or data[box.start:box.start + 4] != b"\0\0\0\0":
        invalid()
    count = u32(data, box.start + 4, box.end)
    if count < 1 or box.start + 8 + count * width != box.end:
        invalid()
    if count > maximum:
        invalid("host_video_limit", "video sample table exceeds configured entry limit", subcode="budget_limit")
    return [data[i:i + width] for i in range(box.start + 8, box.end, width)]


def local_track(data, trak):
    mdia = child(data, trak, b"mdia")
    hdlr = child(data, mdia, b"hdlr")
    if hdlr.end - hdlr.start < 12:
        invalid()
    kind = data[hdlr.start + 8:hdlr.start + 12]
    minf = child(data, mdia, b"minf")
    dref = child(data, child(data, minf, b"dinf"), b"dref")
    if dref.end - dref.start < 8 or data[dref.start:dref.start + 4] != b"\0\0\0\0":
        invalid()
    refs = boxes(data, dref.start + 8, dref.end)
    if len(refs) != u32(data, dref.start + 4, dref.end) or not 1 <= len(refs) <= 16:
        invalid()
    # All tracks must be self-contained, including audio we do not inspect.
    if any(r.kind != b"url " or data[r.start:r.end] != b"\0\0\0\1" for r in refs):
        invalid("host_video_external_reference")
    return kind, mdia, child(data, minf, b"stbl"), len(refs)


@dataclass(frozen=True)
class Movie:
    width: int
    height: int
    frame_count: int
    duration_ms: int
    audio_tracks: int


def inspect_container(
    data,
    *,
    max_duration_ms=MAX_VIDEO_MS,
    max_frames=MAX_DECODE_FRAMES,
    max_pixels=MAX_DECODE_PIXELS,
    enforce_decode_budget=True,
):
    """Validate self-contained MP4 structure, security invariants, and media budget.

    Structural integrity, self-contained ``dref`` checks across all tracks,
    non-fragmented layout, and ``mdat`` range containment always run. When
    ``enforce_decode_budget=False`` (e.g. remote native/relay video
    understanding or seek-based keyframe sampling), local full-frame OpenCV
    frame/pixel caps are replaced by a bounded structural ceiling while
    ``max_duration_ms`` is still enforced.
    """
    duration_limit = max(1, int(max_duration_ms))
    frame_limit = max(1, int(max_frames))
    pixel_limit = max(1, int(max_pixels))
    if enforce_decode_budget:
        table_max = frame_limit
    else:
        estimated = (duration_limit // 1000) * 60
        table_max = min(
            MAX_CONTAINER_TABLE_CEILING,
            max(MAX_CONTAINER_TABLE_ENTRIES, frame_limit, estimated),
        )

    top = boxes(data, 0, len(data), allow_trailing_zeros=True)
    kinds = [b.kind for b in top]
    if kinds.count(b"ftyp") != 1 or kinds.count(b"moov") != 1 or b"mdat" not in kinds or b"moof" in kinds:
        invalid("host_video_format_unsupported")
    ftyp = next(b for b in top if b.kind == b"ftyp")
    if ftyp.end - ftyp.start < 8 or (ftyp.end - ftyp.start) % 4:
        invalid()
    movie = next(b for b in top if b.kind == b"moov")
    movie_boxes = boxes(data, movie.start, movie.end)
    if any(b.kind == b"mvex" for b in movie_boxes):
        invalid("host_video_format_unsupported")
    tracks = [local_track(data, t) for t in movie_boxes if t.kind == b"trak"]
    video = [t for t in tracks if t[0] == b"vide"]
    audio_tracks = sum(t[0] == b"soun" for t in tracks)
    if len(video) != 1 or len(tracks) > 17 or audio_tracks > 16:
        invalid("host_video_format_unsupported")
    _, mdia, table, ref_count = video[0]
    stsd = child(data, table, b"stsd")
    if stsd.end - stsd.start < 8 or u32(data, stsd.start + 4, stsd.end) != 1:
        invalid("host_video_format_unsupported")
    descriptions = boxes(data, stsd.start + 8, stsd.end)
    if len(descriptions) != 1:
        invalid()
    description = descriptions[0]
    if description.kind not in SUPPORTED_MP4_VIDEO_FOURCCS or description.end - description.start < 78:
        invalid("host_video_format_unsupported")
    reference, = struct.unpack_from(">H", data, description.start + 6)
    width, height = struct.unpack_from(">HH", data, description.start + 24)
    if not 1 <= reference <= ref_count:
        invalid("host_video_invalid", "video sample description has invalid data reference index")
    if width < 1 or height < 1:
        invalid("host_video_invalid", "video track declares non-positive dimensions")
    if width > 4096 or height > 4096:
        invalid("host_video_limit", "video resolution exceeds supported limit", subcode="resolution_limit")
    mdhd = child(data, mdia, b"mdhd")
    version = data[mdhd.start] if mdhd.start < mdhd.end else -1
    if version not in (0, 1) or mdhd.end - mdhd.start < (24 if version == 0 else 36):
        invalid()
    timescale = u32(data, mdhd.start + (12 if version == 0 else 20), mdhd.end)
    if not timescale:
        invalid()
    stts = entries(data, child(data, table, b"stts"), 8, maximum=table_max)
    times = [struct.unpack(">II", row) for row in stts]
    if any(n == 0 for n, _ in times):
        invalid("host_video_invalid", "video stts table contains zero-sample entry")
    count = sum(n for n, _ in times)
    # ISO/IEC 14496-12 allows zero-delta stts entries (common for trailing EOS
    # frames or duplicate VFR timestamps) as long as total track ticks stay positive.
    ticks = sum(n * duration for n, duration in times)
    if count < 1 or ticks < 1:
        invalid("host_video_invalid", "video track has no positive sample duration")
    duration_ms = (ticks * 1000 + timescale - 1) // timescale
    if duration_ms > duration_limit:
        invalid("host_video_limit", "video duration exceeds configured limit", subcode="duration_limit")
    if count > table_max:
        invalid("host_video_limit", "video sample count exceeds container table limit", subcode="budget_limit")
    if enforce_decode_budget and (count > frame_limit or width * height * count > pixel_limit):
        invalid("host_video_limit", "video frame or pixel count exceeds decode budget", subcode="budget_limit")
    stsz = child(data, table, b"stsz")
    if stsz.end - stsz.start < 12 or data[stsz.start:stsz.start + 4] != b"\0\0\0\0":
        invalid()
    fixed, samples = struct.unpack_from(">II", data, stsz.start + 4)
    if samples != count or stsz.start + 12 + (0 if fixed else count * 4) != stsz.end:
        invalid()
    sizes = (
        [fixed] * count
        if fixed
        else list(struct.unpack_from(f">{count}I", data, stsz.start + 12))
    )
    if any(not size for size in sizes):
        invalid()
    offsets = [b for b in boxes(data, table.start, table.end) if b.kind in (b"stco", b"co64")]
    if len(offsets) != 1:
        invalid()
    offset_table = offsets[0]
    chunks = [
        struct.unpack(">I" if offset_table.kind == b"stco" else ">Q", row)[0]
        for row in entries(
            data,
            offset_table,
            4 if offset_table.kind == b"stco" else 8,
            maximum=table_max,
        )
    ]
    mapping = [
        struct.unpack(">III", row)
        for row in entries(data, child(data, table, b"stsc"), 12, maximum=table_max)
    ]
    starts = [m[0] for m in mapping]
    if starts[0] != 1 or starts != sorted(set(starts)) or starts[-1] > len(chunks) or any(n < 1 or d != 1 for _, n, d in mapping):
        invalid()
    media = [(b.start, b.end) for b in top if b.kind == b"mdat"]
    sample, mapping_index, ranges = 0, 0, []
    for ordinal, offset in enumerate(chunks, 1):
        if mapping_index + 1 < len(mapping) and mapping[mapping_index + 1][0] == ordinal:
            mapping_index += 1
        n = mapping[mapping_index][1]
        if sample + n > count:
            invalid()
        end = offset + sum(sizes[sample:sample + n])
        if not any(start <= offset < end <= stop for start, stop in media):
            invalid()
        ranges.append((offset, end))
        sample += n
    ordered = sorted(ranges)
    if sample != count or any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
        invalid()
    return Movie(width, height, count, duration_ms, audio_tracks)


def _scan_top_level_boxes_tolerant(data: bytes) -> tuple[Box, ...]:
    """Scan valid top-level ISO BMFF boxes accepting all-zero EOF padding and rejecting non-zero garbage."""
    try:
        return tuple(boxes(data, 0, len(data), allow_trailing_zeros=True))
    except TaskError:
        return ()


def probe_mp4_fast_path_info(data: bytes) -> Mp4FastPathProbe:
    """Pure-Python MP4 duration, primary video codec FourCC, and fragmentation probe."""
    try:
        top = _scan_top_level_boxes_tolerant(data)
        if not top:
            return Mp4FastPathProbe()
        fragmented = any(b.kind == b"moof" for b in top)
        movie = next((b for b in top if b.kind == b"moov"), None)
        if movie is None:
            return Mp4FastPathProbe(fragmented=fragmented, has_moov=False)
        movie_boxes = boxes(data, movie.start, movie.end)
        if any(b.kind == b"mvex" for b in movie_boxes):
            fragmented = True
        video_fourcc: bytes | None = None
        duration_s: float | None = None
        has_video_stts = False
        for trak in movie_boxes:
            if trak.kind != b"trak":
                continue
            try:
                mdia = child(data, trak, b"mdia")
                hdlr = child(data, mdia, b"hdlr")
            except Exception:
                continue
            if hdlr.end - hdlr.start < 12 or data[hdlr.start + 8:hdlr.start + 12] != b"vide":
                continue
            try:
                stbl = child(data, child(data, mdia, b"minf"), b"stbl")
            except Exception:
                continue
            try:
                stsd = child(data, stbl, b"stsd")
                if stsd.end - stsd.start >= 8 and u32(data, stsd.start + 4, stsd.end) == 1:
                    descs = boxes(data, stsd.start + 8, stsd.end)
                    if len(descs) == 1:
                        video_fourcc = descs[0].kind
            except Exception:
                pass
            try:
                mdhd = child(data, mdia, b"mdhd")
                version = data[mdhd.start] if mdhd.start < mdhd.end else -1
                if version in (0, 1) and mdhd.end - mdhd.start >= (24 if version == 0 else 36):
                    timescale = u32(data, mdhd.start + (12 if version == 0 else 20), mdhd.end)
                    if timescale:
                        stts = entries(data, child(data, stbl, b"stts"), 8, maximum=MAX_CONTAINER_TABLE_CEILING)
                        times = [struct.unpack(">II", row) for row in stts]
                        if all(n > 0 for n, _ in times):
                            ticks = sum(n * dur for n, dur in times)
                            if ticks > 0:
                                duration_s = ticks / timescale
                                has_video_stts = True
            except Exception:
                pass
            break
        return Mp4FastPathProbe(
            duration_s=duration_s,
            video_fourcc=video_fourcc,
            fragmented=fragmented,
            has_moov=True,
            has_video_stts=has_video_stts,
        )
    except Exception:
        return Mp4FastPathProbe()


def probe_mp4_duration_seconds(data: bytes) -> float | None:
    """Lightweight pure-Python MP4 video-track duration probe (zero subprocesses)."""
    return probe_mp4_fast_path_info(data).duration_s
