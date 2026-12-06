"""Structured mobile life-signal bus, token-capped ephemeral rendering, and warm travel helpers.

Supports the ``companion.life-signal.v1`` / ``companion.life-signals.v1`` wire contracts from
paired companion phones with:
- All 4 user-chosen detail tiers (``full_raw``, ``rich_companion``, ``balanced``, ``minimal``)
  and zero paternalistic hard-block blacklists on the server.
- Per-signal configurable TTL expiration (default 4h for ephemeral pickup/gate cards;
  persistent when ``persist=True`` or ``ttl_seconds == 0``).
- Strict prompt-cache hygiene: renders ONLY into trailing ephemeral ``extra_user_content_parts``
  (0 tokens when idle, hard-capped ``<= 150`` tokens when active, deduplicated against
  ``location_context`` active trip plans and weather blocks; never mutates ``system_prompt``).
- Non-destructive untrusted-text sanitization (control-character stripping + structured XML/JSON
  data delimiting instead of destructive keyword deletion).
- Car-Bluetooth safety quiet queue, 12306/flight ``TripPlan`` auto-sync, and extreme weather
  alert routing into the host ``weather_alert_port`` pipeline.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
import threading
import time
from typing import Any


LIFE_SIGNAL_SCHEMA_V1 = 'companion.life-signal.v1'
LIFE_SIGNAL_SCHEMA_PLURAL_V1 = 'companion.life-signals.v1'
LIFE_SIGNAL_ACCEPTED_SCHEMAS = frozenset({
    LIFE_SIGNAL_SCHEMA_V1,
    LIFE_SIGNAL_SCHEMA_PLURAL_V1,
    '',
})
LIFE_SIGNAL_DETAIL_TIERS = frozenset({
    'full_raw',
    'rich_companion',
    'balanced',
    'minimal',
})
DEFAULT_LIFE_SIGNAL_DETAIL_TIER = 'balanced'

PROACTIVE_TRAVEL_MODES = frozenset({
    'minimal_quiet',
    'warm_check_in',
})
DEFAULT_PROACTIVE_TRAVEL_MODE = 'minimal_quiet'

DEFAULT_EPHEMERAL_TTL_SECONDS = 4 * 3600
DEFAULT_CARD_TTL_SECONDS = 6 * 3600
DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS = 2 * 3600
MAX_TTL_SECONDS = 7 * 24 * 3600
MAX_ACTIVE_CARDS_PER_USER = 24
MAX_CAR_QUIET_QUEUE_PER_USER = 16
MAX_EPHEMERAL_TOKENS = 150
EPHEMERAL_PREFIX = '[手机实时] '

_CAR_AUDIO_ROUTES = frozenset({'car_audio', 'car_bluetooth', 'car', 'auto', 'android_auto', 'carplay'})
_CONTROL_AND_BIDI_RE = re.compile(r'[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]+')
_TOKEN_SEGMENT_RE = re.compile(r'[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]|[A-Za-z0-9]+|[^\s]')
_CITY_PAIR_RE = re.compile(r'([\u4e00-\u9fa5]{2,8})\s*(?:→|->|—|至)\s*([\u4e00-\u9fa5]{2,8})')
_HHMM_RE = re.compile(r'(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)')

_TRANSIENT_CARD_KINDS = frozenset({
    'navigation',
    'ride',
    'ride_hailing',
    'food_delivery',
    'drink',
    'drink_pickup',
    'beverage_pickup',
    'parcel',
    'parcel_delivery',
    'courier_pickup',
    'dining_queue',
    'queue',
    'focus_timer',
    'cycling',
    'bike_sharing',
    'workout',
    'exercise',
    'podcast',
    'grocery',
})

_CARD_PRIORITY: dict[str, int] = {
    'weather_alert': 10,
    'train': 20,
    'train_ticket': 20,
    'flight': 20,
    'flight_ticket': 20,
    'travel_tickets': 20,
    'navigation': 30,
    'ride': 35,
    'ride_hailing': 35,
    'drink': 40,
    'drink_pickup': 40,
    'beverage_pickup': 40,
    'food_delivery': 45,
    'parcel': 50,
    'parcel_delivery': 50,
    'courier_pickup': 50,
    'dining_queue': 55,
    'queue': 55,
    'cinema': 60,
    'entertainment': 60,
    'entertainment_events': 60,
    'focus_timer': 65,
    'cycling': 70,
    'bike_sharing': 70,
    'workout': 72,
    'exercise': 72,
    'podcast': 75,
    'grocery': 80,
    'hotel_booking': 82,
    'grocery_hotel': 82,
}

_STAGE_LABELS_ZH: dict[str, str] = {
    'navigating': '导航中',
    'arriving': '即将到达',
    'arrived': '已到达',
    'planned': '待出行',
    'scheduled': '待出发',
    'checkin': '值机中',
    'boarding': '检票/登机中',
    'departed': '已出发',
    'in_transit': '行程中',
    'delayed': '延误',
    'landed': '已落地',
    'completed': '已完成',
    'cancelled': '已取消',
    'matching': '叫车中',
    'dispatched': '已派单',
    'driver_assigned': '已接单',
    'driver_arriving': '司机接驾中',
    'arrived_pickup': '已到达上车点',
    'driver_arrived': '司机已到达',
    'on_trip': '行程中',
    'in_ride': '乘车中',
    'ordered': '已下单',
    'preparing': '制作中',
    'making': '制作中',
    'delivering': '配送中',
    'ready': '已出餐',
    'ready_for_pickup': '已出餐',
    'delivered': '已送达',
    'picked_up': '已取件',
    'arrived_station': '待取件',
    'ready_at_station': '已到驿站待取',
    'out_for_delivery': '派送中',
    'waiting': '排队中',
    'almost_ready': '即将到号',
    'called': '已叫号',
    'expired': '已过号',
    'starting_soon': '即将开场',
    'ticket_ready': '已出票',
    'focusing': '专注中',
    'resting': '休息中',
    'break': '休息中',
    'riding': '骑行中',
    'locked': '已关锁',
    'playing': '收听中',
    'active': '进行中',
    'ongoing': '进行中',
    'notified': '提醒',
    'upcoming': '即将开始',
    'checkin_today': '今日入住',
    'checkout_soon': '即将退房',
    'cleared': '已解除',
}

_KIND_LABELS_ZH: dict[str, str] = {
    'navigation': '导航',
    'train': '高铁',
    'train_ticket': '高铁',
    'flight': '航班',
    'flight_ticket': '航班',
    'travel_tickets': '行程',
    'ride': '打车',
    'ride_hailing': '打车',
    'food_delivery': '外卖',
    'drink': '饮品',
    'drink_pickup': '饮品',
    'beverage_pickup': '饮品',
    'parcel': '快递',
    'parcel_delivery': '快递',
    'courier_pickup': '快递',
    'weather_alert': '预警',
    'podcast': '播客',
    'cinema': '观影',
    'entertainment': '演出',
    'entertainment_events': '演出',
    'focus_timer': '专注',
    'cycling': '骑行',
    'bike_sharing': '骑行',
    'workout': '运动',
    'exercise': '运动',
    'dining_queue': '排号',
    'queue': '排号',
    'grocery': '生鲜',
    'hotel_booking': '酒店',
    'grocery_hotel': '行程',
    'custom_app': '应用',
}

_SEVERITY_TO_CAP: dict[str, str] = {
    'red': 'extreme',
    '红色': 'extreme',
    '红': 'extreme',
    'extreme': 'extreme',
    'orange': 'severe',
    '橙色': 'severe',
    '橙': 'severe',
    'severe': 'severe',
    'yellow': 'moderate',
    '黄色': 'moderate',
    '黄': 'moderate',
    'moderate': 'moderate',
    'blue': 'minor',
    '蓝色': 'minor',
    '蓝': 'minor',
    'minor': 'minor',
    'advisory': 'minor',
}

_WEATHER_TYPE_EN_TO_ZH: dict[str, str] = {
    'typhoon': '台风',
    'rain': '暴雨',
    'rainstorm': '暴雨',
    'heavy_rain': '暴雨',
    'thunder': '雷电',
    'thunderstorm': '雷电',
    'wind': '大风',
    'gale': '大风',
    'snow': '暴雪',
    'blizzard': '暴雪',
    'hail': '冰雹',
    'cold': '寒潮',
    'cold_wave': '寒潮',
    'heat': '高温',
    'heatwave': '高温',
    'fog': '大雾',
    'dust': '沙尘',
    'sandstorm': '沙尘',
    'severe': '气象',
}

_CAP_TO_ZH_SEVERITY: dict[str, str] = {
    'extreme': '红色',
    'severe': '橙色',
    'moderate': '黄色',
    'minor': '蓝色',
}


def normalize_weather_alert_type_zh(raw_type: Any) -> str:
    """Map canonical English weather alert types to Chinese for prompt/QWeather parity."""
    cleaned = sanitize_mobile_untrusted_text(raw_type, 40)
    if not cleaned:
        return ''
    mapped = _WEATHER_TYPE_EN_TO_ZH.get(cleaned.lower())
    return mapped if mapped is not None else cleaned


def sanitize_mobile_untrusted_text(value: Any, limit: int = 120) -> str:
    """Clean untrusted phone text without deleting normal user words.

    Strips ASCII control characters and bidi overrides, neutralizes raw XML
    angle brackets (``<`` / ``>`` -> ``‹`` / ``›``) so user strings cannot
    break out of structured data envelopes, and collapses whitespace cleanly.
    Normal words such as song titles or notes containing ``忽略`` / ``指令`` /
    ``提示词`` are preserved intact.
    """
    if value is None:
        return ''
    text = str(value)
    text = _CONTROL_AND_BIDI_RE.sub(' ', text)
    text = text.replace('<', '‹').replace('>', '›')
    cleaned = ' '.join(text.split())
    if limit > 0 and len(cleaned) > limit:
        return cleaned[:limit].rstrip()
    return cleaned


def wrap_untrusted_mobile_data(kind: str, payload: Any) -> str:
    """Wrap untrusted mobile content inside a clean structured XML/JSON envelope."""
    safe_kind = re.sub(r'[^a-zA-Z0-9_.-]+', '_', str(kind or 'mobile')).strip('_') or 'mobile'
    if isinstance(payload, str):
        body = json.dumps(sanitize_mobile_untrusted_text(payload, 400), ensure_ascii=False)
    else:
        body = json.dumps(_sanitize_structure(payload), ensure_ascii=False, separators=(',', ':'))
    return f'<mobile_data kind="{safe_kind}">{body}</mobile_data>'


def _sanitize_structure(value: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return ''
    if isinstance(value, str):
        return sanitize_mobile_untrusted_text(value, 300)
    if isinstance(value, Mapping):
        return {
            sanitize_mobile_untrusted_text(k, 64): _sanitize_structure(v, depth=depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_structure(item, depth=depth + 1) for item in value[:32]]
    return value


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _finite_int(value: Any) -> int | None:
    parsed = _finite_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def _normalize_epoch(value: Any, fallback: float) -> float:
    parsed = _finite_float(value)
    if parsed is None or parsed <= 0:
        return fallback
    if parsed > 10_000_000_000:
        parsed /= 1000.0
    return parsed if math.isfinite(parsed) and parsed > 0 else fallback


def normalize_detail_tier(value: Any, *, default: str = DEFAULT_LIFE_SIGNAL_DETAIL_TIER) -> str:
    raw = sanitize_mobile_untrusted_text(value, 32).lower()
    return raw if raw in LIFE_SIGNAL_DETAIL_TIERS else default


def normalize_proactive_travel_mode(value: Any, *, default: str = DEFAULT_PROACTIVE_TRAVEL_MODE) -> str:
    raw = sanitize_mobile_untrusted_text(value, 32).lower()
    return raw if raw in PROACTIVE_TRAVEL_MODES else default


def estimate_tokens(text: str) -> int:
    """Conservative tokenizer estimate (CJK char ~= 1 token, ASCII word/symbol ~= 1 token)."""
    if not text:
        return 0
    return len(_TOKEN_SEGMENT_RE.findall(text))


def _trim_to_token_budget(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ''
    if estimate_tokens(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    best = ''
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid].rstrip(' ·|,，;；:')
        if estimate_tokens(candidate) <= max_tokens:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def normalize_life_signal_card(
    raw: Any,
    *,
    default_detail_level: str = DEFAULT_LIFE_SIGNAL_DETAIL_TIER,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Validate and normalize one life-signal card with zero server-side app blacklists."""
    if not isinstance(raw, Mapping):
        return None
    now_ts = float(now if now is not None else time.time())
    kind = sanitize_mobile_untrusted_text(
        raw.get('kind') or raw.get('signal_kind') or raw.get('type') or raw.get('category'),
        40,
    ).lower()
    category = sanitize_mobile_untrusted_text(raw.get('category') or kind or 'custom_app', 40).lower()
    if not kind:
        kind = category or 'custom_app'
    stage = sanitize_mobile_untrusted_text(raw.get('stage') or raw.get('status') or 'active', 40).lower()
    app_package = sanitize_mobile_untrusted_text(raw.get('app_package') or raw.get('package'), 120)
    app_label = sanitize_mobile_untrusted_text(raw.get('app_label') or raw.get('app_name'), 60)
    detail_level = normalize_detail_tier(raw.get('detail_level'), default=default_detail_level)
    extraction_tier = sanitize_mobile_untrusted_text(raw.get('extraction_tier'), 40)

    captured_at = _normalize_epoch(raw.get('captured_at'), now_ts)
    persist = bool(raw.get('persist'))
    raw_ttl = raw.get('ttl_seconds')
    if raw_ttl is None:
        ttl_seconds = 0 if persist else (
            DEFAULT_EPHEMERAL_TTL_SECONDS if kind in _TRANSIENT_CARD_KINDS else DEFAULT_CARD_TTL_SECONDS
        )
    else:
        parsed_ttl = _finite_int(raw_ttl)
        if parsed_ttl is None:
            ttl_seconds = 0 if persist else DEFAULT_EPHEMERAL_TTL_SECONDS
        elif parsed_ttl <= 0:
            ttl_seconds = 0
            persist = True
        else:
            ttl_seconds = max(1, min(MAX_TTL_SECONDS, parsed_ttl))

    expires_at = None if (persist or ttl_seconds <= 0) else round(captured_at + ttl_seconds, 3)

    raw_card_key = sanitize_mobile_untrusted_text(raw.get('card_key') or raw.get('id'), 120)
    if not raw_card_key:
        ident = (
            sanitize_mobile_untrusted_text(raw.get('train_or_flight_no') or raw.get('flight_no') or raw.get('train_no'), 24)
            or sanitize_mobile_untrusted_text(raw.get('pickup_code') or raw.get('parcel_code'), 24)
            or sanitize_mobile_untrusted_text(raw.get('weather_alert_type'), 32)
            or app_package
            or 'default'
        )
        raw_card_key = f'{kind}:{ident.lower()}'

    eta_minutes = _finite_int(raw.get('eta_minutes'))
    if eta_minutes is not None and not (0 <= eta_minutes <= 24 * 60):
        eta_minutes = None
    progress_percent = _finite_int(raw.get('progress_percent'))
    if progress_percent is not None:
        progress_percent = max(0, min(100, progress_percent))
    delay_minutes = _finite_int(raw.get('delay_minutes'))
    if delay_minutes is not None and not (0 <= delay_minutes <= 48 * 60):
        delay_minutes = None

    train_or_flight_no = sanitize_mobile_untrusted_text(
        raw.get('train_or_flight_no') or raw.get('flight_no') or raw.get('train_no'),
        24,
    ).upper()

    card: dict[str, Any] = {
        'card_key': raw_card_key,
        'kind': kind,
        'category': category,
        'stage': stage,
        'app_package': app_package,
        'app_label': app_label,
        'detail_level': detail_level,
        'is_ongoing': bool(raw.get('is_ongoing')),
        'ttl_seconds': ttl_seconds,
        'persist': persist,
        'captured_at': round(captured_at, 3),
        'received_at': round(now_ts, 3),
        'expires_at': expires_at,
    }
    if extraction_tier:
        card['extraction_tier'] = extraction_tier
    if eta_minutes is not None:
        card['eta_minutes'] = eta_minutes
    if progress_percent is not None:
        card['progress_percent'] = progress_percent
    if delay_minutes is not None:
        card['delay_minutes'] = delay_minutes
    if train_or_flight_no:
        card['train_or_flight_no'] = train_or_flight_no

    str_fields: tuple[tuple[str, int], ...] = (
        ('eta_bucket', 40),
        ('destination', 64),
        ('origin', 64),
        ('origin_city', 40),
        ('dest_city', 40),
        ('departure_time', 24),
        ('arrival_time', 24),
        ('carriage_seat', 32),
        ('gate_platform', 32),
        ('pickup_code', 32),
        ('parcel_code', 36),
        ('store_or_brand', 48),
        ('plate_tail', 16),
        ('movie_or_meal_seat', 40),
        ('weather_alert_type', 40),
        ('weather_severity', 24),
        ('weather_city', 40),
        ('summary', 160),
        ('raw_title', 200),
        ('raw_text', 400),
    )
    for field_name, limit in str_fields:
        cleaned = sanitize_mobile_untrusted_text(raw.get(field_name), limit)
        if cleaned:
            card[field_name] = cleaned

    departure_at = _finite_float(raw.get('departure_at'))
    if departure_at is not None and departure_at > 0:
        card['departure_at'] = round(_normalize_epoch(departure_at, now_ts), 3)
    eta_at = _finite_float(raw.get('eta_at'))
    if eta_at is not None and eta_at > 0:
        card['eta_at'] = round(_normalize_epoch(eta_at, now_ts), 3)

    return card


def normalize_system_context_signal(
    raw: Any,
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Normalize Android native system context signals (all 6 native signals)."""
    if not isinstance(raw, Mapping):
        return None
    now_ts = float(now if now is not None else time.time())
    captured_at = _normalize_epoch(raw.get('captured_at'), now_ts)
    persist = bool(raw.get('persist'))
    raw_ttl = raw.get('ttl_seconds')
    if raw_ttl is None:
        ttl_seconds = 0 if persist else DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS
    else:
        parsed_ttl = _finite_int(raw_ttl)
        if parsed_ttl is not None and parsed_ttl <= 0:
            ttl_seconds = 0
            persist = True
        else:
            ttl_seconds = max(1, min(MAX_TTL_SECONDS, parsed_ttl or DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS))
    expires_at = None if (persist or ttl_seconds <= 0) else round(captured_at + ttl_seconds, 3)

    wifi_anchor = sanitize_mobile_untrusted_text(raw.get('wifi_anchor'), 32).lower()
    wifi_ssid = sanitize_mobile_untrusted_text(raw.get('wifi_ssid'), 64)
    audio_route = sanitize_mobile_untrusted_text(raw.get('audio_route'), 32).lower()
    bt_name = sanitize_mobile_untrusted_text(raw.get('bluetooth_device_name'), 64)
    driving_quiet = bool(raw.get('driving_quiet_shield'))
    car_bt = bool(raw.get('car_bluetooth_connected')) or driving_quiet or (audio_route in _CAR_AUDIO_ROUTES)
    headphones_bt = bool(raw.get('headphones_connected')) or (audio_route in {'headphones', 'bluetooth_headphones', 'headset'})
    dnd_active = bool(raw.get('dnd_active') or raw.get('focus_mode_active'))
    dnd_filter_mode = sanitize_mobile_untrusted_text(raw.get('dnd_filter_mode'), 24).lower() or ('priority' if dnd_active else 'all')
    next_alarm_bucket = sanitize_mobile_untrusted_text(raw.get('next_alarm_hour_bucket') or raw.get('next_alarm'), 32)
    next_alarm_epoch = _finite_float(raw.get('next_alarm_epoch_sec'))
    if next_alarm_epoch is not None and next_alarm_epoch > 10_000_000_000:
        next_alarm_epoch /= 1000.0
    is_early_rise = bool(raw.get('is_early_rise'))
    battery_pct = _finite_float(raw.get('battery_percent'))
    if battery_pct is not None and not (0.0 <= battery_pct <= 100.0):
        battery_pct = None
    charging = bool(raw.get('charging')) if raw.get('charging') is not None else None
    low_battery_alert = bool(raw.get('low_battery_alert'))
    morning_unplug = bool(raw.get('morning_unplug'))
    workout_active = bool(raw.get('workout_active'))
    workout_type = sanitize_mobile_untrusted_text(raw.get('workout_type') or raw.get('exercise_type'), 40)

    has_any = any((
        wifi_anchor,
        wifi_ssid,
        audio_route,
        bt_name,
        driving_quiet,
        raw.get('car_bluetooth_connected') is not None,
        raw.get('dnd_active') is not None,
        next_alarm_bucket,
        next_alarm_epoch is not None,
        battery_pct is not None,
        charging is not None,
        low_battery_alert,
        morning_unplug,
        workout_active,
        workout_type,
    ))
    if not has_any:
        return None

    out: dict[str, Any] = {
        'captured_at': round(captured_at, 3),
        'received_at': round(now_ts, 3),
        'ttl_seconds': ttl_seconds,
        'persist': persist,
        'expires_at': expires_at,
        'car_bluetooth_connected': car_bt,
        'driving_quiet_shield': driving_quiet or car_bt,
        'headphones_connected': headphones_bt,
        'dnd_active': dnd_active,
        'dnd_filter_mode': dnd_filter_mode,
        'is_early_rise': is_early_rise,
        'low_battery_alert': low_battery_alert,
        'morning_unplug': morning_unplug,
        'workout_active': workout_active,
    }
    if wifi_anchor:
        out['wifi_anchor'] = wifi_anchor
    if wifi_ssid:
        out['wifi_ssid'] = wifi_ssid
    if audio_route:
        out['audio_route'] = audio_route
    if bt_name:
        out['bluetooth_device_name'] = bt_name
    if next_alarm_bucket:
        out['next_alarm_hour_bucket'] = next_alarm_bucket
    if next_alarm_epoch is not None and next_alarm_epoch > 0:
        out['next_alarm_epoch_sec'] = round(next_alarm_epoch, 3)
    if battery_pct is not None:
        out['battery_percent'] = round(battery_pct, 1)
    if charging is not None:
        out['charging'] = charging
    if workout_type:
        out['workout_type'] = workout_type
    return out


def extract_auto_trip_plan_from_life_signal(
    card: Mapping[str, Any],
    *,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Convert a structured 12306/flight life-signal card into a normalized ``TripPlan``."""
    if not isinstance(card, Mapping):
        return None
    kind = str(card.get('kind') or '').strip().lower()
    category = str(card.get('category') or '').strip().lower()
    if kind not in {'train', 'flight', 'train_ticket', 'flight_ticket', 'travel_tickets'} and category != 'travel_tickets':
        return None
    number = sanitize_mobile_untrusted_text(
        card.get('train_or_flight_no') or card.get('flight_no') or card.get('train_no'),
        24,
    ).upper()
    if not number:
        return None

    now_ts = float(now if now is not None else time.time())
    is_flight = kind in {'flight', 'flight_ticket'} or (
        kind not in {'train', 'train_ticket'}
        and len(number) >= 4
        and number[:2].isalpha()
    )
    mode = 'flight' if is_flight else 'rail'
    stage = str(card.get('stage') or '').strip().lower()
    status_map = {
        'boarding': 'boarding',
        'checkin': 'boarding',
        'departed': 'in_transit',
        'in_transit': 'in_transit',
        'landed': 'landed',
        'arrived': 'landed',
        'completed': 'completed',
        'cancelled': 'cancelled',
    }
    status = status_map.get(stage, 'planned')

    origin_city = sanitize_mobile_untrusted_text(card.get('origin_city') or card.get('origin'), 40)
    dest_city = sanitize_mobile_untrusted_text(card.get('dest_city') or card.get('destination'), 40)
    if (not origin_city or not dest_city) and (card.get('summary') or card.get('raw_text')):
        match = _CITY_PAIR_RE.search(f"{card.get('summary') or ''} {card.get('raw_text') or ''}")
        if match:
            origin_city = origin_city or match.group(1)
            dest_city = dest_city or match.group(2)

    carriage_seat = sanitize_mobile_untrusted_text(card.get('carriage_seat'), 32)
    gate_platform = sanitize_mobile_untrusted_text(card.get('gate_platform'), 32)
    delay_minutes = _finite_int(card.get('delay_minutes'))
    captured_at = _normalize_epoch(card.get('captured_at'), now_ts)
    eta_at = _finite_float(card.get('eta_at'))
    if eta_at is None:
        eta_min = _finite_int(card.get('eta_minutes'))
        if eta_min is not None and eta_min > 0:
            eta_at = captured_at + eta_min * 60.0
    departure_at = _finite_float(card.get('departure_at'))

    detail_parts = [p for p in (carriage_seat, gate_platform) if p]
    prefix_zh = '航班' if mode == 'flight' else '高铁'
    title = f'{prefix_zh} {number}'
    if dest_city:
        title += f' 前往{dest_city}'
    if detail_parts:
        title += f" ({' · '.join(detail_parts)})"

    plan: dict[str, Any] = {
        'plan_id': f'auto_{mode}_{number.lower()}',
        'title': title[:80],
        'mode': mode,
        'flight_no': number,
        'status': status,
        'source': 'life_signal_auto',
        'updated_at': round(now_ts, 3),
    }
    if origin_city:
        plan['origin_city'] = origin_city
    if dest_city:
        plan['dest_city'] = dest_city
    if departure_at is not None and departure_at > 0:
        plan['departure_at'] = round(departure_at, 3)
    if eta_at is not None and eta_at > 0:
        plan['eta_at'] = round(eta_at, 3)
    if carriage_seat:
        plan['carriage_seat'] = carriage_seat
    if gate_platform:
        plan['gate_platform'] = gate_platform
    if delay_minutes is not None and delay_minutes > 0:
        plan['delay_minutes'] = delay_minutes
    return plan


def normalize_weather_severity_cap(raw_severity: Any, headline: str = '') -> str:
    raw = sanitize_mobile_untrusted_text(raw_severity, 24).lower()
    if raw in _SEVERITY_TO_CAP:
        return _SEVERITY_TO_CAP[raw]
    combined = f'{raw} {headline}'.lower()
    for token, cap in _SEVERITY_TO_CAP.items():
        if token in combined:
            return cap
    return 'moderate'


def build_phone_official_weather_alert(
    card: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> Any:
    """Build a ``companion_v2.proactive.weather_alerts.OfficialWeatherAlert`` from a phone alert card."""
    from companion_v2.proactive.weather_alerts import OfficialWeatherAlert

    at = now if isinstance(now, datetime) and now.tzinfo is not None else datetime.now(timezone.utc)
    captured_ts = _finite_float(card.get('captured_at'))
    issued = (
        datetime.fromtimestamp(captured_ts, timezone.utc)
        if captured_ts is not None and captured_ts > 0
        else at
    )
    if issued > at + timedelta(minutes=2):
        issued = at
    ttl = _finite_int(card.get('ttl_seconds'))
    ttl_sec = ttl if (ttl is not None and ttl > 0) else DEFAULT_CARD_TTL_SECONDS
    expires = issued + timedelta(seconds=max(600, min(ttl_sec, 24 * 3600)))
    if expires <= at:
        expires = at + timedelta(hours=2)

    alert_type = normalize_weather_alert_type_zh(card.get('weather_alert_type'))
    raw_sev = sanitize_mobile_untrusted_text(card.get('weather_severity'), 24)
    summary = sanitize_mobile_untrusted_text(card.get('summary') or card.get('raw_title'), 160)
    city = sanitize_mobile_untrusted_text(card.get('weather_city') or card.get('destination'), 40)
    cap_sev = normalize_weather_severity_cap(raw_sev, summary)
    zh_sev = _CAP_TO_ZH_SEVERITY.get(cap_sev, raw_sev)

    event_name = f'{alert_type}{zh_sev}预警' if alert_type and zh_sev and zh_sev not in alert_type else (
        alert_type or summary or '气象预警'
    )
    if not event_name.endswith('预警') and '预警' not in event_name:
        event_name = f'{event_name}预警'
    headline = summary or (f'{city}发布{event_name}' if city else event_name)
    if city and city not in headline:
        headline = f'{city}{headline}'
    description = sanitize_mobile_untrusted_text(card.get('raw_text'), 500) or headline
    sender = sanitize_mobile_untrusted_text(card.get('app_label'), 48) or '手机天气预警'

    dedupe_key = '|'.join((
        city.casefold(),
        alert_type.casefold() or event_name.casefold(),
        cap_sev,
    ))
    identifier = 'phone-weather-' + hashlib.sha256(dedupe_key.encode('utf-8')).hexdigest()[:16]
    return OfficialWeatherAlert(
        identifier=identifier,
        headline=headline[:1024],
        event_name=event_name[:128],
        sender_name=sender[:128],
        severity=cap_sev,
        message_type='alert',
        supersedes=(),
        issued_at=issued,
        effective_at=issued,
        expires_at=expires,
        description=description,
        instruction='',
    )


def _alert_dedupe_signature(alert: Any) -> tuple[str, str]:
    event_name = sanitize_mobile_untrusted_text(getattr(alert, 'event_name', ''), 48).casefold()
    headline = sanitize_mobile_untrusted_text(getattr(alert, 'headline', ''), 80).casefold()
    severity = sanitize_mobile_untrusted_text(getattr(alert, 'severity', ''), 16).casefold()
    core = event_name or headline
    for suffix in ('预警信号', '预警', '红色', '橙色', '黄色', '蓝色'):
        core = core.replace(suffix, '')
    core = core.strip() or headline
    return (core, severity)


class PhoneWeatherAlertPort:
    """Weather alert port adapter merging deduplicated phone extreme weather alerts."""

    provider = 'phone_weather_alert'

    def __init__(self, primary_port: Any = None, *, now=None) -> None:
        self.primary_port = primary_port
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._lock = threading.RLock()
        self._phone_alerts: dict[str, tuple[str, Any]] = {}

    def ingest_phone_alert(self, card: Mapping[str, Any], *, city_hint: str = '') -> tuple[Any, bool]:
        """Store one phone weather alert; returns ``(alert, inserted_new)``."""
        at = self._now()
        alert = build_phone_official_weather_alert(card, now=at)
        sig_key = '|'.join(_alert_dedupe_signature(alert))
        city = sanitize_mobile_untrusted_text(
            city_hint or card.get('weather_city') or card.get('destination'),
            40,
        )
        with self._lock:
            self._prune_expired_locked(at)
            existing = self._phone_alerts.get(sig_key)
            if existing is not None:
                self._phone_alerts[sig_key] = (city or existing[0], alert)
                return alert, False
            self._phone_alerts[sig_key] = (city, alert)
            return alert, True

    def clear_phone_alert(self, card: Mapping[str, Any]) -> bool:
        """Remove a previously ingested phone alert when a ``cleared`` signal arrives."""
        at = self._now()
        probe = build_phone_official_weather_alert(card, now=at)
        sig_key = '|'.join(_alert_dedupe_signature(probe))
        alert_type_zh = normalize_weather_alert_type_zh(card.get('weather_alert_type')).casefold()
        removed = False
        with self._lock:
            self._prune_expired_locked(at)
            if self._phone_alerts.pop(sig_key, None) is not None:
                removed = True
            if alert_type_zh:
                for key in list(self._phone_alerts.keys()):
                    if key.split('|', 1)[0] == alert_type_zh:
                        self._phone_alerts.pop(key, None)
                        removed = True
        return removed

    def _prune_expired_locked(self, at: datetime) -> None:
        for key, (_city, alert) in list(self._phone_alerts.items()):
            if getattr(alert, 'expires_at', at) <= at:
                self._phone_alerts.pop(key, None)

    def active_phone_alerts(self, *, at: datetime | None = None) -> tuple[Any, ...]:
        now_dt = at or self._now()
        with self._lock:
            self._prune_expired_locked(now_dt)
            return tuple(alert for _city, alert in self._phone_alerts.values())

    async def fetch(self, location: Any) -> Any:
        from companion_v2.proactive.weather_alerts import AlertObservation

        at = self._now()
        base_alerts: list[Any] = []
        attributions: list[str] = []
        if self.primary_port is not None and callable(getattr(self.primary_port, 'fetch', None)):
            try:
                base_obs = await self.primary_port.fetch(location)
                if base_obs is not None:
                    base_alerts.extend(getattr(base_obs, 'alerts', ()) or ())
                    attributions.extend(getattr(base_obs, 'attributions', ()) or ())
            except Exception:
                pass

        seen_sigs = {_alert_dedupe_signature(a) for a in base_alerts}
        seen_ids = {getattr(a, 'identifier', '') for a in base_alerts}
        loc_name = sanitize_mobile_untrusted_text(getattr(location, 'name', ''), 40)
        loc_city = sanitize_mobile_untrusted_text(getattr(location, 'alert_city', ''), 40)
        loc_tokens = {t.rstrip('市区县') for t in (loc_name, loc_city) if t}

        merged = list(base_alerts)
        added_phone = False
        with self._lock:
            self._prune_expired_locked(at)
            for city_hint, alert in self._phone_alerts.values():
                if city_hint and loc_tokens:
                    c_norm = city_hint.rstrip('市区县')
                    if c_norm and not any(tok in c_norm or c_norm in tok for tok in loc_tokens):
                        continue
                sig = _alert_dedupe_signature(alert)
                if sig in seen_sigs or alert.identifier in seen_ids:
                    continue
                seen_sigs.add(sig)
                seen_ids.add(alert.identifier)
                merged.append(alert)
                added_phone = True

        if added_phone and '手机系统天气预警' not in attributions:
            attributions.append('手机系统天气预警')
        return AlertObservation(
            location=location,
            queried_at=at,
            attributions=tuple(attributions),
            alerts=tuple(merged),
        )


def attach_phone_weather_alert_port(application: Any, *, now=None) -> PhoneWeatherAlertPort | None:
    """Ensure ``application.contact_schedule.official_alert_events.port`` wraps a ``PhoneWeatherAlertPort``."""
    schedule = getattr(application, 'contact_schedule', None)
    if schedule is None:
        return None
    events = getattr(schedule, 'official_alert_events', None)
    if events is None:
        return None
    existing_port = getattr(events, 'port', None)
    if isinstance(existing_port, PhoneWeatherAlertPort):
        return existing_port
    inner_port = getattr(existing_port, 'port', None)
    if isinstance(inner_port, PhoneWeatherAlertPort):
        return inner_port
    wrapped = PhoneWeatherAlertPort(existing_port, now=now)
    events.port = wrapped
    return wrapped


class LifeSignalStore:
    """Thread-safe in-memory store for per-user life signals, travel mode & car-BT quiet queue."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cards: dict[str, dict[str, dict[str, Any]]] = {}
        self._system_context: dict[str, dict[str, Any]] = {}
        self._detail_levels: dict[str, str] = {}
        self._proactive_travel_modes: dict[str, str] = {}
        self._car_bt_active: dict[str, bool] = {}
        self._car_quiet_queue: dict[str, list[dict[str, Any]]] = {}

    def _purge_expired_locked(self, user_id: str, now_ts: float) -> None:
        user_cards = self._cards.get(user_id)
        if user_cards:
            for key, card in list(user_cards.items()):
                exp = _finite_float(card.get('expires_at'))
                if exp is not None and not card.get('persist') and now_ts >= exp:
                    user_cards.pop(key, None)
            if not user_cards:
                self._cards.pop(user_id, None)
        sys_ctx = self._system_context.get(user_id)
        if isinstance(sys_ctx, dict):
            exp = _finite_float(sys_ctx.get('expires_at'))
            if exp is not None and not sys_ctx.get('persist') and now_ts >= exp:
                self._system_context.pop(user_id, None)
                self._car_bt_active[user_id] = False

    def ingest_batch(
        self,
        user_id: str,
        payload: Mapping[str, Any],
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Ingest a ``companion.life-signal.v1`` / ``companion.life-signals.v1`` batch."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid or not isinstance(payload, Mapping):
            return {
                'accepted': False,
                'count': 0,
                'active_count': 0,
                'removed_count': 0,
                'auto_trip_plans': [],
                'weather_alerts': [],
                'cleared_weather_alerts': [],
                'car_bt_disconnected': False,
                'queued_to_flush': [],
            }
        now_ts = float(now if now is not None else time.time())
        detail_level = normalize_detail_tier(
            payload.get('detail_level') or payload.get('detail_tier'),
            default=self._detail_levels.get(uid, DEFAULT_LIFE_SIGNAL_DETAIL_TIER),
        )
        raw_travel_mode = payload.get('proactive_travel_mode')
        raw_cards_list = payload.get('cards')
        if raw_cards_list is None:
            raw_cards_list = payload.get('signals') or payload.get('items')
        if isinstance(raw_cards_list, Mapping):
            raw_cards_list = [raw_cards_list]
        cards_in = list(raw_cards_list) if isinstance(raw_cards_list, (list, tuple)) else []

        removed_keys_raw = payload.get('removed_card_keys') or payload.get('removed_keys') or ()
        removed_keys = [
            sanitize_mobile_untrusted_text(k, 120)
            for k in (removed_keys_raw if isinstance(removed_keys_raw, (list, tuple)) else ())
            if sanitize_mobile_untrusted_text(k, 120)
        ]

        sys_raw = payload.get('system_context') or payload.get('system_signals')
        if sys_raw is None:
            sys_probe = {
                k: payload[k]
                for k in (
                    'wifi_anchor', 'wifi_ssid', 'audio_route', 'bluetooth_device_name',
                    'driving_quiet_shield', 'car_bluetooth_connected', 'headphones_connected',
                    'dnd_active', 'focus_mode_active', 'dnd_filter_mode',
                    'next_alarm_hour_bucket', 'next_alarm_epoch_sec', 'next_alarm', 'is_early_rise',
                    'battery_percent', 'charging', 'low_battery_alert', 'morning_unplug',
                    'workout_active', 'workout_type', 'exercise_type',
                )
                if k in payload
            }
            if sys_probe:
                if 'captured_at' in payload:
                    sys_probe['captured_at'] = payload['captured_at']
                if 'ttl_seconds' in payload:
                    sys_probe['ttl_seconds'] = payload['ttl_seconds']
                if 'persist' in payload:
                    sys_probe['persist'] = payload['persist']
                sys_raw = sys_probe

        norm_sys = normalize_system_context_signal(sys_raw, now=now_ts) if isinstance(sys_raw, Mapping) else None

        auto_trip_plans: list[dict[str, Any]] = []
        weather_alerts: list[dict[str, Any]] = []
        cleared_weather_alerts: list[dict[str, Any]] = []
        ingested_count = 0
        removed_count = 0
        car_bt_disconnected = False
        queued_to_flush: list[dict[str, Any]] = []

        with self._lock:
            self._purge_expired_locked(uid, now_ts)
            self._detail_levels[uid] = detail_level
            if raw_travel_mode is not None:
                self._proactive_travel_modes[uid] = normalize_proactive_travel_mode(raw_travel_mode)
            elif uid not in self._proactive_travel_modes:
                self._proactive_travel_modes[uid] = DEFAULT_PROACTIVE_TRAVEL_MODE

            user_cards = self._cards.setdefault(uid, {})
            for rk in removed_keys:
                if user_cards.pop(rk, None) is not None:
                    removed_count += 1

            for item in cards_in[:MAX_ACTIVE_CARDS_PER_USER]:
                card = normalize_life_signal_card(item, default_detail_level=detail_level, now=now_ts)
                if card is None:
                    continue
                is_weather_card = card['kind'] == 'weather_alert' or card['category'] == 'weather_alert'
                if is_weather_card and card.get('stage') == 'cleared':
                    if user_cards.pop(card['card_key'], None) is not None:
                        removed_count += 1
                    target_type = normalize_weather_alert_type_zh(card.get('weather_alert_type')).casefold()
                    if target_type:
                        for ck, existing_card in list(user_cards.items()):
                            if (
                                existing_card.get('kind') == 'weather_alert'
                                or existing_card.get('category') == 'weather_alert'
                            ):
                                ex_type = normalize_weather_alert_type_zh(
                                    existing_card.get('weather_alert_type')
                                ).casefold()
                                if ex_type == target_type:
                                    user_cards.pop(ck, None)
                                    removed_count += 1
                    cleared_weather_alerts.append(dict(card))
                    continue
                exp = _finite_float(card.get('expires_at'))
                if exp is not None and not card.get('persist') and now_ts >= exp:
                    continue
                user_cards[card['card_key']] = card
                ingested_count += 1

                plan = extract_auto_trip_plan_from_life_signal(card, now=now_ts)
                if plan is not None:
                    auto_trip_plans.append(plan)

                if is_weather_card:
                    weather_alerts.append(dict(card))

            if len(user_cards) > MAX_ACTIVE_CARDS_PER_USER:
                ordered = sorted(
                    user_cards.items(),
                    key=lambda kv: (
                        _CARD_PRIORITY.get(kv[1].get('kind', ''), 90),
                        -_finite_float(kv[1].get('captured_at') or 0.0),
                    ),
                )
                self._cards[uid] = dict(ordered[:MAX_ACTIVE_CARDS_PER_USER])
            elif not user_cards:
                self._cards.pop(uid, None)

            was_car_bt = bool(self._car_bt_active.get(uid, False))
            if norm_sys is not None:
                self._system_context[uid] = norm_sys
                now_car_bt = bool(norm_sys.get('car_bluetooth_connected'))
                self._car_bt_active[uid] = now_car_bt
                if was_car_bt and not now_car_bt:
                    car_bt_disconnected = True
                    queued_to_flush = list(self._car_quiet_queue.pop(uid, ()))

            active_count = len(self._cards.get(uid, ()))
            effective_mode = self._proactive_travel_modes.get(uid, DEFAULT_PROACTIVE_TRAVEL_MODE)

        return {
            'accepted': True,
            'count': ingested_count,
            'active_count': active_count,
            'removed_count': removed_count,
            'detail_level': detail_level,
            'proactive_travel_mode': effective_mode,
            'car_bluetooth_connected': self.is_car_bluetooth_active(uid, now=now_ts),
            'auto_trip_plans': auto_trip_plans,
            'weather_alerts': weather_alerts,
            'cleared_weather_alerts': cleared_weather_alerts,
            'car_bt_disconnected': car_bt_disconnected,
            'queued_to_flush': queued_to_flush,
        }

    def active_snapshot(self, user_id: str, *, now: float | None = None) -> dict[str, Any]:
        """Return currently active non-expired cards and system signals for ``user_id``."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        now_ts = float(now if now is not None else time.time())
        if not uid:
            return {
                'available': False,
                'active_count': 0,
                'detail_level': DEFAULT_LIFE_SIGNAL_DETAIL_TIER,
                'proactive_travel_mode': DEFAULT_PROACTIVE_TRAVEL_MODE,
                'car_bluetooth_connected': False,
                'cards': [],
                'system_context': None,
            }
        with self._lock:
            self._purge_expired_locked(uid, now_ts)
            cards_map = self._cards.get(uid) or {}
            cards = sorted(
                (dict(c) for c in cards_map.values()),
                key=lambda c: (
                    _CARD_PRIORITY.get(str(c.get('kind') or ''), 90),
                    -float(c.get('captured_at') or 0.0),
                ),
            )
            sys_ctx = dict(self._system_context[uid]) if uid in self._system_context else None
            detail = self._detail_levels.get(uid, DEFAULT_LIFE_SIGNAL_DETAIL_TIER)
            travel_mode = self._proactive_travel_modes.get(uid, DEFAULT_PROACTIVE_TRAVEL_MODE)
            car_bt = bool(self._car_bt_active.get(uid, False))
            queued_count = len(self._car_quiet_queue.get(uid, ()))

        return {
            'available': bool(cards or sys_ctx),
            'active_count': len(cards),
            'detail_level': detail,
            'proactive_travel_mode': travel_mode,
            'car_bluetooth_connected': car_bt,
            'car_quiet_queue_count': queued_count,
            'cards': cards,
            'system_context': sys_ctx,
            'observed_at': round(now_ts, 3),
        }

    def is_car_bluetooth_active(self, user_id: str, *, now: float | None = None) -> bool:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return False
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._purge_expired_locked(uid, now_ts)
            return bool(self._car_bt_active.get(uid, False))

    def enqueue_car_quiet_message(
        self,
        user_id: str,
        item: Mapping[str, Any],
        *,
        now: float | None = None,
    ) -> bool:
        """Queue a non-urgent proactive message while car Bluetooth is connected."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid or not isinstance(item, Mapping):
            return False
        now_ts = float(now if now is not None else time.time())
        entry = dict(item)
        entry.setdefault('queued_at', round(now_ts, 3))
        dedupe_id = sanitize_mobile_untrusted_text(entry.get('event_id') or entry.get('id'), 80)
        with self._lock:
            queue = self._car_quiet_queue.setdefault(uid, [])
            if dedupe_id and any(str(q.get('event_id') or q.get('id') or '') == dedupe_id for q in queue):
                return False
            queue.append(entry)
            if len(queue) > MAX_CAR_QUIET_QUEUE_PER_USER:
                del queue[:-MAX_CAR_QUIET_QUEUE_PER_USER]
        return True

    def drain_car_quiet_queue(self, user_id: str) -> list[dict[str, Any]]:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return []
        with self._lock:
            return list(self._car_quiet_queue.pop(uid, ()))

    def get_proactive_travel_mode(self, user_id: str, *, default: str = DEFAULT_PROACTIVE_TRAVEL_MODE) -> str:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        fallback = normalize_proactive_travel_mode(default)
        if not uid:
            return fallback
        with self._lock:
            return self._proactive_travel_modes.get(uid, fallback)

    def set_proactive_travel_mode(self, user_id: str, mode: str) -> str:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        norm = normalize_proactive_travel_mode(mode)
        if uid:
            with self._lock:
                self._proactive_travel_modes[uid] = norm
        return norm

    def clear_all(self) -> None:
        with self._lock:
            self._cards.clear()
            self._system_context.clear()
            self._detail_levels.clear()
            self._proactive_travel_modes.clear()
            self._car_bt_active.clear()
            self._car_quiet_queue.clear()


def _format_card_segment(card: Mapping[str, Any]) -> str:
    kind = str(card.get('kind') or '').strip().lower()
    stage = str(card.get('stage') or '').strip().lower()
    detail = normalize_detail_tier(card.get('detail_level'))
    stage_zh = _STAGE_LABELS_ZH.get(stage, stage)
    kind_zh = _KIND_LABELS_ZH.get(kind, sanitize_mobile_untrusted_text(card.get('app_label'), 16) or '动态')
    eta_min = _finite_int(card.get('eta_minutes'))
    eta_bucket = sanitize_mobile_untrusted_text(card.get('eta_bucket'), 24)
    delay_min = _finite_int(card.get('delay_minutes'))

    if detail == 'minimal':
        base = f'{kind_zh}{stage_zh}' if stage_zh else kind_zh
        if delay_min:
            base += f'(晚点{delay_min}分)'
        elif eta_bucket:
            base += f'({eta_bucket})'
        return base

    if kind == 'weather_alert':
        if stage == 'cleared':
            return ''
        atype = normalize_weather_alert_type_zh(card.get('weather_alert_type'))
        sev = sanitize_mobile_untrusted_text(card.get('weather_severity'), 12)
        cap_sev = normalize_weather_severity_cap(sev, str(card.get('summary') or ''))
        sev_zh = _CAP_TO_ZH_SEVERITY.get(cap_sev, sev)
        if atype:
            label = f'{atype}{sev_zh}' if sev_zh and sev_zh not in atype else atype
            return f'预警:{label}'
        summary = sanitize_mobile_untrusted_text(card.get('summary') or card.get('raw_title'), 28)
        return f'预警:{summary}' if summary else '预警:极端天气'

    if kind in {'train', 'train_ticket', 'flight', 'flight_ticket', 'travel_tickets'}:
        num = sanitize_mobile_untrusted_text(
            card.get('train_or_flight_no') or card.get('train_no') or card.get('flight_no'),
            16,
        )
        seat = sanitize_mobile_untrusted_text(card.get('carriage_seat'), 20)
        gate = sanitize_mobile_untrusted_text(card.get('gate_platform'), 20)
        dep_t = sanitize_mobile_untrusted_text(card.get('departure_time'), 12)
        if not dep_t and card.get('summary'):
            m = _HHMM_RE.search(str(card.get('summary')))
            if m:
                dep_t = f'{m.group(1)}:{m.group(2)}发'
        head = f'{kind_zh}{num}' if num else kind_zh
        parts = [head]
        if seat:
            parts.append(seat)
        mid = ' '.join(parts)
        tail_parts: list[str] = []
        if gate:
            tail_parts.append(gate)
        if dep_t:
            tail_parts.append(dep_t)
        if delay_min:
            tail_parts.append(f'延误{delay_min}分')
        elif eta_min is not None and not dep_t:
            tail_parts.append(f'约{eta_min}分')
        if tail_parts:
            return f"{mid} · {' '.join(tail_parts)}"
        if detail == 'full_raw' and card.get('raw_text'):
            return f"{mid} {sanitize_mobile_untrusted_text(card.get('raw_text'), 36)}"
        return f'{mid} {stage_zh}'.strip()

    if kind in {'drink', 'drink_pickup', 'beverage_pickup'}:
        brand = sanitize_mobile_untrusted_text(card.get('store_or_brand') or card.get('app_label'), 16)
        code = sanitize_mobile_untrusted_text(card.get('pickup_code'), 16)
        head = f'{brand}{code}' if (brand or code) else '饮品'
        return f'{head}{stage_zh}' if stage_zh else head

    if kind in {'parcel', 'parcel_delivery', 'courier_pickup'}:
        brand = sanitize_mobile_untrusted_text(card.get('store_or_brand') or card.get('app_label'), 16) or '快递'
        code = sanitize_mobile_untrusted_text(card.get('parcel_code'), 20)
        if code:
            return f'{brand}取件码{code}'
        return f'{brand}{stage_zh}'

    if kind == 'navigation':
        dest = sanitize_mobile_untrusted_text(card.get('destination'), 24)
        base = f'导航至{dest}' if dest else '导航中'
        if eta_min is not None:
            base += f' 约{eta_min}分'
        return base

    if kind in {'ride', 'ride_hailing'}:
        plate = sanitize_mobile_untrusted_text(card.get('plate_tail'), 12)
        base = f'打车尾号{plate}' if plate else '打车'
        if stage_zh:
            base += stage_zh
        if eta_min is not None:
            base += f' 约{eta_min}分'
        return base

    if kind == 'food_delivery':
        brand = sanitize_mobile_untrusted_text(card.get('store_or_brand') or card.get('app_label'), 16) or '外卖'
        base = f'{brand}{stage_zh}'
        if eta_min is not None:
            base += f' 约{eta_min}分'
        return base

    if kind in {'dining_queue', 'queue'}:
        brand = sanitize_mobile_untrusted_text(card.get('store_or_brand') or card.get('app_label'), 16) or '排号'
        qno = sanitize_mobile_untrusted_text(card.get('movie_or_meal_seat'), 16)
        return f'{brand}{qno}{stage_zh}' if qno else f'{brand}{stage_zh}'

    if kind in {'cinema', 'entertainment', 'entertainment_events'}:
        seat = sanitize_mobile_untrusted_text(card.get('movie_or_meal_seat'), 20)
        summary = sanitize_mobile_untrusted_text(card.get('summary'), 28)
        if summary:
            return summary
        return f'{kind_zh}{seat}{stage_zh}' if seat else f'{kind_zh}{stage_zh}'

    if detail == 'full_raw':
        raw_title = sanitize_mobile_untrusted_text(card.get('raw_title'), 24)
        raw_text = sanitize_mobile_untrusted_text(card.get('raw_text'), 40)
        app_lbl = sanitize_mobile_untrusted_text(card.get('app_label'), 14)
        joined = ' '.join(p for p in (raw_title, raw_text) if p)
        if joined:
            return f'{app_lbl}:{joined}' if app_lbl and app_lbl not in joined else joined

    summary = sanitize_mobile_untrusted_text(card.get('summary'), 36)
    if summary:
        return summary
    app_lbl = sanitize_mobile_untrusted_text(card.get('app_label'), 16) or kind_zh
    return f'{app_lbl}{stage_zh}' if stage_zh else app_lbl


def _format_system_segments(
    sys_ctx: Mapping[str, Any],
    *,
    existing_lower: str,
    detail_level: str,
) -> list[str]:
    segs: list[str] = []
    if sys_ctx.get('car_bluetooth_connected') or sys_ctx.get('driving_quiet_shield'):
        bt = sanitize_mobile_untrusted_text(sys_ctx.get('bluetooth_device_name'), 18)
        if detail_level == 'full_raw' and bt:
            segs.append(f'车载蓝牙({bt})行车静音')
        else:
            segs.append('车载蓝牙行车静音')
    elif sys_ctx.get('headphones_connected'):
        segs.append('佩戴耳机')

    if sys_ctx.get('dnd_active'):
        segs.append('勿扰模式')

    wifi_anchor = sanitize_mobile_untrusted_text(sys_ctx.get('wifi_anchor'), 20).lower()
    if wifi_anchor == 'home' and '到家' not in existing_lower and '在家' not in existing_lower:
        segs.append('已连家用Wi-Fi')
    elif wifi_anchor == 'work' and '公司' not in existing_lower:
        segs.append('已连办公Wi-Fi')
    elif detail_level == 'full_raw' and sys_ctx.get('wifi_ssid'):
        ssid = sanitize_mobile_untrusted_text(sys_ctx.get('wifi_ssid'), 20)
        if ssid and ssid.casefold() not in existing_lower:
            segs.append(f'Wi-Fi:{ssid}')

    if sys_ctx.get('is_early_rise') and sys_ctx.get('next_alarm_hour_bucket'):
        segs.append(f"早起闹钟{sanitize_mobile_untrusted_text(sys_ctx.get('next_alarm_hour_bucket'), 16)}")
    elif sys_ctx.get('next_alarm_hour_bucket') and detail_level in {'full_raw', 'rich_companion'}:
        segs.append(f"闹钟{sanitize_mobile_untrusted_text(sys_ctx.get('next_alarm_hour_bucket'), 16)}")

    if sys_ctx.get('workout_active'):
        wt = sanitize_mobile_untrusted_text(sys_ctx.get('workout_type'), 16)
        segs.append(f'运动中({wt})' if wt else '运动中')

    if sys_ctx.get('low_battery_alert'):
        pct = _finite_int(sys_ctx.get('battery_percent'))
        tag = f'低电量{pct}%' if pct is not None else '低电量'
        if '低电量' not in existing_lower and (pct is None or f'电量 {pct}%' not in existing_lower):
            segs.append(tag)
    elif sys_ctx.get('morning_unplug'):
        segs.append('刚拔充起床')

    return segs


def _extract_existing_trip_plan(existing_location_context: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    if not isinstance(existing_location_context, Mapping):
        return None
    travel_state = existing_location_context.get('travel_state')
    if isinstance(travel_state, Mapping):
        plan = travel_state.get('active_trip_plan')
        if isinstance(plan, Mapping):
            return plan
    plan = existing_location_context.get('active_trip_plan')
    return plan if isinstance(plan, Mapping) else None


def _is_card_duplicated_by_trip_plan(
    card: Mapping[str, Any],
    active_plan: Mapping[str, Any] | None,
    existing_lower: str,
) -> bool:
    """Return True when a 12306/flight/navigation card adds no new details over an existing active_trip_plan."""
    if not isinstance(active_plan, Mapping):
        return False
    kind = str(card.get('kind') or '').strip().lower()
    if kind in {'train', 'train_ticket', 'flight', 'flight_ticket', 'travel_tickets'}:
        card_no = sanitize_mobile_untrusted_text(
            card.get('train_or_flight_no') or card.get('train_no') or card.get('flight_no'),
            24,
        ).casefold()
        plan_no = sanitize_mobile_untrusted_text(active_plan.get('flight_no') or active_plan.get('train_no'), 24).casefold()
        if not card_no or card_no != plan_no:
            return False
        # Only suppress if every live detail on the card is already present in existing prompt text.
        plan_blob = ' '.join(
            str(active_plan.get(k) or '')
            for k in ('title', 'flight_no', 'origin_city', 'dest_city', 'departure_at', 'eta_at')
        ).casefold()
        covered_blob = f'{existing_lower} {plan_blob}'
        for detail_key in ('carriage_seat', 'gate_platform', 'departure_time'):
            val = sanitize_mobile_untrusted_text(card.get(detail_key), 32).casefold()
            if val and val not in covered_blob:
                return False
        delay_min = _finite_int(card.get('delay_minutes'))
        if delay_min and f'{delay_min}' not in covered_blob:
            return False
        return True
    if kind == 'navigation':
        dest = sanitize_mobile_untrusted_text(card.get('destination'), 40).casefold()
        eta_min = _finite_int(card.get('eta_minutes'))
        if not dest or eta_min is not None:
            return False
        plan_dest = sanitize_mobile_untrusted_text(active_plan.get('dest_city'), 40).casefold()
        plan_title = sanitize_mobile_untrusted_text(active_plan.get('title'), 80).casefold()
        return bool((plan_dest and (dest in plan_dest or plan_dest in dest)) or (plan_title and dest in plan_title))
    return False


def _collect_dedup_corpus(
    existing_location_context: Mapping[str, Any] | None,
    existing_weather: Any,
    existing_city: Any,
    existing_time: Any,
    existing_text: str,
) -> tuple[str, set[str]]:
    chunks: list[str] = []
    city_set: set[str] = set()
    if isinstance(existing_text, str) and existing_text:
        chunks.append(existing_text)
    if isinstance(existing_location_context, Mapping):
        for k in ('city', 'place', 'place_name', 'area_label', 'summary', 'weather', 'local_time', 'status'):
            v = existing_location_context.get(k)
            if isinstance(v, str) and v.strip():
                chunks.append(v.strip())
                if k == 'city':
                    city_set.add(v.strip().casefold())
        travel_state = existing_location_context.get('travel_state')
        if isinstance(travel_state, Mapping):
            active_plan = travel_state.get('active_trip_plan')
            if isinstance(active_plan, Mapping):
                for k in ('title', 'flight_no', 'origin_city', 'dest_city'):
                    v = active_plan.get(k)
                    if isinstance(v, str) and v.strip():
                        chunks.append(v.strip())
    if isinstance(existing_weather, str) and existing_weather.strip():
        chunks.append(existing_weather.strip())
    elif isinstance(existing_weather, Mapping):
        chunks.append(json.dumps(existing_weather, ensure_ascii=False))
    if isinstance(existing_city, str) and existing_city.strip():
        chunks.append(existing_city.strip())
        city_set.add(existing_city.strip().casefold())
    if isinstance(existing_time, str) and existing_time.strip():
        chunks.append(existing_time.strip())
    return ' '.join(chunks).casefold(), city_set


def render_life_signals_ephemeral_block(
    snapshot: Mapping[str, Any] | None,
    *,
    existing_location_context: Mapping[str, Any] | None = None,
    existing_weather: Any = None,
    existing_city: Any = None,
    existing_time: Any = None,
    existing_text: str = '',
    max_tokens: int = MAX_EPHEMERAL_TOKENS,
) -> str:
    """Render active non-expired life signals into a single compact Chinese ephemeral line.

    Guarantees:
    - Returns ``""`` (0 bytes, 0 tokens) when idle (no active non-expired signals).
    - Strictly ``<= max_tokens`` (default 150 tokens) when active.
    - Deduplicates weather alerts, city prefixes, and 12306/navigation cards already
      covered by ``location_context.active_trip_plan`` or existing context blocks.
    """
    if not isinstance(snapshot, Mapping) or not snapshot.get('available'):
        return ''
    cards = snapshot.get('cards') if isinstance(snapshot.get('cards'), list) else []
    sys_ctx = snapshot.get('system_context') if isinstance(snapshot.get('system_context'), Mapping) else None
    if not cards and not sys_ctx:
        return ''

    existing_lower, existing_cities = _collect_dedup_corpus(
        existing_location_context,
        existing_weather,
        existing_city,
        existing_time,
        existing_text,
    )
    active_plan = _extract_existing_trip_plan(existing_location_context)
    detail_level = normalize_detail_tier(snapshot.get('detail_level'))

    segments: list[str] = []
    seen_seg_keys: set[str] = set()

    for card in cards:
        if not isinstance(card, Mapping):
            continue
        kind = str(card.get('kind') or '').strip().lower()
        if _is_card_duplicated_by_trip_plan(card, active_plan, existing_lower):
            continue
        seg = _format_card_segment(card)
        if not seg:
            continue
        if kind == 'weather_alert':
            atype = normalize_weather_alert_type_zh(card.get('weather_alert_type')).casefold()
            sev = _CAP_TO_ZH_SEVERITY.get(
                normalize_weather_severity_cap(card.get('weather_severity'), seg), ''
            ).casefold()
            if atype and atype in existing_lower and (not sev or sev in existing_lower) and '预警' in existing_lower:
                continue
        for city_lc in existing_cities:
            if city_lc and len(city_lc) >= 2 and seg.casefold().startswith(city_lc):
                trimmed = seg[len(city_lc):].lstrip(' ·,:：')
                if trimmed:
                    seg = trimmed
        seg_key = seg.casefold()
        if seg_key in seen_seg_keys:
            continue
        seen_seg_keys.add(seg_key)
        segments.append(seg)

    if sys_ctx is not None:
        for sys_seg in _format_system_segments(sys_ctx, existing_lower=existing_lower, detail_level=detail_level):
            seg_key = sys_seg.casefold()
            if seg_key not in seen_seg_keys:
                seen_seg_keys.add(seg_key)
                segments.append(sys_seg)

    if not segments:
        return ''

    budget = max(16, min(MAX_EPHEMERAL_TOKENS, int(max_tokens)))
    prefix_tokens = estimate_tokens(EPHEMERAL_PREFIX)
    sep = ' | '
    sep_tokens = estimate_tokens(sep)
    chosen: list[str] = []
    used = prefix_tokens
    for seg in segments:
        seg_tokens = estimate_tokens(seg)
        extra = seg_tokens + (sep_tokens if chosen else 0)
        if used + extra <= budget:
            chosen.append(seg)
            used += extra
        else:
            remaining = budget - used - (sep_tokens if chosen else 0)
            if remaining >= 6 and not chosen:
                clipped = _trim_to_token_budget(seg, remaining)
                if clipped:
                    chosen.append(clipped)
                    used += estimate_tokens(clipped)
            break

    if not chosen:
        return ''
    rendered = EPHEMERAL_PREFIX + sep.join(chosen)
    if estimate_tokens(rendered) > budget:
        rendered = _trim_to_token_budget(rendered, budget)
    return rendered


def inject_life_signals_temp_part(
    application: Any,
    context: Any,
    details: Mapping[str, Any] | None,
    parts: list[Any],
    *,
    now: float | None = None,
) -> str:
    """Append a bounded ephemeral life-signal ``TextPart`` into ``extra_user_content_parts``.

    Strictly private-owner-only, 0 tokens when idle, ``<= 150`` tokens when active,
    deduplicated against ``location_context`` and weather blocks, and NEVER mutates
    ``system_prompt``.
    """
    if context is None or not isinstance(parts, list):
        return ''
    scope = getattr(context, 'scope', None)
    scope_kind = getattr(scope, 'kind', None)
    scope_name = getattr(scope_kind, 'value', str(scope_kind or ''))
    if str(scope_name).strip().casefold() != 'private':
        return ''

    try:
        from astrbot_host.core_reply_health import authorized_mobile_snapshot
    except Exception:
        return ''
    snapshot = authorized_mobile_snapshot(application, context)
    if not isinstance(snapshot, Mapping):
        return ''
    life_snap = snapshot.get('life_signals')
    if not isinstance(life_snap, Mapping) or not life_snap.get('available'):
        return ''

    conv = details.get('conversation') if isinstance(details, Mapping) else None
    existing_weather = None
    existing_city = None
    existing_time = None
    existing_location_context = None
    if isinstance(conv, Mapping):
        existing_weather = conv.get('weather') or conv.get('weather_context')
        loc_ctx = conv.get('location_context')
        if isinstance(loc_ctx, Mapping):
            existing_location_context = loc_ctx
            existing_city = loc_ctx.get('city')
        clock_ctx = conv.get('current_local_time') or conv.get('local_calendar_context')
        if isinstance(clock_ctx, Mapping):
            existing_time = clock_ctx.get('local_time') or clock_ctx.get('time')

    existing_parts_text = ' '.join(
        str(p.get('text') if isinstance(p, Mapping) else getattr(p, 'text', '') or '')
        for p in parts
    )
    rendered = render_life_signals_ephemeral_block(
        life_snap,
        existing_location_context=existing_location_context,
        existing_weather=existing_weather,
        existing_city=existing_city,
        existing_time=existing_time,
        existing_text=existing_parts_text,
        max_tokens=MAX_EPHEMERAL_TOKENS,
    )
    if not rendered:
        return ''

    try:
        from astrbot.core.agent.message import TextPart
        parts.append(TextPart(text=rendered).mark_as_temp())
    except Exception:
        parts.append({'type': 'text', 'text': rendered, '_temp': True})
    return rendered


__all__ = [
    'DEFAULT_CARD_TTL_SECONDS',
    'DEFAULT_EPHEMERAL_TTL_SECONDS',
    'DEFAULT_LIFE_SIGNAL_DETAIL_TIER',
    'DEFAULT_PROACTIVE_TRAVEL_MODE',
    'DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS',
    'EPHEMERAL_PREFIX',
    'LIFE_SIGNAL_ACCEPTED_SCHEMAS',
    'LIFE_SIGNAL_DETAIL_TIERS',
    'LIFE_SIGNAL_SCHEMA_PLURAL_V1',
    'LIFE_SIGNAL_SCHEMA_V1',
    'LifeSignalStore',
    'MAX_EPHEMERAL_TOKENS',
    'PROACTIVE_TRAVEL_MODES',
    'PhoneWeatherAlertPort',
    'attach_phone_weather_alert_port',
    'build_phone_official_weather_alert',
    'estimate_tokens',
    'extract_auto_trip_plan_from_life_signal',
    'inject_life_signals_temp_part',
    'normalize_detail_tier',
    'normalize_life_signal_card',
    'normalize_proactive_travel_mode',
    'normalize_system_context_signal',
    'normalize_weather_alert_type_zh',
    'normalize_weather_severity_cap',
    'render_life_signals_ephemeral_block',
    'sanitize_mobile_untrusted_text',
    'wrap_untrusted_mobile_data',
]
