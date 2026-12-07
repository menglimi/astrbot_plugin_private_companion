"""Single authoritative TravelFusionEngine for mobile travel signals and trip plans.

Converges legacy cadence toggles into a single 3-tier enum, enforces the
+/-2h and >=5km departure anti-false-positive gate, suppresses stationary GPS
drift using Wi-Fi anchors, prioritizes live navigation ETA over planned ETA,
and emits neutral ``device.context_updated`` payloads to the extension bus.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import math
from typing import Any


TRAVEL_CADENCE_MODES = ("silent", "milestones", "active")
DEPARTURE_WINDOW_SECONDS = 7200.0
DEPARTURE_MIN_DISTANCE_KM = 5.0

_CADENCE_ALIASES: dict[str, str] = {
    # Silent tier
    "silent": "silent",
    "off": "silent",
    "none": "silent",
    "disabled": "silent",
    "quiet": "silent",
    "mute": "silent",
    "muted": "silent",
    "never": "silent",
    "0": "silent",
    # Milestones tier
    "milestones": "milestones",
    "milestone": "milestones",
    "standard": "milestones",
    "normal": "milestones",
    "balanced": "milestones",
    "key_events": "milestones",
    "auto": "milestones",
    "default": "milestones",
    "1": "milestones",
    # Active tier
    "active": "active",
    "warm": "active",
    "proactive": "active",
    "full": "active",
    "always": "active",
    "companion": "active",
    "frequent": "active",
    "eager": "active",
    "2": "active",
}

_MODE_NORMALIZATION: dict[str, tuple[str, str]] = {
    "walk": ("walk", "步行"),
    "walking": ("walk", "步行"),
    "foot": ("walk", "步行"),
    "on_foot": ("walk", "步行"),
    "run": ("walk", "步行"),
    "running": ("walk", "步行"),
    "bike": ("cycling", "骑行"),
    "bicycle": ("cycling", "骑行"),
    "cycling": ("cycling", "骑行"),
    "ebike": ("cycling", "骑行"),
    "car": ("driving", "驾车"),
    "drive": ("driving", "驾车"),
    "driving": ("driving", "驾车"),
    "auto": ("driving", "驾车"),
    "taxi": ("taxi", "打车"),
    "ridehail": ("taxi", "打车"),
    "ride_hail": ("taxi", "打车"),
    "didi": ("taxi", "打车"),
    "bus": ("bus", "公交"),
    "coach": ("bus", "公交"),
    "subway": ("subway", "轨交"),
    "metro": ("subway", "轨交"),
    "tram": ("subway", "轨交"),
    "rail": ("rail", "列车"),
    "train": ("rail", "列车"),
    "hsr": ("rail", "列车"),
    "high_speed_rail": ("rail", "列车"),
    "12306": ("rail", "列车"),
    "flight": ("flight", "航班"),
    "plane": ("flight", "航班"),
    "air": ("flight", "航班"),
    "airplane": ("flight", "航班"),
    "ferry": ("ferry", "轮渡"),
    "ship": ("ferry", "轮渡"),
    "boat": ("ferry", "轮渡"),
    "transit": ("transit", "通勤"),
    "commute": ("transit", "通勤"),
    "commuting": ("transit", "通勤"),
}

_REALTIME_ETA_SOURCES = frozenset({
    "amap",
    "amap_nav",
    "gaode",
    "gaode_nav",
    "didi",
    "didi_nav",
    "realtime_nav",
    "realtime",
    "navigation",
    "nav",
    "live_nav",
    "live",
    "device_live",
})


def _clean_text(value: Any, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", " ").split())[:limit]


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _parse_timestamp(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric) or numeric <= 0:
            return None
        if numeric > 10_000_000_000:
            numeric /= 1000.0
        return numeric
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            try:
                numeric = float(raw)
            except ValueError:
                return None
            if not math.isfinite(numeric) or numeric <= 0:
                return None
            return numeric / 1000.0 if numeric > 10_000_000_000 else numeric
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return None


def _format_iso_utc(ts: float | None) -> str:
    if ts is None or not math.isfinite(ts) or ts <= 0:
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def _normalize_cadence_value(raw: Any) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return "milestones" if raw else "silent"
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if raw == 0:
            return "silent"
        if raw == 1:
            return "milestones"
        if raw >= 2:
            return "active"
        return None
    if isinstance(raw, str):
        cleaned = raw.strip().lower().replace("-", "_").replace(" ", "_")
        if not cleaned:
            return None
        return _CADENCE_ALIASES.get(cleaned)
    return None


def resolve_travel_cadence(
    reaction_mode: Any = None,
    proactive_travel_mode: Any = None,
) -> str:
    """Converge legacy reaction/proactive travel settings into one 3-tier enum.

    Returns one of ``"silent"``, ``"milestones"``, or ``"active"``.
    When ``reaction_mode`` is explicitly valid it acts as the single authority,
    eliminating legacy ``warm_mode or reaction_mode == "active"`` ambiguity.
    """
    primary = _normalize_cadence_value(reaction_mode)
    if primary is not None:
        return primary
    legacy = _normalize_cadence_value(proactive_travel_mode)
    if legacy is not None:
        return legacy
    return "milestones"


def check_departure_gate(
    now: Any,
    departure_at: Any,
    distance_km: Any,
    *,
    window_seconds: float = DEPARTURE_WINDOW_SECONDS,
    min_distance_km: float = DEPARTURE_MIN_DISTANCE_KM,
) -> dict[str, Any]:
    """Enforce the +/-2h and >=5km departure anti-false-positive gate."""
    now_ts = _parse_timestamp(now)
    dep_ts = _parse_timestamp(departure_at)
    dist = _finite_float(distance_km)

    if now_ts is None or dep_ts is None:
        return {
            "allowed": False,
            "reason": "invalid_time",
            "delta_seconds": None,
            "distance_km": dist,
            "within_time_window": False,
            "meets_distance": bool(dist is not None and dist >= min_distance_km),
        }
    if dist is None or dist < 0.0:
        return {
            "allowed": False,
            "reason": "invalid_distance",
            "delta_seconds": round(now_ts - dep_ts, 3),
            "distance_km": None,
            "within_time_window": abs(now_ts - dep_ts) <= max(0.0, float(window_seconds)),
            "meets_distance": False,
        }

    delta_seconds = now_ts - dep_ts
    within_time = abs(delta_seconds) <= max(0.0, float(window_seconds))
    meets_distance = dist >= max(0.0, float(min_distance_km))
    allowed = within_time and meets_distance
    if allowed:
        reason = "ok"
    elif not within_time and not meets_distance:
        reason = "outside_departure_window_and_distance"
    elif not within_time:
        reason = "outside_departure_window"
    else:
        reason = "below_min_distance"
    return {
        "allowed": allowed,
        "reason": reason,
        "delta_seconds": round(delta_seconds, 3),
        "distance_km": round(dist, 3),
        "within_time_window": within_time,
        "meets_distance": meets_distance,
    }


def _normalize_mode(raw_mode: Any, raw_label: Any = None) -> tuple[str, str]:
    cleaned = _clean_text(raw_mode, 32).lower().replace("-", "_").replace(" ", "_")
    if cleaned in _MODE_NORMALIZATION:
        mode, label = _MODE_NORMALIZATION[cleaned]
        explicit_label = _clean_text(raw_label, 24)
        return mode, explicit_label or label
    explicit_label = _clean_text(raw_label, 24)
    if cleaned:
        return cleaned, explicit_label or cleaned
    return "", explicit_label


def _normalize_wifi_anchor(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    non_anchored_tokens = {"none", "off", "false", "unknown", "unanchored", "other"}
    if isinstance(raw, str):
        label = _clean_text(raw, 40)
        if not label:
            return None
        lowered = label.lower()
        anchored = lowered not in non_anchored_tokens
        if lowered in {"home", "家"}:
            anchor_type = "home"
        elif lowered in {"work", "office", "公司"}:
            anchor_type = "work"
        elif lowered in non_anchored_tokens:
            anchor_type = lowered
        else:
            anchor_type = "custom"
        return {
            "anchored": anchored,
            "anchor_type": anchor_type,
            "kind": anchor_type,
            "label": label,
        }
    if not isinstance(raw, Mapping):
        return None
    at_home = raw.get("at_home") is True
    at_work = raw.get("at_work") is True
    anchor_type = _clean_text(raw.get("anchor_type") or raw.get("kind") or raw.get("type"), 24).lower()
    anchored_raw = raw.get("anchored")
    if isinstance(anchored_raw, bool):
        anchored = anchored_raw
    else:
        anchored = bool(at_home or at_work or raw.get("is_anchored") is True or raw.get("stationary") is True)
    if anchor_type in non_anchored_tokens and not (at_home or at_work):
        anchored = False
    if not anchor_type:
        if at_home:
            anchor_type = "home"
        elif at_work:
            anchor_type = "work"
        elif anchored:
            anchor_type = "saved"
        else:
            anchor_type = "none"
    label = _clean_text(raw.get("label") or raw.get("place_name") or raw.get("name"), 40)
    if not label and anchor_type == "home":
        label = "家"
    elif not label and anchor_type == "work":
        label = "公司"
    return {
        "anchored": anchored,
        "anchor_type": anchor_type,
        "kind": anchor_type,
        "label": label,
    }


def _normalize_eta_source(raw: Any) -> str:
    cleaned = _clean_text(raw, 32).lower().replace("-", "_").replace(" ", "_")
    if not cleaned:
        return ""
    if cleaned in {"amap", "amap_nav", "gaode", "gaode_nav", "autonavi"}:
        return "amap"
    if cleaned in {"didi", "didi_nav", "didichuxing"}:
        return "didi"
    if cleaned in {"realtime_nav", "realtime", "navigation", "nav", "live_nav"}:
        return "realtime_nav"
    if cleaned in {"device_live", "live", "gps"}:
        return "device_live"
    if cleaned in {"trip_plan", "plan", "planned", "schedule", "12306"}:
        return "trip_plan"
    return cleaned


def _extract_eta(
    source_map: Mapping[str, Any] | None,
    *,
    now_ts: float,
    default_source: str,
) -> tuple[int | None, str, str]:
    if not isinstance(source_map, Mapping):
        return None, "", ""
    explicit_src = _normalize_eta_source(
        source_map.get("eta_source")
        or source_map.get("nav_source")
        or source_map.get("provider")
        or source_map.get("source")
    )
    # Realtime nav fields take priority within the same dict too.
    rt_minutes = _finite_float(
        source_map.get("realtime_eta_minutes")
        if source_map.get("realtime_eta_minutes") is not None
        else source_map.get("nav_eta_minutes")
    )
    if rt_minutes is not None and rt_minutes >= 0:
        eta_min = max(0, int(round(rt_minutes)))
        eta_ts = _parse_timestamp(source_map.get("realtime_eta_at") or source_map.get("eta_at"))
        if eta_ts is None:
            eta_ts = now_ts + eta_min * 60.0
        src = explicit_src if explicit_src in _REALTIME_ETA_SOURCES else "realtime_nav"
        return eta_min, _format_iso_utc(eta_ts), src

    raw_minutes = _finite_float(source_map.get("eta_minutes"))
    raw_eta_at = _parse_timestamp(
        source_map.get("eta_at")
        or source_map.get("arrival_at")
        or source_map.get("estimated_arrival_at")
    )
    if raw_minutes is not None and raw_minutes >= 0:
        eta_min = max(0, int(round(raw_minutes)))
        eta_ts = raw_eta_at if raw_eta_at is not None else (now_ts + eta_min * 60.0)
        return eta_min, _format_iso_utc(eta_ts), explicit_src or default_source
    if raw_eta_at is not None:
        eta_min = max(0, int(round((raw_eta_at - now_ts) / 60.0)))
        return eta_min, _format_iso_utc(raw_eta_at), explicit_src or default_source
    return None, "", ""


def _compute_progress(
    device_travel: Mapping[str, Any] | None,
    trip_plan: Mapping[str, Any] | None,
    *,
    now_ts: float,
    eta_ts: float | None,
) -> float | None:
    for candidate in (device_travel, trip_plan):
        if not isinstance(candidate, Mapping):
            continue
        pct = _finite_float(
            candidate.get("progress_pct")
            if candidate.get("progress_pct") is not None
            else candidate.get("progress_percent")
        )
        if pct is None and candidate.get("progress") is not None:
            raw_prog = _finite_float(candidate.get("progress"))
            if raw_prog is not None:
                pct = raw_prog * 100.0 if 0.0 <= raw_prog <= 1.0 else raw_prog
        if pct is not None:
            return round(max(0.0, min(100.0, pct)), 1)
        total_km = _finite_float(candidate.get("total_distance_km"))
        covered_km = _finite_float(candidate.get("covered_distance_km"))
        if total_km is not None and total_km > 0 and covered_km is not None and covered_km >= 0:
            return round(max(0.0, min(100.0, (covered_km / total_km) * 100.0)), 1)
        started_ts = _parse_timestamp(candidate.get("started_at") or candidate.get("departure_at"))
        target_eta = eta_ts or _parse_timestamp(candidate.get("eta_at") or candidate.get("arrival_at"))
        if started_ts is not None and target_eta is not None and target_eta > started_ts and now_ts >= started_ts:
            ratio = (now_ts - started_ts) / (target_eta - started_ts)
            return round(max(0.0, min(100.0, ratio * 100.0)), 1)
    return None


def fuse_travel_context(
    device_travel: Mapping[str, Any] | None = None,
    trip_plan: Mapping[str, Any] | None = None,
    wifi_anchor: Any = None,
    *,
    now: Any = None,
) -> dict[str, Any]:
    """Produce a deduplicated, standardized travel payload fusing live nav & trip plans.

    Exact output keys:
        ``active``, ``current_phase``, ``mode``, ``mode_label``, ``destination``,
        ``eta_minutes``, ``eta_at``, ``progress_pct``, ``eta_source``, ``wifi_anchor``.
    """
    now_ts = _parse_timestamp(now)
    if now_ts is None:
        now_ts = datetime.now(timezone.utc).timestamp()

    dev = device_travel if isinstance(device_travel, Mapping) else {}
    plan = trip_plan if isinstance(trip_plan, Mapping) else {}
    anchor = _normalize_wifi_anchor(
        wifi_anchor if wifi_anchor is not None else dev.get("wifi_anchor")
    )

    dev_eta_min, dev_eta_at, dev_eta_src = _extract_eta(dev, now_ts=now_ts, default_source="device_live")
    plan_eta_min, plan_eta_at, plan_eta_src = _extract_eta(plan, now_ts=now_ts, default_source="trip_plan")

    has_realtime_nav = bool(
        dev.get("realtime_nav") is True
        or (dev_eta_min is not None and dev_eta_src in _REALTIME_ETA_SOURCES)
    )
    dev_phase = _clean_text(dev.get("current_phase") or dev.get("phase") or dev.get("status"), 32).lower()
    dev_active = bool(
        dev.get("active") is True
        or dev_phase in {
            "departing",
            "departed",
            "en_route",
            "commuting",
            "in_transit",
            "in_flight",
            "airport",
            "arriving",
            "navigating",
        }
        or (has_realtime_nav and dev.get("active") is not False)
    )

    # Stationary Wi-Fi anchor suppresses GPS drift unless explicit realtime navigation overrides it.
    if anchor is not None and anchor.get("anchored") is True and not has_realtime_nav:
        return {
            "active": False,
            "current_phase": "anchored",
            "mode": "",
            "mode_label": "",
            "destination": "",
            "eta_minutes": None,
            "eta_at": "",
            "progress_pct": None,
            "eta_source": "none",
            "wifi_anchor": anchor,
        }

    # Evaluate trip plan with +/-2h & >=5km departure anti-false-positive gate when needed.
    plan_active = False
    plan_status = _clean_text(plan.get("status"), 24).lower() if plan else ""
    plan_closed = bool(
        plan.get("cancelled") is True
        or plan.get("completed") is True
        or plan_status in {"cancelled", "completed"}
    ) if plan else True
    if plan and not plan_closed:
        dep_at = plan.get("departure_at") or plan.get("depart_at") or plan.get("start_at")
        dist_km = _finite_float(
            dev.get("distance_km")
            if dev.get("distance_km") is not None
            else (dev.get("displacement_km") if dev.get("displacement_km") is not None else plan.get("distance_km"))
        )
        if dep_at is not None and dist_km is not None:
            gate = check_departure_gate(now_ts, dep_at, dist_km)
            plan_active = gate["allowed"]
        elif dep_at is not None:
            # Time window still protects against far-future plans when distance is unavailable.
            dep_ts = _parse_timestamp(dep_at)
            plan_active = bool(
                (plan.get("active") is True or plan_status in {"planned", "in_transit", "active", "boarding", "departing"})
                and dep_ts is not None
                and abs(now_ts - dep_ts) <= DEPARTURE_WINDOW_SECONDS
            )
        else:
            plan_active = bool(
                plan.get("active") is True
                or plan_status in {"in_transit", "active", "en_route", "departing", "boarding"}
            )

    active = bool(dev_active or plan_active)
    if not active:
        phase = "arrived" if dev_phase == "arrived" else "idle"
        return {
            "active": False,
            "current_phase": phase,
            "mode": "",
            "mode_label": "",
            "destination": "",
            "eta_minutes": None,
            "eta_at": "",
            "progress_pct": None,
            "eta_source": "none",
            "wifi_anchor": anchor,
        }

    # Fuse ETA: realtime navigation (e.g., AMap/Didi) strictly beats planned ETA.
    if dev_eta_min is not None and (dev_eta_src in _REALTIME_ETA_SOURCES or plan_eta_min is None):
        eta_minutes, eta_at, eta_source = dev_eta_min, dev_eta_at, dev_eta_src or "realtime_nav"
    elif plan_eta_min is not None:
        eta_minutes, eta_at, eta_source = plan_eta_min, plan_eta_at, plan_eta_src or "trip_plan"
    else:
        eta_minutes, eta_at, eta_source = None, "", "none"

    mode, mode_label = _normalize_mode(
        dev.get("mode") or plan.get("mode") or plan.get("transport_mode"),
        dev.get("mode_label") or plan.get("mode_label"),
    )
    destination = _clean_text(
        dev.get("destination")
        or dev.get("dest_name")
        or dev.get("dest_city")
        or plan.get("destination")
        or plan.get("dest_city")
        or plan.get("to_station")
        or plan.get("arrival_city"),
        80,
    )
    eta_ts = _parse_timestamp(eta_at)
    progress_pct = _compute_progress(dev, plan, now_ts=now_ts, eta_ts=eta_ts)

    if dev_phase in {"departing", "en_route", "arriving", "arrived"}:
        phase = dev_phase
    elif dev_phase in {"departed", "airport"}:
        phase = "arriving" if (eta_minutes is not None and eta_minutes <= 5) else "departing"
    elif dev_phase in {"commuting", "in_transit", "in_flight", "navigating"}:
        phase = "arriving" if (eta_minutes is not None and eta_minutes <= 5) else "en_route"
    elif eta_minutes is not None and eta_minutes <= 5:
        phase = "arriving"
    elif progress_pct is not None and progress_pct <= 5.0:
        phase = "departing"
    else:
        phase = "en_route"

    return {
        "active": True,
        "current_phase": phase,
        "mode": mode,
        "mode_label": mode_label,
        "destination": destination,
        "eta_minutes": eta_minutes,
        "eta_at": eta_at,
        "progress_pct": progress_pct,
        "eta_source": eta_source,
        "wifi_anchor": anchor,
    }


def format_travel_prompt_summary(fused: Mapping[str, Any] | None) -> str:
    """Build one compact, deduplicated summary string; returns empty string when idle."""
    if not isinstance(fused, Mapping) or fused.get("active") is not True:
        return ""
    parts: list[str] = []
    mode_label = _clean_text(fused.get("mode_label"), 24)
    destination = _clean_text(fused.get("destination"), 60)
    if mode_label and destination:
        parts.append(f"正在{mode_label}前往{destination}")
    elif destination:
        parts.append(f"正在前往{destination}")
    elif mode_label:
        parts.append(f"正在{mode_label}中")
    else:
        parts.append("正在出行途中")
    eta_minutes = fused.get("eta_minutes")
    if isinstance(eta_minutes, int) and not isinstance(eta_minutes, bool) and eta_minutes >= 0:
        parts.append(f"预计约 {eta_minutes} 分钟到达")
    progress_pct = _finite_float(fused.get("progress_pct"))
    if progress_pct is not None and 0.0 < progress_pct < 100.0:
        parts.append(f"进度 {int(round(progress_pct))}%")
    return "，".join(parts)


class TravelFusionEngine:
    """Facade combining travel cadence, departure gating, context fusion, and event emission."""

    def __init__(self, *, extension_bus: Any = None):
        self.extension_bus = extension_bus

    @staticmethod
    def resolve_travel_cadence(reaction_mode: Any = None, proactive_travel_mode: Any = None) -> str:
        return resolve_travel_cadence(reaction_mode=reaction_mode, proactive_travel_mode=proactive_travel_mode)

    @staticmethod
    def check_departure_gate(
        now: Any,
        departure_at: Any,
        distance_km: Any,
        *,
        window_seconds: float = DEPARTURE_WINDOW_SECONDS,
        min_distance_km: float = DEPARTURE_MIN_DISTANCE_KM,
    ) -> dict[str, Any]:
        return check_departure_gate(
            now,
            departure_at,
            distance_km,
            window_seconds=window_seconds,
            min_distance_km=min_distance_km,
        )

    @staticmethod
    def fuse_travel_context(
        device_travel: Mapping[str, Any] | None = None,
        trip_plan: Mapping[str, Any] | None = None,
        wifi_anchor: Any = None,
        *,
        now: Any = None,
    ) -> dict[str, Any]:
        return fuse_travel_context(
            device_travel=device_travel,
            trip_plan=trip_plan,
            wifi_anchor=wifi_anchor,
            now=now,
        )

    @staticmethod
    def format_prompt_summary(fused: Mapping[str, Any] | None) -> str:
        return format_travel_prompt_summary(fused)

    def build_device_context_payload(
        self,
        user_id: str,
        *,
        device_travel: Mapping[str, Any] | None = None,
        trip_plan: Mapping[str, Any] | None = None,
        wifi_anchor: Any = None,
        location: Mapping[str, Any] | None = None,
        device: Mapping[str, Any] | None = None,
        activity: Mapping[str, Any] | None = None,
        health: Mapping[str, Any] | None = None,
        telemetry: Mapping[str, Any] | None = None,
        now: Any = None,
    ) -> dict[str, Any]:
        fused = self.fuse_travel_context(
            device_travel=device_travel,
            trip_plan=trip_plan,
            wifi_anchor=wifi_anchor,
            now=now,
        )
        now_ts = _parse_timestamp(now) or datetime.now(timezone.utc).timestamp()
        payload: dict[str, Any] = {
            "user_id": _clean_text(user_id, 120),
            "travel": fused,
            "updated_at": _format_iso_utc(now_ts),
        }
        if isinstance(location, Mapping) and location:
            payload["location"] = dict(location)
        if isinstance(device, Mapping) and device:
            payload["device"] = dict(device)
        if isinstance(activity, Mapping) and activity:
            payload["activity"] = dict(activity)
        if isinstance(health, Mapping) and health:
            payload["health"] = dict(health)
        if isinstance(telemetry, Mapping) and telemetry:
            payload["telemetry"] = dict(telemetry)
        return payload

    async def update_and_emit(
        self,
        user_id: str,
        *,
        device_travel: Mapping[str, Any] | None = None,
        trip_plan: Mapping[str, Any] | None = None,
        wifi_anchor: Any = None,
        location: Mapping[str, Any] | None = None,
        device: Mapping[str, Any] | None = None,
        activity: Mapping[str, Any] | None = None,
        health: Mapping[str, Any] | None = None,
        telemetry: Mapping[str, Any] | None = None,
        now: Any = None,
        extension_bus: Any = None,
    ) -> dict[str, Any]:
        payload = self.build_device_context_payload(
            user_id,
            device_travel=device_travel,
            trip_plan=trip_plan,
            wifi_anchor=wifi_anchor,
            location=location,
            device=device,
            activity=activity,
            health=health,
            telemetry=telemetry,
            now=now,
        )
        bus = extension_bus if extension_bus is not None else self.extension_bus
        if bus is not None and callable(getattr(bus, "emit_event", None)):
            await bus.emit_event("device.context_updated", payload)
        return payload["travel"]

    def emit_nowait(
        self,
        user_id: str,
        *,
        device_travel: Mapping[str, Any] | None = None,
        trip_plan: Mapping[str, Any] | None = None,
        wifi_anchor: Any = None,
        location: Mapping[str, Any] | None = None,
        device: Mapping[str, Any] | None = None,
        activity: Mapping[str, Any] | None = None,
        health: Mapping[str, Any] | None = None,
        telemetry: Mapping[str, Any] | None = None,
        now: Any = None,
        extension_bus: Any = None,
    ) -> dict[str, Any]:
        bus = extension_bus if extension_bus is not None else self.extension_bus
        if bus is None or not getattr(getattr(bus, "events", None), "has_subscribers", lambda _t: False)("device.context_updated"):
            return self.fuse_travel_context(
                device_travel=device_travel,
                trip_plan=trip_plan,
                wifi_anchor=wifi_anchor,
                now=now,
            )
        payload = self.build_device_context_payload(
            user_id,
            device_travel=device_travel,
            trip_plan=trip_plan,
            wifi_anchor=wifi_anchor,
            location=location,
            device=device,
            activity=activity,
            health=health,
            telemetry=telemetry,
            now=now,
        )
        emitter = getattr(bus, "emit_event_nowait", None)
        if callable(emitter):
            emitter("device.context_updated", payload)
        return payload["travel"]


__all__ = [
    "DEPARTURE_MIN_DISTANCE_KM",
    "DEPARTURE_WINDOW_SECONDS",
    "TRAVEL_CADENCE_MODES",
    "TravelFusionEngine",
    "check_departure_gate",
    "format_travel_prompt_summary",
    "fuse_travel_context",
    "resolve_travel_cadence",
]
