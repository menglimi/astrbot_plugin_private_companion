"""Current weather as a bounded, explicitly located planning observation."""

from datetime import timedelta, timezone
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from companion_v2.proactive.external_materials import WeatherSnapshot
from .planning_config import WEATHER_MAX_AGE_MINUTES


# The structural ceiling. An operator may narrow the freshness window per window,
# but never widen it past this, so `max_age` can only ever be the smaller of the two.
MAX_AGE = timedelta(minutes=WEATHER_MAX_AGE_MINUTES)
FUTURE_TOLERANCE = timedelta(minutes=5)
SUPPORTED_PROVIDERS = frozenset({"open-meteo", "qweather"})
_CLEAR_SKY_CODES = frozenset({0, 1})
_CLEAR_SKY_CONDITIONS = frozenset({"晴", "晴朗", "晴天", "clear", "sunny"})
FOLLOW_USER_NIGHT_WEATHER_NOTE = (
    "同频陪伴模式：当前角色处于夜间，此天气仅提供气象条件（晴夜/阴/雨/雪/气温/风力），"
    "请勿描写阳光、午后日光或白昼天色。"
)


def _resolve_zone(name):
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        return ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return None


def _is_clear_sky(snapshot: WeatherSnapshot) -> bool:
    if snapshot.weather_code in _CLEAR_SKY_CODES:
        return True
    if str(getattr(snapshot, "code", "") or "").strip().lower() == "clear":
        return True
    cleaned = str(snapshot.condition or "").strip().lower()
    return cleaned in _CLEAR_SKY_CONDITIONS


def planning_weather_material(
    snapshot,
    location,
    at,
    *,
    max_age=MAX_AGE,
    worldview_note=None,
    effective_tz=None,
    timezone_mode=None,
):
    if (type(snapshot) is not WeatherSnapshot or snapshot.provider not in SUPPORTED_PROVIDERS
            or snapshot.location != location.name or snapshot.observed_at.tzinfo is None
            or type(max_age) is not timedelta or not timedelta(0) < max_age <= MAX_AGE
            or not -FUTURE_TOLERANCE <= at - snapshot.observed_at <= max_age
            or not math.isfinite(snapshot.temperature_c) or len(snapshot.condition) > 64):
        return None
    target_zone = _resolve_zone(effective_tz)
    observed = snapshot.observed_at.astimezone(target_zone) if target_zone is not None else snapshot.observed_at
    valid_until = snapshot.observed_at + max_age
    if target_zone is not None:
        valid_until = (snapshot.observed_at.astimezone(timezone.utc) + max_age).astimezone(target_zone)
    material = {
        "basis": "external_current_observation",
        "provider": snapshot.provider,
        "role_location": location.name,
        "observed_at": observed.isoformat(),
        "valid_until": valid_until.isoformat(),
        "condition": snapshot.condition,
        "temperature_c": snapshot.temperature_c,
        "humidity_pct": snapshot.humidity_pct,
        "wind_kph": snapshot.wind_kph,
    }
    if snapshot.weather_code is not None:
        material["weather_code"] = snapshot.weather_code
    if snapshot.code:
        material["code"] = snapshot.code
    if snapshot.adverse_level is not None:
        material["adverse_level"] = snapshot.adverse_level
    if timezone_mode == "follow_user" and target_zone is not None:
        local_at = at.astimezone(target_zone)
        if local_at.hour >= 19 or local_at.hour < 6:
            material["local_daylight"] = "night"
            if _is_clear_sky(snapshot):
                material["sky_at_local_time"] = "晴夜"
            material["weather_scope_note"] = FOLLOW_USER_NIGHT_WEATHER_NOTE
    if isinstance(worldview_note, str) and worldview_note.strip():
        material["worldview_grounding"] = worldview_note.strip()[:360]
    return material
