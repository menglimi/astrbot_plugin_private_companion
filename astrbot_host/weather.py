"""Fixed Open-Meteo current-weather adapter for explicit role coordinates."""

import json
from datetime import datetime, timezone

import aiohttp

from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.proactive.external_materials import parse_weather_response


ENDPOINT = "https://api.open-meteo.com/v1/forecast"
GEOCODING_ENDPOINT = "https://geocoding-api.open-meteo.com/v1/search"
MAX_RESPONSE_BYTES = 16384
_GEOCODING_COUNT = 10
_ADMIN_FEATURE_RANK = {
    "PPLC": 0,
    "PCLS": 0,
    "PPLA": 1,
    "PPLA2": 2,
    "PPLA3": 3,
    "PPLA4": 4,
    "PPL": 5,
}
_MAJOR_FEATURE_CODES = frozenset({"PPLC", "PCLS", "PPLA", "PPLA2"})
_ADMIN_SUFFIXES = ("市", "省", "区", "县", "镇", "乡", "村", "州", "旗", "盟")
CONDITIONS = {
    0: "晴", 1: "大部晴朗", 2: "局部多云", 3: "阴", 45: "雾", 48: "雾凇",
    51: "小毛毛雨", 53: "毛毛雨", 55: "强毛毛雨", 56: "冻毛毛雨", 57: "强冻毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "强冻雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "小阵雨", 81: "阵雨", 82: "强阵雨", 85: "小阵雪", 86: "强阵雪",
    95: "雷暴", 96: "雷暴伴冰雹", 99: "强雷暴伴冰雹",
}


def normalize_open_meteo(payload, location):
    if type(payload) is not dict or type(payload.get("current")) is not dict:
        raise ValueError("current weather is unavailable")
    current = payload["current"]
    code, observed = current.get("weather_code"), current.get("time")
    if (type(code) is not int or code not in CONDITIONS or type(observed) is not str
            or type(payload.get("utc_offset_seconds")) is not int
            or payload["utc_offset_seconds"] != 0):
        raise ValueError("current weather fields are invalid")
    timestamp = datetime.fromisoformat(observed)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    envelope = {
        "provider": "open-meteo", "location": location.name,
        "observed_at": timestamp.isoformat(),
        "current": {
            "temperature_c": current.get("temperature_2m"),
            "condition": CONDITIONS[code],
            "weather_code": code,
            "humidity_pct": current.get("relative_humidity_2m"),
            "wind_kph": current.get("wind_speed_10m"),
        },
    }
    return parse_weather_response(envelope)[0]


def _has_major_populated_city(results):
    for item in results:
        population = item.get("population")
        if (type(population) in (int, float) and population > 0
                and item.get("feature_code") in _MAJOR_FEATURE_CODES):
            return True
    return False


def _needs_city_suffix_fallback(name, results):
    stripped = name.strip()
    if not stripped or stripped.isascii() or stripped.endswith(_ADMIN_SUFFIXES):
        return False
    return not _has_major_populated_city(results)


def _candidate_rank(item, location, index):
    """Prefer alert_city matches, then populated major cities, then higher admin levels."""
    alert_rank = 1
    if location.alert_city:
        fields = (item.get("admin2"), item.get("admin1"), item.get("name"))
        if any(type(field) is str and location.alert_city in field for field in fields):
            alert_rank = 0
    population = item.get("population")
    pop_value = float(population) if type(population) in (int, float) and population > 0 else 0.0
    feature_rank = _ADMIN_FEATURE_RANK.get(item.get("feature_code"), 6)
    return (alert_rank, 0 if pop_value > 0 else 1, -pop_value, feature_rank, index)


class OpenMeteoWeatherPort:
    provider = "open-meteo"

    async def _geocode_query(self, query, session):
        params = {"name": query, "count": _GEOCODING_COUNT, "language": "zh", "format": "json"}
        async with session.get(GEOCODING_ENDPOINT, params=params, allow_redirects=False) as response:
            if (response.status != 200 or response.content_length is not None
                    and response.content_length > MAX_RESPONSE_BYTES):
                raise ValueError("weather location could not be resolved")
            raw = await response.content.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("weather location response exceeds the limit")
        results = json.loads(raw).get("results") or []
        return [
            item for item in results
            if type(item) is dict
            and type(item.get("latitude")) in (int, float)
            and type(item.get("longitude")) in (int, float)
        ]

    async def _coordinates(self, location, session):
        if location.latitude is not None and location.longitude is not None:
            return location.latitude, location.longitude
        results = await self._geocode_query(location.name, session)
        if _needs_city_suffix_fallback(location.name, results):
            results.extend(await self._geocode_query(f"{location.name.strip()}市", session))
        if not results:
            raise ValueError("weather location could not be resolved")
        best = min(
            enumerate(results),
            key=lambda pair: _candidate_rank(pair[1], location, pair[0]),
        )[1]
        return float(best["latitude"]), float(best["longitude"])

    async def fetch(self, location):
        if type(location) is not WeatherLocation:
            raise ValueError("weather query requires an explicit role location")
        params = {
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "temperature_unit": "celsius", "wind_speed_unit": "kmh", "timezone": "UTC",
        }
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            latitude, longitude = await self._coordinates(location, session)
            params["latitude"], params["longitude"] = latitude, longitude
            async with session.get(ENDPOINT, params=params, allow_redirects=False) as response:
                if response.status != 200 or response.content_length is not None and response.content_length > MAX_RESPONSE_BYTES:
                    raise ValueError("weather provider response is unavailable")
                raw = await response.content.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError("weather provider response exceeds the limit")
        return normalize_open_meteo(json.loads(raw), location)
