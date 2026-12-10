"""Severity levels and canonical English codes for WMO weather codes."""

from __future__ import annotations

from typing import Any, Mapping

_ADVERSE_CODES = {
    0: (0, 1, 2, 3),
    1: (45, 48, 51, 53, 61, 71, 77, 80, 85),
    2: (55, 56, 63, 73, 81, 86),
    3: (57, 65, 66, 67, 75, 82, 95, 96, 99),
}
_LEVEL_BY_CODE = {code: level for level, codes in _ADVERSE_CODES.items() for code in codes}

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


def wmo_adverse_level(code: int | None) -> int | None:
    """Return the severity from 0 to 3, or no severity for an unknown code."""
    return _LEVEL_BY_CODE.get(code) if type(code) is int else None


def _adverse_level_for_projection(code: int) -> int:
    known = _LEVEL_BY_CODE.get(code)
    if known is not None:
        return known
    if code <= 19:
        return 0
    if code <= 29:
        return 1
    if code <= 39:
        return 2
    if code <= 49:
        return 1
    if code <= 59:
        return 1 if code < 55 else 2
    if code <= 69:
        return 3 if code >= 65 else (2 if code >= 62 else 1)
    if code <= 79:
        return 3 if code >= 75 else (2 if code >= 72 else 1)
    if code <= 89:
        return 3 if code in (82, 84, 86, 88, 89) else (2 if code in (81, 83, 87) else 1)
    return 3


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
            "adverse_level": _adverse_level_for_projection(normalized),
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
        result["adverse_level"] = _adverse_level_for_projection(code)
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

