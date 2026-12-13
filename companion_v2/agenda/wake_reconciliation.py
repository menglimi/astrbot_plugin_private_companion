"""Wake-reconciliation for daily role_plan timelines when actual wake overlaps planned blocks.

When ``body_clock`` finishes sleep later than nominal wake (for example due to
``sleep_variation_minutes`` or oversleep), an unstarted daily morning block such as
breakfast (``08:30-09:15``) can overlap the actual sleep end (``08:50``). This module
reconciles overlapping daily role plans deterministically and smoothly cascades any
subsequent unstarted mutable blocks so zero timeline overlap occurs while respecting
immutable barriers (fixed weekly schedules, commitments, human edits, reminders).
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
import logging
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.execution.models import TaskError, digest, stamp
from .planning_config import planning_values, resolve_planning_timezone


logger = logging.getLogger(__name__)

_SLEPT_THROUGH_MORNING_SHIFT_WINDOW = timedelta(minutes=90)
_MAX_BARRIER_JUMP_SHIFT = timedelta(minutes=120)
_MORNING_MEAL_RECOVERY_HORIZON = timedelta(hours=2)


def _is_mutable_daily_role_plan(record: dict[str, Any] | None) -> bool:
    if not isinstance(record, dict):
        return False
    if record.get("kind") != "role_plan" or record.get("state") != "accepted":
        return False
    planning = record.get("planning")
    if not isinstance(planning, dict) or planning.get("mode") != "daily":
        return False
    if planning.get("fixed") is True or planning.get("source") == "weekly_schedule":
        return False
    schedule = record.get("schedule")
    if not isinstance(schedule, dict) or schedule.get("frequency") != "once":
        return False
    if record.get("reminder_id"):
        return False
    if record.get("sources"):
        return False
    if (record.get("changed_by") or {}).get("kind") == "human":
        return False
    return True


def _is_morning_meal_or_wake(occ: dict[str, Any], record: dict[str, Any]) -> bool:
    from .planning import _is_meal_block
    from .planning_output import normalize_activity_kind

    for entry in (occ, record):
        planning = entry.get("planning")
        if isinstance(planning, dict):
            kind = normalize_activity_kind(planning.get("activity_kind"))
            if kind in ("meal", "wake"):
                return True
    return _is_meal_block(occ, record)


def _first_barrier_collision(
    start: datetime,
    end: datetime,
    barriers: list[tuple[datetime, datetime]],
) -> tuple[datetime, datetime] | None:
    for b_start, b_end in barriers:
        if start < b_end and b_start < end:
            return b_start, b_end
    return None


def _place_without_barrier_collision(
    desired_start: datetime,
    duration: timedelta,
    *,
    original_start: datetime,
    day_end: datetime,
    barriers: list[tuple[datetime, datetime]],
) -> datetime | None:
    """Place ``[start, start + duration]`` avoiding immutable barriers and ``day_end``."""
    candidate = desired_start
    for _ in range(len(barriers) + 1):
        candidate_end = candidate + duration
        if candidate_end > day_end:
            return None
        if candidate - original_start > _MAX_BARRIER_JUMP_SHIFT:
            return None
        hit = _first_barrier_collision(candidate, candidate_end, barriers)
        if hit is None:
            return candidate
        candidate = max(candidate, hit[1])
    return None


def reconcile_schedule_after_wake(
    app: Any,
    context: Any,
    *,
    sleep_started_at: datetime,
    actual_wake_at: datetime,
) -> dict[str, int]:
    """Shift/reconcile mutable daily role plans overlapping ``[sleep_started_at, actual_wake_at)``.

    Idempotent and fail-open: returns ``{"shifted": int, "cancelled": int, "unchanged": int}``.
    """
    result = {"shifted": 0, "cancelled": 0, "unchanged": 0}
    calendar = getattr(app, "calendar", None)
    role_state = getattr(app, "role_state", None)
    runtime = getattr(app, "runtime", None)
    if calendar is None or role_state is None or context is None:
        return result
    if sleep_started_at is None or actual_wake_at is None:
        return result
    sleep_start_utc = sleep_started_at.astimezone(timezone.utc)
    wake_utc = actual_wake_at.astimezone(timezone.utc)
    if wake_utc <= sleep_start_utc:
        return result

    try:
        calendar.access.check(context, "calendar.write", at=wake_utc)
        settings = planning_values(role_state.settings(context)[0])
        if not settings.get("calendar_enabled", True):
            return result
        from companion_v2.role_work.life.timezone_policy import effective_planning_timezone

        effective_tz = effective_planning_timezone(
            runtime,
            resolve_planning_timezone(settings),
            context=context,
        )
        zone = ZoneInfo(effective_tz)
    except Exception:
        return result

    wake_local = wake_utc.astimezone(zone)
    day_start = datetime.combine(wake_local.date(), time.min, zone)
    day_end = datetime.combine(wake_local.date() + timedelta(days=1), time.min, zone)
    query_start = min(day_start.astimezone(timezone.utc), sleep_start_utc)
    query_end = min(day_end.astimezone(timezone.utc), wake_utc + timedelta(hours=18))
    if query_end <= query_start:
        return result

    try:
        page = calendar.occurrences(
            context,
            start=query_start,
            end=query_end,
            kinds=("role_plan", "commitment"),
        )
    except TaskError:
        return result

    entries: list[dict[str, Any]] = []
    barriers: list[tuple[datetime, datetime]] = []
    for occ in page.get("items", ()):
        if not isinstance(occ, dict) or occ.get("state") != "accepted":
            continue
        try:
            occ_start = datetime.fromisoformat(occ["start"]).astimezone(timezone.utc)
            occ_end = datetime.fromisoformat(occ["end"]).astimezone(timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue
        if occ_end <= occ_start or occ_end <= sleep_start_utc:
            continue
        record = calendar.records.get(context, occ["id"])
        mutable = _is_mutable_daily_role_plan(record)
        if not mutable:
            barriers.append((occ_start, occ_end))
            continue
        entries.append({
            "occ": occ,
            "record": record,
            "start": occ_start,
            "end": occ_end,
            "duration": occ_end - occ_start,
            "morning_meal_or_wake": _is_morning_meal_or_wake(occ, record),
        })

    if not entries:
        return result

    entries.sort(key=lambda item: (item["start"], item["end"], item["record"]["id"]))
    barriers.sort(key=lambda pair: (pair[0], pair[1]))

    overlapping = [item for item in entries if item["start"] < wake_utc and item["end"] > sleep_start_utc]
    if not overlapping:
        result["unchanged"] = len(entries)
        return result

    has_later_meal = any(
        item["morning_meal_or_wake"]
        and item["start"] >= wake_utc
        and item["start"] <= wake_utc + _MORNING_MEAL_RECOVERY_HORIZON
        for item in entries
    )

    day_end_utc = day_end.astimezone(timezone.utc)
    actions: list[tuple[str, dict[str, Any], datetime | None]] = []
    cursor = wake_utc
    shifted_any = False

    for item in entries:
        occ_start = item["start"]
        occ_end = item["end"]
        duration = item["duration"]
        overlaps_sleep = occ_start < wake_utc and occ_end > sleep_start_utc

        if overlaps_sleep:
            straddles_wake = occ_start < wake_utc < occ_end
            recover_slept_through_meal = (
                occ_end <= wake_utc
                and item["morning_meal_or_wake"]
                and not has_later_meal
                and (wake_utc - occ_end) <= _SLEPT_THROUGH_MORNING_SHIFT_WINDOW
            )
            if not straddles_wake and not recover_slept_through_meal:
                actions.append(("cancel", item, None))
                continue
            desired = max(cursor, wake_utc)
            placed = _place_without_barrier_collision(
                desired,
                duration,
                original_start=occ_start,
                day_end=day_end_utc,
                barriers=barriers,
            )
            if placed is None:
                actions.append(("cancel", item, None))
                continue
            actions.append(("shift", item, placed))
            cursor = placed + duration
            shifted_any = True
            if item["morning_meal_or_wake"]:
                has_later_meal = True
            continue

        # Subsequent unstarted block on the same day.
        if shifted_any and occ_start < cursor:
            placed = _place_without_barrier_collision(
                cursor,
                duration,
                original_start=occ_start,
                day_end=day_end_utc,
                barriers=barriers,
            )
            if placed is None:
                actions.append(("cancel", item, None))
                continue
            actions.append(("shift", item, placed))
            cursor = placed + duration
        else:
            result["unchanged"] += 1
            cursor = max(cursor, occ_end)

    wake_token = stamp(wake_utc)
    mutated = False
    for action_kind, item, new_start in actions:
        record = item["record"]
        rec_id = record["id"]
        rev = record["revision"]
        op_key = "wake-reconcile:" + digest([wake_token, rec_id, rev, action_kind])
        try:
            if action_kind == "cancel":
                calendar.command(
                    context,
                    identifier=rec_id,
                    action="cancel",
                    expected_revision=rev,
                    operation_key=op_key,
                    sources=(),
                )
                result["cancelled"] += 1
                mutated = True
            elif action_kind == "shift" and new_start is not None:
                updated_schedule = {
                    **record["schedule"],
                    "anchor": new_start.astimezone(zone).isoformat(),
                }
                updated_data = {
                    "kind": record["kind"],
                    "title": record["title"],
                    "detail": record["detail"],
                    "schedule": updated_schedule,
                    "duration_minutes": record["duration_minutes"],
                    "presence": record["presence"],
                }
                updated_planning = {
                    **(record.get("planning") or {}),
                    "wake_reconciled_at": wake_token,
                }
                calendar.command(
                    context,
                    identifier=rec_id,
                    action="revise",
                    expected_revision=rev,
                    operation_key=op_key,
                    data=updated_data,
                    sources=(),
                    planning=updated_planning,
                )
                result["shifted"] += 1
                mutated = True
        except TaskError as error:
            logger.debug(
                "[CompanionV2] 醒后日程对账单条跳过 id=%s action=%s code=%s",
                rec_id, action_kind, getattr(error, "code", type(error).__name__),
            )
            continue

    if mutated:
        maintenance = getattr(app, "state_maintenance", None)
        mark_cal = getattr(maintenance, "mark_calendar_changed", None)
        if callable(mark_cal):
            try:
                mark_cal(context, at=wake_utc)
            except Exception:
                pass
        logger.info(
            "[CompanionV2] 醒后时间线对账完成 wake=%s shifted=%d cancelled=%d unchanged=%d",
            wake_local.isoformat(timespec="minutes"),
            result["shifted"],
            result["cancelled"],
            result["unchanged"],
        )
    return result
