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
from datetime import date, datetime, timedelta
import json
import logging
import re
import threading
from typing import Any

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import digest, encode

logger = logging.getLogger(__name__)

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

# Volatile timestamps carried on slow-changing Layer-2 blocks (e.g. role_growth_context,
# self_review_context, person_card_static). Stripping them on pinned Layer-2 projections
# keeps system_prompt SHA-256 byte-identical across turns and restarts on the same day.
VOLATILE_PINNED_CONTEXT_KEYS = frozenset({
    "context_at",
    "captured_at",
    "updated_at",
    "occurred_at",
    "recorded_at",
})

_INLINE_ISO_DATETIME_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
)

DAILY_PIN_METADATA_NS = "daily_pin_snapshot:v1:"
_DAILY_PIN_RETENTION_DAYS = 1

_VOLATILE_PERSON_CARD_KEYS = frozenset({"msg_count", "last_seen", "active_days", "contexts"})
_SCHEDULE_LIST_KEYS = ("schedule", "schedule_items", "items", "today_schedule")
_MAX_INSPIRATIONS_IN_CHAT = 1
_MAX_INSPIRATION_CHARS = 240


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


def normalize_pinned_timestamps(value: Any) -> Any:
    """Truncate sub-day ISO-8601 timestamps in pinned Layer-2 payloads to ``YYYY-MM-DD``."""
    if isinstance(value, str):
        return _INLINE_ISO_DATETIME_RE.sub(r"\1", value)
    if isinstance(value, list):
        return [normalize_pinned_timestamps(item) for item in value]
    if isinstance(value, tuple):
        return [normalize_pinned_timestamps(item) for item in value]
    if isinstance(value, Mapping):
        return {
            key: normalize_pinned_timestamps(item)
            for key, item in value.items()
            if key not in VOLATILE_PINNED_CONTEXT_KEYS
        }
    return value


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


def slim_private_role_state(payload: Any, *, now: datetime) -> Any:
    """Project the schedule, deduplicate activity lease, and slim solver bloat for foreground chat."""
    from companion_v2.role_work.state.projection_policy import slim_foreground_simulation

    out = window_role_state_schedule(payload, now=now)
    simulation = out.get("simulation") if isinstance(out, dict) else None
    if isinstance(simulation, Mapping):
        slim = slim_foreground_simulation(simulation)
        lease = slim.get("life_lease")
        if isinstance(lease, Mapping) and lease and slim.get("active_episode") == lease:
            slim.pop("active_episode", None)
        out["simulation"] = slim
    return out


def slim_group_role_state(payload: Any, *, now: datetime) -> Any:
    """Project the schedule and slim solver bloat for group foreground chat."""
    from companion_v2.role_work.state.projection_policy import slim_foreground_simulation

    out = window_role_state_schedule(payload, now=now)
    simulation = out.get("simulation") if isinstance(out, dict) else None
    if isinstance(simulation, Mapping):
        out["simulation"] = slim_foreground_simulation(simulation)
    return out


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
    """Strip duplicate transcript dicts and default static shells from ``group_participation_facts``."""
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
    transcript = cleaned.get("group_transcript")
    recent_speakers = cleaned.get("recent_speakers")
    if isinstance(transcript, list) and transcript and isinstance(recent_speakers, list) and recent_speakers:
        # group_transcript already renders every message line as [HH:MM][mN][nickname] text.
        # Collapse recent_speakers to a compact deduplicated speaker directory so full
        # message texts and timestamps are never serialized twice in Zone C.
        seen_speakers: dict[str, str] = {}
        for item in recent_speakers:
            if not isinstance(item, Mapping) or item.get("is_self"):
                continue
            sid = str(item.get("speaker_id") or "").strip()
            if not sid or sid in seen_speakers:
                continue
            name = str(item.get("display_name") or item.get("nickname") or "").strip()
            seen_speakers[sid] = name
        if seen_speakers:
            cleaned["recent_speakers"] = [
                {"id": sid, **({"name": name} if name else {})}
                for sid, name in seen_speakers.items()
            ]
        else:
            cleaned.pop("recent_speakers", None)
    safety = cleaned.get("safety")
    if isinstance(safety, Mapping) and all(
        safety.get(flag) is True
        for flag in ("injection_guard", "privacy_guard", "reality_promise_guard")
    ):
        cleaned.pop("safety", None)
    air = cleaned.get("air")
    if (
        isinstance(air, Mapping)
        and air.get("recent_bot_replies", 0) == 0
        and "cooldown_remaining_s" not in air
    ):
        cleaned["air"] = {"recent_bot_replies": 0}
    return cleaned


_VOLATILE_NETWORK_MEMBER_KEYS = frozenset({
    "msg_count", "last_seen", "first_seen", "active_days", "contexts", "updated_at",
})
_VOLATILE_NETWORK_EDGE_KEYS = frozenset({
    "last_interaction", "last_seen", "updated_at", "first_seen",
})


def render_group_network_daily_anchor(
    document: Any,
    *,
    group_id: str,
    max_members: int = 8,
    max_edges: int = 6,
    max_total_chars: int = 1600,
    external_group_people_active: bool = False,
) -> tuple[str, frozenset[tuple[str, str]]]:
    """Render a speaker-invariant, ID-sorted daily Layer-2 group relationship baseline.

    Members are deterministically sorted by ``native_account_id`` and edges by
    canonical ``(min(a, b), max(a, b))`` so process restarts never reorder rows
    and invalidate KV-Cache prefixes. When ``external_group_people_active`` is
    True (e.g. ``memory_companion`` already owns ``<group_regulars>``), omits
    duplicated acquaintance prose to prevent cross-plugin static bloat.
    """
    if not document:
        return "", frozenset()
    try:
        from companion_v2.relationships.group_network import project_document
        projected = project_document(document, group_id=group_id)
    except Exception:
        return "", frozenset()
    members = projected.get("members") if isinstance(projected, Mapping) else ()
    edges = projected.get("edges") if isinstance(projected, Mapping) else ()
    selected_members = [
        item for item in (members or ())
        if isinstance(item, Mapping) and str(item.get("native_account_id") or "").strip()
    ]
    # Select the top-N most active regulars first (so low-UID lurkers never crowd
    # out core active members), then sort the chosen subset stably by account ID.
    def _member_activity_rank(item: Mapping[str, Any]) -> tuple[int, int, str]:
        obs = item.get("group_observation")
        obs_map = obs if isinstance(obs, Mapping) else {}
        msg_count = int(item.get("message_count") or obs_map.get("message_count") or 0)
        act_days = int(item.get("active_days") or obs_map.get("active_days") or 0)
        return (-msg_count, -act_days, str(item.get("native_account_id") or "").strip())

    selected_members.sort(key=_member_activity_rank)
    selected_members = selected_members[:max_members]
    selected_members.sort(key=lambda item: str(item.get("native_account_id") or "").strip())

    member_map: dict[str, str] = {}
    member_bits: list[str] = []
    for item in selected_members:
        uid = str(item.get("native_account_id") or "").strip()
        name = _compact_prose_snippet(item.get("display_name") or item.get("address_name"), max_chars=24)
        member_map[uid] = name
        acq = "" if external_group_people_active else _format_acquaintance_snippet(
            item.get("acquaintance"),
            group_observation=item.get("group_observation"),
            fallback=item.get("summary"),
            display_name=name,
            max_chars=24,
        )
        collision = "同名留意ID" if item.get("name_collision") else ""
        detail = "·".join(filter(None, (name, acq, collision)))
        member_bits.append(f"{uid}({detail})" if detail else uid)

    selected_edges: list[tuple[tuple[str, str], Mapping[str, Any]]] = []
    for edge in (edges or ()):
        if not isinstance(edge, Mapping):
            continue
        a = str(edge.get("a") or "").strip()
        b = str(edge.get("b") or "").strip()
        if not a or not b:
            continue
        pair = (a, b) if a <= b else (b, a)
        selected_edges.append((pair, edge))
    selected_edges.sort(key=lambda item: (-int(item[1].get("count") or 0), item[0]))
    selected_edges = selected_edges[:max_edges]
    selected_edges.sort(key=lambda item: item[0])

    edge_entries: list[tuple[tuple[str, str], str]] = []
    for pair, edge in selected_edges:
        a, b = pair
        a_lbl = f"{member_map[a]}({a})" if member_map.get(a) else a
        b_lbl = f"{member_map[b]}({b})" if member_map.get(b) else b
        rel = _compact_prose_snippet(edge.get("relation") or edge.get("label") or edge.get("kind"), max_chars=20)
        edge_entries.append((pair, f"{a_lbl}↔{b_lbl}" + (f":{rel}" if rel else "")))

    header = "\n\n【今日群成员关系基座】\n"
    lines: list[str] = []
    pinned_pairs: set[tuple[str, str]] = set()
    budget = max(80, int(max_total_chars))
    body_budget = max(48, budget - len(header))
    if member_bits:
        kept_members: list[str] = []
        used = len("熟面孔：")
        for bit in member_bits:
            sep = 1 if kept_members else 0
            if kept_members and used + sep + len(bit) > int(body_budget * 0.65):
                break
            kept_members.append(bit)
            used += sep + len(bit)
        if kept_members:
            lines.append("熟面孔：" + "；".join(kept_members))
    if edge_entries:
        kept_edges: list[str] = []
        used = sum(len(line) + 1 for line in lines) + len("常互动：")
        for pair, bit in edge_entries:
            sep = 1 if kept_edges else 0
            if kept_edges and used + sep + len(bit) > body_budget:
                break
            kept_edges.append(bit)
            pinned_pairs.add(pair)
            used += sep + len(bit)
        if kept_edges:
            lines.append("常互动：" + "；".join(kept_edges))
    if not lines:
        return "", frozenset()
    return header + "\n".join(lines), frozenset(pinned_pairs)


_GROWTH_SHELL_DROP_KEYS = frozenset({
    "schema", "version", "source_refs", "sources", "revision", "updated_at",
    "created_at", "captured_at", "computed_at", "owner_key", "role_id",
})


def compact_growth_payload_for_pin(payload: Any) -> Any:
    """Strip redundant JSON metadata shells and deterministically sort growth lists for daily pinning."""
    cleaned = normalize_pinned_timestamps(strip_metadata_shells(payload))

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            out = {}
            for k in sorted(node.keys(), key=str):
                if k in _GROWTH_SHELL_DROP_KEYS:
                    continue
                val = _walk(node[k])
                if val in (None, "", [], {}):
                    continue
                out[k] = val
            return out
        if isinstance(node, list):
            items = [_walk(item) for item in node]
            items = [item for item in items if item not in (None, "", [], {})]
            if items and all(isinstance(item, dict) for item in items):
                items.sort(
                    key=lambda item: (
                        str(item.get("id") or item.get("skill_id") or item.get("goal_id") or item.get("name") or item.get("title") or ""),
                        json.dumps(item, ensure_ascii=False, sort_keys=True),
                    )
                )
            return items
        return node

    return _walk(cleaned)


def slim_group_network_material(
    material: ContextContribution | None,
    *,
    pinned_edge_pairs: frozenset[tuple[str, str]] = frozenset(),
    speaker_card_present: bool = False,
) -> ContextContribution | None:
    """Strip static legalistic instruction, volatile counters, and already-pinned edges from group_network."""
    if material is None or material.state is not ContributionState.READY or not material.payload:
        return material
    try:
        decoded = json.loads(material.payload)
    except (TypeError, ValueError):
        return material
    if not isinstance(decoded, dict):
        return material
    cleaned = strip_metadata_shells(decoded)
    if not isinstance(cleaned, dict):
        return material
    cleaned.pop("instruction", None)
    raw_members = cleaned.get("current_members")
    if isinstance(raw_members, list):
        slim_members = []
        for item in raw_members:
            if not isinstance(item, Mapping):
                continue
            m_clean = {
                k: v for k, v in item.items()
                if k not in _VOLATILE_NETWORK_MEMBER_KEYS and v not in (None, "", [], {})
            }
            if speaker_card_present and len(raw_members) == 1 and not m_clean.get("name_collision") and not m_clean.get("recent_renames"):
                uid_only = m_clean.get("native_account_id")
                m_clean = {"native_account_id": uid_only} if uid_only and not pinned_edge_pairs else {}
            if m_clean:
                slim_members.append(m_clean)
        if slim_members:
            cleaned["current_members"] = slim_members
        else:
            cleaned.pop("current_members", None)
    raw_edges = cleaned.get("nearby_interactions")
    if isinstance(raw_edges, list):
        slim_edges = []
        for edge in raw_edges:
            if not isinstance(edge, Mapping):
                continue
            a = str(edge.get("a") or "").strip()
            b = str(edge.get("b") or "").strip()
            pair = ((a, b) if a <= b else (b, a)) if (a and b) else None
            if pair is not None and pair in pinned_edge_pairs:
                continue
            e_clean = {
                k: v for k, v in edge.items()
                if k not in _VOLATILE_NETWORK_EDGE_KEYS and v not in (None, "", [], {})
            }
            if e_clean:
                slim_edges.append(e_clean)
        if slim_edges:
            cleaned["nearby_interactions"] = slim_edges
        else:
            cleaned.pop("nearby_interactions", None)
    if not cleaned:
        cleaned = {"baseline_pinned": True}
    return replace(material, payload=encode(cleaned))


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


def _encode_pin_meta(meta: Any) -> tuple[bool, Any]:
    """Encode cache metadata to a JSON-safe form; return ``(persistable, value)``."""
    if meta is None:
        return True, None
    if isinstance(meta, frozenset):
        items = []
        for entry in sorted(meta, key=repr):
            if isinstance(entry, tuple) and all(isinstance(part, str) for part in entry):
                items.append(list(entry))
            elif isinstance(entry, str):
                items.append(entry)
            else:
                return False, None
        return True, {"__pin_meta_type__": "frozenset", "items": items}
    if isinstance(meta, Mapping):
        try:
            encoded = dict(meta)
            json.dumps(encoded, ensure_ascii=False)
            return True, encoded
        except (TypeError, ValueError):
            return False, None
    try:
        json.dumps(meta, ensure_ascii=False)
        return True, meta
    except (TypeError, ValueError):
        return False, None


def _decode_pin_meta(raw: Any) -> Any:
    if isinstance(raw, Mapping) and raw.get("__pin_meta_type__") == "frozenset":
        items = raw.get("items")
        if isinstance(items, list):
            out = []
            for entry in items:
                if isinstance(entry, list) and all(isinstance(part, str) for part in entry):
                    out.append(tuple(entry))
                elif isinstance(entry, str):
                    out.append(entry)
                else:
                    return None
            return frozenset(out)
    return raw


class DailyPinnedHoistCache:
    """Pin slow-changing Layer-2 blocks (private profile/growth/self_review and group_regulars) per (key, scope_kind, local_day).

    Once pinned for a local day, mid-day background updates are NOT injected into
    Layer-2 ``system_prompt`` until the next local day (or explicit invalidation),
    preventing mid-day history KV-cache invalidations.  Optional empty-sentinel
    pinning also locks an initially empty Layer-2 slot so a first mid-day write
    routes cleanly to Zone C dynamic context instead of shifting the prefix.

    When a SQLite ``runtime`` is provided, daily snapshots are persisted cleanly
    to ``runtime_metadata`` keyed by ``(role_key, scope_kind, local_day, section)``
    with stale-day pruning and bounded row count so process restarts mid-day do
    not invalidate the warm ``system_prompt`` prefix.
    """

    def __init__(self, *, max_entries: int = 128, runtime: Any = None) -> None:
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str, str, str], str] = {}
        self._meta: dict[tuple[str, str, str, str], Any] = {}
        self._empty_pins: dict[tuple[str, str, str, str], None] = {}
        self._max_entries = max(16, int(max_entries))
        self._runtime = runtime
        self._last_pruned_day: str = ""
        self._revision = 0
        self._invalidating = 0

    @staticmethod
    def _meta_key(cache_key: tuple[str, str, str, str]) -> str:
        role_key, scope_kind, local_day, section = cache_key
        day_prefix = local_day if isinstance(local_day, str) and len(local_day) == 10 else "0000-00-00"
        return f"{DAILY_PIN_METADATA_NS}{day_prefix}:{digest([role_key, scope_kind, local_day, section])}"

    def _runtime_readable(self) -> bool:
        return self._runtime is not None and callable(getattr(self._runtime, "read_one", None))

    def _runtime_writable(self) -> bool:
        return self._runtime is not None and callable(getattr(self._runtime, "transaction", None))

    def _hydrate_from_runtime(self, cache_key: tuple[str, str, str, str]) -> bool:
        """Load one persisted daily snapshot into memory if absent. Caller holds no lock."""
        if not self._runtime_readable():
            return False
        with self._lock:
            if self._invalidating:
                return False
            revision = self._revision
        role_key, scope_kind, local_day, section = cache_key
        if not role_key or not local_day:
            return False
        try:
            row = self._runtime.read_one(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (self._meta_key(cache_key),),
            )
        except Exception:
            return False
        if row is None:
            return False
        raw = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
        if not isinstance(raw, str) or not raw:
            return False
        try:
            doc = json.loads(raw)
        except (TypeError, ValueError):
            return False
        if not isinstance(doc, Mapping):
            return False
        if (
            doc.get("role_key") != role_key
            or doc.get("scope_kind") != scope_kind
            or doc.get("local_day") != local_day
            or doc.get("section") != section
        ):
            return False
        is_empty = bool(doc.get("empty"))
        text = doc.get("text")
        meta = _decode_pin_meta(doc.get("meta")) if "meta" in doc else None
        with self._lock:
            if revision != self._revision or self._invalidating:
                return False
            if cache_key in self._entries or cache_key in self._empty_pins:
                return True
            if is_empty:
                if len(self._empty_pins) >= self._max_entries:
                    oldest = next(iter(self._empty_pins))
                    self._empty_pins.pop(oldest, None)
                self._empty_pins[cache_key] = None
                return True
            if isinstance(text, str) and text:
                if len(self._entries) >= self._max_entries:
                    oldest = next(iter(self._entries))
                    self._entries.pop(oldest, None)
                    self._meta.pop(oldest, None)
                self._entries[cache_key] = text
                if "meta" in doc:
                    self._meta[cache_key] = meta
                return True
        return False

    def _persist_to_runtime(
        self,
        cache_key: tuple[str, str, str, str],
        *,
        text: str,
        empty: bool,
        meta: Any = None,
        has_meta: bool = False,
    ) -> None:
        if not self._runtime_writable():
            return
        role_key, scope_kind, local_day, section = cache_key
        if not role_key or not local_day:
            return
        doc: dict[str, Any] = {
            "role_key": role_key,
            "scope_kind": scope_kind,
            "local_day": local_day,
            "section": section,
            "empty": bool(empty),
            "text": "" if empty else text,
        }
        if has_meta:
            ok, encoded_meta = _encode_pin_meta(meta)
            if ok:
                doc["meta"] = encoded_meta
        encoded = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        meta_key = self._meta_key(cache_key)
        prefix_glob = DAILY_PIN_METADATA_NS + "*"
        cutoff_key = ""
        try:
            parsed_day = date.fromisoformat(local_day)
            cutoff_day = (parsed_day - timedelta(days=_DAILY_PIN_RETENTION_DAYS)).isoformat()
            cutoff_key = f"{DAILY_PIN_METADATA_NS}{cutoff_day}:"
        except ValueError:
            cutoff_key = ""
        try:
            with self._runtime.transaction() as connection:
                # Recheck after acquiring the SQLite writer. A later invalidation
                # will delete this row, and an earlier one must not be undone.
                with self._lock:
                    if empty:
                        if cache_key not in self._empty_pins:
                            return
                    elif self._entries.get(cache_key) != text or self._meta.get(cache_key) is not meta:
                        return
                connection.execute(
                    "INSERT OR REPLACE INTO runtime_metadata (key, value) VALUES (?, ?)",
                    (meta_key, encoded),
                )
                if cutoff_key and self._last_pruned_day != local_day:
                    connection.execute(
                        "DELETE FROM runtime_metadata WHERE key GLOB ? AND key < ?",
                        (prefix_glob, cutoff_key),
                    )
                    self._last_pruned_day = local_day
                rows = connection.execute(
                    "SELECT key FROM runtime_metadata WHERE key GLOB ? ORDER BY key ASC",
                    (prefix_glob,),
                ).fetchall()
                overflow = len(rows) - self._max_entries
                if overflow > 0:
                    evictable = [
                        (stale["key"] if isinstance(stale, Mapping) or hasattr(stale, "keys") else stale[0])
                        for stale in rows
                    ]
                    evictable = [key for key in evictable if key != meta_key]
                    for stale_key in evictable[:overflow]:
                        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (stale_key,))
        except Exception as error:
            logger.debug("[CompanionV2] 持久化每日锚定快照失败 error_type=%s", type(error).__name__)

    def _delete_from_runtime(
        self,
        *,
        role_key: str | None = None,
        section: str | None = None,
    ) -> set[tuple[str, str, str, str]]:
        removed: set[tuple[str, str, str, str]] = set()
        if not self._runtime_writable():
            return removed
        prefix_glob = DAILY_PIN_METADATA_NS + "*"
        try:
            with self._runtime.transaction() as connection:
                rows = connection.execute(
                    "SELECT key, value FROM runtime_metadata WHERE key GLOB ?",
                    (prefix_glob,),
                ).fetchall()
                to_delete: list[str] = []
                for row in rows:
                    row_key = row["key"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[0]
                    raw_val = row["value"] if isinstance(row, Mapping) or hasattr(row, "keys") else row[1]
                    if role_key is None and section is None:
                        to_delete.append(row_key)
                    try:
                        doc = json.loads(raw_val) if isinstance(raw_val, str) else None
                    except (TypeError, ValueError):
                        doc = None
                    if not isinstance(doc, Mapping):
                        if role_key is None and section is None:
                            removed.add((row_key, "", "", ""))
                        continue
                    rk = str(doc.get("role_key") or "")
                    sk = str(doc.get("scope_kind") or "")
                    ld = str(doc.get("local_day") or "")
                    sec = str(doc.get("section") or "")
                    if (role_key is None or rk == role_key) and (section is None or sec == section):
                        if role_key is not None or section is not None:
                            to_delete.append(row_key)
                        removed.add((rk, sk, ld, sec))
                for stale_key in to_delete:
                    connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (stale_key,))
        except Exception as error:
            logger.debug("[CompanionV2] 清理每日锚定快照失败 error_type=%s", type(error).__name__)
        return removed

    def has_non_empty_pin(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
    ) -> bool:
        cache_key = (role_key, scope_kind, local_day, section)
        with self._lock:
            if cache_key in self._entries:
                return True
            if cache_key in self._empty_pins:
                return False
        self._hydrate_from_runtime(cache_key)
        with self._lock:
            return cache_key in self._entries

    def is_empty_pinned(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
    ) -> bool:
        cache_key = (role_key, scope_kind, local_day, section)
        with self._lock:
            if cache_key in self._entries:
                return False
            if cache_key in self._empty_pins:
                return True
        self._hydrate_from_runtime(cache_key)
        with self._lock:
            return cache_key in self._empty_pins and cache_key not in self._entries

    def pin_empty_sentinel(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        revision: int | None = None,
    ) -> None:
        cache_key = (role_key, scope_kind, local_day, section)
        should_persist = False
        with self._lock:
            if self._invalidating or (revision is not None and revision != self._revision):
                return
            if cache_key in self._entries:
                return
            if cache_key not in self._empty_pins:
                if len(self._empty_pins) >= self._max_entries:
                    oldest = next(iter(self._empty_pins))
                    self._empty_pins.pop(oldest, None)
                self._empty_pins[cache_key] = None
                should_persist = True
        if should_persist:
            self._persist_to_runtime(cache_key, text="", empty=True)

    def get_or_pin(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        loader,
        pin_empty: bool = False,
        active_ids: frozenset[str] | None = None,
    ) -> str:
        def still_active(pinned_ids):
            # Pins from older versions lack IDs and need a one-time refresh.
            return isinstance(pinned_ids, frozenset) and pinned_ids <= active_ids

        text, _ = self.get_or_pin_with_meta(
            role_key=role_key, scope_kind=scope_kind, local_day=local_day, section=section,
            loader=lambda: (loader(), active_ids), pin_empty=pin_empty,
            valid_meta=still_active if active_ids is not None else None,
        )
        return text

    def get_or_pin_with_meta(
        self,
        *,
        role_key: str,
        scope_kind: str,
        local_day: str,
        section: str,
        loader,
        pin_empty: bool = False,
        valid_meta=None,
    ) -> tuple[str, Any]:
        cache_key = (role_key, scope_kind, local_day, section)

        def reusable():
            return cache_key in self._entries and (valid_meta is None or valid_meta(self._meta.get(cache_key)))

        with self._lock:
            if reusable():
                return self._entries[cache_key], self._meta.get(cache_key)
            if pin_empty and cache_key in self._empty_pins:
                return "", None
            in_memory_miss = cache_key not in self._empty_pins and cache_key not in self._entries
            revision = self._revision
        if in_memory_miss and self._hydrate_from_runtime(cache_key):
            with self._lock:
                if reusable():
                    return self._entries[cache_key], self._meta.get(cache_key)
                if pin_empty and cache_key in self._empty_pins:
                    return "", None
        loaded = loader()
        if isinstance(loaded, tuple) and len(loaded) == 2:
            rendered_raw, meta = loaded
        else:
            rendered_raw, meta = loaded, None
        rendered = str(rendered_raw or "")
        if not rendered:
            if pin_empty:
                self.pin_empty_sentinel(
                    role_key=role_key,
                    scope_kind=scope_kind,
                    local_day=local_day,
                    section=section,
                    revision=revision,
                )
            return "", None
        inserted = False
        with self._lock:
            if self._invalidating or revision != self._revision:
                return rendered, meta
            self._empty_pins.pop(cache_key, None)
            if not reusable():
                if cache_key not in self._entries and len(self._entries) >= self._max_entries:
                    oldest = next(iter(self._entries))
                    self._entries.pop(oldest, None)
                    self._meta.pop(oldest, None)
                self._entries[cache_key] = rendered
                self._meta[cache_key] = meta
                inserted = True
            value, stored_meta = self._entries[cache_key], self._meta.get(cache_key)
        if inserted:
            self._persist_to_runtime(cache_key, text=value, empty=False, meta=stored_meta, has_meta=True)
        return value, stored_meta

    def invalidate(
        self,
        *,
        role_key: str | None = None,
        section: str | None = None,
    ) -> int:
        removed_keys: set[tuple[str, str, str, str]] = set()
        with self._lock:
            self._invalidating += 1
            self._revision += 1
            if role_key is None and section is None:
                removed_keys.update(self._entries.keys())
                removed_keys.update(self._empty_pins.keys())
                self._entries.clear()
                self._meta.clear()
                self._empty_pins.clear()
            else:
                targets = [
                    key
                    for key in self._entries
                    if (role_key is None or key[0] == role_key)
                    and (section is None or key[3] == section)
                ]
                for key in targets:
                    self._entries.pop(key, None)
                    self._meta.pop(key, None)
                    removed_keys.add(key)
                empty_targets = [
                    key
                    for key in self._empty_pins
                    if (role_key is None or key[0] == role_key)
                    and (section is None or key[3] == section)
                ]
                for key in empty_targets:
                    self._empty_pins.pop(key, None)
                    removed_keys.add(key)
        try:
            persisted_removed = self._delete_from_runtime(role_key=role_key, section=section)
        finally:
            with self._lock:
                self._invalidating -= 1
                self._revision += 1
        removed_keys.update(persisted_removed)
        return len(removed_keys)


def _compact_prose_snippet(value: Any, *, max_chars: int = 72) -> str:
    if value is None or isinstance(value, (Mapping, list, tuple, set, frozenset, bool)):
        return ""
    text = " ".join(str(value).split()).strip()
    if not text:
        return ""
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)].rstrip("，,、；; ") + "…"


def _format_acquaintance_snippet(
    value: Any,
    *,
    group_observation: Any = None,
    fallback: Any = None,
    display_name: str = "",
    max_chars: int = 28,
) -> str:
    """Format a member's acquaintance payload cleanly without raw Python dict repr."""
    if isinstance(value, str):
        return _compact_prose_snippet(value, max_chars=max_chars)
    if isinstance(value, Mapping):
        for key in ("label", "summary", "note", "tier", "relation"):
            direct = _compact_prose_snippet(value.get(key), max_chars=max_chars)
            if direct:
                return direct
        bits: list[str] = []
        admin_nick = _compact_prose_snippet(value.get("admin_nickname"), max_chars=12)
        if admin_nick and admin_nick != display_name:
            bits.append(admin_nick)
        if value.get("private_chat") is True:
            bits.append("私聊熟识")
        raw_days = value.get("active_days")
        raw_msgs = value.get("message_count")
        for extra_part in (value.get("group"), group_observation):
            if isinstance(extra_part, Mapping):
                g_msgs = extra_part.get("message_count")
                g_days = extra_part.get("active_days")
                if isinstance(g_msgs, int) and not isinstance(g_msgs, bool) and (not isinstance(raw_msgs, int) or g_msgs > raw_msgs):
                    raw_msgs = g_msgs
                if isinstance(g_days, int) and not isinstance(g_days, bool) and (not isinstance(raw_days, int) or g_days > raw_days):
                    raw_days = g_days
        days = raw_days if isinstance(raw_days, int) and not isinstance(raw_days, bool) else 0
        msgs = raw_msgs if isinstance(raw_msgs, int) and not isinstance(raw_msgs, bool) else 0
        if days >= 7 or msgs >= 50:
            bits.append("常驻熟人")
        elif days >= 3 or msgs >= 10:
            bits.append("常见面")
        elif msgs > 0:
            bits.append("聊过几次")
        if bits:
            return _compact_prose_snippet("·".join(bits), max_chars=max_chars)
    return _compact_prose_snippet(fallback, max_chars=max_chars)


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
    "DAILY_PIN_METADATA_NS",
    "DailyPinnedHoistCache",
    "STRIPPED_METADATA_SHELL_KEYS",
    "VOLATILE_PINNED_CONTEXT_KEYS",
    "normalize_pinned_timestamps",
    "render_daily_pinned_micro_card",
    "render_group_network_daily_anchor",
    "slim_group_network_material",
    "slim_group_participation_payload",
    "slim_private_role_state",
    "slim_proactive_inspirations_material",
    "slim_sent_messages_after_last_user",
    "split_person_card_static_and_dynamic",
    "strip_metadata_shells",
    "window_role_state_schedule",
]
