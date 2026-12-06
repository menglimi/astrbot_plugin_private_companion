"""Role-wide activity timing for calendar and state maintenance."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import json
from typing import Any

from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.sources.privacy import redact_text
from .ownership import role_schedule_key


LIFE_LEASE_PREFIX = "role.state.life_lease.v1:"

LIFE_LEASE_MIN_MINUTES = 5
LIFE_LEASE_MAX_MINUTES = 240
LIFE_LEASE_ACTIVITY_MAX_CHARS = 80


def _clean_single_line(value: Any, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = redact_text(strip_internal_expression_protocol(value))
    return " ".join(cleaned.split())[:limit]


def _parse_iso_utc(raw: Any, fallback_tz=None) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None and fallback_tz is not None:
        parsed = parsed.replace(tzinfo=fallback_tz)
    return normalize_utc(parsed, field="continuity timestamp")


def life_lease_key(context: Any) -> str:
    return LIFE_LEASE_PREFIX + role_schedule_key(context)


def normalize_life_lease(raw: Any) -> dict[str, Any] | None:
    """Validate and bound a model-authored ``life_lease`` object.

    Accepted shapes:
    - Release: ``{"done": true}``
    - Active lease: ``{"activity": "<brief label>", "minutes": <int 5..240>}``
    """
    if not isinstance(raw, Mapping):
        return None
    if raw.get("done") is True:
        return {"done": True}
    activity = _clean_single_line(raw.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
    if not activity:
        return None
    raw_minutes = raw.get("minutes")
    if isinstance(raw_minutes, bool) or not isinstance(raw_minutes, (int, float)):
        return None
    try:
        minutes_int = int(round(float(raw_minutes)))
    except (TypeError, ValueError, OverflowError):
        return None
    if minutes_int <= 0:
        return None
    minutes_clamped = max(LIFE_LEASE_MIN_MINUTES, min(LIFE_LEASE_MAX_MINUTES, minutes_int))
    return {"activity": activity, "minutes": minutes_clamped}


def apply_life_lease(
    runtime: Any,
    context: Any,
    lease_payload: Any,
    *,
    at: datetime,
) -> dict[str, Any] | None:
    """Persist or release the role's generic ``life_lease`` in ``runtime_metadata``."""
    if runtime is None or context is None:
        return None
    normalized = normalize_life_lease(lease_payload)
    if normalized is None:
        return None
    now = normalize_utc(at, field="life lease timestamp")
    key = life_lease_key(context)
    record = {"updated_at": stamp(now)}
    if normalized.get("done") is True:
        record["done"] = True
    else:
        record["locked_until"] = stamp(now + timedelta(minutes=normalized["minutes"]))
    with runtime.transaction() as connection:
        changed = connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value
               WHERE COALESCE(CASE WHEN json_valid(runtime_metadata.value)
                   THEN json_extract(runtime_metadata.value, '$.updated_at') END, '') <= ?""",
            (key, encode(record), record["updated_at"]),
        ).rowcount
    return record if changed else None


def clear_life_lease(runtime: Any, context: Any) -> bool:
    """Explicitly clear any stored life lease for this role."""
    if runtime is None or context is None:
        return False
    with runtime.transaction() as connection:
        deleted = connection.execute(
            "DELETE FROM runtime_metadata WHERE key = ?",
            (life_lease_key(context),),
        ).rowcount
    return bool(deleted)


def read_active_life_lease(
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Return the active generic life lease when ``now < locked_until``, else ``None``."""
    if runtime is None or context is None:
        return None
    current = normalize_utc(now, field="life lease check time")
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (life_lease_key(context),),
    )
    if row is None or not row["value"]:
        return None
    try:
        saved = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    if not isinstance(saved, dict):
        return None
    locked_until = _parse_iso_utc(saved.get("locked_until"), fallback_tz=current.tzinfo)
    updated_at = _parse_iso_utc(saved.get("updated_at"), fallback_tz=current.tzinfo)
    if locked_until is None or current >= locked_until:
        return None
    remaining_seconds = max(0.0, (locked_until - current).total_seconds())
    return {
        "locked_until": stamp(locked_until),
        "updated_at": stamp(updated_at) if updated_at is not None else stamp(current),
        "remaining_minutes": max(1, int(round(remaining_seconds / 60.0))),
    }


def life_lease_guards_external_override(
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> bool:
    """True when an active generic life lease blocks external presence/room overrides."""
    return read_active_life_lease(runtime, context, now=now) is not None


def continuity_snapshot(runtime: Any, context: Any, *, now: datetime) -> dict[str, Any]:
    """Return a compact, privacy-safe continuity snapshot for external bridges and state reads."""
    lease = read_active_life_lease(runtime, context, now=now)
    return {
        "life_lease": lease,
        "active_episode": lease,
    }


__all__ = [
    "LIFE_LEASE_ACTIVITY_MAX_CHARS",
    "LIFE_LEASE_MAX_MINUTES",
    "LIFE_LEASE_MIN_MINUTES",
    "LIFE_LEASE_PREFIX",
    "apply_life_lease",
    "clear_life_lease",
    "continuity_snapshot",
    "life_lease_guards_external_override",
    "life_lease_key",
    "normalize_life_lease",
    "read_active_life_lease",
]
