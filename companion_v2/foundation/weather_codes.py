"""Authoritative WMO weather code normalization and adverse severity levels.

All ecosystem services communicate weather state via standard WMO integer codes
(0..99) plus a numeric ``adverse_level`` (0..3). Localized condition strings are
for UI presentation only and are never reverse-parsed.
"""

from __future__ import annotations

from typing import Any, Mapping


# Standard WMO weather interpretation codes -> adverse severity (0..3).
# 0: dry/clear/cloudy, 1: mild fog/drizzle/light rain or snow,
# 2: moderate precipitation/showers, 3: severe heavy rain/freezing rain/snow/thunderstorm.
_WMO_ADVERSE_LEVEL: dict[int, int] = {
    0: 0, 1: 0, 2: 0, 3: 0,
    45: 1, 48: 1,
    51: 1, 53: 1, 55: 2, 56: 2, 57: 3,
    61: 1, 63: 2, 65: 3, 66: 3, 67: 3,
    71: 1, 73: 2, 75: 3, 77: 1,
    80: 1, 81: 2, 82: 3,
    85: 1, 86: 2,
    95: 3, 96: 3, 99: 3,
}

_WMO_CONDITION_GROUP: dict[int, str] = {
    0: "clear",
    1: "clear",
    2: "partly_cloudy",
    3: "cloudy",
    45: "fog",
    48: "fog",
    51: "rain", 53: "rain", 55: "rain", 56: "rain", 57: "rain",
    61: "rain", 63: "rain", 65: "rain", 66: "rain", 67: "rain",
    71: "snow", 73: "snow", 75: "snow", 77: "snow",
    80: "rain", 81: "rain", 82: "rain",
    85: "snow", 86: "snow",
    95: "storm", 96: "storm", 99: "storm",
}


def normalize_wmo_weather_code(value: Any) -> int | None:
    """Return a validated WMO integer code in 0..99, or ``None`` if invalid."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 <= value <= 99 else None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            parsed = int(stripped)
            return parsed if 0 <= parsed <= 99 else None
    return None


def wmo_adverse_level(weather_code: Any) -> int:
    """Map a WMO weather code (0..99) to deterministic adverse severity ``0..3``."""
    code = normalize_wmo_weather_code(weather_code)
    if code is None:
        return 0
    if code in _WMO_ADVERSE_LEVEL:
        return _WMO_ADVERSE_LEVEL[code]
    # Standard WMO decade ranges for codes outside the Open-Meteo subset.
    if code <= 19:
        return 0
    if code <= 29:
        return 1
    if code <= 39:
        return 2  # duststorm / sandstorm / blowing snow
    if code <= 49:
        return 1  # fog
    if code <= 59:
        return 1 if code < 55 else 2  # drizzle
    if code <= 69:
        return 3 if code >= 65 else (2 if code >= 62 else 1)  # rain / freezing rain
    if code <= 79:
        return 3 if code >= 75 else (2 if code >= 72 else 1)  # snow
    if code <= 89:
        return 3 if code in (82, 84, 86, 88, 89) else (2 if code in (81, 83, 87) else 1)
    return 3  # 90..99 thunderstorm / hail / squall


def wmo_condition_group(weather_code: Any) -> str:
    """Return a canonical English sky group strictly from WMO integer code."""
    code = normalize_wmo_weather_code(weather_code)
    if code is None:
        return "unknown"
    if code in _WMO_CONDITION_GROUP:
        return _WMO_CONDITION_GROUP[code]
    if code <= 1:
        return "clear"
    if code == 2:
        return "partly_cloudy"
    if code <= 19:
        return "cloudy"
    if code <= 49:
        return "fog"
    if code <= 69 or 80 <= code <= 84:
        return "rain"
    if code <= 79 or 85 <= code <= 89:
        return "snow"
    return "storm"


def weather_projection_fields(
    weather_code: Any,
    *,
    code: Any = None,
) -> dict[str, Any]:
    """Build canonical WMO ``weather_code``, English ``code``, and ``adverse_level`` fields.

    Reusable across weather materials, tool payloads, and snapshot projections without
    ever reverse-parsing localized condition text.
    """
    normalized = normalize_wmo_weather_code(weather_code)
    canonical_code = str(code).strip() if isinstance(code, str) and code.strip() else None
    if normalized is not None:
        english_code = canonical_code or wmo_condition_group(normalized)
        return {
            "weather_code": normalized,
            "code": english_code,
            "adverse_level": wmo_adverse_level(normalized),
        }
    return {
        "weather_code": None,
        "code": canonical_code,
        "adverse_level": 0,
    }


def normalize_weather_metadata(payload: Mapping[str, Any] | None) -> dict[str, Any]:
    """Attach authoritative ``weather_code``, English ``code``, ``adverse_level`` (0..3), and ``condition_group``.

    Never guesses weather semantics from localized display text.
    """
    if not isinstance(payload, Mapping):
        return {}
    result = dict(payload)
    code = normalize_wmo_weather_code(result.get("weather_code"))
    if code is not None:
        group = wmo_condition_group(code)
        result["weather_code"] = code
        result["adverse_level"] = wmo_adverse_level(code)
        result["condition_group"] = group
        result["code"] = group
    else:
        raw_level = result.get("adverse_level")
        if isinstance(raw_level, int) and not isinstance(raw_level, bool) and 0 <= raw_level <= 3:
            result["adverse_level"] = raw_level
        else:
            result["adverse_level"] = 0
        group = str(result.get("condition_group") or "unknown").strip() or "unknown"
        result.setdefault("condition_group", group)
        result.setdefault("code", group)
    return result
