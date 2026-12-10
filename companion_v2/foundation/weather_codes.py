"""Severity levels for current-weather codes used by Open-Meteo and QWeather."""

_ADVERSE_CODES = {
    0: (0, 1, 2, 3),
    1: (45, 48, 51, 53, 61, 71, 77, 80, 85),
    2: (55, 56, 63, 73, 81, 86),
    3: (57, 65, 66, 67, 75, 82, 95, 96, 99),
}
_LEVEL_BY_CODE = {code: level for level, codes in _ADVERSE_CODES.items() for code in codes}


def wmo_adverse_level(code: int | None) -> int | None:
    """Return the severity from 0 to 3, or no severity for an unknown code."""
    return _LEVEL_BY_CODE.get(code) if type(code) is int else None
