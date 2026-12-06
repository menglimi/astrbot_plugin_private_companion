"""Small, consent-first HTTP bridge for the Android companion app.

The gateway intentionally lives beside Reality Companion.  It exposes only
device-facing operations, persists only hashed session metadata and TTL-bounded
location snapshots bound to the active pairing token (never raw bearer tokens),
and scrubs expired or revoked state automatically.
"""
from __future__ import annotations
import asyncio
import contextvars
from datetime import datetime
import functools
import hashlib
import hmac
import inspect
import ipaddress
import json
import math
import os
from pathlib import Path
import posixpath
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit
from zoneinfo import ZoneInfo
from .amap_geocode import (
    amap_cache_key,
    normalize_address_precision,
    normalize_to_wgs84,
    project_amap_for_precision,
    reverse_geocode,
)
from .mobile_gateway_v2 import (
    MOBILE_API_VERSION_V2,
    MOBILE_MIN_SUPPORTED_API_VERSION,
    MOBILE_MOMENT_MAX_BODY_BYTES,
    MOBILE_STATE_SCHEMA_VERSION_V2,
    MobileGatewayV2Mixin,
    _clean_device_id,
    _normalize_now_playing,
    _normalize_routine_signal,
    classify_mobile_app,
)
from .mobile_life_signals import (
    DEFAULT_PROACTIVE_TRAVEL_MODE,
    sanitize_mobile_untrusted_text,
)
from .mobile_travel import (
    MOBILE_FLIGHT_SHIELD_MAX_SECONDS,
    MOBILE_TRAVEL_MAX_RECENT_EVENTS,
    MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS,
    MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS,
    MOBILE_TRAVEL_MODES,
    MOBILE_TRAVEL_PHASES,
    MOBILE_TRAVEL_REACTION_MODES,
    MOBILE_TRAVEL_STATIONARY_DECAY_SECONDS,
    MOBILE_TRAVEL_TTL_SECONDS,
    allow_prompt_coordinates_enabled,
    build_flight_arc,
    detect_server_flight_offline,
    detect_server_landed_flight,
    event_type_to_phase,
    is_airport_place,
    merge_user_trail,
    normalize_travel_event_payload,
    normalize_trip_plan_payload,
    place_from_location_item,
    strip_coordinates_recursive,
    update_stay_anchor,
)
try:
    from quart import request
except Exception:
    request = None
from astrbot.api import logger
from companion_v2.conversation.location_context import sanitize_activity_note
from companion_v2.product import PRODUCT_VERSION
try:
    import aiohttp
    from aiohttp import web
except Exception:
    aiohttp = None
    web = None
PLUGIN_NAME = 'astrbot_plugin_private_companion.reality'
MOBILE_API_VERSION = MOBILE_API_VERSION_V2
MOBILE_MAX_BODY_BYTES = 256 * 1024
MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS = 4.0
MOBILE_AMAP_NOTIFY_WAIT_SECONDS = 5.0
MOBILE_MAX_SESSIONS_PER_USER = 8
MOBILE_STATE_FILENAME = 'mobile_gateway_state.json'
MOBILE_STATE_SCHEMA_VERSION = MOBILE_STATE_SCHEMA_VERSION_V2
MOBILE_PROXY_MAX_WS_BYTES = 16 * 1024 * 1024
MOBILE_PROXY_ALLOWED_EXACT: dict[str, tuple[str, ...]] = {
    'together': ('/avatar',),
    'game': (),
}
MOBILE_PROXY_ALLOWED_PREFIXES: dict[str, tuple[str, ...]] = {
    'together': ('/join/', '/media/', '/api/novels/', '/assets/'),
    'game': ('/assets/', '/native-assets/', '/api/room/', '/api/native/', '/room/', '/native/'),
}
MOBILE_TELEMETRY_MAX_MEASUREMENTS = 32
MOBILE_TELEMETRY_MAX_TYPES = 24
MOBILE_TELEMETRY_MAX_ACTIVITY_METRICS = 8
MOBILE_TELEMETRY_MAX_EVENTS = 24
MOBILE_TELEMETRY_MAX_EVENT_ITEMS = 16
MOBILE_TELEMETRY_MAX_EVENT_METRICS = 8
MOBILE_TELEMETRY_MAX_LABEL = 80
MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE = 40
MOBILE_ACTIVITY_MAX_LABEL = 80
MOBILE_ACTIVITY_CATEGORIES = {'video', 'music', 'browser', 'game', 'social', 'work', 'reading', 'navigation', 'travel', 'private', 'other'}
MOBILE_PRIVATE_APP_MARKERS = ('bank', 'finance', 'wallet', 'password', 'authenticator', 'otp', 'mail', 'email', 'message', 'sms', 'chat', 'wechat', 'mobileqq', 'com.tencent.mobileqq', 'com.tencent.tim', 'com.tencent.qqlite', 'telegram', 'signal', 'whatsapp', 'gov', 'health')
# Replaced destructive substring blocklist with control-char sanitization and structured framing.
MOBILE_ACTIVITY_LABEL_BLOCKLIST: tuple[str, ...] = ()

@dataclass(slots=True)
class _MobileRequestState:
    headers: dict[str, str] = field(default_factory=dict)
    host: str = ''
    remote_addr: str = ''
    payload: dict[str, Any] = field(default_factory=dict)
    path_params: dict[str, str] = field(default_factory=dict)
_mobile_request_state: contextvars.ContextVar[_MobileRequestState | None] = contextvars.ContextVar('reality_companion_mobile_request', default=None)

def _clean(value: Any, limit: int=160) -> str:
    return ' '.join(str(value or '').replace('\x00', ' ').split())[:limit]


def _mobile_persona_display_name(value: Any, limit: int=12) -> str:
    """Format a role display name for mobile UI headers without dangling brackets."""
    cleaned = _clean(value, 120)
    if len(cleaned) <= limit:
        return cleaned
    for delimiter in ('（', '(', '【', '[', '/', '｜', '|', '—', '–'):
        head, sep, _rest = cleaned.partition(delimiter)
        primary = head.strip()
        if sep and primary and len(primary) <= limit:
            return primary
    trimmed = cleaned[:limit].rstrip(' \t（([【/|·、-:：—–')
    return trimmed or cleaned[:limit]

def _number(value: Any, default: float=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

def _telemetry_identifier(value: Any, limit: int=40) -> str:
    """Normalize a machine-readable telemetry key without accepting prompt text."""
    value = _clean(value, limit).lower()
    if not value or not value.isascii() or (not all((char.isalnum() or char in '_.-' for char in value))):
        return ''
    return value

def _telemetry_label(value: Any, limit: int=MOBILE_TELEMETRY_MAX_LABEL) -> str:
    return sanitize_mobile_untrusted_text(value, limit)


def _normalize_date_iso(value: Any) -> str:
    """Validate an ISO local calendar date (YYYY-MM-DD)."""
    text = _clean(value, 16)
    if len(text) != 10:
        return ''
    try:
        datetime.strptime(text, '%Y-%m-%d')
    except ValueError:
        return ''
    return text


def _mobile_local_date_iso(epoch_ts: float, tz_name: str = '') -> str:
    """Format an epoch timestamp into a YYYY-MM-DD local calendar date."""
    ts = float(epoch_ts)
    zone_str = _clean(tz_name, 64)
    if zone_str:
        try:
            return datetime.fromtimestamp(ts, ZoneInfo(zone_str)).strftime('%Y-%m-%d')
        except Exception:
            pass
    return datetime.fromtimestamp(ts).astimezone().strftime('%Y-%m-%d')


class MobileGatewayMixin(MobileGatewayV2Mixin):
    """Expose the minimum bridge needed by the mobile companion client."""

    def _mobile_gateway_init(self) -> None:
        self._mobile_sessions: dict[str, dict[str, Any]] = {}
        self._mobile_locations: dict[str, dict[str, Any]] = {}
        self._mobile_location_revoked: dict[str, float] = {}
        self._mobile_location_expired: dict[str, int] = {}
        self._mobile_amap_cache: dict[str, dict[str, Any]] = {}
        self._mobile_device_status: dict[str, dict[str, Any]] = {}
        self._mobile_activity: dict[str, dict[str, Any]] = {}
        self._mobile_telemetry: dict[str, dict[str, Any]] = {}
        self._mobile_travel: dict[str, dict[str, Any]] = {}
        self._mobile_trip_plans: dict[str, dict[str, Any]] = {}
        self._mobile_screen_clients: dict[str, dict[str, Any]] = {}
        self._mobile_pair_attempts: dict[str, list[float]] = {}
        self._mobile_server_runner: Any | None = None
        self._mobile_server_site: Any | None = None
        self._mobile_server_bound_port = 0
        self._mobile_room_start_lock = asyncio.Lock()
        self._mobile_state_lock = threading.RLock()
        self._mobile_runtime_stopped = False
        self._mobile_location_notify_tasks: dict[str, asyncio.Task] = {}
        self._mobile_location_notify_pending: set[str] = set()
        self._mobile_location_enrich_tasks: dict[str, asyncio.Task] = {}
        self._mobile_location_seq: dict[str, int] = {}
        self._mobile_location_events: dict[str, asyncio.Event] = {}
        self._mobile_amap_inflight: dict[str, asyncio.Task] = {}
        self._mobile_travel_notify_tasks: dict[str, asyncio.Task] = {}
        self._mobile_proxy_session: Any | None = None
        self._mobile_room_upstream_cache: dict[str, str] = {}
        self._mobile_v2_init()
        from .mobile_snapshot_owner import MobileSnapshotOwner
        self._mobile_snapshot_owner = MobileSnapshotOwner(self)

    def _mobile_enabled(self) -> bool:
        return bool(self._cfg_bool('mobile.enabled', False))

    def _mobile_pairing_token(self) -> str:
        cfg_str = getattr(self, '_cfg_str', None)
        return cfg_str('mobile.pairing_token', '') if callable(cfg_str) else ''

    def _mobile_host(self) -> str:
        return self._cfg_str('mobile.host', '0.0.0.0') or '0.0.0.0'

    def _mobile_port(self) -> int:
        return self._cfg_int('mobile.port', 6322, 1, 65535)

    def _mobile_session_ttl(self) -> int:
        hours = self._cfg_int('mobile.session_ttl_hours', 168, 1, 720)
        return hours * 60 * 60

    def _mobile_core_user_id(self) -> str:
        getter = getattr(self, 'v2_host_api', None)
        api = getter() if callable(getter) else None
        core_ids_getter = getattr(api, 'mobile_core_pairing_candidates', None) if api is not None else None
        if not callable(core_ids_getter):
            return ''
        try:
            values = core_ids_getter()
        except Exception:
            values = []
        candidates = {_clean(item, 120) for item in values if _clean(item, 120)} \
            if isinstance(values, (list, tuple, set)) else set()
        return next(iter(candidates)) if len(candidates) == 1 else ''

    def _mobile_allowed_user_id(self) -> str:
        configured = self._cfg_str('mobile.allowed_user_id', '')
        if configured:
            return configured
        getter = getattr(self, 'v2_host_api', None)
        api = getter() if callable(getter) else None
        core_ids_getter = getattr(api, 'mobile_core_pairing_candidates', None) if api is not None else None
        if callable(core_ids_getter):
            return self._mobile_core_user_id()
        ids_getter = getattr(api, 'mobile_pairing_candidates', None)
        try:
            values = ids_getter() if callable(ids_getter) else []
        except Exception:
            values = []
        candidates: set[str] = set()
        if isinstance(values, (list, tuple, set)):
            candidates = {_clean(item, 120) for item in values if _clean(item, 120)}
        return next(iter(candidates)) if len(candidates) == 1 else ''

    def _mobile_location_ttl(self) -> int:
        cfg_int = getattr(self, '_cfg_int', None)
        if not callable(cfg_int):
            return 900
        return max(60, min(24 * 60 * 60, cfg_int('mobile.location_ttl_seconds', 900, 60, 24 * 60 * 60)))

    def _mobile_location_stale_retention(self) -> int:
        fresh_ttl = self._mobile_location_ttl()
        cfg_int = getattr(self, '_cfg_int', None)
        if not callable(cfg_int):
            return max(fresh_ttl, 24 * 60 * 60)
        configured = cfg_int(
            'mobile.location_stale_retention_seconds',
            24 * 60 * 60,
            60,
            7 * 24 * 60 * 60,
        )
        return max(fresh_ttl, configured)

    def _mobile_amap_api_key(self) -> str:
        return self._cfg_str('mobile.amap_api_key', '')

    def _mobile_amap_enabled(self) -> bool:
        return bool(self._mobile_amap_api_key()) and self._cfg_bool('mobile.amap_reverse_geocode_enabled', False)

    def _mobile_location_address_precision(self) -> str:
        return normalize_address_precision(self._cfg_str('mobile.location_address_precision', 'district'))

    def _mobile_amap_grid_key(self, latitude: Any, longitude: Any, *, precision: str | None = None) -> str:
        tier = normalize_address_precision(
            precision if precision is not None else self._mobile_location_address_precision()
        )
        return amap_cache_key(latitude, longitude, precision=tier)

    def _mobile_amap_cache_ttl(self) -> int:
        return max(60, min(7 * 24 * 60 * 60, self._cfg_int('mobile.amap_cache_ttl_seconds', 1800, 60, 7 * 24 * 60 * 60)))

    def _mobile_amap_timeout_seconds(self) -> float:
        return max(1.0, min(20.0, _number(self._cfg_str('mobile.amap_request_timeout_seconds', '5'), 5.0)))

    def _mobile_amap_notify_wait_seconds(self) -> float:
        return max(1.0, min(self._mobile_amap_timeout_seconds(), MOBILE_AMAP_NOTIFY_WAIT_SECONDS))

    def _mobile_amap_cached(self, key: str, *, now: float | None = None) -> dict[str, Any] | None:
        if not key:
            return None
        current_time = time.time() if now is None else float(now)
        with self._mobile_state_lock:
            cached = self._mobile_amap_cache.get(key)
            if isinstance(cached, dict) and current_time - _number(cached.get('cached_at')) <= self._mobile_amap_cache_ttl():
                result = cached.get('result')
                if isinstance(result, dict):
                    return dict(result)
        return None

    def _store_mobile_amap_cache(self, key: str, result: dict[str, Any], *, now: float | None = None) -> None:
        if not key or not isinstance(result, dict):
            return
        current_time = time.time() if now is None else float(now)
        with self._mobile_state_lock:
            self._mobile_amap_cache[key] = {'cached_at': current_time, 'result': dict(result)}
            if len(self._mobile_amap_cache) > 128:
                oldest = sorted(self._mobile_amap_cache.items(), key=lambda pair: _number(pair[1].get('cached_at')))[:32]
                for old_key, _value in oldest:
                    self._mobile_amap_cache.pop(old_key, None)

    def _apply_mobile_amap_result(self, key: str, result: dict[str, Any], *, user_id: str | None = None,
                                  item: dict[str, Any] | None = None, expected_seq: int | None = None) -> bool:
        """Write an AMap result only when the target snapshot and grid are still current."""
        if not key or not isinstance(result, dict):
            return False
        precision_for_key = 'precise' if key.endswith(':all') else 'district'
        updated_users: list[str] = []
        with self._mobile_state_lock:
            if user_id is not None:
                current = self._mobile_locations.get(user_id)
                if not isinstance(current, dict):
                    return False
                if item is not None and current is not item:
                    return False
                if expected_seq is not None and current.get('_seq') != expected_seq:
                    return False
                if self._mobile_amap_grid_key(current.get('latitude'), current.get('longitude'), precision=precision_for_key) != key:
                    return False
                current['amap'] = dict(result)
                updated_users.append(user_id)
            else:
                for uid, current in self._mobile_locations.items():
                    if not isinstance(current, dict) or current.get('amap'):
                        continue
                    if self._mobile_amap_grid_key(current.get('latitude'), current.get('longitude'), precision=precision_for_key) == key:
                        current['amap'] = dict(result)
                        updated_users.append(uid)
        for uid in updated_users:
            self._mobile_broadcast_event(uid, 'location_enriched', self._mobile_location_snapshot(uid))
        return bool(updated_users)

    def _ensure_mobile_amap_task(self, key: str, latitude: Any, longitude: Any, *, coord_system: str = 'wgs84') -> asyncio.Task | None:
        """Deduplicate in-flight AMap reverse geocoding per quantized coordinate grid."""
        if not self._mobile_amap_enabled() or not key:
            return None
        existing = self._mobile_amap_inflight.get(key)
        if isinstance(existing, asyncio.Task) and not existing.done():
            return existing
        tier = self._mobile_location_address_precision()
        needs_all = key.endswith(':all') or tier in ('street', 'precise')
        is_gcj02 = str(coord_system or '').strip().lower() == 'gcj02'

        async def fetch() -> dict[str, Any] | None:
            try:
                if needs_all or is_gcj02:
                    result = await reverse_geocode(
                        latitude, longitude,
                        api_key=self._mobile_amap_api_key(),
                        timeout_seconds=self._mobile_amap_timeout_seconds(),
                        extensions='all' if needs_all else 'base',
                        coordsys='autonavi' if is_gcj02 else 'gps',
                    )
                else:
                    result = await reverse_geocode(
                        latitude, longitude,
                        api_key=self._mobile_amap_api_key(),
                        timeout_seconds=self._mobile_amap_timeout_seconds(),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug('[RealityCompanion] 高德区域增强失败: %s', type(exc).__name__)
                return None
            if isinstance(result, dict):
                self._store_mobile_amap_cache(key, result)
                self._apply_mobile_amap_result(key, result)
                return dict(result)
            return None

        try:
            creator = getattr(self, '_create_lifecycle_background_task', None)
            task = (creator(fetch(), label='mobile_amap_enrichment')
                    if callable(creator) else asyncio.create_task(fetch(), name='reality_mobile_amap_enrichment'))
        except RuntimeError:
            return None
        self._mobile_amap_inflight[key] = task

        def cleanup(done: asyncio.Task) -> None:
            if self._mobile_amap_inflight.get(key) is done:
                self._mobile_amap_inflight.pop(key, None)
            if not done.cancelled():
                done.exception()
        task.add_done_callback(cleanup)
        return task

    async def _mobile_enrich_location_with_amap(self, item: dict[str, Any], *, user_id: str | None = None,
                                                expected_seq: int | None = None,
                                                wait_timeout: float | None = None) -> bool:
        if not self._mobile_amap_enabled() or not isinstance(item, dict):
            return False
        key = self._mobile_amap_grid_key(item.get('latitude'), item.get('longitude'))
        if not key:
            return False
        cached = self._mobile_amap_cached(key)
        if cached is not None:
            if user_id is not None:
                return self._apply_mobile_amap_result(key, cached, user_id=user_id, item=item, expected_seq=expected_seq)
            item['amap'] = cached
            return True
        task = self._ensure_mobile_amap_task(
            key, item.get('latitude'), item.get('longitude'),
            coord_system=str(item.get('coord_system') or 'wgs84'),
        )
        if task is None:
            return False
        try:
            if wait_timeout is not None:
                result = await asyncio.wait_for(asyncio.shield(task), timeout=max(0.05, float(wait_timeout)))
            else:
                result = await asyncio.shield(task)
        except asyncio.TimeoutError:
            return False
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug('[RealityCompanion] 高德区域增强失败: %s', type(exc).__name__)
            return False
        if not isinstance(result, dict):
            return False
        if user_id is not None:
            return self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=expected_seq)
        item['amap'] = dict(result)
        return True

    def _schedule_mobile_amap_enrichment(self, user_id: str, item: dict[str, Any]) -> asyncio.Task | None:
        """Start or reuse grid-deduplicated AMap enrichment without cancelling in-flight queries."""
        if not self._mobile_amap_enabled() or not isinstance(item, dict):
            return None
        key = self._mobile_amap_grid_key(item.get('latitude'), item.get('longitude'))
        if not key:
            return None
        cached = self._mobile_amap_cached(key)
        if cached is not None:
            self._apply_mobile_amap_result(key, cached, user_id=user_id, item=item, expected_seq=item.get('_seq'))
            return None
        task = self._ensure_mobile_amap_task(
            key, item.get('latitude'), item.get('longitude'),
            coord_system=str(item.get('coord_system') or 'wgs84'),
        )
        if task is not None:
            self._mobile_location_enrich_tasks[user_id] = task

            def done(completed: asyncio.Task) -> None:
                if self._mobile_location_enrich_tasks.get(user_id) is completed:
                    self._mobile_location_enrich_tasks.pop(user_id, None)
            task.add_done_callback(done)
        return task

    def _mobile_screen_upload_enabled(self) -> bool:
        return bool(self._cfg_bool('mobile.screen_upload_enabled', True))

    def _mobile_telemetry_enabled(self) -> bool:
        return bool(getattr(self, 'health_enabled', False) or self._cfg_bool('mobile.telemetry_enabled', False))

    def _mobile_telemetry_ttl(self) -> int:
        mobile_enabled = bool(self._cfg_bool('mobile.telemetry_enabled', False))
        health_enabled = bool(getattr(self, 'health_enabled', False))
        mobile_ttl = max(60, min(7 * 24 * 60 * 60, self._cfg_int('mobile.telemetry_ttl_seconds', 3600, 60, 7 * 24 * 60 * 60)))
        configured = getattr(self, 'health_ttl_seconds', None)
        if health_enabled and configured is not None:
            health_ttl = max(60, min(7 * 24 * 60 * 60, int(configured)))
            if not mobile_enabled:
                return health_ttl
            return max(mobile_ttl, health_ttl)
        return mobile_ttl

    def _mobile_activity_enabled(self) -> bool:
        return bool(self._cfg_bool('mobile.activity_enabled', False))

    def _mobile_activity_ttl(self) -> int:
        return max(60, min(24 * 60 * 60, self._cfg_int('mobile.activity_ttl_seconds', 900, 60, 24 * 60 * 60)))

    def _mobile_token_from_request(self) -> str:
        current = _mobile_request_state.get()
        request_obj = current if current is not None else request
        if request_obj is None:
            return ''
        header_name = 'x-companion-mobile-token' if current is not None else 'X-Companion-Mobile-Token'
        auth_name = 'authorization' if current is not None else 'Authorization'
        token = _clean(request_obj.headers.get(header_name), 240)
        if token:
            return token
        auth = _clean(request_obj.headers.get(auth_name), 260)
        if auth.lower().startswith('bearer '):
            return auth[7:].strip()[:240]
        return ''

    async def _mobile_request_payload(self) -> dict[str, Any]:
        current = _mobile_request_state.get()
        if current is not None:
            return dict(current.payload)
        if request is None:
            return {}
        payload = await request.get_json(silent=True) or {}
        return payload if isinstance(payload, dict) else {}

    def _mobile_request_host(self) -> str:
        current = _mobile_request_state.get()
        if current is not None:
            return _clean(current.host, 180)
        if request is None:
            return ''
        try:
            return _clean(getattr(request, 'host', ''), 180)
        except RuntimeError:
            return ''

    def _mobile_request_header(self, name: str) -> str:
        current = _mobile_request_state.get()
        if current is not None:
            return _clean(current.headers.get(name.lower(), ''), 240)
        if request is None:
            return ''
        try:
            return _clean(request.headers.get(name, ''), 240)
        except RuntimeError:
            return ''

    def _mobile_external_origin(self) -> str:
        """Resolve the public origin used in mobile room links."""
        configured = self._cfg_str('mobile.public_base_url', '').rstrip('/')
        candidates: list[tuple[str, str]] = []
        if configured:
            candidates.append((configured, 'configured'))
        forwarded_host = self._mobile_request_header('X-Forwarded-Host')
        request_host = self._mobile_request_header('Host')
        socket_host = self._mobile_request_host()
        host_value = forwarded_host or request_host or socket_host
        host_value = host_value.split(',', 1)[0].strip()
        forwarded_proto = self._mobile_request_header('X-Forwarded-Proto')
        scheme_value = (forwarded_proto or 'http').split(',', 1)[0].strip().lower()
        if host_value:
            source = 'socket' if not forwarded_host and (not request_host) else 'request'
            candidates.append((f'{scheme_value}://{host_value}', source))
        for raw, source in candidates:
            try:
                parsed = urlsplit(raw if '://' in raw else f'//{raw}')
                scheme = str(parsed.scheme or scheme_value or 'http').lower()
                if scheme not in {'http', 'https'} or not parsed.netloc:
                    continue
                host = self._mobile_normalize_host(parsed.netloc)
                if not host:
                    continue
                netloc = f'[{host}]' if ':' in host else host
                if parsed.port is not None:
                    netloc = f'{netloc}:{parsed.port}'
                elif source == 'socket':
                    port = self._mobile_server_bound_port or self._mobile_port()
                    if port:
                        netloc = f'{netloc}:{port}'
                path = str(parsed.path or '').rstrip('/')
                return urlunsplit((scheme, netloc, path, '', ''))
            except (TypeError, ValueError):
                logger.debug('[RealityCompanion] 忽略无效移动端外部地址: source=%s value=%s', source, _clean(raw, 180))
        return ''

    def _mobile_request_remote_addr(self) -> str:
        current = _mobile_request_state.get()
        if current is not None:
            return _clean(current.remote_addr, 96)
        return _clean(getattr(request, 'remote_addr', ''), 96) if request is not None else ''

    @staticmethod
    def _mobile_normalize_host(value: Any) -> str:
        raw = _clean(value, 180).split(',', 1)[0].strip()
        if not raw or any((char in raw for char in ('/', '\\', '@', '?', '#'))):
            return ''
        try:
            parsed = urlsplit(f'//{raw}')
            if parsed.username or parsed.password:
                return ''
            host = str(parsed.hostname or '').strip().rstrip('.')
        except (TypeError, ValueError):
            return ''
        if not host:
            return ''
        try:
            address = ipaddress.ip_address(host)
            return '' if address.is_unspecified else str(address)
        except ValueError:
            try:
                ascii_host = host.encode('idna').decode('ascii').lower()
            except UnicodeError:
                return ''
            labels = ascii_host.split('.')
            if any((not label or len(label) > 63 or (not label[0].isalnum()) or (not label[-1].isalnum()) or any((not (char.isalnum() or char == '-') for char in label)) for label in labels)):
                return ''
            return ascii_host

    @staticmethod
    def _mobile_token_key(token: str) -> str:
        return hashlib.sha256(token.encode('utf-8', errors='ignore')).hexdigest()

    def _mobile_state_file(self) -> Path | None:
        directory = getattr(self, 'data_dir', None)
        if not directory:
            return None
        return Path(directory) / MOBILE_STATE_FILENAME

    def _mobile_pairing_scope_hash(self) -> str:
        token = self._mobile_pairing_token()
        if not token:
            return ''
        return hashlib.sha256(f'mobile-state-v1:{token}'.encode('utf-8', errors='ignore')).hexdigest()

    @staticmethod
    def _mobile_remove_persisted_state(state_path: Path | None) -> None:
        if state_path is None:
            return
        try:
            state_path.unlink(missing_ok=True)
        except OSError:
            pass

    @staticmethod
    def _mobile_session_matches_pairing(session: dict[str, Any], current_hash: str) -> bool:
        session_hash = session.get('pairing_hash')
        has_session_hash = isinstance(session_hash, str) and bool(session_hash)
        if has_session_hash:
            return bool(current_hash) and hmac.compare_digest(session_hash, current_hash)
        # Sessions without a pairing_hash only arise in synthetic unit tests where
        # pairing_token is unconfigured; if a real pairing_token is configured, require a match.
        return not current_hash

    def _mobile_serialize_state_locked(self, now: float, current_hash: str) -> dict[str, Any]:
        """Serialize only hashed session/refresh keys and TTL-valid locations (never raw tokens)."""
        sessions_out: dict[str, dict[str, Any]] = {}
        active_session_refs_by_user: dict[str, set[str]] = {}
        for token_hash, item in self._mobile_sessions.items():
            if not isinstance(token_hash, str) or len(token_hash) != 64 or not isinstance(item, dict):
                continue
            if not self._mobile_session_matches_pairing(item, current_hash):
                continue
            expires_at = _number(item.get('expires_at'))
            user_id = _clean(item.get('user_id'), 120)
            if not user_id or expires_at <= now:
                continue
            session_ref = _clean(item.get('snapshot_session_ref'), 120)
            entry_out: dict[str, Any] = {
                'user_id': user_id,
                'device_id': _clean_device_id(item.get('device_id')),
                'device_name': _clean(item.get('device_name'), 120),
                'created_at': _number(item.get('created_at'), now),
                'last_seen_at': _number(item.get('last_seen_at'), now),
                'expires_at': expires_at,
                'pairing_hash': current_hash,
                'snapshot_subject_ref': _clean(item.get('snapshot_subject_ref'), 160),
                'snapshot_context_key': _clean(item.get('snapshot_context_key'), 160),
                'snapshot_session_ref': session_ref,
            }
            rt_hash = _clean(item.get('refresh_token_hash'), 80)
            if len(rt_hash) == 64:
                entry_out['refresh_token_hash'] = rt_hash
            sessions_out[token_hash] = entry_out
            if session_ref:
                active_session_refs_by_user.setdefault(user_id, set()).add(session_ref)

        refresh_tokens_out: dict[str, dict[str, Any]] = {}
        for rt_hash, rt_item in self._mobile_refresh_tokens.items():
            if not isinstance(rt_hash, str) or len(rt_hash) != 64 or not isinstance(rt_item, dict):
                continue
            if rt_item.get('revoked') is True:
                continue
            if not self._mobile_session_matches_pairing(rt_item, current_hash):
                continue
            expires_at = _number(rt_item.get('expires_at'))
            user_id = _clean(rt_item.get('user_id'), 120)
            if not user_id or expires_at <= now:
                continue
            refresh_tokens_out[rt_hash] = {
                'user_id': user_id,
                'device_id': _clean_device_id(rt_item.get('device_id')),
                'device_name': _clean(rt_item.get('device_name'), 120),
                'created_at': _number(rt_item.get('created_at'), now),
                'last_used_at': _number(rt_item.get('last_used_at'), now),
                'expires_at': expires_at,
                'pairing_hash': current_hash,
                'revoked': False,
                'snapshot_subject_ref': _clean(rt_item.get('snapshot_subject_ref'), 160),
            }

        location_retention = self._mobile_location_stale_retention()
        locations_out: dict[str, dict[str, Any]] = {}
        combined_locations: dict[str, dict[str, Any]] = {}
        for uid, pending_loc in self._mobile_pending_locations.items():
            if isinstance(pending_loc, dict):
                combined_locations[uid] = pending_loc
        for uid, live_loc in self._mobile_locations.items():
            if isinstance(live_loc, dict):
                combined_locations[uid] = live_loc
        for user_id, loc in combined_locations.items():
            uid = _clean(user_id, 120)
            if not uid or not isinstance(loc, dict):
                continue
            received_at = _number(loc.get('received_at') or loc.get('captured_at'))
            if not received_at or now - received_at > location_retention:
                continue
            source_ref = _clean(loc.get('_source_session_ref'), 120)
            if not source_ref:
                rv1 = loc.get('_rv1') if isinstance(loc.get('_rv1'), dict) else {}
                refs = rv1.get('session_refs') if isinstance(rv1.get('session_refs'), list) else []
                source_ref = _clean(refs[0], 120) if refs else ''
            active_refs = active_session_refs_by_user.get(uid) or set()
            if active_refs and source_ref and source_ref not in active_refs:
                continue
            if not any(s.get('user_id') == uid for s in sessions_out.values()):
                continue
            entry: dict[str, Any] = {
                'latitude': _number(loc.get('latitude')),
                'longitude': _number(loc.get('longitude')),
                'coord_system': _clean(loc.get('coord_system'), 16).lower() or 'wgs84',
                'provider': _clean(loc.get('provider'), 32).lower(),
                'motion_state': _clean(loc.get('motion_state'), 24).lower(),
                'geofence_event': _clean(loc.get('geofence_event'), 16).lower(),
                'accuracy_m': _number(loc.get('accuracy_m')),
                'altitude_m': _number(loc.get('altitude_m')) if loc.get('altitude_m') is not None else None,
                'speed_mps': _number(loc.get('speed_mps')),
                'bearing': _number(loc.get('bearing')) if loc.get('bearing') is not None else None,
                'label': _clean(loc.get('label'), 40),
                'place': dict(loc.get('place')) if isinstance(loc.get('place'), dict) else {},
                'captured_at': _number(loc.get('captured_at'), received_at),
                'received_at': received_at,
                'arrived_at': _number(loc.get('arrived_at') or loc.get('captured_at'), received_at),
                '_source_session_ref': source_ref,
            }
            if isinstance(loc.get('stay_anchor'), dict):
                entry['stay_anchor'] = dict(loc['stay_anchor'])
            if loc.get('stationary_since') is not None:
                entry['stationary_since'] = _number(loc.get('stationary_since'))
            if isinstance(loc.get('amap'), dict):
                entry['amap'] = dict(loc['amap'])
            locations_out[uid] = entry

        travel_out: dict[str, dict[str, Any]] = {}
        active_users = {s.get('user_id') for s in sessions_out.values() if isinstance(s, dict) and s.get('user_id')}
        for raw_uid, tstate in self._mobile_travel.items():
            uid = _clean(raw_uid, 120)
            if not uid or uid not in active_users or not isinstance(tstate, dict):
                continue
            updated_at = _number(tstate.get('updated_at'))
            if not updated_at or now - updated_at > MOBILE_TRAVEL_TTL_SECONDS:
                continue
            travel_out[uid] = {
                'current_phase': _clean(tstate.get('current_phase'), 24).lower() or 'idle',
                'mode': _clean(tstate.get('mode'), 24).lower() or 'unknown',
                'reaction_mode': _clean(tstate.get('reaction_mode'), 24).lower() or 'milestones',
                'in_flight': bool(tstate.get('in_flight')),
                'flight_shield_since': _number(tstate.get('flight_shield_since')) or None,
                'flight_shield_until': _number(tstate.get('flight_shield_until')) or None,
                'last_event_at': _number(tstate.get('last_event_at')) or 0.0,
                'last_milestone': dict(tstate['last_milestone']) if isinstance(tstate.get('last_milestone'), dict) else None,
                'recent_events': [dict(e) for e in list(tstate.get('recent_events') or [])[:MOBILE_TRAVEL_MAX_RECENT_EVENTS] if isinstance(e, dict)],
                'seen_event_ids': list(tstate.get('seen_event_ids') or [])[-MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS:],
                'user_trail': [list(pt) for pt in list(tstate.get('user_trail') or [])[-MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS:]],
                'flight_origin': dict(tstate['flight_origin']) if isinstance(tstate.get('flight_origin'), dict) else None,
                'flight_arc': dict(tstate['flight_arc']) if isinstance(tstate.get('flight_arc'), dict) else None,
                'updated_at': updated_at,
            }

        trip_plans_out: dict[str, dict[str, Any]] = {}
        for raw_uid, plan in self._mobile_trip_plans.items():
            uid = _clean(raw_uid, 120)
            if not uid or uid not in active_users or not isinstance(plan, dict):
                continue
            anchor = max(_number(plan.get('eta_at')), _number(plan.get('departure_at')), _number(plan.get('updated_at')))
            if anchor and now - anchor > MOBILE_TRAVEL_TTL_SECONDS:
                continue
            trip_plans_out[uid] = dict(plan)

        return {
            'version': MOBILE_STATE_SCHEMA_VERSION,
            'pairing_hash': current_hash,
            'saved_at': now,
            'sessions': sessions_out,
            'refresh_tokens': refresh_tokens_out,
            'locations': locations_out,
            'travel': travel_out,
            'trip_plans': trip_plans_out,
        }

    def _mobile_save_persisted_state(self) -> None:
        state_path = self._mobile_state_file()
        if state_path is None:
            return
        pairing_hash = self._mobile_pairing_scope_hash()
        if not pairing_hash:
            self._mobile_remove_persisted_state(state_path)
            return
        now = time.time()
        with self._mobile_state_lock:
            payload = self._mobile_serialize_state_locked(now, pairing_hash)
        if not payload['sessions'] and not payload.get('refresh_tokens') and not payload['locations']:
            self._mobile_remove_persisted_state(state_path)
            return
        try:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = state_path.with_name(f'{state_path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
            encoded = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
            tmp_path.write_text(encoded, encoding='utf-8')
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, state_path)
        except OSError as exc:
            logger.debug('[RealityCompanion] 移动端网关状态写入失败: %s', _clean(exc, 160))

    def _mobile_load_persisted_state(self) -> tuple[int, int]:
        """Restore unexpired hashed sessions, 30-day refresh tokens, and TTL-valid locations.

        Supports both schema v1 and v2 files cleanly and stages sessions as pending
        rather than dropping them if the V2 host has not finished booting yet.
        """
        state_path = self._mobile_state_file()
        if state_path is None or not state_path.is_file():
            return (0, 0)
        expected_hash = self._mobile_pairing_scope_hash()
        if not expected_hash:
            self._mobile_remove_persisted_state(state_path)
            return (0, 0)
        try:
            raw = json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError, TypeError, ValueError):
            return (0, 0)
        if not isinstance(raw, dict) or raw.get('version') not in (1, MOBILE_STATE_SCHEMA_VERSION):
            return (0, 0)
        saved_hash = raw.get('pairing_hash')
        if not isinstance(saved_hash, str) or not hmac.compare_digest(saved_hash, expected_hash):
            self._mobile_remove_persisted_state(state_path)
            return (0, 0)

        now = time.time()
        explicit_allowed = self._cfg_str('mobile.allowed_user_id', '')
        allowed_uid = self._mobile_allowed_user_id()
        restored_sessions = 0
        restored_refresh_tokens = 0
        restored_locations = 0
        staged_pending = 0
        restored_users: set[str] = set()
        raw_sessions = raw.get('sessions') if isinstance(raw.get('sessions'), dict) else {}
        raw_refresh_tokens = raw.get('refresh_tokens') if isinstance(raw.get('refresh_tokens'), dict) else {}
        raw_locations = raw.get('locations') if isinstance(raw.get('locations'), dict) else {}
        raw_travel = raw.get('travel') if isinstance(raw.get('travel'), dict) else {}
        raw_trip_plans = raw.get('trip_plans') if isinstance(raw.get('trip_plans'), dict) else {}

        with self._mobile_state_lock:
            by_user_count: dict[str, int] = {}
            for existing in self._mobile_sessions.values():
                if isinstance(existing, dict) and existing.get('user_id'):
                    uid = _clean(existing['user_id'], 120)
                    by_user_count[uid] = by_user_count.get(uid, 0) + 1

            for token_hash, entry in raw_sessions.items():
                if not isinstance(token_hash, str) or len(token_hash) != 64 or not isinstance(entry, dict):
                    continue
                if token_hash in self._mobile_sessions:
                    continue
                entry_hash = entry.get('pairing_hash')
                if isinstance(entry_hash, str) and entry_hash and not hmac.compare_digest(entry_hash, expected_hash):
                    continue
                user_id = _clean(entry.get('user_id'), 120)
                expires_at = _number(entry.get('expires_at'))
                if not user_id or expires_at <= now:
                    continue
                if (explicit_allowed and user_id != explicit_allowed) or (allowed_uid and user_id != allowed_uid):
                    continue
                if by_user_count.get(user_id, 0) >= MOBILE_MAX_SESSIONS_PER_USER:
                    continue
                session: dict[str, Any] = {
                    'user_id': user_id,
                    'device_id': _clean_device_id(entry.get('device_id')) or f'sess_{token_hash[:12]}',
                    'device_name': _clean(entry.get('device_name'), 120),
                    'created_at': _number(entry.get('created_at'), now),
                    'last_seen_at': _number(entry.get('last_seen_at'), now),
                    'expires_at': expires_at,
                    'pairing_hash': expected_hash,
                    'snapshot_subject_ref': _clean(entry.get('snapshot_subject_ref'), 160),
                    'snapshot_context_key': _clean(entry.get('snapshot_context_key'), 160),
                    'snapshot_session_ref': _clean(entry.get('snapshot_session_ref'), 120),
                }
                rt_hash = _clean(entry.get('refresh_token_hash'), 80)
                if len(rt_hash) == 64:
                    session['refresh_token_hash'] = rt_hash
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    continue
                if auth_state == 'pending':
                    session['pending_host_validation'] = True
                    self._mobile_sessions[token_hash] = session
                    by_user_count[user_id] = by_user_count.get(user_id, 0) + 1
                    staged_pending += 1
                    restored_sessions += 1
                    continue
                self._mobile_sessions[token_hash] = session
                by_user_count[user_id] = by_user_count.get(user_id, 0) + 1
                restored_users.add(user_id)
                restored_sessions += 1

            for rt_hash, rt_entry in raw_refresh_tokens.items():
                if not isinstance(rt_hash, str) or len(rt_hash) != 64 or not isinstance(rt_entry, dict):
                    continue
                if rt_hash in self._mobile_refresh_tokens or rt_entry.get('revoked') is True:
                    continue
                entry_hash = rt_entry.get('pairing_hash')
                if isinstance(entry_hash, str) and entry_hash and not hmac.compare_digest(entry_hash, expected_hash):
                    continue
                user_id = _clean(rt_entry.get('user_id'), 120)
                expires_at = _number(rt_entry.get('expires_at'))
                if not user_id or expires_at <= now:
                    continue
                if (explicit_allowed and user_id != explicit_allowed) or (allowed_uid and user_id != allowed_uid):
                    continue
                self._mobile_refresh_tokens[rt_hash] = {
                    'user_id': user_id,
                    'device_id': _clean_device_id(rt_entry.get('device_id')) or f'rt_{rt_hash[:12]}',
                    'device_name': _clean(rt_entry.get('device_name'), 120),
                    'created_at': _number(rt_entry.get('created_at'), now),
                    'last_used_at': _number(rt_entry.get('last_used_at'), now),
                    'expires_at': expires_at,
                    'pairing_hash': expected_hash,
                    'revoked': False,
                    'snapshot_subject_ref': _clean(rt_entry.get('snapshot_subject_ref'), 160),
                    'pending_host_validation': not bool(allowed_uid),
                }
                restored_refresh_tokens += 1

            for user_id in restored_users:
                restore_fn = getattr(self._mobile_snapshot_owner, 'restore_sessions', None)
                if callable(restore_fn):
                    restore_fn(user_id)

            location_retention = self._mobile_location_stale_retention()
            for raw_uid, entry in raw_locations.items():
                user_id = _clean(raw_uid, 120)
                if not user_id or user_id in self._mobile_locations or not isinstance(entry, dict):
                    continue
                if (explicit_allowed and user_id != explicit_allowed) or (allowed_uid and user_id != allowed_uid):
                    continue
                received_at = _number(entry.get('received_at') or entry.get('captured_at'))
                captured_at = _number(entry.get('captured_at'), received_at)
                if not received_at or now - received_at > location_retention:
                    continue
                source_ref = _clean(entry.get('_source_session_ref'), 120)
                matching_sessions = [
                    s for s in self._mobile_sessions.values()
                    if isinstance(s, dict) and s.get('user_id') == user_id and _number(s.get('expires_at')) > now
                ]
                if not matching_sessions:
                    continue
                origin_session = (
                    next((s for s in matching_sessions if s.get('snapshot_session_ref') == source_ref), None)
                    if source_ref else matching_sessions[0]
                )
                if origin_session is None:
                    continue
                lat = _number(entry.get('latitude'), 999.0)
                lon = _number(entry.get('longitude'), 999.0)
                if not (math.isfinite(lat) and math.isfinite(lon) and (-90.0 <= lat <= 90.0) and (-180.0 <= lon <= 180.0)):
                    continue
                stored_csys = self._normalize_mobile_coord_system(entry.get('coord_system'), provider=entry.get('provider'))
                lat, lon = normalize_to_wgs84(lat, lon, stored_csys)
                lat, lon = round(lat, 6), round(lon, 6)
                loc_item: dict[str, Any] = {
                    'latitude': lat,
                    'longitude': lon,
                    'coord_system': 'wgs84',
                    'provider': _clean(entry.get('provider'), 32).lower(),
                    'motion_state': _clean(entry.get('motion_state'), 24).lower(),
                    'geofence_event': _clean(entry.get('geofence_event'), 16).lower(),
                    'accuracy_m': max(0.0, min(100000.0, _number(entry.get('accuracy_m')))),
                    'altitude_m': _number(entry.get('altitude_m')) if entry.get('altitude_m') is not None else None,
                    'speed_mps': max(0.0, min(1000.0, _number(entry.get('speed_mps')))),
                    'bearing': _number(entry.get('bearing')) % 360.0 if entry.get('bearing') is not None else None,
                    'label': _clean(entry.get('label'), 40),
                    'place': dict(entry.get('place')) if isinstance(entry.get('place'), dict) else {},
                    'captured_at': captured_at,
                    'received_at': received_at,
                    'arrived_at': _number(entry.get('arrived_at'), captured_at),
                    '_source_session_ref': origin_session.get('snapshot_session_ref') or source_ref,
                }
                if isinstance(entry.get('stay_anchor'), dict):
                    loc_item['stay_anchor'] = dict(entry['stay_anchor'])
                if entry.get('stationary_since') is not None:
                    loc_item['stationary_since'] = _number(entry.get('stationary_since'))
                if isinstance(entry.get('amap'), dict):
                    loc_item['amap'] = dict(entry['amap'])
                if origin_session.get('pending_host_validation'):
                    self._mobile_pending_locations[user_id] = loc_item
                else:
                    self._mobile_snapshot_owner.stamp(user_id, 'location', loc_item, session=origin_session)
                    self._mobile_locations[user_id] = loc_item
                restored_locations += 1

            for raw_uid, tstate in raw_travel.items():
                user_id = _clean(raw_uid, 120)
                if not user_id or user_id in self._mobile_travel or not isinstance(tstate, dict):
                    continue
                if (explicit_allowed and user_id != explicit_allowed) or (allowed_uid and user_id != allowed_uid):
                    continue
                updated_at = _number(tstate.get('updated_at'))
                if not updated_at or now - updated_at > MOBILE_TRAVEL_TTL_SECONDS:
                    continue
                if not any(isinstance(s, dict) and s.get('user_id') == user_id and _number(s.get('expires_at')) > now
                           for s in self._mobile_sessions.values()):
                    continue
                restored_state = {
                    'current_phase': _clean(tstate.get('current_phase'), 24).lower() or 'idle',
                    'mode': _clean(tstate.get('mode'), 24).lower() or 'unknown',
                    'reaction_mode': _clean(tstate.get('reaction_mode'), 24).lower() or 'milestones',
                    'in_flight': bool(tstate.get('in_flight')),
                    'flight_shield_since': _number(tstate.get('flight_shield_since')) or None,
                    'flight_shield_until': _number(tstate.get('flight_shield_until')) or None,
                    'last_event_at': _number(tstate.get('last_event_at')) or 0.0,
                    'last_milestone': dict(tstate['last_milestone']) if isinstance(tstate.get('last_milestone'), dict) else None,
                    'recent_events': [dict(e) for e in list(tstate.get('recent_events') or [])[:MOBILE_TRAVEL_MAX_RECENT_EVENTS] if isinstance(e, dict)],
                    'seen_event_ids': list(tstate.get('seen_event_ids') or [])[-MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS:],
                    'user_trail': [list(pt) for pt in list(tstate.get('user_trail') or [])[-MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS:]],
                    'flight_origin': dict(tstate['flight_origin']) if isinstance(tstate.get('flight_origin'), dict) else None,
                    'flight_arc': dict(tstate['flight_arc']) if isinstance(tstate.get('flight_arc'), dict) else None,
                    'updated_at': updated_at,
                }
                self._mobile_expire_flight_shield_locked(restored_state, now)
                self._mobile_travel[user_id] = restored_state

            for raw_uid, plan in raw_trip_plans.items():
                user_id = _clean(raw_uid, 120)
                if not user_id or user_id in self._mobile_trip_plans or not isinstance(plan, dict):
                    continue
                if (explicit_allowed and user_id != explicit_allowed) or (allowed_uid and user_id != allowed_uid):
                    continue
                if not any(isinstance(s, dict) and s.get('user_id') == user_id and _number(s.get('expires_at')) > now
                           for s in self._mobile_sessions.values()):
                    continue
                normalized_plan, _err = normalize_trip_plan_payload(plan, now=now)
                if normalized_plan is not None:
                    normalized_plan['updated_at'] = _number(plan.get('updated_at'), now)
                    anchor = max(_number(normalized_plan.get('eta_at')), _number(normalized_plan.get('departure_at')), _number(normalized_plan.get('updated_at')))
                    if not anchor or now - anchor <= MOBILE_TRAVEL_TTL_SECONDS:
                        self._mobile_trip_plans[user_id] = normalized_plan

        if restored_sessions or restored_refresh_tokens or restored_locations:
            logger.info(
                '[RealityCompanion] 移动端网关已恢复重启前有效会话 sessions=%d refresh_tokens=%d locations=%d pending_boot=%d',
                restored_sessions,
                restored_refresh_tokens,
                restored_locations,
                staged_pending,
            )
        return (restored_sessions, restored_locations)

    def _mobile_cleanup_sessions(self) -> None:
        now = time.time()
        persisted_dirty = False
        with self._mobile_state_lock:
            expired = [key for key, item in self._mobile_sessions.items() if not isinstance(item, dict) or _number(item.get('expires_at')) <= now]
            for key in expired:
                removed = self._mobile_sessions.pop(key, None)
                if isinstance(removed, dict) and removed.get('user_id'):
                    self._mobile_snapshot_owner.session_changed(removed['user_id'])
                persisted_dirty = True
            expired_refresh = [
                key for key, item in self._mobile_refresh_tokens.items()
                if not isinstance(item, dict) or item.get('revoked') is True or _number(item.get('expires_at')) <= now
            ]
            for key in expired_refresh:
                self._mobile_refresh_tokens.pop(key, None)
                persisted_dirty = True
            location_retention = self._mobile_location_stale_retention()
            expired_locations = [
                user_id for user_id, item in self._mobile_locations.items()
                if not isinstance(item, dict) or now - _number(item.get('received_at') or item.get('captured_at')) > location_retention
            ]
            for user_id in expired_locations:
                removed = self._mobile_locations.pop(user_id, None)
                if isinstance(removed, dict):
                    cap = _number(removed.get('captured_at') or removed.get('received_at'))
                    if cap:
                        self._mobile_location_expired[user_id] = max(0, int(now - cap))
                self._mobile_snapshot_owner.invalidate(user_id, ('location',))
                persisted_dirty = True
            stale_devices = [user_id for user_id, item in self._mobile_device_status.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > 24 * 60 * 60]
            for user_id in stale_devices:
                self._mobile_device_status.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('device',))
            stale_telemetry = [user_id for user_id, item in self._mobile_telemetry.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > self._mobile_telemetry_ttl()] if self._mobile_telemetry else []
            for user_id in stale_telemetry:
                self._mobile_telemetry.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('telemetry',))
            stale_activity = [user_id for user_id, item in self._mobile_activity.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > self._mobile_activity_ttl()] if self._mobile_activity else []
            for user_id in stale_activity:
                self._mobile_activity.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('activity',))
            stale_screen_clients = [user_id for user_id, item in self._mobile_screen_clients.items() if not isinstance(item, dict) or now - _number(item.get('last_seen_at')) > 5 * 60]
            for user_id in stale_screen_clients:
                self._mobile_screen_clients.pop(user_id, None)
            stale_travel: list[str] = []
            for user_id, tstate in self._mobile_travel.items():
                if not isinstance(tstate, dict) or now - _number(tstate.get('updated_at')) > MOBILE_TRAVEL_TTL_SECONDS:
                    stale_travel.append(user_id)
                elif self._mobile_expire_flight_shield_locked(tstate, now):
                    persisted_dirty = True
            for user_id in stale_travel:
                self._mobile_travel.pop(user_id, None)
                persisted_dirty = True
            stale_plans = [
                user_id for user_id, plan in self._mobile_trip_plans.items()
                if not isinstance(plan, dict) or (
                    max(_number(plan.get('eta_at')), _number(plan.get('departure_at')), _number(plan.get('updated_at'))) > 0
                    and now - max(_number(plan.get('eta_at')), _number(plan.get('departure_at')), _number(plan.get('updated_at'))) > MOBILE_TRAVEL_TTL_SECONDS
                )
            ]
            for user_id in stale_plans:
                self._mobile_trip_plans.pop(user_id, None)
                persisted_dirty = True
        if persisted_dirty:
            self._mobile_save_persisted_state()

    def _mobile_authorize(self, *, allow_pairing: bool=False, token: str | None=None) -> dict[str, Any] | None:
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return None
        if token is None:
            token = self._mobile_token_from_request()
        if not token:
            return None
        if allow_pairing:
            configured = self._mobile_pairing_token()
            if configured and hmac.compare_digest(token, configured):
                return {'user_id': self._mobile_allowed_user_id(), 'pairing': True}
        self._mobile_reconcile_pending_state()
        self._mobile_cleanup_sessions()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        evicted = False
        result: dict[str, Any] | None = None
        with self._mobile_state_lock:
            token_key = self._mobile_token_key(token)
            session = self._mobile_sessions.get(token_key)
            if not isinstance(session, dict):
                return None
            if not self._mobile_session_matches_pairing(session, current_pairing_hash):
                self._mobile_sessions.pop(token_key, None)
                self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                evicted = True
            else:
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    self._mobile_sessions.pop(token_key, None)
                    self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                    evicted = True
                elif auth_state == 'pending':
                    session['pending_host_validation'] = True
                    return None
                else:
                    session['pending_host_validation'] = False
                    session['last_seen_at'] = time.time()
                    result = dict(session)
        if evicted:
            self._mobile_save_persisted_state()
            return None
        return result

    def _mobile_session_user_for_v2(self, token: str) -> str:
        """Attest an active paired session to the local V2 host without returning its token."""
        if type(token) is not str or not token or self._mobile_runtime_stopped or (not self._mobile_enabled()):
            return ''
        self._mobile_reconcile_pending_state()
        self._mobile_cleanup_sessions()
        key = self._mobile_token_key(token)
        current_pairing_hash = self._mobile_pairing_scope_hash()
        evicted = False
        with self._mobile_state_lock:
            session = self._mobile_sessions.get(key)
            if not isinstance(session, dict):
                return ''
            if not self._mobile_session_matches_pairing(session, current_pairing_hash):
                self._mobile_sessions.pop(key, None)
                self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                evicted = True
                user_id = ''
            else:
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    self._mobile_sessions.pop(key, None)
                    self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                    evicted = True
                    user_id = ''
                elif auth_state == 'pending':
                    session['pending_host_validation'] = True
                    user_id = ''
                else:
                    session['pending_host_validation'] = False
                    session['last_seen_at'] = time.time()
                    user_id = _clean(session.get('user_id'), 120)
        if evicted:
            self._mobile_save_persisted_state()
        return user_id

    def _mobile_pair_rate_limited(self, *, succeeded: bool=False) -> bool:
        key = self._mobile_request_remote_addr() or 'unknown'
        now = time.time()
        with self._mobile_state_lock:
            self._mobile_pair_attempts = {remote: [value for value in values if now - value <= 60] for remote, values in self._mobile_pair_attempts.items() if any((now - value <= 60 for value in values))}
            attempts = [value for value in self._mobile_pair_attempts.get(key, []) if now - value <= 60]
            if succeeded:
                self._mobile_pair_attempts.pop(key, None)
                return False
            limited = len(attempts) >= 8
            if not limited:
                attempts.append(now)
                self._mobile_pair_attempts[key] = attempts
            return limited

    def _mobile_store_session(self, token: str, session: dict[str, Any]) -> None:
        user_id = _clean(session.get('user_id'), 120)
        pairing_hash = self._mobile_pairing_scope_hash()
        with self._mobile_state_lock:
            existing = [(key, item) for key, item in self._mobile_sessions.items() if isinstance(item, dict) and _clean(item.get('user_id'), 120) == user_id]
            if len(existing) >= MOBILE_MAX_SESSIONS_PER_USER:
                oldest_key, _ = min(existing, key=lambda pair: _number(pair[1].get('created_at')))
                self._mobile_sessions.pop(oldest_key, None)
            if pairing_hash:
                session['pairing_hash'] = pairing_hash
            self._mobile_sessions[self._mobile_token_key(token)] = session
            self._mobile_snapshot_owner.session_changed(user_id, session)
        self._mobile_save_persisted_state()

    @staticmethod
    def _mobile_json_error(message: str, status: int=400) -> tuple[dict[str, Any], int]:
        return ({'ok': False, 'message': _clean(message, 240)}, status)

    def _mobile_reality_status(self) -> dict[str, Any]:
        status_getter = getattr(self, 'integration_status', None)
        try:
            value = status_getter() if callable(status_getter) else {}
        except Exception:
            value = {}
        return value if isinstance(value, dict) else {}

    def _mobile_location_snapshot(self, user_id: str, *, prompt_safe: bool=False) -> dict[str, Any]:
        self._mobile_cleanup_sessions()
        uid = _clean(user_id, 120)
        now = time.time()
        with self._mobile_state_lock:
            stored = self._mobile_locations.get(uid)
            tstate = self._mobile_travel.get(uid)
            if isinstance(tstate, dict) and isinstance(stored, dict):
                self._mobile_decay_stale_travel_locked(tstate, stored, now)
            item = dict(stored) if isinstance(stored, dict) else None
            was_revoked = uid in self._mobile_location_revoked
            expired_age = self._mobile_location_expired.get(uid)
        if not isinstance(item, dict):
            if was_revoked:
                return {'available': False, 'reason': 'revoked', 'is_stale': False, 'freshness': 'revoked'}
            if expired_age is not None:
                return {'available': False, 'reason': 'location_expired', 'is_stale': False, 'freshness': 'expired', 'age_seconds': expired_age}
            return {'available': False, 'reason': 'no_recent_location'}
        captured_at = _number(item.get('captured_at'))
        received_at = _number(item.get('received_at') or captured_at)
        age = max(0, int(now - captured_at)) if captured_at else 0
        retention_age = max(0, int(now - received_at)) if received_at else 0
        fresh_ttl = self._mobile_location_ttl()
        stale_retention = self._mobile_location_stale_retention()
        if not captured_at or not received_at or retention_age > stale_retention:
            return {'available': False, 'reason': 'location_expired', 'is_stale': False, 'freshness': 'expired', 'age_seconds': age}
        is_stale = retention_age > fresh_ttl
        freshness = 'stale_recent' if is_stale else 'fresh'
        place = item.get('place') if isinstance(item.get('place'), dict) else {}
        prompt_place = {'matched': bool(place.get('matched')), 'name': _clean(place.get('name'), 40), 'kind': _clean(place.get('kind'), 24), 'distance_m': round(max(0.0, _number(place.get('distance_m'))), 0), 'radius_m': round(max(0.0, _number(place.get('radius_m'))), 0)}
        confidence = _clean(place.get('confidence'), 32)
        aliases = [_clean(alias_item, 40) for alias_item in list(place.get('aliases') or [])[:8] if _clean(alias_item, 40)]
        parent_name = _clean(place.get('parent_name'), 40)
        if confidence:
            prompt_place['confidence'] = confidence
        if aliases:
            prompt_place['aliases'] = aliases
        if parent_name:
            prompt_place['parent_name'] = parent_name
        amap = item.get('amap') if isinstance(item.get('amap'), dict) else {}
        precision = self._mobile_location_address_precision()
        if prompt_safe:
            projected = project_amap_for_precision(amap, precision) if amap else {}
            area_label = _clean(projected.get('area_label'), 100)
            if area_label:
                prompt_place['area_label'] = area_label
                prompt_place['area_source'] = 'amap'
            if precision in ('street', 'precise'):
                for key, limit in (('township', 40), ('street', 60), ('business_area', 48), ('aoi', 60), ('street_label', 120)):
                    val = _clean(projected.get(key), limit)
                    if val:
                        prompt_place[key] = val
            if precision == 'precise':
                for key, limit in (('number', 24), ('poi', 80), ('poi_type', 48), ('building', 60), ('neighborhood', 60), ('formatted_address', 180), ('precise_label', 180)):
                    val = _clean(projected.get(key), limit)
                    if val:
                        prompt_place[key] = val
        elif amap:
            clean_amap = {
                key: _clean(amap.get(key), 180)
                for key in (
                    'province', 'city', 'district', 'township', 'street', 'number',
                    'business_area', 'aoi', 'building', 'neighborhood', 'poi', 'poi_type',
                    'formatted_address', 'area_label', 'street_label', 'precise_label', 'source',
                )
                if _clean(amap.get(key), 180)
            }
            prompt_place['amap'] = clean_amap
        activity_note = sanitize_activity_note(item.get('label'), require_prefix=True)
        arrived_at = _number(item.get('arrived_at'), captured_at) or captured_at
        stay_seconds = max(0, int(time.time() - arrived_at)) if arrived_at else 0
        coord_system = self._normalize_mobile_coord_system(item.get('coord_system'), provider=item.get('provider'))
        snapshot = {
            'available': True,
            'latitude': round(_number(item.get('latitude')), 3),
            'longitude': round(_number(item.get('longitude')), 3),
            'coord_system': coord_system,
            'address_precision': precision,
            'accuracy_m': round(max(0.0, _number(item.get('accuracy_m'))), 1),
            'altitude_m': round(_number(item.get('altitude_m')), 1) if item.get('altitude_m') is not None else None,
            'speed_mps': round(max(0.0, _number(item.get('speed_mps'))), 1),
            'bearing': round(_number(item.get('bearing')), 1) if item.get('bearing') is not None else None,
            'label': '' if prompt_safe else _clean(item.get('label'), 40),
            'place': prompt_place,
            'captured_at': captured_at,
            'received_at': received_at,
            'last_updated_at': received_at,
            'arrived_at': arrived_at,
            'stay_seconds': stay_seconds,
            'age_seconds': age,
            'is_stale': is_stale,
            'freshness': freshness,
            'ttl_seconds': fresh_ttl,
            'stale_retention_seconds': stale_retention,
            'source': 'android_foreground_location',
        }
        geofence_event = _clean(item.get('geofence_event'), 16).lower()
        if geofence_event:
            snapshot['geofence_event'] = geofence_event
        if not prompt_safe:
            snapshot['exact_latitude'] = round(_number(item.get('latitude')), 6)
            snapshot['exact_longitude'] = round(_number(item.get('longitude')), 6)
            provider = _clean(item.get('provider'), 32).lower()
            if provider:
                snapshot['provider'] = provider
            motion_state = _clean(item.get('motion_state'), 24).lower()
            if motion_state:
                snapshot['motion_state'] = motion_state
            if amap:
                snapshot['amap'] = dict(prompt_place.get('amap') or {})
            snapshot['effective_prompt_preview'] = self._mobile_effective_prompt_preview(item, precision=precision)
        travel_phase = _clean(item.get('travel_phase'), 24).lower()
        if travel_phase in MOBILE_TRAVEL_PHASES:
            snapshot['travel_phase'] = travel_phase
        travel_mode = _clean(item.get('travel_mode'), 24).lower()
        if travel_mode in MOBILE_TRAVEL_MODES:
            snapshot['travel_mode'] = travel_mode
        if activity_note:
            snapshot['activity_note'] = activity_note
        return snapshot

    @staticmethod
    def _mobile_expire_flight_shield_locked(state: dict[str, Any], now: float) -> bool:
        """Auto-lift an expired flight quiet-shield after its 18h safety cap."""
        if state.get('in_flight') is not True:
            return False
        until = _number(state.get('flight_shield_until'))
        since = _number(state.get('flight_shield_since'))
        effective_until = until if until > 0 else (since + MOBILE_FLIGHT_SHIELD_MAX_SECONDS if since > 0 else 0.0)
        if effective_until > 0 and now >= effective_until:
            state['in_flight'] = False
            state['flight_shield_until'] = None
            if state.get('current_phase') == 'in_flight':
                state['current_phase'] = 'idle'
            return True
        return False

    @staticmethod
    def _mobile_decay_stale_travel_locked(
        state: dict[str, Any],
        loc: dict[str, Any] | None,
        now: float,
    ) -> bool:
        """Auto-decay sticky commuting/departed phases to idle after 10 min stationary."""
        if state.get('in_flight') is True:
            return False
        if state.get('current_phase') not in {'commuting', 'departed'}:
            return False
        if not isinstance(loc, dict):
            return False
        if _clean(loc.get('motion_state'), 24).lower() != 'stationary':
            return False
        stat_since = (
            _number(loc.get('stationary_since'))
            or _number(loc.get('arrived_at'))
            or _number(loc.get('captured_at'))
        )
        if not stat_since or (now - stat_since) < MOBILE_TRAVEL_STATIONARY_DECAY_SECONDS:
            return False
        state['current_phase'] = 'idle'
        state['mode'] = 'unknown'
        state['updated_at'] = now
        if _clean(loc.get('travel_phase'), 24).lower() in {'commuting', 'departed'}:
            loc['travel_phase'] = 'idle'
            loc['travel_mode'] = 'unknown'
        return True

    def _mobile_ensure_travel_state_locked(self, user_id: str, now: float) -> dict[str, Any]:
        state = self._mobile_travel.get(user_id)
        if not isinstance(state, dict):
            state = {
                'current_phase': 'idle',
                'mode': 'unknown',
                'reaction_mode': 'milestones',
                'in_flight': False,
                'flight_shield_since': None,
                'flight_shield_until': None,
                'last_event_at': 0.0,
                'last_milestone': None,
                'recent_events': [],
                'seen_event_ids': [],
                'user_trail': [],
                'flight_origin': None,
                'flight_arc': None,
                'updated_at': now,
            }
            self._mobile_travel[user_id] = state
        return state

    def _mobile_apply_travel_event_locked(
        self,
        user_id: str,
        event: dict[str, Any],
        *,
        now: float,
    ) -> tuple[dict[str, Any], bool]:
        """Apply one normalized travel event idempotently under ``_mobile_state_lock``."""
        state = self._mobile_ensure_travel_state_locked(user_id, now)
        self._mobile_expire_flight_shield_locked(state, now)

        event_id = str(event.get('event_id') or '')
        seen_ids: list[str] = list(state.get('seen_event_ids') or [])
        if event_id and event_id in seen_ids:
            existing = next(
                (item for item in (state.get('recent_events') or []) if isinstance(item, dict) and item.get('event_id') == event_id),
                event,
            )
            return (dict(existing), True)

        if event_id:
            seen_ids.append(event_id)
            if len(seen_ids) > MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS:
                seen_ids = seen_ids[-MOBILE_TRAVEL_MAX_SEEN_EVENT_IDS:]
            state['seen_event_ids'] = seen_ids

        event_type = str(event.get('event_type') or event.get('type') or '').strip().lower()
        occurred_at = _number(event.get('occurred_at'), now)
        last_event_at = _number(state.get('last_event_at'), 0.0)
        is_newest = occurred_at >= last_event_at

        reaction_mode = str(event.get('reaction_mode') or '').strip().lower()
        if reaction_mode in MOBILE_TRAVEL_REACTION_MODES:
            state['reaction_mode'] = reaction_mode
        else:
            event = {**event, 'reaction_mode': str(state.get('reaction_mode') or 'milestones')}

        plan = self._mobile_trip_plans.get(user_id)
        if is_newest:
            state['last_event_at'] = occurred_at
            next_phase = event_type_to_phase(event_type)
            state['current_phase'] = next_phase
            ev_mode = str(event.get('mode') or '').strip().lower()
            if ev_mode in MOBILE_TRAVEL_MODES:
                if (
                    ev_mode != 'unknown'
                    or next_phase in {'idle', 'arrived'}
                    or event_type in {'arrived_home', 'arrived_destination'}
                    or state.get('mode') == 'unknown'
                ):
                    state['mode'] = ev_mode

        loc = self._mobile_locations.get(user_id)
        if event_type == 'arrived_airport':
            origin_lat = event.get('lat', (loc or {}).get('latitude'))
            origin_lng = event.get('lng', (loc or {}).get('longitude'))
            if origin_lat is not None and origin_lng is not None:
                to_place = event.get('to_place') if isinstance(event.get('to_place'), dict) else {}
                state['flight_origin'] = {
                    'lat': round(_number(origin_lat), 6),
                    'lng': round(_number(origin_lng), 6),
                    'name': _clean(to_place.get('name'), 60),
                    'city': _clean(to_place.get('city'), 40),
                }
            if isinstance(plan, dict) and plan.get('mode') == 'flight' and plan.get('status') == 'planned':
                plan['status'] = 'boarding'
                plan['updated_at'] = now
        elif event_type == 'flight_offline':
            recent_arrivals = [
                _number(item.get('occurred_at'))
                for item in (state.get('recent_events') or [])
                if isinstance(item, dict)
                and item.get('event_type') in {'landed_flight', 'arrived_home', 'arrived_destination'}
            ]
            latest_arrival_at = max(recent_arrivals, default=0.0)
            shield_until = occurred_at + MOBILE_FLIGHT_SHIELD_MAX_SECONDS
            if occurred_at >= latest_arrival_at and now < shield_until:
                state['in_flight'] = True
                state['current_phase'] = 'in_flight'
                state['mode'] = 'flight'
                state['flight_shield_since'] = occurred_at
                state['flight_shield_until'] = shield_until
                origin_lat = event.get('lat', (loc or {}).get('latitude'))
                origin_lng = event.get('lng', (loc or {}).get('longitude'))
                if state.get('flight_origin') is None and origin_lat is not None and origin_lng is not None:
                    from_place = event.get('from_place') if isinstance(event.get('from_place'), dict) else {}
                    state['flight_origin'] = {
                        'lat': round(_number(origin_lat), 6),
                        'lng': round(_number(origin_lng), 6),
                        'name': _clean(from_place.get('name'), 60),
                        'city': _clean(from_place.get('city'), 40),
                    }
                if isinstance(plan, dict) and plan.get('mode') == 'flight' and plan.get('status') in {'planned', 'boarding'}:
                    plan['status'] = 'in_transit'
                    plan['updated_at'] = now
        elif event_type == 'landed_flight':
            state['in_flight'] = False
            state['flight_shield_until'] = None
            state['current_phase'] = 'arrived'
            state['mode'] = 'flight'
            origin_data = state.get('flight_origin') if isinstance(state.get('flight_origin'), dict) else None
            if origin_data is None and event.get('origin_lat') is not None and event.get('origin_lng') is not None:
                from_place = event.get('from_place') if isinstance(event.get('from_place'), dict) else {}
                origin_data = {
                    'lat': round(_number(event.get('origin_lat')), 6),
                    'lng': round(_number(event.get('origin_lng')), 6),
                    'name': _clean(from_place.get('name'), 60),
                    'city': _clean(from_place.get('city'), 40),
                }
            elif origin_data is None and isinstance(plan, dict) and plan.get('origin_lat') is not None and plan.get('origin_lng') is not None:
                origin_data = {
                    'lat': round(_number(plan.get('origin_lat')), 6),
                    'lng': round(_number(plan.get('origin_lng')), 6),
                    'name': _clean(plan.get('origin_city'), 60),
                    'city': _clean(plan.get('origin_city'), 40),
                }
            dest_lat = event.get('lat', (loc or {}).get('latitude'))
            dest_lng = event.get('lng', (loc or {}).get('longitude'))
            if origin_data is not None and dest_lat is not None and dest_lng is not None:
                to_place = event.get('to_place') if isinstance(event.get('to_place'), dict) else {}
                state['flight_arc'] = {
                    'active': False,
                    'status': 'landed',
                    'mode': 'flight',
                    'flight_no': str(event.get('flight_no') or (plan or {}).get('flight_no') or ''),
                    'origin': dict(origin_data),
                    'destination': {
                        'lat': round(_number(dest_lat), 6),
                        'lng': round(_number(dest_lng), 6),
                        'name': _clean(to_place.get('name'), 60),
                        'city': _clean(to_place.get('city'), 40),
                    },
                    'departure_at': _number(state.get('flight_shield_since')) or (plan or {}).get('departure_at'),
                    'landed_at': occurred_at,
                }
            if isinstance(plan, dict) and plan.get('mode') == 'flight' and plan.get('status') in {'planned', 'boarding', 'in_transit'}:
                plan['status'] = 'landed'
                plan['updated_at'] = now
        elif event_type in {'arrived_home', 'arrived_destination'}:
            shield_since = _number(state.get('flight_shield_since'), 0.0)
            if state.get('in_flight') is True and occurred_at >= shield_since:
                state['in_flight'] = False
                state['flight_shield_until'] = None

        if event_type != 'commuting':
            prev_ms = state.get('last_milestone') if isinstance(state.get('last_milestone'), dict) else None
            if prev_ms is None or occurred_at >= _number(prev_ms.get('occurred_at'), 0.0):
                state['last_milestone'] = dict(event)

        incoming_pts: list[list[float]] = []
        raw_trail = event.get('trail_points')
        if isinstance(raw_trail, list):
            incoming_pts.extend(raw_trail)
        if event.get('lat') is not None and event.get('lng') is not None:
            incoming_pts.append([round(_number(event['lat']), 6), round(_number(event['lng']), 6), round(occurred_at, 1)])
        if incoming_pts:
            prev_trail = list(state.get('user_trail') or [])
            flight_cont = event_type in {'landed_flight', 'flight_offline'} or str(event.get('mode') or '') == 'flight'
            state['user_trail'] = merge_user_trail(
                prev_trail,
                incoming_pts,
                max_points=MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS,
                prev_accuracy_m=state.get('_last_trail_acc_m'),
                travel_mode=str(event.get('mode') or ''),
                flight_continuity=flight_cont,
            )

        recent = [e for e in (state.get('recent_events') or []) if isinstance(e, dict)]
        recent.append(dict(event))
        recent.sort(key=lambda item: _number(item.get('occurred_at')), reverse=True)
        state['recent_events'] = recent[:MOBILE_TRAVEL_MAX_RECENT_EVENTS]
        state['updated_at'] = now
        return (event, False)

    def _mobile_evaluate_flight_safety_net(
        self,
        user_id: str,
        *,
        now: float | None = None,
        airplane_mode: bool = False,
    ) -> dict[str, Any] | None:
        """Check and synthesize server-side ``flight_offline`` when silent at airport or on a flight plan."""
        uid = _clean(user_id, 120)
        if not uid or self._mobile_runtime_stopped:
            return None
        now_ts = float(now if now is not None else time.time())
        synthesized: dict[str, Any] | None = None
        with self._mobile_state_lock:
            state = self._mobile_travel.get(uid)
            if isinstance(state, dict):
                self._mobile_expire_flight_shield_locked(state, now_ts)
            loc = self._mobile_locations.get(uid)
            plan = self._mobile_trip_plans.get(uid)
            candidate = detect_server_flight_offline(
                state,
                loc,
                plan,
                user_id=uid,
                now=now_ts,
                airplane_mode=airplane_mode,
            )
            if candidate is not None:
                applied, deduped = self._mobile_apply_travel_event_locked(uid, candidate, now=now_ts)
                if not deduped:
                    synthesized = applied
        if synthesized is not None:
            self._mobile_save_persisted_state()
            self._schedule_v2_travel_event(uid, synthesized)
        return synthesized

    def _mobile_allow_prompt_coordinates(self, *, scope_kind: str = 'private') -> bool:
        if str(scope_kind or '').strip().lower() != 'private':
            return False
        if allow_prompt_coordinates_enabled(getattr(self, 'config', None), scope_kind='private'):
            return True
        ctrl_cfg = getattr(getattr(self, 'controller', None), 'config', None)
        return allow_prompt_coordinates_enabled(ctrl_cfg, scope_kind='private')

    def _mobile_travel_snapshot(
        self,
        user_id: str,
        *,
        prompt_safe: bool = False,
        scope_kind: str = 'private',
    ) -> dict[str, Any]:
        """Return bounded travel state; honors private-only ``mobile.allow_prompt_coordinates``."""
        uid = _clean(user_id, 120)
        if not uid:
            return {'available': False, 'reason': 'user_missing'}
        now = time.time()
        self._mobile_evaluate_flight_safety_net(uid, now=now)
        with self._mobile_state_lock:
            state = self._mobile_travel.get(uid)
            loc = self._mobile_locations.get(uid)
            if isinstance(state, dict):
                self._mobile_expire_flight_shield_locked(state, now)
                self._mobile_decay_stale_travel_locked(state, loc, now)
            tstate = dict(state) if isinstance(state, dict) else None
            plan = self._mobile_trip_plans.get(uid)
            plan_copy = dict(plan) if isinstance(plan, dict) else None
            loc_copy = dict(loc) if isinstance(loc, dict) else None

        if tstate is None and plan_copy is None:
            return {'available': False, 'reason': 'no_travel_state'}

        phase = str((tstate or {}).get('current_phase') or 'idle')
        mode = str((tstate or {}).get('mode') or (plan_copy or {}).get('mode') or 'unknown')
        reaction_mode = str((tstate or {}).get('reaction_mode') or (plan_copy or {}).get('reaction_mode') or 'milestones')
        proactive_mode = self.mobile_proactive_travel_mode(uid)
        in_flight = bool((tstate or {}).get('in_flight'))
        shield_since = (tstate or {}).get('flight_shield_since')
        shield_until = (tstate or {}).get('flight_shield_until')
        last_milestone = dict(tstate['last_milestone']) if isinstance((tstate or {}).get('last_milestone'), dict) else None
        recent_events = [dict(e) for e in list((tstate or {}).get('recent_events') or [])[:12] if isinstance(e, dict)]
        updated_at = _number((tstate or {}).get('updated_at') or (plan_copy or {}).get('updated_at'), now)

        out: dict[str, Any] = {
            'available': True,
            'current_phase': phase,
            'mode': mode,
            'reaction_mode': reaction_mode,
            'proactive_travel_mode': proactive_mode,
            'in_flight': in_flight,
            'flight_shield_active': in_flight,
            'flight_shield_since': shield_since if in_flight else None,
            'flight_shield_until': shield_until if in_flight else None,
            'last_milestone': last_milestone,
            'recent_events': recent_events,
            'trip_plan': plan_copy,
            'updated_at': updated_at,
        }
        allow_coords = self._mobile_allow_prompt_coordinates(scope_kind=scope_kind)
        if prompt_safe and not allow_coords:
            return strip_coordinates_recursive(out, allow_prompt_coordinates=False, scope_kind=scope_kind)

        user_trail = [list(pt) for pt in list((tstate or {}).get('user_trail') or [])[-MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS:]]
        flight_arc = build_flight_arc(tstate, loc_copy, plan_copy, now=now)
        out['user_trail'] = user_trail
        out['flight_arc'] = flight_arc
        if prompt_safe:
            return strip_coordinates_recursive(out, allow_prompt_coordinates=allow_coords, scope_kind=scope_kind)
        return out

    async def _notify_v2_travel_event(self, user_id: str, event: dict[str, Any]) -> None:
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
            notifier = getattr(api, 'notify_mobile_travel_event', None) if api is not None else None
            if not callable(notifier):
                return
            result = notifier(user_id, dict(event))
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, dict) and result.get('accepted') is False and result.get('reason'):
                logger.info('[RealityCompanion] 手机出行事件未触发主动联系 event_type=%s reason=%s',
                            _clean(event.get('event_type'), 40), _clean(result.get('reason'), 80))
        except Exception as exc:
            logger.debug('[RealityCompanion] 手机出行事件联动暂时失败: %s', _clean(exc, 160))

    def _schedule_v2_travel_event(self, user_id: str, event: dict[str, Any]) -> None:
        normalized = _clean(user_id, 120)
        if not normalized or self._mobile_runtime_stopped or not isinstance(event, dict):
            return
        task_key = f"{normalized}:{_clean(event.get('event_id'), 80)}"
        try:
            creator = getattr(self, '_create_lifecycle_background_task', None)
            coro = self._notify_v2_travel_event(normalized, dict(event))
            task = (creator(coro, label='mobile_travel_event_notify')
                    if callable(creator) else asyncio.create_task(coro))
        except RuntimeError:
            return
        self._mobile_travel_notify_tasks[task_key] = task

        def _done(done: asyncio.Task) -> None:
            if self._mobile_travel_notify_tasks.get(task_key) is done:
                self._mobile_travel_notify_tasks.pop(task_key, None)
            if not done.cancelled():
                done.exception()
        task.add_done_callback(_done)

    def mobile_context(self, user_id: str='', *, prompt_safe: bool=False, scope_kind: str='private') -> dict[str, Any]:
        """Return authorized mobile facts for V2's current private window.

        When ``prompt_safe=True``, strips all raw coordinates and trails unless
        the private owner explicitly enabled ``mobile.allow_prompt_coordinates``
        (group scopes ALWAYS fail closed and strip all coordinates).
        """
        normalized = _clean(user_id, 120)
        enabled = bool(normalized and (not self._mobile_runtime_stopped) and self._mobile_enabled())
        allow_coords = self._mobile_allow_prompt_coordinates(scope_kind=scope_kind)
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            snapshot = {'available': False, 'reason': 'mobile_gateway_disabled'}
        else:
            snapshot = self._mobile_location_snapshot(normalized, prompt_safe=not allow_coords) if normalized else {'available': False, 'reason': 'user_missing'}
        device_snapshot = self._mobile_device_snapshot(normalized) if enabled else {'available': False, 'reason': 'mobile_gateway_disabled'}
        moments_snapshot = self._mobile_moments_snapshot(normalized, prompt_safe=True) if enabled else []
        travel_snapshot = (
            self._mobile_travel_snapshot(normalized, prompt_safe=True, scope_kind=scope_kind)
            if enabled else {'available': False, 'reason': 'mobile_gateway_disabled'}
        )
        life_signals_snapshot = (
            self._mobile_life_signals_snapshot(normalized)
            if enabled else {'available': False, 'active_count': 0, 'cards': [], 'system_context': None}
        )
        result = {
            'available': bool(snapshot.get('available') or travel_snapshot.get('available') or life_signals_snapshot.get('available')),
            'user_id': normalized,
            'location': snapshot,
            'travel': travel_snapshot,
            'device': device_snapshot,
            'activity': self._mobile_activity_snapshot(normalized, prompt_safe=True) if enabled else {'available': False, 'reason': 'mobile_gateway_disabled'},
            'telemetry': self._mobile_telemetry_snapshot(normalized, prompt_safe=True) if enabled else {'available': False, 'reason': 'mobile_gateway_disabled'},
            'life_signals': life_signals_snapshot,
            'moments': moments_snapshot,
            'privacy': {
                'coordinates_rounded': True,
                'coordinates_stripped': bool(prompt_safe and not allow_coords),
                'allow_prompt_coordinates': allow_coords,
                'travel_coordinate_free': not allow_coords,
                'address_precision': self._mobile_location_address_precision(),
                'foreground_only': True,
                'device_status_short_lived': True,
                'telemetry_short_lived': True,
                'telemetry_prompt_safe_projection': True,
                'moments_private_only': True,
                'expires_after_seconds': self._mobile_location_ttl(),
                'stale_retention_seconds': self._mobile_location_stale_retention(),
                'telemetry_expires_after_seconds': self._mobile_telemetry_ttl(),
                'activity_expires_after_seconds': self._mobile_activity_ttl(),
            },
        }
        if prompt_safe:
            return strip_coordinates_recursive(result, allow_prompt_coordinates=allow_coords, scope_kind=scope_kind)
        return result

    def _mobile_activity_snapshot(self, user_id: str, *, prompt_safe: bool=False) -> dict[str, Any]:
        if not self._mobile_activity_enabled():
            return {'available': False, 'reason': 'activity_disabled'}
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            stored = self._mobile_activity.get(_clean(user_id, 120))
            item = dict(stored) if isinstance(stored, dict) else None
        if not isinstance(item, dict):
            return {'available': False, 'reason': 'no_recent_activity'}
        received_at = _number(item.get('received_at'))
        captured_at = _number(item.get('captured_at'))
        age = max(0, int(time.time() - received_at)) if received_at else 0
        if not received_at or age > self._mobile_activity_ttl():
            return {'available': False, 'reason': 'activity_expired', 'age_seconds': age}
        category = _clean(item.get('category'), 24).lower() or 'other'
        label = sanitize_mobile_untrusted_text(item.get('app_label'), MOBILE_ACTIVITY_MAX_LABEL)
        display_title_clean = sanitize_mobile_untrusted_text(item.get('display_title'), MOBILE_ACTIVITY_MAX_LABEL)
        result: dict[str, Any] = {'available': True, 'category': category if category in MOBILE_ACTIVITY_CATEGORIES else 'other', 'app_label': label or '其他应用', 'display_title': display_title_clean or label or '其他应用', 'captured_at': captured_at, 'last_report_at': received_at, 'age_seconds': age, 'stale': age > 5 * 60, 'source': 'android_usage_summary', 'privacy_mode': bool(item.get('privacy_mode', True)), 'music': {'playing': bool(item.get('music_playing')), 'source': sanitize_mobile_untrusted_text(item.get('music_source'), MOBILE_ACTIVITY_MAX_LABEL)}}
        now_playing = item.get('now_playing')
        if isinstance(now_playing, dict) and (now_playing.get('title') or now_playing.get('artist')):
            result['now_playing'] = dict(now_playing)
        routine_signal = _normalize_routine_signal(item.get('routine_signal'))
        if routine_signal:
            result['routine_signal'] = routine_signal
        if not prompt_safe:
            result['app_id'] = _clean(item.get('app_id'), 160)
        return result

    async def _notify_v2_location(self, user_id: str) -> None:
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
            notifier = getattr(api, 'notify_mobile_location_update', None) if api is not None else None
            if not callable(notifier):
                return
            result = notifier(user_id)
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, dict) and result.get("accepted") is False and result.get("reason"):
                logger.info('[RealityCompanion] 手机位置未触发主动联系 reason=%s',
                            _clean(result.get("reason"), 80))
        except Exception as exc:
            logger.debug('[RealityCompanion] 手机位置主动联动暂时失败: %s', _clean(exc, 160))

    def _mobile_location_event(self, user_id: str) -> asyncio.Event:
        event = self._mobile_location_events.get(user_id)
        if event is None:
            event = asyncio.Event()
            self._mobile_location_events[user_id] = event
        return event

    async def _run_mobile_location_pipeline(self, user_id: str) -> None:
        """Enrich the newest location with AMap before notifying V2 proactive delivery."""
        notified_seq = -1
        event = self._mobile_location_event(user_id)
        while not self._mobile_runtime_stopped:
            with self._mobile_state_lock:
                self._mobile_location_notify_pending.discard(user_id)
                event.clear()
                item = self._mobile_locations.get(user_id)
                seq = int(item.get('_seq') or 0) if isinstance(item, dict) else -1
                already_enriched = isinstance(item.get('amap'), dict) and bool(item.get('amap')) if isinstance(item, dict) else False
            if not isinstance(item, dict) or seq <= notified_seq:
                break
            if self._mobile_amap_enabled() and not already_enriched:
                key = self._mobile_amap_grid_key(item.get('latitude'), item.get('longitude'))
                if key:
                    cached = self._mobile_amap_cached(key)
                    if cached is not None:
                        self._apply_mobile_amap_result(key, cached, user_id=user_id, item=item, expected_seq=seq)
                    else:
                        amap_task = self._ensure_mobile_amap_task(
                            key, item.get('latitude'), item.get('longitude'),
                            coord_system=str(item.get('coord_system') or 'wgs84'),
                        )
                        if amap_task is not None and not amap_task.done():
                            amap_waiter = asyncio.ensure_future(asyncio.shield(amap_task))
                            update_waiter = asyncio.create_task(event.wait())
                            try:
                                done, _pending = await asyncio.wait(
                                    {amap_waiter, update_waiter},
                                    timeout=self._mobile_amap_notify_wait_seconds(),
                                    return_when=asyncio.FIRST_COMPLETED,
                                )
                            finally:
                                for waiter in (amap_waiter, update_waiter):
                                    if not waiter.done():
                                        waiter.cancel()
                                await asyncio.gather(amap_waiter, update_waiter, return_exceptions=True)
                            if amap_waiter not in done and update_waiter in done:
                                continue
                            if amap_waiter in done and not amap_waiter.cancelled() and amap_waiter.exception() is None:
                                result = amap_waiter.result()
                                if isinstance(result, dict):
                                    self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=seq)
                        elif amap_task is not None and amap_task.done() and not amap_task.cancelled() and amap_task.exception() is None:
                            result = amap_task.result()
                            if isinstance(result, dict):
                                self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=seq)
            with self._mobile_state_lock:
                current = self._mobile_locations.get(user_id)
                current_seq = int(current.get('_seq') or 0) if isinstance(current, dict) else -1
            if current is not item or current_seq != seq:
                if current is None:
                    break
                continue
            notified_seq = seq
            await self._notify_v2_location(user_id)

    def _schedule_v2_location_notification(self, user_id: str) -> None:
        normalized = _clean(user_id, 120)
        if not normalized or self._mobile_runtime_stopped:
            return
        with self._mobile_state_lock:
            current = self._mobile_locations.get(normalized)
        if isinstance(current, dict) and self._mobile_amap_enabled() and not current.get('amap'):
            self._schedule_mobile_amap_enrichment(normalized, current)
        previous = self._mobile_location_notify_tasks.get(normalized)
        if isinstance(previous, asyncio.Task) and (not previous.done()):
            self._mobile_location_notify_pending.add(normalized)
            self._mobile_location_event(normalized).set()
            return
        try:
            creator = getattr(self, '_create_lifecycle_background_task', None)
            task = (creator(self._run_mobile_location_pipeline(normalized), label='mobile_location_notify')
                    if callable(creator) else asyncio.create_task(self._run_mobile_location_pipeline(normalized)))
        except RuntimeError:
            return
        self._mobile_location_notify_tasks[normalized] = task

        def clear(done: asyncio.Task) -> None:
            if self._mobile_location_notify_tasks.get(normalized) is done:
                self._mobile_location_notify_tasks.pop(normalized, None)
            if not done.cancelled():
                done.exception()
            if not self._mobile_runtime_stopped and normalized in self._mobile_location_notify_pending:
                self._mobile_location_notify_pending.discard(normalized)
                self._schedule_v2_location_notification(normalized)
        task.add_done_callback(clear)

    def _mobile_screen_status(self, user_id: str) -> dict[str, Any]:
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            stored = self._mobile_screen_clients.get(_clean(user_id, 120))
            item = dict(stored) if isinstance(stored, dict) else None
        if not isinstance(item, dict):
            return {'available': self._mobile_screen_upload_enabled(), 'streaming': False,
                    'online': False, 'last_report_at': None, 'age_seconds': None,
                    'reason': 'no_recent_screen_heartbeat'}
        age = max(0, int(time.time() - _number(item.get('last_seen_at'))))
        return {'available': self._mobile_screen_upload_enabled(), 'streaming': age <= 90 and bool(item.get('streaming')),
                'online': self._mobile_screen_upload_enabled() and age <= 90,
                'client_id': _clean(item.get('client_id'), 100), 'age_seconds': age,
                'last_report_at': _number(item.get('last_seen_at'))}

    def _mobile_connection_status(self, user_id: str) -> dict[str, Any]:
        devices = self._mobile_list_devices_for_user(user_id)
        return {'owner': 'astrbot_plugin_private_companion', 'execution_path': 'v2_native',
                'active_sessions': len(devices), 'devices': devices}

    def _mobile_record_upload(self, session: dict[str, Any], kind: str, received_at: float) -> None:
        """Keep receipt timestamps with the source session, never payloads or tokens."""
        with self._mobile_state_lock:
            for current in self._mobile_sessions.values():
                if (current.get('snapshot_session_ref')
                        and current.get('snapshot_session_ref') == session.get('snapshot_session_ref')):
                    current.setdefault('report_receipts', {})[kind] = received_at
                    return

    def _mobile_device_snapshot(self, user_id: str) -> dict[str, Any]:
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            stored = self._mobile_device_status.get(_clean(user_id, 120))
            item = dict(stored) if isinstance(stored, dict) else None
        if not isinstance(item, dict):
            return {'available': False, 'reason': 'no_recent_device_status'}
        captured_at = _number(item.get('captured_at'))
        received_at = _number(item.get('received_at'))
        age = max(0, int(time.time() - received_at)) if received_at else 0
        if not captured_at or not received_at:
            return {'available': False, 'reason': 'invalid_device_status'}
        battery_val = int(max(0, min(100, _number(item.get('battery_percent'))))) if item.get('battery_percent') is not None else None
        snapshot: dict[str, Any] = {
            'available': True,
            'online': age <= 5 * 60,
            'device_name': _clean(item.get('device_name'), 120) or 'Android 设备',
            'platform': _clean(item.get('platform'), 24).lower() or 'android',
            'app_state': _clean(item.get('app_state'), 24) or 'unknown',
            'battery_percent': battery_val,
            'battery_pct': battery_val,
            'charging': bool(item.get('charging')),
            'captured_at': captured_at,
            'last_report_at': received_at,
            'age_seconds': age,
            'stale': age > 5 * 60,
            'source': 'android_device_status',
        }
        if item.get('screen_on') is not None:
            snapshot['screen_on'] = bool(item.get('screen_on'))
        local_time = _clean(item.get('local_time'), 40)
        if local_time:
            snapshot['local_time'] = local_time
        tz_name = _clean(item.get('timezone'), 64)
        if tz_name:
            snapshot['timezone'] = tz_name
        return snapshot

    def _mobile_user_timezone_locked(self, user_id: str, fallback_tz: str = '') -> str:
        explicit = _clean(fallback_tz, 64)
        if explicit:
            return explicit
        device = self._mobile_device_status.get(_clean(user_id, 120))
        if isinstance(device, dict):
            return _clean(device.get('timezone'), 64)
        return ''

    def _mobile_telemetry_snapshot(self, user_id: str, *, prompt_safe: bool=False) -> dict[str, Any]:
        """Return a bounded, non-diagnostic projection of external measurements."""
        if not self._mobile_telemetry_enabled():
            return {'available': False, 'reason': 'telemetry_disabled'}
        self._mobile_cleanup_sessions()
        uid = _clean(user_id, 120)
        with self._mobile_state_lock:
            stored = self._mobile_telemetry.get(uid)
            item = dict(stored) if isinstance(stored, dict) else None
            tz_name = self._mobile_user_timezone_locked(
                uid,
                fallback_tz=str((item or {}).get('timezone') or ''),
            )
        if not isinstance(item, dict):
            return {'available': False, 'reason': 'no_recent_telemetry'}
        received_at = _number(item.get('received_at'))
        captured_at = _number(item.get('captured_at'))
        now = time.time()
        age = max(0, int(now - received_at)) if received_at else 0
        if not received_at or age > self._mobile_telemetry_ttl():
            return {'available': False, 'reason': 'telemetry_expired', 'age_seconds': age}
        today_iso = _mobile_local_date_iso(now, tz_name)
        measurements: list[dict[str, Any]] = []
        for key, raw in (item.get('measurements') or {}).items():
            if not isinstance(raw, dict):
                continue
            name = _clean(key, 40).lower()
            value = _number(raw.get('value'), float('nan'))
            unit = _clean(raw.get('unit'), 16)
            sample_at = _number(raw.get('captured_at'), captured_at)
            if not name or not math.isfinite(value) or (not unit) or (not sample_at) or (sample_at - now > 10 * 60) or (now - sample_at > self._mobile_telemetry_ttl()):
                continue
            entry: dict[str, Any] = {'type': name, 'value': round(value, 3), 'unit': unit, 'captured_at': sample_at, 'label': _telemetry_label(raw.get('label'))}
            if name == 'steps':
                sample_date_iso = _normalize_date_iso(raw.get('date_iso')) or _mobile_local_date_iso(sample_at, tz_name)
                if sample_date_iso != today_iso:
                    continue
                entry['date_iso'] = sample_date_iso
            measurements.append(entry)
        measurements.sort(key=lambda entry: entry['type'])
        activity = item.get('activity') if isinstance(item.get('activity'), dict) else {}
        activity_state = _clean(activity.get('state'), 24).lower()
        activity_duration = _number(activity.get('duration_minutes'), 0.0)
        summary_parts: list[str] = []
        labels = {'heart_rate': '心率', 'steps': '步数', 'sleep_duration': '睡眠时长', 'active_calories': '活动消耗', 'body_temperature': '体温', 'oxygen_saturation': '血氧', 'weight': '体重', 'exercise_minutes': '运动时长'}
        for entry in measurements[:MOBILE_TELEMETRY_MAX_MEASUREMENTS]:
            label = entry.get('label') or labels.get(entry['type'], entry['type'])
            summary_parts.append(f"{label} {entry['value']} {entry['unit']}")
        if activity_state:
            activity_labels = {'walking': '步行', 'running': '跑步', 'cycling': '骑行', 'resting': '休息', 'sleeping': '睡眠', 'unknown': '活动状态未知'}
            activity_label = _telemetry_label(activity.get('label'))
            text = activity_label or activity_labels.get(activity_state, activity_state)
            if activity_duration > 0:
                text += f'（约 {round(activity_duration, 1)} 分钟）'
            summary_parts.append(f'当前活动：{text}')
        activity_result = {'type': _telemetry_identifier(activity.get('type') or activity_state, MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE), 'state': activity_state, 'label': activity_label if activity_state else '', 'duration_minutes': round(max(0.0, activity_duration), 1)}
        for key in ('started_at', 'ended_at'):
            timestamp = _number(activity.get(key))
            if timestamp:
                activity_result[key] = timestamp
        if isinstance(activity.get('metrics'), list):
            activity_result['metrics'] = [dict(metric) for metric in activity['metrics'] if isinstance(metric, dict)][:MOBILE_TELEMETRY_MAX_ACTIVITY_METRICS]
        events: list[dict[str, Any]] = []
        event_summaries: list[str] = []
        for raw_event in item.get('events') or []:
            if not isinstance(raw_event, dict):
                continue
            occurred_at = _number(raw_event.get('occurred_at'))
            if not occurred_at or occurred_at - now > 10 * 60 or now - occurred_at > 7 * 24 * 60 * 60:
                continue
            event = dict(raw_event)
            event['type'] = _telemetry_identifier(event.get('type'), MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE)
            event['label'] = _telemetry_label(event.get('label'))
            items = [dict(entry) for entry in event.get('items') or [] if isinstance(entry, dict) and _telemetry_label(entry.get('name'))][:MOBILE_TELEMETRY_MAX_EVENT_ITEMS]
            if items:
                event['items'] = items
            events.append(event)
            meal_labels = {'breakfast': '早餐', 'lunch': '午餐', 'dinner': '晚餐', 'snack': '加餐'}
            title = event.get('label') or meal_labels.get(event.get('meal_type'), '') or event.get('type') or '生活事件'
            details: list[str] = []
            for entry in items:
                item_text = _telemetry_label(entry.get('name'), 80)
                amount = entry.get('amount')
                unit = _clean(entry.get('unit'), 16)
                if isinstance(amount, (int, float)):
                    item_text += f" {amount:g}{(' ' + unit if unit else '')}"
                details.append(item_text)
            if event.get('calories') is not None:
                details.append(f"{event['calories']:g} kcal")
            event_summaries.append(f'{title}' + (f"（{'；'.join(details)}）" if details else ''))
        events.sort(key=lambda event: _number(event.get('occurred_at')), reverse=True)
        if event_summaries:
            summary_parts.append('近期事件：' + '；'.join(event_summaries[:8]))
        result = {'available': bool(measurements or activity_state), 'captured_at': captured_at, 'received_at': received_at, 'age_seconds': age, 'source': _clean(item.get('source'), 48) or 'external_telemetry', 'measurements': measurements, 'activity': activity_result, 'events': events, 'summary': '；'.join(summary_parts)}
        if prompt_safe:
            result['source'] = 'user_authorized_external_telemetry'
        return result

    async def _mobile_game_status(self, *, session_token: str='') -> dict[str, Any]:
        if not session_token:
            return {'available': False, 'ready': False, 'blockers': ['请先配对手机并绑定 V2 私聊目标'], 'games': []}
        try:
            result = self.v2_host_api().companion_v2_mobile_game_status(session_token)
            if inspect.isawaitable(result):
                result = await result
        except Exception as exc:
            logger.debug('[RealityCompanion] 读取 V2 手机游戏状态失败: %s', _clean(exc, 160))
            return {'available': False, 'ready': False, 'blockers': ['暂时无法确认此手机用户的游戏授权'], 'games': []}
        if type(result) is not dict or result.get('matched') is not True:
            return {'available': False, 'ready': False, 'blockers': ['请先在 V2 配置中绑定此手机用户的私聊目标'], 'games': []}
        labels = {'tictactoe': '井字棋', 'gomoku': '五子棋', 'xiangqi': '中国象棋',
                  'pig_dice': '掷骰竞分', 'blackjack': '二十一点', 'turtle_soup': '海龟汤', 'draw_guess': '你画我猜'}
        authorized = result.get('games') if type(result.get('games')) is list else []
        games = [{'game_type': 'native_v2:' + kind, 'label': labels[kind],
                  'description': '陪伴游戏房间', 'enabled': True, 'mode': 'native_v2'}
                 for kind in labels if kind in authorized]
        ready = bool(result.get('ready') and games)
        blockers = [] if ready else ['游戏房间未启用或此私聊目标尚未授权可用游戏']
        return {'available': bool(result.get('available')), 'enabled': bool(result.get('enabled')),
                'running': bool(result.get('running')), 'ready': ready, 'blockers': blockers, 'games': games}

    async def _mobile_status_response(self, auth: dict[str, Any], *, session_token: str='',
                                      discover_capabilities: bool=True) -> dict[str, Any]:
        user_id = _clean(auth.get('user_id'), 120)
        async def read_game_status() -> dict[str, Any]:
            try:
                return await asyncio.wait_for(
                    self._mobile_game_status(session_token=session_token),
                    timeout=MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS)
            except Exception:
                return {'available': False, 'ready': False,
                        'blockers': ['暂时无法确认此手机用户的游戏授权'], 'games': []}

        async def read_together_status() -> dict[str, Any]:
            try:
                return (await asyncio.wait_for(
                    self._mobile_v2_together_status(session_token=session_token),
                    timeout=MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS
                )) or {}
            except Exception:
                return {'matched': True, 'available': False, 'ready': False,
                        'capabilities': {}, 'modes': [], 'reason': 'mobile_v2_unavailable'}

        # Pairing should establish the session first; optional room/game
        # discovery must not serialize or indefinitely delay that response.
        if discover_capabilities:
            game_status, status = await asyncio.gather(read_game_status(), read_together_status())
        else:
            game_status = {'available': False, 'ready': False,
                           'blockers': ['连接完成后同步游戏状态'], 'games': []}
            status = {'matched': True, 'available': False, 'ready': False,
                      'capabilities': {}, 'modes': [], 'reason': 'mobile_status_pending'}
        matched = status.get('matched') is True
        available = matched and bool(status.get('available'))
        actions = status.get('capabilities') if type(status.get('capabilities')) is dict else {}
        modes = status.get('modes') if type(status.get('modes')) is list else []
        room_ready = bool(available and status.get('ready') and actions.get('create'))
        room_blockers = [] if room_ready else [self._mobile_together_blocker(status)]
        together_capabilities = {'chat': {'available': room_ready},
                                 'work': {'available': room_ready and 'work' in modes},
                                 'novel': {'available': room_ready and 'novel' in modes},
                                 'invite': {'available': available and bool(actions.get('invite'))},
                                 'join': {'available': available and bool(actions.get('join'))}}
        together_status = {'available': available, 'enabled': bool(status.get('enabled', status.get('available'))),
                           'running': available and bool(status.get('running')),
                           'execution': 'v2_native', 'ready': room_ready,
                           'modes': [item for item in modes if isinstance(item, str)],
                           'reason': status.get('reason'), 'blockers': room_blockers, 'capabilities': together_capabilities}
        map_info = {
            'available': False,
            'installed': False,
            'running': False,
            'reason': 'map_not_installed',
        }
        endpoint_info = self._mobile_gateway_endpoint_suggestions()
        return {'ok': True, 'data': {'api_version': MOBILE_API_VERSION, 'paired': not bool(auth.get('pairing')), 'user_id': user_id, 'connections': self._mobile_connection_status(user_id), 'reality': self._mobile_reality_status(), 'location': self._mobile_location_snapshot(user_id), 'device': self._mobile_device_snapshot(user_id), 'activity': self._mobile_activity_snapshot(user_id), 'telemetry': self._mobile_telemetry_snapshot(user_id), 'screen': self._mobile_screen_status(user_id), 'together': together_status, 'games': game_status, 'map': map_info, 'suggested_urls': endpoint_info['suggested_urls'], 'default_url': endpoint_info['default_url'], 'gateway_port': endpoint_info['gateway_port'], 'gateway_bind_host': endpoint_info['gateway_bind_host'], 'capabilities': {'room': room_ready, 'call': room_ready and 'call' in modes, 'watch': room_ready and 'watch' in modes, 'novel': together_capabilities['novel']['available'], 'work': together_capabilities['work']['available'], 'invite': together_capabilities['invite']['available'], 'join': together_capabilities['join']['available'], 'location': True, 'telemetry': self._mobile_telemetry_enabled(), 'activity': self._mobile_activity_enabled(), 'screen_upload': self._mobile_screen_upload_enabled(), 'games': bool(game_status.get('ready')), 'map': False, 'presence': True, 'moment': True, 'life_signals': True, 'travel': True, 'refresh_token': True, 'qr_pairing': True, 'qr_redeem': True, 'events_ws': True}}}

    @staticmethod
    def _mobile_together_blocker(status: dict[str, Any]) -> str:
        messages = {
            'mobile_together_disabled': 'V2 内置一起的房间服务尚未启用',
            'mobile_together_not_authorized': '当前私聊目标尚未获得 V2 建房授权',
            'mobile_v2_together_start_failed': 'V2 内置一起的房间服务启动失败，请检查一起设置',
            'mobile_v2_provider_unavailable': 'V2 内置一起暂不可用，请检查本体运行状态',
        }
        if status.get('reason') in messages:
            return messages[status['reason']]
        if status.get('matched') is not True:
            return '请先将此手机用户绑定到 V2 的当前私聊目标'
        if not status.get('available'):
            return messages['mobile_together_disabled']
        if not status.get('capabilities', {}).get('create'):
            return messages['mobile_together_not_authorized']
        return 'V2 一起房间暂未就绪，请稍后重试'

    async def mobile_health(self) -> tuple[dict[str, Any], int]:
        """Return a deliberately small liveness response without credentials."""
        return ({'ok': True, 'data': {
            'service': 'reality_companion_mobile',
            'api_version': MOBILE_API_VERSION,
            'min_supported_api_version': MOBILE_MIN_SUPPORTED_API_VERSION,
            'pairing_required': True,
            'owner': 'astrbot_plugin_private_companion',
            'execution_path': 'v2_native',
            'gateway_version': PRODUCT_VERSION,
            'features': {
                'presence': True,
                'refresh_token': True,
                'qr_pairing': True,
                'qr_redeem': True,
                'map_proxy': False,
                'moment': True,
                'life_signals': True,
                'location_preview': True,
                'activity_v2': True,
                'events_ws': True,
                'soft_location_ttl': True,
                'travel_events': True,
                'travel_plan': True,
                'flight_quiet_shield': True,
            },
        }}, 200)

    async def mobile_snapshot(self) -> tuple[dict[str, Any], int]:
        if not self._mobile_authorize():
            return self._mobile_json_error('未授权的移动端请求', 401)
        try:
            result = await self.v2_host_api().companion_v2_mobile_reality_snapshot(self._mobile_token_from_request())
        except asyncio.TimeoutError:
            return self._mobile_json_error('V2 手机摘要读取超时', 504)
        except Exception as error:
            body, status = self._mobile_json_error('V2 手机摘要暂不可读取，请检查当前私聊身份和摘要读取授权', 409)
            body['code'] = _clean(getattr(error, 'code', 'mobile_reality_snapshot_unavailable'), 100)
            return body, status
        return {'ok': True, 'data': result}, 200

    async def mobile_pair(self) -> tuple[dict[str, Any], int]:
        if self._mobile_pair_rate_limited():
            return self._mobile_json_error_v2('配对尝试过于频繁，请稍后再试', 429, code='rate_limited')
        token = self._mobile_token_from_request()
        auth = await asyncio.to_thread(self._mobile_authorize, allow_pairing=True, token=token)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error_v2('配对令牌无效', 401, code='pairing_token_invalid')
        payload = await self._mobile_request_payload()
        auth = await asyncio.to_thread(self._mobile_authorize, allow_pairing=True, token=token)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error_v2('配对令牌无效', 401, code='pairing_token_invalid')
        requested_user = _clean(payload.get('user_id'), 120)
        configured_user = await asyncio.to_thread(self._mobile_allowed_user_id)
        if not configured_user:
            return self._mobile_json_error_v2('未配置可配对的主要用户 ID', 400, code='user_not_configured')
        if requested_user and requested_user != configured_user:
            return self._mobile_json_error_v2('请求绑定的用户与网关配置不一致', 403, code='user_mismatch')
        user_id = configured_user
        _host_context, host_err = self._mobile_verify_v2_pairing_user(user_id)
        if host_err is not None:
            return host_err
        creds = self._mobile_issue_device_credentials(
            user_id,
            device_name=_clean(payload.get('device_name'), 100) or '陪伴终端 Android',
            device_id=_clean_device_id(payload.get('device_id')),
        )
        self._mobile_pair_rate_limited(succeeded=True)
        # Return the session immediately; the Android client fetches the full
        # capability status on its next request after pairing succeeds.
        result = await self._mobile_status_response(
            creds['session'], session_token=creds['session_token'], discover_capabilities=False)
        persona_info = self._mobile_persona_read(user_id)
        result['data']['session_token'] = creds['session_token']
        result['data']['session_expires_at'] = creds['session_expires_at']
        result['data']['refresh_token'] = creds['refresh_token']
        result['data']['refresh_expires_at'] = creds['refresh_expires_at']
        result['data']['device_id'] = creds['device_id']
        result['data']['api_version'] = MOBILE_API_VERSION
        result['data']['role_name'] = _clean(persona_info.get('bot_name'), 24)
        logger.info('[RealityCompanion] Android 移动端已配对: user=%s device=%s', user_id, creds['device_name'])
        return (result, 200)

    async def mobile_status(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        return (await self._mobile_status_response(auth, session_token=self._mobile_token_from_request()), 200)

    async def _mobile_call_gateway_aware(self, callback: Any, *args: Any) -> Any:
        """Call a cross-plugin API through the gateway when its wrapper permits it."""
        try:
            result = callback(*args, via_mobile_gateway=True)
        except TypeError as exc:
            message = str(exc).lower()
            if 'via_mobile_gateway' not in message and 'unexpected keyword' not in message:
                raise
            result = callback(*args)
        if inspect.isawaitable(result):
            return await result
        return result

    async def _mobile_prepare_together_access(self, together: Any) -> dict[str, Any]:
        """Prepare a room through the unified gateway, even for wrapped APIs."""
        access_preparer = getattr(together, '_ensure_mobile_room_access', None)
        if not callable(access_preparer):
            if self._mobile_proxy_rooms_enabled():
                room_server = getattr(together, 'room_server', None)
                starter = getattr(room_server, 'start', None)
                if callable(starter) and (not bool(getattr(room_server, 'running', False))):
                    await starter()
                local_url = str(getattr(room_server, 'local_base_url', '') or '')
                if local_url:
                    return {'url': local_url, 'tunnel_started': False, 'tunnel_ready': True, 'fixed_public_url': False, 'mobile_gateway': True}
            raise RuntimeError('一起房间插件版本过旧，缺少手机安全访问能力')
        try:
            result = await self._mobile_call_gateway_aware(access_preparer)
        except (RuntimeError, OSError) as exc:
            if not self._mobile_proxy_rooms_enabled():
                raise
            reason = _clean(exc, 240).lower()
            if not any((token in reason for token in ('cloudflared', 'cloudflare', 'cft', '公网访问', '公网地址'))):
                raise
            room_server = getattr(together, 'room_server', None)
            starter = getattr(room_server, 'start', None)
            if callable(starter) and (not bool(getattr(room_server, 'running', False))):
                await starter()
            local_url = str(getattr(room_server, 'local_base_url', '') or '')
            if not local_url:
                raise
            return {'url': local_url, 'tunnel_started': False, 'tunnel_ready': True, 'fixed_public_url': False, 'mobile_gateway': True}
        return result if isinstance(result, dict) else {}

    async def _mobile_v2_together_status(self, *, session_token: str='') -> dict[str, Any] | None:
        if not session_token:
            return {'matched': False, 'available': False, 'ready': False, 'capabilities': {}, 'modes': []}
        try:
            callback = self.v2_host_api().companion_v2_mobile_together_status
            result = await self._mobile_call_gateway_aware(callback, session_token)
        except Exception:
            return {'matched': True, 'available': False, 'ready': False, 'capabilities': {}, 'modes': [], 'reason': 'mobile_v2_unavailable'}
        if type(result) is not dict or type(result.get('matched')) is not bool:
            return {'matched': True, 'available': False, 'ready': False, 'capabilities': {}, 'modes': [], 'reason': 'mobile_v2_unavailable'}
        return result

    def _mobile_together_exception_response(
        self,
        *,
        capability: str,
        label: str,
        default_code: str,
        default_message: str,
        unknown_message: str,
        exc: Exception,
        request_id: Any,
        conflict_message: str = '这次请求的房间参数已变化，请使用原来的参数重试',
        request_id_message: str = '房间请求编号格式不正确，请更新手机客户端后重试',
    ) -> tuple[dict[str, Any], int]:
        code = _clean(getattr(exc, 'code', ''), 100)
        resolved_request_id = getattr(exc, 'request_id', request_id)
        message = {
            'mobile_together_result_unknown': unknown_message,
            'mobile_v2_context_changed': '私聊人格或会话已变化，请回到原会话确认房间状态',
            'mobile_together_request_conflict': conflict_message,
            'mobile_request_id_required': request_id_message,
        }.get(code, default_message)
        logger.warning('[CompanionV2] %s失败 code=%s error_type=%s',
                       label, code or default_code, type(exc).__name__)
        body, status_code = self._mobile_json_error(message, 409)
        body['code'] = code or default_code
        if resolved_request_id:
            body['data'] = {'request_id': resolved_request_id, 'execution_path': 'v2_native',
                            'capability': capability}
        if code == 'mobile_together_result_unknown' or not code:
            body['uncertain'] = True
        return body, status_code

    def _mobile_together_failed_response(
        self,
        *,
        capability: str,
        label: str,
        default_code: str,
        failed_message: str,
        unknown_message: str,
        result: dict[str, Any],
        request_id: Any,
    ) -> tuple[dict[str, Any], int]:
        uncertain = result.get('state') == 'unknown'
        native_code = _clean(result.get('code'), 100)
        body, status_code = self._mobile_json_error(unknown_message if uncertain else failed_message, 409)
        body['code'] = ('mobile_together_result_unknown' if uncertain
                        else native_code or default_code)
        body['data'] = {
            'request_id': request_id,
            'execution_path': 'v2_native',
            'capability': capability,
            **{key: result[key] for key in ('state', 'operation_id', 'receipt_ref', 'effect') if key in result},
        }
        if native_code:
            body['data']['error_code'] = native_code
        logger.warning('[CompanionV2] %s未完成 code=%s operation=%s state=%s',
                       label, native_code or body['code'], result.get('operation_id'), result.get('state'))
        body['uncertain'] = uncertain
        return body, status_code

    async def mobile_create_room(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        mode = _clean(payload.get('mode'), 16).lower()
        if mode not in {'call', 'watch', 'work', 'novel'}:
            mode = 'call'
        user_id = _clean(auth.get('user_id'), 120)
        together = self.native_extension('together')
        session_token = self._mobile_token_from_request()
        v2_status = await self._mobile_v2_together_status(session_token=session_token)
        if isinstance(v2_status, dict) and v2_status.get('matched') is True:
            capabilities = v2_status.get('capabilities') if isinstance(v2_status.get('capabilities'), dict) else {}
            modes = v2_status.get('modes') if isinstance(v2_status.get('modes'), list) else []
            if not v2_status.get('available') or not capabilities.get('create') or v2_status.get('ready') is False:
                body, code = self._mobile_json_error(self._mobile_together_blocker(v2_status), 409)
                body['code'] = v2_status.get('reason') or 'mobile_v2_together_not_ready'
                return body, code
            if mode not in modes:
                return self._mobile_json_error('当前 V2 一起拓展不支持所选房间模式', 409)
            if together is None:
                return self._mobile_json_error('V2 一起房间服务不可用', 503)
            if mode == 'work' and (not bool(together.work_collaboration_available())):
                return self._mobile_json_error('工作协同需要先启用屏幕伙伴', 409)
            request_id = payload.get('request_id')
            creator = getattr(self.v2_host_api(), 'companion_v2_mobile_together_create', None)
            if not callable(creator):
                return self._mobile_json_error('V2 一起房间入口不可用', 503)
            async with self._mobile_room_start_lock:
                try:
                    access = await self._mobile_prepare_together_access(together)
                    native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native'}
                    access_base = self._mobile_external_origin() if self._mobile_proxy_rooms_enabled() else str(access.get('url') or '')
                    native_local_allowed = native_client and self._mobile_proxy_rooms_enabled()
                    if mode == 'call' and (not native_local_allowed) and (not access_base or urlsplit(access_base).scheme.lower() != 'https'):
                        return self._mobile_json_error('视频通话需要 HTTPS 安全地址，才能由手机浏览器安全申请摄像头和麦克风', 409)
                    result = await self._mobile_call_gateway_aware(creator, session_token, request_id, mode)
                except Exception as exc:
                    return self._mobile_together_exception_response(
                        capability='together.room.create',
                        label='手机建房',
                        default_code='mobile_together_create_failed',
                        default_message='V2 建房请求未完成',
                        unknown_message='建房结果还在确认中，再点一次会继续检查这次请求',
                        conflict_message='这次请求的房间参数已变化，请使用原来的房间模式重试',
                        request_id_message='建房请求编号格式不正确，请更新手机客户端后重试',
                        exc=exc,
                        request_id=request_id,
                    )
            if type(result) is not dict or result.get('matched') is not True:
                return self._mobile_json_error('V2 建房目标已变化，请重新检查陪伴授权', 409)
            request_id = result.get('request_id', request_id)
            if result.get('state') != 'succeeded':
                return self._mobile_together_failed_response(
                    capability='together.room.create',
                    label='手机建房',
                    default_code='mobile_together_create_failed',
                    failed_message='V2 房间服务未能完成建房',
                    unknown_message='建房结果还在确认中，再点一次会继续检查这次请求',
                    result=result,
                    request_id=request_id,
                )
            room = result.get('result', {}).get('room', {})
            room_url = self._mobile_room_url_via_gateway(str(room.get('url') or ''))
            native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native'}
            if mode == 'call' and urlsplit(room_url).scheme.lower() != 'https' and (not (native_client and self._mobile_proxy_rooms_enabled())):
                return self._mobile_json_error('视频通话需要 HTTPS 安全地址，才能由手机浏览器安全申请摄像头和麦克风', 409)
            return ({'ok': True, 'data': {'url': room_url, 'mode': mode, 'expires_at': room.get('expires_at'),
                'request_id': request_id, 'execution_path': 'v2_native', 'capability': 'together.room.create',
                **{key: result.get(key) for key in ('state', 'effect', 'operation_id', 'receipt_ref')}}}, 200)
        return self._mobile_json_error('请先在 V2 配置中绑定此手机用户的私聊目标', 409)

    async def mobile_invite_room(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        session_token = self._mobile_token_from_request()
        status = await self._mobile_v2_together_status(session_token=session_token)
        capabilities = status.get('capabilities') if isinstance(status, dict) else {}
        if not isinstance(status, dict) or status.get('matched') is not True:
            return self._mobile_json_error('邀请功能需要已绑定 V2 私聊目标', 409)
        if not status.get('available') or not isinstance(capabilities, dict) or (not capabilities.get('invite')):
            return self._mobile_json_error('此 V2 目标尚未获得一起房间邀请授权', 403)
        together = self.native_extension('together')
        callback = getattr(self.v2_host_api(), 'companion_v2_mobile_together_invite', None)
        if together is None or not callable(callback):
            return self._mobile_json_error('V2 一起房间服务不可用', 503)
        request_id = payload.get('request_id')
        expires = payload.get('expires_in_seconds')
        if expires is not None and (type(expires) is not int or not 60 <= expires <= 3600):
            return self._mobile_json_error('邀请有效期必须在 60 到 3600 秒之间', 400)
        async with self._mobile_room_start_lock:
            try:
                await self._mobile_prepare_together_access(together)
                result = await self._mobile_call_gateway_aware(callback, session_token, request_id, expires)
            except Exception as exc:
                return self._mobile_together_exception_response(
                    capability='together.room.invite',
                    label='手机房间邀请',
                    default_code='mobile_together_invite_failed',
                    default_message='V2 邀请请求未完成',
                    unknown_message='邀请结果暂不可确认，请使用原 request_id 查询或重试',
                    exc=exc,
                    request_id=request_id,
                )
        if type(result) is not dict or result.get('matched') is not True:
            return self._mobile_json_error('V2 邀请目标已变化，请重新检查陪伴授权', 409)
        request_id = result.get('request_id', request_id)
        if result.get('state') != 'succeeded':
            return self._mobile_together_failed_response(
                capability='together.room.invite',
                label='手机房间邀请',
                default_code='mobile_together_invite_failed',
                failed_message='V2 服务未能发出邀请',
                unknown_message='邀请结果暂不可确认，请勿更换 request_id 重复提交',
                result=result,
                request_id=request_id,
            )
        invitation = result.get('result', {}).get('invitation', {})
        return ({'ok': True, 'data': {**invitation, 'request_id': request_id}}, 200)

    async def mobile_join_room(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        session_token = self._mobile_token_from_request()
        status = await self._mobile_v2_together_status(session_token=session_token)
        capabilities = status.get('capabilities') if isinstance(status, dict) else {}
        if not isinstance(status, dict) or status.get('matched') is not True:
            return self._mobile_json_error('加入功能需要已绑定 V2 私聊目标', 409)
        if not status.get('available') or not isinstance(capabilities, dict) or (not capabilities.get('join')):
            return self._mobile_json_error('此 V2 目标尚未获得一起房间加入授权', 403)
        invitation_id = _clean(payload.get('invitation_id'), 160)
        if not invitation_id:
            return self._mobile_json_error('必须提供 invitation_id', 400)
        together = self.native_extension('together')
        callback = getattr(self.v2_host_api(), 'companion_v2_mobile_together_join', None)
        if together is None or not callable(callback):
            return self._mobile_json_error('V2 一起房间服务不可用', 503)
        request_id = payload.get('request_id')
        native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native'}
        async with self._mobile_room_start_lock:
            try:
                access = await self._mobile_prepare_together_access(together)
                access_base = self._mobile_external_origin() if self._mobile_proxy_rooms_enabled() else str(access.get('url') or '')
                native_local_allowed = native_client and self._mobile_proxy_rooms_enabled()
                if not native_local_allowed and (not access_base or urlsplit(access_base).scheme.lower() != 'https'):
                    return self._mobile_json_error('加入通话需要 HTTPS 安全地址', 409)
                result = await self._mobile_call_gateway_aware(callback, session_token, request_id, invitation_id)
            except Exception as exc:
                return self._mobile_together_exception_response(
                    capability='together.room.join',
                    label='手机房间加入',
                    default_code='mobile_together_join_failed',
                    default_message='V2 加入请求未完成',
                    unknown_message='加入结果暂不可确认，请使用原 request_id 查询或重试',
                    exc=exc,
                    request_id=request_id,
                )
        if type(result) is not dict or result.get('matched') is not True:
            return self._mobile_json_error('V2 加入目标已变化，请重新检查陪伴授权', 409)
        request_id = result.get('request_id', request_id)
        if result.get('state') != 'succeeded':
            return self._mobile_together_failed_response(
                capability='together.room.join',
                label='手机房间加入',
                default_code='mobile_together_join_failed',
                failed_message='V2 服务未能加入此邀请',
                unknown_message='加入结果暂不可确认，请勿更换 request_id 重复提交',
                result=result,
                request_id=request_id,
            )
        joined = result.get('result', {}).get('join', {})
        joined = dict(joined)
        joined['join_url'] = self._mobile_room_url_via_gateway(str(joined.get('join_url') or ''))
        return ({'ok': True, 'data': {**joined, 'request_id': request_id}}, 200)

    async def mobile_create_game_room(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        game = self.native_extension('game')
        if game is None:
            return self._mobile_json_error('V2 游戏模块未启用', 503)
        payload = await self._mobile_request_payload()
        try:
            response = await self.v2_host_api().companion_v2_mobile_game_create(
                self._mobile_token_from_request(), payload.get('request_id'), _clean(payload.get('game_type'), 40),
                via_mobile_gateway=True)
            if response.get('state') != 'succeeded':
                body, status_code = self._mobile_json_error('游戏结果暂不可确认，请保留原 request_id', 409)
                body['uncertain'] = response.get('state') == 'unknown'
                return body, status_code
            result = response['result']
        except (ValueError, PermissionError) as exc:
            return self._mobile_json_error(str(exc), 409)
        except (RuntimeError, OSError) as exc:
            return self._mobile_json_error(str(exc), 503)
        except Exception as exc:
            logger.exception('[RealityCompanion] 手机游戏房间创建失败: %s', _clean(exc, 180))
            return self._mobile_json_error('手机游戏房间创建失败', 500)
        if not isinstance(result, dict) or not result.get('url'):
            return self._mobile_json_error('游戏伴侣没有返回可用房间链接', 503)
        result = dict(result)
        result['url'] = self._mobile_room_url_via_gateway(str(result.get('url') or ''))
        return ({'ok': True, 'data': result}, 200)

    async def mobile_prepare_rooms(self) -> tuple[dict[str, Any], int]:
        """Warm mobile HTTPS room access without issuing a room ticket."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        together = self.native_extension('together')
        if together is None:
            return self._mobile_json_error('V2 共处模块未启用', 503)
        try:
            status = self.v2_host_api().companion_v2_mobile_together_status(self._mobile_token_from_request())
        except Exception:
            return self._mobile_json_error('V2 私聊目标或共处授权不可用', 409)
        if status.get('matched') is not True or not status.get('ready'):
            return self._mobile_json_error('请先配置 V2 私聊目标并授权创建共处房间', 409)
        async with self._mobile_room_start_lock:
            try:
                access = await self._mobile_prepare_together_access(together)
            except Exception as exc:
                return self._mobile_json_error(f'共同房间预热失败：{_clean(exc, 180)}', 503)
        return ({'ok': True, 'data': {'ready': bool(access.get('tunnel_ready', False)) if isinstance(access, dict) else True}}, 200)

    def _mobile_rewrite_room_url(self, room_url: str) -> str:
        """Replace loopback room hosts with the host used by the mobile request."""
        try:
            parsed = urlsplit(str(room_url or ''))
            if parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}:
                return room_url
            host_only = self._mobile_normalize_host(self._mobile_request_host())
            if not host_only:
                return room_url
            netloc = f'[{host_only}]' if ':' in host_only else host_only
            if parsed.port is not None:
                netloc = f'{netloc}:{parsed.port}'
            return urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
        except Exception:
            return room_url

    def _mobile_proxy_rooms_enabled(self) -> bool:
        return bool(self._cfg_bool('mobile.proxy_rooms', True))

    def _mobile_room_upstream(self, service: str) -> str:
        if service not in {'together', 'game'}:
            return ''
        plugin = self.native_extension(service)
        base = ''
        if plugin is not None:
            room_server = getattr(plugin, 'room_server', None)
            base = str(getattr(room_server, 'local_base_url', '') or '')
            if not base:
                getter = getattr(plugin, '_room_base_url', None)
                base = str(getter() or '') if callable(getter) else ''
        base = base.strip().rstrip('/')
        try:
            parsed = urlsplit(base)
            if parsed.hostname in {'0.0.0.0', ''}:
                netloc = '127.0.0.1' if parsed.port is None else f'127.0.0.1:{parsed.port}'
                base = urlunsplit((parsed.scheme or 'http', netloc, parsed.path, '', ''))
        except Exception:
            pass
        if base:
            self._mobile_room_upstream_cache[service] = base
        return base

    @staticmethod
    def _mobile_room_upstream_origin(upstream: str) -> str:
        """Return the origin that the local room service sees behind the proxy."""
        try:
            parsed = urlsplit(str(upstream or ''))
            if parsed.scheme and parsed.netloc:
                return f'{parsed.scheme.lower()}://{parsed.netloc.lower()}'
        except Exception:
            pass
        return ''

    def _mobile_room_proxy_headers(self, aio_request: Any, upstream: str) -> dict[str, str]:
        """Forward browser headers while satisfying the upstream origin check."""
        forward_headers: dict[str, str] = {}
        for key in ('Range', 'Content-Type', 'Accept', 'Authorization', 'Referer', 'User-Agent', 'X-Together-Room', 'X-Together-Resume'):
            value = aio_request.headers.get(key)
            if value:
                forward_headers[key] = value
        upstream_origin = self._mobile_room_upstream_origin(upstream)
        if upstream_origin:
            forward_headers['Origin'] = upstream_origin
        return forward_headers

    def _mobile_room_url_via_gateway(self, room_url: str) -> str:
        """把房间链接改写为移动网关自身地址，路径与查询原样保留。"""
        fallback = self._mobile_rewrite_room_url(room_url)
        if not self._mobile_proxy_rooms_enabled():
            return fallback
        try:
            parsed = urlsplit(str(room_url or ''))
            if not parsed.path:
                return fallback
            external_origin = self._mobile_external_origin()
            if not external_origin:
                return fallback
            base = urlsplit(external_origin)
            path = f"{base.path.rstrip('/')}{parsed.path}"
            query = f'?{parsed.query}' if parsed.query else ''
            return f'{base.scheme}://{base.netloc}{path}{query}'
        except Exception:
            return fallback

    @staticmethod
    def _validate_mobile_proxy_path(aio_request: Any, service: str) -> tuple[str | None, str | None, int]:
        """Validate un-decoded request target against traversal and per-service allowlist."""
        raw_target = getattr(aio_request, 'raw_path', None)
        if not isinstance(raw_target, str) or not raw_target.startswith('/') or raw_target.startswith('//'):
            return None, None, 400
        if any(bad in raw_target for bad in ('\x00', '\r', '\n', '#')):
            return None, None, 400
        raw_path_only, _, raw_query = raw_target.partition('?')
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path_only):
            return None, None, 400
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_query):
            return None, None, 400
        lowered_raw = raw_path_only.lower()
        if any(token in lowered_raw for token in ('..', '%2e', '%2f', '\\', '%5c', '%00', '%23', '//')):
            return None, None, 400
        decoded_path = unquote(raw_path_only)
        if not decoded_path.startswith('/') or decoded_path.startswith('//'):
            return None, None, 400
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in decoded_path):
            return None, None, 400
        if any(bad in decoded_path for bad in ('..', '\\', '\x00', '#', '//')):
            return None, None, 400
        lowered_decoded = decoded_path.lower()
        if any(token in lowered_decoded for token in ('%2e', '%2f', '%5c', '%00', '%23')):
            return None, None, 400
        if any(segment in ('.', '..') for segment in decoded_path.split('/')):
            return None, None, 400
        normalized = posixpath.normpath(decoded_path)
        if not normalized.startswith('/') or normalized.startswith('//'):
            return None, None, 400
        normalized_with_slash = f'{normalized}/' if decoded_path.endswith('/') and normalized != '/' else normalized
        exact_allowed = MOBILE_PROXY_ALLOWED_EXACT.get(service, ())
        prefix_allowed = MOBILE_PROXY_ALLOWED_PREFIXES.get(service, ())
        if normalized not in exact_allowed and not any(
            normalized_with_slash.startswith(prefix) and len(normalized_with_slash) > len(prefix)
            for prefix in prefix_allowed
        ):
            return None, None, 403
        return raw_path_only, raw_query, 0

    async def _mobile_room_proxy(self, aio_request: Any, service: str) -> Any:
        if web is None or aiohttp is None:
            return web.Response(status=503, text='aiohttp unavailable', content_type='text/plain')
        raw_path_only, raw_query, reject_status = self._validate_mobile_proxy_path(aio_request, service)
        if reject_status:
            logger.warning(
                '[RealityCompanion] 拒绝非法房间代理路径: service=%s raw_path=%s status=%s',
                service,
                _clean(getattr(aio_request, 'raw_path', ''), 120),
                reject_status,
            )
            return web.Response(status=reject_status, text='非法代理路径', content_type='text/plain')
        upstream = self._mobile_room_upstream(service)
        if not upstream:
            return web.Response(status=503, text=f'{service} 房间服务不可用', content_type='text/plain')
        target = f'{upstream}{raw_path_only}'
        if raw_query:
            target = f'{target}?{raw_query}'
        parsed_upstream = urlsplit(upstream)
        parsed_target = urlsplit(target)
        if parsed_target.scheme != parsed_upstream.scheme or parsed_target.netloc != parsed_upstream.netloc:
            return web.Response(status=400, text='非法代理路径', content_type='text/plain')
        forward_headers = self._mobile_room_proxy_headers(aio_request, upstream)
        body = await aio_request.read() if aio_request.can_read_body else None
        shared_session = self._mobile_proxy_session
        if shared_session is not None and not getattr(shared_session, 'closed', False):
            session = shared_session
            close_session = False
        else:
            session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=10.0))
            close_session = True
        stream = None
        prepared = False
        try:
            async with session.request(
                aio_request.method,
                target,
                headers=forward_headers,
                data=body,
                allow_redirects=False,
            ) as response:
                if response.status >= 400:
                    error_body = await response.read()
                    return web.Response(status=response.status, body=error_body[:MOBILE_MAX_BODY_BYTES], content_type=response.content_type or 'text/plain')
                stream = web.StreamResponse(status=response.status, reason=response.reason)
                for header in ('Content-Type', 'Content-Range', 'Accept-Ranges', 'Cache-Control', 'Content-Disposition'):
                    value = response.headers.get(header)
                    if value:
                        stream.headers[header] = value
                await stream.prepare(aio_request)
                prepared = True
                async for chunk in response.content.iter_chunked(64 * 1024):
                    await stream.write(chunk)
                await stream.write_eof()
                return stream
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                '[RealityCompanion] 房间代理转发失败: service=%s path=%s prepared=%s error=%s',
                service,
                _clean(raw_path_only, 120),
                prepared,
                _clean(exc, 160),
            )
            if prepared and stream is not None:
                try:
                    await stream.write_eof()
                except Exception:
                    pass
                return stream
            return web.Response(status=502, text='房间代理转发失败', content_type='text/plain')
        finally:
            if close_session:
                await session.close()

    async def _mobile_room_assets_proxy(self, aio_request: Any) -> Any:
        referer = str(aio_request.headers.get('Referer') or '')
        if '/room/' in referer or '/native/' in referer:
            return await self._mobile_room_proxy(aio_request, 'game')
        if '/join/' in referer:
            return await self._mobile_room_proxy(aio_request, 'together')
        first = await self._mobile_room_proxy(aio_request, 'together')
        if first.status < 400 or first.status in (400, 403):
            return first
        second = await self._mobile_room_proxy(aio_request, 'game')
        return second if second.status < 400 else first

    async def _mobile_room_ws_proxy(self, aio_request: Any) -> Any:
        if web is None or aiohttp is None:
            return web.Response(status=503, text='aiohttp unavailable', content_type='text/plain')
        upstream = self._mobile_room_upstream('together')
        if not upstream:
            return web.Response(status=503, text='together 房间服务不可用', content_type='text/plain')
        server_ws = web.WebSocketResponse(heartbeat=20.0, autoping=True, max_msg_size=MOBILE_PROXY_MAX_WS_BYTES)
        await server_ws.prepare(aio_request)
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=10.0))
        upstream_ws = None
        try:
            headers = {'Origin': upstream}
            for key, value in aio_request.headers.items():
                if key.lower().startswith('x-together'):
                    headers[key] = value
            target = f'{upstream}/ws'
            if aio_request.query_string:
                target = f'{target}?{aio_request.query_string}'
            upstream_ws = await session.ws_connect(target, headers=headers, heartbeat=20.0, max_msg_size=MOBILE_PROXY_MAX_WS_BYTES)

            async def pump(source: Any, sink: Any) -> None:
                async for message in source:
                    if message.type == aiohttp.WSMsgType.TEXT:
                        await sink.send_str(message.data)
                    elif message.type == aiohttp.WSMsgType.BINARY:
                        await sink.send_bytes(message.data)
                    else:
                        break
            tasks = [asyncio.create_task(pump(server_ws, upstream_ws)), asyncio.create_task(pump(upstream_ws, server_ws))]
            try:
                _done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning('[RealityCompanion] 房间 WS 代理失败: %s', _clean(exc, 160))
        finally:
            for closer in (upstream_ws, session):
                try:
                    if closer is not None:
                        await closer.close()
                except Exception:
                    pass
            try:
                await server_ws.close()
            except Exception:
                pass
        return server_ws

    @staticmethod
    def _normalize_mobile_coord_system(raw_coord_system: Any, *, provider: Any = '') -> str:
        """Resolve optional coord_system ('wgs84' | 'gcj02' | 'auto') cleanly."""
        value = _clean(raw_coord_system, 16).lower()
        if value in {'wgs84', 'gps'}:
            return 'wgs84'
        if value in {'gcj02', 'gcj-02', 'autonavi', 'amap'}:
            return 'gcj02'
        prov = _clean(provider, 32).lower()
        if prov in {'amap', 'autonavi', 'gcj02'}:
            return 'gcj02'
        return 'wgs84'

    async def mobile_location(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        latitude = _number(payload.get('latitude'), 999.0)
        longitude = _number(payload.get('longitude'), 999.0)
        if not (math.isfinite(latitude) and math.isfinite(longitude) and (-90.0 <= latitude <= 90.0) and (-180.0 <= longitude <= 180.0)):
            return self._mobile_json_error('经纬度不在有效范围内', 400)
        captured_at = _number(payload.get('captured_at'), time.time())
        if captured_at > 10000000000:
            captured_at /= 1000.0
        now = time.time()
        if not math.isfinite(captured_at) or abs(now - captured_at) > 10 * 60:
            return self._mobile_json_error('定位时间过旧，请重新获取位置', 400)
        user_id = _clean(auth.get('user_id'), 120)
        accuracy = _number(payload.get('accuracy_m'), 0.0)
        altitude = _number(payload.get('altitude_m')) if payload.get('altitude_m') is not None else None
        speed = _number(payload.get('speed_mps'), 0.0)
        bearing = _number(payload.get('bearing')) if payload.get('bearing') is not None else None
        raw_provider = _clean(payload.get('location_provider') or payload.get('provider'), 32).lower()
        raw_coord_sys = _clean(payload.get('coord_system'), 16).lower()
        incoming_coord_system = self._normalize_mobile_coord_system(raw_coord_sys, provider=raw_provider)
        latitude, longitude = normalize_to_wgs84(latitude, longitude, incoming_coord_system)
        coord_system = 'wgs84'
        raw_motion = _clean(payload.get('motion_state'), 24).lower()
        motion_state = raw_motion if raw_motion in {'stationary', 'walking', 'running', 'cycling', 'driving', 'unknown'} else ''
        raw_geofence = _clean(payload.get('geofence_event'), 16).lower()
        geofence_event = raw_geofence if raw_geofence in {'enter', 'exit', 'dwell'} else ''
        raw_place = payload.get('place') if isinstance(payload.get('place'), dict) else {}
        place = {'matched': bool(raw_place.get('matched')), 'name': _clean(raw_place.get('name'), 40), 'kind': _clean(raw_place.get('kind'), 24), 'distance_m': max(0.0, min(100000.0, _number(raw_place.get('distance_m')))), 'radius_m': max(20.0, min(5000.0, _number(raw_place.get('radius_m'), 150.0))), 'confidence': _clean(raw_place.get('confidence'), 32), 'aliases': [_clean(alias_item, 40) for alias_item in list(raw_place.get('aliases') or [])[:8] if _clean(alias_item, 40)], 'parent_name': _clean(raw_place.get('parent_name'), 40)}
        raw_travel_phase = _clean(payload.get('travel_phase'), 24).lower()
        travel_phase = raw_travel_phase if raw_travel_phase in MOBILE_TRAVEL_PHASES else ''
        raw_travel_mode = _clean(payload.get('travel_mode'), 24).lower()
        travel_mode = raw_travel_mode if raw_travel_mode in MOBILE_TRAVEL_MODES else ''
        raw_baro = _number(payload.get('baro_hpa'), float('nan')) if payload.get('baro_hpa') is not None else float('nan')
        baro_hpa = round(raw_baro, 2) if math.isfinite(raw_baro) and 300.0 <= raw_baro <= 1100.0 else None
        airplane_mode = bool(payload.get('airplane_mode')) if payload.get('airplane_mode') is not None else None
        raw_reaction_mode = _clean(payload.get('reaction_mode'), 24).lower()
        reaction_mode = raw_reaction_mode if raw_reaction_mode in MOBILE_TRAVEL_REACTION_MODES else ''
        item: dict[str, Any] = {'latitude': round(latitude, 6), 'longitude': round(longitude, 6), 'coord_system': coord_system, 'provider': raw_provider, 'motion_state': motion_state, 'geofence_event': geofence_event, 'accuracy_m': max(0.0, min(100000.0, accuracy)) if math.isfinite(accuracy) else 0.0, 'altitude_m': altitude if altitude is not None and math.isfinite(altitude) else None, 'speed_mps': max(0.0, min(1000.0, speed)) if math.isfinite(speed) else 0.0, 'bearing': bearing % 360.0 if bearing is not None and math.isfinite(bearing) else None, 'label': _clean(payload.get('label'), 40), 'place': place, 'captured_at': captured_at, 'received_at': now}
        if travel_phase:
            item['travel_phase'] = travel_phase
        if travel_mode:
            item['travel_mode'] = travel_mode
        if baro_hpa is not None:
            item['baro_hpa'] = baro_hpa
        if airplane_mode is not None:
            item['airplane_mode'] = airplane_mode
        synthesized_travel_event: dict[str, Any] | None = None
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            previous = self._mobile_locations.get(user_id)
            stale_retention = self._mobile_location_stale_retention()
            arrived_at, stay_anchor = update_stay_anchor(
                previous,
                latitude=item['latitude'],
                longitude=item['longitude'],
                accuracy_m=item['accuracy_m'],
                captured_at=captured_at,
                now=now,
                stale_retention_seconds=stale_retention,
                place=place,
                geofence_event=geofence_event,
                motion_state=motion_state,
            )
            if motion_state == 'stationary':
                prev_stat_since = None
                if isinstance(previous, dict) and geofence_event != 'exit':
                    prev_received = _number(previous.get('received_at') or previous.get('captured_at'))
                    if prev_received and now - prev_received <= stale_retention:
                        if _clean(previous.get('motion_state'), 24).lower() == 'stationary':
                            prev_stat_since = _number(previous.get('stationary_since') or previous.get('captured_at'))
                item['stationary_since'] = prev_stat_since or captured_at
            seq = self._mobile_location_seq.get(user_id, 0) + 1
            self._mobile_location_seq[user_id] = seq
            item['_seq'] = seq
            item['arrived_at'] = arrived_at
            item['stay_anchor'] = stay_anchor
            if self._mobile_amap_enabled():
                cached_amap = self._mobile_amap_cached(self._mobile_amap_grid_key(item['latitude'], item['longitude']), now=now)
                if cached_amap is not None:
                    item['amap'] = cached_amap
            item['_source_session_ref'] = _clean(auth.get('snapshot_session_ref'), 120)
            self._mobile_location_revoked.pop(user_id, None)
            self._mobile_location_expired.pop(user_id, None)
            self._mobile_snapshot_owner.stamp(user_id, 'location', item, session=auth)
            self._mobile_locations[user_id] = item
            tstate = self._mobile_ensure_travel_state_locked(user_id, now)
            self._mobile_expire_flight_shield_locked(tstate, now)
            prev_trail = list(tstate.get('user_trail') or [])
            cur_acc_opt = item['accuracy_m'] if item['accuracy_m'] > 0.0 else None
            merged_trail = merge_user_trail(
                prev_trail,
                [[item['latitude'], item['longitude'], round(captured_at, 1)]],
                max_points=MOBILE_TRAVEL_MAX_USER_TRAIL_POINTS,
                motion_state=motion_state,
                accuracy_m=cur_acc_opt,
                prev_accuracy_m=tstate.get('_last_trail_acc_m'),
                travel_mode=travel_mode or str(tstate.get('mode') or ''),
                flight_continuity=bool(tstate.get('in_flight')),
            )
            if len(merged_trail) > len(prev_trail) or (merged_trail and prev_trail and merged_trail[-1] != prev_trail[-1]):
                tstate['_last_trail_acc_m'] = cur_acc_opt
            tstate['user_trail'] = merged_trail
            if reaction_mode:
                tstate['reaction_mode'] = reaction_mode
            if travel_phase:
                if travel_phase == 'in_flight':
                    tstate['in_flight'] = True
                    tstate['current_phase'] = 'in_flight'
                    tstate['flight_shield_since'] = tstate.get('flight_shield_since') or now
                    tstate['flight_shield_until'] = now + MOBILE_FLIGHT_SHIELD_MAX_SECONDS
                elif not tstate.get('in_flight') or travel_phase in {'arrived', 'idle'}:
                    tstate['current_phase'] = travel_phase
                    if travel_phase == 'idle' and not tstate.get('in_flight'):
                        tstate['mode'] = 'unknown'
            if travel_mode and not tstate.get('in_flight'):
                if travel_phase != 'idle' or travel_mode == 'unknown':
                    tstate['mode'] = travel_mode
            self._mobile_decay_stale_travel_locked(tstate, item, now)
            if is_airport_place(place, label=item.get('label', ''), amap=item.get('amap')) and tstate.get('flight_origin') is None:
                airport_place = place_from_location_item(item)
                tstate['flight_origin'] = {
                    'lat': item['latitude'],
                    'lng': item['longitude'],
                    'name': airport_place.get('name', ''),
                    'city': airport_place.get('city', ''),
                }
            plan = self._mobile_trip_plans.get(user_id)
            landed_candidate = detect_server_landed_flight(
                previous, item, tstate, plan, user_id=user_id, now=now,
            )
            if landed_candidate is not None:
                applied, deduped = self._mobile_apply_travel_event_locked(user_id, landed_candidate, now=now)
                if not deduped:
                    synthesized_travel_event = applied
            elif airplane_mode is True:
                offline_candidate = detect_server_flight_offline(
                    tstate, item, plan, user_id=user_id, now=now, airplane_mode=True,
                )
                if offline_candidate is not None:
                    applied, deduped = self._mobile_apply_travel_event_locked(user_id, offline_candidate, now=now)
                    if not deduped:
                        synthesized_travel_event = applied
            tstate['updated_at'] = now
        self._mobile_save_persisted_state()
        if synthesized_travel_event is not None:
            if self._mobile_amap_enabled() and not item.get('amap'):
                self._schedule_mobile_amap_enrichment(user_id, item)
            self._schedule_v2_travel_event(user_id, synthesized_travel_event)
        else:
            self._schedule_v2_location_notification(user_id)
        return ({'ok': True, 'data': self._mobile_location_snapshot(user_id)}, 200)

    def _mobile_persona_read(self, user_id: str) -> dict[str, Any]:
        """Use this phone's alias and its current V2 persona identity."""
        user = self._user(user_id, create=False) or {}
        alias = _clean(user.get('mobile_bot_name'), 12)
        if alias:
            return {'bot_name': alias, 'source': 'v2_mobile_alias'}
        try:
            resolved = self.v2_host_api().mobile_target_context(user_id)
            if resolved is None:
                return {'bot_name': '', 'source': 'unavailable'}
            session, application, context = resolved
            from companion_v2.role_profile.context import ConversationRoleProfileContext
            profile = ConversationRoleProfileContext(application.runtime).capture(context, self.controller.now())
            name = profile['fields'].get('name') if profile else ''
            if not name:
                personas = getattr(getattr(session, 'bridge', None), 'personas', ())
                personas = personas.values() if isinstance(personas, dict) else personas
                persona = next((item for item in personas if item.role == context.role_binding.role), None)
                name = getattr(persona, 'persona_id', '')
            return {'bot_name': _mobile_persona_display_name(name, 12), 'source': 'v2_persona'}
        except Exception:
            return {'bot_name': '', 'source': 'unavailable'}

    async def mobile_get_persona(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        return ({'ok': True, **self._mobile_persona_read(_clean(auth.get('user_id'), 120))}, 200)

    async def mobile_set_persona(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        name = payload.get('bot_name')
        if type(name) is not str or not name.strip() or len(name.strip()) > 12 or any(char in name for char in '\r\n\x00'):
            return self._mobile_json_error('称呼应为 1 到 12 个字符', 400)
        user_id = _clean(auth.get('user_id'), 120)
        user = self._user(user_id, create=True)
        user['mobile_bot_name'] = name.strip()
        await asyncio.to_thread(self._save_data_sync)
        return ({'ok': True, 'bot_name': name.strip(), 'source': 'v2_mobile_alias'}, 200)

    async def mobile_persona(self) -> tuple[dict[str, Any], int]:
        """Dispatch GET/POST /persona cleanly for the Quart fallback API."""
        method = str(getattr(request, 'method', 'GET') or 'GET').upper() if request is not None else 'GET'
        if method == 'POST':
            return await self.mobile_set_persona()
        return await self.mobile_get_persona()

    async def mobile_device_status(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        app_state = _clean(payload.get('app_state'), 24).lower()
        if app_state not in {'foreground', 'background'}:
            return self._mobile_json_error('应用状态无效', 400)
        captured_at = _number(payload.get('captured_at'), time.time())
        if captured_at > 10000000000:
            captured_at /= 1000.0
        now = time.time()
        if not math.isfinite(captured_at) or abs(now - captured_at) > 10 * 60:
            return self._mobile_json_error('设备状态时间过旧，请重新上报', 400)
        raw_battery = payload.get('battery_percent', payload.get('battery_pct'))
        battery = _number(raw_battery) if raw_battery is not None else None
        if battery is not None and (not math.isfinite(battery) or not 0 <= battery <= 100):
            return self._mobile_json_error('电量百分比无效', 400)
        user_id = _clean(auth.get('user_id'), 120)
        item: dict[str, Any] = {
            'device_name': _clean(payload.get('device_name'), 120),
            'platform': _clean(payload.get('platform'), 24).lower() or 'android',
            'app_state': app_state,
            'battery_percent': round(battery, 1) if battery is not None else None,
            'charging': bool(payload.get('charging')),
            'captured_at': captured_at,
            'received_at': now,
        }
        if payload.get('screen_on') is not None:
            item['screen_on'] = bool(payload.get('screen_on'))
        local_time = _clean(payload.get('local_time'), 40)
        if local_time:
            item['local_time'] = local_time
        tz_name = _clean(payload.get('timezone'), 64)
        if tz_name:
            item['timezone'] = tz_name
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            self._mobile_snapshot_owner.stamp(user_id, 'device', item, session=auth)
            self._mobile_device_status[user_id] = item
        if payload.get('proactive_travel_mode') is not None:
            self._mobile_life_signal_store().set_proactive_travel_mode(
                user_id, str(payload.get('proactive_travel_mode'))
            )
        inline_ls = payload.get('life_signals')
        if isinstance(inline_ls, dict):
            self._ingest_life_signals_for_user(user_id, inline_ls, now=now)
        elif isinstance(inline_ls, list):
            self._ingest_life_signals_for_user(user_id, {'cards': inline_ls, 'captured_at': captured_at}, now=now)
        additive_sys_keys = (
            'wifi_anchor', 'wifi_ssid', 'audio_route',
            'bluetooth_device_name', 'car_bluetooth_connected', 'driving_quiet_shield',
            'dnd_active', 'dnd_filter_mode', 'next_alarm_hour_bucket',
            'next_alarm_epoch_sec', 'is_early_rise', 'low_battery_alert', 'morning_unplug',
        )
        if any(payload.get(k) is not None for k in additive_sys_keys):
            sys_patch = {k: payload[k] for k in additive_sys_keys if payload.get(k) is not None}
            sys_patch['captured_at'] = captured_at
            if battery is not None:
                sys_patch['battery_percent'] = round(battery, 1)
            sys_patch['charging'] = bool(payload.get('charging'))
            self._ingest_life_signals_for_user(user_id, sys_patch, now=now)
        return ({'ok': True, 'data': self._mobile_device_snapshot(user_id)}, 200)

    async def mobile_device_activity(self) -> tuple[dict[str, Any], int]:
        """Accept a consented, coarse foreground-app summary from Android."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        if not self._mobile_activity_enabled():
            return self._mobile_json_error('手机活动摘要未在配置中启用', 409)
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        if payload.get('consent') is not True:
            return self._mobile_json_error('上报手机活动前需要明确同意', 409)
        captured_at = _number(payload.get('captured_at'), time.time())
        if captured_at > 10000000000:
            captured_at /= 1000.0
        now = time.time()
        if not math.isfinite(captured_at) or abs(now - captured_at) > 10 * 60:
            return self._mobile_json_error('活动时间过旧，请重新上报', 400)
        app_id = _clean(payload.get('app_id'), 160).lower()
        app_label = _clean(payload.get('app_label'), MOBILE_ACTIVITY_MAX_LABEL)
        display_title = _clean(payload.get('display_title') or app_label, MOBILE_ACTIVITY_MAX_LABEL)
        requested_category = _clean(payload.get('category'), 24).lower()
        privacy_mode = payload.get('privacy_mode') is not False
        music_playing = bool(payload.get('music_playing'))
        music_source = _clean(payload.get('music_source'), MOBILE_ACTIVITY_MAX_LABEL)
        if not app_id and (not app_label):
            return self._mobile_json_error('活动摘要缺少应用信息', 400)
        category, app_label, app_id, was_redacted = classify_mobile_app(
            app_id,
            app_label,
            requested_category,
            privacy_mode=privacy_mode,
        )
        if was_redacted:
            display_title = '私密应用'
            music_source = ''
        else:
            display_title = sanitize_mobile_untrusted_text(display_title, MOBILE_ACTIVITY_MAX_LABEL) or app_label or '其他应用'
            app_label = sanitize_mobile_untrusted_text(app_label, MOBILE_ACTIVITY_MAX_LABEL) or '其他应用'
        now_playing = _normalize_now_playing(payload.get('now_playing'))
        if was_redacted and not (now_playing and now_playing.get('is_playing') and music_playing):
            now_playing = None
        if category != 'music' and not now_playing:
            music_source = ''
        elif category == 'music' and not music_source:
            music_source = (now_playing.get('app') if isinstance(now_playing, dict) else '') or app_label
        if isinstance(now_playing, dict) and now_playing.get('is_playing'):
            music_playing = True
        routine_signal = _normalize_routine_signal(payload.get('routine_signal'))
        item: dict[str, Any] = {
            'app_id': app_id,
            'app_label': app_label or '其他应用',
            'display_title': display_title or app_label or '其他应用',
            'category': category,
            'app_state': _clean(payload.get('app_state'), 24).lower() or 'foreground',
            'privacy_mode': privacy_mode,
            'music_playing': music_playing,
            'music_source': music_source,
            'captured_at': captured_at,
            'received_at': now,
        }
        if now_playing is not None:
            item['now_playing'] = now_playing
        if routine_signal is not None:
            item['routine_signal'] = routine_signal
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            self._mobile_snapshot_owner.stamp(user_id, 'activity', item, session=auth)
            self._mobile_activity[user_id] = item
        return ({'ok': True, 'data': self._mobile_activity_snapshot(user_id)}, 200)

    @staticmethod
    def _normalize_telemetry_timestamp(value: Any, fallback: float, now: float, *, max_age: float=10 * 60) -> float:
        timestamp = _number(value, fallback)
        if timestamp > 10000000000:
            timestamp /= 1000.0
        if not math.isfinite(timestamp) or abs(now - timestamp) > max_age:
            return 0.0
        return timestamp

    def _normalize_telemetry_measurements(self, raw_measurements: Any, captured_at: float, now: float, *, limit: int=MOBILE_TELEMETRY_MAX_MEASUREMENTS, tz_name: str = '', payload_date_iso: str = '') -> dict[str, dict[str, Any]]:
        if not isinstance(raw_measurements, list):
            return {}
        normalized: dict[str, dict[str, Any]] = {}
        for raw in raw_measurements[:limit]:
            if not isinstance(raw, dict):
                continue
            name = _telemetry_identifier(raw.get('type'), MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE)
            unit = _clean(raw.get('unit'), 16)
            value = _number(raw.get('value'), float('nan'))
            if not name or not unit or (not unit.isascii()) or (not all((char.isalnum() or char in '%/_-' for char in unit))) or (not math.isfinite(value)) or (abs(value) > 1000000000):
                continue
            if len(normalized) >= MOBILE_TELEMETRY_MAX_TYPES and name not in normalized:
                continue
            sample_time = self._normalize_telemetry_timestamp(raw.get('captured_at'), captured_at, now)
            if not sample_time:
                continue
            previous = normalized.get(name)
            if previous is None or sample_time >= _number(previous.get('captured_at')):
                sample = {'type': name, 'value': round(value, 3), 'unit': unit, 'captured_at': sample_time}
                label = _telemetry_label(raw.get('label'))
                if label:
                    sample['label'] = label
                if name == 'steps':
                    sample['date_iso'] = (
                        _normalize_date_iso(raw.get('date_iso'))
                        or payload_date_iso
                        or _mobile_local_date_iso(sample_time, tz_name)
                    )
                normalized[name] = sample
        return normalized

    def _normalize_telemetry_events(self, raw_events: Any, captured_at: float, now: float) -> list[dict[str, Any]]:
        if not isinstance(raw_events, list):
            return []
        events: list[dict[str, Any]] = []
        for raw in raw_events[:MOBILE_TELEMETRY_MAX_EVENTS]:
            if not isinstance(raw, dict):
                continue
            event_type = _telemetry_identifier(raw.get('type'), MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE)
            if not event_type:
                continue
            occurred_at = self._normalize_telemetry_timestamp(raw.get('occurred_at'), captured_at, now, max_age=7 * 24 * 60 * 60)
            if not occurred_at:
                continue
            event: dict[str, Any] = {'type': event_type, 'occurred_at': occurred_at}
            for key in ('event_id', 'category', 'meal_type'):
                value = _telemetry_identifier(raw.get(key), 48)
                if value:
                    event[key] = value
            label = _telemetry_label(raw.get('label'))
            if label:
                event['label'] = label
            for key in ('started_at', 'ended_at'):
                if key not in raw:
                    continue
                timestamp = self._normalize_telemetry_timestamp(raw.get(key), occurred_at, now, max_age=7 * 24 * 60 * 60)
                if timestamp:
                    event[key] = timestamp
            duration = _number(raw.get('duration_minutes'), float('nan'))
            if math.isfinite(duration) and 0 <= duration <= 1440:
                event['duration_minutes'] = round(duration, 1)
            calories = _number(raw.get('calories'), float('nan'))
            if math.isfinite(calories) and 0 <= calories <= 1000000:
                event['calories'] = round(calories, 1)
            items: list[dict[str, Any]] = []
            raw_items = raw.get('items')
            if isinstance(raw_items, list):
                for item in raw_items[:MOBILE_TELEMETRY_MAX_EVENT_ITEMS]:
                    if not isinstance(item, dict):
                        continue
                    name = _telemetry_label(item.get('name'), 80)
                    if not name:
                        continue
                    normalized_item: dict[str, Any] = {'name': name}
                    amount = _number(item.get('amount'), float('nan'))
                    if math.isfinite(amount) and 0 <= amount <= 1000000:
                        normalized_item['amount'] = round(amount, 3)
                    unit = _clean(item.get('unit'), 16)
                    if unit and unit.isascii() and all((char.isalnum() or char in '%/_-' for char in unit)):
                        normalized_item['unit'] = unit
                    item_calories = _number(item.get('calories'), float('nan'))
                    if math.isfinite(item_calories) and 0 <= item_calories <= 1000000:
                        normalized_item['calories'] = round(item_calories, 1)
                    items.append(normalized_item)
            if items:
                event['items'] = items
            metrics = self._normalize_telemetry_measurements(raw.get('metrics'), occurred_at, now, limit=MOBILE_TELEMETRY_MAX_EVENT_METRICS)
            if metrics:
                event['metrics'] = list(metrics.values())
            if len(event) <= 2:
                event['label'] = event_type
            events.append(event)
        return events

    def _normalize_mobile_telemetry_payload(self, payload: dict[str, Any], *, now: float | None=None) -> dict[str, Any] | None:
        now = float(now or time.time())
        captured_at = self._normalize_telemetry_timestamp(payload.get('captured_at'), now, now)
        if not captured_at:
            return None
        raw_measurements = payload.get('measurements')
        if not isinstance(raw_measurements, list) or len(raw_measurements) > MOBILE_TELEMETRY_MAX_MEASUREMENTS:
            return None
        tz_name = _clean(payload.get('timezone'), 64)
        payload_date_iso = _normalize_date_iso(payload.get('date_iso'))
        normalized = self._normalize_telemetry_measurements(
            raw_measurements, captured_at, now, tz_name=tz_name, payload_date_iso=payload_date_iso,
        )
        raw_events = payload.get('events')
        if raw_events is not None and (not isinstance(raw_events, list) or len(raw_events) > MOBILE_TELEMETRY_MAX_EVENTS):
            return None
        events = self._normalize_telemetry_events(raw_events, captured_at, now)
        activity_payload = payload.get('activity') if isinstance(payload.get('activity'), dict) else {}
        activity_type = _telemetry_identifier(activity_payload.get('type') or activity_payload.get('state'), MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE)
        activity_label = _telemetry_label(activity_payload.get('label'))
        duration = _number(activity_payload.get('duration_minutes'), 0.0)
        if not math.isfinite(duration) or not 0 <= duration <= 1440:
            duration = 0.0
        activity: dict[str, Any] = {'type': activity_type, 'state': activity_type, 'label': activity_label, 'duration_minutes': round(duration, 1)}
        for key in ('started_at', 'ended_at'):
            if key not in activity_payload:
                continue
            timestamp = self._normalize_telemetry_timestamp(activity_payload.get(key), now, now, max_age=7 * 24 * 60 * 60)
            if timestamp:
                activity[key] = timestamp
        activity_metrics = self._normalize_telemetry_measurements(activity_payload.get('metrics'), captured_at, now, limit=MOBILE_TELEMETRY_MAX_ACTIVITY_METRICS, tz_name=tz_name, payload_date_iso=payload_date_iso)
        if activity_metrics:
            activity['metrics'] = list(activity_metrics.values())
            normalized.update({f'activity.{key}': value for key, value in activity_metrics.items()})
        if not normalized and (not activity_type) and (not events):
            return None
        source = _telemetry_identifier(payload.get('source'), 48) or 'external_telemetry'
        result = {'captured_at': captured_at, 'source': source, 'measurements': normalized, 'activity': activity, 'events': events}
        if tz_name:
            result['timezone'] = tz_name
        return result

    def _store_mobile_telemetry(self, user_id: str, normalized: dict[str, Any], *, received_at: float | None=None, session: dict[str, Any] | None=None) -> dict[str, Any]:
        user_id = _clean(user_id, 120)
        now = float(received_at or time.time())
        with self._mobile_state_lock:
            previous = self._mobile_telemetry.get(user_id)
            merged = dict(previous) if isinstance(previous, dict) else {}
            tz_name = self._mobile_user_timezone_locked(
                user_id,
                fallback_tz=str(normalized.get('timezone') or merged.get('timezone') or ''),
            )
            today_iso = _mobile_local_date_iso(now, tz_name)
            measurements = dict(merged.get('measurements') or {})
            existing_steps = measurements.get('steps')
            if isinstance(existing_steps, dict):
                old_steps_date = _normalize_date_iso(existing_steps.get('date_iso')) or _mobile_local_date_iso(
                    _number(existing_steps.get('captured_at'), now), tz_name,
                )
                if old_steps_date < today_iso:
                    measurements.pop('steps', None)
            for name, raw_sample in (normalized.get('measurements') or {}).items():
                if not isinstance(raw_sample, dict):
                    continue
                sample = dict(raw_sample)
                if name == 'steps':
                    sample_date = _normalize_date_iso(sample.get('date_iso')) or _mobile_local_date_iso(
                        _number(sample.get('captured_at'), now), tz_name,
                    )
                    sample['date_iso'] = sample_date
                    if sample_date < today_iso:
                        continue
                    old = measurements.get(name)
                    old_date = (
                        _normalize_date_iso(old.get('date_iso')) or _mobile_local_date_iso(_number(old.get('captured_at'), now), tz_name)
                        if isinstance(old, dict) else ''
                    )
                    if not isinstance(old, dict) or sample_date > old_date or _number(sample.get('captured_at')) >= _number(old.get('captured_at')):
                        measurements[name] = sample
                    continue
                old = measurements.get(name)
                if not isinstance(old, dict) or _number(sample.get('captured_at')) >= _number(old.get('captured_at')):
                    measurements[name] = sample
            events_by_key: dict[str, dict[str, Any]] = {}
            for event in merged.get('events') or []:
                if not isinstance(event, dict):
                    continue
                key = _telemetry_identifier(event.get('event_id'), 48) or '|'.join((_telemetry_identifier(event.get('type'), 40), str(round(_number(event.get('occurred_at')), 1)), _telemetry_label(event.get('label'), 80)))
                if key:
                    events_by_key[key] = event
            for event in normalized.get('events') or []:
                if not isinstance(event, dict):
                    continue
                key = _telemetry_identifier(event.get('event_id'), 48) or '|'.join((_telemetry_identifier(event.get('type'), 40), str(round(_number(event.get('occurred_at')), 1)), _telemetry_label(event.get('label'), 80)))
                if key:
                    events_by_key[key] = event
            events = sorted(events_by_key.values(), key=lambda event: _number(event.get('occurred_at')), reverse=True)[:MOBILE_TELEMETRY_MAX_EVENTS]
            merged.update({'captured_at': max(_number(normalized.get('captured_at'), now), _number(merged.get('captured_at'), now)), 'received_at': now, 'source': normalized.get('source') or 'external_telemetry', 'measurements': measurements, 'activity': normalized.get('activity') or {}, 'events': events})
            if tz_name:
                merged['timezone'] = tz_name
            self._mobile_snapshot_owner.stamp(user_id, 'telemetry', merged, session=session, previous=previous)
            self._mobile_telemetry[user_id] = merged
        return self._mobile_telemetry_snapshot(user_id)

    async def mobile_telemetry(self) -> tuple[dict[str, Any], int]:
        """Accept a bounded, structured snapshot from an authorized external app."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        if not self._mobile_telemetry_enabled():
            return self._mobile_json_error('身体数据接收未在配置中启用', 409)
        raw_payload = await self._mobile_request_payload()
        normalized = self._normalize_mobile_telemetry_payload(raw_payload)
        if normalized is None:
            return self._mobile_json_error('没有可用的结构化数据，或数据时间已过期', 400)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            uid = _clean(auth.get('user_id'), 120)
            stored_snap = self._store_mobile_telemetry(uid, normalized, session=auth)
        inline_ls = raw_payload.get('life_signals') if isinstance(raw_payload, dict) else None
        if isinstance(inline_ls, dict):
            self._ingest_life_signals_for_user(uid, inline_ls)
        elif isinstance(inline_ls, list):
            self._ingest_life_signals_for_user(uid, {'cards': inline_ls})
        return ({'ok': True, 'data': stored_snap}, 200)

    async def mobile_screen_heartbeat(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        if not self._mobile_screen_upload_enabled():
            return self._mobile_json_error('手机屏幕共享上报已在配置中关闭', 409)
        payload = await self._mobile_request_payload()
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            now = time.time()
            self._mobile_screen_clients[user_id] = {'client_id': _clean(payload.get('client_id'), 100),
                'streaming': bool(payload.get('streaming')), 'last_seen_at': now,
                'session_ref': auth['snapshot_session_ref']}
            self._mobile_record_upload(auth, 'screen', now)
        return ({'ok': True, 'data': self._mobile_screen_status(user_id)}, 200)

    async def mobile_location_heartbeat(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        stale_retention = self._mobile_location_stale_retention()
        with self._mobile_state_lock:
            now = time.time()
            item = self._mobile_locations.get(user_id)
            if isinstance(item, dict):
                prev_received = _number(item.get('received_at') or item.get('captured_at'))
                if not prev_received or now - prev_received > stale_retention:
                    removed = self._mobile_locations.pop(user_id, None)
                    if isinstance(removed, dict):
                        cap = _number(removed.get('captured_at') or removed.get('received_at'))
                        if cap:
                            self._mobile_location_expired[user_id] = max(0, int(now - cap))
                    self._mobile_snapshot_owner.invalidate(user_id, ('location',))
                    item = None
            if not item:
                return ({
                    'ok': False,
                    'code': 'mobile_location_reacquire_required',
                    'reacquire_location': True,
                    'message': '当前没有可保活的位置，请重新获取定位',
                }, 409)
            item['received_at'] = now
            rv1 = item.get('_rv1')
            if isinstance(rv1, dict):
                expires_at = _number(auth.get('expires_at'), now + stale_retention)
                rv1['retain_until'] = min(now + stale_retention, expires_at)
        self._mobile_save_persisted_state()
        return ({'ok': True, 'data': self._mobile_location_snapshot(user_id)}, 200)

    async def mobile_revoke_location(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            self._mobile_locations.pop(user_id, None)
            self._mobile_pending_locations.pop(user_id, None)
            self._mobile_location_expired.pop(user_id, None)
            self._mobile_travel.pop(user_id, None)
            self._mobile_trip_plans.pop(user_id, None)
            self._mobile_location_revoked[user_id] = time.time()
            self._mobile_location_seq[user_id] = self._mobile_location_seq.get(user_id, 0) + 1
            self._mobile_location_notify_pending.discard(user_id)
            event = self._mobile_location_events.get(user_id)
            if event is not None:
                event.set()
            self._mobile_snapshot_owner.invalidate(user_id, ('location',))
        self._mobile_save_persisted_state()
        return ({'ok': True, 'data': {'revoked': True, 'reason': 'revoked'}}, 200)

    async def mobile_travel_event(self) -> tuple[dict[str, Any], int]:
        """Accept one idempotent real-world travel milestone or commute event."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        now = time.time()
        normalized, err_msg = normalize_travel_event_payload(payload, now=now)
        if normalized is None:
            return self._mobile_json_error(err_msg or '出行事件格式无效', 400)
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            stored_event, deduplicated = self._mobile_apply_travel_event_locked(user_id, normalized, now=now)
        if not deduplicated:
            if stored_event.get('proactive_travel_mode'):
                self._mobile_life_signal_store().set_proactive_travel_mode(
                    user_id, str(stored_event['proactive_travel_mode'])
                )
            if (
                stored_event.get('event_type') in {'arrived_home', 'arrived_destination'}
                and not bool(payload.get('car_bluetooth_connected'))
                and not bool(payload.get('driving_quiet_shield'))
            ):
                queued = self._mobile_life_signal_store().drain_car_quiet_queue(user_id)
                for q_ev in queued:
                    if isinstance(q_ev, dict):
                        replay = dict(q_ev)
                        replay['_flushed_from_car_queue'] = True
                        self._schedule_v2_travel_event(user_id, replay)
            self._mobile_save_persisted_state()
            self._schedule_v2_travel_event(user_id, stored_event)
        return ({
            'ok': True,
            'data': {
                'event': stored_event,
                'deduplicated': deduplicated,
                'travel': self._mobile_travel_snapshot(user_id, prompt_safe=False),
            },
        }, 200)

    async def mobile_get_travel_plan(self) -> tuple[dict[str, Any], int]:
        """Return the active lightweight trip plan for the paired user."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            plan = self._mobile_trip_plans.get(user_id)
            plan_copy = dict(plan) if isinstance(plan, dict) else None
            tstate = self._mobile_travel.get(user_id)
            reaction_mode = str((tstate or {}).get('reaction_mode') or (plan_copy or {}).get('reaction_mode') or 'milestones')
        return ({
            'ok': True,
            'data': {
                'available': plan_copy is not None,
                'plan': plan_copy,
                'reaction_mode': reaction_mode,
            },
        }, 200)

    async def mobile_set_travel_plan(self) -> tuple[dict[str, Any], int]:
        """Create or update the active lightweight trip plan."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        now = time.time()
        plan, err_msg = normalize_trip_plan_payload(payload, now=now)
        if plan is None:
            return self._mobile_json_error(err_msg or '出行计划格式无效', 400)
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            self._mobile_trip_plans[user_id] = plan
            if plan.get('reaction_mode') in MOBILE_TRAVEL_REACTION_MODES:
                tstate = self._mobile_ensure_travel_state_locked(user_id, now)
                tstate['reaction_mode'] = plan['reaction_mode']
                tstate['updated_at'] = now
        self._mobile_save_persisted_state()
        return ({
            'ok': True,
            'data': {
                'available': True,
                'plan': dict(plan),
            },
        }, 200)

    async def mobile_delete_travel_plan(self) -> tuple[dict[str, Any], int]:
        """Delete the active trip plan for the paired user."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            removed = self._mobile_trip_plans.pop(user_id, None)
            tstate = self._mobile_travel.get(user_id)
            if isinstance(tstate, dict) and not tstate.get('in_flight'):
                arc = tstate.get('flight_arc')
                if isinstance(arc, dict) and arc.get('status') in {'planned', 'boarding'}:
                    tstate['flight_arc'] = None
        if removed is not None:
            self._mobile_save_persisted_state()
        return ({
            'ok': True,
            'data': {
                'deleted': removed is not None,
                'available': False,
                'plan': None,
            },
        }, 200)

    async def mobile_travel_plan(self) -> tuple[dict[str, Any], int]:
        """Dispatch GET/POST/DELETE /travel/plan cleanly for the Quart fallback API."""
        method = str(getattr(request, 'method', 'GET') or 'GET').upper() if request is not None else 'GET'
        if method == 'POST':
            return await self.mobile_set_travel_plan()
        if method == 'DELETE':
            return await self.mobile_delete_travel_plan()
        return await self.mobile_get_travel_plan()

    async def mobile_close_session(self) -> tuple[dict[str, Any], int]:
        token = self._mobile_token_from_request()
        auth = self._mobile_authorize()
        if not token or not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        revoke_refresh = bool(payload.get('revoke_refresh'))
        user_id = _clean(auth.get('user_id'), 120)
        device_id = _clean_device_id(auth.get('device_id'))
        rt_hash = _clean(auth.get('refresh_token_hash'), 80)
        with self._mobile_state_lock:
            self._mobile_sessions.pop(self._mobile_token_key(token), None)
            if revoke_refresh:
                if rt_hash and rt_hash in self._mobile_refresh_tokens:
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    self._mobile_revoked_refresh_hashes.add(rt_hash)
                if device_id:
                    for key, item in list(self._mobile_refresh_tokens.items()):
                        if isinstance(item, dict) and _clean(item.get('user_id'), 120) == user_id and _clean_device_id(item.get('device_id')) == device_id:
                            self._mobile_refresh_tokens.pop(key, None)
                            self._mobile_revoked_refresh_hashes.add(key)
            self._mobile_snapshot_owner.session_changed(user_id)
        self._mobile_save_persisted_state()
        return ({'ok': True, 'data': {'closed': True, 'refresh_revoked': revoke_refresh}}, 200)

    @staticmethod
    def _mobile_aiohttp_response(result: Any) -> Any:
        body: dict[str, Any]
        status = 200
        if isinstance(result, tuple) and len(result) == 2:
            candidate, candidate_status = result
            body = candidate if isinstance(candidate, dict) else {'ok': False, 'message': '移动端响应格式无效'}
            try:
                status = int(candidate_status)
            except (TypeError, ValueError):
                status = 500
        elif isinstance(result, dict):
            body = result
        else:
            body = {'ok': False, 'message': '移动端响应格式无效'}
            status = 500
        return web.json_response(body, status=max(100, min(599, status)), headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

    async def _mobile_aiohttp_dispatch(self, aio_request: Any, handler: Any) -> Any:
        if web is None:
            raise RuntimeError('aiohttp 不可用')
        payload: dict[str, Any] = {}
        if aio_request.can_read_body:
            content_length = aio_request.content_length
            if content_length is not None and content_length > MOBILE_MAX_BODY_BYTES:
                return self._mobile_aiohttp_response(self._mobile_json_error('请求体过大', 413))
            read_fn = getattr(aio_request, 'read', None)
            if callable(read_fn):
                raw_bytes = await read_fn()
                if len(raw_bytes) > MOBILE_MAX_BODY_BYTES:
                    return self._mobile_aiohttp_response(self._mobile_json_error('请求体过大', 413))
                if raw_bytes.strip():
                    try:
                        candidate = json.loads(raw_bytes.decode('utf-8'))
                    except Exception:
                        return self._mobile_aiohttp_response(self._mobile_json_error('请求体必须是 JSON 对象', 400))
                else:
                    candidate = {}
            else:
                try:
                    candidate = await aio_request.json()
                except Exception:
                    return self._mobile_aiohttp_response(self._mobile_json_error('请求体必须是 JSON 对象', 400))
            if not isinstance(candidate, dict):
                return self._mobile_aiohttp_response(self._mobile_json_error('请求体必须是 JSON 对象', 400))
            payload = candidate
        transport = getattr(aio_request, 'transport', None)
        socket_name = transport.get_extra_info('sockname') if transport is not None else None
        local_host = str(socket_name[0]) if isinstance(socket_name, tuple) and socket_name else ''
        match_info = getattr(aio_request, 'match_info', None)
        path_params = {str(k): str(v) for k, v in match_info.items()} if match_info else {}
        state = _MobileRequestState(headers={str(key).lower(): str(value) for key, value in aio_request.headers.items()}, host=local_host, remote_addr=str(aio_request.remote or ''), payload=payload, path_params=path_params)
        context_token = _mobile_request_state.set(state)
        try:
            result = await handler()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception('[RealityCompanion] 移动端 API 处理失败: %s', _clean(exc, 180))
            result = self._mobile_json_error('移动端服务处理失败', 500)
        finally:
            _mobile_request_state.reset(context_token)
        report_handlers = {'mobile_location', 'mobile_location_heartbeat', 'mobile_device_status',
                           'mobile_device_activity', 'mobile_telemetry', 'mobile_screen_heartbeat'}
        operation = getattr(handler, '__name__', '')
        if operation in report_handlers and isinstance(result, tuple):
            body, status = result
            accepted = isinstance(body, dict) and body.get('ok') is True and status == 200
            expected_reacquire = (
                operation == 'mobile_location_heartbeat'
                and status == 409
                and isinstance(body, dict)
                and body.get('code') == 'mobile_location_reacquire_required'
            )
            log = logger.info if (accepted or expected_reacquire) else logger.warning
            log('[CompanionV2] 手机上报 operation=%s status=%s accepted=%s', operation, status, accepted)
        return self._mobile_aiohttp_response(result)

    async def _mobile_aiohttp_delete_device(self, aio_request: Any) -> Any:
        device_id = ''
        match_info = getattr(aio_request, 'match_info', None)
        if match_info is not None:
            device_id = str(match_info.get('device_id') or '')
        return await self._mobile_aiohttp_dispatch(
            aio_request,
            functools.partial(self.mobile_auth_delete_device, device_id=device_id),
        )

    async def _start_mobile_server(self) -> bool:
        self._mobile_runtime_stopped = False
        if not self._mobile_enabled():
            return False
        if self._mobile_server_runner is not None:
            return True
        if web is None:
            self._mobile_runtime_stopped = True
            logger.error('[RealityCompanion] 移动端网关已启用，但缺少 aiohttp 依赖')
            return False
        if not self._mobile_pairing_token():
            self._mobile_runtime_stopped = True
            logger.error('[RealityCompanion] 移动端网关未启动：请先配置 mobile.pairing_token')
            return False
        if len(self._mobile_pairing_token()) < 24:
            logger.warning('[RealityCompanion] mobile.pairing_token 较短，建议改用至少 24 位随机令牌')
        self._mobile_load_persisted_state()
        prefix = f'/{PLUGIN_NAME}/mobile'
        # Allow up to 6 MB + multipart overhead at aiohttp layer so POST /moment succeeds;
        # standard JSON endpoints enforce MOBILE_MAX_BODY_BYTES (256 KB) in _mobile_aiohttp_dispatch.
        app = web.Application(client_max_size=MOBILE_MOMENT_MAX_BODY_BYTES + 256 * 1024)
        canonical_routes = (
            ('GET', '/health', self.mobile_health),
            ('POST', '/pair', self.mobile_pair),
            ('POST', '/auth/pair', self.mobile_auth_pair),
            ('POST', '/auth/refresh', self.mobile_auth_refresh),
            ('GET', '/auth/devices', self.mobile_auth_devices),
            ('POST', '/auth/revoke', self.mobile_auth_revoke),
            ('POST', '/auth/qr-code', self.mobile_auth_qr_code),
            ('POST', '/auth/qr-issue', self.mobile_auth_qr_code),
            ('POST', '/auth/qr-redeem', self.mobile_auth_qr_redeem),
            ('GET', '/companion/presence', self.mobile_companion_presence),
            ('GET', '/status', self.mobile_status),
            ('GET', '/persona', self.mobile_get_persona),
            ('POST', '/persona', self.mobile_set_persona),
            ('POST', '/room/create', self.mobile_create_room),
            ('POST', '/room/invite', self.mobile_invite_room),
            ('POST', '/room/join', self.mobile_join_room),
            ('POST', '/game/room/create', self.mobile_create_game_room),
            ('POST', '/room/prepare', self.mobile_prepare_rooms),
            ('POST', '/location', self.mobile_location),
            ('POST', '/location/heartbeat', self.mobile_location_heartbeat),
            ('POST', '/location/revoke', self.mobile_revoke_location),
            ('POST', '/travel/event', self.mobile_travel_event),
            ('GET', '/travel/plan', self.mobile_get_travel_plan),
            ('POST', '/travel/plan', self.mobile_set_travel_plan),
            ('DELETE', '/travel/plan', self.mobile_delete_travel_plan),
            ('POST', '/device/status', self.mobile_device_status),
            ('POST', '/device/activity', self.mobile_device_activity),
            ('POST', '/device/life-signals', self.mobile_life_signals),
            ('GET', '/device/life-signals', self.mobile_get_life_signals),
            ('POST', '/api/v2/life-signals', self.mobile_life_signals),
            ('GET', '/api/v2/life-signals', self.mobile_get_life_signals),
            ('POST', '/api/mobile/v2/life-signals', self.mobile_life_signals),
            ('GET', '/api/mobile/v2/life-signals', self.mobile_get_life_signals),
            ('POST', '/telemetry', self.mobile_telemetry),
            ('POST', '/screen/heartbeat', self.mobile_screen_heartbeat),
            ('POST', '/session/close', self.mobile_close_session),
        )
        legacy_prefixes = (prefix, '/astrbot_plugin_reality_companion/mobile')
        routes = canonical_routes + tuple(
            (method, f'{route_prefix}{path}', handler)
            for route_prefix in legacy_prefixes
            for method, path, handler in canonical_routes
        )
        for method, path, handler in routes:
            app.router.add_route(method, path, functools.partial(self._mobile_aiohttp_dispatch, handler=handler))
        for path in ('/auth/devices/{device_id}', *(f'{route_prefix}/auth/devices/{{device_id}}' for route_prefix in legacy_prefixes)):
            app.router.add_route('DELETE', path, self._mobile_aiohttp_delete_device)
        for path in ('/moment', *(f'{route_prefix}/moment' for route_prefix in legacy_prefixes)):
            app.router.add_route('POST', path, self._mobile_moment_aiohttp_dispatch)
        for path in ('/events/ws', *(f'{route_prefix}/events/ws' for route_prefix in legacy_prefixes)):
            app.router.add_route('GET', path, self._mobile_events_ws_handler)
        for path in ('/snapshot', *(f'{route_prefix}/snapshot' for route_prefix in legacy_prefixes)):
            app.router.add_route('GET', path, functools.partial(self._mobile_aiohttp_dispatch, handler=self.mobile_snapshot))
        if self._mobile_proxy_rooms_enabled() and aiohttp is not None:
            proxy_routes = (('*', '/join/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')), ('GET', '/media/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')), ('GET', '/avatar', functools.partial(self._mobile_room_proxy, service='together')), ('*', '/api/novels/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')), ('*', '/assets/{name}', self._mobile_room_assets_proxy), ('GET', '/native-assets/{name}', functools.partial(self._mobile_room_proxy, service='game')), ('*', '/api/room/{tail:.*}', functools.partial(self._mobile_room_proxy, service='game')), ('*', '/api/native/{tail:.*}', functools.partial(self._mobile_room_proxy, service='game')), ('GET', '/room/{access_token}', functools.partial(self._mobile_room_proxy, service='game')), ('GET', '/native/{access_token}', functools.partial(self._mobile_room_proxy, service='game')), ('GET', '/ws', self._mobile_room_ws_proxy))
            for method, path, handler in proxy_routes:
                app.router.add_route(method, path, handler)
            self._mobile_proxy_session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=10.0))
            logger.info('[RealityCompanion] 移动网关已启用统一房间代理')
        runner = web.AppRunner(app, access_log=None)
        try:
            await runner.setup()
            site = web.TCPSite(runner, host=self._mobile_host(), port=self._mobile_port())
            await site.start()
        except Exception as exc:
            proxy_session = self._mobile_proxy_session
            self._mobile_proxy_session = None
            if proxy_session is not None:
                try:
                    await proxy_session.close()
                except Exception as close_exc:
                    logger.debug('[RealityCompanion] 移动端网关失败后关闭代理会话异常: %s', _clean(close_exc, 160))
            try:
                await runner.cleanup()
            except Exception as cleanup_exc:
                logger.debug('[RealityCompanion] 移动端网关失败后的清理异常: %s', _clean(cleanup_exc, 160))
            self._mobile_runtime_stopped = True
            logger.error('[RealityCompanion] 移动端网关启动失败: host=%s port=%s error=%s', self._mobile_host(), self._mobile_port(), _clean(exc, 220))
            return False
        self._mobile_server_runner = runner
        self._mobile_server_site = site
        self._mobile_server_bound_port = self._mobile_port()
        server = getattr(site, '_server', None)
        sockets = getattr(server, 'sockets', None)
        if sockets:
            try:
                self._mobile_server_bound_port = int(sockets[0].getsockname()[1])
            except (AttributeError, IndexError, TypeError, ValueError):
                pass
        bind_host = self._mobile_host()
        logger.info('[RealityCompanion] Android 移动端网关 v2 已监听: http://%s:%s', bind_host, self._mobile_server_bound_port)
        if bind_host in {'0.0.0.0', '::', '*'}:
            if self._cfg_str('mobile.public_base_url', ''):
                logger.warning(
                    '[RealityCompanion] 安全提示：移动端网关当前绑定在全网卡地址 (%s:%s)；请确认防火墙仅放行反代或可信私网来源，避免将明文网关端口直接暴露到公网',
                    bind_host,
                    self._mobile_server_bound_port,
                )
            else:
                logger.warning(
                    '[RealityCompanion] 安全提示：移动端网关当前绑定在全网卡地址 (%s:%s)；建议改绑私网/组网 IP（如 Tailscale/WireGuard 100.x），或部署 HTTPS 反向代理并配置 mobile.public_base_url',
                    bind_host,
                    self._mobile_server_bound_port,
                )
        return True

    async def _stop_mobile_server(self) -> None:
        self._mobile_save_persisted_state()
        site = self._mobile_server_site
        runner = self._mobile_server_runner
        self._mobile_server_site = None
        self._mobile_server_runner = None
        self._mobile_server_bound_port = 0
        self._mobile_runtime_stopped = True
        self._mobile_snapshot_owner.rotate()
        session = self._mobile_proxy_session
        self._mobile_proxy_session = None
        try:
            if session is not None:
                await session.close()
        except Exception:
            pass
        try:
            if site is not None:
                await site.stop()
        finally:
            try:
                if runner is not None:
                    await runner.cleanup()
            finally:
                await self._mobile_v2_stop_cleanup()
                with self._mobile_state_lock:
                    self._mobile_sessions.clear()
                    self._mobile_locations.clear()
                    self._mobile_location_revoked.clear()
                    self._mobile_location_expired.clear()
                    self._mobile_location_seq.clear()
                    self._mobile_device_status.clear()
                    self._mobile_activity.clear()
                    self._mobile_telemetry.clear()
                    self._mobile_travel.clear()
                    self._mobile_trip_plans.clear()
                    self._mobile_screen_clients.clear()
                    self._mobile_pair_attempts.clear()
                    self._mobile_location_notify_pending.clear()
                    for event in self._mobile_location_events.values():
                        event.set()
                    self._mobile_location_events.clear()
                tasks_to_cancel = (
                    list(self._mobile_location_notify_tasks.values())
                    + list(self._mobile_location_enrich_tasks.values())
                    + list(self._mobile_amap_inflight.values())
                    + list(self._mobile_travel_notify_tasks.values())
                )
                for task in tasks_to_cancel:
                    if isinstance(task, asyncio.Task) and not task.done():
                        task.cancel()
                self._mobile_location_notify_tasks.clear()
                self._mobile_location_enrich_tasks.clear()
                self._mobile_amap_inflight.clear()
                self._mobile_travel_notify_tasks.clear()

    def _register_mobile_api(self) -> None:
        register_api = getattr(self.context, 'register_web_api', None)
        if not callable(register_api):
            logger.warning('[RealityCompanion] 当前 AstrBot 不支持移动端网关 API')
            return

        def route(handler):

            @functools.wraps(handler)
            async def wrapped(*args, **kwargs):
                return await handler(*args, **kwargs)
            return wrapped
        prefixes = (f'/{PLUGIN_NAME}/mobile', '/astrbot_plugin_reality_companion/mobile')
        endpoints = (('/health', self.mobile_health, ['GET'], 'Reality Companion mobile health'),
                     ('/pair', self.mobile_pair, ['POST'], 'Reality Companion mobile pair'),
                     ('/auth/pair', self.mobile_auth_pair, ['POST'], 'Reality Companion mobile pair alias'),
                     ('/auth/refresh', self.mobile_auth_refresh, ['POST'], 'Reality Companion mobile refresh session'),
                     ('/auth/devices', self.mobile_auth_devices, ['GET'], 'Reality Companion mobile paired devices'),
                     ('/auth/revoke', self.mobile_auth_revoke, ['POST'], 'Reality Companion revoke mobile device'),
                     ('/auth/qr-code', self.mobile_auth_qr_code, ['POST'], 'Reality Companion issue QR pairing code'),
                     ('/auth/qr-issue', self.mobile_auth_qr_code, ['POST'], 'Reality Companion issue QR pairing code alias'),
                     ('/auth/qr-redeem', self.mobile_auth_qr_redeem, ['POST'], 'Reality Companion redeem QR pairing code'),
                     ('/companion/presence', self.mobile_companion_presence, ['GET'], 'Reality Companion live presence'),
                     ('/moment', self.mobile_moment, ['POST'], 'Reality Companion mobile moment snap'),
                     ('/status', self.mobile_status, ['GET'], 'Reality Companion mobile status'),
                     ('/persona', self.mobile_persona, ['GET', 'POST'], 'Reality Companion mobile persona'),
                     ('/snapshot', self.mobile_snapshot, ['GET'], 'Read the paired user snapshot through V2 native authorization'),
                     ('/room/create', self.mobile_create_room, ['POST'], 'Reality Companion mobile room'),
                     ('/room/invite', self.mobile_invite_room, ['POST'], 'Reality Companion mobile room invitation'),
                     ('/room/join', self.mobile_join_room, ['POST'], 'Reality Companion mobile room join'),
                     ('/game/room/create', self.mobile_create_game_room, ['POST'], 'Reality Companion mobile game room'),
                     ('/room/prepare', self.mobile_prepare_rooms, ['POST'], 'Reality Companion warm mobile room'),
                     ('/location', self.mobile_location, ['POST'], 'Reality Companion mobile location'),
                     ('/location/heartbeat', self.mobile_location_heartbeat, ['POST'], 'Reality Companion mobile location heartbeat'),
                     ('/location/revoke', self.mobile_revoke_location, ['POST'], 'Reality Companion revoke mobile location'),
                     ('/travel/event', self.mobile_travel_event, ['POST'], 'Reality Companion mobile travel event'),
                     ('/travel/plan', self.mobile_travel_plan, ['GET', 'POST', 'DELETE'], 'Reality Companion mobile travel plan'),
                     ('/device/status', self.mobile_device_status, ['POST'], 'Reality Companion mobile device status'),
                     ('/device/activity', self.mobile_device_activity, ['POST'], 'Reality Companion mobile activity summary'),
                     ('/device/life-signals', self.mobile_life_signals_dispatch, ['GET', 'POST'], 'Reality Companion mobile life signals'),
                     ('/api/v2/life-signals', self.mobile_life_signals_dispatch, ['GET', 'POST'], 'Reality Companion mobile life signals v2'),
                     ('/api/mobile/v2/life-signals', self.mobile_life_signals_dispatch, ['GET', 'POST'], 'Reality Companion mobile life signals v2 alias'),
                     ('/telemetry', self.mobile_telemetry, ['POST'], 'Reality Companion mobile telemetry'),
                     ('/screen/heartbeat', self.mobile_screen_heartbeat, ['POST'], 'Reality Companion mobile screen status'),
                     ('/session/close', self.mobile_close_session, ['POST'], 'Reality Companion mobile close'))
        for prefix in prefixes:
            for path, handler, methods, description in endpoints:
                register_api(f'{prefix}{path}', route(handler), methods, description)
