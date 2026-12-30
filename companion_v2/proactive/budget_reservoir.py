"""Pure-domain time-of-day proactive budget reservoir.

Splits the local day into three balanced windows (Morning / Afternoon / Evening)
with dynamic pool reservation and forward rollover so morning chatter never
depletes the daily quota before the evening golden window (e.g. 18:00-24:00).

Pure domain module: strictly zero AstrBot host imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import normalize_utc


RESERVOIR_WINDOWS: tuple[tuple[str, str, int, int, float], ...] = (
    ("morning", "早间池", 0, 12, 0.30),
    ("afternoon", "午后池", 12, 18, 0.35),
    ("evening", "晚间黄金池", 18, 24, 0.35),
)
RESERVOIR_WINDOW_IDS: tuple[str, ...] = tuple(item[0] for item in RESERVOIR_WINDOWS)
# Enforce sub-day window clamping once daily_limit >= 4; tiny quotas (<= 3/day)
# pass through cleanly so conservative low-quota configurations never starve.
RESERVOIR_MIN_DAILY_LIMIT = 4
# In ``custom`` preset, very short intervals (< 30m) indicate explicit rapid
# user pacing where sub-day reservoir clamping should stay passthrough.
CUSTOM_RESERVOIR_MIN_INTERVAL_SECONDS = 1800


def reservoir_active_for(preferences) -> tuple[bool, str]:
    """Determine whether sub-day reservoir clamping should be enforced for ``preferences``.

    Named daily companion presets (``live``, ``high_private``, ``balanced``, ``low``)
    always enable the three-window reservoir when ``max_contacts_24h >= 4``.
    ``custom`` enables it for normal daily intervals (``>= 30m``) and passes
    through cleanly for explicit rapid custom intervals (``< 30m``) so legacy
    rapid-cadence configurations are never unexpectedly throttled.
    """
    values = getattr(preferences, "values", {}) or {}
    limit = max(0, int(values.get("max_contacts_24h", 0) or 0))
    if limit < RESERVOIR_MIN_DAILY_LIMIT:
        return False, "small_quota_passthrough"
    preset = str(values.get("proactive_intensity_preset") or "custom").strip().lower()
    if preset == "off":
        return False, "preset_off_passthrough"
    if preset == "custom":
        interval_sec = int(values.get("interval_seconds", 3600) or 0)
        if interval_sec < CUSTOM_RESERVOIR_MIN_INTERVAL_SECONDS:
            return False, "custom_fast_cadence_passthrough"
    return True, "available"


def safe_zoneinfo(timezone_name: Any) -> ZoneInfo | timezone:
    """Resolve an IANA timezone name with safe UTC fallback for invalid values."""
    try:
        return ZoneInfo(str(timezone_name or "UTC"))
    except Exception:
        return timezone.utc


def next_local_day_start_utc(at: datetime, timezone_name: str) -> datetime:
    """Return the exact UTC instant when the next local day begins (00:00)."""
    zone = safe_zoneinfo(timezone_name)
    local = normalize_utc(at, field="reservoir time").astimezone(zone)
    nxt = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tzinfo=zone)
    return nxt.astimezone(timezone.utc)


def window_id_for_hour(hour: int) -> str:
    """Map local hour ``0..23`` to ``morning`` | ``afternoon`` | ``evening``."""
    h = int(hour) % 24
    if h < 12:
        return "morning"
    if h < 18:
        return "afternoon"
    return "evening"


def next_window_start_utc(at: datetime, timezone_name: str) -> datetime:
    """Return the exact UTC instant when the next local reservoir window opens."""
    zone = safe_zoneinfo(timezone_name)
    local = normalize_utc(at, field="reservoir time").astimezone(zone)
    if local.hour < 12:
        nxt = datetime.combine(local.date(), time(12, 0), tzinfo=zone)
    elif local.hour < 18:
        nxt = datetime.combine(local.date(), time(18, 0), tzinfo=zone)
    else:
        nxt = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tzinfo=zone)
    return nxt.astimezone(timezone.utc)


def allocate_reservoir_pools(daily_limit: int) -> dict[str, int]:
    """Deterministically partition ``daily_limit`` into morning/afternoon/evening pools.

    Guarantees ``sum(pools.values()) == daily_limit`` and protects the evening
    golden window (``>= 33%`` share) whenever ``daily_limit >= 3``.
    """
    limit = max(0, int(daily_limit or 0))
    if limit == 0:
        return {"morning": 0, "afternoon": 0, "evening": 0}
    if limit == 1:
        return {"morning": 0, "afternoon": 0, "evening": 1}
    if limit == 2:
        return {"morning": 1, "afternoon": 0, "evening": 1}
    evening = max(1, min(limit - 2, int(limit * 0.35 + 0.6)))
    morning = max(1, min(limit - evening - 1, int(limit * 0.30 + 0.5)))
    afternoon = limit - morning - evening
    return {"morning": morning, "afternoon": afternoon, "evening": evening}


@dataclass(frozen=True)
class ReservoirWindowState:
    window_id: str
    label: str
    start_hour: int
    end_hour: int
    allocated: int
    rollover_in: int
    prior_overspend: int
    effective_cap: int
    cumulative_cap: int
    used: int
    remaining: int
    held_for_later: int
    active: bool
    status: str  # "completed" | "active" | "reserved" | "capped" | "passthrough"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.window_id,
            "label": self.label,
            "hours": f"{self.start_hour:02d}:00-{self.end_hour:02d}:00",
            "start_hour": self.start_hour,
            "end_hour": self.end_hour,
            "allocated": self.allocated,
            "rollover_in": self.rollover_in,
            "prior_overspend": self.prior_overspend,
            "effective_cap": self.effective_cap,
            "cumulative_cap": self.cumulative_cap,
            "used": self.used,
            "remaining": self.remaining,
            "held_for_later": self.held_for_later,
            "active": self.active,
            "status": self.status,
        }


@dataclass(frozen=True)
class ReservoirSnapshot:
    enforced: bool
    daily_limit: int
    daily_used: int
    daily_delivered: int
    daily_unresolved: int
    daily_remaining: int
    active_window: str
    allowed: bool
    reason: str
    next_window_at: datetime | None
    local_date: str
    local_time: str
    timezone: str
    windows: tuple[ReservoirWindowState, ...]

    def window(self, window_id: str) -> ReservoirWindowState:
        for item in self.windows:
            if item.window_id == window_id:
                return item
        raise KeyError(window_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enforced": self.enforced,
            "daily_limit": self.daily_limit,
            "daily_used": self.daily_used,
            "daily_delivered": self.daily_delivered,
            "daily_unresolved": self.daily_unresolved,
            "daily_remaining": self.daily_remaining,
            "active_window": self.active_window,
            "allowed": self.allowed,
            "reason": self.reason,
            "next_window_at": stamp(self.next_window_at) if self.next_window_at is not None else None,
            "local_date": self.local_date,
            "local_time": self.local_time,
            "timezone": self.timezone,
            "windows": [item.to_dict() for item in self.windows],
        }


def evaluate_reservoir(
    daily_limit: int,
    window_used: Mapping[str, int],
    *,
    at: datetime,
    timezone_name: str = "UTC",
    delivered: int | None = None,
    unresolved: int = 0,
    enforced_override: bool | None = None,
    passthrough_reason: str = "small_quota_passthrough",
) -> ReservoirSnapshot:
    """Evaluate three-window budget reservoir with dynamic forward rollover."""
    now_utc = normalize_utc(at, field="reservoir evaluation time")
    zone = safe_zoneinfo(timezone_name)
    local = now_utc.astimezone(zone)
    active_id = window_id_for_hour(local.hour)
    active_index = RESERVOIR_WINDOW_IDS.index(active_id)

    limit = max(0, int(daily_limit or 0))
    enforced = (limit >= RESERVOIR_MIN_DAILY_LIMIT) if enforced_override is None else (
        bool(enforced_override) and limit >= RESERVOIR_MIN_DAILY_LIMIT
    )
    pools = allocate_reservoir_pools(limit)

    u_m = max(0, int(window_used.get("morning", 0) or 0))
    u_a = max(0, int(window_used.get("afternoon", 0) or 0))
    u_e = max(0, int(window_used.get("evening", 0) or 0))
    total_used = u_m + u_a + u_e
    delivered_count = max(0, int(total_used if delivered is None else delivered))
    unresolved_count = max(0, int(unresolved or 0))
    daily_remaining = max(0, limit - total_used)

    used_by_id = {"morning": u_m, "afternoon": u_a, "evening": u_e}
    windows: list[ReservoirWindowState] = []
    prior_alloc = 0
    prior_used = 0
    for idx, (wid, label, start_h, end_h, _ratio) in enumerate(RESERVOIR_WINDOWS):
        alloc = pools[wid]
        used = used_by_id[wid]
        cum_cap = prior_alloc + alloc
        if enforced:
            rollover_in = max(0, prior_alloc - prior_used)
            prior_overspend = max(0, prior_used - prior_alloc)
            # Adjust effective_cap for prior exempt overspend so effective_cap - used == remaining.
            effective_cap = max(0, min(limit - prior_used, cum_cap - prior_used))
            cum_used = prior_used + used
            remaining = max(0, min(daily_remaining, cum_cap - cum_used))
            held_for_later = max(0, limit - cum_cap)
        else:
            rollover_in = 0
            prior_overspend = 0
            effective_cap = max(0, limit - prior_used)
            remaining = daily_remaining
            held_for_later = 0

        is_active = wid == active_id
        if not enforced:
            status = "passthrough" if is_active else ("completed" if idx < active_index else "reserved")
        elif idx < active_index:
            status = "completed"
        elif idx > active_index:
            status = "reserved"
        else:
            status = "capped" if remaining <= 0 else "active"

        windows.append(
            ReservoirWindowState(
                window_id=wid,
                label=label,
                start_hour=start_h,
                end_hour=end_h,
                allocated=alloc,
                rollover_in=rollover_in,
                prior_overspend=prior_overspend,
                effective_cap=effective_cap,
                cumulative_cap=cum_cap if enforced else limit,
                used=used,
                remaining=remaining,
                held_for_later=held_for_later,
                active=is_active,
                status=status,
            )
        )
        prior_alloc = cum_cap
        prior_used += used

    active_state = windows[active_index]
    if limit <= 0 or total_used >= limit:
        allowed = False
        reason = "daily_limit_exhausted"
        next_at = next_local_day_start_utc(now_utc, timezone_name)
    elif not enforced:
        allowed = True
        reason = passthrough_reason
        next_at = None
    elif active_state.remaining <= 0:
        allowed = False
        reason = "window_reservoir_held_for_later"
        next_at = next_window_start_utc(now_utc, timezone_name)
    else:
        allowed = True
        reason = "available"
        next_at = None

    return ReservoirSnapshot(
        enforced=enforced,
        daily_limit=limit,
        daily_used=total_used,
        daily_delivered=delivered_count,
        daily_unresolved=unresolved_count,
        daily_remaining=daily_remaining,
        active_window=active_id,
        allowed=allowed,
        reason=reason,
        next_window_at=next_at,
        local_date=local.date().isoformat(),
        local_time=local.strftime("%H:%M"),
        timezone=timezone_name,
        windows=tuple(windows),
    )
