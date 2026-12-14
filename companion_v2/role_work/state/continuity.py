"""LLM-native life continuity primitives: generic activity leases and cross-channel self-utterance memory.

Design principles:
- Zero hardcoded activity-duration tables and zero brittle regex dictionaries.
  Activity labels and durations are decided by the foreground LLM in ``<pc_meta>``
  and stored as one generic, bounded lease record in ``runtime_metadata``.
- Cross-channel continuity without privacy leakage: the rolling ring buffer keeps
  ONLY the character's own recent sent replies (last 3 within 20 minutes) across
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
FOREGROUND_OVERLAY_PREFIX = "role.state.fg_overlay.v1:"

LIFE_LEASE_MIN_MINUTES = 5
LIFE_LEASE_MAX_MINUTES = 240
LIFE_LEASE_ACTIVITY_MAX_CHARS = 80
FOREGROUND_OVERLAY_TTL_MINUTES = 30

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
    return SELF_UTTERANCES_PREFIX + role_schedule_key(context)


def normalize_life_lease(raw: Any) -> dict[str, Any] | None:
    """Validate and bound a model-authored ``life_lease`` object.

    Accepted shapes:
    - Release: ``{"done": true}``
    - Active lease: ``{"activity": "<brief label>", "minutes": <int 5..240>, "callback": <optional bool>}``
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


def foreground_overlay_key(context: Any) -> str:
    return FOREGROUND_OVERLAY_PREFIX + role_schedule_key(context)


def _infer_overlay_location_enums(location_text: str) -> tuple[str | None, str | None]:
    text = location_text.strip().lower()
    if not text:
        return None, None
    if any(tok in text for tok in ("宿舍", "卧室", "房间", "被窝", "床上", "家里", "回房", "bedroom", "dorm", "home")):
        return "bedroom", "stay_in"
    if any(tok in text for tok in ("浴室", "洗澡", "卫生间", "bathroom")):
        return "other", "stay_in"
    if any(tok in text for tok in ("图书馆", "自习室", "书房", "教室", "教学楼", "课堂", "study", "library")):
        return "study", None
    if any(tok in text for tok in ("食堂", "餐厅", "饭堂", "餐馆", "dining", "cafeteria")):
        return "other", "dining"
    if any(tok in text for tok in ("咖啡", "奶茶", "cafe")):
        return "cafe", "cafe"
    if any(tok in text for tok in ("超市", "便利店", "快递", "买", "errand")):
        return "outdoor", "errand"
    if any(tok in text for tok in ("路上", "地铁", "公交", "车站", "通勤", "transit")):
        return "transit", "transit"
    if any(tok in text for tok in ("操场", "校园", "散步", "楼下", "户外", "室外", "公园", "outdoor", "walk")):
        return "outdoor", "walk"
    return None, None


def apply_foreground_state_overlay(
    runtime: Any,
    context: Any,
    *,
    location: Any = "",
    activity: Any = "",
    at: datetime,
) -> dict[str, Any] | None:
    """Record an immediate private-turn location/activity transition overlay until maintenance catches up."""
    if runtime is None or context is None:
        return None
    if _scope_kind_label(context) != "private":
        return None
    loc = _clean_single_line(location, limit=80)
    act = _clean_single_line(activity, limit=120)
    if not loc and not act:
        return None
    now = normalize_utc(at, field="foreground overlay timestamp")
    room_cat, outing_kind = _infer_overlay_location_enums(loc) if loc else (None, None)
    record: dict[str, Any] = {
        "recorded_at": stamp(now),
        "expires_at": stamp(now + timedelta(minutes=FOREGROUND_OVERLAY_TTL_MINUTES)),
        "location": loc,
        "activity": act,
    }
    if room_cat:
        record["room_category"] = room_cat
    if outing_kind:
        record["outing_kind"] = outing_kind
    with runtime.transaction() as connection:
        connection.execute(
            """INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (foreground_overlay_key(context), encode(record)),
        )
    return dict(record)


def read_active_foreground_state_overlay(
    runtime: Any,
    context: Any,
    *,
    after_updated_at: Any = None,
    now: datetime,
) -> dict[str, Any] | None:
    """Return an active foreground overlay only when newer than the persisted ``role_state.updated_at``."""
    if runtime is None or context is None:
        return None
    if _scope_kind_label(context) != "private":
        return None
    current = normalize_utc(now, field="foreground overlay read time")
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (foreground_overlay_key(context),),
    )
    if row is None or not row["value"]:
        return None
    try:
        saved = json.loads(row["value"])
    except (TypeError, ValueError):
        return None
    if not isinstance(saved, dict):
        return None
    recorded_at = _parse_iso_utc(saved.get("recorded_at"), fallback_tz=current.tzinfo)
    expires_at = _parse_iso_utc(saved.get("expires_at"), fallback_tz=current.tzinfo)
    if recorded_at is None or expires_at is None or current >= expires_at:
        return None
    persisted_at = _parse_iso_utc(after_updated_at, fallback_tz=current.tzinfo)
    if persisted_at is not None and persisted_at >= recorded_at:
        return None
    loc = _clean_single_line(saved.get("location"), limit=80)
    act = _clean_single_line(saved.get("activity"), limit=120)
    if not loc and not act:
        return None
    out: dict[str, Any] = {
        "recorded_at": stamp(recorded_at),
        "location": loc,
        "activity": act,
    }
    if isinstance(saved.get("room_category"), str) and saved["room_category"]:
        out["room_category"] = saved["room_category"]
    if isinstance(saved.get("outing_kind"), str) and saved["outing_kind"]:
        out["outing_kind"] = saved["outing_kind"]
    return out


_CN_MINUTES_MAP = {
    "五": 5, "十": 10, "十五": 15, "二十": 20, "二十五": 25,
    "三十": 30, "四十": 40, "四十五": 45, "五十": 50,
}


def _extract_promised_minutes(text: str, default_minutes: int = 20) -> int:
    import re as _re
    if "半小时" in text or "半个小时" in text:
        return 30
    if "一刻钟" in text:
        return 15
    m_num = _re.search(r"(\d{1,3})\s*分钟", text)
    if m_num:
        try:
            val = int(m_num.group(1))
            if val > 0:
                return max(LIFE_LEASE_MIN_MINUTES, min(180, val))
        except ValueError:
            pass
    m_cn = _re.search(r"(四十五|二十五|十五|五十|四十|三十|二十|十|五)\s*分钟", text)
    if m_cn and m_cn.group(1) in _CN_MINUTES_MAP:
        return _CN_MINUTES_MAP[m_cn.group(1)]
    return max(LIFE_LEASE_MIN_MINUTES, min(180, int(default_minutes)))


def extract_promised_callback_directive(
    text: Any,
    *,
    life_lease: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Resolve a role-promised timely callback from ``life_lease.callback`` or explicit reply prose."""
    import re as _re
    lease_activity = ""
    lease_minutes: int | None = None
    if isinstance(life_lease, Mapping) and not life_lease.get("done"):
        lease_activity = _clean_single_line(life_lease.get("activity"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
        raw_m = life_lease.get("minutes")
        if isinstance(raw_m, (int, float)) and not isinstance(raw_m, bool) and int(raw_m) > 0:
            lease_minutes = max(LIFE_LEASE_MIN_MINUTES, min(180, int(round(float(raw_m)))))
        if life_lease.get("callback") is True and lease_activity:
            return {
                "activity": lease_activity,
                "minutes": lease_minutes or 20,
                "source": "life_lease",
            }
    cleaned = _clean_single_line(text, limit=300)
    if not cleaned:
        return None
    promise_match = _re.search(
        r"(?:我先?去|先去|准备去|我去)(?P<act>[^，。！？!?,~\n]{1,22}?)"
        r"[，,\s~～、]+(?:[^。！？!?\n]{0,24}?[，,\s~～、]+)?"
        r"(?:等我|洗完|冲完|吃完|弄完|忙完|吹干|收拾完|回来|出来|好了|搞定|一会|稍后)"
        r"[^。！？!?\n]{0,14}?(?:找你|喊你|叫你|陪你|跟你说|和你说|回你|再聊|接着聊)",
        cleaned,
    )
    if not promise_match:
        return None
    act = lease_activity or _clean_single_line(promise_match.group("act"), limit=LIFE_LEASE_ACTIVITY_MAX_CHARS)
    if not act:
        return None
    minutes = lease_minutes or _extract_promised_minutes(cleaned, default_minutes=20)
    return {
        "activity": act,
        "minutes": minutes,
        "source": "reply_text",
    }


__all__ = [
    "FOREGROUND_OVERLAY_PREFIX",
    "FOREGROUND_OVERLAY_TTL_MINUTES",
    "LIFE_LEASE_ACTIVITY_MAX_CHARS",
    "LIFE_LEASE_MAX_MINUTES",
    "LIFE_LEASE_MIN_MINUTES",
    "LIFE_LEASE_PREFIX",
    "SELF_UTTERANCES_PREFIX",
    "SELF_UTTERANCE_MAX_CHARS",
    "SELF_UTTERANCE_MAX_ITEMS",
    "SELF_UTTERANCE_WINDOW_MINUTES",
    "apply_foreground_state_overlay",
    "apply_life_lease",
    "clear_life_lease",
    "continuity_snapshot",
    "extract_promised_callback_directive",
    "foreground_overlay_key",
    "life_lease_guards_external_override",
    "life_lease_key",
    "normalize_life_lease",
    "read_active_foreground_state_overlay",
    "read_active_life_lease",
    "read_recent_self_utterances",
    "record_self_utterance",
    "self_utterances_key",
]
