"""Formal, path-free Memory Page API published by the V2 companion facade.

The adapter projects bounded calendar, state, journal and photo data into the
memory companion contract. Photo references are opaque and generation-bound.
Snapshots contain no filesystem paths, provider objects or host sessions.
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading
import time as time_mod
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.agenda.models import AgendaError, Schedule
from companion_v2.storage.image_payloads import MARKER_PREFIX, image_root, is_marker


COMPANION_PLUGIN_ID = "astrbot_plugin_private_companion"
MEMORY_PLUGIN_ID = "astrbot_plugin_memory_companion"
MEMORY_PAGE_API_FAMILY = "companion.memory-page"
MEMORY_PAGE_API_VERSION = "companion.memory-page-api.v1"
MEMORY_PAGE_SNAPSHOT_VERSION = "companion.memory-page-snapshot.v1"
MEMORY_PAGE_PHOTO_VERSION = "companion.memory-page-photo.v1"
MEMORY_PAGE_PHOTO_MAX_BYTES = 8 * 1024 * 1024
MEMORY_PAGE_MAX_DAY_PHOTOS = 8
MEMORY_PAGE_MAX_AVAILABLE_DATES = 180
_PHOTO_REF_TTL_SECONDS = 900.0
_PHOTO_REF_CACHE_MAX = 128
_PHOTO_REF_RE = re.compile(r"^mphoto_([0-9a-f]{12})_([A-Za-z0-9_-]{22})$")
_LOCAL_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MARKER_NAME_RE = re.compile(r"^[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")
_SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_DAILY_OUTFIT_PREFIX = "daily-outfit-photo.v1:"
_DAILY_OUTFIT_END = "daily-outfit-photo.v1;"
_EXTERNAL_ALBUM_PREFIX = "external-generated-album.v1:"
_EXTERNAL_ALBUM_END = "external-generated-album.v1;"
_NATIVE_CORE_TOOL_PREFIX = "astrbot.core-tool."
_NATIVE_CORE_TOOL_END = "astrbot.core-tool/"
_IMAGE_ACTIONS = ("image.generate", "image.edit", "image.mask_edit")
_PHOTO_KIND_PRIORITY = {"daily_outfit": 0, "life_photo": 1, "recent_photo": 2}
MEMORY_PAGE_CAPABILITIES = (
    "memory.page.snapshot.export",
    "memory.page.snapshot.path-free",
    "memory.page.snapshot.read-only",
    "memory.page.photo.read",
)
_SNAPSHOT_HASHED_FIELDS = (
    "version",
    "source_plugin_id",
    "instance_generation",
    "selected_date",
    "available_dates",
    "features",
    "coordination",
    "day",
)


@dataclass(frozen=True, slots=True)
class _ExportedPhoto:
    source_kind: str  # "file" | "payload_row" | "qzone_task"
    root: Path | None
    rel_name: str
    locator: tuple[Any, ...]
    size: int
    sha256: str
    mime_type: str
    expires_at: float


def _detect_photo_mime(content: bytes) -> str:
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(content) >= 12 and content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content.startswith(b"BM"):
        return "image/bmp"
    if (len(content) >= 12 and content[4:8] == b"ftyp"
            and content[8:12] in {b"avif", b"avis"}):
        return "image/avif"
    return ""


def _parse_iso_timestamp(value: Any, *, tz: ZoneInfo = _SHANGHAI_TZ) -> tuple[str, int]:
    """Return ``(local_YYYY_MM_DD, unix_seconds)`` in ``tz`` or ``('', 0)``."""
    if type(value) is not str or not value.strip():
        return "", 0
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return "", 0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=tz)
    local = moment.astimezone(tz)
    ts = int(moment.timestamp())
    if not 0 <= ts <= 10**10:
        ts = 0
    return local.date().isoformat(), ts


def _safe_marker_name(raw_marker: Any) -> str:
    if isinstance(raw_marker, str):
        try:
            raw_bytes = raw_marker.encode("ascii")
        except UnicodeEncodeError:
            return ""
    elif isinstance(raw_marker, (bytes, bytearray, memoryview)):
        raw_bytes = bytes(raw_marker)
    else:
        return ""
    if not is_marker(raw_bytes):
        return ""
    try:
        name = raw_bytes[len(MARKER_PREFIX):].decode("ascii", errors="strict")
    except UnicodeDecodeError:
        return ""
    return name if _MARKER_NAME_RE.fullmatch(name) is not None else ""


def _read_safe_file(root: Path, rel_name: str, *, max_bytes: int = MEMORY_PAGE_PHOTO_MAX_BYTES) -> bytes:
    """Safely read one validated filename directly beneath ``root`` without symlinks."""
    if not rel_name or _MARKER_NAME_RE.fullmatch(rel_name) is None:
        raise MemoryPageUnavailable("memory_page_photo_unavailable")
    try:
        resolved_root = root.resolve(strict=True)
        if not resolved_root.is_dir():
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        candidate = resolved_root / rel_name
        linfo = candidate.lstat()
        if stat.S_ISLNK(linfo.st_mode) or not stat.S_ISREG(linfo.st_mode):
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(resolved_root) or resolved.parent != resolved_root:
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        if linfo.st_size <= 0:
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        if linfo.st_size > max_bytes:
            raise MemoryPageUnavailable("memory_page_photo_too_large")
        with open(resolved, "rb") as stream:
            content = stream.read(max_bytes + 1)
    except MemoryPageUnavailable:
        raise
    except (OSError, RuntimeError, ValueError) as error:
        raise MemoryPageUnavailable("memory_page_photo_unavailable") from error
    if not content:
        raise MemoryPageUnavailable("memory_page_photo_unavailable")
    if len(content) > max_bytes:
        raise MemoryPageUnavailable("memory_page_photo_too_large")
    return content


def _opaque_token(secret: bytes, namespace: str, material: str) -> str:
    raw = hmac.new(secret, f"{namespace}:{material}".encode("utf-8"), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class MemoryPageUnavailable(ValueError):
    """Stable error code for the memory companion's formal bridge."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _zone_or_none(name: Any) -> ZoneInfo | None:
    if type(name) is not str:
        return None
    cleaned = name.strip()
    if not cleaned:
        return None
    try:
        return ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return None


def _local_today(tz: ZoneInfo | None = None) -> str:
    now = _local_now()
    if tz is not None:
        now = now.astimezone(tz)
    return now.date().isoformat()


def _local_now(tz: ZoneInfo | None = None) -> datetime:
    return datetime.now(tz or _SHANGHAI_TZ)


def _date(value: Any, *, allow_empty: bool = True) -> str:
    if value is None:
        value = ""
    if type(value) is not str or len(value) > 10:
        raise MemoryPageUnavailable("memory_page_snapshot_invalid_date")
    if not value and allow_empty:
        return ""
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise MemoryPageUnavailable("memory_page_snapshot_invalid_date") from error
    if parsed.isoformat() != value:
        raise MemoryPageUnavailable("memory_page_snapshot_invalid_date")
    return value


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8", "strict")


def _seal(payload: dict[str, Any]) -> dict[str, Any]:
    hashed = {field: payload[field] for field in _SNAPSHOT_HASHED_FIELDS}
    digest = hashlib.sha256(_canonical_json(hashed)).hexdigest()
    detached = dict(payload)
    detached["snapshot_id"] = f"memorypagesnap_{digest}"
    detached["snapshot_sha256"] = digest
    return detached


def _empty_snapshot(*, generation: str, selected_date: str) -> dict[str, Any]:
    payload = {
        "version": MEMORY_PAGE_SNAPSHOT_VERSION,
        "source_plugin_id": COMPANION_PLUGIN_ID,
        "instance_generation": generation,
        "selected_date": selected_date,
        "available_dates": [selected_date] if selected_date else [],
        "features": {
            "daily_plan_enabled": False,
            "detail_enhancement_enabled": False,
        },
        "coordination": {
            "available": True,
            "state": "ready",
            "reason_code": "",
        },
        "day": {
            "date": selected_date,
            "bot_name": "",
            "plan": {"date": "", "source": "none", "items": []},
            "current_item": {
                "index": None,
                "time": "",
                "activity": "",
                "mood": "",
                "message_seed": "",
            },
            "daily_state": {
                "date": "",
                "energy": None,
                "mood_bias": "",
                "sleep": "",
                "weather": "",
                "note": "",
            },
            "details": [],
            "photos": [],
            "diaries": [],
        },
    }
    return _seal(payload)


def _short(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text[:limit]


def _record_date(record: dict[str, Any]) -> str:
    slot = str((record.get("planning") or {}).get("slot") or "")
    for token in slot.split(":"):
        try:
            return date.fromisoformat(token).isoformat()
        except ValueError:
            continue
    schedule = record.get("schedule") or {}
    anchor = str(schedule.get("anchor") or "")
    try:
        moment = datetime.fromisoformat(anchor)
    except (TypeError, ValueError):
        return ""
    zone = str(schedule.get("timezone_name") or "")
    if moment.tzinfo is not None and zone:
        try:
            moment = moment.astimezone(ZoneInfo(zone))
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return moment.date().isoformat()


def _plan_item(record: dict[str, Any], *, clock: str, detail: Any) -> dict[str, Any]:
    return {
        "time": clock,
        "activity": _short(record.get("title"), 180),
        "mood": "",
        "message_seed": _short(detail, 220),
    }


def _anchor_item(record: dict[str, Any], schedule: Schedule) -> dict[str, Any]:
    anchor = str((record.get("schedule") or {}).get("anchor") or "")
    try:
        moment = datetime.fromisoformat(anchor)
        clock = moment.astimezone(schedule.zone()).strftime("%H:%M") if moment.tzinfo else ""
    except (TypeError, ValueError, AgendaError):
        clock = ""
    return _plan_item(record, clock=clock, detail=record.get("detail"))


def _day_occurrence_entries(
    record: dict[str, Any], schedule: Schedule, day: str
) -> list[dict[str, Any]]:
    """Expand one recurrence into the selected local day, exceptions included.

    The memory page must show the occurrence the chat prompt is working from,
    not the recurrence anchor: a weekly plan only lands on its own weekday and a
    moved or cancelled occurrence must disappear here too.
    """
    try:
        start = datetime.combine(date.fromisoformat(day), time(), schedule.zone())
    except (TypeError, ValueError, AgendaError):
        return []
    end = start + timedelta(days=1)
    try:
        duration = timedelta(minutes=max(0, int(record.get("duration_minutes") or 0)))
    except (TypeError, ValueError):
        duration = timedelta(0)
    exceptions = record.get("exceptions") if isinstance(record.get("exceptions"), dict) else {}
    details = record.get("details") if isinstance(record.get("details"), dict) else {}
    entries: list[dict[str, Any]] = []
    try:
        sequence = schedule.first_at_or_after(start - duration)
        while sequence is not None and len(entries) < 32:
            due = schedule.at(sequence)
            if due is None:
                break
            if str(sequence) in exceptions:
                moved = exceptions[str(sequence)]
                try:
                    due = datetime.fromisoformat(str(moved)) if moved else None
                except (TypeError, ValueError):
                    due = None
            if due is None:
                sequence += 1
                continue
            if due >= end:
                break
            if due + duration > start:
                refinement = details.get(str(sequence))
                entries.append({
                    "item": _plan_item(
                        record,
                        clock=due.astimezone(schedule.zone()).strftime("%H:%M"),
                        detail=refinement or record.get("detail"),
                    ),
                    "record_id": _short(record.get("id"), 160),
                    "sequence": sequence,
                    "starts_at": due,
                    "duration": duration,
                    "refinement": refinement,
                })
            sequence += 1
    except (AgendaError, ValueError, TypeError, OverflowError):
        return []
    return entries


def _restore_schedule(record: dict[str, Any]) -> Schedule | None:
    """Read a full recurrence record, or a legacy anchor-only shape as ``once``."""
    try:
        return Schedule.restore(record.get("schedule"))
    except (AgendaError, ValueError, TypeError, KeyError):
        pass
    data = record.get("schedule") if isinstance(record.get("schedule"), dict) else {}
    try:
        anchor = datetime.fromisoformat(str(data.get("anchor")))
        zone = str(data.get("timezone_name") or "Asia/Shanghai")
        return Schedule(anchor, zone)
    except (AgendaError, ValueError, TypeError):
        return None


def _calendar_entries(
    records: Any, selected_date: str = ""
) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    entries_by_date: dict[str, list[dict[str, Any]]] = {}
    dates: set[str] = set()
    for row in records:
        try:
            record = json.loads(row["record_json"])
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(record, dict) or record.get("kind") != "role_plan":
            continue
        if str(record.get("state") or "") not in ("accepted", "planned"):
            continue
        try:
            schedule = _restore_schedule(record)
        except (AgendaError, ValueError, TypeError, KeyError):
            schedule = None
        day = _record_date(record)
        if not day and schedule is None:
            continue
        if day:
            dates.add(day)
        if schedule is None:
            continue
        if selected_date:
            entries = _day_occurrence_entries(record, schedule, selected_date)
            if entries:
                entries_by_date.setdefault(selected_date, []).extend(entries)
                dates.add(selected_date)
        elif day:
            entries_by_date.setdefault(day, []).append({
                "item": _anchor_item(record, schedule),
                "record_id": _short(record.get("id"), 160),
                "sequence": None,
                "starts_at": None,
                "duration": timedelta(0),
                "refinement": None,
            })
    for entries in entries_by_date.values():
        entries.sort(key=lambda entry: (
            entry["item"]["time"], entry["item"]["activity"]
        ))
        for index, entry in enumerate(entries):
            entry["index"] = index
            entry["item"]["index"] = index
        del entries[18:]
    return entries_by_date, dates


def _calendar_plans(
    records: Any, selected_date: str = ""
) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    entries_by_date, dates = _calendar_entries(records, selected_date)
    plans = {
        day: [entry["item"] for entry in entries]
        for day, entries in entries_by_date.items()
    }
    return plans, dates


def _current_plan_item(
    entries: list[dict[str, Any]], selected_date: str, today: str, now: datetime
) -> dict[str, Any]:
    empty = {
        "index": None,
        "time": "",
        "activity": "",
        "mood": "",
        "message_seed": "",
    }
    if selected_date != today:
        return empty
    for entry in entries:
        starts_at = entry.get("starts_at")
        duration = entry.get("duration")
        if not isinstance(starts_at, datetime) or not isinstance(duration, timedelta):
            continue
        if duration <= timedelta(0):
            continue
        local_now = now.astimezone(starts_at.tzinfo)
        if starts_at <= local_now < starts_at + duration:
            return entry["item"]
    return empty


def _refinement_details(
    entries: list[dict[str, Any]], selected_date: str, secret: bytes
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for entry in entries:
        summary = _short(entry.get("refinement"), 180)
        if not summary:
            continue
        item = entry["item"]
        identifier = "detail_" + _opaque_token(
            secret,
            "id",
            f"{selected_date}:{entry.get('record_id', '')}:{entry.get('sequence')}:{summary}",
        )
        details.append({
            "id": identifier,
            "index": entry["index"],
            "status": "ready",
            "time": item["time"],
            "summary": summary,
            "today_events": [],
            "proactive_events": [],
            "state_variables": [],
        })
        if len(details) >= 18:
            break
    return details


def _daily_state(states: Any, selected_date: str) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for row in states:
        try:
            record = json.loads(row["record_json"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(record, dict) and isinstance(record.get("values"), dict):
            values = record["values"]
            break
    energy = values.get("energy")
    energy = energy if type(energy) is int and 0 <= energy <= 100 else None
    mood = values.get("mood")
    mood_bias = ""
    if isinstance(mood, dict):
        baseline = mood.get("baseline")
        if type(baseline) is int:
            mood_bias = str(baseline)
    return {
        "date": selected_date,
        "energy": energy,
        "mood_bias": _short(mood_bias, 80),
        "sleep": _short(values.get("sleep"), 80),
        "weather": _short(values.get("weather"), 80),
        "note": _short(values.get("presence") or values.get("health"), 180),
    }


def _diaries(rows: Any) -> list[dict[str, Any]]:
    diaries: list[dict[str, Any]] = []
    for row in rows:
        try:
            record = json.loads(row["content_json"])
        except (KeyError, TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        # V2 stores the journal under draft. Older rows have inline fields.
        draft = record.get("draft") if isinstance(record.get("draft"), dict) else {}
        body = _short(draft.get("body"), 520) or _short(record.get("body"), 520)
        summary = _short(draft.get("summary"), 220) or _short(record.get("summary"), 220) or body[:80]
        afterglow = _short(draft.get("afterglow"), 180) or _short(record.get("afterglow"), 180)
        kind = str(row["kind"] if "kind" in row.keys() else "")
        diaries.append({
            "date": _short(row["local_date"], 10),
            "summary": summary,
            "body": body,
            "share_seed": afterglow,
            "tags": [kind] if kind in ("diary", "dream") else [],
            "today_events": [],
            "proactive_events": [],
            "long_term_events": [],
        })
    return diaries[:8]


class MemoryPageAPI:
    """The exact formal methods consumed by the memory companion."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller
        self.instance_generation = uuid.uuid4().hex
        self._secret = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._photos: OrderedDict[str, _ExportedPhoto] = OrderedDict()

    def capabilities(self) -> dict[str, Any]:
        return {
            "plugin_id": COMPANION_PLUGIN_ID,
            "instance_generation": self.instance_generation,
            "api_family": MEMORY_PAGE_API_FAMILY,
            "api_version": MEMORY_PAGE_API_VERSION,
            "supported_task_versions": [
                MEMORY_PAGE_SNAPSHOT_VERSION,
                MEMORY_PAGE_PHOTO_VERSION,
            ],
            "capabilities": list(MEMORY_PAGE_CAPABILITIES),
            "lifecycle_state": "ready",
            "degraded_reasons": [],
        }

    def _qzone_reader(self):
        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        application = getattr(session, "application", None)
        generated = getattr(getattr(application, "messages", None), "generated_images", None)
        reader = getattr(generated, "read_qzone_life_image", None)
        return reader if callable(reader) else None

    def _collect_photo_candidates(self, runtime: Any, *, tz: ZoneInfo = _SHANGHAI_TZ) -> list[dict[str, Any]]:
        """Discover valid role-owned photo metadata without leaking filesystem paths."""
        raw_root = getattr(runtime, "data_root", None)
        if not isinstance(raw_root, (str, os.PathLike)):
            return []
        data_root = Path(raw_root)
        try:
            if not data_root.is_dir():
                return []
        except OSError:
            return []
        media_root = image_root(data_root)
        candidates: list[dict[str, Any]] = []

        # 1. Daily outfit photos (runtime_metadata: daily-outfit-photo.v1:<owner>:<YYYY-MM-DD>)
        try:
            outfit_rows = runtime.read_all(
                "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                (_DAILY_OUTFIT_PREFIX, _DAILY_OUTFIT_END),
            )
        except Exception:
            outfit_rows = ()
        for row in outfit_rows:
            try:
                key = str(row["key"] or "")
                local_date = key.rsplit(":", 1)[-1]
                if _LOCAL_DATE_RE.fullmatch(local_date) is None:
                    continue
                doc = json.loads(row["value"])
                photo = doc.get("photo") if isinstance(doc, dict) else None
                if not isinstance(photo, dict):
                    continue
                rel_name = _safe_marker_name(photo.get("marker"))
                expected_hash = str(photo.get("content_hash") or "").lower()
                if not rel_name or _HEX64_RE.fullmatch(expected_hash) is None:
                    continue
                if not (media_root / rel_name).is_file():
                    continue
                _, ts = _parse_iso_timestamp(photo.get("created_at"), tz=tz)
                candidates.append({
                    "date": local_date,
                    "kind": "daily_outfit",
                    "generated_at": ts,
                    "expected_hash": expected_hash,
                    "source_kind": "file",
                    "root": media_root,
                    "rel_name": rel_name,
                    "locator": (),
                    "dedup_key": expected_hash,
                })
            except Exception:
                continue

        # 2. External generated album photos (runtime_metadata: external-generated-album.v1:*)
        try:
            external_rows = runtime.read_all(
                "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                (_EXTERNAL_ALBUM_PREFIX, _EXTERNAL_ALBUM_END),
            )
        except Exception:
            external_rows = ()
        for row in external_rows:
            try:
                doc = json.loads(row["value"])
                if not isinstance(doc, dict):
                    continue
                rel_name = _safe_marker_name(doc.get("marker"))
                expected_hash = str(doc.get("content_hash") or "").lower()
                local_date, ts = _parse_iso_timestamp(doc.get("created_at"), tz=tz)
                if (not rel_name or not local_date
                        or _HEX64_RE.fullmatch(expected_hash) is None):
                    continue
                if not (media_root / rel_name).is_file():
                    continue
                candidates.append({
                    "date": local_date,
                    "kind": "recent_photo",
                    "generated_at": ts,
                    "expected_hash": expected_hash,
                    "source_kind": "file",
                    "root": media_root,
                    "rel_name": rel_name,
                    "locator": (),
                    "dedup_key": expected_hash,
                })
            except Exception:
                continue

        # 3. Native & conversation generated images (astrbot.core-tool.* -> conversation_image_payloads)
        try:
            native_rows = runtime.read_all(
                """SELECT json_extract(m.value, '$.created_at') AS created_at,
                          json_extract(m.value, '$.source.source_id') AS parent_id,
                          json_extract(m.value, '$.source.version.lineage_id') AS parent_lineage,
                          json_extract(m.value, '$.source.version.revision') AS parent_revision,
                          p.position AS position,
                          p.descriptor_json AS descriptor_json,
                          p.content AS content
                   FROM runtime_metadata m
                   JOIN sources ps
                     ON ps.source_id = json_extract(m.value, '$.source.source_id')
                    AND ps.lineage_id = json_extract(m.value, '$.source.version.lineage_id')
                    AND ps.source_revision = json_extract(m.value, '$.source.version.revision')
                    AND ps.state = 'active'
                   JOIN conversation_image_payloads p
                     ON p.parent_id = ps.source_id
                    AND p.parent_lineage = ps.lineage_id
                    AND p.parent_revision = ps.source_revision
                   JOIN sources s
                     ON s.source_id = p.source_id
                    AND s.lineage_id = p.source_lineage
                    AND s.source_revision = p.source_revision
                    AND s.state = 'active'
                   JOIN assets a
                     ON a.asset_id = p.asset_id
                    AND a.lineage_id = p.asset_lineage
                    AND a.asset_revision = p.asset_revision
                    AND a.state = 'active'
                   WHERE m.key >= ? AND m.key < ?
                     AND json_extract(m.value, '$.state') = 'succeeded'
                     AND json_extract(m.value, '$.action') IN (?,?,?)""",
                (_NATIVE_CORE_TOOL_PREFIX, _NATIVE_CORE_TOOL_END, *_IMAGE_ACTIONS),
            )
        except Exception:
            native_rows = ()
        for row in native_rows:
            try:
                local_date, ts = _parse_iso_timestamp(row["created_at"], tz=tz)
                if not local_date:
                    continue
                descriptor = json.loads(row["descriptor_json"])
                expected_hash = str(descriptor.get("content_hash") or "").lower() if isinstance(descriptor, dict) else ""
                if _HEX64_RE.fullmatch(expected_hash) is None:
                    expected_hash = ""
                raw_content = row["content"]
                rel_name = _safe_marker_name(raw_content)
                if rel_name:
                    if not (media_root / rel_name).is_file():
                        continue
                    candidates.append({
                        "date": local_date,
                        "kind": "recent_photo",
                        "generated_at": ts,
                        "expected_hash": expected_hash,
                        "source_kind": "file",
                        "root": media_root,
                        "rel_name": rel_name,
                        "locator": (),
                        "dedup_key": expected_hash or f"file:{rel_name}",
                    })
                elif isinstance(raw_content, (bytes, bytearray, memoryview)) and bytes(raw_content):
                    locator = (
                        str(row["parent_id"]),
                        str(row["parent_lineage"]),
                        int(row["parent_revision"]),
                        int(row["position"]),
                    )
                    candidates.append({
                        "date": local_date,
                        "kind": "recent_photo",
                        "generated_at": ts,
                        "expected_hash": expected_hash,
                        "source_kind": "payload_row",
                        "root": None,
                        "rel_name": "",
                        "locator": locator,
                        "dedup_key": expected_hash or f"row:{locator}",
                    })
            except Exception:
                continue

        # 4. QZone life photos (execution_tasks: qzone.life_image -> native_image store via live reader)
        qzone_reader = self._qzone_reader()
        if qzone_reader is not None:
            try:
                qzone_rows = runtime.read_all(
                    "SELECT task_id, created_at, record_json FROM execution_tasks "
                    "WHERE kind = 'qzone.life_image' AND state = 'succeeded'",
                    (),
                )
            except Exception:
                qzone_rows = ()
            for row in qzone_rows:
                try:
                    local_date, ts = _parse_iso_timestamp(row["created_at"], tz=tz)
                    if not local_date:
                        continue
                    record = json.loads(row["record_json"])
                    if (not isinstance(record, dict)
                            or record.get("effect") != "committed"
                            or not record.get("operation_id")
                            or not record.get("receipt_ref")):
                        continue
                    from companion_v2.execution.models import TaskSpec
                    spec = TaskSpec.restore(record["spec"])
                    meta_only = qzone_reader(
                        spec, record["operation_id"], record["receipt_ref"], load_content=False,
                    )
                    if meta_only is None:
                        continue
                    metadata, _ = meta_only
                    expected_hash = str(metadata.get("sha256") or "").lower() if isinstance(metadata, dict) else ""
                    candidates.append({
                        "date": local_date,
                        "kind": "life_photo",
                        "generated_at": ts,
                        "expected_hash": expected_hash if _HEX64_RE.fullmatch(expected_hash) else "",
                        "source_kind": "qzone_task",
                        "root": None,
                        "rel_name": "",
                        "locator": (str(row["task_id"]),),
                        "dedup_key": expected_hash or f"qzone:{row['task_id']}",
                    })
                except Exception:
                    continue

        return candidates

    def _load_candidate_bytes(self, runtime: Any, source_kind: str, root: Path | None,
                              rel_name: str, locator: tuple[Any, ...]) -> bytes:
        if source_kind == "file":
            if root is None:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            return _read_safe_file(root, rel_name, max_bytes=MEMORY_PAGE_PHOTO_MAX_BYTES)
        if source_kind == "payload_row":
            if len(locator) != 4:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            read_one = getattr(runtime, "read_one", None)
            if not callable(read_one):
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            try:
                row = read_one(
                    """SELECT p.content FROM conversation_image_payloads p
                       JOIN sources ps
                         ON ps.source_id = p.parent_id
                        AND ps.lineage_id = p.parent_lineage
                        AND ps.source_revision = p.parent_revision
                        AND ps.state = 'active'
                       JOIN sources s
                         ON s.source_id = p.source_id
                        AND s.lineage_id = p.source_lineage
                        AND s.source_revision = p.source_revision
                        AND s.state = 'active'
                       JOIN assets a
                         ON a.asset_id = p.asset_id
                        AND a.lineage_id = p.asset_lineage
                        AND a.asset_revision = p.asset_revision
                        AND a.state = 'active'
                       WHERE p.parent_id = ? AND p.parent_lineage = ?
                         AND p.parent_revision = ? AND p.position = ?""",
                    locator,
                )
            except sqlite3.Error as error:
                raise MemoryPageUnavailable("memory_page_photo_read_failed") from error
            if row is None:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            raw = row["content"]
            marker_name = _safe_marker_name(raw)
            if marker_name:
                raw_root = getattr(runtime, "data_root", None)
                if not isinstance(raw_root, (str, os.PathLike)):
                    raise MemoryPageUnavailable("memory_page_photo_unavailable")
                return _read_safe_file(image_root(Path(raw_root)), marker_name,
                                       max_bytes=MEMORY_PAGE_PHOTO_MAX_BYTES)
            if isinstance(raw, memoryview):
                content = raw.tobytes()
            elif isinstance(raw, (bytes, bytearray)):
                content = bytes(raw)
            else:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            if not content:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            if len(content) > MEMORY_PAGE_PHOTO_MAX_BYTES:
                raise MemoryPageUnavailable("memory_page_photo_too_large")
            return content
        if source_kind == "qzone_task":
            qzone_reader = self._qzone_reader()
            read_one = getattr(runtime, "read_one", None)
            if qzone_reader is None or not callable(read_one) or len(locator) != 1:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            try:
                row = read_one(
                    "SELECT record_json FROM execution_tasks "
                    "WHERE task_id = ? AND kind = 'qzone.life_image' AND state = 'succeeded'",
                    locator,
                )
                if row is None:
                    raise MemoryPageUnavailable("memory_page_photo_unavailable")
                record = json.loads(row["record_json"])
                from companion_v2.execution.models import TaskSpec
                spec = TaskSpec.restore(record["spec"])
                loaded = qzone_reader(
                    spec, record["operation_id"], record["receipt_ref"], load_content=True,
                )
            except MemoryPageUnavailable:
                raise
            except Exception as error:
                raise MemoryPageUnavailable("memory_page_photo_unavailable") from error
            if loaded is None:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            _meta, content = loaded
            if not isinstance(content, bytes) or not content:
                raise MemoryPageUnavailable("memory_page_photo_unavailable")
            if len(content) > MEMORY_PAGE_PHOTO_MAX_BYTES:
                raise MemoryPageUnavailable("memory_page_photo_too_large")
            return content
        raise MemoryPageUnavailable("memory_page_photo_unavailable")

    def _stage_day_photos(
        self,
        runtime: Any,
        candidates: list[dict[str, Any]],
        selected_date: str,
    ) -> tuple[list[dict[str, Any]], list[tuple[str, _ExportedPhoto]]]:
        if not selected_date or not candidates:
            return [], []
        matching = [item for item in candidates if item["date"] == selected_date]
        if not matching:
            return [], []
        # Deduplicate by content hash while keeping highest-priority photo kind & newest timestamp.
        by_key: dict[str, dict[str, Any]] = {}
        for item in matching:
            key = item["dedup_key"]
            prior = by_key.get(key)
            if prior is None:
                by_key[key] = item
                continue
            if (_PHOTO_KIND_PRIORITY.get(item["kind"], 9), -item["generated_at"]) < (
                    _PHOTO_KIND_PRIORITY.get(prior["kind"], 9), -prior["generated_at"]):
                by_key[key] = item
        ordered = sorted(
            by_key.values(),
            key=lambda item: (-item["generated_at"], _PHOTO_KIND_PRIORITY.get(item["kind"], 9), item["dedup_key"]),
        )[:MEMORY_PAGE_MAX_DAY_PHOTOS]

        photos: list[dict[str, Any]] = []
        staged: list[tuple[str, _ExportedPhoto]] = []
        seen_ids: set[str] = set()
        for item in ordered:
            try:
                content = self._load_candidate_bytes(
                    runtime, item["source_kind"], item["root"], item["rel_name"], item["locator"],
                )
                mime_type = _detect_photo_mime(content)
                if not mime_type:
                    raise MemoryPageUnavailable("memory_page_photo_unsupported")
                digest = hashlib.sha256(content).hexdigest()
                if item["expected_hash"] and not hmac.compare_digest(digest, item["expected_hash"]):
                    raise MemoryPageUnavailable("memory_page_photo_changed")
                photo_id = "photo_" + _opaque_token(
                    self._secret, "id", f"{selected_date}:{item['kind']}:{digest}",
                )
                if photo_id in seen_ids:
                    continue
                seen_ids.add(photo_id)
                ref_token = _opaque_token(
                    self._secret,
                    "ref",
                    f"{self.instance_generation}:{item['source_kind']}:{item['rel_name']}:{item['locator']}:{digest}",
                )
                photo_ref = f"mphoto_{self.instance_generation[:12]}_{ref_token}"
                record = _ExportedPhoto(
                    source_kind=item["source_kind"],
                    root=item["root"],
                    rel_name=item["rel_name"],
                    locator=item["locator"],
                    size=len(content),
                    sha256=digest,
                    mime_type=mime_type,
                    expires_at=0.0,
                )
                staged.append((photo_ref, record))
                photos.append({
                    "id": photo_id,
                    "date": selected_date,
                    "kind": item["kind"],
                    "generated_at": item["generated_at"],
                    "available": True,
                    "error_code": "",
                    "photo_ref": photo_ref,
                })
            except MemoryPageUnavailable as error:
                photo_id = "photo_" + _opaque_token(
                    self._secret, "id", f"{selected_date}:{item['kind']}:{item['dedup_key']}",
                )
                if photo_id in seen_ids:
                    continue
                seen_ids.add(photo_id)
                photos.append({
                    "id": photo_id,
                    "date": selected_date,
                    "kind": item["kind"],
                    "generated_at": item["generated_at"],
                    "available": False,
                    "error_code": error.code,
                    "photo_ref": "",
                })
        return photos, staged

    def _commit_photo_refs(self, staged: list[tuple[str, _ExportedPhoto]]) -> None:
        if not staged:
            return
        expires_at = time_mod.monotonic() + _PHOTO_REF_TTL_SECONDS
        with self._lock:
            for photo_ref, record in staged:
                self._photos[photo_ref] = _ExportedPhoto(
                    source_kind=record.source_kind,
                    root=record.root,
                    rel_name=record.rel_name,
                    locator=record.locator,
                    size=record.size,
                    sha256=record.sha256,
                    mime_type=record.mime_type,
                    expires_at=expires_at,
                )
                self._photos.move_to_end(photo_ref)
            while len(self._photos) > _PHOTO_REF_CACHE_MAX:
                self._photos.popitem(last=False)

    @staticmethod
    def _detail_enhancement_enabled(runtime: Any) -> bool:
        """Read whether any role has enabled V2 role-state detail enhancement."""
        try:
            from companion_v2.configuration.store import open_configuration_store

            store = open_configuration_store(runtime) or runtime
            rows = store.read_all(
                """SELECT v.value_json, t.target_json
                   FROM configuration_values AS v
                   JOIN configuration_targets AS t USING (target_key)
                   WHERE v.field_id = ?
                   ORDER BY t.updated_at DESC, t.target_key""",
                ("role.state.enabled",),
            )
            installation_id = str(getattr(runtime, "installation_id", "") or "")
            for row in rows:
                try:
                    target = json.loads(row["target_json"])
                    enabled = json.loads(row["value_json"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not isinstance(target, dict) or target.get("layer") != "role":
                    continue
                if installation_id and target.get("installation_id") != installation_id:
                    continue
                if enabled is True or (
                    isinstance(enabled, str) and enabled.strip().lower() == "true"
                ):
                    return True
        except Exception:
            return False
        return False

    def _resolve_timezone(self, runtime: Any = None) -> ZoneInfo:
        """Resolve the effective role/installation timezone, falling back to Asia/Shanghai."""
        from companion_v2.role_work.life.timezone_policy import effective_conversation_timezone

        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        application = getattr(session, "application", None)
        app_runtime = getattr(application, "runtime", None) or runtime
        perception_settings = getattr(application, "perception_settings", None)
        target = getattr(getattr(session, "profile", None), "target", None)
        if perception_settings is not None and target is not None:
            try:
                now_fn = getattr(getattr(application, "tasks", None), "now", None)
                at = now_fn() if callable(now_fn) else _local_now()
                captured = perception_settings.capture(target, at)
                settings_map = captured.get("settings") if isinstance(captured, dict) else None
                raw_tz = settings_map.get("calendar_timezone") if isinstance(settings_map, dict) else None
                effective_tz = effective_conversation_timezone(app_runtime, raw_tz, context=target)
                zone = _zone_or_none(effective_tz)
                if zone is not None:
                    return zone
            except Exception:
                pass
        if app_runtime is not None:
            try:
                from companion_v2.configuration.store import open_configuration_store

                store = open_configuration_store(app_runtime) or app_runtime
                installation_id = str(getattr(app_runtime, "installation_id", "") or "")
                try:
                    mode_rows = store.read_all(
                        """SELECT v.field_id, v.value_json, t.target_json
                           FROM configuration_values AS v
                           JOIN configuration_targets AS t USING (target_key)
                           WHERE v.field_id IN (?, ?)
                           ORDER BY t.updated_at DESC, t.target_key""",
                        ("role.life.timezone_mode", "proactive.contact.quiet_timezone"),
                    )
                except Exception:
                    mode_rows = ()
                resolved_mode = None
                quiet_zone = None
                for row in mode_rows:
                    try:
                        field_id = row["field_id"]
                        target_doc = json.loads(row["target_json"])
                        val = json.loads(row["value_json"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if not isinstance(target_doc, dict):
                        continue
                    if installation_id and target_doc.get("installation_id") != installation_id:
                        continue
                    if field_id == "role.life.timezone_mode" and resolved_mode is None:
                        if target_doc.get("layer") == "role" and val in ("follow_user", "role_city"):
                            resolved_mode = val
                    elif field_id == "proactive.contact.quiet_timezone" and quiet_zone is None:
                        quiet_zone = _zone_or_none(val)
                if resolved_mode == "follow_user" and quiet_zone is not None:
                    return quiet_zone

                rows = store.read_all(
                    """SELECT v.value_json, t.target_json
                       FROM configuration_values AS v
                       JOIN configuration_targets AS t USING (target_key)
                       WHERE v.field_id = ?
                       ORDER BY t.updated_at DESC, t.target_key""",
                    ("conversation.perception.calendar_timezone",),
                )
                installation_zone = None
                for row in rows:
                    try:
                        target_doc = json.loads(row["target_json"])
                        raw_tz = json.loads(row["value_json"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if not isinstance(target_doc, dict):
                        continue
                    if installation_id and target_doc.get("installation_id") != installation_id:
                        continue
                    zone = _zone_or_none(raw_tz)
                    if zone is None:
                        continue
                    if target_doc.get("layer") == "role":
                        return zone
                    if target_doc.get("layer") == "installation" and installation_zone is None:
                        installation_zone = zone
                if installation_zone is not None:
                    return installation_zone
            except Exception:
                pass
        for candidate in (
            getattr(getattr(application, "messages", None), "timezone_name", None),
            getattr(self.controller, "timezone_name", None),
        ):
            zone = _zone_or_none(candidate)
            if zone is not None:
                return zone
        return _SHANGHAI_TZ

    def _export_snapshot_sync(self, runtime: Any, requested: str) -> dict[str, Any]:
        try:
            tz = self._resolve_timezone(runtime)
            records = runtime.read_all("SELECT record_json FROM calendar_records", ())
            states = runtime.read_all(
                "SELECT record_json FROM role_state_records ORDER BY updated_at DESC LIMIT 1", ())
            journal_dates = runtime.read_all(
                "SELECT DISTINCT local_date FROM role_journals WHERE state = 'active'", ())
            plans, dates = _calendar_plans(records, "")
            now = _local_now().astimezone(tz)
            today = now.date().isoformat()
            today_items = _calendar_plans(records, today)[0].get(today, []) if today else []
            if today_items:
                dates.add(today)
            for row in journal_dates:
                text = str(row["local_date"] or "")
                if len(text) == 10:
                    dates.add(text)
            photo_candidates = self._collect_photo_candidates(runtime, tz=tz)
            for candidate in photo_candidates:
                if candidate["date"]:
                    dates.add(candidate["date"])
            # 无指定日期时，selected_date 必须落在 available_dates 内，并与最新
            # 可用日期一致；否则记忆插件会以 memory_page_snapshot_malformed 拒绝。
            selected = requested or (max(dates) if dates else "")
            entries_by_date, selected_dates = (
                _calendar_entries(records, selected) if selected else ({}, set())
            )
            dates.update(selected_dates)
            entries = entries_by_date.get(selected, [])
            items = [entry["item"] for entry in entries]
            if items:
                dates.add(selected)
            journals = runtime.read_all(
                "SELECT content_json, kind, local_date FROM role_journals "
                "WHERE local_date = ? AND state = 'active'", (selected,))
            day_photos, staged_photos = self._stage_day_photos(runtime, photo_candidates, selected)
            details = _refinement_details(entries, selected, self._secret)
            detail_enhancement_enabled = self._detail_enhancement_enabled(runtime)
            current_item = _current_plan_item(entries, selected, today, now)
        except Exception as error:
            raise MemoryPageUnavailable("memory_page_snapshot_state_unavailable") from error
        self._commit_photo_refs(staged_photos)
        state = _daily_state(states, selected)
        diaries = _diaries(journals)
        available_dates = sorted(dates, reverse=True)[:MEMORY_PAGE_MAX_AVAILABLE_DATES]
        payload = {
            "version": MEMORY_PAGE_SNAPSHOT_VERSION,
            "source_plugin_id": COMPANION_PLUGIN_ID,
            "instance_generation": self.instance_generation,
            "selected_date": selected,
            "available_dates": available_dates,
            "features": {
                "daily_plan_enabled": True,
                "detail_enhancement_enabled": detail_enhancement_enabled,
            },
            "coordination": {
                "available": True,
                "state": "ready",
                "reason_code": "",
            },
            "day": {
                "date": selected,
                "bot_name": "",
                "plan": {
                    "date": selected if items else "",
                    "source": (
                        "live" if current_item["index"] is not None
                        else "history" if items
                        else "none"
                    ),
                    "items": items,
                },
                "current_item": current_item,
                "daily_state": state,
                "details": details,
                "photos": day_photos,
                "diaries": diaries,
            },
        }
        return _seal(payload)

    async def export_snapshot(
        self,
        *,
        target_plugin_id: str = MEMORY_PLUGIN_ID,
        selected_date: str = "",
    ) -> dict[str, Any]:
        if target_plugin_id != MEMORY_PLUGIN_ID:
            raise MemoryPageUnavailable("memory_page_snapshot_state_unavailable")
        requested = _date(selected_date)
        runtime = getattr(self.controller, "runtime", None)
        if runtime is None:
            return _empty_snapshot(generation=self.instance_generation,
                                   selected_date=requested or _local_today(self._resolve_timezone(None)))
        return await asyncio.to_thread(self._export_snapshot_sync, runtime, requested)

    def _read_photo_sync(self, runtime: Any, photo_ref: str, record: _ExportedPhoto) -> dict[str, Any]:
        if time_mod.monotonic() >= record.expires_at:
            raise MemoryPageUnavailable("memory_page_photo_ref_expired")
        content = self._load_candidate_bytes(
            runtime, record.source_kind, record.root, record.rel_name, record.locator,
        )
        mime_type = _detect_photo_mime(content)
        if not mime_type:
            raise MemoryPageUnavailable("memory_page_photo_unsupported")
        digest = hashlib.sha256(content).hexdigest()
        if (len(content) != record.size
                or mime_type != record.mime_type
                or not hmac.compare_digest(digest, record.sha256)):
            raise MemoryPageUnavailable("memory_page_photo_changed")
        return {
            "version": MEMORY_PAGE_PHOTO_VERSION,
            "source_plugin_id": COMPANION_PLUGIN_ID,
            "instance_generation": self.instance_generation,
            "photo_ref": photo_ref,
            "mime_type": mime_type,
            "size": len(content),
            "sha256": digest,
            "content_base64": base64.b64encode(content).decode("ascii"),
        }

    async def read_photo(
        self,
        *,
        target_plugin_id: str = MEMORY_PLUGIN_ID,
        photo_ref: str = "",
    ) -> dict[str, Any]:
        if target_plugin_id != MEMORY_PLUGIN_ID:
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        runtime = getattr(self.controller, "runtime", None)
        if runtime is None:
            raise MemoryPageUnavailable("memory_page_photo_unavailable")
        if type(photo_ref) is not str or len(photo_ref) > 48:
            raise MemoryPageUnavailable("memory_page_photo_ref_invalid")
        match = _PHOTO_REF_RE.fullmatch(photo_ref)
        if match is None:
            raise MemoryPageUnavailable("memory_page_photo_ref_invalid")
        if match.group(1) != self.instance_generation[:12]:
            raise MemoryPageUnavailable("memory_page_photo_ref_stale")
        with self._lock:
            record = self._photos.get(photo_ref)
            if record is None:
                raise MemoryPageUnavailable("memory_page_photo_ref_expired")
            if time_mod.monotonic() >= record.expires_at:
                self._photos.pop(photo_ref, None)
                raise MemoryPageUnavailable("memory_page_photo_ref_expired")
            self._photos.move_to_end(photo_ref)
        return await asyncio.to_thread(self._read_photo_sync, runtime, photo_ref, record)

    def _recall_index_target(self):
        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        application = getattr(session, "application", None)
        memory = getattr(application, "memory", None)
        query = getattr(memory, "query", None)
        recall_index = getattr(query, "recall_index", None)
        context = getattr(getattr(session, "profile", None), "target", None)
        if recall_index is None or context is None:
            return None, None
        return recall_index, context

    def _recall_index_preview_sync(self) -> dict[str, Any]:
        recall_index, context = self._recall_index_target()
        if recall_index is None or context is None:
            return {
                "unavailable_source_docs": 0,
                "unavailable_pruned_count": 0,
                "total_documents": 0,
                "partitions_with_unavailable": 0,
                "truncated": False,
                "by_producer": {},
                "by_reason": {},
                "preview_token": "",
                "preview_only": True,
            }
        try:
            return recall_index.inspect_unavailable(context)
        except Exception as error:
            raise MemoryPageUnavailable("memory_page_recall_diagnostics_unavailable") from error

    def _recall_index_prune_sync(self, expected_preview_token: str) -> dict[str, Any]:
        recall_index, context = self._recall_index_target()
        if recall_index is None or context is None:
            raise MemoryPageUnavailable("memory_page_recall_diagnostics_unavailable")
        if type(expected_preview_token) is not str or not expected_preview_token.strip():
            raise MemoryPageUnavailable("memory_page_recall_prune_token_required")
        from companion_v2.execution.models import TaskError
        try:
            return recall_index.prune_unavailable_for_context(
                context, expected_preview_token=expected_preview_token.strip(),
            )
        except TaskError as error:
            raise MemoryPageUnavailable(error.code) from error
        except Exception as error:
            raise MemoryPageUnavailable("memory_page_recall_prune_failed") from error

    async def recall_index_diagnostics(
        self,
        *,
        target_plugin_id: str = MEMORY_PLUGIN_ID,
    ) -> dict[str, Any]:
        """Read-only diagnostics exposing ``unavailable_source_docs`` without filesystem paths."""
        if target_plugin_id != MEMORY_PLUGIN_ID:
            raise MemoryPageUnavailable("memory_page_recall_diagnostics_unavailable")
        return await asyncio.to_thread(self._recall_index_preview_sync)

    async def preview_prune_unavailable_recall_docs(
        self,
        *,
        target_plugin_id: str = MEMORY_PLUGIN_ID,
    ) -> dict[str, Any]:
        """Read-only preview of permanently sourceless recall projection docs eligible for cleanup."""
        return await self.recall_index_diagnostics(target_plugin_id=target_plugin_id)

    async def prune_unavailable_recall_docs(
        self,
        *,
        target_plugin_id: str = MEMORY_PLUGIN_ID,
        expected_preview_token: str = "",
    ) -> dict[str, Any]:
        """Confirm pruning of previewed permanently sourceless recall projection docs."""
        if target_plugin_id != MEMORY_PLUGIN_ID:
            raise MemoryPageUnavailable("memory_page_recall_diagnostics_unavailable")
        return await asyncio.to_thread(self._recall_index_prune_sync, expected_preview_token)


__all__ = [
    "MEMORY_PAGE_API_FAMILY",
    "MEMORY_PAGE_API_VERSION",
    "MEMORY_PAGE_CAPABILITIES",
    "MEMORY_PAGE_PHOTO_VERSION",
    "MEMORY_PAGE_SNAPSHOT_VERSION",
    "MemoryPageAPI",
    "MemoryPageUnavailable",
]
