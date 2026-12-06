"""Pure validation, geometry, and privacy helpers for real-world mobile travel sync.

This module intentionally has zero AstrBot runtime dependencies so the mobile
gateway, private chat context, and unit tests can share one deterministic
contract for travel events, trip plans, trail ring buffers, flight arcs,
server-side safety-net detection, and strict coordinate stripping.
"""
from __future__ import annotations

import math
import time
from typing import Any
from uuid import uuid4

from .amap_geocode import normalize_to_wgs84


MOBILE_TRAVEL_EVENT_SCHEMA = 'companion.user-travel-event.v1'
MOBILE_TRAVEL_EVENT_TYPES = frozenset({
    'departed',
    'commuting',
    'arrived_airport',
    'flight_offline',
    'landed_flight',
    'arrived_home',
    'arrived_destination',
})
MOBILE_TRAVEL_MODES = frozenset({
    'walk',
    'bike',
    'car',
    'transit',
    'rail',
    'flight',
    'unknown',
})
MOBILE_TRAVEL_PHASES = frozenset({
    'idle',
    'departed',
    'commuting',
    'airport',
    'in_flight',
    'arrived',
})
MOBILE_TRAVEL_REACTION_MODES = frozenset({
    'silent',
    'milestones',
    'active',
})
MOBILE_PROACTIVE_TRAVEL_MODES = frozenset({
    'minimal_quiet',
    'warm_check_in',
})
DEFAULT_PROACTIVE_TRAVEL_MODE = 'minimal_quiet'
MOBILE_TRIP_PLAN_MODES = frozenset({
    'flight',
    'rail',
    'car',
    'transit',
    'walk',
    'bike',
    'unknown',
})
MOBILE_TRIP_PLAN_STATUSES = frozenset({
    'planned',
    'boarding',
    'in_transit',
    'landed',
    'completed',
    'cancelled',
})

MOBILE_TRAVEL_EVENT_MAX_AGE_SECONDS = 12 * 60 * 60
MOBILE_TRAVEL_EVENT_MAX_FUTURE_SECONDS = 10 * 60
MOBILE_TRAVEL_MAX_EVENT_TRAIL_POINTS = 64
MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS = 120
MOBILE_TRAVEL_MAX_RECENT_EVENTS = 24
MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS = 256
MOBILE_TRAVEL_TTL_SECONDS = 24 * 60 * 60
MOBILE_FLIGHT_OFFLINE_SILENCE_SECONDS = 15 * 60
MOBILE_FLIGHT_SHIELD_MAX_SECONDS = 18 * 60 * 60
MOBILE_FLIGHT_JUMP_MIN_KM = 250.0
MOBILE_FLIGHT_JUMP_MIN_SPEED_KMH = 200.0
MOBILE_FLIGHT_ARC_RETENTION_SECONDS = 6 * 60 * 60
MOBILE_TRAVEL_STATIONARY_DECAY_SECONDS = 10 * 60

DWELL_ANCHOR_KEEP_MIN_M = 65.0
DWELL_ANCHOR_KEEP_ACC_MULT = 1.5
DWELL_ANCHOR_RESET_MIN_M = 90.0
DWELL_ANCHOR_RESET_ACC_MULT = 1.6
DWELL_ANCHOR_RESET_MIN_FIXES = 2
DWELL_ANCHOR_RESET_MIN_SECONDS = 90.0

TRAIL_MIN_DISTANCE_M = 25.0
TRAIL_ACCURACY_DIST_MULT = 1.2
TRAIL_MAX_ACCURACY_M = 60.0
TRAIL_HAMPEL_WINDOW = 7
TRAIL_HAMPEL_K = 3.0
TRAIL_HAMPEL_MIN_SIGMA_MPS = 1.5
TRAIL_MAX_IMPLIED_SPEED_MPS = 45.0

_AIRPORT_MARKERS = ('机场', '航站楼', 'airport', 'terminal')

COORDINATE_AND_TRAIL_KEYS = frozenset({
    'lat',
    'lng',
    'latitude',
    'longitude',
    'exact_latitude',
    'exact_longitude',
    'origin_lat',
    'origin_lng',
    'dest_lat',
    'dest_lng',
    'trail_points',
    'user_trail',
    'flight_arc',
    'flight_origin',
})

TRAVEL_MODE_LABELS: dict[str, str] = {
    'walk': '步行',
    'bike': '骑行',
    'car': '驾车',
    'transit': '公共交通',
    'rail': '高铁/火车',
    'flight': '航班',
    'unknown': '出行',
}


def _clean_text(value: Any, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ''
    sanitized = ''.join(ch if (ord(ch) >= 32 and ord(ch) != 127) else ' ' for ch in value)
    sanitized = sanitized.replace('<', '‹').replace('>', '›')
    return ' '.join(sanitized.split())[:limit]


def normalize_proactive_travel_mode(
    value: Any,
    *,
    default: str = DEFAULT_PROACTIVE_TRAVEL_MODE,
) -> str:
    raw = str(value or '').strip().lower()
    if raw in MOBILE_PROACTIVE_TRAVEL_MODES:
        return raw
    return default if default in MOBILE_PROACTIVE_TRAVEL_MODES else DEFAULT_PROACTIVE_TRAVEL_MODE


def allow_prompt_coordinates_enabled(config: Any, *, scope_kind: str = 'private') -> bool:
    """Return True iff private owner explicitly opted into ``mobile.allow_prompt_coordinates``.

    Strictly fails closed (returns ``False``) for group chats or any non-private scope.
    """
    if str(scope_kind or '').strip().lower() != 'private':
        return False
    if not isinstance(config, dict):
        return False
    raw: Any = None
    if 'mobile.allow_prompt_coordinates' in config:
        raw = config.get('mobile.allow_prompt_coordinates')
    else:
        mobile_cfg = config.get('mobile')
        if isinstance(mobile_cfg, dict) and 'allow_prompt_coordinates' in mobile_cfg:
            raw = mobile_cfg.get('allow_prompt_coordinates')
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {'true', '1', 'yes', 'on', 'enabled', '启用', '开启', '是'}
    return False


def _clean_identifier(value: Any, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ''
    raw = ' '.join(value.replace('\x00', ' ').split())[:limit]
    if not raw or not raw.isascii():
        return ''
    if not all(ch.isalnum() or ch in '_-.:' for ch in raw):
        return ''
    return raw


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _normalize_epoch(value: Any) -> float | None:
    num = _finite_float(value)
    if num is None or num <= 0:
        return None
    if num > 10_000_000_000:
        num /= 1000.0
    return num if math.isfinite(num) and num > 0 else None


def _valid_lat_lng(lat: Any, lng: Any) -> tuple[float, float] | None:
    la = _finite_float(lat)
    lo = _finite_float(lng)
    if la is None or lo is None:
        return None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None
    return (round(la, 6), round(lo, 6))


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two WGS-84/GCJ-02 points in kilometers."""
    r_km = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    sin_dphi = math.sin(dphi / 2.0)
    sin_dlambda = math.sin(dlambda / 2.0)
    a = sin_dphi * sin_dphi + math.cos(phi1) * math.cos(phi2) * sin_dlambda * sin_dlambda
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return r_km * c


def event_type_to_phase(event_type: str) -> str:
    """Map a travel event type to the canonical live travel phase."""
    mapping = {
        'departed': 'departed',
        'commuting': 'commuting',
        'arrived_airport': 'airport',
        'flight_offline': 'in_flight',
        'landed_flight': 'arrived',
        'arrived_home': 'arrived',
        'arrived_destination': 'arrived',
    }
    return mapping.get(str(event_type or '').strip().lower(), 'idle')


def normalize_travel_place(raw: Any) -> dict[str, str]:
    """Normalize a coordinate-free place descriptor (name, kind, city)."""
    if isinstance(raw, str):
        name = _clean_text(raw, 60)
        return {'name': name} if name else {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    name = _clean_text(raw.get('name'), 60)
    kind = _clean_identifier(raw.get('kind'), 24).lower() if isinstance(raw.get('kind'), str) else ''
    city = _clean_text(raw.get('city'), 40)
    if name:
        out['name'] = name
    if kind:
        out['kind'] = kind
    if city:
        out['city'] = city
    return out


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def update_stay_anchor(
    previous: dict[str, Any] | None,
    *,
    latitude: float,
    longitude: float,
    accuracy_m: float,
    captured_at: float,
    now: float,
    stale_retention_seconds: float,
    place: dict[str, Any] | None = None,
    geofence_event: str = '',
    motion_state: str = '',
) -> tuple[float, dict[str, Any]]:
    """Maintain a Haversine stationary anchor in canonical WGS-84 for dwell continuity."""
    lat = round(float(latitude), 6)
    lng = round(float(longitude), 6)
    cur_acc = max(0.0, float(accuracy_m)) if math.isfinite(float(accuracy_m)) else 0.0
    gf_event = str(geofence_event or '').strip().lower()
    m_state = str(motion_state or '').strip().lower()
    cur_place = place if isinstance(place, dict) else {}

    def _fresh_anchor() -> tuple[float, dict[str, Any]]:
        anchor = {
            'lat': lat,
            'lng': lng,
            'acc': round(cur_acc, 1),
            'started_at': captured_at,
            'outside_streak': 0,
            'outside_since': None,
        }
        return (captured_at, anchor)

    if not isinstance(previous, dict):
        return _fresh_anchor()

    prev_received = _finite_float(previous.get('received_at')) or _finite_float(previous.get('captured_at')) or 0.0
    if not prev_received or (now - prev_received) > stale_retention_seconds:
        return _fresh_anchor()

    if gf_event == 'exit':
        return _fresh_anchor()

    prev_arrived = _finite_float(previous.get('arrived_at')) or _finite_float(previous.get('captured_at')) or captured_at
    raw_anchor = previous.get('stay_anchor') if isinstance(previous.get('stay_anchor'), dict) else {}
    anchor_coords = _valid_lat_lng(
        raw_anchor.get('lat', previous.get('latitude')),
        raw_anchor.get('lng', previous.get('longitude')),
    )
    if anchor_coords is None:
        return _fresh_anchor()

    anchor_lat, anchor_lng = anchor_coords
    anchor_acc = _finite_float(raw_anchor.get('acc'))
    if anchor_acc is None or anchor_acc < 0.0:
        anchor_acc = max(0.0, _finite_float(previous.get('accuracy_m')) or 0.0)
    started_at = _finite_float(raw_anchor.get('started_at')) or prev_arrived
    prev_outside_streak = max(0, int(_finite_float(raw_anchor.get('outside_streak')) or 0))
    prev_outside_since = _finite_float(raw_anchor.get('outside_since'))

    prev_place = previous.get('place') if isinstance(previous.get('place'), dict) else {}
    same_geofence = (
        bool(cur_place.get('matched')) and bool(prev_place.get('matched'))
        and bool(cur_place.get('name')) and cur_place.get('name') == prev_place.get('name')
    )
    dist_m = haversine_km(anchor_lat, anchor_lng, lat, lng) * 1000.0
    keep_radius_m = max(DWELL_ANCHOR_KEEP_MIN_M, DWELL_ANCHOR_KEEP_ACC_MULT * cur_acc)
    reset_radius_m = max(DWELL_ANCHOR_RESET_MIN_M, DWELL_ANCHOR_RESET_ACC_MULT * cur_acc)

    if same_geofence or dist_m <= keep_radius_m:
        a_prev = max(5.0, anchor_acc or 15.0)
        a_cur = max(5.0, cur_acc or 15.0)
        base_alpha = 0.25 if m_state in ('', 'stationary', 'unknown') else 0.15
        weight = min(0.35, max(0.05, base_alpha * (a_prev / (a_prev + a_cur)) * 2.0))
        if dist_m <= keep_radius_m:
            new_lat = round(anchor_lat + weight * (lat - anchor_lat), 6)
            new_lng = round(anchor_lng + weight * (lng - anchor_lng), 6)
            new_acc = round(anchor_acc + weight * (cur_acc - anchor_acc), 1) if anchor_acc > 0 else round(cur_acc, 1)
        else:
            new_lat, new_lng, new_acc = anchor_lat, anchor_lng, round(anchor_acc, 1)
        anchor = {
            'lat': new_lat,
            'lng': new_lng,
            'acc': new_acc,
            'started_at': started_at,
            'outside_streak': 0,
            'outside_since': None,
        }
        return (started_at, anchor)

    if dist_m > reset_radius_m:
        outside_streak = prev_outside_streak + 1
        outside_since = prev_outside_since if prev_outside_since is not None else captured_at
        outside_elapsed = max(0.0, captured_at - outside_since)
        if outside_streak >= DWELL_ANCHOR_RESET_MIN_FIXES and outside_elapsed >= DWELL_ANCHOR_RESET_MIN_SECONDS:
            return _fresh_anchor()
        anchor = {
            'lat': anchor_lat,
            'lng': anchor_lng,
            'acc': round(anchor_acc, 1),
            'started_at': started_at,
            'outside_streak': outside_streak,
            'outside_since': outside_since,
        }
        return (started_at, anchor)

    anchor = {
        'lat': anchor_lat,
        'lng': anchor_lng,
        'acc': round(anchor_acc, 1),
        'started_at': started_at,
        'outside_streak': 0,
        'outside_since': None,
    }
    return (started_at, anchor)


def normalize_trail_points(
    raw_points: Any,
    *,
    max_points: int = MOBILE_TRAVEL_MAX_EVENT_TRAIL_POINTS,
    coord_system: str = 'wgs84',
) -> list[list[float]]:
    """Validate, convert to canonical WGS-84, and bound trail points to ``<= max_points``."""
    if not isinstance(raw_points, (list, tuple)) or not raw_points:
        return []
    parsed: list[list[float]] = []
    for entry in raw_points[:2048]:
        lat = lng = ts = None
        if isinstance(entry, (list, tuple)) and len(entry) >= 2:
            lat, lng = entry[0], entry[1]
            if len(entry) >= 3:
                ts = _normalize_epoch(entry[2])
        elif isinstance(entry, dict):
            lat = entry.get('lat', entry.get('latitude'))
            lng = entry.get('lng', entry.get('longitude'))
            ts = _normalize_epoch(entry.get('ts', entry.get('captured_at', entry.get('at'))))
        coords = _valid_lat_lng(lat, lng)
        if coords is None:
            continue
        w_lat, w_lng = normalize_to_wgs84(coords[0], coords[1], coord_system)
        w_coords = (round(w_lat, 6), round(w_lng, 6))
        if ts is not None:
            parsed.append([w_coords[0], w_coords[1], round(ts, 1)])
        else:
            parsed.append([w_coords[0], w_coords[1]])
    limit = max(2, int(max_points))
    if len(parsed) <= limit:
        return parsed
    step = (len(parsed) - 1) / float(limit - 1)
    indices = [round(i * step) for i in range(limit)]
    indices[0] = 0
    indices[-1] = len(parsed) - 1
    deduped: list[list[float]] = []
    last_idx = -1
    for idx in indices:
        if idx != last_idx and 0 <= idx < len(parsed):
            deduped.append(parsed[idx])
            last_idx = idx
    return deduped[:limit]


def _recent_trail_speeds(trail: list[list[float]], window: int) -> list[float]:
    speeds: list[float] = []
    if len(trail) < 2 or window <= 0:
        return speeds
    start = max(1, len(trail) - window)
    for idx in range(start, len(trail)):
        p0 = trail[idx - 1]
        p1 = trail[idx]
        if len(p0) < 3 or len(p1) < 3:
            continue
        dt = abs(float(p1[2]) - float(p0[2]))
        if dt <= 0.0:
            continue
        dist_m = haversine_km(p0[0], p0[1], p1[0], p1[1]) * 1000.0
        speeds.append(dist_m / dt)
    return speeds


def merge_user_trail(
    existing: list[list[float]],
    incoming: list[list[float]],
    *,
    max_points: int = MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS,
    min_distance_km: float = TRAIL_MIN_DISTANCE_M / 1000.0,
    min_distance_m: float | None = None,
    min_gap_seconds: float = 0.0,
    motion_state: str = '',
    accuracy_m: float | None = None,
    prev_accuracy_m: float | None = None,
    max_accuracy_m: float = TRAIL_MAX_ACCURACY_M,
    hampel_window: int = TRAIL_HAMPEL_WINDOW,
    hampel_k: float = TRAIL_HAMPEL_K,
    max_speed_mps: float = TRAIL_MAX_IMPLIED_SPEED_MPS,
    flight_continuity: bool = False,
    travel_mode: str = '',
) -> list[list[float]]:
    """Append moving, accuracy-gated, outlier-rejected points to the user trail ring buffer."""
    trail: list[list[float]] = [
        list(pt[:3]) for pt in existing if isinstance(pt, (list, tuple)) and len(pt) >= 2
    ]
    if str(motion_state or '').strip().lower() == 'stationary':
        return trail[-max_points:] if len(trail) > max_points else trail

    base_min_dist_m = (
        max(0.0, float(min_distance_m))
        if min_distance_m is not None
        else max(TRAIL_MIN_DISTANCE_M, float(min_distance_km) * 1000.0)
    )
    default_acc = _finite_float(accuracy_m)
    if default_acc is not None and default_acc < 0.0:
        default_acc = None
    last_acc = _finite_float(prev_accuracy_m)
    if last_acc is not None and last_acc < 0.0:
        last_acc = None
    mode_norm = str(travel_mode or '').strip().lower()
    allow_high_speed = bool(flight_continuity or mode_norm in {'flight', 'rail'})

    for pt in incoming:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            continue
        coords = _valid_lat_lng(pt[0], pt[1])
        if coords is None:
            continue
        ts = _normalize_epoch(pt[2]) if len(pt) >= 3 else None
        pt_acc = _finite_float(pt[3]) if len(pt) >= 4 else default_acc
        if pt_acc is not None and pt_acc < 0.0:
            pt_acc = None
        if pt_acc is not None and pt_acc > max_accuracy_m:
            continue
        norm_pt = [coords[0], coords[1], round(ts, 1)] if ts is not None else [coords[0], coords[1]]
        if trail:
            last = trail[-1]
            dist_m = haversine_km(last[0], last[1], norm_pt[0], norm_pt[1]) * 1000.0
            prev_acc_eff = last_acc if last_acc is not None else 0.0
            cur_acc_eff = pt_acc if pt_acc is not None else 0.0
            required_dist_m = max(base_min_dist_m, TRAIL_ACCURACY_DIST_MULT * (prev_acc_eff + cur_acc_eff))
            if dist_m < required_dist_m:
                continue
            last_ts = last[2] if len(last) >= 3 else None
            if ts is not None and last_ts is not None:
                dt = abs(ts - last_ts)
                if min_gap_seconds > 0.0 and dt < min_gap_seconds and not allow_high_speed:
                    continue
                if not allow_high_speed:
                    if dt <= 0.0:
                        continue
                    implied_speed = dist_m / dt
                    if implied_speed > max_speed_mps:
                        continue
                    recent_speeds = _recent_trail_speeds(trail, hampel_window)
                    if len(recent_speeds) >= 3:
                        med = _median(recent_speeds)
                        mad = _median([abs(s - med) for s in recent_speeds])
                        sigma = max(1.4826 * mad, TRAIL_HAMPEL_MIN_SIGMA_MPS)
                        if implied_speed > med + hampel_k * sigma:
                            continue
        trail.append(norm_pt)
        last_acc = pt_acc
    if len(trail) > max_points:
        trail = trail[-max_points:]
    return trail


def normalize_travel_event_payload(
    payload: Any,
    *,
    now: float | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Validate and normalize one ``POST /travel/event`` payload."""
    if not isinstance(payload, dict):
        return (None, '无效的出行事件请求体')
    now_ts = float(now if now is not None else time.time())
    event_id = _clean_identifier(payload.get('event_id'), 80)
    if not event_id:
        return (None, '缺少有效的事件标识 event_id')
    raw_type = str(payload.get('event_type') or payload.get('type') or '').strip().lower()
    if raw_type not in MOBILE_TRAVEL_EVENT_TYPES:
        return (None, '不支持的出行事件类型')
    occurred_at = _normalize_epoch(payload.get('occurred_at'))
    if occurred_at is None:
        occurred_at = now_ts
    if now_ts - occurred_at > MOBILE_TRAVEL_EVENT_MAX_AGE_SECONDS:
        return (None, '出行事件时间已超过 12 小时补传窗口')
    if occurred_at - now_ts > MOBILE_TRAVEL_EVENT_MAX_FUTURE_SECONDS:
        return (None, '出行事件时间超前无效')

    raw_mode = str(payload.get('mode') or 'unknown').strip().lower()
    mode = raw_mode if raw_mode in MOBILE_TRAVEL_MODES else 'unknown'
    raw_reaction = str(payload.get('reaction_mode') or '').strip().lower()
    if raw_reaction and raw_reaction not in MOBILE_TRAVEL_REACTION_MODES:
        return (None, '无效的旅途反应模式 reaction_mode')
    raw_proactive_mode = str(payload.get('proactive_travel_mode') or '').strip().lower()
    if raw_proactive_mode and raw_proactive_mode not in MOBILE_PROACTIVE_TRAVEL_MODES:
        raw_proactive_mode = ''

    from_place = normalize_travel_place(payload.get('from_place'))
    to_place = normalize_travel_place(payload.get('to_place'))

    raw_lat = payload.get('lat', payload.get('latitude'))
    raw_lng = payload.get('lng', payload.get('longitude'))
    coords = None
    if raw_lat is not None or raw_lng is not None:
        coords = _valid_lat_lng(raw_lat, raw_lng)
        if coords is None:
            return (None, '经纬度不在有效范围内')

    raw_coord_system = str(payload.get('coord_system') or 'wgs84').strip().lower()
    if raw_coord_system not in {'wgs84', 'gps', 'gcj02', 'gcj-02', 'autonavi', 'amap'}:
        raw_coord_system = 'wgs84'

    if coords is not None:
        w_lat, w_lng = normalize_to_wgs84(coords[0], coords[1], raw_coord_system)
        coords = (round(w_lat, 6), round(w_lng, 6))

    origin_coords = None
    if payload.get('origin_lat') is not None or payload.get('origin_lng') is not None:
        origin_coords = _valid_lat_lng(payload.get('origin_lat'), payload.get('origin_lng'))
        if origin_coords is not None:
            o_lat, o_lng = normalize_to_wgs84(origin_coords[0], origin_coords[1], raw_coord_system)
            origin_coords = (round(o_lat, 6), round(o_lng, 6))

    coord_system = 'wgs84'

    altitude = _finite_float(payload.get('altitude_m'))
    if altitude is not None and not (-500.0 <= altitude <= 30_000.0):
        altitude = None
    speed = _finite_float(payload.get('speed_mps'))
    if speed is not None:
        speed = round(max(0.0, min(500.0, speed)), 2)
    distance_km = _finite_float(payload.get('distance_km'))
    if distance_km is not None:
        distance_km = round(max(0.0, min(25_000.0, distance_km)), 2)
    duration_min = _finite_float(payload.get('duration_min'))
    if duration_min is not None:
        duration_min = round(max(0.0, min(48 * 60.0, duration_min)), 1)
    offline_gap_min = _finite_float(payload.get('offline_gap_min'))
    if offline_gap_min is not None:
        offline_gap_min = round(max(0.0, min(48 * 60.0, offline_gap_min)), 1)
    confidence = _finite_float(payload.get('confidence'))
    if confidence is not None:
        confidence = round(max(0.0, min(1.0, confidence)), 3)
    trip_plan_id = _clean_identifier(payload.get('trip_plan_id'), 80)
    flight_no = _clean_identifier(payload.get('flight_no'), 24).upper()
    departure_at = _normalize_epoch(payload.get('departure_at'))
    trail_points = normalize_trail_points(
        payload.get('trail_points'),
        max_points=MOBILE_TRAVEL_MAX_EVENT_TRAIL_POINTS,
        coord_system=raw_coord_system,
    )

    event: dict[str, Any] = {
        'schema': MOBILE_TRAVEL_EVENT_SCHEMA,
        'event_id': event_id,
        'event_type': raw_type,
        'type': raw_type,
        'occurred_at': round(occurred_at, 3),
        'received_at': round(now_ts, 3),
        'mode': mode,
        'coord_system': coord_system,
        'source': _clean_identifier(payload.get('source'), 32) or 'android_client',
    }
    if from_place:
        event['from_place'] = from_place
    if to_place:
        event['to_place'] = to_place
    if coords is not None:
        event['lat'] = coords[0]
        event['lng'] = coords[1]
    if origin_coords is not None:
        event['origin_lat'] = origin_coords[0]
        event['origin_lng'] = origin_coords[1]
    if altitude is not None:
        event['altitude_m'] = round(altitude, 1)
    if speed is not None:
        event['speed_mps'] = speed
    if distance_km is not None:
        event['distance_km'] = distance_km
    if duration_min is not None:
        event['duration_min'] = duration_min
    if offline_gap_min is not None:
        event['offline_gap_min'] = offline_gap_min
    if confidence is not None:
        event['confidence'] = confidence
    if trip_plan_id:
        event['trip_plan_id'] = trip_plan_id
    if flight_no:
        event['flight_no'] = flight_no
    if departure_at is not None:
        event['departure_at'] = round(departure_at, 3)
    if raw_reaction:
        event['reaction_mode'] = raw_reaction
    if raw_proactive_mode:
        event['proactive_travel_mode'] = raw_proactive_mode
    if trail_points:
        event['trail_points'] = trail_points
    return (event, '')


def normalize_trip_plan_payload(
    payload: Any,
    *,
    now: float | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Validate and normalize one ``POST /travel/plan`` payload."""
    if not isinstance(payload, dict):
        return (None, '无效的出行计划请求体')
    now_ts = float(now if now is not None else time.time())
    plan_id = _clean_identifier(payload.get('plan_id'), 80) or f'tplan_{uuid4().hex[:12]}'
    title = _clean_text(payload.get('title'), 80)
    raw_mode = str(payload.get('mode') or 'flight').strip().lower()
    if raw_mode not in MOBILE_TRIP_PLAN_MODES:
        return (None, '不支持的出行方式 mode')
    flight_no = _clean_identifier(payload.get('flight_no'), 24).upper()
    origin_city = _clean_text(payload.get('origin_city'), 40)
    dest_city = _clean_text(payload.get('dest_city'), 40)
    if not any((title, dest_city, origin_city, flight_no)):
        return (None, '出行计划至少需要标题、城市或航班号')

    raw_status = str(payload.get('status') or 'planned').strip().lower()
    if raw_status not in MOBILE_TRIP_PLAN_STATUSES:
        return (None, '不支持的出行计划状态 status')

    raw_reaction = str(payload.get('reaction_mode') or '').strip().lower()
    if raw_reaction and raw_reaction not in MOBILE_TRAVEL_REACTION_MODES:
        return (None, '无效的旅途反应模式 reaction_mode')
    raw_proactive_mode = str(payload.get('proactive_travel_mode') or '').strip().lower()
    if raw_proactive_mode and raw_proactive_mode not in MOBILE_PROACTIVE_TRAVEL_MODES:
        raw_proactive_mode = ''

    plan_csys = str(payload.get('coord_system') or 'wgs84').strip().lower()
    origin_coords = None
    if payload.get('origin_lat') is not None or payload.get('origin_lng') is not None:
        origin_coords = _valid_lat_lng(payload.get('origin_lat'), payload.get('origin_lng'))
        if origin_coords is None:
            return (None, '出发地经纬度不在有效范围内')
        o_lat, o_lng = normalize_to_wgs84(origin_coords[0], origin_coords[1], plan_csys)
        origin_coords = (round(o_lat, 6), round(o_lng, 6))
    dest_coords = None
    if payload.get('dest_lat') is not None or payload.get('dest_lng') is not None:
        dest_coords = _valid_lat_lng(payload.get('dest_lat'), payload.get('dest_lng'))
        if dest_coords is None:
            return (None, '目的地经纬度不在有效范围内')
        d_lat, d_lng = normalize_to_wgs84(dest_coords[0], dest_coords[1], plan_csys)
        dest_coords = (round(d_lat, 6), round(d_lng, 6))

    departure_at = _normalize_epoch(payload.get('departure_at'))
    eta_at = _normalize_epoch(payload.get('eta_at'))

    plan: dict[str, Any] = {
        'plan_id': plan_id,
        'title': title or (f'{origin_city} → {dest_city}' if origin_city and dest_city else dest_city or flight_no or origin_city),
        'mode': raw_mode,
        'status': raw_status,
        'updated_at': round(now_ts, 3),
    }
    if flight_no:
        plan['flight_no'] = flight_no
    if origin_city:
        plan['origin_city'] = origin_city
    if dest_city:
        plan['dest_city'] = dest_city
    if origin_coords is not None:
        plan['origin_lat'] = origin_coords[0]
        plan['origin_lng'] = origin_coords[1]
    if dest_coords is not None:
        plan['dest_lat'] = dest_coords[0]
        plan['dest_lng'] = dest_coords[1]
    if departure_at is not None:
        plan['departure_at'] = round(departure_at, 3)
    if eta_at is not None:
        plan['eta_at'] = round(eta_at, 3)
    if raw_reaction:
        plan['reaction_mode'] = raw_reaction
    carriage_seat = _clean_text(payload.get('carriage_seat'), 32)
    if carriage_seat:
        plan['carriage_seat'] = carriage_seat
    gate_platform = _clean_text(payload.get('gate_platform'), 32)
    if gate_platform:
        plan['gate_platform'] = gate_platform
    delay_min = _finite_float(payload.get('delay_minutes'))
    if delay_min is not None and 0 <= delay_min <= 48 * 60:
        plan['delay_minutes'] = int(round(delay_min))
    plan_source = _clean_identifier(payload.get('source'), 32)
    if plan_source:
        plan['source'] = plan_source
    if raw_proactive_mode in MOBILE_PROACTIVE_TRAVEL_MODES:
        plan['proactive_travel_mode'] = raw_proactive_mode
    return (plan, '')


def is_airport_place(place: Any = None, *, label: str = '', amap: Any = None) -> bool:
    """Return True when a place or AMap summary indicates an airport."""
    if isinstance(place, dict):
        if str(place.get('kind') or '').strip().lower() == 'airport':
            return True
        name = str(place.get('name') or '').strip().lower()
        if any(marker in name for marker in _AIRPORT_MARKERS):
            return True
    low_label = str(label or '').strip().lower()
    if low_label and any(marker in low_label for marker in _AIRPORT_MARKERS):
        return True
    if isinstance(amap, dict):
        for field in ('poi', 'aoi', 'formatted_address', 'precise_label', 'street_label'):
            text = str(amap.get(field) or '').strip().lower()
            if text and any(marker in text for marker in _AIRPORT_MARKERS):
                return True
    return False


def place_from_location_item(loc: dict[str, Any] | None) -> dict[str, str]:
    """Extract a coordinate-free place dict from a stored gateway location item."""
    if not isinstance(loc, dict):
        return {}
    place = loc.get('place') if isinstance(loc.get('place'), dict) else {}
    amap = loc.get('amap') if isinstance(loc.get('amap'), dict) else {}
    out: dict[str, str] = {}
    name = _clean_text(place.get('name'), 60) if place.get('matched') else ''
    if not name:
        name = _clean_text(amap.get('poi') or amap.get('aoi') or amap.get('area_label'), 60)
    kind = _clean_identifier(place.get('kind'), 24).lower() if place.get('matched') else ''
    if not kind and is_airport_place(place, label=str(loc.get('label') or ''), amap=amap):
        kind = 'airport'
    city = _clean_text(amap.get('city') or amap.get('province'), 40)
    if name:
        out['name'] = name
    if kind:
        out['kind'] = kind
    if city:
        out['city'] = city
    return out


def detect_server_flight_offline(
    travel_state: dict[str, Any] | None,
    latest_location: dict[str, Any] | None,
    trip_plan: dict[str, Any] | None,
    *,
    user_id: str,
    now: float,
    airplane_mode: bool = False,
) -> dict[str, Any] | None:
    """Server-side safety net: infer ``flight_offline`` when user goes dark at an airport or on a flight plan."""
    state = travel_state if isinstance(travel_state, dict) else {}
    if state.get('in_flight') is True:
        return None
    seen_ids = set(state.get('seen_event_ids') or ())

    plan = trip_plan if isinstance(trip_plan, dict) else None
    active_flight_plan = bool(
        plan
        and plan.get('mode') == 'flight'
        and plan.get('status') in {'planned', 'boarding', 'in_transit'}
    )
    loc = latest_location if isinstance(latest_location, dict) else None
    at_airport = bool(
        state.get('current_phase') == 'airport'
        or (loc is not None and is_airport_place(loc.get('place'), label=str(loc.get('label') or ''), amap=loc.get('amap')))
    )
    if not at_airport and not active_flight_plan:
        return None

    anchor_ts = 0.0
    if loc is not None:
        anchor_ts = _finite_float(loc.get('received_at')) or _finite_float(loc.get('captured_at')) or 0.0
    if not anchor_ts and state.get('last_event_at'):
        anchor_ts = _finite_float(state.get('last_event_at')) or 0.0
    if not anchor_ts and active_flight_plan and plan is not None:
        anchor_ts = _finite_float(plan.get('departure_at')) or _finite_float(plan.get('updated_at')) or 0.0
    if not anchor_ts:
        return None

    silence_seconds = max(0.0, now - anchor_ts)
    if not airplane_mode:
        if silence_seconds <= MOBILE_FLIGHT_OFFLINE_SILENCE_SECONDS:
            return None
        if silence_seconds > MOBILE_FLIGHT_SHIELD_MAX_SECONDS:
            return None
        if active_flight_plan and not at_airport and plan is not None:
            dep_at = _finite_float(plan.get('departure_at'))
            if dep_at is not None and now < dep_at - 30 * 60:
                return None

    event_id = f'srv_flight_offline_{_clean_identifier(user_id, 40) or "u"}_{int(anchor_ts)}'
    if event_id in seen_ids:
        return None

    from_place = place_from_location_item(loc)
    if not from_place and plan and plan.get('origin_city'):
        from_place = {'city': str(plan['origin_city']), 'kind': 'airport'}
    to_place = {'city': str(plan['dest_city'])} if (plan and plan.get('dest_city')) else {}

    event: dict[str, Any] = {
        'schema': MOBILE_TRAVEL_EVENT_SCHEMA,
        'event_id': event_id,
        'event_type': 'flight_offline',
        'type': 'flight_offline',
        'occurred_at': round(now, 3),
        'received_at': round(now, 3),
        'mode': 'flight',
        'coord_system': str((loc or {}).get('coord_system') or 'wgs84'),
        'offline_gap_min': round(silence_seconds / 60.0, 1),
        'confidence': 0.85 if (at_airport and active_flight_plan) else 0.78,
        'source': 'server_safety_net',
    }
    if from_place:
        event['from_place'] = from_place
    if to_place:
        event['to_place'] = to_place
    if loc is not None:
        coords = _valid_lat_lng(loc.get('latitude'), loc.get('longitude'))
        if coords is not None:
            event['lat'] = coords[0]
            event['lng'] = coords[1]
    if plan and plan.get('plan_id'):
        event['trip_plan_id'] = str(plan['plan_id'])
    if plan and plan.get('flight_no'):
        event['flight_no'] = str(plan['flight_no'])
    return event


def detect_server_landed_flight(
    previous_location: dict[str, Any] | None,
    new_location: dict[str, Any],
    travel_state: dict[str, Any] | None,
    trip_plan: dict[str, Any] | None,
    *,
    user_id: str,
    now: float,
) -> dict[str, Any] | None:
    """Server-side safety net: infer ``landed_flight`` on a >= 250km cross-city GPS jump."""
    if not isinstance(previous_location, dict) or not isinstance(new_location, dict):
        return None
    prev_coords = _valid_lat_lng(previous_location.get('latitude'), previous_location.get('longitude'))
    new_coords = _valid_lat_lng(new_location.get('latitude'), new_location.get('longitude'))
    if prev_coords is None or new_coords is None:
        return None

    dist_km = haversine_km(prev_coords[0], prev_coords[1], new_coords[0], new_coords[1])
    if dist_km < MOBILE_FLIGHT_JUMP_MIN_KM:
        return None

    prev_ts = _finite_float(previous_location.get('captured_at')) or _finite_float(previous_location.get('received_at')) or 0.0
    new_ts = _finite_float(new_location.get('captured_at')) or _finite_float(new_location.get('received_at')) or now
    if not prev_ts or new_ts <= prev_ts:
        gap_s = max(0.0, now - (_finite_float(previous_location.get('received_at')) or prev_ts or now))
    else:
        gap_s = new_ts - prev_ts
    if gap_s > MOBILE_TRAVEL_TTL_SECONDS:
        return None

    state = travel_state if isinstance(travel_state, dict) else {}
    plan = trip_plan if isinstance(trip_plan, dict) else None
    has_flight_context = bool(
        state.get('in_flight') is True
        or state.get('current_phase') in {'airport', 'in_flight'}
        or (plan and plan.get('mode') == 'flight' and plan.get('status') in {'planned', 'boarding', 'in_transit'})
    )
    avg_speed_kmh = dist_km / max(gap_s / 3600.0, 0.25)
    if not has_flight_context and avg_speed_kmh < MOBILE_FLIGHT_JUMP_MIN_SPEED_KMH:
        return None

    event_id = f'srv_landed_flight_{_clean_identifier(user_id, 40) or "u"}_{int(new_ts)}'
    if event_id in set(state.get('seen_event_ids') or ()):
        return None

    from_place = place_from_location_item(previous_location)
    if not from_place and plan and plan.get('origin_city'):
        from_place = {'city': str(plan['origin_city'])}
    to_place = place_from_location_item(new_location)
    if not to_place and plan and plan.get('dest_city'):
        to_place = {'city': str(plan['dest_city'])}

    event: dict[str, Any] = {
        'schema': MOBILE_TRAVEL_EVENT_SCHEMA,
        'event_id': event_id,
        'event_type': 'landed_flight',
        'type': 'landed_flight',
        'occurred_at': round(new_ts, 3),
        'received_at': round(now, 3),
        'mode': 'flight',
        'lat': new_coords[0],
        'lng': new_coords[1],
        'origin_lat': prev_coords[0],
        'origin_lng': prev_coords[1],
        'coord_system': str(new_location.get('coord_system') or 'wgs84'),
        'distance_km': round(dist_km, 1),
        'duration_min': round(gap_s / 60.0, 1),
        'offline_gap_min': round(gap_s / 60.0, 1),
        'confidence': 0.94 if has_flight_context else 0.86,
        'source': 'server_safety_net',
    }
    if from_place:
        event['from_place'] = from_place
    if to_place:
        event['to_place'] = to_place
    if plan and plan.get('plan_id'):
        event['trip_plan_id'] = str(plan['plan_id'])
    if plan and plan.get('flight_no'):
        event['flight_no'] = str(plan['flight_no'])
    return event


def build_flight_arc(
    travel_state: dict[str, Any] | None,
    latest_location: dict[str, Any] | None,
    trip_plan: dict[str, Any] | None,
    *,
    now: float,
) -> dict[str, Any] | None:
    """Build an owner-private flight progress summary from travel state and plan."""
    state = travel_state if isinstance(travel_state, dict) else {}
    plan = trip_plan if isinstance(trip_plan, dict) else None
    existing_arc = state.get('flight_arc') if isinstance(state.get('flight_arc'), dict) else None

    in_flight = state.get('in_flight') is True
    origin: dict[str, Any] | None = None
    dest: dict[str, Any] | None = None
    flight_no = str((plan or {}).get('flight_no') or (existing_arc or {}).get('flight_no') or '')
    departure_at = _finite_float((plan or {}).get('departure_at')) or _finite_float(state.get('flight_shield_since'))
    eta_at = _finite_float((plan or {}).get('eta_at'))
    landed_at: float | None = None
    status = ''

    if existing_arc:
        o = existing_arc.get('origin') if isinstance(existing_arc.get('origin'), dict) else None
        d = existing_arc.get('destination') if isinstance(existing_arc.get('destination'), dict) else None
        arc_landed = _finite_float(existing_arc.get('landed_at'))
        if o and d and (in_flight or (arc_landed is not None and now - arc_landed <= MOBILE_FLIGHT_ARC_RETENTION_SECONDS)):
            origin = dict(o)
            dest = dict(d)
            landed_at = arc_landed
            status = 'in_flight' if in_flight else str(existing_arc.get('status') or 'landed')

    if origin is None or dest is None:
        flight_origin = state.get('flight_origin') if isinstance(state.get('flight_origin'), dict) else None
        if flight_origin and _valid_lat_lng(flight_origin.get('lat'), flight_origin.get('lng')):
            origin = {
                'lat': round(float(flight_origin['lat']), 6),
                'lng': round(float(flight_origin['lng']), 6),
                'city': _clean_text(flight_origin.get('city'), 40),
                'name': _clean_text(flight_origin.get('name'), 60),
            }
        elif plan and _valid_lat_lng(plan.get('origin_lat'), plan.get('origin_lng')):
            origin = {
                'lat': round(float(plan['origin_lat']), 6),
                'lng': round(float(plan['origin_lng']), 6),
                'city': _clean_text(plan.get('origin_city'), 40),
                'name': _clean_text(plan.get('origin_city'), 60),
            }
        if plan and plan.get('mode') == 'flight' and plan.get('status') != 'cancelled':
            if _valid_lat_lng(plan.get('dest_lat'), plan.get('dest_lng')):
                dest = {
                    'lat': round(float(plan['dest_lat']), 6),
                    'lng': round(float(plan['dest_lng']), 6),
                    'city': _clean_text(plan.get('dest_city'), 40),
                    'name': _clean_text(plan.get('dest_city'), 60),
                }
            if not status:
                status = 'in_flight' if in_flight else str(plan.get('status') or 'planned')
        elif in_flight and latest_location and dest is None:
            return None

    if origin is None or dest is None:
        return None
    o_coords = _valid_lat_lng(origin.get('lat'), origin.get('lng'))
    d_coords = _valid_lat_lng(dest.get('lat'), dest.get('lng'))
    if o_coords is None or d_coords is None:
        return None

    dist_km = round(haversine_km(o_coords[0], o_coords[1], d_coords[0], d_coords[1]), 1)
    if dist_km < 1.0:
        return None

    if status == 'landed' or landed_at is not None:
        progress_pct = 100
        active = False
    elif in_flight:
        active = True
        if departure_at and eta_at and eta_at > departure_at:
            ratio = (now - departure_at) / (eta_at - departure_at)
            progress_pct = max(5, min(95, int(round(ratio * 100))))
        else:
            progress_pct = 50
    else:
        active = status in {'boarding', 'in_transit'}
        progress_pct = 10 if status == 'boarding' else (50 if status == 'in_transit' else 0)

    arc: dict[str, Any] = {
        'active': active,
        'status': status or ('in_flight' if in_flight else 'planned'),
        'mode': 'flight',
        'origin': {
            'lat': o_coords[0],
            'lng': o_coords[1],
            'city': _clean_text(origin.get('city'), 40),
            'name': _clean_text(origin.get('name'), 60),
        },
        'destination': {
            'lat': d_coords[0],
            'lng': d_coords[1],
            'city': _clean_text(dest.get('city'), 40),
            'name': _clean_text(dest.get('name'), 60),
        },
        'distance_km': dist_km,
        'progress_pct': progress_pct,
    }
    if flight_no:
        arc['flight_no'] = flight_no
    if departure_at is not None:
        arc['departure_at'] = round(departure_at, 3)
    if eta_at is not None:
        arc['eta_at'] = round(eta_at, 3)
    if landed_at is not None:
        arc['landed_at'] = round(landed_at, 3)
    return arc


def strip_coordinates_recursive(
    value: Any,
    *,
    allow_prompt_coordinates: bool = False,
    scope_kind: str = 'private',
) -> Any:
    """Recursively strip raw coordinates/trails unless private owner opted in.

    Group and non-private scopes ALWAYS fail closed and strip all coordinates
    regardless of ``allow_prompt_coordinates``.
    """
    keep_coords = bool(allow_prompt_coordinates) and str(scope_kind or '').strip().lower() == 'private'
    if isinstance(value, dict):
        return {
            key: strip_coordinates_recursive(
                item,
                allow_prompt_coordinates=keep_coords,
                scope_kind=scope_kind,
            )
            for key, item in value.items()
            if keep_coords or key not in COORDINATE_AND_TRAIL_KEYS
        }
    if isinstance(value, list):
        return [
            strip_coordinates_recursive(
                item,
                allow_prompt_coordinates=keep_coords,
                scope_kind=scope_kind,
            )
            for item in value
        ]
    if isinstance(value, tuple):
        return [
            strip_coordinates_recursive(
                item,
                allow_prompt_coordinates=keep_coords,
                scope_kind=scope_kind,
            )
            for item in value
        ]
    return value


def project_travel_for_prompt(
    travel_snapshot: Any,
    *,
    config: Any = None,
    allow_prompt_coordinates: bool | None = None,
    scope_kind: str = 'private',
) -> Any:
    """Project a mobile travel snapshot for LLM prompt use honoring ``mobile.allow_prompt_coordinates``."""
    is_private = str(scope_kind or '').strip().lower() == 'private'
    if not is_private:
        return strip_coordinates_recursive(travel_snapshot, allow_prompt_coordinates=False, scope_kind=scope_kind)
    if allow_prompt_coordinates is None:
        allow = allow_prompt_coordinates_enabled(config, scope_kind='private')
    else:
        allow = bool(allow_prompt_coordinates)
    return strip_coordinates_recursive(travel_snapshot, allow_prompt_coordinates=allow, scope_kind='private')


__all__ = [
    'COORDINATE_AND_TRAIL_KEYS',
    'DEFAULT_PROACTIVE_TRAVEL_MODE',
    'DWELL_ANCHOR_KEEP_ACC_MULT',
    'DWELL_ANCHOR_KEEP_MIN_M',
    'DWELL_ANCHOR_RESET_ACC_MULT',
    'DWELL_ANCHOR_RESET_MIN_FIXES',
    'DWELL_ANCHOR_RESET_MIN_M',
    'DWELL_ANCHOR_RESET_MIN_SECONDS',
    'MOBILE_FLIGHT_ARC_RETENTION_SECONDS',
    'MOBILE_FLIGHT_JUMP_MIN_KM',
    'MOBILE_FLIGHT_JUMP_MIN_SPEED_KMH',
    'MOBILE_FLIGHT_OFFLINE_SILENCE_SECONDS',
    'MOBILE_FLIGHT_SHIELD_MAX_SECONDS',
    'MOBILE_PROACTIVE_TRAVEL_MODES',
    'MOBILE_TRAVEL_EVENT_MAX_AGE_SECONDS',
    'MOBILE_TRAVEL_EVENT_MAX_FUTURE_SECONDS',
    'MOBILE_TRAVEL_EVENT_SCHEMA',
    'MOBILE_TRAVEL_EVENT_TYPES',
    'MOBILE_TRAVEL_MAX_EVENT_TRAIL_POINTS',
    'MOBILE_TRAVEL_MAX_RECENT_EVENTS',
    'MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS',
    'MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS',
    'MOBILE_TRAVEL_MODES',
    'MOBILE_TRAVEL_PHASES',
    'MOBILE_TRAVEL_REACTION_MODES',
    'MOBILE_TRAVEL_STATIONARY_DECAY_SECONDS',
    'MOBILE_TRAVEL_TTL_SECONDS',
    'MOBILE_TRIP_PLAN_MODES',
    'MOBILE_TRIP_PLAN_STATUSES',
    'TRAIL_ACCURACY_DIST_MULT',
    'TRAIL_HAMPEL_K',
    'TRAIL_HAMPEL_MIN_SIGMA_MPS',
    'TRAIL_HAMPEL_WINDOW',
    'TRAIL_MAX_ACCURACY_M',
    'TRAIL_MAX_IMPLIED_SPEED_MPS',
    'TRAIL_MIN_DISTANCE_M',
    'TRAVEL_MODE_LABELS',
    'allow_prompt_coordinates_enabled',
    'build_flight_arc',
    'detect_server_flight_offline',
    'detect_server_landed_flight',
    'event_type_to_phase',
    'haversine_km',
    'is_airport_place',
    'merge_user_trail',
    'normalize_proactive_travel_mode',
    'normalize_trail_points',
    'normalize_travel_event_payload',
    'normalize_travel_place',
    'normalize_trip_plan_payload',
    'place_from_location_item',
    'project_travel_for_prompt',
    'strip_coordinates_recursive',
    'update_stay_anchor',
]
