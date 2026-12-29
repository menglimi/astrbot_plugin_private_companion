"""Share activity timing across a role and keep text in its original conversation."""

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
_PRIVATE_ACTIVITY_PREFIX = "window.state.life_lease.v1:"
SELF_UTTERANCES_PREFIX = "window.state.recent_self_utterances.v2:"

LIFE_LEASE_MIN_MINUTES = 5
LIFE_LEASE_MAX_MINUTES = 240
LIFE_LEASE_ACTIVITY_MAX_CHARS = 80
MID_CHAT_ROUTINE_LEASE_MAX_MINUTES = 15

SELF_UTTERANCE_MAX_ITEMS = 3
SELF_UTTERANCE_WINDOW_MINUTES = 20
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
    # Legacy role-wide excerpts carry no proof of their originating window.
    return SELF_UTTERANCES_PREFIX + context.key


def _lease_record(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    try:
        saved = json.loads(row["value"])
    except (TypeError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def normalize_life_lease(raw: Any) -> dict[str, Any] | None:
    """Validate and bound a model-authored ``life_lease`` object.

    Accepted shapes:
    - Release / cancel: ``{"done": true}`` or ``{"cancelled": true}`` / ``{"cancel": true}``
    - Active lease: ``{"activity": "<brief label>", "minutes": <int 5..240>}``
    """
    if not isinstance(raw, Mapping):
        return None
    if raw.get("done") is True or raw.get("cancelled") is True or raw.get("cancel") is True:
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
    normalized: dict[str, Any] = {"activity": activity, "minutes": minutes_clamped}
    if raw.get("callback") is True:
        normalized["callback"] = True
    return normalized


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
    done = normalized.get("done") is True
    record = {"updated_at": stamp(now)}
    if done:
        # Preserve the end time so a late delivery cannot reopen this activity.
        record["done"] = True
    else:
        record["locked_until"] = stamp(now + timedelta(minutes=normalized["minutes"]))
    with runtime.transaction() as connection:
        previous = _lease_record(connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?", (key,),
        ).fetchone())
        last_update = _parse_iso_utc(previous.get("updated_at"), fallback_tz=now.tzinfo)
        if last_update is not None and (now < last_update or (now == last_update and not done)):
            return None
        upsert = """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value"""
        connection.execute(upsert, (key, encode(record)))
        if context.scope.kind is ScopeKind.PRIVATE:
            label_key = _PRIVATE_ACTIVITY_PREFIX + context.key
            if done:
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (label_key,))
            elif _scope_kind_label(context, source_scope) == "private":
                label = {**record, "activity": normalized["activity"]}
                connection.execute(upsert, (label_key, encode(label)))
    if done:
        return {**record, "released": bool(previous.get("locked_until"))}
    return record


def clear_life_lease(runtime: Any, context: Any, *, at: datetime | None = None) -> bool:
    """Explicitly clear any stored life lease for this role.

    When ``at`` is supplied, persists a monotonic ``done`` tombstone at
    ``max(at, previous.updated_at)`` so late-arriving async reply observations
    carrying an earlier timestamp cannot resurrect a cleared pre-sleep lease.
    """
    if runtime is None or context is None:
        return False
    key = life_lease_key(context)
    with runtime.transaction() as connection:
        if connection is None:
            return False
        if at is not None:
            now = normalize_utc(at, field="life lease clear time")
            previous = _lease_record(connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?", (key,),
            ).fetchone())
            last_update = _parse_iso_utc(previous.get("updated_at"), fallback_tz=now.tzinfo)
            tombstone_at = max(now, last_update) if last_update is not None else now
            tombstone = {"updated_at": stamp(tombstone_at), "done": True}
            connection.execute(
                """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, encode(tombstone)),
            )
            if context.scope.kind is ScopeKind.PRIVATE:
                connection.execute(
                    "DELETE FROM runtime_metadata WHERE key = ?",
                    (_PRIVATE_ACTIVITY_PREFIX + context.key,),
                )
            return bool(previous and not previous.get("done"))
        deleted = connection.execute(
            "DELETE FROM runtime_metadata WHERE key = ?",
            (key,),
        ).rowcount
        if context.scope.kind is ScopeKind.PRIVATE:
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (_PRIVATE_ACTIVITY_PREFIX + context.key,))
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
    saved = _lease_record(row)
    # Older role records also contained unattributed text. Project only the clock.
    locked_until = _parse_iso_utc(saved.get("locked_until"), fallback_tz=current.tzinfo)
    updated_at = _parse_iso_utc(saved.get("updated_at"), fallback_tz=current.tzinfo)
    if saved.get("done") or locked_until is None or current >= locked_until:
        return None
    started = updated_at or current
    if current < started:
        return None
    remaining_seconds = (locked_until - current).total_seconds()
    return {
        "locked_until": stamp(locked_until),
        "updated_at": stamp(started),
        "elapsed_minutes": (current - started) // timedelta(minutes=1),
        "remaining_minutes": max(1, int(round(remaining_seconds / 60.0))),
    }


def read_private_activity_label(runtime: Any, context: Any, lease: Mapping[str, Any]) -> str:
    """Return the label for the original private window and this exact interval."""
    if context.scope.kind is not ScopeKind.PRIVATE:
        return ""
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?", (_PRIVATE_ACTIVITY_PREFIX + context.key,),
    )
    label = _lease_record(row)
    if any(not lease.get(key) or label.get(key) != lease[key] for key in ("updated_at", "locked_until")):
        return ""
    return _clean_single_line(label.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)


def life_lease_guards_external_override(
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> bool:
    """True when an active generic life lease blocks external presence/room overrides."""
    return read_active_life_lease(runtime, context, now=now) is not None


def infer_mid_chat_routine_lease(
    recent_assistant_replies: Any,
    *,
    now: datetime,
    existing_lease: Mapping[str, Any] | None = None,
    window_minutes: int = MID_CHAT_ROUTINE_LEASE_MAX_MINUTES,
) -> dict[str, Any] | None:
    """Synthesize a soft <=15m continuity lease from active mid-chat assistant replies.

    Prevents background ``state.maintain`` (e.g. triggered right after wake reconciliation)
    from snap-teleporting an ongoing routine (like breakfast) into the next calendar slot
    seconds after the role just described that routine in an active conversation.
    """
    if isinstance(existing_lease, Mapping) and existing_lease:
        return None
    if not recent_assistant_replies:
        return None
    current = normalize_utc(now, field="mid chat lease check time")
    bounded_window = max(1, min(MID_CHAT_ROUTINE_LEASE_MAX_MINUTES, int(window_minutes)))
    max_age_seconds = bounded_window * 60.0
    latest_at: datetime | None = None
    for item in recent_assistant_replies:
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        reply_at = _parse_iso_utc(item.get("at"), fallback_tz=current.tzinfo)
        if reply_at is None:
            continue
        age_seconds = (current - reply_at).total_seconds()
        if -_CLOCK_SKEW_TOLERANCE_SECONDS <= age_seconds <= max_age_seconds:
            if latest_at is None or reply_at > latest_at:
                latest_at = reply_at
    if latest_at is None:
        return None
    effective_start = min(current, latest_at)
    locked_until = effective_start + timedelta(minutes=bounded_window)
    elapsed_minutes = max(0, int((current - effective_start).total_seconds() // 60))
    remaining_minutes = max(1, int(round((locked_until - current).total_seconds() / 60.0)))
    return {
        "kind": "mid_chat_routine_lease",
        "source": "recent_assistant_reply",
        "updated_at": stamp(effective_start),
        "locked_until": stamp(locked_until),
        "elapsed_minutes": elapsed_minutes,
        "remaining_minutes": remaining_minutes,
        "max_minutes": bounded_window,
    }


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
    """Append a delivered reply excerpt to this window's rolling buffer."""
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
    """Read recent replies delivered in this window."""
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
    "read_private_activity_label",
    "read_recent_self_utterances",
    "record_self_utterance",
    "self_utterances_key",
]
