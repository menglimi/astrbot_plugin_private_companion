"""LLM-native life continuity primitives: generic activity leases and cross-channel self-utterance memory.

Design principles:
- Zero hardcoded activity-duration tables and zero brittle regex dictionaries.
  Activity labels and durations are decided by the foreground LLM in ``<pc_meta>``
  and stored as one generic, bounded lease record in ``runtime_metadata``.
- Cross-channel continuity without privacy leakage: the rolling ring buffer keeps
  ONLY the character's own recent sent replies (last 6 within 120 minutes) across
  private and group chats, stripped of protocol tags and redacted — never storing
  user IDs, group IDs, or third-party chat text.
- Pure ``companion_v2`` module: never imports host packages.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import json
from typing import Any

from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.execution.models import encode, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.sources.privacy import redact_text
from .ownership import role_schedule_key


LIFE_LEASE_PREFIX = "role.state.life_lease.v1:"
SELF_UTTERANCES_PREFIX = "role.state.recent_self_utterances.v1:"

LIFE_LEASE_MIN_MINUTES = 5
LIFE_LEASE_MAX_MINUTES = 240
LIFE_LEASE_ACTIVITY_MAX_CHARS = 80

SELF_UTTERANCE_MAX_ITEMS = 6
SELF_UTTERANCE_WINDOW_MINUTES = 120
SELF_UTTERANCE_MAX_CHARS = 180
_CLOCK_SKEW_TOLERANCE_SECONDS = 5.0


def _clean_single_line(value: Any, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = redact_text(strip_internal_expression_protocol(value))
    return " ".join(cleaned.split())[:limit]


def _scope_kind_label(context: Any, source_scope: str | None = None) -> str:
    if isinstance(source_scope, str) and source_scope.strip().lower() in ("private", "group"):
        return source_scope.strip().lower()
    kind = getattr(getattr(context, "scope", None), "kind", None)
    if kind is ScopeKind.GROUP or str(getattr(kind, "value", kind or "")).lower() == "group":
        return "group"
    return "private"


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


def self_utterances_key(context: Any) -> str:
    return SELF_UTTERANCES_PREFIX + role_schedule_key(context)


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
    source_scope: str | None = None,
) -> dict[str, Any] | None:
    """Persist or release the role's generic ``life_lease`` in ``runtime_metadata``."""
    if runtime is None or context is None:
        return None
    normalized = normalize_life_lease(lease_payload)
    if normalized is None:
        return None
    now = normalize_utc(at, field="life lease timestamp")
    key = life_lease_key(context)
    if normalized.get("done") is True:
        with runtime.transaction() as connection:
            deleted = connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (key,),
            ).rowcount
        return {"released": bool(deleted), "done": True, "updated_at": stamp(now)}
    locked_until = now + timedelta(minutes=normalized["minutes"])
    record = {
        "activity": normalized["activity"],
        "locked_until": stamp(locked_until),
        "updated_at": stamp(now),
        "source_scope": _scope_kind_label(context, source_scope),
    }
    with runtime.transaction() as connection:
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, encode(record)),
        )
    return dict(record)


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
    activity = _clean_single_line(saved.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
    locked_until = _parse_iso_utc(saved.get("locked_until"), fallback_tz=current.tzinfo)
    updated_at = _parse_iso_utc(saved.get("updated_at"), fallback_tz=current.tzinfo)
    if not activity or locked_until is None or current >= locked_until:
        return None
    remaining_seconds = max(0.0, (locked_until - current).total_seconds())
    return {
        "activity": activity,
        "locked_until": stamp(locked_until),
        "updated_at": stamp(updated_at) if updated_at is not None else stamp(current),
        "source_scope": _scope_kind_label(context, saved.get("source_scope")),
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


def record_self_utterance(
    runtime: Any,
    context: Any,
    text: Any,
    *,
    at: datetime,
    scope_kind: str | None = None,
    max_items: int = SELF_UTTERANCE_MAX_ITEMS,
    window_minutes: int = SELF_UTTERANCE_WINDOW_MINUTES,
) -> tuple[dict[str, str], ...]:
    """Append the character's own sent reply excerpt to the cross-channel rolling buffer.

    Stores ONLY ``{at, scope_kind, text}`` (never user IDs, group IDs, or user text)
    so ``role.state.maintain`` sees what the character herself just stated in either
    private or group chat.
    """
    if runtime is None or context is None:
        return ()
    excerpt = _clean_single_line(text, limit=SELF_UTTERANCE_MAX_CHARS)
    if not excerpt:
        return ()
    now = normalize_utc(at, field="self utterance timestamp")
    limit = max(1, min(8, int(max_items)))
    cutoff = now - timedelta(minutes=max(1, int(window_minutes)))
    key = self_utterances_key(context)
    scope_label = _scope_kind_label(context, scope_kind)
    entry = {"at": stamp(now), "scope_kind": scope_label, "text": excerpt}

    with runtime.transaction() as connection:
        row = connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (key,),
        ).fetchone()
        existing: list[dict[str, str]] = []
        if row is not None and row["value"]:
            try:
                loaded = json.loads(row["value"])
                if isinstance(loaded, list):
                    existing = [item for item in loaded if isinstance(item, dict)]
            except (TypeError, ValueError):
                existing = []
        kept: list[tuple[datetime, dict[str, str]]] = []
        for item in existing:
            item_text = _clean_single_line(item.get("text"), limit=SELF_UTTERANCE_MAX_CHARS)
            item_at = _parse_iso_utc(item.get("at"), fallback_tz=now.tzinfo)
            if not item_text or item_at is None:
                continue
            if item_at < cutoff or (item_at - now).total_seconds() > _CLOCK_SKEW_TOLERANCE_SECONDS:
                continue
            item_scope = _scope_kind_label(context, item.get("scope_kind"))
            if stamp(item_at) == entry["at"] and item_text == entry["text"]:
                continue
            kept.append((item_at, {"at": stamp(item_at), "scope_kind": item_scope, "text": item_text}))
        kept.append((now, entry))
        kept.sort(key=lambda pair: pair[0])
        bounded = [item for _, item in kept[-limit:]]
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, encode(bounded)),
        )
    return tuple(bounded)


def read_recent_self_utterances(
    runtime: Any,
    context: Any,
    *,
    now: datetime,
    max_age_minutes: int = SELF_UTTERANCE_WINDOW_MINUTES,
    limit: int = SELF_UTTERANCE_MAX_ITEMS,
) -> tuple[dict[str, str], ...]:
    """Read the character's own recent cross-channel replies within ``max_age_minutes``."""
    if runtime is None or context is None:
        return ()
    current = normalize_utc(now, field="self utterance read time")
    cutoff = current - timedelta(minutes=max(1, int(max_age_minutes)))
    max_count = max(1, min(8, int(limit)))
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (self_utterances_key(context),),
    )
    if row is None or not row["value"]:
        return ()
    try:
        loaded = json.loads(row["value"])
    except (TypeError, ValueError):
        return ()
    if not isinstance(loaded, list):
        return ()
    kept: list[tuple[datetime, dict[str, str]]] = []
    for item in loaded:
        if not isinstance(item, dict):
            continue
        text = _clean_single_line(item.get("text"), limit=SELF_UTTERANCE_MAX_CHARS)
        item_at = _parse_iso_utc(item.get("at"), fallback_tz=current.tzinfo)
        if not text or item_at is None:
            continue
        if item_at < cutoff or (item_at - current).total_seconds() > _CLOCK_SKEW_TOLERANCE_SECONDS:
            continue
        scope_label = _scope_kind_label(context, item.get("scope_kind"))
        kept.append((item_at, {"at": stamp(item_at), "scope_kind": scope_label, "text": text}))
    kept.sort(key=lambda pair: pair[0])
    return tuple(item for _, item in kept[-max_count:])


def continuity_snapshot(runtime: Any, context: Any, *, now: datetime) -> dict[str, Any]:
    """Return a compact, privacy-safe continuity snapshot for external bridges and state reads."""
    lease = read_active_life_lease(runtime, context, now=now)
    utterances = read_recent_self_utterances(runtime, context, now=now)
    return {
        "life_lease": lease,
        "active_episode": lease,
        "recent_self_utterances": list(utterances),
    }


__all__ = [
    "LIFE_LEASE_ACTIVITY_MAX_CHARS",
    "LIFE_LEASE_MAX_MINUTES",
    "LIFE_LEASE_MIN_MINUTES",
    "LIFE_LEASE_PREFIX",
    "SELF_UTTERANCES_PREFIX",
    "SELF_UTTERANCE_MAX_CHARS",
    "SELF_UTTERANCE_MAX_ITEMS",
    "SELF_UTTERANCE_WINDOW_MINUTES",
    "apply_life_lease",
    "clear_life_lease",
    "continuity_snapshot",
    "life_lease_guards_external_override",
    "life_lease_key",
    "normalize_life_lease",
    "read_active_life_lease",
    "read_recent_self_utterances",
    "record_self_utterance",
    "self_utterances_key",
]
