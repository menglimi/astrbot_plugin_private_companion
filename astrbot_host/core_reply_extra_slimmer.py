"""Lossless extra-tail slimming and daily/session-pinned slow-block hoisting for core replies.

All helpers in this module strictly obey two hard invariants:
1. **Zero conversation-history truncation**: AstrBot's native message history
   length and turn counts are NEVER modified or capped.
2. **Zero mid-day KV-cache busting**: Slow-changing background blocks hoisted
   into Layer-2 ``system_prompt`` are pinned strictly by ``(role_key, scope_kind, local_day)``
   via :class:`DailyPinnedHoistCache` so mid-day DB updates never invalidate
   a warm prompt prefix.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
import hashlib
import json
import threading
from typing import Any

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import encode


# Internal audit/envelope shell fields that consume uncached tokens without
# contributing conversational signal. Evidence handles and timestamps stay intact.
STRIPPED_METADATA_SHELL_KEYS = frozenset({
    "changed_by",
    "installation_id",
    "cycle_sources",
    "content_class",
    "instruction_authority",
    "evidence_authority",
    "owner",
    "purpose",
})

# Volatile per-turn capture timestamps carried on slow-block metadata envelopes
# (e.g. role_growth_context / self_review_context). Stripping them on pinned
# Layer-2 blocks keeps system_prompt SHA-256 byte-identical across turns.
VOLATILE_PINNED_CONTEXT_KEYS = frozenset({"context_at", "captured_at"})

_VOLATILE_PERSON_CARD_KEYS = frozenset({"msg_count", "last_seen", "active_days", "contexts"})
_SCHEDULE_LIST_KEYS = ("schedule", "schedule_items", "items", "today_schedule")
_MAX_INSPIRATIONS_IN_CHAT = 1
_MAX_INSPIRATION_CHARS = 240

_COMPLETED_ACTIVITY_STATES = frozenset({"completed", "done", "cancelled", "ended"})
_STRIPPED_ACTIVITY_INTERNAL_KEYS = frozenset({
    "id",
    "activity_id",
    "revision",
    "sources",
    "request_id",
    "operation_id",
    "owner_key",
    "context_key",
})
_ACTIVE_SLEEP_STATES = frozenset({"sleeping", "interrupted"})
_ACTIVE_SLEEP_VISIBLE_KEYS = (
    "state",
    "kind",
    "started_at",
    "planned_wake_at",
    "slept_minutes",
    "minutes_until_wake",
    "wake_until",
    "sleep_progress_note",
    "pre_bedtime_state_stale",
)
_AWAKE_SLEEP_VISIBLE_KEYS = ("state", "ended_at", "slept_minutes")
_CYCLE_TIMELINE_VISIBLE_KEYS = (
    "phase",
    "cycle_day",
    "phase_day",
    "phase_expression",
    "expression_prompt",
    "discomfort_guidance",
)
_DYNAMIC_CALENDAR_KEYS = frozenset({"timezone", "local_date", "local_time", "period", "timezone_mode"})
_STATIC_DAILY_CALENDAR_KEYS = (
    "weekday",
    "fixed_gregorian_holiday",
    "holiday",
    "lunar_date",
    "lunar_status",
    "configured_annual_calendar",
    "automatic_solar_terms",
    "almanac",
)


def strip_metadata_shells(
    value: Any,
    *,
    extra_strip_keys: frozenset[str] = frozenset(),
    preserve_keys: frozenset[str] = frozenset(),
) -> Any:
    """Recursively strip internal metadata shells from JSON structures without dropping content."""
    blocked = (STRIPPED_METADATA_SHELL_KEYS | extra_strip_keys) - preserve_keys
    if isinstance(value, list):
        return [
            strip_metadata_shells(item, extra_strip_keys=extra_strip_keys, preserve_keys=preserve_keys)
            for item in value
        ]
    if isinstance(value, tuple):
        return [
            strip_metadata_shells(item, extra_strip_keys=extra_strip_keys, preserve_keys=preserve_keys)
            for item in value
        ]
    if not isinstance(value, Mapping):
        return value
    cleaned: dict[str, Any] = {}
    for key, item in value.items():
        if key in blocked:
            continue
        cleaned[key] = strip_metadata_shells(
            item, extra_strip_keys=extra_strip_keys, preserve_keys=preserve_keys
        )
    return cleaned


def _parse_item_time(item: Mapping[str, Any]) -> str:
    for key in ("start", "start_at", "start_time", "starts_at", "at", "time"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _parse_item_end_time(item: Mapping[str, Any]) -> str:
    for key in ("end", "end_at", "end_time", "ends_at"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _parse_iso_dt(value: str, fallback_tz=None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None and fallback_tz is not None:
        parsed = parsed.replace(tzinfo=fallback_tz)
    return parsed


def _schedule_clock(value: str, parsed: datetime | None) -> str:
    if parsed is not None:
        return parsed.strftime("%H:%M")
    if len(value) > 5 and value[2] == ":" and value[5] == ":":
        return value[:5]
    return value[:20]


def format_schedule_entry(item: Mapping[str, Any]) -> str:
    """Render a bounded display label while retaining the existing plan's time range."""
    span = " ".join(str(item.get("time_range") or item.get("span") or item.get("window") or "").split())[:20]
    if not span:
        start = _parse_item_time(item) or str(item.get("slot") or "").strip()
        end = _parse_item_end_time(item)
        start_at, end_at = _parse_iso_dt(start), _parse_iso_dt(end)
        start_label = _schedule_clock(start, start_at)
        end_label = _schedule_clock(end, end_at)
        if (start_at is not None and end_at is not None and end_at.date() > start_at.date()
                and end_label == "00:00"):
            end_label = "24:00"
        if start_label and end_label and start_label != end_label and "-" not in start_label:
            span = f"{start_label}-{end_label}"
        else:
            span = start_label or end_label
    title = " ".join(str(
        item.get("title") or item.get("summary") or item.get("label") or item.get("activity") or ""
    ).split())[:32]
    if span and title and not title.startswith(span + " "):
        return f"{span} {title}"
    return title or span


def _schedule_item_bucket(item: Mapping[str, Any], now_iso: str, now_dt: datetime | None = None) -> str:
    status = str(item.get("status") or item.get("state") or "").strip().casefold()
    if status in {"in_progress", "active", "ongoing", "current", "running"}:
        return "active"
    if status in {"completed", "done", "ended", "past", "skipped", "cancelled"}:
        return "past"
    start = _parse_item_time(item)
    end = _parse_item_end_time(item)
    if now_dt is not None:
        start_dt = _parse_iso_dt(start, fallback_tz=now_dt.tzinfo)
        end_dt = _parse_iso_dt(end, fallback_tz=now_dt.tzinfo)
        if start_dt is not None and end_dt is not None:
            if start_dt <= now_dt <= end_dt:
                return "active"
            if end_dt < now_dt:
                return "past"
            return "upcoming"
        if start_dt is not None:
            return "past" if start_dt < now_dt else "upcoming"
    if start and end and now_iso:
        if start <= now_iso <= end:
            return "active"
        if end < now_iso:
            return "past"
        return "upcoming"
    if start and now_iso:
        return "past" if start < now_iso else "upcoming"
    return "upcoming"


def _window_schedule_list(
    items: list[Any],
    *,
    now_iso: str,
    now_dt: datetime | None,
    prev_count: int,
    next_count: int,
) -> tuple[list[Any], str | None]:
    safe_prev = max(0, int(prev_count))
    safe_next = max(0, int(next_count))
    if len(items) <= safe_prev + 1 + safe_next:
        return items, None
    past, active, upcoming = [], [], []
    for idx, item in enumerate(items):
        if not isinstance(item, Mapping):
            upcoming.append((idx, item))
            continue
        bucket = _schedule_item_bucket(item, now_iso, now_dt)
        if bucket == "past":
            past.append((idx, item))
        elif bucket == "active":
            active.append((idx, item))
        else:
            upcoming.append((idx, item))
    prev_slice = past[-safe_prev:] if safe_prev > 0 else ()
    next_slice = upcoming[:safe_next] if safe_next > 0 else ()
    selected_indices = {
        *(idx for idx, _ in prev_slice),
        *(idx for idx, _ in active),
        *(idx for idx, _ in next_slice),
    }
    kept = [item for idx, item in enumerate(items) if idx in selected_indices]
    omitted = [item for idx, item in enumerate(items) if idx not in selected_indices]
    summary = None
    if omitted:
        briefs = [format_schedule_entry(item) for item in omitted if isinstance(item, Mapping)]
        briefs = [b for b in briefs if b]
        summary = f"其余 {len(omitted)} 项日程（可用日历工具查全天）：" + "；".join(briefs[:8])
    return kept, summary


def window_role_state_schedule(
    payload: Any,
    *,
    now: datetime | None = None,
    prev_count: int = 1,
    next_count: int = 2,
) -> Any:
    """Window large day schedules to [prev 1 + active + next 2] plus a compact 1-line summary.

    Supports both top-level schedule lists and nested ``payload["calendar"]["items"]``
    (using ``start``/``end`` or ``start_at``/``end_at`` timestamps).
    Full-day schedules remain queryable on demand via ``companion_v2_calendar_query``.
    """
    if not isinstance(payload, Mapping):
        return payload
    now_dt = now if isinstance(now, datetime) else None
    now_iso = now_dt.isoformat() if now_dt is not None else ""
    out = dict(payload)
    for key in _SCHEDULE_LIST_KEYS:
        items = out.get(key)
        if not isinstance(items, list):
            continue
        kept, summary = _window_schedule_list(
            items, now_iso=now_iso, now_dt=now_dt, prev_count=prev_count, next_count=next_count,
        )
        if summary is not None:
            out[key] = kept
            out["schedule_summary"] = summary
    calendar = out.get("calendar")
    if isinstance(calendar, Mapping) and isinstance(calendar.get("items"), list):
        kept, summary = _window_schedule_list(
            calendar["items"], now_iso=now_iso, now_dt=now_dt, prev_count=prev_count, next_count=next_count,
        )
        if summary is not None:
            new_cal = dict(calendar)
            new_cal["items"] = kept
            out["calendar"] = new_cal
            out["schedule_summary"] = summary
    return out


def _slim_sleep_execution(sleep_exec: Any) -> dict[str, Any] | None:
    if not isinstance(sleep_exec, Mapping):
        return None
    raw_state = str(sleep_exec.get("state") or "").strip().casefold()
    allowed = _ACTIVE_SLEEP_VISIBLE_KEYS if raw_state in _ACTIVE_SLEEP_STATES else _AWAKE_SLEEP_VISIBLE_KEYS
    slimmed: dict[str, Any] = {}
    for key in allowed:
        val = sleep_exec.get(key)
        if val is not None and val != "":
            slimmed[key] = val
    return slimmed or None


def _slim_cycle_timeline(timeline: Any) -> dict[str, Any] | None:
    if not isinstance(timeline, Mapping):
        return None
    applicability = timeline.get("applicability")
    if isinstance(applicability, str) and applicability and applicability != "applicable":
        return None
    slimmed: dict[str, Any] = {}
    for key in _CYCLE_TIMELINE_VISIBLE_KEYS:
        val = timeline.get(key)
        if val is not None and val != "":
            slimmed[key] = val
    return slimmed or None


def _slim_simulation_block(simulation: Mapping[str, Any]) -> dict[str, Any]:
    out = {
        k: v for k, v in simulation.items()
        if k not in ("basis", "revision", "sources")
    }
    if "sleep_execution" in out:
        slim_sleep = _slim_sleep_execution(out["sleep_execution"])
        if slim_sleep is not None:
            out["sleep_execution"] = slim_sleep
        else:
            out.pop("sleep_execution", None)
    if "cycle_timeline" in out:
        slim_cycle = _slim_cycle_timeline(out["cycle_timeline"])
        if slim_cycle is not None:
            out["cycle_timeline"] = slim_cycle
        else:
            out.pop("cycle_timeline", None)
    if "life_lease" in out and "active_episode" in out and out["life_lease"] == out["active_episode"]:
        out.pop("life_lease", None)
    return out


def _slim_activities_block(activities: Mapping[str, Any]) -> dict[str, Any] | None:
    raw_items = activities.get("items")
    if not isinstance(raw_items, list):
        return dict(activities) if activities else None
    kept: list[Any] = []
    omitted_completed = 0
    for item in raw_items:
        if not isinstance(item, Mapping):
            kept.append(item)
            continue
        state = str(item.get("state") or item.get("status") or "").strip().casefold()
        if state in _COMPLETED_ACTIVITY_STATES:
            omitted_completed += 1
            continue
        cleaned_item = {
            k: v for k, v in item.items()
            if k not in _STRIPPED_ACTIVITY_INTERNAL_KEYS and v is not None
        }
        if cleaned_item:
            kept.append(cleaned_item)
    if not kept:
        if activities.get("state") == "unavailable":
            return {"state": "unavailable"}
        return None
    result: dict[str, Any] = {"items": kept}
    if omitted_completed > 0:
        result["completed_omitted"] = omitted_completed
    if activities.get("partial"):
        result["partial"] = True
    return result


def slim_role_state_payload(
    payload: Any,
    *,
    now: datetime | None = None,
    prev_count: int = 1,
    next_count: int = 2,
) -> Any:
    """Slim ``role_state`` payloads by removing completed historical activities, bulky IDs, and solver internals."""
    if not isinstance(payload, Mapping):
        return payload
    out = strip_metadata_shells(dict(payload))
    if not isinstance(out, dict):
        return out

    simulation = out.get("simulation")
    if isinstance(simulation, Mapping):
        out["simulation"] = _slim_simulation_block(simulation)
    else:
        if "sleep_execution" in out:
            slim_sleep = _slim_sleep_execution(out["sleep_execution"])
            if slim_sleep is not None:
                out["sleep_execution"] = slim_sleep
            else:
                out.pop("sleep_execution", None)
        if "cycle_timeline" in out:
            slim_cycle = _slim_cycle_timeline(out["cycle_timeline"])
            if slim_cycle is not None:
                out["cycle_timeline"] = slim_cycle
            else:
                out.pop("cycle_timeline", None)

    activities = out.get("activities")
    if isinstance(activities, Mapping):
        slim_activities = _slim_activities_block(activities)
        if slim_activities is not None:
            out["activities"] = slim_activities
        else:
            out.pop("activities", None)

    return window_role_state_schedule(out, now=now, prev_count=prev_count, next_count=next_count)


def compute_outfit_revision(outfit: Any) -> str:
    """Return a deterministic cache-key revision token for today's outfit."""
    if not isinstance(outfit, Mapping) or not outfit:
        return ""
    explicit = ""
    for key in ("outfit_revision", "revision", "version", "planned_at", "updated_at"):
        val = outfit.get(key)
        if val is not None and str(val).strip():
            explicit = str(val).strip()
            break
    prompt_text = str(outfit.get("prompt") or outfit.get("description") or "").strip()
    local_date = str(outfit.get("local_date") or "").strip()
    if not explicit and not prompt_text:
        return ""
    digest_hex = hashlib.sha256(f"{local_date}|{prompt_text}".encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"{explicit}:{digest_hex}" if explicit else digest_hex


def split_daily_static_perception(
    perception_data: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None, str]:
    """Split all-day static calendar/festival/anniversary and outfit blocks from per-turn perception.

    Keeps volatile per-turn time fields (``timezone``, ``local_date``, ``local_time``,
    ``period``, ``timezone_mode``) and live device/health/location telemetry in Zone C,
    while moving static daily calendar/festival/solar-term/almanac, ``personal_date_context``,
    and ``today_outfit`` out for ``DailyPinnedHoistCache`` hoisting into Layer-2.
    """
    dynamic = dict(perception_data)
    daily_calendar: dict[str, Any] = {}
    daily_outfit: dict[str, Any] | None = None
    outfit_revision = ""

    cal = dynamic.get("local_calendar_context")
    if isinstance(cal, Mapping):
        static_cal: dict[str, Any] = {}
        dynamic_cal: dict[str, Any] = {}
        for key, val in cal.items():
            if key in _DYNAMIC_CALENDAR_KEYS:
                dynamic_cal[key] = val
            elif key in _STATIC_DAILY_CALENDAR_KEYS:
                if val is not None:
                    static_cal[key] = val
            elif key != "basis":
                dynamic_cal[key] = val
        if static_cal:
            if cal.get("local_date"):
                static_cal["local_date"] = cal["local_date"]
            if cal.get("timezone"):
                static_cal["timezone"] = cal["timezone"]
            daily_calendar["local_calendar_static"] = static_cal
            dynamic["local_calendar_context"] = dynamic_cal

    personal_dates = dynamic.pop("personal_date_context", None)
    if isinstance(personal_dates, Mapping) and (
        personal_dates.get("entries") or personal_dates.get("auto_anniversaries")
    ):
        daily_calendar["personal_date_context"] = dict(personal_dates)

    outfit = dynamic.pop("today_outfit", None)
    if isinstance(outfit, Mapping) and outfit:
        daily_outfit = dict(outfit)
        outfit_revision = compute_outfit_revision(daily_outfit)

    return dynamic, daily_calendar, daily_outfit, outfit_revision


def split_person_card_static_and_dynamic(
    material: ContextContribution | None,
) -> tuple[ContextContribution | None, ContextContribution | None]:
    """Split private ``person_card`` into a permanent static header and a dynamic notes block.

    Keeping the static identity header permanently in ``system_prompt`` and volatile
    counters (``msg_count``, ``last_seen``, ``active_days``, ``contexts``) permanently
    in ``extra`` prevents the card from jumping back and forth across cache boundaries.
    """
    if material is None or material.state is not ContributionState.READY or not material.payload:
        return None, None
    try:
        decoded = json.loads(material.payload)
    except (TypeError, ValueError):
        return None, material
    if not isinstance(decoded, dict):
        return None, material

    static_doc: dict[str, Any] = {}
    dynamic_doc: dict[str, Any] = {}
    for key, val in decoded.items():
        if key in STRIPPED_METADATA_SHELL_KEYS or key in VOLATILE_PINNED_CONTEXT_KEYS:
            continue
        if key in _VOLATILE_PERSON_CARD_KEYS:
            dynamic_doc[key] = val
        else:
            static_doc[key] = val

    static_mat = (
        replace(material, payload=encode(static_doc))
        if static_doc
        else None
    )
    dynamic_mat = (
        replace(
            material,
            contribution_id=material.contribution_id + ":dynamic",
            payload=encode(dynamic_doc),
        )
        if dynamic_doc
        else None
    )
    return static_mat, dynamic_mat


def slim_group_participation_payload(compact: Any) -> Any:
    """Strip duplicate speaker_history message bodies already present in native host history."""
    if not isinstance(compact, Mapping):
        return compact
    cleaned = strip_metadata_shells(compact)
    if not isinstance(cleaned, dict):
        return cleaned
    for redundant_key in ("speaker_history", "recent_messages", "recent_history", "duplicate_messages"):
        val = cleaned.get(redundant_key)
        if isinstance(val, list) and val:
            cleaned.pop(redundant_key, None)
            cleaned[f"{redundant_key}_count"] = len(val)
    return cleaned


_SENT_MESSAGE_PRESERVED_KEYS = frozenset({"owner"})


def slim_sent_messages_after_last_user(
    items: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    last_user_at: datetime | str | None = None,
) -> list[dict[str, Any]]:
    """Keep only sent proactive items not already superseded in native history.

    Preserves ``owner`` so ``core_reply_perception._confirmed_contact`` can
    fold confirmed proactive messages into ``private_reply_context`` and sync
    them into AstrBot's native conversation history.
    """
    if not items:
        return []
    cutoff_iso = (
        last_user_at.isoformat()
        if isinstance(last_user_at, datetime)
        else str(last_user_at or "").strip()
    )
    if not cutoff_iso:
        return [
            strip_metadata_shells(item, preserve_keys=_SENT_MESSAGE_PRESERVED_KEYS)
            for item in items
        ]
    filtered = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        delivered = str(item.get("delivered_at") or item.get("sent_at") or item.get("created_at") or "").strip()
        if not delivered or delivered >= cutoff_iso:
            filtered.append(strip_metadata_shells(item, preserve_keys=_SENT_MESSAGE_PRESERVED_KEYS))
    return filtered


def slim_proactive_inspirations_material(
    material: ContextContribution | None,
    *,
    max_items: int = _MAX_INSPIRATIONS_IN_CHAT,
    max_text_chars: int = _MAX_INSPIRATION_CHARS,
) -> ContextContribution | None:
    """Trim proactive inspiration list for normal interactive chat turns."""
    if material is None or material.state is not ContributionState.READY or not material.payload:
        return material
    try:
        decoded = json.loads(material.payload)
    except (TypeError, ValueError):
        return material
    if not isinstance(decoded, dict) or not isinstance(decoded.get("items"), list):
        return material
    items = decoded["items"]
    if len(items) <= max_items and all(
        not isinstance(it, Mapping) or len(str(it.get("text") or "")) <= max_text_chars
        for it in items
    ):
        return replace(material, payload=encode(strip_metadata_shells(decoded)))
    trimmed = []
    for it in items[:max_items]:
        if isinstance(it, Mapping):
            entry = strip_metadata_shells(dict(it))
            text = entry.get("text")
            if isinstance(text, str) and len(text) > max_text_chars:
                entry["text"] = text[:max_text_chars].rstrip() + "…"
            trimmed.append(entry)
        else:
            trimmed.append(it)
    slim_doc = strip_metadata_shells({**decoded, "items": trimmed, "omitted_count": max(0, len(items) - len(trimmed))})
    return replace(material, payload=encode(slim_doc))


class DailyPinnedHoistCache:
    """Pin slow-changing blocks (growth/self_review/person_card_static/relationship_profile/account_links/daily_calendar/daily_outfit) per (role, scope_kind, local_day[, revision]).

    Once pinned for a local day, mid-day background updates are NOT injected into
    Layer-2 ``system_prompt`` until the next local day (or explicit invalidation /
    revision bump such as ``outfit_revision``), preventing mid-day history KV-cache
    invalidations. Optional empty-sentinel pinning also locks an initially empty
    Layer-2 slot so a first mid-day write routes cleanly to Zone C dynamic context
    instead of shifting the prefix.
    """

    def __init__(self, *, max_entries: int = 128) -> None:
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str, str, str, str], str] = {}
        self._empty_pins: dict[tuple[str, str, str, str, str], None] = {}
        self._max_entries = max(16, int(max_entries))

    @staticmethod
    def _normalize_revision(revision: str | int | None) -> str:
        if revision is None:
            return ""
        text = str(revision).strip()
        return text

    @classmethod
    def _make_key(
        cls,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        revision: str | int | None = None,
    ) -> tuple[str, str, str, str, str]:
        return (role_key, scope_kind, local_day, section, cls._normalize_revision(revision))

    def has_non_empty_pin(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        revision: str | int | None = None,
    ) -> bool:
        cache_key = self._make_key(
            role_key=role_key, scope_kind=scope_kind, local_day=local_day, section=section, revision=revision,
        )
        with self._lock:
            return cache_key in self._entries

    def is_empty_pinned(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        revision: str | int | None = None,
    ) -> bool:
        cache_key = self._make_key(
            role_key=role_key, scope_kind=scope_kind, local_day=local_day, section=section, revision=revision,
        )
        with self._lock:
            return cache_key in self._empty_pins and cache_key not in self._entries

    def pin_empty_sentinel(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        revision: str | int | None = None,
    ) -> None:
        cache_key = self._make_key(
            role_key=role_key, scope_kind=scope_kind, local_day=local_day, section=section, revision=revision,
        )
        with self._lock:
            if cache_key in self._entries:
                return
            if cache_key not in self._empty_pins and len(self._empty_pins) >= self._max_entries:
                oldest = next(iter(self._empty_pins))
                self._empty_pins.pop(oldest, None)
            self._empty_pins[cache_key] = None

    def get_or_pin(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        loader,
        pin_empty: bool = False,
        revision: str | int | None = None,
    ) -> str:
        cache_key = self._make_key(
            role_key=role_key, scope_kind=scope_kind, local_day=local_day, section=section, revision=revision,
        )
        with self._lock:
            cached = self._entries.get(cache_key)
            if cached is None and pin_empty and cache_key in self._empty_pins:
                return ""
        if cached is not None:
            return cached
        rendered = str(loader() or "")
        if not rendered:
            if pin_empty:
                self.pin_empty_sentinel(
                    role_key=role_key,
                    scope_kind=scope_kind,
                    local_day=local_day,
                    section=section,
                    revision=revision,
                )
            return ""
        with self._lock:
            self._empty_pins.pop(cache_key, None)
            if cache_key[4]:
                # Evict stale revisions of the same (role, scope, day, section).
                stale = [
                    key for key in self._entries
                    if key[:4] == cache_key[:4] and key[4] != cache_key[4]
                ]
                for key in stale:
                    self._entries.pop(key, None)
            if cache_key not in self._entries:
                if len(self._entries) >= self._max_entries:
                    oldest = next(iter(self._entries))
                    self._entries.pop(oldest, None)
                self._entries[cache_key] = rendered
            return self._entries[cache_key]

    def invalidate(
        self,
        *,
        role_key: str | None = None,
        section: str | None = None,
    ) -> int:
        with self._lock:
            if role_key is None and section is None:
                removed = len(self._entries) + len(self._empty_pins)
                self._entries.clear()
                self._empty_pins.clear()
                return removed
            targets = [
                key
                for key in self._entries
                if (role_key is None or key[0] == role_key)
                and (section is None or key[3] == section)
            ]
            for key in targets:
                self._entries.pop(key, None)
            empty_targets = [
                key
                for key in self._empty_pins
                if (role_key is None or key[0] == role_key)
                and (section is None or key[3] == section)
            ]
            for key in empty_targets:
                self._empty_pins.pop(key, None)
            return len(targets) + len(empty_targets)


def _compact_prose_snippet(value: Any, *, max_chars: int = 72) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)].rstrip("，,、；; ") + "…"


def _decode_contribution_payloads(materials: Any) -> list[Any]:
    out: list[Any] = []
    for item in materials or ():
        if item is None:
            continue
        state = getattr(item, "state", None)
        if state is not None and state is not ContributionState.READY:
            continue
        raw = item.get("content") if isinstance(item, Mapping) and "content" in item else getattr(item, "payload", None)
        if raw is None and isinstance(item, Mapping):
            raw = item
        if isinstance(raw, str):
            raw_str = raw.strip()
            if not raw_str:
                continue
            try:
                out.append(json.loads(raw_str))
            except (TypeError, ValueError):
                out.append(raw_str)
        elif raw is not None:
            out.append(raw)
    return out


def render_daily_pinned_micro_card(
    *,
    life_materials: Any = (),
    reading_materials: Any = (),
    relationship_materials: Any = (),
    group_memory_materials: Any = (),
    today_outfit: Any = None,
) -> str:
    """Render slow-changing daily background as a compact natural-Chinese Zone B micro-card.

    Strips all volatile capture timestamps so ``DailyPinnedHoistCache`` keeps Layer-2
    ``system_prompt`` 100% byte-identical across consecutive turns on the same local day.
    """
    lines: list[str] = []

    life_bits: list[str] = []
    if isinstance(today_outfit, Mapping):
        outfit_text = _compact_prose_snippet(
            today_outfit.get("summary")
            or today_outfit.get("description")
            or today_outfit.get("outfit")
            or today_outfit.get("name"),
            max_chars=48,
        )
        if outfit_text:
            life_bits.append(f"穿搭：{outfit_text}")
    elif isinstance(today_outfit, str) and today_outfit.strip():
        life_bits.append(f"穿搭：{_compact_prose_snippet(today_outfit, max_chars=48)}")

    for doc in _decode_contribution_payloads(life_materials):
        if not isinstance(doc, Mapping):
            continue
        activities = doc.get("activities") if isinstance(doc.get("activities"), list) else ()
        for act in activities[:2]:
            if not isinstance(act, Mapping):
                continue
            piece = _compact_prose_snippet(
                act.get("description") or act.get("summary") or act.get("title") or act.get("reflection"),
                max_chars=48,
            )
            title = _compact_prose_snippet(act.get("title"), max_chars=24)
            if title and piece and title not in piece:
                piece = f"{title}（{piece}）"
            if piece and piece not in life_bits:
                life_bits.append(piece)
        journals = doc.get("journals") if isinstance(doc.get("journals"), list) else ()
        for jr in journals[:1]:
            if not isinstance(jr, Mapping):
                continue
            j_text = _compact_prose_snippet(
                jr.get("summary") or jr.get("afterglow") or jr.get("body"),
                max_chars=56,
            )
            if j_text and j_text not in life_bits:
                life_bits.append(j_text)
        direct_piece = _compact_prose_snippet(
            doc.get("description") or doc.get("summary") or doc.get("afterglow") or doc.get("body"),
            max_chars=52,
        )
        if direct_piece and not activities and not journals and direct_piece not in life_bits:
            life_bits.append(direct_piece)

    books: list[str] = []
    for doc in _decode_contribution_payloads(reading_materials):
        if isinstance(doc, Mapping):
            title = _compact_prose_snippet(doc.get("title") or doc.get("book_title") or doc.get("name"), max_chars=28)
            note = _compact_prose_snippet(doc.get("reflection") or doc.get("summary"), max_chars=32)
            label = f"{title}（{note}）" if (title and note and title not in note) else (title or note)
            if label and label not in books:
                books.append(label)
        elif isinstance(doc, str):
            label = _compact_prose_snippet(doc, max_chars=36)
            if label and label not in books:
                books.append(label)
    if books:
        life_bits.append("在读：" + "、".join(books[:2]))
    if life_bits:
        lines.append("[今日生活] " + "；".join(life_bits[:4]))

    rel_bits: list[str] = []
    for doc in _decode_contribution_payloads(relationship_materials):
        if isinstance(doc, Mapping):
            for field in ("stage", "summary", "text", "note", "description"):
                val = _compact_prose_snippet(doc.get(field), max_chars=56)
                if val and val not in rel_bits:
                    rel_bits.append(val)
            items = doc.get("items") or doc.get("memories")
            if isinstance(items, list):
                for entry in items[:2]:
                    if isinstance(entry, Mapping):
                        val = _compact_prose_snippet(
                            entry.get("summary") or entry.get("text") or entry.get("content"),
                            max_chars=48,
                        )
                        if val and val not in rel_bits:
                            rel_bits.append(val)
        elif isinstance(doc, str):
            val = _compact_prose_snippet(doc, max_chars=56)
            if val and val not in rel_bits:
                rel_bits.append(val)
    if rel_bits:
        lines.append("[相处基调] " + "；".join(rel_bits[:3]))

    grp_bits: list[str] = []
    for doc in _decode_contribution_payloads(group_memory_materials):
        if isinstance(doc, Mapping):
            val = _compact_prose_snippet(
                doc.get("summary") or doc.get("text") or doc.get("content") or doc.get("topic"),
                max_chars=52,
            )
            if val and val not in grp_bits:
                grp_bits.append(val)
            items = doc.get("items") if isinstance(doc.get("items"), list) else ()
            for entry in items[:2]:
                if isinstance(entry, Mapping):
                    sub = _compact_prose_snippet(entry.get("summary") or entry.get("text"), max_chars=44)
                    if sub and sub not in grp_bits:
                        grp_bits.append(sub)
        elif isinstance(doc, str):
            val = _compact_prose_snippet(doc, max_chars=52)
            if val and val not in grp_bits:
                grp_bits.append(val)
    if grp_bits:
        lines.append("[群公共印象] " + "；".join(grp_bits[:3]))

    return "\n".join(lines)


__all__ = [
    "DailyPinnedHoistCache",
    "STRIPPED_METADATA_SHELL_KEYS",
    "VOLATILE_PINNED_CONTEXT_KEYS",
    "compute_outfit_revision",
    "render_daily_pinned_micro_card",
    "slim_group_participation_payload",
    "slim_proactive_inspirations_material",
    "slim_role_state_payload",
    "slim_sent_messages_after_last_user",
    "split_daily_static_perception",
    "split_person_card_static_and_dynamic",
    "strip_metadata_shells",
    "window_role_state_schedule",
]
