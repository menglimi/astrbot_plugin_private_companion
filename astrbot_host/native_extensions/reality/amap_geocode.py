# -*- coding: utf-8 -*-
"""Optional AMap reverse-geocoding adapter for the mobile gateway.

The adapter is deliberately small and privacy-first:
- Converts Mainland China WGS-84 GPS coordinates locally to GCJ-02 before
  calling AMap ``/v3/geocode/regeo`` (which ignores ``coordsys`` and expects
  GCJ-02), avoiding 300-500m street/POI drift while leaving overseas, Hong Kong,
  Macau, and Taiwan coordinates untouched.
- Supports 3-tier address precision projections (``district`` / ``street`` /
  ``precise``), keeping detailed fields strictly gated by tier.
"""
from __future__ import annotations

import asyncio
import math
from typing import Any

try:
    import aiohttp
except Exception:  # pragma: no cover - runtime dependency is supplied by AstrBot
    aiohttp = None


AMAP_REVERSE_GEOCODE_URL = "https://restapi.amap.com/v3/geocode/regeo"
AMAP_COORDINATE_CONVERT_URL = "https://restapi.amap.com/v3/assistant/coordinate/convert"

ADDRESS_PRECISION_TIERS: tuple[str, ...] = ("district", "street", "precise")
DEFAULT_ADDRESS_PRECISION = "district"

_KRASOVSKY_A = 6378245.0
_KRASOVSKY_EE = 0.00669342162296594323

# Mainland China + Hainan boundary polygons (lat, lon) with HK/Macau exclusions.
# Ensures overseas regions (Japan/Korea/Taiwan/HK/Macau/SE Asia/Europe/US) are
# NEVER shifted by GCJ-02 conversion.
_CHINA_MAINLAND_POLYGON: tuple[tuple[float, float], ...] = (
    (53.55, 121.50), (53.20, 125.00), (50.25, 127.50), (49.40, 129.60),
    (48.40, 134.80), (45.00, 133.50), (42.45, 130.65), (41.40, 128.20),
    (40.00, 124.40), (39.65, 123.50), (38.70, 121.20), (39.90, 121.60),
    (40.80, 121.10), (39.90, 119.60), (38.90, 117.80), (37.50, 118.90),
    (37.45, 122.70), (36.85, 122.55), (35.95, 120.50), (34.60, 119.50),
    (32.00, 121.95), (31.30, 122.05), (30.70, 122.40), (28.00, 121.60),
    (26.50, 120.20), (25.30, 119.80), (24.35, 118.40), (23.40, 117.30),
    (22.65, 115.20), (22.48, 114.60), (22.52, 114.22), (22.48, 113.90),
    (22.15, 113.52), (21.60, 112.60), (21.10, 110.60), (20.20, 109.90),
    (21.45, 109.20), (21.55, 108.05), (22.05, 106.70), (22.90, 105.00),
    (22.40, 103.50), (21.15, 101.40), (21.70, 99.60), (24.00, 97.80),
    (27.80, 98.20), (28.30, 96.60), (27.80, 92.20), (27.30, 88.80),
    (28.00, 85.80), (30.20, 81.20), (32.50, 78.80), (35.50, 76.20),
    (37.10, 74.90), (39.50, 73.60), (41.30, 78.20), (45.20, 80.10),
    (47.20, 82.80), (49.15, 87.30), (46.50, 90.80), (44.30, 95.30),
    (42.50, 101.00), (41.60, 106.00), (43.50, 111.80), (44.80, 116.00),
    (47.50, 119.50), (49.80, 116.80), (50.10, 119.30),
)
_HAINAN_POLYGON: tuple[tuple[float, float], ...] = (
    (20.15, 110.05), (20.05, 111.05), (19.00, 110.75), (18.10, 109.60),
    (18.40, 108.65), (19.45, 108.60), (19.95, 109.30),
)
_HK_EXCLUSION: tuple[tuple[float, float], ...] = (
    (22.51, 113.83), (22.51, 114.44), (22.15, 114.44), (22.15, 113.83),
)
_MACAU_EXCLUSION: tuple[tuple[float, float], ...] = (
    (22.22, 113.52), (22.22, 113.60), (22.10, 113.60), (22.10, 113.52),
)


def _point_in_polygon(lat: float, lon: float, polygon: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        yi, xi = polygon[i]
        yj, xj = polygon[j]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def is_in_china_mainland(latitude: float, longitude: float) -> bool:
    """Return True iff (latitude, longitude) lies inside Mainland China (GCJ-02 domain)."""
    if not (18.0 <= latitude <= 53.6 and 73.5 <= longitude <= 135.1):
        return False
    if _point_in_polygon(latitude, longitude, _HK_EXCLUSION) or _point_in_polygon(latitude, longitude, _MACAU_EXCLUSION):
        return False
    return _point_in_polygon(latitude, longitude, _CHINA_MAINLAND_POLYGON) or _point_in_polygon(latitude, longitude, _HAINAN_POLYGON)


def _gcj02_transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _gcj02_transform_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def wgs84_to_gcj02(latitude: float, longitude: float) -> tuple[float, float]:
    """Convert WGS-84 coordinates to GCJ-02 inside Mainland China; identity outside."""
    lat = float(latitude)
    lon = float(longitude)
    if not is_in_china_mainland(lat, lon):
        return (lat, lon)
    dlat = _gcj02_transform_lat(lon - 105.0, lat - 35.0)
    dlon = _gcj02_transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = math.sin(radlat)
    magic = 1.0 - _KRASOVSKY_EE * magic * magic
    sqrt_magic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_KRASOVSKY_A * (1.0 - _KRASOVSKY_EE)) / (magic * sqrt_magic) * math.pi)
    dlon = (dlon * 180.0) / (_KRASOVSKY_A / sqrt_magic * math.cos(radlat) * math.pi)
    return (lat + dlat, lon + dlon)


def gcj02_to_wgs84(latitude: float, longitude: float) -> tuple[float, float]:
    """Convert GCJ-02 coordinates to canonical WGS-84 inside Mainland China; identity outside."""
    lat = float(latitude)
    lon = float(longitude)
    if not is_in_china_mainland(lat, lon):
        return (lat, lon)
    w_lat, w_lon = lat, lon
    for _ in range(3):
        g_lat, g_lon = wgs84_to_gcj02(w_lat, w_lon)
        d_lat = g_lat - lat
        d_lon = g_lon - lon
        w_lat -= d_lat
        w_lon -= d_lon
        if abs(d_lat) < 1e-8 and abs(d_lon) < 1e-8:
            break
    return (w_lat, w_lon)


_X_PI = math.pi * 3000.0 / 180.0


def bd09_to_gcj02(latitude: float, longitude: float) -> tuple[float, float]:
    """Convert Baidu BD-09 coordinates locally to GCJ-02 (zero network I/O)."""
    lat = float(latitude)
    lon = float(longitude)
    x = lon - 0.0065
    y = lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * _X_PI)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * _X_PI)
    return (z * math.sin(theta), z * math.cos(theta))


def bd09_to_wgs84(latitude: float, longitude: float) -> tuple[float, float]:
    """Convert Baidu BD-09 coordinates locally to canonical WGS-84."""
    g_lat, g_lon = bd09_to_gcj02(latitude, longitude)
    return gcj02_to_wgs84(g_lat, g_lon)


def normalize_to_wgs84(latitude: float, longitude: float, coord_system: Any = "wgs84") -> tuple[float, float]:
    """Normalize incoming coordinates (WGS-84 / GCJ-02 / BD-09) to canonical WGS-84."""
    csys = str(coord_system or "wgs84").strip().lower()
    if csys in ("gcj02", "gcj-02", "autonavi", "amap"):
        return gcj02_to_wgs84(float(latitude), float(longitude))
    if csys in ("bd09", "bd09ll", "bd-09", "baidu"):
        return bd09_to_wgs84(float(latitude), float(longitude))
    return (float(latitude), float(longitude))


def normalize_address_precision(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return raw if raw in ADDRESS_PRECISION_TIERS else DEFAULT_ADDRESS_PRECISION


def _text(value: Any, limit: int = 120) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    if isinstance(value, dict):
        return ""
    return " ".join(str(value or "").replace("\x00", " ").split())[:limit]


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def amap_cache_key(latitude: Any, longitude: Any, *, precision: str = DEFAULT_ADDRESS_PRECISION) -> str:
    lat = _finite_number(latitude)
    lon = _finite_number(longitude)
    if lat is None or lon is None:
        return ""
    tier = normalize_address_precision(precision)
    if tier == "district":
        # Three decimals is roughly 100m and preserves backward-compatible grid keys.
        return f"{lat:.3f},{lon:.3f}"
    # 0.0002 deg (~20m) lets walking across a street/plaza refresh the nearest POI cleanly.
    q_lat = round(lat * 5000.0) / 5000.0
    q_lon = round(lon * 5000.0) / 5000.0
    return f"{q_lat:.4f},{q_lon:.4f}:all"


def _join_unique(parts: list[str], sep: str = "·") -> str:
    out: list[str] = []
    for item in parts:
        cleaned = _text(item, 80)
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return sep.join(out)


def normalize_amap_response(payload: Any) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or str(payload.get("status") or "") != "1":
        return None
    regeocode = payload.get("regeocode")
    if not isinstance(regeocode, dict):
        return None
    address_component = regeocode.get("addressComponent")
    if not isinstance(address_component, dict):
        address_component = {}

    province = _text(address_component.get("province"), 40)
    city = _text(address_component.get("city"), 40)
    district = _text(address_component.get("district"), 40)
    township = _text(address_component.get("township"), 40)

    street_obj = address_component.get("streetNumber")
    if not isinstance(street_obj, dict):
        street_obj = {}
    street = _text(street_obj.get("street"), 60)
    number = _text(street_obj.get("number"), 24)

    building_obj = address_component.get("building")
    building = _text(building_obj.get("name"), 60) if isinstance(building_obj, dict) else _text(building_obj, 60)
    neighborhood_obj = address_component.get("neighborhood")
    neighborhood = _text(neighborhood_obj.get("name"), 60) if isinstance(neighborhood_obj, dict) else _text(neighborhood_obj, 60)

    business_areas: list[str] = []
    raw_biz = address_component.get("businessAreas")
    if isinstance(raw_biz, list):
        for entry in raw_biz[:4]:
            if isinstance(entry, dict):
                name = _text(entry.get("name"), 48)
                if name and name not in business_areas:
                    business_areas.append(name)
    business_area = business_areas[0] if business_areas else ""

    aoi = ""
    raw_aois = regeocode.get("aois")
    if isinstance(raw_aois, list) and raw_aois and isinstance(raw_aois[0], dict):
        aoi = _text(raw_aois[0].get("name"), 60)

    poi = ""
    poi_type = ""
    poi_distance_m: float | None = None
    raw_pois = regeocode.get("pois")
    if isinstance(raw_pois, list) and raw_pois and isinstance(raw_pois[0], dict):
        first_poi = raw_pois[0]
        poi = _text(first_poi.get("name"), 80)
        raw_poi_type = _text(first_poi.get("type"), 60)
        if raw_poi_type:
            poi_type = raw_poi_type.split(";")[0][:40]
        dist_num = _finite_number(first_poi.get("distance"))
        if dist_num is not None and dist_num >= 0:
            poi_distance_m = round(dist_num, 1)

    formatted_address = _text(regeocode.get("formatted_address"), 180)
    area_label = _join_unique([province, city, district])

    landmark = business_area or aoi or street
    street_label = _join_unique([city or province, district, township, landmark]) or area_label

    poi_hint = poi or building or aoi or neighborhood
    if formatted_address:
        if poi_hint and poi_hint not in formatted_address:
            precise_label = _text(f"{formatted_address}（{poi_hint}）", 180)
        else:
            precise_label = formatted_address
    else:
        street_num = f"{street}{number}" if street and number else street
        precise_label = _join_unique([city or province, district, township, street_num, poi_hint], sep="·")

    result: dict[str, Any] = {
        "province": province,
        "city": city,
        "district": district,
        "township": township,
        "street": street,
        "number": number,
        "poi": poi,
        "poi_type": poi_type,
        "poi_distance_m": poi_distance_m,
        "business_area": business_area,
        "business_areas": business_areas,
        "aoi": aoi,
        "building": building,
        "neighborhood": neighborhood,
        "formatted_address": formatted_address,
        "area_label": area_label,
        "street_label": street_label,
        "precise_label": precise_label,
        "source": "amap_reverse_geocode",
    }
    return result if result["area_label"] or result["formatted_address"] else None


def project_amap_for_precision(amap: Any, precision: Any = DEFAULT_ADDRESS_PRECISION) -> dict[str, Any]:
    """Return a strictly tier-filtered address projection."""
    if not isinstance(amap, dict):
        return {}
    tier = normalize_address_precision(precision)
    out: dict[str, Any] = {"precision": tier}
    for key in ("province", "city", "district", "area_label"):
        val = _text(amap.get(key), 100)
        if val:
            out[key] = val
    if tier == "district":
        if out.get("area_label"):
            out["display_label"] = out["area_label"]
        return out

    for key in ("township", "street", "business_area", "aoi", "street_label"):
        val = _text(amap.get(key), 120)
        if val:
            out[key] = val
    raw_areas = amap.get("business_areas")
    if isinstance(raw_areas, list):
        cleaned_areas = [_text(item, 48) for item in raw_areas[:4] if _text(item, 48)]
        if cleaned_areas:
            out["business_areas"] = cleaned_areas
    if not out.get("street_label"):
        fallback_street = _join_unique([
            out.get("city") or out.get("province", ""),
            out.get("district", ""),
            out.get("township", ""),
            out.get("business_area") or out.get("aoi") or out.get("street", ""),
        ])
        if fallback_street:
            out["street_label"] = fallback_street
    if tier == "street":
        display = out.get("street_label") or out.get("area_label") or ""
        if display:
            out["display_label"] = display
        return out

    for key in ("number", "poi", "poi_type", "building", "neighborhood", "formatted_address", "precise_label"):
        val = _text(amap.get(key), 180)
        if val:
            out[key] = val
    dist = _finite_number(amap.get("poi_distance_m"))
    if dist is not None and dist >= 0:
        out["poi_distance_m"] = round(dist, 1)
    if not out.get("precise_label"):
        fa = out.get("formatted_address", "")
        poi_hint = out.get("poi") or out.get("building") or out.get("aoi") or ""
        if fa:
            out["precise_label"] = _text(f"{fa}（{poi_hint}）" if poi_hint and poi_hint not in fa else fa, 180)
        elif out.get("street_label"):
            out["precise_label"] = out["street_label"]
    display = out.get("precise_label") or out.get("formatted_address") or out.get("street_label") or out.get("area_label") or ""
    if display:
        out["display_label"] = display
    return out


async def reverse_geocode(
    latitude: Any,
    longitude: Any,
    *,
    api_key: str,
    timeout_seconds: float = 5.0,
    extensions: str = "base",
    coordsys: str = "gps",
) -> dict[str, Any] | None:
    if aiohttp is None or not _text(api_key, 160):
        return None
    lat = _finite_number(latitude)
    lon = _finite_number(longitude)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    request_budget = max(1.0, min(20.0, float(timeout_seconds or 5.0)))
    ext = "all" if str(extensions or "").strip().lower() == "all" else "base"
    csys = str(coordsys or "gps").strip().lower()
    if csys not in ("gps", "wgs84", "autonavi", "gcj02", "gcj-02", "amap", "mapbar", "baidu", "bd09", "bd09ll", "bd-09"):
        csys = "gps"
    # Official AMap REST v3 /v3/geocode/regeo only accepts GCJ-02 coordinates and
    # ignores the coordsys parameter. Convert WGS-84 / BD-09 locally to GCJ-02
    # (zero extra HTTP hop, zero QPS consumption, 65-vertex Mainland China polygon
    # excluding HK/Macau/Taiwan/overseas).
    if csys in ("gps", "wgs84"):
        req_lat, req_lon = wgs84_to_gcj02(lat, lon)
    elif csys in ("baidu", "bd09", "bd09ll", "bd-09"):
        req_lat, req_lon = bd09_to_gcj02(lat, lon)
    else:
        req_lat, req_lon = lat, lon
    timeout = aiohttp.ClientTimeout(total=request_budget)
    params: dict[str, str] = {
        "key": _text(api_key, 160),
        "location": f"{req_lon:.6f},{req_lat:.6f}",
        "extensions": ext,
        "output": "JSON",
    }
    if ext == "all":
        params["radius"] = "300"

    async def lookup():
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(AMAP_REVERSE_GEOCODE_URL, params=params) as response:
                return await response.json(content_type=None) if response.status == 200 else None

    try:
        payload = await asyncio.wait_for(lookup(), timeout=request_budget)
    except Exception:
        return None
    return normalize_amap_response(payload)


__all__ = [
    "ADDRESS_PRECISION_TIERS",
    "AMAP_COORDINATE_CONVERT_URL",
    "AMAP_REVERSE_GEOCODE_URL",
    "DEFAULT_ADDRESS_PRECISION",
    "amap_cache_key",
    "bd09_to_gcj02",
    "bd09_to_wgs84",
    "gcj02_to_wgs84",
    "is_in_china_mainland",
    "normalize_address_precision",
    "normalize_amap_response",
    "normalize_to_wgs84",
    "project_amap_for_precision",
    "reverse_geocode",
    "wgs84_to_gcj02",
]
