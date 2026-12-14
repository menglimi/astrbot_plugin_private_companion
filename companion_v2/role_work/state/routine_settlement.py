"""Structured physiological routine settlement and monotonic post-settle state projection.

Routine physiological schedule blocks (``meal``, ``sleep``, ``rest``) differ from
external commitments or medications: once an accepted role-plan window has
legitimately elapsed without being slept through, cancelled, or contradicted by
actual activity receipts, emitting a structured ``settled_routine_receipt`` lets
``role.state.maintain`` and ``calendar.plan(refine)`` advance hunger/rest state
naturally instead of deadlocking forever on stale pre-meal prose.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.agenda.planning_output import normalize_activity_kind


SETTLED_ROUTINE_LOOKBACK = timedelta(hours=4)
RECENTLY_ENDED_LOOKBACK = timedelta(minutes=90)
MONOTONIC_MEAL_SATED_WINDOW = timedelta(minutes=180)
MONOTONIC_STATE_GRACE_WINDOW = timedelta(minutes=5)

_PRESENCE_ROUTINE_KINDS = {
    "用餐中": "meal",
    "休息中": "rest",
    "小憩中": "rest",
}


def parse_iso_moment(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def resolve_zone(timezone_name: Any, fallback_tz: Any = None):
    if isinstance(timezone_name, str) and timezone_name.strip():
        try:
            return ZoneInfo(timezone_name.strip())
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            pass
    return fallback_tz or timezone.utc


def classify_routine_kind(item: Mapping[str, Any], series: Mapping[str, Any] | None = None) -> str | None:
    """Return canonical settleable physiological kind (``meal`` | ``sleep`` | ``rest``) or ``None``."""
    entries = (item, series) if isinstance(series, Mapping) else (item,)
    for entry in entries:
        planning = entry.get("planning")
        if isinstance(planning, Mapping):
            kind = normalize_activity_kind(planning.get("activity_kind"))
            if kind == "meal":
                return "meal"
            if kind == "sleep":
                return "sleep"
            if kind in ("rest", "post_meal"):
                return "rest"
            if kind:
                return None

    for entry in entries:
        presence = str(entry.get("presence") or "").strip()
        mapped = _PRESENCE_ROUTINE_KINDS.get(presence)
        if mapped is not None:
            return mapped

    # Reuse the planner's existing meal block detector as a backwards-compatible
    # bridge for pre-existing daily plans written before activity_kind was tagged.
    from companion_v2.agenda.planning import _is_meal_block

    if _is_meal_block(item, series or {}):
        return "meal"
    return None


def _sleep_intervals(
    sleep_execution: Any,
    activities: Any,
    at: datetime,
) -> tuple[list[tuple[datetime, datetime, str]], bool]:
    """Collect actual sleep intervals ``(start_utc, end_utc, state)`` and whether role is currently asleep."""
    intervals: list[tuple[datetime, datetime, str]] = []
    currently_sleeping = False
    at_utc = at.astimezone(timezone.utc)

    if isinstance(sleep_execution, Mapping):
        state = str(sleep_execution.get("state") or "").strip().lower()
        if state == "sleeping":
            currently_sleeping = True
        start = parse_iso_moment(sleep_execution.get("started_at"))
        end = (
            parse_iso_moment(sleep_execution.get("ended_at"))
            or parse_iso_moment(sleep_execution.get("planned_wake_at"))
        )
        if state in ("sleeping", "interrupted") and start is not None:
            effective_end = max(at_utc, end.astimezone(timezone.utc)) if end is not None else at_utc
            if effective_end > start.astimezone(timezone.utc):
                intervals.append((start.astimezone(timezone.utc), effective_end, state))
        elif state == "awake" and start is not None and end is not None:
            s_utc, e_utc = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
            if e_utc > s_utc:
                intervals.append((s_utc, e_utc, state))

    items = activities.get("items", ()) if isinstance(activities, Mapping) else ()
    for record in items:
        if not isinstance(record, Mapping):
            continue
        if record.get("kind") != "sleep":
            continue
        state = str(record.get("state") or "").strip().lower()
        if state == "cancelled":
            continue
        if state == "active":
            currently_sleeping = True
        start = parse_iso_moment(record.get("started_at"))
        end = (
            parse_iso_moment(record.get("ended_at"))
            or parse_iso_moment(record.get("updated_at"))
            or parse_iso_moment(record.get("due_at"))
        )
        if start is None:
            continue
        s_utc = start.astimezone(timezone.utc)
        if state in ("active", "paused"):
            e_utc = max(at_utc, end.astimezone(timezone.utc)) if end is not None else at_utc
        elif end is not None:
            e_utc = end.astimezone(timezone.utc)
        else:
            continue
        if e_utc > s_utc:
            intervals.append((s_utc, e_utc, state))

    return intervals, currently_sleeping


def _contradicted_by_activities_or_lease(
    *,
    routine_kind: str,
    occ_id: str,
    occ_start: datetime,
    occ_end: datetime,
    activities: Any,
    active_life_lease: Any,
) -> str | None:
    """Return a conflict reason if actual tool/life receipts contradict settlement."""
    block_seconds = max(1.0, (occ_end - occ_start).total_seconds())
    items = activities.get("items", ()) if isinstance(activities, Mapping) else ()
    for record in items:
        if not isinstance(record, Mapping):
            continue
        rec_state = str(record.get("state") or "").strip().lower()
        rec_kind = str(record.get("kind") or "").strip().lower()
        ref_id = str(record.get("occurrence_id") or record.get("plan_id") or "").strip()
        if occ_id and ref_id == occ_id and rec_state in ("cancelled", "interrupted", "failed", "skipped"):
            return f"activity_{rec_state}"
        if routine_kind == "sleep" and rec_kind == "sleep" and rec_state == "cancelled":
            r_start = parse_iso_moment(record.get("started_at"))
            r_end = parse_iso_moment(record.get("updated_at")) or parse_iso_moment(record.get("due_at"))
            if r_start is not None and r_end is not None:
                if r_start.astimezone(timezone.utc) < occ_end and occ_start < r_end.astimezone(timezone.utc):
                    return "sleep_cancelled"

    if isinstance(active_life_lease, Mapping):
        lease_kind = str(active_life_lease.get("kind") or "").strip().lower()
        if routine_kind in ("meal", "rest") and lease_kind == "sleep":
            l_start = parse_iso_moment(active_life_lease.get("started_at") or active_life_lease.get("updated_at"))
            l_end = parse_iso_moment(active_life_lease.get("locked_until"))
            if l_start is not None and l_end is not None:
                overlap = (min(occ_end, l_end.astimezone(timezone.utc)) - max(occ_start, l_start.astimezone(timezone.utc))).total_seconds()
                if overlap >= 0.5 * block_seconds:
                    return "conflicting_life_lease"
    return None


def _sleep_overlap_conflict(
    *,
    routine_kind: str,
    occ_start: datetime,
    occ_end: datetime,
    sleep_intervals: list[tuple[datetime, datetime, str]],
    currently_sleeping: bool,
) -> str | None:
    if routine_kind == "sleep":
        if currently_sleeping:
            return "sleep_still_active"
        return None
    block_seconds = max(1.0, (occ_end - occ_start).total_seconds())
    for s_start, s_end, s_state in sleep_intervals:
        overlap = (min(occ_end, s_end) - max(occ_start, s_start)).total_seconds()
        if overlap <= 0:
            continue
        if s_state in ("sleeping", "active") and s_start < occ_end:
            return "overlapped_by_active_sleep"
        if overlap >= 0.5 * block_seconds or s_end >= occ_end:
            return "overlapped_by_sleep"
    return None


def build_settled_routine_receipts(
    calendar_or_items: Any,
    *,
    at: datetime,
    timezone_name: Any,
    sleep_execution: Any = None,
    activities: Any = None,
    active_life_lease: Any = None,
    lookback: timedelta = SETTLED_ROUTINE_LOOKBACK,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Build structured receipts for legitimately elapsed physiological schedule blocks.

    Only accepted ``role_plan`` blocks classified as ``meal``, ``sleep``, or ``rest``
    whose window finished within ``[at - lookback, at]`` and that were not overlapped
    by actual sleep or contradicted by actual activity/lease receipts are emitted.
    """
    if isinstance(calendar_or_items, Mapping):
        raw_items = calendar_or_items.get("items", ())
    elif isinstance(calendar_or_items, (list, tuple)):
        raw_items = calendar_or_items
    else:
        return []

    at_utc = at.astimezone(timezone.utc)
    cutoff_utc = at_utc - lookback
    zone = resolve_zone(timezone_name, at.tzinfo)
    sleep_intervals, currently_sleeping = _sleep_intervals(sleep_execution, activities, at_utc)

    candidates: list[tuple[datetime, dict[str, Any]]] = []
    seen_keys: set[tuple[str, Any, str]] = set()
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        if item.get("kind") != "role_plan" or item.get("state") != "accepted":
            continue
        start = parse_iso_moment(item.get("start"))
        end = parse_iso_moment(item.get("end"))
        if start is None or end is None:
            continue
        start_utc = start.astimezone(timezone.utc)
        end_utc = end.astimezone(timezone.utc)
        if end_utc <= start_utc or end_utc > at_utc or end_utc < cutoff_utc:
            continue
        routine_kind = classify_routine_kind(item)
        if routine_kind is None:
            continue
        occ_id = str(item.get("id") or "")
        sequence = item.get("sequence", 0)
        dedup_key = (occ_id, sequence, end_utc.isoformat())
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        if _sleep_overlap_conflict(
            routine_kind=routine_kind,
            occ_start=start_utc,
            occ_end=end_utc,
            sleep_intervals=sleep_intervals,
            currently_sleeping=currently_sleeping,
        ) is not None:
            continue
        if _contradicted_by_activities_or_lease(
            routine_kind=routine_kind,
            occ_id=occ_id,
            occ_start=start_utc,
            occ_end=end_utc,
            activities=activities,
            active_life_lease=active_life_lease,
        ) is not None:
            continue

        ended_minutes_ago = max(0, int((at_utc - end_utc).total_seconds() // 60))
        receipt = {
            "receipt_kind": "settled_routine_receipt",
            "activity_kind": routine_kind,
            "occurrence_id": occ_id,
            "sequence": sequence,
            "title": str(item.get("title") or "")[:96],
            "started_at": start_utc.astimezone(zone).isoformat(timespec="minutes"),
            "ended_at": end_utc.astimezone(zone).isoformat(timespec="minutes"),
            "ended_at_utc": end_utc.isoformat(),
            "ended_minutes_ago": ended_minutes_ago,
            "basis": "scheduled_self_care",
            "status": "settled",
            "overridable_by_dialogue": True,
            "expected_effect": (
                "hunger_sated"
                if routine_kind == "meal"
                else "rest_recovered"
                if routine_kind in ("sleep", "rest")
                else "routine_settled"
            ),
        }
        candidates.append((end_utc, receipt))

    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return [receipt for _, receipt in candidates[:limit]]


def latest_settled_receipt(
    settled_receipts: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    *,
    activity_kind: str,
    at: datetime,
    max_age: timedelta,
) -> tuple[Mapping[str, Any], datetime] | None:
    """Return the most recent settled receipt of ``activity_kind`` within ``max_age`` of ``at``."""
    at_utc = at.astimezone(timezone.utc)
    best: tuple[Mapping[str, Any], datetime] | None = None
    for receipt in settled_receipts or ():
        if not isinstance(receipt, Mapping):
            continue
        if receipt.get("activity_kind") != activity_kind or receipt.get("status") != "settled":
            continue
        ended = parse_iso_moment(receipt.get("ended_at_utc") or receipt.get("ended_at"))
        if ended is None:
            continue
        ended_utc = ended.astimezone(timezone.utc)
        age = at_utc - ended_utc
        if timedelta(0) <= age <= max_age:
            if best is None or ended_utc > best[1]:
                best = (receipt, ended_utc)
    return best


def reconcile_monotonic_planning_state(
    role_state: dict[str, Any] | None,
    state_signals: dict[str, Any] | None,
    settled_receipts: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    *,
    at: datetime,
    meal_window: timedelta = MONOTONIC_MEAL_SATED_WINDOW,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Ensure card refinement sees monotonic post-settle state after a settled routine block.

    When a meal block has legitimately ended within ``meal_window`` and the persisted
    ``role_state`` has not yet caught up (its ``updated_at`` predates meal end, or it
    is still stuck on ``hungry`` right across the meal boundary), project ``hunger_level``
    to ``sated`` and strip stale pre-meal hunger prose so a refined card never contradicts
    the ended meal card immediately above it.
    """
    next_role_state = dict(role_state) if isinstance(role_state, Mapping) else None
    next_signals = dict(state_signals) if isinstance(state_signals, Mapping) else None

    settled_meal = latest_settled_receipt(
        settled_receipts,
        activity_kind="meal",
        at=at,
        max_age=meal_window,
    )
    if settled_meal is not None:
        meal_receipt, meal_ended_utc = settled_meal
        meal_ended_iso = str(meal_receipt.get("ended_at") or meal_ended_utc.isoformat())

        state_updated = (
            parse_iso_moment(next_role_state.get("updated_at"))
            if next_role_state is not None
            else None
        )
        signals_updated = (
            parse_iso_moment(next_signals.get("updated_at"))
            if next_signals is not None
            else None
        )
        effective_updated = state_updated or signals_updated
        state_predates_settle = (
            effective_updated is None
            or effective_updated.astimezone(timezone.utc) <= meal_ended_utc + MONOTONIC_STATE_GRACE_WINDOW
        )

        current_hunger_level = (
            (next_signals or {}).get("hunger_level")
            or (next_role_state or {}).get("hunger_level")
        )
        if state_predates_settle or current_hunger_level == "hungry":
            if next_signals is None:
                next_signals = {}
            next_signals["hunger_level"] = "sated"
            next_signals["settled_meal_at"] = meal_ended_iso
            next_signals["post_settle_reconciled"] = True
            if next_role_state is not None:
                next_role_state["hunger_level"] = "sated"
                next_role_state["settled_meal_at"] = meal_ended_iso
                next_role_state["post_settle_reconciled"] = True
                # Drop stale pre-meal hunger prose so refine cannot echo "还没吃早饭".
                next_role_state.pop("hunger", None)

    settled_rest = latest_settled_receipt(
        settled_receipts,
        activity_kind="rest",
        at=at,
        max_age=timedelta(minutes=90),
    ) or latest_settled_receipt(
        settled_receipts,
        activity_kind="sleep",
        at=at,
        max_age=timedelta(minutes=90),
    )
    if settled_rest is not None and next_role_state is not None:
        rest_receipt, rest_ended_utc = settled_rest
        state_updated = parse_iso_moment(next_role_state.get("updated_at"))
        if state_updated is None or state_updated.astimezone(timezone.utc) <= rest_ended_utc:
            if next_role_state.get("sleep_level") in ("sleepy", "rest"):
                next_role_state["sleep_level"] = "awake"
            next_role_state["settled_rest_at"] = str(rest_receipt.get("ended_at") or rest_ended_utc.isoformat())
            next_role_state["post_settle_reconciled"] = True
            next_role_state.pop("sleep", None)

    return next_role_state, next_signals
