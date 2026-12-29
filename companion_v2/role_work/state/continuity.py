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
LIFE_LEASE_PAUSED_PREFIX = "role.state.life_lease.paused.v1:"
_PRIVATE_ACTIVITY_PREFIX = "window.state.life_lease.v1:"
_PRIVATE_PAUSED_ACTIVITY_PREFIX = "window.state.life_lease.paused.v1:"
SELF_UTTERANCES_PREFIX = "window.state.recent_self_utterances.v2:"

LIFE_LEASE_MIN_MINUTES = 5
LIFE_LEASE_MAX_MINUTES = 240
LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES = 180
LIFE_LEASE_PAUSED_MAX_TTL_MINUTES = 360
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


def paused_life_lease_key(context: Any) -> str:
    return LIFE_LEASE_PAUSED_PREFIX + role_schedule_key(context)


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
    - Pause active activity (1-deep): ``{"pause": true}`` / ``{"paused": true}`` (optional ``ttl_minutes`` 5..360)
    - Resume paused activity: ``{"resume": true}``
    - Active lease: ``{"activity": "<brief label>", "minutes": <int 5..240>}``
    """
    if not isinstance(raw, Mapping):
        return None
    if raw.get("done") is True or raw.get("cancelled") is True or raw.get("cancel") is True:
        return {"done": True}
    if raw.get("pause") is True or raw.get("paused") is True:
        ttl = LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES
        raw_ttl = raw.get("ttl_minutes")
        if not isinstance(raw_ttl, bool) and isinstance(raw_ttl, (int, float)):
            try:
                ttl = max(LIFE_LEASE_MIN_MINUTES, min(LIFE_LEASE_PAUSED_MAX_TTL_MINUTES, int(round(float(raw_ttl)))))
            except (TypeError, ValueError, OverflowError):
                ttl = LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES
        return {"pause": True, "ttl_minutes": ttl}
    if raw.get("resume") is True:
        return {"resume": True}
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
    """Persist, pause, resume, or release the role's generic ``life_lease`` in ``runtime_metadata``."""
    if runtime is None or context is None:
        return None
    normalized = normalize_life_lease(lease_payload)
    if normalized is None:
        return None
    if normalized.get("pause") is True:
        return pause_active_life_lease(
            runtime,
            context,
            at=at,
            ttl_minutes=normalized.get("ttl_minutes", LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES),
        )
    if normalized.get("resume") is True:
        return resume_paused_life_lease(runtime, context, at=at, source_scope=source_scope)
    now = normalize_utc(at, field="life lease timestamp")
    key = life_lease_key(context)
    paused_key = paused_life_lease_key(context)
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
        # Starting a new activity lease OR recording a monotonic done/cancelled
        # veto both supersede any previously paused 1-deep activity slot so an
        # older paused activity never resurrects after the newer one expires.
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_key,))
        if context.scope.kind is ScopeKind.PRIVATE:
            label_key = _PRIVATE_ACTIVITY_PREFIX + context.key
            connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (_PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key,),
            )
            if done:
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (label_key,))
            elif _scope_kind_label(context, source_scope) == "private":
                label = {**record, "activity": normalized["activity"]}
                connection.execute(upsert, (label_key, encode(label)))
    if done:
        return {**record, "released": bool(previous.get("locked_until"))}
    return record


def clear_life_lease(runtime: Any, context: Any, *, at: datetime | None = None) -> bool:
    """Explicitly clear any stored life lease (and paused slot) for this role.

    When ``at`` is supplied, persists a monotonic ``done`` tombstone at
    ``max(at, previous.updated_at)`` so late-arriving async reply observations
    carrying an earlier timestamp cannot resurrect a cleared pre-sleep lease.
    """
    if runtime is None or context is None:
        return False
    key = life_lease_key(context)
    paused_key = paused_life_lease_key(context)
    with runtime.transaction() as connection:
        if connection is None:
            return False
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_key,))
        if context.scope.kind is ScopeKind.PRIVATE:
            connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (_PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key,),
            )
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


def pause_active_life_lease(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    ttl_minutes: int = LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES,
    reason: str = "mid_activity_chat",
) -> dict[str, Any] | None:
    """Suspend the currently active ``life_lease`` into a bounded 1-deep resume slot.

    Allows the role to engage warmly in mid-activity chat and organically resume
    the interrupted activity afterward (default 180-minute TTL), while keeping
    monotonic ``done`` / ``cancelled`` vetoes authoritative.
    """
    if runtime is None or context is None:
        return None
    now = normalize_utc(at, field="life lease pause timestamp")
    bounded_ttl = max(
        LIFE_LEASE_MIN_MINUTES,
        min(LIFE_LEASE_PAUSED_MAX_TTL_MINUTES, int(ttl_minutes)),
    )
    key = life_lease_key(context)
    paused_key = paused_life_lease_key(context)
    with runtime.transaction() as connection:
        active = _lease_record(connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?", (key,),
        ).fetchone())
        if not active or active.get("done") is True:
            return None
        locked_until = _parse_iso_utc(active.get("locked_until"), fallback_tz=now.tzinfo)
        started_at = _parse_iso_utc(active.get("updated_at"), fallback_tz=now.tzinfo) or now
        if locked_until is None or now >= locked_until or now < started_at:
            return None
        remaining_minutes = max(
            LIFE_LEASE_MIN_MINUTES,
            min(LIFE_LEASE_MAX_MINUTES, int(round((locked_until - now).total_seconds() / 60.0))),
        )
        expires_at = now + timedelta(minutes=bounded_ttl)
        paused_record = {
            "paused_at": stamp(now),
            "expires_at": stamp(expires_at),
            "remaining_minutes": remaining_minutes,
            "original_updated_at": stamp(started_at),
            "original_locked_until": stamp(locked_until),
            "reason": _clean_single_line(reason, limit=48) or "mid_activity_chat",
        }
        upsert = """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value"""
        # Overwrite the single bounded 1-deep slot (never grows an unbounded stack).
        connection.execute(upsert, (paused_key, encode(paused_record)))
        # Release active lock with paused marker (NOT a done tombstone).
        connection.execute(upsert, (key, encode({"updated_at": stamp(now), "paused": True})))

        activity_label = ""
        if context.scope.kind is ScopeKind.PRIVATE:
            label_key = _PRIVATE_ACTIVITY_PREFIX + context.key
            label_row = _lease_record(connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?", (label_key,),
            ).fetchone())
            if (
                label_row.get("updated_at") == active.get("updated_at")
                and label_row.get("locked_until") == active.get("locked_until")
            ):
                activity_label = _clean_single_line(label_row.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (label_key,))
            paused_label_key = _PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key
            if activity_label:
                from companion_v2.conversation.reset import ConversationWindow
                window_key = ConversationWindow.from_scope(context.scope).key if context.scope.is_resolved else ""
                connection.execute(
                    upsert,
                    (
                        paused_label_key,
                        encode({
                            **paused_record,
                            "activity": activity_label,
                            "scope_key": context.scope.key,
                            **({"window_key": window_key} if window_key else {}),
                        }),
                    ),
                )
            else:
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_label_key,))
    result = {**paused_record, "paused": True}
    if activity_label:
        result["activity"] = activity_label
    return result


def read_paused_private_activity_label(
    runtime: Any,
    context: Any,
    paused_lease: Mapping[str, Any],
) -> str:
    """Return the paused activity label for its original private window and exact pause instant."""
    if runtime is None or context is None or context.scope.kind is not ScopeKind.PRIVATE:
        return ""
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (_PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key,),
    )
    label = _lease_record(row)
    if any(not paused_lease.get(k) or label.get(k) != paused_lease[k] for k in ("paused_at", "expires_at")):
        return ""
    return _clean_single_line(label.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)


def read_paused_life_lease(
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Return the 1-deep paused activity lease when unexpired and not vetoed by a monotonic ``done``."""
    if runtime is None or context is None:
        return None
    current = normalize_utc(now, field="paused life lease check time")
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (paused_life_lease_key(context),),
    )
    saved = _lease_record(row)
    paused_at = _parse_iso_utc(saved.get("paused_at"), fallback_tz=current.tzinfo)
    expires_at = _parse_iso_utc(saved.get("expires_at"), fallback_tz=current.tzinfo)
    if paused_at is None or expires_at is None or current >= expires_at or current < paused_at:
        return None
    # Honor any newer monotonic done/cancelled tombstone OR any newer non-paused
    # active lease (even after that newer lease naturally expired).
    active_row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (life_lease_key(context),),
    )
    active = _lease_record(active_row)
    active_updated = _parse_iso_utc(active.get("updated_at"), fallback_tz=current.tzinfo)
    if active.get("done") is True:
        if active_updated is None or active_updated >= paused_at:
            return None
    elif active.get("locked_until") and active_updated is not None and active_updated >= paused_at:
        return None
    remaining_minutes = max(
        LIFE_LEASE_MIN_MINUTES,
        min(LIFE_LEASE_MAX_MINUTES, int(saved.get("remaining_minutes") or LIFE_LEASE_MIN_MINUTES)),
    )
    ttl_remaining = max(1, int(round((expires_at - current).total_seconds() / 60.0)))
    # Project only the clock (matching read_active_life_lease privacy invariant).
    # Private prompt renderers load the activity label separately via
    # ``read_paused_private_activity_label`` only inside the original private window.
    return {
        "paused_at": stamp(paused_at),
        "expires_at": stamp(expires_at),
        "remaining_minutes": remaining_minutes,
        "paused_minutes": max(0, (current - paused_at) // timedelta(minutes=1)),
        "ttl_remaining_minutes": ttl_remaining,
        "reason": _clean_single_line(saved.get("reason"), limit=48) or "mid_activity_chat",
    }


def resume_paused_life_lease(
    runtime: Any,
    context: Any,
    *,
    at: datetime,
    source_scope: str | None = None,
) -> dict[str, Any] | None:
    """Restore a non-expired 1-deep paused activity lease unless superseded by ``done``/``cancelled``."""
    if runtime is None or context is None:
        return None
    now = normalize_utc(at, field="life lease resume timestamp")
    key = life_lease_key(context)
    paused_key = paused_life_lease_key(context)
    with runtime.transaction() as connection:
        paused = _lease_record(connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?", (paused_key,),
        ).fetchone())
        paused_at = _parse_iso_utc(paused.get("paused_at"), fallback_tz=now.tzinfo)
        expires_at = _parse_iso_utc(paused.get("expires_at"), fallback_tz=now.tzinfo)
        if paused_at is not None and now < paused_at:
            return None
        if paused_at is None or expires_at is None or now >= expires_at:
            if paused:
                connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_key,))
                if context.scope.kind is ScopeKind.PRIVATE:
                    connection.execute(
                        "DELETE FROM runtime_metadata WHERE key = ?",
                        (_PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key,),
                    )
            return None
        current_active = _lease_record(connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?", (key,),
        ).fetchone())
        last_update = _parse_iso_utc(current_active.get("updated_at"), fallback_tz=now.tzinfo)
        superseded_by_done = (
            current_active.get("done") is True and (last_update is None or last_update >= paused_at)
        )
        superseded_by_newer_lease = bool(
            current_active.get("locked_until") and last_update is not None and last_update >= paused_at
        )
        if superseded_by_done or superseded_by_newer_lease:
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_key,))
            if context.scope.kind is ScopeKind.PRIVATE:
                connection.execute(
                    "DELETE FROM runtime_metadata WHERE key = ?",
                    (_PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key,),
                )
            return None
        if last_update is not None and now < last_update:
            return None
        remaining_minutes = max(
            LIFE_LEASE_MIN_MINUTES,
            min(LIFE_LEASE_MAX_MINUTES, int(paused.get("remaining_minutes") or LIFE_LEASE_MIN_MINUTES)),
        )
        resumed_record = {
            "updated_at": stamp(now),
            "locked_until": stamp(now + timedelta(minutes=remaining_minutes)),
            "resumed_from": stamp(paused_at),
        }
        upsert = """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value"""
        connection.execute(upsert, (key, encode(resumed_record)))
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_key,))

        activity_label = ""
        if context.scope.kind is ScopeKind.PRIVATE:
            paused_label_key = _PRIVATE_PAUSED_ACTIVITY_PREFIX + context.key
            label_row = _lease_record(connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?", (paused_label_key,),
            ).fetchone())
            if (
                label_row.get("paused_at") == paused.get("paused_at")
                and label_row.get("expires_at") == paused.get("expires_at")
            ):
                activity_label = _clean_single_line(label_row.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (paused_label_key,))
            if activity_label and _scope_kind_label(context, source_scope) == "private":
                connection.execute(
                    upsert,
                    (_PRIVATE_ACTIVITY_PREFIX + context.key, encode({**resumed_record, "activity": activity_label})),
                )
    return {
        **resumed_record,
        "remaining_minutes": remaining_minutes,
        "resumed": True,
        **({"activity": activity_label} if activity_label else {}),
    }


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
    paused = read_paused_life_lease(runtime, context, now=now)
    utterances = read_recent_self_utterances(runtime, context, now=now)
    snap: dict[str, Any] = {
        "life_lease": lease,
        "active_episode": lease,
        "recent_self_utterances": list(utterances),
    }
    if paused is not None:
        snap["paused_life_lease"] = paused
    return snap


__all__ = [
    "LIFE_LEASE_ACTIVITY_MAX_CHARS",
    "LIFE_LEASE_MAX_MINUTES",
    "LIFE_LEASE_MIN_MINUTES",
    "LIFE_LEASE_PAUSED_DEFAULT_TTL_MINUTES",
    "LIFE_LEASE_PAUSED_MAX_TTL_MINUTES",
    "LIFE_LEASE_PAUSED_PREFIX",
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
    "pause_active_life_lease",
    "paused_life_lease_key",
    "read_active_life_lease",
    "read_paused_life_lease",
    "read_paused_private_activity_label",
    "read_private_activity_label",
    "read_recent_self_utterances",
    "record_self_utterance",
    "resume_paused_life_lease",
    "self_utterances_key",
]
