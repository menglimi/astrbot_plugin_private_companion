# -*- coding: utf-8 -*-
"""Zero-lexicon mobile coordinate, activity, and life-signal helper primitives.

Provides reusable, side-effect-free helpers for the mobile gateway without
introducing handwritten Chinese semantic lexicons or duplicating CEP v1 routes:
- Incoming coordinate-system normalization (``wgs84`` / ``gcj02`` / AutoNavi).
- Non-destructive untrusted phone text sanitization (control/bidi stripping and
  angle-bracket neutralization without deleting ordinary user words).
- ``now_playing`` and ``routine_signal`` payload normalization.
- Thread-safe, TTL-bounded life-signal & car-Bluetooth quiet-shield buffer with
  token-budgeted ephemeral rendering (0 tokens when idle, ``<= 150`` tokens max).
- Wildcard bind-host security advisory helper.
"""
from __future__ import annotations

from collections.abc import Mapping
import json
import math
import re
import threading
import time
from typing import Any


MOBILE_ROUTINE_SIGNALS: frozenset[str] = frozenset({
    "bedtime_likely",
    "morning_awake",
})

LIFE_SIGNAL_DETAIL_TIERS: frozenset[str] = frozenset({
    "full_raw",
    "rich_companion",
    "balanced",
    "minimal",
})
DEFAULT_LIFE_SIGNAL_DETAIL_TIER = "balanced"

DEFAULT_EPHEMERAL_TTL_SECONDS = 4 * 3600
DEFAULT_CARD_TTL_SECONDS = 6 * 3600
DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS = 2 * 3600
MAX_TTL_SECONDS = 7 * 24 * 3600
MAX_ACTIVE_CARDS_PER_USER = 24
MAX_CAR_QUIET_QUEUE_PER_USER = 16
MAX_EPHEMERAL_TOKENS = 150
EPHEMERAL_PREFIX = "[mobile_live] "

_CAR_AUDIO_ROUTES: frozenset[str] = frozenset({
    "car_audio",
    "car_bluetooth",
    "car",
    "auto",
    "android_auto",
    "carplay",
})
_HEADPHONE_AUDIO_ROUTES: frozenset[str] = frozenset({
    "headphones",
    "bluetooth_headphones",
    "headset",
})
_GCJ02_COORD_SYSTEMS: frozenset[str] = frozenset({
    "gcj02",
    "gcj-02",
    "autonavi",
    "amap",
    "gaode",
})
_GCJ02_PROVIDERS: frozenset[str] = frozenset({
    "amap",
    "gaode",
    "autonavi",
    "amap_sdk",
})
_TRANSIENT_CARD_KINDS: frozenset[str] = frozenset({
    "navigation",
    "ride",
    "ride_hailing",
    "food_delivery",
    "drink",
    "drink_pickup",
    "beverage_pickup",
    "parcel",
    "parcel_delivery",
    "courier_pickup",
    "dining_queue",
    "queue",
    "focus_timer",
    "cycling",
    "bike_sharing",
    "workout",
    "exercise",
    "podcast",
    "grocery",
})
_TRIP_CARD_KINDS: frozenset[str] = frozenset({
    "navigation",
    "train",
    "train_ticket",
    "flight",
    "flight_ticket",
    "travel_tickets",
})
_TERMINAL_STAGES: frozenset[str] = frozenset({
    "dismissed",
    "removed",
    "ended",
    "completed",
    "cancelled",
    "cleared",
    "expired",
})
_CARD_PRIORITY: dict[str, int] = {
    "weather_alert": 10,
    "train": 20,
    "train_ticket": 20,
    "flight": 20,
    "flight_ticket": 20,
    "travel_tickets": 20,
    "navigation": 30,
    "ride": 35,
    "ride_hailing": 35,
    "drink": 40,
    "drink_pickup": 40,
    "beverage_pickup": 40,
    "food_delivery": 45,
    "parcel": 50,
    "parcel_delivery": 50,
    "courier_pickup": 50,
    "dining_queue": 55,
    "queue": 55,
    "cinema": 60,
    "entertainment": 60,
    "entertainment_events": 60,
    "focus_timer": 65,
    "cycling": 70,
    "bike_sharing": 70,
    "workout": 72,
    "exercise": 72,
    "podcast": 75,
    "grocery": 80,
    "hotel_booking": 82,
    "grocery_hotel": 82,
}

_CONTROL_AND_BIDI_RE = re.compile(r"[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]+")
_TOKEN_SEGMENT_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]|[A-Za-z0-9]+|[^\s]")


def sanitize_mobile_untrusted_text(value: Any, limit: int = 120) -> str:
    """Clean untrusted phone text without deleting ordinary user words.

    Strips ASCII control characters and Unicode bidi overrides, neutralizes raw
    XML angle brackets (``<`` / ``>`` -> ``‹`` / ``›``), and collapses whitespace.
    """
    if value is None:
        return ""
    text = _CONTROL_AND_BIDI_RE.sub(" ", str(value))
    text = text.replace("<", "‹").replace(">", "›")
    cleaned = " ".join(text.split())
    if limit > 0 and len(cleaned) > limit:
        return cleaned[:limit].rstrip()
    return cleaned


def _sanitize_structure(value: Any, *, depth: int = 0) -> Any:
    if depth > 6:
        return ""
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


def wrap_untrusted_mobile_data(kind: str, payload: Any) -> str:
    """Wrap untrusted mobile content inside a clean structured XML/JSON envelope."""
    safe_kind = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(kind or "mobile")).strip("_") or "mobile"
    if isinstance(payload, str):
        body = json.dumps(sanitize_mobile_untrusted_text(payload, 400), ensure_ascii=False)
    else:
        body = json.dumps(_sanitize_structure(payload), ensure_ascii=False, separators=(",", ":"))
    return f'<mobile_data kind="{safe_kind}">{body}</mobile_data>'


def normalize_mobile_coord_system(coord_system: Any, *, provider: Any = "") -> str:
    """Normalize an incoming mobile coordinate system label to ``wgs84`` or ``gcj02``."""
    raw = sanitize_mobile_untrusted_text(coord_system, 24).lower()
    if raw in _GCJ02_COORD_SYSTEMS:
        return "gcj02"
    if raw in ("wgs84", "wgs-84", "gps"):
        return "wgs84"
    prov = sanitize_mobile_untrusted_text(provider, 32).lower()
    if prov in _GCJ02_PROVIDERS:
        return "gcj02"
    return "wgs84"


def normalize_now_playing(raw: Any) -> dict[str, Any] | None:
    """Validate and sanitize a structured ``now_playing`` media object."""
    if not isinstance(raw, Mapping):
        return None
    title = sanitize_mobile_untrusted_text(raw.get("title"), 100)
    artist = sanitize_mobile_untrusted_text(raw.get("artist"), 80)
    album = sanitize_mobile_untrusted_text(raw.get("album"), 80)
    app_name = sanitize_mobile_untrusted_text(raw.get("app"), 40)
    if not title and not artist:
        return None
    result: dict[str, Any] = {
        "title": title,
        "artist": artist,
        "app": app_name,
        "is_playing": bool(raw.get("is_playing", True)),
    }
    if album:
        result["album"] = album
    return result


def normalize_routine_signal(raw: Any) -> str | None:
    """Validate an incoming mobile routine signal identifier."""
    if raw is None:
        return None
    value = sanitize_mobile_untrusted_text(raw, 32).lower()
    return value if value in MOBILE_ROUTINE_SIGNALS else None


def wildcard_bind_warning(bind_host: Any, port: Any, *, public_base_url: Any = "") -> str | None:
    """Return a security advisory message when binding to a wildcard network address."""
    host = str(bind_host or "").strip()
    if host not in {"0.0.0.0", "::", "*"}:
        return None
    base_url = str(public_base_url or "").strip()
    if base_url:
        return (
            f"[RealityCompanion] 安全提示：移动端网关当前绑定在全网卡地址 ({host}:{port})；"
            "请确认防火墙仅放行反代或可信私网来源，避免将明文网关端口直接暴露到公网"
        )
    return (
        f"[RealityCompanion] 安全提示：移动端网关当前绑定在全网卡地址 ({host}:{port}) 且未配置 HTTPS 反代地址；"
        "建议仅在可信局域网内使用，或通过防火墙限制访问来源"
    )


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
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


def estimate_tokens(text: str) -> int:
    """Conservative tokenizer estimate (CJK char ~= 1 token, ASCII word/symbol ~= 1 token)."""
    if not text:
        return 0
    return len(_TOKEN_SEGMENT_RE.findall(text))


def _trim_to_token_budget(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    lo, hi = 0, len(text)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid].rstrip(" ;,")
        if estimate_tokens(candidate) <= max_tokens:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def normalize_life_signal_card(
    raw: Any,
    *,
    now: float | None = None,
    default_detail_level: str = DEFAULT_LIFE_SIGNAL_DETAIL_TIER,
) -> dict[str, Any] | None:
    """Normalize one structured mobile life-signal card with bounded TTL."""
    if not isinstance(raw, Mapping):
        return None
    now_ts = float(now if now is not None else time.time())
    kind = sanitize_mobile_untrusted_text(
        raw.get("kind") or raw.get("card_type") or raw.get("signal_kind") or raw.get("type") or raw.get("category"),
        40,
    ).lower()
    category = sanitize_mobile_untrusted_text(raw.get("category") or kind or "custom_app", 40).lower()
    if not kind:
        kind = category or "custom_app"
    stage = sanitize_mobile_untrusted_text(
        raw.get("stage") or raw.get("status") or raw.get("phase") or raw.get("current_phase") or "active",
        40,
    ).lower()
    app_package = sanitize_mobile_untrusted_text(raw.get("app_package") or raw.get("package"), 120)
    app_label = sanitize_mobile_untrusted_text(raw.get("app_label") or raw.get("app_name"), 60)
    detail_level = normalize_detail_tier(raw.get("detail_level"), default=default_detail_level)

    captured_at = _normalize_epoch(raw.get("captured_at"), now_ts)
    persist = bool(raw.get("persist"))
    raw_ttl = raw.get("ttl_seconds")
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

    raw_card_key = sanitize_mobile_untrusted_text(raw.get("card_key") or raw.get("key") or raw.get("id"), 120)
    if not raw_card_key:
        ident = (
            sanitize_mobile_untrusted_text(raw.get("train_or_flight_no") or raw.get("flight_no") or raw.get("train_no"), 24)
            or sanitize_mobile_untrusted_text(raw.get("pickup_code") or raw.get("parcel_code"), 24)
            or sanitize_mobile_untrusted_text(raw.get("weather_alert_type"), 32)
            or app_package
            or "default"
        )
        raw_card_key = f"{kind}:{ident.lower()}"

    card: dict[str, Any] = {
        "card_key": raw_card_key,
        "kind": kind,
        "category": category,
        "stage": stage,
        "app_package": app_package,
        "app_label": app_label,
        "detail_level": detail_level,
        "is_ongoing": bool(raw.get("is_ongoing")),
        "ttl_seconds": ttl_seconds,
        "persist": persist,
        "captured_at": round(captured_at, 3),
        "received_at": round(now_ts, 3),
        "expires_at": expires_at,
    }

    eta_minutes = _finite_int(raw.get("eta_minutes"))
    if eta_minutes is not None and 0 <= eta_minutes <= 24 * 60:
        card["eta_minutes"] = eta_minutes
    progress_percent = _finite_int(
        raw.get("progress_percent") if raw.get("progress_percent") is not None else raw.get("progress_pct")
    )
    if progress_percent is not None:
        card["progress_percent"] = max(0, min(100, progress_percent))
    delay_minutes = _finite_int(raw.get("delay_minutes"))
    if delay_minutes is not None and 0 <= delay_minutes <= 48 * 60:
        card["delay_minutes"] = delay_minutes

    train_or_flight_no = sanitize_mobile_untrusted_text(
        raw.get("train_or_flight_no") or raw.get("flight_no") or raw.get("train_no"),
        24,
    ).upper()
    if train_or_flight_no:
        card["train_or_flight_no"] = train_or_flight_no

    str_fields: tuple[tuple[str, int], ...] = (
        ("destination", 64),
        ("origin", 64),
        ("origin_city", 40),
        ("dest_city", 40),
        ("departure_time", 24),
        ("arrival_time", 24),
        ("carriage_seat", 32),
        ("gate_platform", 32),
        ("pickup_code", 32),
        ("parcel_code", 36),
        ("store_or_brand", 48),
        ("plate_tail", 16),
        ("movie_or_meal_seat", 40),
        ("weather_alert_type", 40),
        ("weather_severity", 24),
        ("weather_city", 40),
        ("summary", 160),
        ("raw_title", 200),
        ("raw_text", 400),
        ("mode", 32),
        ("transport_mode", 32),
        ("eta_at", 48),
        ("eta_source", 40),
        ("source", 40),
        ("provider", 40),
        ("departure_at", 48),
    )
    for field_name, limit in str_fields:
        cleaned = sanitize_mobile_untrusted_text(raw.get(field_name), limit)
        if cleaned:
            card[field_name] = cleaned

    return card


def normalize_system_context(raw: Any, *, now: float | None = None) -> dict[str, Any] | None:
    """Normalize mobile system context (car Bluetooth shield, DND, Wi-Fi anchor, alarm, battery)."""
    if not isinstance(raw, Mapping):
        return None
    now_ts = float(now if now is not None else time.time())
    captured_at = _normalize_epoch(raw.get("captured_at"), now_ts)
    persist = bool(raw.get("persist"))
    raw_ttl = raw.get("ttl_seconds")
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

    wifi_anchor = sanitize_mobile_untrusted_text(raw.get("wifi_anchor"), 32).lower()
    audio_route = sanitize_mobile_untrusted_text(raw.get("audio_route"), 32).lower()
    bt_name = sanitize_mobile_untrusted_text(raw.get("bluetooth_device_name"), 64)
    driving_quiet = bool(raw.get("driving_quiet_shield"))
    car_bt = bool(raw.get("car_bluetooth_connected")) or driving_quiet or (audio_route in _CAR_AUDIO_ROUTES)
    headphones_bt = bool(raw.get("headphones_connected")) or (audio_route in _HEADPHONE_AUDIO_ROUTES)
    dnd_active = bool(raw.get("dnd_active") or raw.get("focus_mode_active"))
    dnd_filter_mode = sanitize_mobile_untrusted_text(raw.get("dnd_filter_mode"), 24).lower() or (
        "priority" if dnd_active else "all"
    )
    next_alarm_bucket = sanitize_mobile_untrusted_text(raw.get("next_alarm_hour_bucket") or raw.get("next_alarm"), 32)
    next_alarm_epoch = _finite_float(raw.get("next_alarm_epoch_sec"))
    if next_alarm_epoch is not None and next_alarm_epoch > 10_000_000_000:
        next_alarm_epoch /= 1000.0
    battery_pct = _finite_float(raw.get("battery_percent"))
    if battery_pct is not None and not (0.0 <= battery_pct <= 100.0):
        battery_pct = None
    charging = bool(raw.get("charging")) if raw.get("charging") is not None else None
    workout_active = bool(raw.get("workout_active"))
    workout_type = sanitize_mobile_untrusted_text(raw.get("workout_type") or raw.get("exercise_type"), 40)

    has_any = any((
        wifi_anchor,
        audio_route,
        bt_name,
        driving_quiet,
        raw.get("car_bluetooth_connected") is not None,
        raw.get("dnd_active") is not None,
        raw.get("focus_mode_active") is not None,
        next_alarm_bucket,
        next_alarm_epoch is not None,
        battery_pct is not None,
        charging is not None,
        workout_active,
        workout_type,
    ))
    if not has_any:
        return None

    out: dict[str, Any] = {
        "captured_at": round(captured_at, 3),
        "received_at": round(now_ts, 3),
        "ttl_seconds": ttl_seconds,
        "persist": persist,
        "expires_at": expires_at,
        "car_bluetooth_connected": car_bt,
        "driving_quiet_shield": driving_quiet or car_bt,
        "headphones_connected": headphones_bt,
        "dnd_active": dnd_active,
        "dnd_filter_mode": dnd_filter_mode,
        "workout_active": workout_active,
    }
    if wifi_anchor:
        out["wifi_anchor"] = wifi_anchor
    if audio_route:
        out["audio_route"] = audio_route
    if bt_name:
        out["bluetooth_device_name"] = bt_name
    if next_alarm_bucket:
        out["next_alarm_hour_bucket"] = next_alarm_bucket
    if next_alarm_epoch is not None and next_alarm_epoch > 0:
        out["next_alarm_epoch_sec"] = round(next_alarm_epoch, 3)
    if battery_pct is not None:
        out["battery_percent"] = round(battery_pct, 1)
    if charging is not None:
        out["charging"] = charging
    if workout_type:
        out["workout_type"] = workout_type
    return out


def render_ephemeral_life_signals_line(
    cards: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    system_context: Mapping[str, Any] | None = None,
    *,
    max_tokens: int = MAX_EPHEMERAL_TOKENS,
    active_trip_active: bool = False,
) -> str:
    """Render active life-signal cards into a single token-capped ephemeral line.

    Returns ``""`` when idle (0 prompt tokens). Deduplicates active trip/navigation
    cards when ``active_trip_active`` is already covered by ``location_context``.
    """
    ordered = sorted(
        (card for card in cards if isinstance(card, Mapping)),
        key=lambda c: (
            _CARD_PRIORITY.get(str(c.get("kind") or "").lower(), 90),
            -_finite_float(c.get("captured_at") or 0.0),
        ),
    )
    segments: list[str] = []
    for card in ordered:
        kind = str(card.get("kind") or "").lower()
        stage = str(card.get("stage") or "").lower()
        if stage in _TERMINAL_STAGES:
            continue
        if active_trip_active and kind in _TRIP_CARD_KINDS:
            continue
        detail = (
            sanitize_mobile_untrusted_text(card.get("summary"), 80)
            or sanitize_mobile_untrusted_text(card.get("raw_title"), 80)
        )
        bits: list[str] = []
        label = sanitize_mobile_untrusted_text(card.get("app_label"), 24) or kind
        if label:
            bits.append(label)
        if detail:
            bits.append(detail)
        else:
            ref = sanitize_mobile_untrusted_text(
                card.get("train_or_flight_no")
                or card.get("store_or_brand")
                or card.get("destination"),
                40,
            )
            if ref:
                bits.append(ref)
            code = sanitize_mobile_untrusted_text(card.get("pickup_code") or card.get("parcel_code"), 24)
            if code:
                bits.append(f"#{code}")
            eta = _finite_int(card.get("eta_minutes"))
            if eta is not None:
                bits.append(f"ETA {eta}m")
        entry = " ".join(part for part in bits if part).strip()
        if entry:
            segments.append(entry)

    if isinstance(system_context, Mapping):
        if system_context.get("driving_quiet_shield") is True:
            segments.append("driving_quiet_shield=on")
        if system_context.get("dnd_active") is True:
            segments.append("dnd=on")
        wifi_anchor = sanitize_mobile_untrusted_text(system_context.get("wifi_anchor"), 24)
        if wifi_anchor:
            segments.append(f"wifi={wifi_anchor}")

    if not segments:
        return ""
    body = EPHEMERAL_PREFIX + "; ".join(segments)
    return _trim_to_token_budget(body, max(16, int(max_tokens)))


class LifeSignalBuffer:
    """Thread-safe, TTL-bounded life-signal & car-Bluetooth quiet queue buffer."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cards: dict[str, dict[str, dict[str, Any]]] = {}
        self._system_context: dict[str, dict[str, Any]] = {}
        self._car_quiet_queue: dict[str, list[dict[str, Any]]] = {}

    def _prune_user_locked(self, user_id: str, now_ts: float) -> None:
        user_cards = self._cards.get(user_id)
        if user_cards:
            expired_keys = [
                key
                for key, card in user_cards.items()
                if card.get("expires_at") is not None and float(card["expires_at"]) <= now_ts
            ]
            for key in expired_keys:
                user_cards.pop(key, None)
            if not user_cards:
                self._cards.pop(user_id, None)
        ctx = self._system_context.get(user_id)
        if ctx is not None and ctx.get("expires_at") is not None and float(ctx["expires_at"]) <= now_ts:
            self._system_context.pop(user_id, None)

    def upsert_cards(
        self,
        user_id: str,
        raw_cards: list[Any] | tuple[Any, ...],
        *,
        now: float | None = None,
        default_detail_level: str = DEFAULT_LIFE_SIGNAL_DETAIL_TIER,
    ) -> list[dict[str, Any]]:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return []
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            bucket = self._cards.setdefault(uid, {})
            for raw in raw_cards[:MAX_ACTIVE_CARDS_PER_USER]:
                card = normalize_life_signal_card(raw, now=now_ts, default_detail_level=default_detail_level)
                if card is None:
                    continue
                if card["stage"] in _TERMINAL_STAGES:
                    bucket.pop(card["card_key"], None)
                    continue
                if card.get("expires_at") is not None and float(card["expires_at"]) <= now_ts:
                    bucket.pop(card["card_key"], None)
                    continue
                bucket[card["card_key"]] = card
            if len(bucket) > MAX_ACTIVE_CARDS_PER_USER:
                keep = sorted(
                    bucket.items(),
                    key=lambda pair: (
                        _CARD_PRIORITY.get(str(pair[1].get("kind") or ""), 90),
                        -_finite_float(pair[1].get("captured_at") or 0.0),
                    ),
                )[:MAX_ACTIVE_CARDS_PER_USER]
                self._cards[uid] = dict(keep)
            return [dict(item) for item in self._cards.get(uid, {}).values()]

    def remove_cards(
        self,
        user_id: str,
        card_keys: list[Any] | tuple[Any, ...],
        *,
        now: float | None = None,
    ) -> int:
        """Remove ended/dismissed cards by ``card_key`` immediately."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid or not isinstance(card_keys, (list, tuple, set, frozenset)):
            return 0
        now_ts = float(now if now is not None else time.time())
        removed = 0
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            bucket = self._cards.get(uid)
            if not bucket:
                return 0
            for raw_key in list(card_keys)[:64]:
                key = sanitize_mobile_untrusted_text(raw_key, 120)
                if key and bucket.pop(key, None) is not None:
                    removed += 1
            if not bucket:
                self._cards.pop(uid, None)
        return removed

    def apply_update(
        self,
        user_id: str,
        *,
        raw_cards: list[Any] | tuple[Any, ...] = (),
        removed_card_keys: list[Any] | tuple[Any, ...] = (),
        system_context: Any = None,
        now: float | None = None,
        default_detail_level: str = DEFAULT_LIFE_SIGNAL_DETAIL_TIER,
    ) -> dict[str, Any]:
        """Atomically process explicit removals, terminal stages, card upserts, and system context."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return {
                "cards": [],
                "system_context": None,
                "active_count": 0,
                "removed_count": 0,
                "driving_quiet_shield": False,
                "car_bluetooth_connected": False,
            }
        now_ts = float(now if now is not None else time.time())
        removed_count = 0
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            bucket = self._cards.setdefault(uid, {})
            if isinstance(removed_card_keys, (list, tuple, set, frozenset)):
                for raw_key in list(removed_card_keys)[:64]:
                    key = sanitize_mobile_untrusted_text(raw_key, 120)
                    if key and bucket.pop(key, None) is not None:
                        removed_count += 1
            if isinstance(raw_cards, (list, tuple)):
                for raw in raw_cards[:MAX_ACTIVE_CARDS_PER_USER]:
                    card = normalize_life_signal_card(raw, now=now_ts, default_detail_level=default_detail_level)
                    if card is None:
                        continue
                    if card["stage"] in _TERMINAL_STAGES:
                        if bucket.pop(card["card_key"], None) is not None:
                            removed_count += 1
                        continue
                    if card.get("expires_at") is not None and float(card["expires_at"]) <= now_ts:
                        if bucket.pop(card["card_key"], None) is not None:
                            removed_count += 1
                        continue
                    bucket[card["card_key"]] = card
            if len(bucket) > MAX_ACTIVE_CARDS_PER_USER:
                keep = sorted(
                    bucket.items(),
                    key=lambda pair: (
                        _CARD_PRIORITY.get(str(pair[1].get("kind") or ""), 90),
                        -_finite_float(pair[1].get("captured_at") or 0.0),
                    ),
                )[:MAX_ACTIVE_CARDS_PER_USER]
                self._cards[uid] = dict(keep)
            elif not bucket:
                self._cards.pop(uid, None)

            if isinstance(system_context, Mapping) and system_context:
                norm_ctx = normalize_system_context(system_context, now=now_ts)
                if norm_ctx is not None:
                    self._system_context[uid] = norm_ctx
            active_cards = [dict(item) for item in self._cards.get(uid, {}).values()]
            active_ctx = dict(self._system_context[uid]) if uid in self._system_context else None
        return {
            "cards": active_cards,
            "system_context": active_ctx,
            "active_count": len(active_cards),
            "removed_count": removed_count,
            "driving_quiet_shield": bool(active_ctx and active_ctx.get("driving_quiet_shield") is True),
            "car_bluetooth_connected": bool(active_ctx and active_ctx.get("car_bluetooth_connected") is True),
        }

    def active_cards(self, user_id: str, *, now: float | None = None) -> list[dict[str, Any]]:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return []
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            return [dict(item) for item in self._cards.get(uid, {}).values()]

    def update_system_context(
        self,
        user_id: str,
        raw_ctx: Any,
        *,
        now: float | None = None,
    ) -> dict[str, Any] | None:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return None
        now_ts = float(now if now is not None else time.time())
        normalized = normalize_system_context(raw_ctx, now=now_ts)
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            if normalized is None:
                return None
            self._system_context[uid] = normalized
            return dict(normalized)

    def system_context(self, user_id: str, *, now: float | None = None) -> dict[str, Any] | None:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return None
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            ctx = self._system_context.get(uid)
            return dict(ctx) if isinstance(ctx, dict) else None

    def is_driving_quiet_active(self, user_id: str, *, now: float | None = None) -> bool:
        ctx = self.system_context(user_id, now=now)
        return bool(ctx and ctx.get("driving_quiet_shield") is True)

    def enqueue_car_quiet_notice(
        self,
        user_id: str,
        notice: Mapping[str, Any],
        *,
        now: float | None = None,
    ) -> bool:
        """Buffer a non-urgent proactive notice while car-Bluetooth driving shield is active."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid or not isinstance(notice, Mapping):
            return False
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            ctx = self._system_context.get(uid)
            if not (isinstance(ctx, dict) and ctx.get("driving_quiet_shield") is True):
                return False
            queue = self._car_quiet_queue.setdefault(uid, [])
            queue.append({
                "queued_at": round(now_ts, 3),
                "payload": _sanitize_structure(dict(notice)),
            })
            if len(queue) > MAX_CAR_QUIET_QUEUE_PER_USER:
                del queue[:-MAX_CAR_QUIET_QUEUE_PER_USER]
            return True

    def drain_car_quiet_notices(self, user_id: str, *, now: float | None = None) -> list[dict[str, Any]]:
        """Drain buffered notices once driving quiet shield is no longer active."""
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return []
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_user_locked(uid, now_ts)
            ctx = self._system_context.get(uid)
            if isinstance(ctx, dict) and ctx.get("driving_quiet_shield") is True:
                return []
            return list(self._car_quiet_queue.pop(uid, ()))

    def clear_user(self, user_id: str) -> None:
        uid = sanitize_mobile_untrusted_text(user_id, 120)
        if not uid:
            return
        with self._lock:
            self._cards.pop(uid, None)
            self._system_context.pop(uid, None)
            self._car_quiet_queue.pop(uid, None)

    def clear_all(self) -> None:
        with self._lock:
            self._cards.clear()
            self._system_context.clear()
            self._car_quiet_queue.clear()


__all__ = [
    "DEFAULT_CARD_TTL_SECONDS",
    "DEFAULT_EPHEMERAL_TTL_SECONDS",
    "DEFAULT_LIFE_SIGNAL_DETAIL_TIER",
    "DEFAULT_SYSTEM_CONTEXT_TTL_SECONDS",
    "EPHEMERAL_PREFIX",
    "LIFE_SIGNAL_DETAIL_TIERS",
    "LifeSignalBuffer",
    "MAX_ACTIVE_CARDS_PER_USER",
    "MAX_CAR_QUIET_QUEUE_PER_USER",
    "MAX_EPHEMERAL_TOKENS",
    "MAX_TTL_SECONDS",
    "MOBILE_ROUTINE_SIGNALS",
    "estimate_tokens",
    "normalize_detail_tier",
    "normalize_life_signal_card",
    "normalize_mobile_coord_system",
    "normalize_now_playing",
    "normalize_routine_signal",
    "normalize_system_context",
    "render_ephemeral_life_signals_line",
    "sanitize_mobile_untrusted_text",
    "wildcard_bind_warning",
    "wrap_untrusted_mobile_data",
]
