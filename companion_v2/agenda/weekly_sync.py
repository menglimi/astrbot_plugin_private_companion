"""Deterministic, zero-LLM-token daily synchronization for configured weekly schedules."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from companion_v2.execution.models import digest, encode
from .calendar import event_data
from .models import Schedule
from .planning_config import (
    configured_annual_calendars,
    configured_weekly_schedule,
    planning_values,
    resolve_planning_timezone,
)
from .weekly_schedule import ResolvedDaySchedule, WeeklyScheduleItem


def weekly_item_detail(item: WeeklyScheduleItem) -> str:
    """Format optional location and detail text for a fixed weekly schedule item."""
    if item.location and item.detail:
        return f"地点：{item.location}；{item.detail}"
    if item.location:
        return f"地点：{item.location}"
    return item.detail


def weekly_item_event(
    item: WeeklyScheduleItem,
    local_day: date,
    zone: ZoneInfo,
    effective_tz: str,
) -> tuple[datetime, datetime, dict]:
    """Expand one weekly schedule item on ``local_day`` into its calendar event payload."""
    start_dt = datetime.combine(local_day, item.start, zone)
    end_dt = start_dt + timedelta(minutes=item.minutes)
    event = event_data({
        "kind": "role_plan",
        "title": item.title,
        "detail": weekly_item_detail(item),
        "schedule": json.loads(encode(Schedule(start_dt, effective_tz))),
        "duration_minutes": item.minutes,
        "presence": item.presence,
    })
    return start_dt, end_dt, event


def weekly_slot_key(
    effective_tz: str,
    local_day: date,
    start_time: time,
    minutes: int,
    title: str,
) -> str:
    """Stable per-day key identifying one configured fixed timetable slot."""
    return digest([
        "weekly-slot.v1",
        effective_tz,
        local_day.isoformat(),
        start_time.strftime("%H:%M"),
        int(minutes),
        title,
    ])[:16]


def resolved_day_hash(effective_tz: str, resolved: ResolvedDaySchedule) -> str:
    """Deterministic fingerprint for a resolved local day's weekly schedule."""
    return digest([
        "weekly-day.v1",
        effective_tz,
        resolved.local_date.isoformat(),
        resolved.status,
        [
            (
                item.start.strftime("%H:%M"),
                item.end.strftime("%H:%M"),
                item.minutes,
                item.title,
                item.detail,
                item.location,
                item.presence,
                item.interruptibility,
            )
            for item in resolved.items
        ],
    ])


def is_fixed_weekly_record(record: Mapping) -> bool:
    """Return True when a calendar record originated from the fixed weekly schedule."""
    planning = record.get("planning")
    if not isinstance(planning, Mapping):
        return False
    return planning.get("fixed") is True or planning.get("source") == "weekly_schedule"


def is_human_protected_weekly_record(record: Mapping) -> bool:
    """Return True when a user edit, exception, or reminder protects this fixed slot."""
    changed_by = record.get("changed_by")
    if isinstance(changed_by, Mapping) and changed_by.get("kind") == "human":
        return True
    if record.get("exceptions") or record.get("reminder_id"):
        return True
    return False


def _record_local_date(record: Mapping, zone: ZoneInfo) -> str | None:
    planning = record.get("planning")
    if isinstance(planning, Mapping):
        local_date = planning.get("local_date")
        if type(local_date) is str and local_date:
            return local_date
    schedule = record.get("schedule")
    if isinstance(schedule, Mapping) and type(schedule.get("anchor")) is str:
        try:
            return datetime.fromisoformat(schedule["anchor"]).astimezone(zone).date().isoformat()
        except ValueError:
            return None
    return None


def _record_slot_key(record: Mapping, *, local_day: date, zone: ZoneInfo, effective_tz: str) -> str | None:
    planning = record.get("planning")
    if isinstance(planning, Mapping):
        stored = planning.get("weekly_slot_key")
        if type(stored) is str and stored:
            return stored
    schedule = record.get("schedule")
    if not isinstance(schedule, Mapping) or type(schedule.get("anchor")) is not str:
        return None
    try:
        anchor_local = datetime.fromisoformat(schedule["anchor"]).astimezone(zone)
    except ValueError:
        return None
    duration = record.get("duration_minutes")
    title = record.get("title")
    if type(duration) is not int or type(title) is not str:
        return None
    return weekly_slot_key(effective_tz, local_day, anchor_local.time(), duration, title)


def day_weekly_records(app, context, *, local_day: date, zone: ZoneInfo) -> tuple[dict, ...]:
    """Read all role-owned weekly schedule records (accepted or cancelled) for ``local_day``."""
    records_repo = app.calendar.records
    role_key = records_repo.role_key(context)
    day_iso = local_day.isoformat()
    day_start_utc = datetime.combine(local_day, time.min, zone).astimezone(timezone.utc)
    day_end_utc = datetime.combine(local_day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    first_utc_day = (day_start_utc - timedelta(days=1)).date().isoformat()
    last_utc_day = (day_end_utc + timedelta(days=1)).date().isoformat()
    rows = app.runtime.read_all(
        """SELECT record_json FROM calendar_records
           WHERE owner_key = ?
             AND json_extract(record_json, '$.kind') = 'role_plan'
             AND (json_extract(record_json, '$.planning.source') = 'weekly_schedule'
                  OR json_extract(record_json, '$.planning.fixed') = 1)
             AND (json_extract(record_json, '$.planning.local_date') = ?
                  OR substr(json_extract(record_json, '$.schedule.anchor'), 1, 10) BETWEEN ? AND ?)
           ORDER BY record_id""",
        (role_key, day_iso, first_utc_day, last_utc_day),
    )
    matched: dict[str, dict] = {}
    for row in rows:
        record = json.loads(row["record_json"])
        if _record_local_date(record, zone) == day_iso:
            matched[record["id"]] = record
    for item in records_repo._legacy_role_plans(context):
        record = item["record"]
        if is_fixed_weekly_record(record) and _record_local_date(record, zone) == day_iso:
            matched.setdefault(record["id"], record)
    return tuple(matched[key] for key in sorted(matched))


def human_touched_weekly_slot_keys(
    app,
    context,
    *,
    local_day: date,
    zone: ZoneInfo,
    effective_tz: str,
) -> frozenset[str]:
    """Return fixed slot keys manually edited, moved, cancelled, or reminded by a human."""
    touched: set[str] = set()
    for record in day_weekly_records(app, context, local_day=local_day, zone=zone):
        if not is_human_protected_weekly_record(record):
            continue
        slot_key = _record_slot_key(
            record, local_day=local_day, zone=zone, effective_tz=effective_tz,
        )
        if slot_key:
            touched.add(slot_key)
    return frozenset(touched)


def _record_matches_desired(record: Mapping, event: Mapping, interruptibility: str) -> bool:
    planning = record.get("planning")
    current_interruptibility = planning.get("interruptibility") if isinstance(planning, Mapping) else None
    return (
        record.get("title") == event["title"]
        and record.get("detail") == event["detail"]
        and record.get("presence") == event["presence"]
        and record.get("duration_minutes") == event["duration_minutes"]
        and record.get("schedule") == event["schedule"]
        and current_interruptibility == interruptibility
    )


def sync_daily_weekly_schedule(app, context, *, at: datetime | None = None) -> dict:
    """Deterministically materialize today's configured fixed weekly schedule with 0 LLM tokens.

    Works whenever ``calendar_enabled`` is True and ``planning_weekly_schedule`` is
    configured, regardless of ``planning_enabled``, ``schedule_simulation_mode``
    (``orchestrated`` or ``continuous``), or background planning model availability.

    Preserves user edits/cancellations/exceptions/reminders, includes in-progress
    classes (``start_dt <= now < end_dt``), reconciles removed or overridden future
    unstarted auto-synced entries, and stays strictly idempotent across repeats.
    """
    if getattr(app, "calendar", None) is None or getattr(app, "role_state", None) is None:
        return {
            "state": "unavailable",
            "saved": 0,
            "revised": 0,
            "cancelled": 0,
            "skipped": 0,
        }
    now = app.tasks.now() if at is None else at
    settings = planning_values(app.role_state.settings(context)[0])
    if not settings["calendar_enabled"]:
        return {
            "state": "calendar_disabled",
            "saved": 0,
            "revised": 0,
            "cancelled": 0,
            "skipped": 0,
        }
    weekly = configured_weekly_schedule(settings.get("planning_weekly_schedule", ""))
    if weekly is None:
        return {
            "state": "empty",
            "saved": 0,
            "revised": 0,
            "cancelled": 0,
            "skipped": 0,
        }
    app.calendar.access.check(context, "calendar.write", at=now)

    effective_tz = resolve_planning_timezone(settings)
    zone = ZoneInfo(effective_tz)
    local_now = now.astimezone(zone)
    local_day = local_now.date()
    day_start = datetime.combine(local_day, time.min, zone)
    day_end = datetime.combine(local_day + timedelta(days=1), time.min, zone)

    annual_calendars = configured_annual_calendars(settings["planning_annual_calendars"])
    from companion_v2.conversation.perception_settings import read_perception_values
    perception = read_perception_values(app, context, now, role_only=True)
    resolved = weekly.resolve_day(
        local_day,
        annual_calendars=annual_calendars,
        holiday_enabled=perception["holiday_enabled"],
        holiday_country=perception["holiday_country"],
    )
    schedule_hash = resolved_day_hash(effective_tz, resolved)

    desired: list[tuple[str, WeeklyScheduleItem, datetime, datetime, dict]] = []
    for item in resolved.items:
        start_dt, end_dt, event = weekly_item_event(item, local_day, zone, effective_tz)
        if end_dt <= now or start_dt >= day_end or end_dt > day_end:
            continue
        slot_key = weekly_slot_key(effective_tz, local_day, item.start, item.minutes, item.title)
        desired.append((slot_key, item, start_dt, end_dt, event))
    desired_slot_keys = {entry[0] for entry in desired}

    existing_weekly = day_weekly_records(app, context, local_day=local_day, zone=zone)
    protected_slot_keys: set[str] = set()
    accepted_by_slot: dict[str, list[dict]] = {}
    for record in existing_weekly:
        slot_key = _record_slot_key(
            record, local_day=local_day, zone=zone, effective_tz=effective_tz,
        )
        if not slot_key:
            continue
        if is_human_protected_weekly_record(record):
            protected_slot_keys.add(slot_key)
        if record.get("state") == "accepted":
            accepted_by_slot.setdefault(slot_key, []).append(record)

    page = app.calendar.occurrences(
        context,
        start=day_start.astimezone(timezone.utc),
        end=day_end.astimezone(timezone.utc),
        kinds=("role_plan",),
    )
    active_signatures: set[tuple[str, str, int]] = set()
    for occ in page.get("items", ()):
        if occ.get("state") != "accepted":
            continue
        try:
            occ_start = datetime.fromisoformat(occ["start"])
            occ_end = datetime.fromisoformat(occ["end"])
            minutes = int(round((occ_end - occ_start).total_seconds() / 60))
        except (KeyError, TypeError, ValueError):
            continue
        active_signatures.add((occ["title"], occ["start"], minutes))

    saved = 0
    revised = 0
    cancelled = 0
    skipped = 0

    # Reconcile unstarted auto-synced weekly entries removed by a schedule edit or day override.
    for record in existing_weekly:
        if record.get("state") != "accepted" or is_human_protected_weekly_record(record):
            continue
        slot_key = _record_slot_key(
            record, local_day=local_day, zone=zone, effective_tz=effective_tz,
        )
        if not slot_key or slot_key in desired_slot_keys:
            continue
        try:
            rec_start = datetime.fromisoformat(record["schedule"]["anchor"])
        except (KeyError, TypeError, ValueError):
            continue
        if rec_start <= now:
            continue
        app.calendar.command(
            context,
            identifier=record["id"],
            action="cancel",
            expected_revision=record["revision"],
            operation_key=f"weekly-sync:cancel:{record['id']}:r{record['revision']}:{schedule_hash[:12]}",
        )
        cancelled += 1

    role_key = app.calendar.records.role_key(context)
    for slot_key, item, start_dt, _end_dt, event in desired:
        if slot_key in protected_slot_keys:
            skipped += 1
            continue
        planning_meta = {
            "mode": "daily",
            "slot": f"weekly-sync:{effective_tz}:{local_day.isoformat()}",
            "source": "weekly_schedule",
            "fixed": True,
            "local_date": local_day.isoformat(),
            "weekly_slot_key": slot_key,
            "schedule_hash": schedule_hash,
            "interruptibility": item.interruptibility,
        }
        active_for_slot = accepted_by_slot.get(slot_key, ())
        if active_for_slot:
            current = active_for_slot[0]
            if (
                start_dt > now
                and not is_human_protected_weekly_record(current)
                and not current.get("details")
                and not _record_matches_desired(current, event, item.interruptibility)
            ):
                app.calendar.command(
                    context,
                    identifier=current["id"],
                    action="revise",
                    expected_revision=current["revision"],
                    operation_key=f"weekly-sync:revise:{current['id']}:r{current['revision']}:{schedule_hash[:12]}",
                    data=event,
                    sources=(),
                    planning=planning_meta,
                )
                revised += 1
            else:
                skipped += 1
            continue

        signature = (event["title"], event["schedule"]["anchor"], event["duration_minutes"])
        if signature in active_signatures:
            skipped += 1
            continue

        base_id = "weekly-fixed-" + digest([role_key, effective_tz, local_day.isoformat(), slot_key])
        prior = app.calendar.records.get(context, base_id)
        if prior is None:
            identifier = base_id
        elif prior.get("state") == "accepted" or is_human_protected_weekly_record(prior):
            skipped += 1
            continue
        else:
            identifier = "weekly-fixed-" + digest([
                role_key, effective_tz, local_day.isoformat(), slot_key, schedule_hash,
            ])
            if app.calendar.records.get(context, identifier) is not None:
                skipped += 1
                continue

        app.calendar.command(
            context,
            identifier=identifier,
            action="create",
            expected_revision=0,
            operation_key=f"weekly-sync:create:{identifier}",
            data=event,
            sources=(),
            planning=planning_meta,
        )
        active_signatures.add(signature)
        saved += 1

    if saved or revised or cancelled:
        mark_cal = getattr(getattr(app, "state_maintenance", None), "mark_calendar_changed", None)
        if callable(mark_cal):
            try:
                mark_cal(context, at=now)
            except Exception:
                pass

    return {
        "state": "synced" if (saved or revised or cancelled) else "up_to_date",
        "local_date": local_day.isoformat(),
        "status": resolved.status,
        "saved": saved,
        "revised": revised,
        "cancelled": cancelled,
        "skipped": skipped,
    }
