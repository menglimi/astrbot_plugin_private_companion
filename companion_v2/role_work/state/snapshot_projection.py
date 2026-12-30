"""Neutral, read-only life snapshot projections and event payload builders.

All helpers in this module strictly consume local runtime storage and in-memory
caches already owned by ``companion_v2``. They perform zero external network
requests, carry zero reverse dependencies on host adapters, and expose only
generic companion life semantics reusable by any optional CEP v1 extension.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone, tzinfo
import json
import math
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.sources.dependencies import active_validation_batch, validation_batch
from companion_v2.sources.privacy import redact_text
from companion_v2.storage.read_cache import cached_read, mutate_table
from .ownership import RoleStateRecords, role_owner


_DEFAULT_TIMEZONE = "Asia/Shanghai"
_FALLBACK_UTC8 = timezone(timedelta(hours=8))
_MAX_CALENDAR_ITEMS = 64
_SAFE_CALENDAR_KINDS = frozenset({"role_plan", "commitment"})
_LAST_DREAM_CACHE_BUCKET_SECONDS = 30
_LAST_DREAM_READ_TABLES = frozenset({
    "role_journals",
    "role_journal_derivatives",
    mutate_table("sources"),
    "source_dependencies",
    "role_activities",
    "identity_policy_metadata",
    "identity_bindings",
    "identity_grants",
    "role_bindings",
    "object_policy_metadata",
    "subject_access_tiers",
    "access_objects",
    "object_access_shares",
})


def _clean_text(value: Any, *, limit: int = 256) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = redact_text(strip_internal_expression_protocol(value))
    normalized = " ".join(cleaned.replace("\x00", " ").split())[:limit].strip()
    return normalized or None


def _clean_str(value: Any, *, limit: int = 256) -> str:
    return _clean_text(value, limit=limit) or ""


def _parse_iso_utc(raw: Any, fallback_tz: Any = None) -> datetime | None:
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip())
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=fallback_tz or timezone.utc)
    try:
        return normalize_utc(dt, field="snapshot timestamp")
    except Exception:
        return dt.astimezone(timezone.utc)


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _canonical_role_id(context: Any) -> str:
    return str(
        getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or ""
    ).strip()


def _observed_now(application: Any, now: Any = None) -> datetime:
    if isinstance(now, datetime):
        return _parse_iso_utc(now) or datetime.now(timezone.utc)
    if application is not None:
        tasks = getattr(application, "tasks", None)
        tasks_now = getattr(tasks, "now", None)
        if callable(tasks_now):
            try:
                value = tasks_now()
                if isinstance(value, datetime):
                    return _parse_iso_utc(value) or datetime.now(timezone.utc)
            except Exception:
                pass
        app_now = getattr(application, "now", None)
        if callable(app_now):
            try:
                value = app_now()
                if isinstance(value, datetime):
                    return _parse_iso_utc(value) or datetime.now(timezone.utc)
            except Exception:
                pass
    return datetime.now(timezone.utc)


def _safe_zone(name: Any) -> tzinfo:
    if isinstance(name, str) and name.strip():
        try:
            return ZoneInfo(name.strip())
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            pass
    try:
        return ZoneInfo(_DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return _FALLBACK_UTC8


def resolve_snapshot_timezone(application: Any, runtime: Any, context: Any) -> tzinfo:
    """Resolve the effective local timezone for today's schedule and outfit views."""
    if runtime is not None and context is not None:
        try:
            from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy

            policy = resolve_role_timezone_policy(runtime, context)
            tz_name = getattr(policy, "effective_role_timezone", None)
            if isinstance(tz_name, str) and tz_name.strip():
                return _safe_zone(tz_name)
        except Exception:
            pass
    role_state = getattr(application, "role_state", None) if application is not None else None
    if role_state is not None and context is not None and callable(getattr(role_state, "settings", None)):
        try:
            settings, _ = role_state.settings(context)
            if isinstance(settings, Mapping):
                from companion_v2.agenda.planning_config import resolve_planning_timezone

                return _safe_zone(resolve_planning_timezone(settings))
        except Exception:
            pass
    return _safe_zone(_DEFAULT_TIMEZONE)


def project_mood(
    raw_mood: Any,
    *,
    mood_dynamics: Any = None,
    updated_at: Any = None,
) -> dict[str, Any] | None:
    """Project raw structured or string mood into a compact, secret-free dict."""
    if raw_mood is None:
        return None
    stamp_text = str(updated_at or "").strip() or None
    if isinstance(raw_mood, str):
        summary = _clean_text(raw_mood, limit=256)
        if not summary:
            return None
        return {
            "mood": "calm",
            "mood_label": "平静",
            "mood_summary": summary,
            "mood_axes": None,
            "baseline": None,
            "intensity": None,
            "updated_at": stamp_text,
        }
    if not isinstance(raw_mood, Mapping):
        return None
    dynamics = mood_dynamics if isinstance(mood_dynamics, Mapping) else {}
    effective = dynamics.get("effective") if isinstance(dynamics.get("effective"), Mapping) else {}

    def _axis(key: str, default: int = 1) -> int:
        raw = effective.get(key, raw_mood.get(key, default))
        try:
            return max(1, min(10, int(round(float(raw)))))
        except (TypeError, ValueError):
            return default

    baseline = _axis("baseline", 6)
    joy = _axis("joy", baseline)
    anger = _axis("anger", 1)
    sorrow = _axis("sorrow", 1)
    fear = _axis("fear", 1)
    summary = _clean_str(
        raw_mood.get("description") or raw_mood.get("summary") or raw_mood.get("label") or "",
        limit=256,
    )
    intensity_raw = raw_mood.get("intensity")
    intensity = intensity_raw if intensity_raw in ("mild", "moderate", "strong") else None

    if anger >= 6 and anger >= max(sorrow, fear):
        mood_key, mood_label, dominant_axis = ("annoyed", "烦躁", "anger")
    elif sorrow >= 6 and sorrow >= fear:
        mood_key, mood_label, dominant_axis = ("sad", "低落", "sadness")
    elif fear >= 6:
        mood_key, mood_label, dominant_axis = ("anxious", "不安", "fear")
    elif joy >= max(7, baseline + 1):
        mood_key, mood_label, dominant_axis = ("happy", "开心", "joy")
    elif joy >= 5:
        mood_key, mood_label, dominant_axis = ("warm", "舒心", "joy")
    else:
        mood_key, mood_label, dominant_axis = ("calm", "平静", "joy")

    return {
        "mood": mood_key,
        "mood_label": mood_label,
        "mood_summary": summary,
        "mood_axes": {
            "joy": joy,
            "anger": anger,
            "sadness": sorrow,
            "sorrow": sorrow,
            "fear": fear,
        },
        "dominant_axis": dominant_axis,
        "baseline": baseline,
        "intensity": intensity,
        "updated_at": stamp_text,
    }


def project_role_state(
    state_doc: Any,
    *,
    fallback_revision: int | None = None,
    fallback_updated_at: Any = None,
) -> dict[str, Any] | None:
    """Project a role_state document or raw values dict into the neutral CEP v1 schema."""
    if not isinstance(state_doc, Mapping):
        return None
    if state_doc.get("state") == "disabled":
        return None
    raw_values = state_doc.get("values") if isinstance(state_doc.get("values"), Mapping) else state_doc
    if not isinstance(raw_values, Mapping):
        return None

    revision = state_doc.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        revision = fallback_revision if isinstance(fallback_revision, int) and not isinstance(fallback_revision, bool) else 0
    updated_at_raw = state_doc.get("updated_at") or fallback_updated_at
    updated_at = str(updated_at_raw).strip() if isinstance(updated_at_raw, str) and updated_at_raw.strip() else None

    location = _clean_text(raw_values.get("location"), limit=256)
    busy = _clean_text(raw_values.get("busy"), limit=256)
    health = _clean_text(raw_values.get("health"), limit=256)
    hunger = _clean_text(raw_values.get("hunger"), limit=256)
    room_category = _clean_text(raw_values.get("room_category"), limit=64)
    outing_kind = _clean_text(raw_values.get("outing_kind"), limit=64)

    raw_energy = raw_values.get("energy")
    if isinstance(raw_energy, bool) or not isinstance(raw_energy, (int, float)):
        energy = None
    else:
        energy = max(0, min(100, int(round(float(raw_energy)))))

    mood_doc = project_mood(
        raw_values.get("mood"),
        mood_dynamics=state_doc.get("mood_dynamics"),
        updated_at=updated_at,
    )
    mood_summary = None
    if isinstance(mood_doc, Mapping):
        mood_summary = _clean_text(mood_doc.get("mood_summary"), limit=256)

    has_any_value = any(
        val is not None
        for val in (location, busy, energy, health, hunger, mood_summary, room_category, outing_kind)
    )
    if revision <= 0 and not has_any_value:
        return None

    return {
        "revision": revision,
        "updated_at": updated_at,
        "location": location,
        "room_category": room_category,
        "outing_kind": outing_kind,
        "busy": busy,
        "energy": energy,
        "health": health,
        "hunger": hunger,
        "mood_summary": mood_summary,
    }


def read_role_state_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Read the role's current state and mood projection strictly scoped to ``context``."""
    if context is None:
        return None, None
    state_doc = None
    role_state_svc = getattr(application, "role_state", None) if application is not None else None
    if role_state_svc is not None and callable(getattr(role_state_svc, "read", None)):
        try:
            state_doc = role_state_svc.read(context, at=now, injection=True)
        except TypeError:
            try:
                state_doc = role_state_svc.read(context, at=now)
            except Exception:
                state_doc = None
        except TaskError as error:
            if error.code == "role_state_disabled":
                return None, None
            state_doc = None
        except Exception:
            state_doc = None

    if state_doc is None and runtime is not None and callable(getattr(runtime, "read_one", None)):
        try:
            record = RoleStateRecords(runtime).get(context, "current")
            if isinstance(record, Mapping):
                state_doc = record
        except Exception:
            state_doc = None

    if not isinstance(state_doc, Mapping) or state_doc.get("state") == "disabled":
        return None, None
    projected_state = project_role_state(state_doc)
    values = state_doc.get("values") if isinstance(state_doc.get("values"), Mapping) else {}
    projected_mood = project_mood(
        values.get("mood"),
        mood_dynamics=state_doc.get("mood_dynamics"),
        updated_at=state_doc.get("updated_at"),
    )
    return projected_state, projected_mood


def _normalize_interruptibility(item: Mapping[str, Any]) -> str:
    from companion_v2.agenda.models import INTERRUPTIBILITY_CHOICES

    planning = item.get("planning")
    raw = planning.get("interruptibility") if isinstance(planning, Mapping) else None
    cleaned = str(raw or item.get("interruptibility") or "").strip().lower().replace("-", "_")
    return cleaned if cleaned in INTERRUPTIBILITY_CHOICES else ""


def _occurrence_status(start_dt: datetime, end_dt: datetime, observed_at: datetime) -> str:
    if start_dt <= observed_at < end_dt:
        return "active"
    if end_dt <= observed_at:
        return "completed"
    return "upcoming"


def _project_calendar_occurrence(
    item: Mapping[str, Any],
    *,
    observed_at: datetime,
) -> tuple[datetime, datetime, dict[str, Any]] | None:
    kind = str(item.get("kind") or "role_plan").strip()
    state = str(item.get("state") or "accepted").strip()
    if state == "cancelled":
        return None
    if kind not in _SAFE_CALENDAR_KINDS or state != "accepted":
        return None
    start_dt = _parse_iso_utc(item.get("start") or item.get("start_at"))
    end_dt = _parse_iso_utc(item.get("end") or item.get("end_at"))
    if start_dt is None or end_dt is None or end_dt <= start_dt:
        return None
    title = _clean_str(item.get("title"), limit=256)
    if not title:
        return None
    duration_minutes = max(1, int(round((end_dt - start_dt).total_seconds() / 60.0)))
    planning_meta = item.get("planning") if isinstance(item.get("planning"), Mapping) else {}
    activity_kind = _clean_text(item.get("activity_kind") or planning_meta.get("activity_kind"), limit=64)
    room_category = _clean_text(item.get("room_category") or planning_meta.get("room_category"), limit=64)
    outing_kind = _clean_text(item.get("outing_kind") or planning_meta.get("outing_kind"), limit=64)
    location = _clean_text(item.get("location") or planning_meta.get("location"), limit=160)
    projected = {
        "id": str(item.get("id") or "").strip()[:160],
        "title": title,
        "detail": _clean_str(item.get("detail"), limit=512),
        "start_at": stamp(start_dt),
        "end_at": stamp(end_dt),
        "duration_minutes": duration_minutes,
        "presence": _clean_str(item.get("presence"), limit=32),
        "interruptibility": _normalize_interruptibility(item),
        "status": _occurrence_status(start_dt, end_dt, observed_at),
        "activity_kind": activity_kind,
        "room_category": room_category,
        "outing_kind": outing_kind,
        "location": location,
    }
    return start_dt, end_dt, projected


def read_timezone_policy_projection(
    application: Any,
    runtime: Any,
    context: Any,
) -> dict[str, Any] | None:
    """Project role timezone policy with dual keys for downstream extensions.

    Emits both ``effective_role_timezone`` / ``effective_timezone`` and
    ``timezone_mode`` / ``mode`` so consumers reading either naming convention
    always obtain the authoritative timezone without fallback probes.
    """
    if context is None:
        return None
    planning_tz = "Asia/Shanghai"
    role_state_svc = getattr(application, "role_state", None) if application is not None else None
    if role_state_svc is not None and callable(getattr(role_state_svc, "settings", None)):
        try:
            raw_settings = role_state_svc.settings(context)[0]
            if isinstance(raw_settings, Mapping):
                from companion_v2.agenda.planning_config import resolve_planning_timezone
                planning_tz = resolve_planning_timezone(raw_settings) or planning_tz
        except Exception:
            pass
    try:
        from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
        policy = resolve_role_timezone_policy(runtime, context, planning_timezone=planning_tz)
        doc = dict(policy.document())
        eff = str(doc.get("effective_role_timezone") or planning_tz).strip() or "Asia/Shanghai"
        mode = str(doc.get("timezone_mode") or "fixed").strip() or "fixed"
        doc["effective_role_timezone"] = eff
        doc["effective_timezone"] = eff
        doc["timezone_mode"] = mode
        doc["mode"] = mode
        return doc
    except Exception:
        pass
    eff = str(planning_tz or "Asia/Shanghai").strip() or "Asia/Shanghai"
    return {
        "timezone_mode": "fixed",
        "mode": "fixed",
        "role_timezone": eff,
        "user_timezone": None,
        "effective_role_timezone": eff,
        "effective_timezone": eff,
        "following_user": False,
    }


def _fallback_calendar_occurrences(
    runtime: Any,
    context: Any,
    *,
    day_start_utc: datetime,
    day_end_utc: datetime,
) -> list[dict[str, Any]]:
    """Bounded read-only calendar expansion strictly scoped to ``context``'s own keys."""
    if runtime is None or not callable(getattr(runtime, "read_all", None)):
        return []
    from companion_v2.agenda.models import Schedule
    from companion_v2.agenda.records import calendar_role_owner
    from companion_v2.storage.versioned_records import owner_key as conversation_owner_key

    owner_keys: list[str] = []
    try:
        owner_keys.append(digest(["calendar-role.v1", calendar_role_owner(context)]))
    except Exception:
        pass
    try:
        conv_key = conversation_owner_key(context)
        if conv_key not in owner_keys:
            owner_keys.append(conv_key)
    except Exception:
        pass
    if not owner_keys:
        return []

    placeholders = ",".join("?" for _ in owner_keys)
    try:
        rows = runtime.read_all(
            f"SELECT record_json FROM calendar_records WHERE owner_key IN ({placeholders}) "
            "ORDER BY record_id LIMIT 200",
            tuple(owner_keys),
        )
    except Exception:
        return []

    occurrences: list[dict[str, Any]] = []
    seen_ids: set[tuple[str, int]] = set()
    for row in rows:
        try:
            record = json.loads(row["record_json"])
        except Exception:
            continue
        if not isinstance(record, Mapping):
            continue
        if record.get("state") != "accepted" or record.get("kind") not in _SAFE_CALENDAR_KINDS:
            continue
        try:
            schedule = Schedule.restore(record["schedule"])
        except Exception:
            continue
        if schedule is None:
            continue
        try:
            duration = timedelta(minutes=max(1, int(record["duration_minutes"])))
        except (KeyError, TypeError, ValueError):
            continue
        exceptions = record.get("exceptions") if isinstance(record.get("exceptions"), Mapping) else {}
        details = record.get("details") if isinstance(record.get("details"), Mapping) else {}
        seq = schedule.first_at_or_after(day_start_utc - duration)
        sequences: set[int] = set()
        while seq is not None:
            due = schedule.at(seq)
            if due is None or due >= day_end_utc:
                break
            sequences.add(seq)
            seq += 1
            if len(sequences) >= 64:
                break
        for raw_seq, moved in exceptions.items():
            if not moved:
                continue
            moved_dt = _parse_iso_utc(moved)
            if moved_dt is not None and day_start_utc - duration <= moved_dt < day_end_utc:
                try:
                    sequences.add(int(raw_seq))
                except (TypeError, ValueError):
                    pass
        rec_id = str(record.get("id") or "")
        for sequence in sorted(sequences):
            if (rec_id, sequence) in seen_ids:
                continue
            due = schedule.at(sequence)
            if str(sequence) in exceptions:
                moved_val = exceptions[str(sequence)]
                due = _parse_iso_utc(moved_val) if moved_val else None
            if due is not None and due < day_end_utc and due + duration > day_start_utc:
                seen_ids.add((rec_id, sequence))
                occurrences.append({
                    "id": rec_id,
                    "kind": record.get("kind"),
                    "state": record.get("state"),
                    "title": record.get("title"),
                    "detail": details.get(str(sequence), record.get("detail")),
                    "start": stamp(due),
                    "end": stamp(due + duration),
                    "presence": record.get("presence"),
                    "planning": record.get("planning"),
                })
    return occurrences


def read_today_calendar_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Return ``(active_calendar_item, today_calendar_items)`` sorted chronologically."""
    if context is None:
        return None, []
    observed_at = _observed_now(application, now)
    zone = resolve_snapshot_timezone(application, runtime, context)
    local_now = observed_at.astimezone(zone)
    day_start_local = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end_local = day_start_local + timedelta(days=1)
    day_start_utc = day_start_local.astimezone(timezone.utc)
    day_end_utc = day_end_local.astimezone(timezone.utc)

    raw_items: list[Mapping[str, Any]] | None = None
    calendar_svc = getattr(application, "calendar", None) if application is not None else None
    if calendar_svc is not None and callable(getattr(calendar_svc, "occurrences", None)):
        try:
            read_snapshot = getattr(runtime, "read_snapshot", None)
            if callable(read_snapshot):
                with read_snapshot():
                    page = calendar_svc.occurrences(context, start=day_start_utc, end=day_end_utc)
            else:
                page = calendar_svc.occurrences(context, start=day_start_utc, end=day_end_utc)
            if isinstance(page, Mapping) and isinstance(page.get("items"), list):
                raw_items = page["items"]
        except Exception:
            raw_items = None

    if raw_items is None:
        raw_items = _fallback_calendar_occurrences(
            runtime,
            context,
            day_start_utc=day_start_utc,
            day_end_utc=day_end_utc,
        )

    projected_rows: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        parsed = _project_calendar_occurrence(raw, observed_at=observed_at)
        if parsed is not None:
            projected_rows.append(parsed)

    projected_rows.sort(key=lambda row: (row[0], row[1], row[2]["id"]))
    today_items = [row[2] for row in projected_rows[:_MAX_CALENDAR_ITEMS]]

    active_candidates = [row for row in projected_rows[:_MAX_CALENDAR_ITEMS] if row[2]["status"] == "active"]
    active_item = dict(active_candidates[-1][2]) if active_candidates else None
    return active_item, today_items


def _normalize_weather_entry(
    *,
    provider: Any,
    condition: Any,
    temperature_c: Any,
    humidity_pct: Any,
    wind_kph: Any,
    observed_at: Any,
    location_name: Any,
    weather_code: Any = None,
    code: Any = None,
    lat: Any = None,
    lng: Any = None,
    timezone_name: Any = None,
    valid_until: Any = None,
) -> tuple[datetime, dict[str, Any]] | None:
    obs_dt = _parse_iso_utc(observed_at)
    temp = _finite_float(temperature_c)
    cond = _clean_text(condition, limit=64)
    prov = _clean_text(provider, limit=64)
    if obs_dt is None or temp is None or not cond or not prov:
        return None
    humidity = _finite_float(humidity_pct)
    wind = _finite_float(wind_kph)
    loc_name = _clean_text(location_name, limit=64)
    lat_f = _finite_float(lat)
    lng_f = _finite_float(lng)
    if lat_f is None or lng_f is None or not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        lat_f = None
        lng_f = None
    tz_clean = _clean_text(timezone_name, limit=64)
    valid_dt = _parse_iso_utc(valid_until)
    wmo_code: int | None = None
    canonical_code = _clean_text(code, limit=32)
    try:
        from companion_v2.foundation.weather_codes import (
            normalize_wmo_weather_code,
            wmo_condition_group,
        )
        wmo_code = normalize_wmo_weather_code(weather_code)
        if wmo_code is not None and not canonical_code:
            canonical_code = wmo_condition_group(wmo_code)
    except Exception:
        if isinstance(weather_code, int) and not isinstance(weather_code, bool) and 0 <= weather_code <= 99:
            wmo_code = weather_code
    entry: dict[str, Any] = {
        "provider": prov,
        "condition": cond,
        "temperature_c": temp,
        "humidity_pct": round(humidity, 1) if humidity is not None else None,
        "wind_kph": round(wind, 1) if wind is not None else None,
        "observed_at": stamp(obs_dt),
        "location_name": loc_name,
        "weather_code": wmo_code,
        "code": canonical_code,
        "lat": round(lat_f, 6) if lat_f is not None else None,
        "lng": round(lng_f, 6) if lng_f is not None else None,
        "timezone": tz_clean,
        "valid_until": stamp(valid_dt) if valid_dt is not None else None,
    }
    return obs_dt, entry


def read_local_weather_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    controller: Any = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Read the freshest cached local weather snapshot (zero network I/O)."""
    if context is None:
        return None
    del now  # Freshness selection uses stored observed_at; caller decides staleness.

    configured_loc = None
    role_state_svc = getattr(application, "role_state", None) if application is not None else None
    if role_state_svc is not None and callable(getattr(role_state_svc, "settings", None)):
        try:
            settings, _ = role_state_svc.settings(context)
            if isinstance(settings, Mapping):
                from companion_v2.agenda.planning_config import configured_weather_location

                configured_loc = configured_weather_location(settings.get("planning_weather_location", ""))
        except Exception:
            configured_loc = None
    expected_name = getattr(configured_loc, "name", None)
    cfg_lat = getattr(configured_loc, "latitude", None)
    cfg_lng = getattr(configured_loc, "longitude", None)
    snap_zone = resolve_snapshot_timezone(application, runtime, context)
    default_tz_name = getattr(snap_zone, "key", None) or ""

    candidates: list[tuple[datetime, dict[str, Any]]] = []

    # 1. In-memory CachedWeatherPort cache (shared across state page, planner, and weather alerts).
    planner = getattr(application, "calendar_planning", None) if application is not None else None
    weather_port = getattr(planner, "weather_port", None)
    port_cache = getattr(weather_port, "cache", None)
    if isinstance(port_cache, Mapping) and port_cache:
        matched_entries: list[Any] = []
        if configured_loc is not None and configured_loc in port_cache:
            matched_entries.append((configured_loc, port_cache[configured_loc]))
        elif expected_name:
            for loc_key, entry in port_cache.items():
                if getattr(loc_key, "name", None) == expected_name:
                    matched_entries.append((loc_key, entry))
        elif len(port_cache) == 1:
            matched_entries.extend(port_cache.items())
        for loc_key, entry in matched_entries:
            snapshot = entry[1] if isinstance(entry, tuple) and len(entry) >= 2 else entry
            if snapshot is None:
                continue
            loc_lat = getattr(snapshot, "latitude", None)
            if loc_lat is None:
                loc_lat = getattr(snapshot, "lat", None)
            if loc_lat is None:
                loc_lat = getattr(loc_key, "latitude", None)
            if loc_lat is None:
                loc_lat = cfg_lat
            loc_lng = getattr(snapshot, "longitude", None)
            if loc_lng is None:
                loc_lng = getattr(snapshot, "lng", None)
            if loc_lng is None:
                loc_lng = getattr(loc_key, "longitude", None)
            if loc_lng is None:
                loc_lng = cfg_lng
            normalized = _normalize_weather_entry(
                provider=getattr(snapshot, "provider", None),
                condition=getattr(snapshot, "condition", None),
                temperature_c=getattr(snapshot, "temperature_c", None),
                humidity_pct=getattr(snapshot, "humidity_pct", None),
                wind_kph=getattr(snapshot, "wind_kph", None),
                observed_at=getattr(snapshot, "observed_at", None),
                location_name=getattr(snapshot, "location", None) or getattr(loc_key, "name", None),
                weather_code=getattr(snapshot, "weather_code", None),
                code=getattr(snapshot, "condition_group", None) or getattr(snapshot, "code", None),
                lat=loc_lat,
                lng=loc_lng,
                timezone_name=getattr(snapshot, "timezone", None) or default_tz_name,
                valid_until=getattr(snapshot, "valid_until", None),
            )
            if normalized is not None:
                candidates.append(normalized)

    # 2. In-memory StateWebAPI WeatherReading cache (when attached on controller).
    if controller is not None:
        state_web = getattr(getattr(controller, "web_api", None), "state", None)
        reading = getattr(state_web, "_weather_reading", None)
        material = getattr(reading, "material", None)
        if isinstance(material, Mapping):
            mat_loc = _clean_text(material.get("role_location"), limit=64)
            if not expected_name or not mat_loc or mat_loc == expected_name:
                mat_lat = material.get("lat") if material.get("lat") is not None else material.get("latitude")
                mat_lng = material.get("lng") if material.get("lng") is not None else material.get("longitude")
                normalized = _normalize_weather_entry(
                    provider=material.get("provider"),
                    condition=material.get("condition"),
                    temperature_c=material.get("temperature_c"),
                    humidity_pct=material.get("humidity_pct"),
                    wind_kph=material.get("wind_kph"),
                    observed_at=material.get("observed_at"),
                    location_name=mat_loc or expected_name,
                    weather_code=material.get("weather_code"),
                    code=material.get("code") or material.get("condition_group"),
                    lat=mat_lat if mat_lat is not None else cfg_lat,
                    lng=mat_lng if mat_lng is not None else cfg_lng,
                    timezone_name=material.get("timezone") or default_tz_name,
                    valid_until=material.get("valid_until") or material.get("expires_at"),
                )
                if normalized is not None:
                    candidates.append(normalized)

    # 3. Persisted SQLite proactive_weather_samples table (strictly scoped to context.key).
    if runtime is not None and callable(getattr(runtime, "read_one", None)):
        ctx_key = str(getattr(context, "key", "") or "")
        if ctx_key:
            try:
                row = runtime.read_one(
                    "SELECT sample_json, observed_at FROM proactive_weather_samples WHERE origin_key = ?",
                    (ctx_key,),
                )
            except Exception:
                row = None
            if row is not None and row["sample_json"]:
                try:
                    sample = json.loads(row["sample_json"])
                except Exception:
                    sample = None
                if isinstance(sample, Mapping):
                    sample_loc = _clean_text(sample.get("role_location"), limit=64)
                    if not expected_name or not sample_loc or sample_loc == expected_name:
                        samp_lat = sample.get("lat") if sample.get("lat") is not None else sample.get("latitude")
                        samp_lng = sample.get("lng") if sample.get("lng") is not None else sample.get("longitude")
                        normalized = _normalize_weather_entry(
                            provider=sample.get("provider"),
                            condition=sample.get("condition"),
                            temperature_c=sample.get("temperature_c"),
                            humidity_pct=sample.get("humidity_pct"),
                            wind_kph=sample.get("wind_kph"),
                            observed_at=sample.get("observed_at") or row["observed_at"],
                            location_name=sample_loc or expected_name,
                            weather_code=sample.get("weather_code"),
                            code=sample.get("code") or sample.get("condition_group"),
                            lat=samp_lat if samp_lat is not None else cfg_lat,
                            lng=samp_lng if samp_lng is not None else cfg_lng,
                            timezone_name=sample.get("timezone") or default_tz_name,
                            valid_until=sample.get("valid_until") or sample.get("expires_at"),
                        )
                        if normalized is not None:
                            candidates.append(normalized)

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def read_daily_outfit_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Project today's committed outfit choice / planned prompt without writing or decoding images."""
    if application is None or context is None:
        return None
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None
    observed_at = _observed_now(application, now)
    zone = resolve_snapshot_timezone(application, runtime, context)
    local_date = observed_at.astimezone(zone).date().isoformat()

    prompt_text = None
    planner = getattr(application, "calendar_planning", None)
    if planner is not None and callable(getattr(planner, "today_outfit", None)):
        try:
            planned = planner.today_outfit(context, observed_at)
            if isinstance(planned, Mapping):
                prompt_text = _clean_text(planned.get("prompt"), limit=320)
                if isinstance(planned.get("local_date"), str) and planned["local_date"].strip():
                    local_date = planned["local_date"].strip()
        except Exception:
            prompt_text = None

    item_name = None
    item_slot = None
    style_tags: list[str] = []
    references = getattr(application, "references", None)
    repo = getattr(references, "repository", None)
    if references is not None and repo is not None and callable(getattr(repo, "daily_outfit_item", None)):
        try:
            owner_fn = getattr(references, "owner", None)
            owner = owner_fn(context) if callable(owner_fn) else None
            if owner:
                chosen = repo.daily_outfit_item(owner, local_date)
                if chosen is not None:
                    item_name = _clean_text(getattr(chosen, "name", None), limit=120)
                    item_slot = _clean_text(getattr(chosen, "slot", None), limit=32)
                    raw_tags = getattr(chosen, "style_tags", ()) or ()
                    style_tags = [tag for tag in (_clean_text(t, limit=32) for t in raw_tags) if tag][:8]
        except Exception:
            pass

    has_photo = False
    daily_outfit_svc = getattr(application, "daily_outfit", None)
    if daily_outfit_svc is not None and callable(getattr(daily_outfit_svc, "status", None)):
        try:
            status = daily_outfit_svc.status(context, at=observed_at, preview=None)
            if isinstance(status, Mapping) and isinstance(status.get("photo"), Mapping):
                has_photo = True
        except Exception:
            pass

    if not any((item_name, prompt_text, has_photo)):
        return None
    return {
        "local_date": local_date,
        "name": item_name,
        "slot": item_slot,
        "prompt": prompt_text,
        "style_tags": style_tags,
        "has_photo": has_photo,
    }


_SAFE_APPEARANCE_PROFILE_FIELDS = (
    ("appearance_points", "外貌要点"),
    ("hair", "发型发色"),
    ("eyes", "瞳色"),
    ("clothing", "服饰风格"),
    ("appearance", "外貌特征"),
)


def read_appearance_hint_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    daily_outfit: Mapping[str, Any] | None = None,
) -> str | None:
    """Project a redacted, secret-free visual appearance cue string for extensions."""
    if context is None:
        return None
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None

    values: dict[str, str] = {}
    messages = getattr(application, "messages", None) if application is not None else None
    profile_ctx = getattr(messages, "role_profile_context", None) if messages is not None else None
    if profile_ctx is not None and callable(getattr(profile_ctx, "capture", None)):
        try:
            captured = profile_ctx.capture(context, _observed_now(application))
            raw_fields = captured.get("fields") if isinstance(captured, Mapping) else None
            if isinstance(raw_fields, Mapping):
                for key, _label in _SAFE_APPEARANCE_PROFILE_FIELDS:
                    cleaned = _clean_text(raw_fields.get(key), limit=120)
                    if cleaned:
                        values[key] = cleaned
        except Exception:
            values = {}

    if not values and runtime is not None:
        try:
            from companion_v2.role_profile.configuration import (
                GROUP as PROFILE_GROUP,
                RoleProfileConfigurationOwner,
                configuration_fields as profile_fields,
                target_for as profile_target_for,
            )

            snap = RoleProfileConfigurationOwner(runtime).read(profile_target_for(context), profile_fields())
            fields_map = getattr(snap, "fields", None)
            if isinstance(fields_map, Mapping):
                for key, _label in _SAFE_APPEARANCE_PROFILE_FIELDS:
                    field_obj = fields_map.get(f"{PROFILE_GROUP}.{key}")
                    cleaned = _clean_text(getattr(field_obj, "value", None), limit=120)
                    if cleaned:
                        values[key] = cleaned
        except Exception:
            values = {}

    parts: list[str] = []
    seen: set[str] = set()
    for key, label in _SAFE_APPEARANCE_PROFILE_FIELDS:
        piece = values.get(key)
        if not piece:
            continue
        norm = piece.casefold()
        if norm in seen:
            continue
        seen.add(norm)
        parts.append(f"{label}：{piece}" if key != "appearance_points" else piece)

    if isinstance(daily_outfit, Mapping):
        outfit_cue = _clean_text(daily_outfit.get("name") or daily_outfit.get("prompt"), limit=120)
        if outfit_cue and outfit_cue.casefold() not in seen:
            parts.append(f"今日穿搭：{outfit_cue}")

    if not parts:
        return None
    return "；".join(parts)[:320].strip() or None


def read_body_clock_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Project the role's read-only physical sleep / body-clock receipt when present."""
    del runtime
    if application is None or context is None:
        return None
    body_clock = getattr(getattr(application, "role_state", None), "body_clock", None)
    if body_clock is None or not callable(getattr(body_clock, "read", None)):
        return None
    try:
        raw = body_clock.read(context, now=now)
    except Exception:
        return None
    if not isinstance(raw, Mapping):
        return None
    state = _clean_text(raw.get("state"), limit=32)
    if not state:
        return None
    engagement_val = _finite_float(raw.get("activity_engagement"))
    strain_val = _finite_float(raw.get("allostatic_strain"))
    if (engagement_val is None or strain_val is None) and callable(getattr(body_clock, "homeostasis", None)):
        try:
            cfg_fn = getattr(body_clock, "_homeostasis_config", None)
            enabled = bool(cfg_fn(context).enabled) if callable(cfg_fn) else True
            if enabled:
                hom = body_clock.homeostasis(context, now=now)
                if engagement_val is None:
                    engagement_val = _finite_float(getattr(hom, "activity_engagement", None))
                if strain_val is None:
                    strain_val = _finite_float(getattr(hom, "allostatic_strain", None))
        except Exception:
            pass
    return {
        "state": state,
        "is_sleeping": state == "sleeping",
        "kind": _clean_text(raw.get("kind"), limit=32),
        "started_at": raw.get("started_at") if isinstance(raw.get("started_at"), str) else None,
        "planned_wake_at": raw.get("planned_wake_at") if isinstance(raw.get("planned_wake_at"), str) else None,
        "ended_at": raw.get("ended_at") if isinstance(raw.get("ended_at"), str) else None,
        "slept_minutes": raw.get("slept_minutes") if isinstance(raw.get("slept_minutes"), int) else None,
        "target_minutes": raw.get("target_minutes") if isinstance(raw.get("target_minutes"), int) else None,
        "sleep_debt_minutes": _finite_float(raw.get("sleep_debt_minutes")),
        "workload_score": _finite_float(raw.get("workload_score")),
        **({"activity_engagement": engagement_val} if engagement_val is not None else {}),
        **({"allostatic_strain": strain_val} if strain_val is not None else {}),
    }


def read_last_dream_projection(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """Project the most recent authorized dream summary for this exact private scope."""
    if runtime is None or context is None:
        return None
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    if not callable(getattr(runtime, "read_all", None)):
        return None
    try:
        owner_key = digest(role_owner(context))
    except Exception:
        return None

    role_journal = getattr(application, "role_journal", None) if application is not None else None
    has_journal_svc = role_journal is not None and callable(getattr(role_journal, "get_for_audience", None))
    recipient = getattr(getattr(context, "actor", None), "subject", None)
    observed_at = _observed_now(application, now)
    cache_key = (
        "snapshot_projection.last_dream",
        owner_key,
        scope,
        recipient,
        id(role_journal) if has_journal_svc else None,
        int(observed_at.timestamp() // _LAST_DREAM_CACHE_BUCKET_SECONDS),
    )

    def _load() -> dict[str, Any] | None:
        from contextlib import nullcontext
        from companion_v2.role_work.journal import codec as journal_codec

        read_snap = getattr(runtime, "read_snapshot", None)
        snap_ctx = read_snap() if callable(read_snap) else nullcontext()
        batch_ctx = validation_batch(runtime, observed_at) if has_journal_svc else nullcontext()
        with snap_ctx, batch_ctx:
            try:
                rows = runtime.read_all(
                    """SELECT *
                       FROM role_journals
                       WHERE owner_key = ? AND kind = 'dream' AND state = 'active'
                       ORDER BY local_date DESC, updated_at DESC
                       LIMIT 5""",
                    (owner_key,),
                )
            except Exception:
                return None
            if not rows:
                return None

            batch = active_validation_batch(runtime, observed_at) if has_journal_svc else None
            if batch is not None:
                row_cache = batch.extras.setdefault("role_journal.rows", {})
                for row in rows:
                    try:
                        row_cache[row["entry_key"]] = row
                    except (KeyError, TypeError):
                        pass

            for row in rows:
                try:
                    target = journal_codec.context(json.loads(row["context_json"]))
                except Exception:
                    continue
                if target.scope != scope:
                    continue
                summary = None
                afterglow = None
                recall = None
                fragments: list[str] = []
                updated_at = str(row["updated_at"] or "").strip() or None
                local_date = str(row["local_date"] or "").strip()

                if has_journal_svc:
                    try:
                        entry = role_journal.get_for_audience(
                            target.key,
                            scope=scope,
                            recipient=recipient,
                            observed_at=observed_at,
                        )
                        derived = (
                            role_journal.derivatives(target.key, observed_at=observed_at, _validated_entry=entry)
                            if callable(getattr(role_journal, "derivatives", None))
                            else None
                        )
                        draft = entry.draft
                        if derived is not None:
                            summary = _clean_text(getattr(derived.material, "summary", None), limit=240)
                            raw_frags = getattr(derived.material, "dream_fragments", ()) or ()
                            fragments = [f for f in (_clean_text(item, limit=80) for item in raw_frags) if f][:4]
                        if not summary:
                            summary = _clean_text(getattr(draft, "summary", None) or getattr(draft, "body", None), limit=240)
                        afterglow = _clean_text(getattr(draft, "afterglow", None), limit=200)
                        recall_obj = getattr(draft, "recall", None)
                        recall = recall_obj.value if hasattr(recall_obj, "value") else _clean_text(recall_obj, limit=32)
                    except Exception:
                        continue
                else:
                    try:
                        content = json.loads(row["content_json"]) if row["content_json"] else {}
                    except Exception:
                        content = {}
                    if not isinstance(content, Mapping):
                        continue
                    summary = _clean_text(content.get("summary") or content.get("body"), limit=240)
                    afterglow = _clean_text(content.get("afterglow"), limit=200)
                    recall = _clean_text(content.get("recall"), limit=32)

                if not any((summary, afterglow, fragments)):
                    continue
                return {
                    "local_date": local_date,
                    "updated_at": updated_at,
                    "summary": summary,
                    "afterglow": afterglow,
                    "recall": recall,
                    "fragments": fragments,
                }
            return None

    projected = cached_read(runtime, cache_key, _LAST_DREAM_READ_TABLES, _load, singleflight=True)
    if not isinstance(projected, dict):
        return None
    copy_doc = dict(projected)
    if isinstance(copy_doc.get("fragments"), list):
        copy_doc["fragments"] = list(copy_doc["fragments"])
    return copy_doc


def build_schedule_changed_payload(
    application: Any,
    runtime: Any,
    context: Any,
    *,
    now: datetime | None = None,
    action: str = "calendar.plan",
    source: str = "",
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a uniform CEP v1 ``role.state_changed`` payload with ``kind='schedule'``."""
    observed_at = _observed_now(application, now)
    active_item, today_items = read_today_calendar_projection(
        application,
        runtime,
        context,
        now=observed_at,
    )
    payload: dict[str, Any] = {
        "kind": "schedule",
        "action": str(action or "calendar.plan"),
        "source": str(source or ""),
        "role_id": _canonical_role_id(context),
        "context_key": str(getattr(context, "key", "") or ""),
        "active_calendar_item": active_item,
        "items": today_items,
    }
    if isinstance(extra, Mapping):
        for key, value in extra.items():
            if key not in payload or payload[key] == "":
                payload[key] = value
    return payload


def build_role_state_changed_payload(
    context: Any,
    *,
    revision: int | None = None,
    data: Mapping[str, Any] | None = None,
    receipt: Mapping[str, Any] | None = None,
    state_doc: Mapping[str, Any] | None = None,
    updated_at: Any = None,
    action: str = "state.maintain",
    source: str = "state_maintenance",
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a zero-I/O CEP v1 ``role.state_changed`` payload with ``kind='role_state'``."""
    receipt_doc = receipt if isinstance(receipt, Mapping) else {}
    resolved_updated_at = (
        updated_at
        or (state_doc.get("updated_at") if isinstance(state_doc, Mapping) else None)
        or receipt_doc.get("updated_at")
    )
    if isinstance(resolved_updated_at, datetime):
        resolved_updated_at = stamp(resolved_updated_at)

    resolved_revision = revision
    if isinstance(resolved_revision, bool) or not isinstance(resolved_revision, int):
        cand_rev = (
            state_doc.get("revision") if isinstance(state_doc, Mapping) else None
        ) or receipt_doc.get("revision")
        resolved_revision = cand_rev if isinstance(cand_rev, int) and not isinstance(cand_rev, bool) else 0

    source_doc: Any = state_doc if isinstance(state_doc, Mapping) else data
    if not isinstance(source_doc, Mapping) and isinstance(receipt_doc.get("values"), Mapping):
        source_doc = receipt_doc

    projected_state = project_role_state(
        source_doc,
        fallback_revision=resolved_revision,
        fallback_updated_at=resolved_updated_at,
    )
    raw_values = (
        source_doc.get("values")
        if isinstance(source_doc, Mapping) and isinstance(source_doc.get("values"), Mapping)
        else (source_doc if isinstance(source_doc, Mapping) else {})
    )
    mood_dynamics = (
        source_doc.get("mood_dynamics")
        if isinstance(source_doc, Mapping)
        else receipt_doc.get("mood_dynamics")
    )
    projected_mood = project_mood(
        raw_values.get("mood") if isinstance(raw_values, Mapping) else None,
        mood_dynamics=mood_dynamics,
        updated_at=(projected_state or {}).get("updated_at") or resolved_updated_at,
    )

    payload: dict[str, Any] = {
        "kind": "role_state",
        "action": str(action or "state.maintain"),
        "source": str(source or "state_maintenance"),
        "role_id": _canonical_role_id(context),
        "context_key": str(getattr(context, "key", "") or ""),
        "revision": (projected_state or {}).get("revision", resolved_revision),
        "updated_at": (projected_state or {}).get("updated_at") or resolved_updated_at,
        "location": (projected_state or {}).get("location"),
        "busy": (projected_state or {}).get("busy"),
        "energy": (projected_state or {}).get("energy"),
        "health": (projected_state or {}).get("health"),
        "hunger": (projected_state or {}).get("hunger"),
        "mood": projected_mood,
        "mood_summary": (projected_state or {}).get("mood_summary"),
        "mood_changed": True,
        "role_state": projected_state,
    }
    if isinstance(extra, Mapping):
        for key, value in extra.items():
            if key not in payload:
                payload[key] = value
    return payload


__all__ = [
    "build_role_state_changed_payload",
    "build_schedule_changed_payload",
    "project_mood",
    "project_role_state",
    "read_body_clock_projection",
    "read_daily_outfit_projection",
    "read_last_dream_projection",
    "read_local_weather_projection",
    "read_role_state_projection",
    "read_today_calendar_projection",
    "resolve_snapshot_timezone",
]
