"""Bounded planning material from the original calendar, goals and memory owners."""

from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from companion_v2.conversation.messages import event_from_document
from companion_v2.conversation.date_context import FIXED_HOLIDAYS, project_local_date
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.identity_policy.private_domain import source_ref
from companion_v2.memory.models import AtomRef
from companion_v2.memory.pinned import visible_fact
from companion_v2.role_work.growth.configuration import INFLUENCE_NOTES, skill_settings, skills_enabled
from companion_v2.role_work.life.scheduling import (
    bedtime_at,
    project_sleep_occurrence,
    sleep_schedule_summary,
)
from companion_v2.sources.privacy import redact_public_text
from .calendar import event_data
from .models import Schedule
from .planning_config import (PLANNING_DENSITY_BALANCED, SCHEDULE_MODE_ORCHESTRATED,
                              configured_annual_calendars, configured_weather_location,
                              configured_weather_max_age, configured_weekly_schedule,
                              planning_values, resolve_planning_timezone)
from .weather_material import planning_weather_material
from .weekly_sync import human_touched_weekly_slot_keys, weekly_item_event, weekly_slot_key


MATERIAL_CHARS = 16384
INTERVENTION_DIALOGUE_WINDOW = timedelta(minutes=12)


def _intervention_dialogue(app, context, at, *, validate_at=None):
    """Freeze the dialogue window at capture while rechecking current access."""
    from companion_v2.conversation.native_history import dialogue

    return dialogue(app.messages, context, validate_at or at,
                    start=stamp(at - INTERVENTION_DIALOGUE_WINDOW), end=stamp(at),
                    limit=16, max_chars=8000)


def _dialogue_fingerprint(dialogue):
    return digest([(item["observation_id"], item["content_hash"], item["speaker"])
                   for item in dialogue]) if dialogue else None


def planning_calendar_context(at, end, zone, annual_calendars=(), *, holiday_enabled=True,
                              holiday_country="CN", automatic_solar_terms_enabled=True,
                              solar_term_port=None):
    local_start, local_end = at.astimezone(zone), end.astimezone(zone)
    last_day = local_end.date() - timedelta(days=1) if local_end.time() == time.min else local_end.date()
    holidays = []
    for year in range(local_start.year, last_day.year + 1):
        for (month, day), name in FIXED_HOLIDAYS.items():
            candidate = date(year, month, day)
            if local_start.date() <= candidate <= last_day:
                holidays.append({"date": candidate.isoformat(), "name": name})
    holidays.sort(key=lambda item: item["date"])
    configured = {}
    for calendar in annual_calendars:
        for field, values in (("holiday", calendar.holiday_days),
                              ("makeup_workday", calendar.makeup_workdays),
                              ("solar_terms", calendar.solar_terms)):
            for day, name in values:
                if local_start.date() <= day <= last_day:
                    row = configured.setdefault(day, {"date": day.isoformat(), "holiday": None,
                                                        "makeup_workday": None, "solar_terms": []})
                    if field == "solar_terms":
                        row[field].append(name)
                    else:
                        row[field] = name
    days, used_chars, partial = [], 0, False
    for row in (configured[day] for day in sorted(configured)):
        size = len(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size > 4096:
            partial = True
            break
        days.append(row)
        used_chars += size
    return {"today": project_local_date(at, zone.key, annual_calendars,
                                        holiday_enabled=holiday_enabled,
                                        holiday_country=holiday_country,
                                        automatic_solar_terms_enabled=automatic_solar_terms_enabled,
                                        solar_term_port=solar_term_port),
            "fixed_gregorian_holidays_in_window": holidays,
            "configured_annual_calendar": {"basis": "operator_configured_annual_calendar",
             "years": sorted(item.year for item in annual_calendars), "days": days, "partial": partial}}


def _role_state_summary(app, context, at, *, role_global=False):
    service = getattr(app, "role_state", None)
    if service is None:
        return None
    try:
        if role_global and service.records.storage(context) != "role":
            return None
        state = service.read(context, at=at)
    except Exception:
        return None
    if not isinstance(state, dict) or state.get("state") in ("disabled", "unknown"):
        return None
    values = state.get("values") or {}
    if not isinstance(values, dict):
        return None
    summary = {}
    if isinstance(values.get("energy"), int):
        summary["energy"] = values["energy"]
    if role_global and state.get("sources"):
        from companion_v2.role_work.state.service import STATUS_LEVELS
        for key in ("hunger_level", "sleep_level", "busy_level"):
            value = values.get(key)
            if isinstance(value, str) and value in STATUS_LEVELS[key]:
                summary[key] = value
    else:
        for key in ("sleep", "busy", "hunger", "health", "location"):
            if isinstance(values.get(key), str) and values[key].strip():
                summary[key] = values[key].strip()[:120]
        mood_val = values.get("mood")
        if isinstance(mood_val, str) and mood_val.strip():
            summary["mood"] = mood_val.strip()[:120]
        elif isinstance(mood_val, dict):
            desc = mood_val.get("description")
            if isinstance(desc, str) and desc.strip():
                summary["mood"] = desc.strip()[:120]
        conditions = [item.get("text", "").strip()[:120] for item in (values.get("conditions") or ())
                      if isinstance(item, dict) and isinstance(item.get("text"), str) and item.get("text").strip()]
        if conditions:
            summary["conditions"] = conditions[:4]
    if summary:
        summary["basis"] = "role_simulation"
        summary["updated_at"] = state.get("updated_at")
        if state.get("updated_at"):
            summary["age_minutes"] = max(0, round((at - datetime.fromisoformat(state["updated_at"])).total_seconds() / 60))
    return summary or None


def _recent_life_summary(app, context, at):
    service = getattr(app, "role_state", None)
    if service is None:
        return None
    try:
        activities = service.activity_context(context)
    except Exception:
        return None
    items = []
    for item in (activities.get("items") or ())[:3]:
        if not isinstance(item, dict) or item.get("sources"):
            continue
        entry = {"kind": item.get("kind") or "activity", "state": item.get("state")}
        desc = item.get("description")
        if isinstance(desc, str) and desc.strip():
            entry["description"] = desc.strip()[:140]
        for key in ("started_at", "updated_at", "due_at"):
            if isinstance(item.get(key), str) and item[key]:
                entry[key] = item[key]
        items.append(entry)
    return items or None


def _sleep_schedule_summary(app, context):
    body_clock = getattr(getattr(app, "role_state", None), "body_clock", None)
    if body_clock is None:
        return None
    try:
        return sleep_schedule_summary(body_clock.sleep_settings(context))
    except Exception:
        return None


def _projected_sleep_windows(app, context, *, at, end, active_sleep_window=None, sleep_execution=None):
    """Project upcoming scheduled night sleep windows including natural variation wake margin."""
    body_clock = getattr(getattr(app, "role_state", None), "body_clock", None)
    if body_clock is None:
        return ()
    try:
        settings = body_clock.sleep_settings(context)
    except Exception:
        return ()
    if not isinstance(settings, dict) or not settings.get("sleep_enabled"):
        return ()
    sleep_time = settings.get("sleep_time")
    sleep_timezone = settings.get("sleep_timezone")
    sleep_minutes = settings.get("sleep_minutes")
    if not isinstance(sleep_time, str) or not isinstance(sleep_timezone, str) or type(sleep_minutes) is not int:
        return ()
    try:
        bedtime = time.fromisoformat(sleep_time)
        sleep_zone = ZoneInfo(sleep_timezone)
    except (ValueError, KeyError):
        return ()
    duration = max(1, min(1440, sleep_minutes))
    raw_variation = settings.get("sleep_variation_minutes", 0)
    variation = max(0, min(120, raw_variation)) if type(raw_variation) is int else 0
    at_utc = at.astimezone(timezone.utc)
    end_utc = end.astimezone(timezone.utc)
    active_utc = (
        (active_sleep_window[0].astimezone(timezone.utc), active_sleep_window[1].astimezone(timezone.utc))
        if active_sleep_window is not None else None
    )
    completed_start_utc = None
    completed_end_utc = None
    if isinstance(sleep_execution, dict) and sleep_execution.get("state") == "awake":
        try:
            raw_s = sleep_execution.get("started_at")
            raw_e = sleep_execution.get("ended_at")
            if isinstance(raw_s, str) and raw_s and isinstance(raw_e, str) and raw_e:
                cs = datetime.fromisoformat(raw_s)
                ce = datetime.fromisoformat(raw_e)
                if cs.tzinfo is not None and ce.tzinfo is not None and ce.astimezone(timezone.utc) <= at_utc:
                    completed_start_utc = cs.astimezone(timezone.utc)
                    completed_end_utc = ce.astimezone(timezone.utc)
        except (ValueError, TypeError):
            pass
    from companion_v2.foundation.refs import RoleOwnerRef
    owner = RoleOwnerRef(
        context.scope.installation_id,
        context.scope.bot_id,
        context.role_binding.role.subject_id,
    )
    try:
        first_day, first_due = project_sleep_occurrence(body_clock, context, owner, settings, at_utc)
    except Exception:
        return ()
    windows = []
    for day_offset in (0, 1):
        schedule_day = first_day + timedelta(days=day_offset)
        exact_start = (
            first_due.astimezone(timezone.utc)
            if day_offset == 0
            else bedtime_at(owner, schedule_day, sleep_timezone, bedtime, variation)
        )
        nominal_start = datetime.combine(schedule_day, bedtime, tzinfo=sleep_zone).astimezone(timezone.utc)
        nominal_end = nominal_start + timedelta(minutes=duration)
        exact_end = exact_start + timedelta(minutes=duration)
        proj_start = min(nominal_start, exact_start)
        proj_end = max(exact_end, nominal_end + timedelta(minutes=variation))
        if proj_end <= at_utc or proj_start >= end_utc:
            continue
        if active_utc is not None and proj_start < active_utc[1] and active_utc[0] < proj_end:
            continue
        if completed_start_utc is not None and completed_end_utc is not None:
            if proj_start - timedelta(hours=4) <= completed_start_utc <= proj_end:
                continue
        windows.append((proj_start, proj_end))
    return tuple(windows)


def _sleep_execution_summary(app, context, at):
    """Privacy-safe live sleep execution facts (no chat or window-private text)."""
    body_clock = getattr(getattr(app, "role_state", None), "body_clock", None)
    if body_clock is None:
        return None
    try:
        raw = body_clock.read(context, now=at)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    state = raw.get("state")
    if state not in ("sleeping", "awake", "interrupted"):
        return None
    summary = {"state": state}
    if isinstance(raw.get("started_at"), str) and raw["started_at"]:
        summary["started_at"] = raw["started_at"]
    if isinstance(raw.get("planned_wake_at"), str) and raw["planned_wake_at"]:
        summary["planned_wake_at"] = raw["planned_wake_at"]
    if isinstance(raw.get("ended_at"), str) and raw["ended_at"]:
        summary["ended_at"] = raw["ended_at"]
    if raw.get("kind") in ("night", "nap", "manual"):
        summary["sleep_kind"] = raw["kind"]
    debt = raw.get("sleep_debt_minutes")
    if isinstance(debt, (int, float)):
        summary["debt_minutes"] = int(debt)
    return summary


def _scheduled_sleep_windows(sleep_schedule, sleep_execution, active_sleep_window, at, end, zone):
    """Project nominal sleep windows intersecting ``[at, end)`` in UTC.

    Skips windows already superseded by an active sleep execution receipt (which
    carries the exact actual bedtime/wake) or by a night sleep that already
    completed before ``at``.
    """
    if not isinstance(sleep_schedule, dict) or not sleep_schedule.get("enabled"):
        return ()
    raw_time = sleep_schedule.get("sleep_time")
    raw_minutes = sleep_schedule.get("duration_minutes")
    if not isinstance(raw_time, str) or type(raw_minutes) is not int or raw_minutes <= 0:
        return ()
    try:
        bedtime = time.fromisoformat(raw_time)
    except ValueError:
        return ()
    raw_tz = sleep_schedule.get("timezone")
    try:
        sleep_zone = ZoneInfo(raw_tz) if isinstance(raw_tz, str) and raw_tz.strip() else zone
    except Exception:
        sleep_zone = zone
    duration = timedelta(minutes=max(1, min(1440, raw_minutes)))
    at_utc = at.astimezone(timezone.utc)
    horizon_end = min(end, at + timedelta(days=31))
    end_utc = horizon_end.astimezone(timezone.utc)
    if end_utc <= at_utc:
        return ()
    active_utc = (
        (active_sleep_window[0].astimezone(timezone.utc), active_sleep_window[1].astimezone(timezone.utc))
        if active_sleep_window is not None
        else None
    )
    completed_start_utc = None
    completed_end_utc = None
    if isinstance(sleep_execution, dict) and sleep_execution.get("state") == "awake":
        try:
            raw_s = sleep_execution.get("started_at")
            raw_e = sleep_execution.get("ended_at")
            if isinstance(raw_s, str) and raw_s and isinstance(raw_e, str) and raw_e:
                cs = datetime.fromisoformat(raw_s)
                ce = datetime.fromisoformat(raw_e)
                if cs.tzinfo is not None and ce.tzinfo is not None and ce.astimezone(timezone.utc) <= at_utc:
                    completed_start_utc = cs.astimezone(timezone.utc)
                    completed_end_utc = ce.astimezone(timezone.utc)
        except (ValueError, TypeError):
            pass
    first_day = at_utc.astimezone(sleep_zone).date() - timedelta(days=1)
    last_day = end_utc.astimezone(sleep_zone).date()
    windows = []
    day = first_day
    while day <= last_day:
        s_start = datetime.combine(day, bedtime, tzinfo=sleep_zone).astimezone(timezone.utc)
        s_end = s_start + duration
        day += timedelta(days=1)
        if s_end <= at_utc or s_start >= end_utc:
            continue
        if active_utc is not None:
            if s_start - timedelta(hours=2) < active_utc[1] and active_utc[0] < s_end + timedelta(hours=2):
                continue
        if completed_start_utc is not None and completed_end_utc is not None:
            if s_start - timedelta(hours=4) <= completed_start_utc <= s_end:
                continue
        windows.append((s_start, s_end))
    return tuple(windows)


def _structural_state_signals(app, context):
    """Strictly structural, private-text-free role state enums for role-global refine."""
    service = getattr(app, "role_state", None)
    if service is None:
        return None
    try:
        settings, _ = service.settings(context)
        if not settings.get("enabled", True):
            return None
        if service.records.storage(context) != "role":
            return None
        record = service.records.get(context, "current")
    except Exception:
        return None
    if not isinstance(record, dict):
        return None
    values = record.get("values")
    if not isinstance(values, dict):
        return None
    from companion_v2.role_work.state.model_wire import OUTING_KINDS, ROOM_CATEGORIES
    signals = {}
    if settings.get("hunger_enabled", True):
        hunger_level = values.get("hunger_level")
        if isinstance(hunger_level, str) and hunger_level in ("sated", "hungry", "full"):
            signals["hunger_level"] = hunger_level
    if settings.get("location_enabled", True):
        room_category = values.get("room_category")
        if isinstance(room_category, str) and room_category in ROOM_CATEGORIES:
            signals["room_category"] = room_category
        outing_kind = values.get("outing_kind")
        if isinstance(outing_kind, str) and outing_kind in OUTING_KINDS:
            signals["outing_kind"] = outing_kind
    if not signals:
        return None
    updated_at = record.get("updated_at")
    if isinstance(updated_at, str) and updated_at:
        signals["updated_at"] = updated_at
    return signals


def _content_authoring_summary(app, context, at):
    from companion_v2.capabilities.models import CapabilityDesiredState
    from companion_v2.capabilities.repositories import CapabilityRepository
    from companion_v2.content.catalogue import content_database
    from companion_v2.conversation.content.authoring_service import effective_settings
    from companion_v2.conversation.content.library import summarize_role_works

    try:
        settings = effective_settings(app.runtime, context)
    except Exception:
        return None
    if not settings.enabled:
        return None
    role = getattr(getattr(context, "role_binding", None), "role", None)
    scope = getattr(context, "scope", None)
    if role is None or scope is None:
        return None
    try:
        projected = CapabilityRepository(app.runtime).projection(
            extension_id="content", role=role, scope=scope
        )
    except Exception:
        return None
    if not projected.is_success:
        return None
    projection = projected.unwrap()
    if (
        projection.installation.desired_state is not CapabilityDesiredState.ACTIVE
        or projection.role_selection is None
        or not projection.role_selection.enabled
    ):
        return None
    works = {"works_total": 0, "drafting_works": 0, "days_since_last_work": None}
    bot_id = getattr(scope, "bot_id", None)
    if bot_id:
        works = summarize_role_works(
            content_database(app.runtime.data_root),
            installation_id=scope.installation_id,
            bot_id=bot_id,
            role_id=role.subject_id,
            now=at,
        )
    summary = {
        "enabled": True,
        "works_total": works["works_total"],
        "drafting_works": works["drafting_works"],
        "days_since_last_work": works["days_since_last_work"],
    }
    direction = settings.direction_prompt.strip()
    if direction:
        summary["direction_prompt"] = direction[:400]
    return summary


def calendar_inventory(app, context, *, role_global=False, daily_at=None, active_since=None):
    # A one-off can last up to 24 hours. Keep enough lookback for ongoing plans.
    if active_since is None and daily_at is not None:
        active_since = daily_at.astimezone(timezone.utc) - timedelta(days=1)
    if role_global:
        app.calendar.access.check(context, "calendar.read")
        records, partial = app.calendar.records.shared_role_plans(context, limit=100, active_since=active_since)
        items = tuple(item for item in records if not item["sources"])
        inventory = {"items": items, "next_cursor": None, "skipped": 0, "partial": partial}
    else:
        inventory = app.calendar.inventory(context, limit=100, active_since=active_since)
    if daily_at is not None:
        midnight = datetime.combine(daily_at.date(), time.min, daily_at.tzinfo)
        upcoming = []
        for item in inventory["items"]:
            schedule = item["schedule"]
            if schedule["frequency"] == "once":
                start = item["exceptions"].get("0", schedule["anchor"])
                if start is None:
                    continue
                start_dt = datetime.fromisoformat(start)
                if start_dt < midnight and start_dt + timedelta(minutes=item["duration_minutes"]) <= daily_at:
                    continue
            upcoming.append(item)
        recent, partial = app.calendar.records.recent_daily_plans(
            context, start=midnight - timedelta(days=7), end=midnight,
        )
        inventory.update(items=tuple(upcoming), recent_daily_plans=recent, recent_daily_plans_partial=partial)
    return inventory, digest(inventory)


def _prioritize_calendar_items(items, *, local_day_start, local_day_end):
    """Order today's chronological items first, then upcoming items, then older history."""
    day_start_utc = local_day_start.astimezone(timezone.utc)
    day_end_utc = local_day_end.astimezone(timezone.utc)

    def sort_key(item):
        anchor_raw = (item.get("schedule") or {}).get("anchor")
        try:
            anchor = datetime.fromisoformat(anchor_raw).astimezone(timezone.utc)
        except (TypeError, ValueError):
            return (3, 0.0, str(item.get("id") or ""))
        duration = timedelta(minutes=int(item.get("duration_minutes") or 0))
        end_dt = anchor + duration
        ts = anchor.timestamp()
        if anchor < day_end_utc and end_dt > day_start_utc:
            return (0, ts, str(item.get("id") or ""))
        if anchor >= day_end_utc:
            return (1, ts, str(item.get("id") or ""))
        return (2, -ts, str(item.get("id") or ""))

    return tuple(sorted(items, key=sort_key))


def _occupied_role_plan_occurrences(app, context, *, start, end, refresh_ids, role_global):
    """Query non-truncated accepted role_plan intervals overlapping [start, end)."""
    window_end = min(end, start + timedelta(days=31))
    if not start < window_end:
        return (), ()
    page = app.calendar.occurrences(context, start=start, end=window_end, kinds=("role_plan",))
    intervals = []
    summaries = []
    for occ in page.get("items", ()):
        if occ.get("kind") != "role_plan" or occ.get("state") != "accepted":
            continue
        if occ.get("id") in refresh_ids:
            continue
        if role_global and occ.get("sources"):
            continue
        try:
            occ_start = datetime.fromisoformat(occ["start"]).astimezone(timezone.utc)
            occ_end = datetime.fromisoformat(occ["end"]).astimezone(timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue
        if occ_end <= occ_start:
            continue
        intervals.append((occ_start, occ_end))
        summaries.append({
            "id": occ["id"],
            "sequence": occ.get("sequence", 0),
            "title": occ.get("title", ""),
            "start": occ_start,
            "end": occ_end,
        })
    intervals.sort(key=lambda pair: (pair[0], pair[1]))
    summaries.sort(key=lambda row: (row["start"], row["end"], row["id"]))
    return tuple(intervals), tuple(summaries)

def _is_role_owned_sources(sources) -> bool:
    """True only when every source belongs strictly to role-owned modules (zero private chat sources)."""
    return all(
        isinstance(getattr(ref, "owner", None), str) and ref.owner.startswith("role.")
        for ref in (sources or ())
    )


def _role_continuity_summary(app, context, at, zone, *, current_weather=None, recent_daily_plans=(),
                             sleep_schedule=None, sleep_execution=None):
    """Role-perspective sanitized cross-day continuity for role_global planning.

    Strictly reads role-owned entries (zero private chat sources) so no private
    chat text or window-scoped material can ever cross conversations.
    """
    from companion_v2.foundation.refs import RoleOwnerRef
    from companion_v2.role_work.growth.models import GrowthKind, GrowthState

    role = getattr(getattr(context, "role_binding", None), "role", None)
    scope = getattr(context, "scope", None)
    if role is None or scope is None or not getattr(scope, "bot_id", None):
        return None
    owner = RoleOwnerRef(scope.installation_id, scope.bot_id, role.subject_id)
    summary = {}
    yesterday = (at.astimezone(zone).date() - timedelta(days=1)).isoformat()
    residue = {}

    journal_service = getattr(app, "role_journal", None)
    if journal_service is not None:
        try:
            today_iso = at.astimezone(zone).date().isoformat()
            heads = journal_service.recent_days(owner, through_date=today_iso, limit=6)
            afterglows = []
            for head in heads:
                try:
                    entry = journal_service.get(head.key, observed_at=at)
                except Exception:
                    continue
                draft = entry.draft
                # The resulting schedule is shared by all windows of the role.
                if draft.journals or draft.activities or not _is_role_owned_sources(draft.sources):
                    continue
                text = draft.afterglow
                if not text:
                    try:
                        derivative = journal_service.derivatives(head.key, observed_at=at, _validated_entry=entry)
                    except TaskError:
                        derivative = None
                    if derivative is not None:
                        text = derivative.material.continuity or derivative.material.summary
                text = redact_public_text(text or draft.summary)[:120]
                if not text:
                    continue
                afterglows.append({
                    "date": head.key.local_date,
                    "kind": head.key.kind.value,
                    "afterglow": text,
                })
                if head.key.local_date == yesterday:
                    residue.setdefault("lingering_thought", text)
                # Keep a separate bound on the prompt even when many dates are usable.
                if len(afterglows) == 3:
                    break
            if afterglows:
                summary["recent_journal_afterglow"] = afterglows
        except Exception:
            pass

    growth_ledger = getattr(app, "role_growth", None)
    if growth_ledger is not None:
        try:
            active_goals = []
            kinds = (GrowthKind.GOAL, GrowthKind.SKILL) if skills_enabled(app.runtime, context) else (GrowthKind.GOAL,)
            for kind in kinds:
                records = growth_ledger.for_role(owner, kind=kind, state=GrowthState.ACTIVE, limit=12)
                for record in records:
                    if not all(ref.owner.startswith(("role.", "dashboard.growth.")) for ref in record.sources):
                        continue
                    item = {"kind": kind.value, "title": redact_public_text(record.title)[:64]}
                    progress = redact_public_text(record.progress_note)[:96]
                    if progress:
                        item["progress_note"] = progress
                    active_goals.append(item)
                    if len(active_goals) == 6:
                        break
                if len(active_goals) == 6:
                    break
            if active_goals:
                summary["active_role_goals"] = active_goals
        except Exception:
            pass

    if isinstance(sleep_execution, dict) and isinstance(sleep_schedule, dict) and sleep_schedule.get("enabled"):
        debt = sleep_execution.get("debt_minutes")
        if type(debt) is int and debt > 30:
            residue["debt_minutes"] = debt
        if sleep_execution.get("sleep_kind") == "night" and sleep_execution.get("started_at"):
            try:
                raw_start = datetime.fromisoformat(sleep_execution["started_at"])
                if raw_start.tzinfo is None:
                    raise ValueError("sleep execution must include its timezone")
                sleep_zone = ZoneInfo(sleep_schedule["timezone"])
                actual = raw_start.astimezone(sleep_zone)
                nominal = time.fromisoformat(sleep_schedule["sleep_time"])
                scheduled = datetime.combine(actual.date(), nominal, sleep_zone)
                if scheduled > actual:
                    scheduled -= timedelta(days=1)
                late = int((actual - scheduled).total_seconds() // 60)
                if 45 < late <= 600 and timedelta(0) <= at - raw_start <= timedelta(hours=30):
                    residue["late_sleep_minutes"] = late
            except (KeyError, TypeError, ValueError):
                pass
    if residue:
        summary["yesterday_rhythm_residue"] = residue

    if isinstance(current_weather, dict):
        weather_hint = {}
        for key in ("condition", "temperature_c", "apparent_temperature_c", "summary", "local_daylight", "sky_at_local_time"):
            val = current_weather.get(key)
            if val is not None and str(val).strip():
                weather_hint[key] = val if isinstance(val, (int, float)) else str(val).strip()[:80]
        if weather_hint:
            summary["weather_rhythm"] = weather_hint

    if recent_daily_plans:
        threads = []
        seen_titles = set()
        for entry in recent_daily_plans[:8]:
            title = str(entry.get("title") or "").strip()[:64]
            if not title or title in seen_titles:
                continue
            seen_titles.add(title)
            threads.append({"date": entry.get("date"), "title": title})
            if len(threads) >= 3:
                break
        if threads:
            summary["recent_threads"] = threads

    if not summary:
        return None
    summary["basis"] = "role_global_sanitized_continuity"
    return summary


def _elapsed_day_occurrences(inventory_items, at, zone):
    """Expand today's accepted role_plan occurrences ending at or before ``at``."""
    from .calendar import CalendarService

    at_utc = at.astimezone(timezone.utc)
    local_day = at.astimezone(zone).date()
    day_start = datetime.combine(local_day, time.min, zone)
    window_start = min(day_start.astimezone(timezone.utc), at_utc - timedelta(hours=4))
    occurrences = []
    for record in inventory_items or ():
        if not isinstance(record, dict):
            continue
        if record.get("kind") != "role_plan" or record.get("state") != "accepted":
            continue
        try:
            expanded = CalendarService._window_occurrences(record, window_start, at_utc)
        except Exception:
            continue
        for sequence, start_dt, duration in expanded:
            end_dt = start_dt + duration
            if end_dt <= at_utc:
                occurrences.append(CalendarService._occurrence_entry(record, sequence, start_dt, duration))
    return occurrences


def _adjacent_occurrences(inventory_items, occurrence, zone, *, settled_receipts=()):
    """Collect the preceding context and next time boundary on the same local day."""
    from .calendar import CalendarService
    from companion_v2.role_work.state.routine_settlement import classify_routine_kind

    if not occurrence or not occurrence.get("start") or not occurrence.get("end"):
        return None
    try:
        target_start = datetime.fromisoformat(occurrence["start"])
        target_end = datetime.fromisoformat(occurrence["end"])
    except (ValueError, TypeError):
        return None
    if target_start.tzinfo is None or target_end.tzinfo is None:
        return None
    settled_keys = {
        (str(r.get("occurrence_id") or ""), r.get("sequence"))
        for r in (settled_receipts or ())
        if isinstance(r, dict) and r.get("status") == "settled"
    }
    local_day = target_start.astimezone(zone).date()
    day_start = datetime.combine(local_day, time.min, zone)
    day_end = datetime.combine(local_day + timedelta(days=1), time.min, zone)
    target_key = (occurrence.get("id"), occurrence.get("sequence"))
    previous_item, previous_end = None, None
    next_item, next_start = None, None
    for record in inventory_items:
        if record.get("state") == "cancelled":
            continue
        try:
            expanded = CalendarService._window_occurrences(record, day_start, day_end)
        except Exception:
            continue
        details = record.get("details") or {}
        for sequence, start_dt, duration in expanded:
            if (record.get("id"), sequence) == target_key:
                continue
            end_dt = start_dt + duration
            if end_dt <= target_start:
                if previous_end is None or end_dt > previous_end:
                    previous_end = end_dt
                    previous_item = {
                        "title": str(record.get("title") or "")[:96],
                        "start": start_dt.astimezone(zone).isoformat(),
                        "end": end_dt.astimezone(zone).isoformat(),
                        "tail_summary": str(details.get(str(sequence)) or record.get("detail") or "").strip()[:120],
                    }
                    routine_kind = classify_routine_kind(record)
                    if routine_kind is not None:
                        previous_item["activity_kind"] = routine_kind
                    if (str(record.get("id") or ""), sequence) in settled_keys:
                        previous_item["routine_settled"] = True
            elif start_dt >= target_end:
                if next_start is None or start_dt < next_start:
                    next_start = start_dt
                    next_item = {
                        "title": str(record.get("title") or "")[:96],
                        "start": start_dt.astimezone(zone).isoformat(),
                        "end": end_dt.astimezone(zone).isoformat(),
                    }
    if previous_item is None and next_item is None:
        return None
    return {"previous": previous_item, "next": next_item}


def _horizon_candidates(inventory_items, at, zone):
    """Collect active future generated horizon role_plans eligible for same-day theme dedup."""
    candidates = []
    for item in inventory_items:
        if item.get("state") != "accepted" or item.get("kind") != "role_plan":
            continue
        planning_meta = item.get("planning")
        if not isinstance(planning_meta, dict) or planning_meta.get("mode") != "horizon":
            continue
        sched = item.get("schedule") or {}
        if sched.get("frequency") != "once":
            continue
        anchor = item.get("exceptions", {}).get("0", sched.get("anchor"))
        if not isinstance(anchor, str) or not anchor:
            continue
        try:
            start_dt = datetime.fromisoformat(anchor)
        except ValueError:
            continue
        if start_dt.tzinfo is None or start_dt < at:
            continue
        candidates.append({
            "id": item["id"],
            "revision": item["revision"],
            "title": item["title"],
            "local_date": start_dt.astimezone(zone).date().isoformat(),
            "start": anchor,
        })
    return tuple(candidates)

def _daily_replacements(app, context, start, end, *, at, effective_tz=None):
    # Pending generated daily role_plans belong to the role schedule and may be
    # superseded via action="cancel" even if legacy sources were revoked.
    replacements = [
        {"id": record["id"], "revision": record["revision"],
         "start": record["schedule"]["anchor"]}
        for record in app.calendar.records.pending_daily_plans(context, start=start, end=end)
    ]
    seen = {item["id"] for item in replacements}
    if isinstance(effective_tz, str) and effective_tz.strip():
        finder = getattr(app.calendar.records, "in_progress_foreign_timezone_daily_plans", None)
        if callable(finder):
            for record in finder(context, at=at, effective_tz=effective_tz):
                if record["id"] in seen:
                    continue
                seen.add(record["id"])
                replacements.append({
                    "id": record["id"],
                    "revision": record["revision"],
                    "start": record["schedule"]["anchor"],
                    "foreign_timezone": True,
                })
    return replacements


def capture(planner, context, instruction, mode, slot, occurrence=None, *, weather=None, weather_location=None,
            manual=False, refresh=False, role_global=False):
    app, at = planner.app, planner.tasks.now()
    app.calendar.access.check(context, "calendar.write", at=at)
    settings = planning_values(app.role_state.settings(context)[0])
    if not settings["calendar_enabled"]:
        raise TaskError("calendar_disabled", "enable the role-wide calendar switch in schedule and planning settings")
    if not manual and not settings["planning_enabled"]:
        raise TaskError("planning_disabled", "enable automatic planning in schedule and planning settings")
    if mode != "intervention" and settings["schedule_simulation_mode"] != SCHEDULE_MODE_ORCHESTRATED:
        raise TaskError("planning_mode_inactive", "automatic planning is inactive in continuous schedule mode")
    from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
    effective_tz, tz_policy = effective_planning_timezone(
        app.runtime, resolve_planning_timezone(settings), context=context, return_policy=True,
    )
    tz_mode = tz_policy.effective_mode if tz_policy is not None else None
    user_tz = tz_policy.user_timezone if tz_policy is not None else None
    settings = {**settings, "planning_timezone": effective_tz}
    zone = ZoneInfo(effective_tz)
    daily_at = at.astimezone(zone) if mode == "daily" else None
    local_day_start = datetime.combine(at.astimezone(zone).date(), time.min, zone)
    local_day_end = datetime.combine(at.astimezone(zone).date() + timedelta(days=1), time.min, zone)
    window_days = min(31, settings["planning_horizon_days"]) if mode == "intervention" else settings["planning_horizon_days"]
    end = (local_day_end
           if mode == "daily" else at + timedelta(days=window_days))
    from companion_v2.conversation.perception_settings import read_perception_values
    perception = read_perception_values(app, context, at, role_only=role_global)
    solar_term_port = getattr(getattr(app, "messages", None), "solar_term_port", None)
    annual_calendars = configured_annual_calendars(settings["planning_annual_calendars"])
    calendar_context = planning_calendar_context(
        at, end, zone,
        annual_calendars,
        holiday_enabled=perception["holiday_enabled"],
        holiday_country=perception["holiday_country"],
        automatic_solar_terms_enabled=perception["automatic_solar_terms_enabled"],
        solar_term_port=solar_term_port,
    )
    active_since = (local_day_start - timedelta(days=1)) if mode in ("daily", "horizon", "intervention") else None
    inventory, calendar_snapshot = calendar_inventory(
        app, context, role_global=role_global, daily_at=daily_at, active_since=active_since,
    )
    replace_daily = mode == "daily" and (role_global or (manual and refresh))
    refresh_plans = (
        _daily_replacements(app, context, at, end, at=at, effective_tz=effective_tz)
        if replace_daily else []
    )
    refresh_ids = {item["id"] for item in refresh_plans}
    occupied_intervals, occupied_summaries = _occupied_role_plan_occurrences(
        app, context, start=local_day_start, end=end, refresh_ids=refresh_ids, role_global=role_global,
    )
    at_utc = at.astimezone(timezone.utc)
    in_progress_end = max(
        (occ_end for occ_start, occ_end in occupied_intervals if occ_start < at_utc < occ_end),
        default=at_utc,
    )
    day_start_utc = local_day_start.astimezone(timezone.utc)
    day_end_utc = local_day_end.astimezone(timezone.utc)
    today_scheduled = [
        {
            "title": str(row["title"] or "")[:80],
            "start": row["start"].astimezone(zone).isoformat(),
            "end": row["end"].astimezone(zone).isoformat(),
            "status": (
                "in_progress" if row["start"] <= at_utc < row["end"]
                else "elapsed" if row["end"] <= at_utc
                else "upcoming"
            ),
        }
        for row in occupied_summaries
        if row["start"] < day_end_utc and row["end"] > day_start_utc
    ][:24]
    free_from_iso = in_progress_end.astimezone(zone).isoformat()
    today_scheduled_budget = (
        len(json.dumps({"today_already_scheduled": today_scheduled, "free_from": free_from_iso}, ensure_ascii=False))
        if (today_scheduled or in_progress_end > at_utc) else 0
    )
    sources, reference_hints, seen_hints = [], [], set()
    calendar, goals, memories, inputs = [], [], [], []
    intervention_dialogue = (_intervention_dialogue(app, context, at)
                             if mode == "intervention" else ())
    intervention_dialogue_fingerprint = _dialogue_fingerprint(intervention_dialogue)
    goal_refs, calendar_refs, memory_refs, growth_refs, experience_refs = {}, {}, [], [], []
    coverage = {"calendar_partial": bool(inventory.get("partial", False)
                                           or inventory["next_cursor"] or inventory["skipped"])}
    used_chars = (len(settings["planning_prompt"]) + 2048
                  + len(json.dumps(calendar_context, ensure_ascii=False))
                  + today_scheduled_budget)
    current_weather = None
    if settings["planning_weather_enabled"]:
        location = configured_weather_location(settings["planning_weather_location"])
        if location == weather_location and weather is not None:
            from companion_v2.role_work.worldview import read_worldview_instruction
            weather_worldview = read_worldview_instruction(app.runtime, context, scene="weather")
            current_weather = planning_weather_material(
                weather,
                location,
                at,
                max_age=configured_weather_max_age(settings),
                worldview_note=weather_worldview or None,
                effective_tz=effective_tz,
                timezone_mode=tz_mode,
            )
        if current_weather is None:
            coverage["weather_unavailable"] = True
        elif used_chars + len(json.dumps(current_weather, ensure_ascii=False)) <= MATERIAL_CHARS:
            used_chars += len(json.dumps(current_weather, ensure_ascii=False))
        else:
            current_weather = None
            coverage["material_limited"] = True

    def record_reference_hints(references, *, hint_kind):
        if not references:
            return True
        refs = tuple(source_ref(ref) if type(ref) is dict else ref for ref in references)
        if any(ref.scope != context.scope for ref in refs):
            coverage["evidence_limited"] = True
            return False
        app.calendar.access.evidence(context, refs, at=at)
        for ref in refs:
            key = (hint_kind, ref.source_id, stamp(ref.issued_at))
            if key in seen_hints:
                continue
            if len(reference_hints) >= 16:
                coverage["evidence_limited"] = True
                break
            seen_hints.add(key)
            reference_hints.append({
                "kind": hint_kind,
                "source_id": ref.source_id,
                "issued_at": stamp(ref.issued_at),
            })
        return True

    def offer(bucket, value, references, *, hint_kind="reference"):
        nonlocal used_chars
        size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size > MATERIAL_CHARS:
            coverage["material_limited"] = True
            return False
        if references and not record_reference_hints(references, hint_kind=hint_kind):
            return False
        bucket.append(value)
        used_chars += size
        return True

    if occurrence is not None:
        original = app.calendar.read(context, occurrence["id"])
        if original["revision"] != occurrence["revision"] or original["kind"] != "role_plan" or original["state"] != "accepted":
            raise TaskError("planning_target_changed", "the selected role plan changed")
        record_reference_hints(original["sources"], hint_kind="occurrence")

    # Ordinary planning keeps its small report window. Intervention planning uses
    # the complete validated user/assistant dialogue below, so it never falls back
    # to a keyword or user-only prefilter.
    if mode != "intervention":
        rows = (() if role_global else app.runtime.read_all("""SELECT i.event_json FROM conversation_inputs i
            JOIN conversation_batches b USING(batch_id) JOIN conversation_flows f USING(batch_id)
            WHERE b.origin_key = ? AND i.withdrawn = 0 AND f.state = 'complete'
            ORDER BY f.sequence DESC, i.position DESC LIMIT 2""", (context.key,)))
        for row in reversed(rows):
            event = event_from_document(json.loads(row["event_json"]), context)
            try:
                record = app.messages._read_source(event.source, context, event.capability, at)
                offer(inputs, record.payload[:2048], (event.source,), hint_kind="conversation_input")
                if len(record.payload) > 2048:
                    coverage["inputs_partial"] = True
            except TaskError:
                coverage["inputs_unavailable"] = True

        from companion_v2.conversation.native_history import body, reference, rows as native_rows
        current_native_rows = (() if role_global else
            native_rows(app.runtime, context, end=at.isoformat(timespec="microseconds"), kind="input", limit=2))
        for row in reversed(current_native_rows):
            try:
                item = body(app.messages, reference(row), context, at)
                original = source_ref(json.loads(row["source_json"]))
                offer(inputs, item["text"][:2048], (original,), hint_kind="native_input")
                if len(item["text"]) > 2048:
                    coverage["inputs_partial"] = True
            except TaskError:
                coverage["inputs_unavailable"] = True
    else:
        dialogue_material = []
        for item in intervention_dialogue:
            if not offer(dialogue_material, item, ()):
                coverage["intervention_dialogue_partial"] = True
                break

    calendar_items = _prioritize_calendar_items(
        inventory["items"], local_day_start=local_day_start, local_day_end=local_day_end,
    )
    if mode == "intervention":
        calendar_items = tuple(item for item in calendar_items
                               if item["kind"] == "role_plan" and item["state"] == "accepted")
    for item in calendar_items:
        if item["state"] == "cancelled" or item["id"] in refresh_ids:
            continue
        projected = {name: item[name] for name in ("id", "revision", "kind", "state", "title", "schedule", "duration_minutes")}
        projected["detail"] = item["detail"][:512]
        projected["exceptions"] = item["exceptions"]
        if len(item["detail"]) > 512 or item.get("details"):
            coverage["calendar_details_partial"] = True
        if offer(calendar, projected, item["sources"], hint_kind="calendar"):
            calendar_refs[item["id"]] = {"id": item["id"], "revision": item["revision"]}
    try:
        reader = app.role_growth_context.reader
        candidates = () if role_global else reader.candidates(context, at)
        coverage["goals_partial"] = (False if role_global else
                                      candidates.truncated or bool(candidates.skipped))
        use_skills = False if role_global else skills_enabled(app.runtime, context)
        for candidate in (() if role_global else candidates.items[:8]):
            record = reader.ledger.record(candidate.reference["growth_id"], owner=reader.owner(context))
            if record.kind.value == "skill" and not use_skills:
                continue
            value = json.loads(candidate.payload)
            for key in ("description", "progress_note"):
                if len(value[key]) > 512:
                    coverage["goals_partial"] = True
                value[key] = value[key][:512]
            if offer(goals, {**value, **candidate.reference}, record.sources, hint_kind="growth"):
                growth_refs.append(candidate.reference)
                if value["kind"] == "goal" and value["state"] == "active":
                    goal_refs[record.growth_id] = candidate.reference
        if not role_global:
            coverage["goals_partial"] |= len(candidates.items) > 8
    except TaskError:
        coverage["goals_unavailable"] = True
    if growth_refs:
        _, strength = skill_settings(app.runtime, context)
        if strength:
            instruction = instruction + "\n" + INFLUENCE_NOTES[strength]
    snapshot = ({"references": [], "experience_references": []} if role_global else
        app.memory.context.capture(context, "planning-" + digest([context.key, slot]), tuple(sources),
                                   at + timedelta(minutes=3)))
    coverage["memory_partial"] = (False if role_global else
        snapshot.get("state") != "ready" or any(snapshot.get(k) for k in
            ("recall_pending", "core_omitted", "recall_unavailable")) or len(snapshot["references"]) > 4)
    for reference in snapshot["references"][:4]:
        try:
            item = require(app.memory.writer.read(context, AtomRef(**reference)))
            if offer(memories, visible_fact(item), (item["source"],), hint_kind="memory"):
                memory_refs.append(reference)
        except TaskError:
            coverage["memory_partial"] = True
    for reference in snapshot.get("experience_references", ())[:1]:
        try:
            item = require(app.memory.experiences.read(context, reference["view_id"], expected_revision=reference["revision"]))
            projected = {"basis": "recorded_experience", "view_id": reference["view_id"],
                "statements": [{"text": s["text"], "kind": s.get("kind")} for s in item["statements"]]}
            if offer(memories, projected, (item["source"],), hint_kind="experience"):
                experience_refs.append(reference)
        except TaskError:
            coverage["memory_partial"] = True
    existing = [(item["title"], item["schedule"]["anchor"], item["duration_minutes"])
                for item in inventory["items"] if item["state"] != "cancelled" and item["id"] not in refresh_ids]
    material = {"mode": mode, "now": at.astimezone(zone).isoformat(), "end": end.astimezone(zone).isoformat(),
        "timezone": effective_tz, "max_items": settings["planning_max_items"],
        **({"timezone_mode": tz_mode} if tz_mode else {}),
        **({"user_timezone": user_tz} if user_tz else {}),
        "planning_density": settings.get("planning_density", PLANNING_DENSITY_BALANCED),
        "planning_preferences": settings["planning_prompt"], "calendar_context": calendar_context,
        "planning_scope": "role" if role_global else "conversation",
        "current_reports": inputs,
        "intervention_dialogue": tuple(dialogue_material) if mode == "intervention" else (),
        "calendar": calendar, "confirmed_goals_and_skills": goals, "memories": memories,
        "coverage": coverage, "occurrence_to_refine": ({key: occurrence[key] for key in
            ("id", "revision", "sequence", "kind", "state", "title", "start", "end")} if occurrence else None)}
    if mode == "refine" and occurrence is not None:
        pass
    if current_weather is not None:
        material["current_weather"] = current_weather
    if today_scheduled or in_progress_end > at_utc:
        material["today_already_scheduled"] = today_scheduled
        material["free_from"] = free_from_iso
    sleep_schedule = _sleep_schedule_summary(app, context)
    sleep_execution = _sleep_execution_summary(app, context, at)
    from companion_v2.role_work.state.continuity import read_active_life_lease
    from companion_v2.role_work.state.routine_settlement import (
        build_settled_routine_receipts,
        reconcile_monotonic_planning_state,
    )
    try:
        raw_activities = app.role_state.activity_context(context)
    except Exception:
        raw_activities = None
    settled_routines = build_settled_routine_receipts(
        _elapsed_day_occurrences(inventory["items"], at, zone),
        at=at,
        timezone_name=effective_tz,
        sleep_execution=sleep_execution,
        activities=raw_activities,
        active_life_lease=read_active_life_lease(app.runtime, context, now=at),
    )
    if mode == "refine" and occurrence is not None:
        adjacent = _adjacent_occurrences(
            inventory["items"], occurrence, zone, settled_receipts=settled_routines,
        )
        if adjacent is not None:
            size = len(json.dumps(adjacent, ensure_ascii=False, separators=(",", ":")))
            if used_chars + size <= MATERIAL_CHARS:
                material["adjacent_occurrences"] = adjacent
                used_chars += size
    if settled_routines and mode in ("refine", "daily"):
        size = len(json.dumps(settled_routines, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["settled_routine_receipts"] = settled_routines
            used_chars += size
    active_sleep_window = None
    if sleep_execution is not None:
        if (sleep_execution.get("state") == "sleeping"
                and sleep_execution.get("started_at")
                and sleep_execution.get("planned_wake_at")):
            try:
                s_start = datetime.fromisoformat(sleep_execution["started_at"])
                s_end = datetime.fromisoformat(sleep_execution["planned_wake_at"])
                if s_start.tzinfo is not None and s_end.tzinfo is not None and s_start < s_end:
                    active_sleep_window = (s_start, s_end)
            except (ValueError, TypeError):
                active_sleep_window = None
    scheduled_sleep_windows = (
        _scheduled_sleep_windows(sleep_schedule, sleep_execution, active_sleep_window, at, end, zone)
        if mode in ("daily", "intervention") else ()
    )
    projected_sleep_windows = (
        _projected_sleep_windows(
            app,
            context,
            at=at,
            end=end,
            active_sleep_window=active_sleep_window,
            sleep_execution=sleep_execution,
        )
        if mode == "daily" else ()
    )
    if sleep_schedule is not None:
        sleep_schedule_doc = dict(sleep_schedule)
        if scheduled_sleep_windows:
            sleep_schedule_doc["next_sleep_start"] = scheduled_sleep_windows[0][0].astimezone(zone).isoformat()
            sleep_schedule_doc["next_sleep_end"] = scheduled_sleep_windows[0][1].astimezone(zone).isoformat()
        if projected_sleep_windows:
            sleep_schedule_doc["projected_sleep_windows"] = [
                {
                    "start": max(p_start, at_utc).astimezone(zone).isoformat(),
                    "end": min(p_end, end.astimezone(timezone.utc)).astimezone(zone).isoformat(),
                }
                for p_start, p_end in projected_sleep_windows
            ]
        size = len(json.dumps(sleep_schedule_doc, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["sleep_schedule"] = sleep_schedule_doc
            used_chars += size
    if sleep_execution is not None:
        size = len(json.dumps(sleep_execution, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["sleep_execution"] = sleep_execution
            used_chars += size
    role_state = _role_state_summary(app, context, at, role_global=role_global)
    state_signals = _structural_state_signals(app, context) if (mode == "refine" and role_global) else None
    if settled_routines and mode in ("refine", "daily"):
        role_state, state_signals = reconcile_monotonic_planning_state(
            role_state, state_signals, settled_routines, at=at,
        )
    if role_state is not None:
        size = len(json.dumps(role_state, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["role_state"] = role_state
            used_chars += size
    if mode == "refine" and role_global and state_signals is not None:
        size = len(json.dumps(state_signals, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["state_signals"] = state_signals
            used_chars += size
    recent_life = None if role_global else _recent_life_summary(app, context, at)
    if recent_life is not None:
        size = len(json.dumps(recent_life, ensure_ascii=False, separators=(",", ":")))
        if used_chars + size <= MATERIAL_CHARS:
            material["recent_life"] = recent_life
            used_chars += size
    if mode in ("daily", "horizon"):
        content_authoring = _content_authoring_summary(app, context, at)
        if content_authoring is not None:
            size = len(json.dumps(content_authoring, ensure_ascii=False, separators=(",", ":")))
            if used_chars + size <= MATERIAL_CHARS:
                material["content_authoring"] = content_authoring
                used_chars += size
    fixed_weekly_items, fixed_weekly_windows = [], []
    if daily_at is not None:
        weekly_schedule = configured_weekly_schedule(settings.get("planning_weekly_schedule", ""))
        if weekly_schedule is not None:
            resolved_day = weekly_schedule.resolve_day(
                daily_at.date(),
                annual_calendars=annual_calendars,
                holiday_enabled=perception["holiday_enabled"],
                holiday_country=perception["holiday_country"],
            )
            human_touched = human_touched_weekly_slot_keys(
                app, context, local_day=daily_at.date(), zone=zone, effective_tz=effective_tz,
            )
            fixed_summary_items = []
            for item in resolved_day.items:
                start_dt, end_dt, event = weekly_item_event(item, daily_at.date(), zone, effective_tz)
                if end_dt <= at or start_dt >= end:
                    continue
                fixed_weekly_windows.append((start_dt, end_dt))
                slot_key = weekly_slot_key(effective_tz, daily_at.date(), item.start, item.minutes, item.title)
                signature = (event["title"], event["schedule"]["anchor"], event["duration_minutes"])
                if end_dt <= end and signature not in existing and slot_key not in human_touched:
                    fixed_weekly_items.append((event, {
                        "mode": mode,
                        "slot": slot,
                        "source": "weekly_schedule",
                        "fixed": True,
                        "local_date": daily_at.date().isoformat(),
                        "weekly_slot_key": slot_key,
                        "interruptibility": item.interruptibility,
                    }))
                fixed_summary_items.append({
                    "title": item.title,
                    "start": start_dt.isoformat(),
                    "end": end_dt.isoformat(),
                    "minutes": item.minutes,
                    "interruptibility": item.interruptibility,
                    **({"location": item.location} if item.location else {}),
                })
            fixed_material = {
                "basis": "operator_configured_weekly_schedule",
                "local_date": resolved_day.local_date.isoformat(),
                "weekday": resolved_day.weekday,
                "status": resolved_day.status,
                "items": fixed_summary_items,
            }
            if resolved_day.week_number is not None:
                fixed_material["week_number"] = resolved_day.week_number
            if resolved_day.holiday_label is not None:
                fixed_material["holiday_label"] = resolved_day.holiday_label
            if resolved_day.override_reason is not None:
                fixed_material["override_reason"] = resolved_day.override_reason
            material["fixed_weekly_schedule"] = fixed_material
            used_chars += len(json.dumps(fixed_material, ensure_ascii=False, separators=(",", ":")))

        recent_daily_plans = []
        coverage["recent_daily_plans_partial"] = inventory["recent_daily_plans_partial"]
        for start, record in inventory["recent_daily_plans"]:
            detail = record.get("details", {}).get("0", record["detail"])
            local_start = datetime.fromisoformat(start).astimezone(zone)
            projected = {"date": local_start.date().isoformat(), "start_time": local_start.strftime("%H:%M"),
                         "title": record["title"][:96], "detail": detail[:120]}
            if not offer(recent_daily_plans, projected, ()):
                coverage["recent_daily_plans_partial"] = True
                break
        material["recent_daily_plans"] = recent_daily_plans
        scheduled_phone = getattr(getattr(app, "phone_actions", None), "scheduled", None)
        phone_use = scheduled_phone.planning_material(context, at) if scheduled_phone is not None else None
        if phone_use is not None:
            size = len(json.dumps(phone_use, ensure_ascii=False, separators=(",", ":")))
            if used_chars + size <= MATERIAL_CHARS:
                material["phone_use"] = phone_use
                used_chars += size
    if role_global and mode in ("daily", "horizon"):
        role_continuity = _role_continuity_summary(
            app,
            context,
            at,
            zone,
            current_weather=current_weather,
            recent_daily_plans=material.get("recent_daily_plans", ()),
            sleep_schedule=sleep_schedule,
            sleep_execution=sleep_execution,
        )
        if role_continuity is not None:
            size = len(json.dumps(role_continuity, ensure_ascii=False, separators=(",", ":")))
            if used_chars + size <= MATERIAL_CHARS:
                material["role_continuity"] = role_continuity
                used_chars += size
    horizon_candidates = _horizon_candidates(inventory["items"], at, zone) if mode == "horizon" else ()
    allow_share_seed = role_global and not manual and mode in ("daily", "horizon") and not reference_hints
    if allow_share_seed:
        # Older role plans can carry conversation-derived text even when their
        # sources list is empty. Keep using them for scheduling, but do not
        # turn them into a new shared suggestion.
        prompt_plan_ids = {item["id"] for item in calendar}
        prompt_plan_ids.update(item["id"] for item in occupied_summaries)
        prompt_plans = [item for item in inventory["items"] if item["id"] in prompt_plan_ids]
        prompt_plans.extend(record for _, record in inventory.get("recent_daily_plans", ()))
        allow_share_seed = not any(
            planning.get("reference_hints") or planning.get("mode") == "intervention"
            for item in prompt_plans if isinstance(planning := item.get("planning"), dict)
        )
    return {"context": context, "instruction": instruction, "mode": mode, "slot": slot, "at": at, "end": end,
        "settings": settings, "sources": (), "reference_hints": tuple(reference_hints),
        "goal_refs": goal_refs, "calendar_refs": calendar_refs, "memory_refs": memory_refs, "growth_refs": growth_refs,
         "experience_refs": experience_refs, "existing": existing, "refresh_plans": refresh_plans,
         "replace_daily": replace_daily, "horizon_candidates": horizon_candidates,
         "fixed_weekly_items": tuple(fixed_weekly_items),
         "fixed_weekly_windows": tuple(fixed_weekly_windows),
         "active_sleep_window": active_sleep_window,
         "scheduled_sleep_windows": scheduled_sleep_windows,
         "projected_sleep_windows": projected_sleep_windows,
         "occupied_intervals": occupied_intervals, "occupied_occurrences": occupied_summaries,
         "free_from": in_progress_end,
         "calendar_active_since": active_since,
        "occurrence": occurrence, "role_global": role_global, "material": material,
        "allow_share_seed": allow_share_seed,
        "intervention_dialogue": intervention_dialogue,
        "intervention_dialogue_fingerprint": intervention_dialogue_fingerprint,
        "calendar_snapshot": calendar_snapshot}


def validate(planner, job, at, *, committed=False):
    app, context = planner.app, job["context"]
    app.calendar.access.check(context, "calendar.write", at=at)
    if job.get("intervention"):
        planner._check_intervention(context, at)
    current_settings = planning_values(app.role_state.settings(context)[0])
    from companion_v2.role_work.life.timezone_policy import effective_planning_timezone
    current_settings = {
        **current_settings,
        "planning_timezone": effective_planning_timezone(
            app.runtime, current_settings["planning_timezone"], context=context,
        ),
    }
    if current_settings != job["settings"]:
        raise TaskError("planning_settings_changed", "planning preferences changed")
    binding = app.state_maintenance.bindings.get(context.key)
    if binding is None or not binding[0].same_window(context) or binding[1] != job["instruction"]:
        raise TaskError("planning_role_changed", "the original role is no longer bound")
    app.calendar.access.evidence(context, job["sources"], at=at)
    if committed:
        return
    if (job.get("intervention") and app.state_maintenance._input_epochs.get(context.key, 0)
            != job["input_epoch"]):
        raise TaskError("planning_inputs_changed", "new conversation input superseded this schedule intervention")
    if job.get("intervention"):
        dialogue = _intervention_dialogue(app, context, job["at"], validate_at=at)
        if _dialogue_fingerprint(dialogue) != job.get("intervention_dialogue_fingerprint"):
            raise TaskError("planning_inputs_changed", "the intervention dialogue changed")
    from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
    effective_tz = resolve_role_timezone_policy(
        app.runtime, context, planning_timezone=resolve_planning_timezone(job["settings"]),
    ).effective_role_timezone
    daily_at = job["at"].astimezone(ZoneInfo(effective_tz)) if job["mode"] == "daily" else None
    _, current_calendar_snapshot = calendar_inventory(
        app, context, role_global=job.get("role_global", False),
        daily_at=daily_at, active_since=job.get("calendar_active_since"),
    )
    if current_calendar_snapshot != job["calendar_snapshot"]:
        raise TaskError("planning_calendar_changed", "calendar changed while planning")
    if job.get("replace_daily") and _daily_replacements(
            app, context, job["at"], job["end"], at=at, effective_tz=effective_tz) != job["refresh_plans"]:
        raise TaskError("planning_calendar_changed", "daily plans changed while planning")
    if job["growth_refs"]:
        app.role_growth_context.reader.read(tuple(job["growth_refs"]), context, at)
    for reference in job["memory_refs"]:
        require(app.memory.writer.read(context, AtomRef(**reference)))
    for reference in job["experience_refs"]:
        require(app.memory.experiences.read(context, reference["view_id"], expected_revision=reference["revision"]))
    if at >= job["end"] or job["occurrence"] is not None and at >= datetime.fromisoformat(job["occurrence"]["end"]):
        raise TaskError("planning_window_expired", "the original planning window ended")
