"""Small, consent-first HTTP bridge for the Android companion app.

The gateway intentionally lives beside Reality Companion.  It exposes only
device-facing operations, persists only hashed session metadata and TTL-bounded
location snapshots bound to the active pairing token (never raw bearer tokens),
and scrubs expired or revoked state automatically.
"""
from __future__ import annotations
import asyncio
import base64
from collections import OrderedDict
from collections.abc import Mapping
import contextvars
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
import re
import secrets
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit
from uuid import uuid4
from ...extension_bus import (
    CEP_PROTOCOL_VERSION,
    CEP_V1_PROTOCOL_VERSION,
    SUPPORTED_CEP_VERSIONS,
    extension_bus_for,
)
from .amap_geocode import amap_cache_key, reverse_geocode
from .mobile_gateway_auth_v2 import (
    MOBILE_API_VERSION_V2,
    MOBILE_MAX_REFRESH_TOKENS_PER_USER,
    MOBILE_MIN_SUPPORTED_API_VERSION,
    MOBILE_STATE_SCHEMA_VERSION_V2,
    MobileGatewayAuthV2Mixin,
    _call_extension_status,
    _clean_device_id,
)
from .travel_fusion import TravelFusionEngine
from .mobile_avatar import (
    MobileAvatarResolver,
    ResolvedMobileAvatar,
    build_avatar_aiohttp_response,
    build_together_browser_placeholder_response,
)
try:
    from quart import request
except Exception:
    request = None
from astrbot.api import logger
from companion_v2.conversation.location_context import sanitize_activity_note
from companion_v2.foundation.subprocess_kit import atomic_replace_win_safe, unlink_win_safe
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
MOBILE_MOMENT_MAX_BODY_BYTES = 10 * 1024 * 1024
MOBILE_EXTENSION_MAX_BODY_BYTES = 10 * 1024 * 1024
MOBILE_EXT_COOKIE_DEFAULT_TTL_SECONDS = 86400
MOBILE_LOCATION_FRESH_TTL_DEFAULT = 1800
MOBILE_LOCATION_GRACE_TTL_DEFAULT = 14400
MOBILE_MOMENT_DEDUP_TTL_SECONDS = 600.0
MOBILE_MOMENT_DEDUP_MAX_ENTRIES = 256
_SLOW_TELEMETRY_MEASUREMENT_TYPES = frozenset({
    'resting_heart_rate',
    'resting_hr',
    'hrv',
    'hrv_sdnn_ms',
    'sleep_duration',
    'steps',
    'daily_steps',
    'active_energy_kcal',
    'blood_pressure_systolic',
    'blood_pressure_diastolic',
    'weight',
    'body_weight',
})
_STAY_MODES = frozenset({'at_home', 'local_out', 'traveling_away'})


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _normalize_city_name(value: Any) -> str:
    cleaned = _clean(value, 48)
    if not cleaned:
        return ''
    for suffix in ('特别行政区', '自治区', '市'):
        if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
            return cleaned[:-len(suffix)]
    return cleaned


def _normalize_home_base(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    city = _clean(raw.get('city') or raw.get('home_city') or raw.get('name'), 48)
    label = _clean(raw.get('label') or raw.get('display_label'), 80)
    raw_lat = raw.get('latitude') if raw.get('latitude') is not None else raw.get('lat')
    raw_lon = raw.get('longitude') if raw.get('longitude') is not None else raw.get('lng')
    lat = _number(raw_lat, float('nan')) if raw_lat is not None and not isinstance(raw_lat, bool) else float('nan')
    lon = _number(raw_lon, float('nan')) if raw_lon is not None and not isinstance(raw_lon, bool) else float('nan')
    has_coords = math.isfinite(lat) and math.isfinite(lon) and (-90.0 <= lat <= 90.0) and (-180.0 <= lon <= 180.0)
    if not city and not label and not has_coords:
        return None
    out: dict[str, Any] = {}
    if city:
        out['city'] = city
    if label:
        out['label'] = label
    if has_coords:
        out['latitude'] = round(lat, 6)
        out['longitude'] = round(lon, 6)
    return out


def _wifi_anchor_state(wifi_anchor: Any) -> tuple[bool, str]:
    """Return ``(is_anchored, kind)`` for dict, string, or bool ``wifi_anchor`` payloads."""
    if isinstance(wifi_anchor, bool):
        return (wifi_anchor, 'saved' if wifi_anchor else '')
    if isinstance(wifi_anchor, str):
        kind = _clean(wifi_anchor, 24).lower()
        if not kind or kind in ('none', 'off', 'false', 'unknown', 'unanchored', 'other'):
            return (False, '')
        return (True, kind)
    if isinstance(wifi_anchor, dict):
        kind = _clean(
            wifi_anchor.get('kind') or wifi_anchor.get('anchor_type') or wifi_anchor.get('type'),
            24,
        ).lower()
        if wifi_anchor.get('at_home') is True:
            return (True, 'home')
        if wifi_anchor.get('at_work') is True:
            return (True, 'work')
        anchored_raw = wifi_anchor.get('anchored')
        if isinstance(anchored_raw, bool):
            return (anchored_raw, kind if anchored_raw else '')
        if kind and kind not in ('none', 'off', 'false', 'unknown', 'unanchored', 'other'):
            return (True, kind)
    return (False, '')


def _derive_stay_context(
    item: dict[str, Any],
    *,
    home_base: dict[str, Any] | None = None,
    wifi_anchor: Any = None,
) -> tuple[str, float | None]:
    """Derive ``stay_mode`` (at_home | local_out | traveling_away) and home distance purely via geometry/anchor."""
    place = item.get('place') if isinstance(item.get('place'), dict) else {}
    amap = item.get('amap') if isinstance(item.get('amap'), dict) else {}
    explicit_mode = _clean(item.get('stay_mode'), 24).lower()
    wifi_anchored, wifi_kind = _wifi_anchor_state(wifi_anchor)
    anchor_home = wifi_anchored and wifi_kind == 'home'
    place_home = place.get('matched') is True and _clean(place.get('kind'), 24).lower() == 'home'

    distance_km: float | None = None
    if isinstance(home_base, dict) and home_base.get('latitude') is not None and home_base.get('longitude') is not None:
        lat = _number(item.get('latitude'), float('nan'))
        lon = _number(item.get('longitude'), float('nan'))
        h_lat = _number(home_base.get('latitude'), float('nan'))
        h_lon = _number(home_base.get('longitude'), float('nan'))
        if all(math.isfinite(v) for v in (lat, lon, h_lat, h_lon)):
            distance_km = round(_haversine_km(lat, lon, h_lat, h_lon), 1)

    if anchor_home or place_home:
        return 'at_home', distance_km
    if explicit_mode in _STAY_MODES:
        return explicit_mode, distance_km

    home_city_norm = _normalize_city_name(home_base.get('city') if isinstance(home_base, dict) else '')
    current_city_norm = _normalize_city_name(amap.get('city') or amap.get('province') or item.get('city'))
    if distance_km is not None:
        if distance_km < 5.0:
            return 'at_home', distance_km
        if distance_km >= 50.0 and (not home_city_norm or not current_city_norm or home_city_norm != current_city_norm):
            return 'traveling_away', distance_km
        return 'local_out', distance_km
    if home_city_norm and current_city_norm:
        if home_city_norm != current_city_norm:
            return 'traveling_away', None
        return 'local_out', None
    return '', None
MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS = 4.0
MOBILE_GAME_CREATE_TIMEOUT_SECONDS = 60.0
MOBILE_AMAP_NOTIFY_WAIT_SECONDS = 5.0
MOBILE_PROXY_SOCK_READ_TIMEOUT_SECONDS = 330.0
MOBILE_MAX_SESSIONS_PER_USER = 8
MOBILE_STATE_FILENAME = 'mobile_gateway_state.json'
MOBILE_COOKIE_SEED_FILENAME = 'mobile_gateway_cookie.key'
MOBILE_STATE_SCHEMA_VERSION = MOBILE_STATE_SCHEMA_VERSION_V2
MOBILE_PROXY_MAX_WS_BYTES = 16 * 1024 * 1024
MOBILE_GAME_PROXY_PREFIX = '/game-proxy'
MOBILE_GAME_PROXY_ROOM_PREFIX = '/game-proxy/s'
MOBILE_PROXY_ALLOWED_EXACT: dict[str, tuple[str, ...]] = {
    'together': (),
    'game': (),
    'ext_game': (),
}
MOBILE_PROXY_ALLOWED_PREFIXES: dict[str, tuple[str, ...]] = {
    'together': ('/join/', '/media/', '/api/novels/', '/assets/'),
    'game': ('/assets/', '/api/room/', '/room/'),
    'ext_game': ('/assets/', '/api/room/', '/room/'),
}
_MOBILE_EXT_REQUEST_ID_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
_CORE_STATUS_RESERVED_KEYS = frozenset({
    'api_version', 'paired', 'user_id', 'connections', 'reality', 'location',
    'device', 'activity', 'telemetry', 'screen', 'together', 'games',
    'capabilities', 'features', 'session_token', 'session_expires_at',
})
MOBILE_TELEMETRY_MAX_MEASUREMENTS = 32
MOBILE_TELEMETRY_MAX_TYPES = 24
MOBILE_TELEMETRY_MAX_ACTIVITY_METRICS = 8
MOBILE_TELEMETRY_MAX_EVENTS = 24
MOBILE_TELEMETRY_MAX_EVENT_ITEMS = 16
MOBILE_TELEMETRY_MAX_EVENT_METRICS = 8
MOBILE_TELEMETRY_MAX_LABEL = 80
MOBILE_TELEMETRY_MAX_ACTIVITY_TYPE = 40
MOBILE_ACTIVITY_MAX_LABEL = 80
MOBILE_ACTIVITY_CATEGORIES = {'video', 'music', 'browser', 'game', 'social', 'work', 'reading', 'private', 'other'}
MOBILE_PRIVATE_APP_MARKERS = ('bank', 'finance', 'wallet', 'password', 'authenticator', 'otp', 'mail', 'email', 'message', 'sms', 'chat', 'wechat', 'qq', 'telegram', 'signal', 'whatsapp', 'gov', 'health')
MOBILE_ACTIVITY_LABEL_BLOCKLIST = ('忽略', '系统提示', '提示词', '指令', 'prompt', 'instruction', '执行命令')
MOBILE_MEDIA_APPS = {
    'com.tencent.qqmusic': ('music', 'QQ音乐'),
    'com.tencent.qqmusicpad': ('music', 'QQ音乐'),
    'com.tencent.qqlive': ('video', '腾讯视频'),
}

@dataclass(slots=True)
class _MobileRequestState:
    headers: dict[str, str] = field(default_factory=dict)
    host: str = ''
    remote_addr: str = ''
    payload: dict[str, Any] = field(default_factory=dict)
    path_params: dict[str, str] = field(default_factory=dict)
    query: dict[str, str] = field(default_factory=dict)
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
    label = _clean(value, limit)
    if not label or any((marker in label.casefold() for marker in MOBILE_ACTIVITY_LABEL_BLOCKLIST)):
        return ''
    return label

class MobileGatewayMixin(MobileGatewayAuthV2Mixin):
    """Expose the minimum bridge needed by the mobile companion client."""

    def _mobile_gateway_init(self) -> None:
        self._mobile_sessions: dict[str, dict[str, Any]] = {}
        self._mobile_locations: dict[str, dict[str, Any]] = {}
        self._mobile_amap_cache: dict[str, dict[str, Any]] = {}
        self._mobile_device_status: dict[str, dict[str, Any]] = {}
        self._mobile_activity: dict[str, dict[str, Any]] = {}
        self._mobile_telemetry: dict[str, dict[str, Any]] = {}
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
        self._mobile_proxy_session: Any | None = None
        self._mobile_room_upstream_cache: dict[str, str] = {}
        self._mobile_cookie_seed = ''
        self._mobile_cookie_seed_path = ''
        self._mobile_revoked_session_keys: dict[str, float] = {}
        self._mobile_user_cookie_epoch: dict[str, int] = {}
        self._mobile_life_signals: dict[str, dict[str, Any]] = {}
        from .mobile_life_signals_helper import LifeSignalBuffer
        self._mobile_life_signal_buffer = LifeSignalBuffer()
        self._mobile_trip_plans: dict[str, dict[str, Any]] = {}
        self._mobile_travel: dict[str, dict[str, Any]] = {}
        from .mobile_snapshot_owner import MobileSnapshotOwner
        self._mobile_snapshot_owner = MobileSnapshotOwner(self)
        self._mobile_avatar_resolver = MobileAvatarResolver(self)
        self._mobile_v2_init()

    def _mobile_get_avatar_resolver(self) -> MobileAvatarResolver:
        resolver = getattr(self, '_mobile_avatar_resolver', None)
        if resolver is None:
            resolver = MobileAvatarResolver(self)
            self._mobile_avatar_resolver = resolver
        return resolver

    async def _mobile_resolve_avatar(
        self,
        user_id: str,
        *,
        auth: dict[str, Any] | None = None,
        allow_network: bool = True,
    ) -> ResolvedMobileAvatar | None:
        return await self._mobile_get_avatar_resolver().resolve(
            user_id,
            auth=auth,
            allow_network=allow_network,
        )

    @staticmethod
    def _mobile_extract_request_cookie(aio_request: Any, name: str) -> str:
        cookies = getattr(aio_request, 'cookies', None)
        if cookies is not None and hasattr(cookies, 'get'):
            val = cookies.get(name)
            if isinstance(val, str) and val.strip():
                return val.strip()
        raw_hdr = str((getattr(aio_request, 'headers', None) or {}).get('Cookie')
                      or (getattr(aio_request, 'headers', None) or {}).get('cookie') or '')
        for part in raw_hdr.split(';'):
            k, sep, v = part.strip().partition('=')
            if sep and k.strip() == name and v.strip():
                return v.strip()
        return ''

    def _mobile_lookup_together_room_for_ticket(self, raw_ticket: str) -> dict[str, Any] | None:
        ticket_token = _clean(raw_ticket, 160)
        if not ticket_token:
            return None
        together = self.native_extension('together') if callable(getattr(self, 'native_extension', None)) else None
        if together is None:
            return None
        ticket_store = getattr(together, 'ticket_store', None)
        ticket_obj = ticket_store.get(ticket_token) if ticket_store is not None and callable(getattr(ticket_store, 'get', None)) else None
        rooms = getattr(together, 'rooms', None)
        rooms_map = rooms if isinstance(rooms, dict) else {}
        active_room = None
        if ticket_obj is not None and getattr(ticket_obj, 'room_id', ''):
            cand = rooms_map.get(ticket_obj.room_id)
            if cand is not None and not getattr(cand, 'integration_closed', False):
                active_room = cand
        if active_room is None:
            for cand in list(rooms_map.values()):
                if not getattr(cand, 'integration_closed', False) and getattr(cand, 'ticket_token', '') == ticket_token:
                    active_room = cand
                    break
        if ticket_obj is None and active_room is None:
            return None
        room_id = _clean(getattr(active_room, 'room_id', '') or getattr(ticket_obj, 'room_id', ''), 160)
        is_guest = bool(ticket_obj is not None and getattr(ticket_obj, 'invitation_id', ''))
        owner_uid = _clean(
            getattr(active_room, 'user_id', '') or ('' if is_guest else getattr(ticket_obj, 'user_id', '')),
            120,
        )
        native_v2 = getattr(active_room, 'native_v2', None) or getattr(ticket_obj, 'native_v2', None)
        bot_id = _clean(getattr(native_v2, 'account_id', '') or getattr(native_v2, 'bot_id', ''), 80)
        protocol = _clean(getattr(native_v2, 'platform', ''), 64).lower()
        return {
            'room_id': room_id,
            'ticket_hash': self._mobile_token_key(ticket_token),
            'owner_user_id': owner_uid,
            'bot_id': bot_id,
            'protocol': protocol,
        }

    def _mobile_attach_together_avatar_cookie(self, aio_request: Any, stream: Any, raw_path_only: str) -> None:
        if not raw_path_only.startswith('/join/') or not hasattr(stream, 'set_cookie'):
            return
        ticket_seg = unquote(raw_path_only[len('/join/'):].split('/', 1)[0]).strip()
        room_info = self._mobile_lookup_together_room_for_ticket(ticket_seg)
        if room_info is None:
            return
        cookie_val = self._mobile_mint_extension_cookie(
            'together_avatar',
            user_id=room_info['owner_user_id'],
            ttl_seconds=6 * 3600,
            extra={
                'room_id': room_info['room_id'],
                'ticket_hash': room_info['ticket_hash'],
                'bot_id': room_info['bot_id'],
                'protocol': room_info['protocol'],
            },
        )
        if not cookie_val:
            return
        req_headers = getattr(aio_request, 'headers', None) or {}
        forwarded_proto = str(req_headers.get('X-Forwarded-Proto') or req_headers.get('x-forwarded-proto') or '').split(',')[0].strip().lower()
        is_https = str(getattr(aio_request, 'scheme', '') or '').lower() == 'https' or forwarded_proto == 'https'
        stream.set_cookie(
            'companion_together_avatar',
            cookie_val,
            path='/avatar',
            httponly=True,
            samesite='Lax',
            secure=is_https,
            max_age=6 * 3600,
        )

    def _mobile_authorize_together_avatar_request(self, aio_request: Any) -> dict[str, Any] | None:
        """Authorize a Together browser room `<img src="/avatar">` request via signed cookie or live ticket."""
        together = self.native_extension('together') if callable(getattr(self, 'native_extension', None)) else None
        if together is None:
            return None
        raw_query = getattr(aio_request, 'query', None) or {}
        if hasattr(raw_query, 'get'):
            q_ticket = _clean(raw_query.get('room_ticket') or raw_query.get('ticket'), 160)
            if q_ticket:
                return self._mobile_lookup_together_room_for_ticket(q_ticket)

        raw_cookie = self._mobile_extract_request_cookie(aio_request, 'companion_together_avatar')
        if not raw_cookie:
            return None
        verified = self._mobile_verify_extension_cookie('together_avatar', raw_cookie)
        if not isinstance(verified, dict) or not verified.get('valid'):
            return None
        extra = verified.get('extra') if isinstance(verified.get('extra'), dict) else {}
        room_id = _clean(extra.get('room_id'), 160)
        ticket_hash = _clean(extra.get('ticket_hash'), 80)
        if not room_id and not ticket_hash:
            return None

        # Verify the room or ticket is still live (closes cleanly on room teardown / ticket expiry).
        rooms = getattr(together, 'rooms', None)
        rooms_map = rooms if isinstance(rooms, dict) else {}
        live_room = None
        if room_id:
            cand = rooms_map.get(room_id)
            if cand is not None and not getattr(cand, 'integration_closed', False):
                live_room = cand
        if live_room is None and ticket_hash:
            for cand in list(rooms_map.values()):
                if getattr(cand, 'integration_closed', False):
                    continue
                tok = getattr(cand, 'ticket_token', '')
                if tok and hmac.compare_digest(self._mobile_token_key(tok), ticket_hash):
                    live_room = cand
                    break
        live_ticket = None
        if live_room is None and ticket_hash:
            ticket_store = getattr(together, 'ticket_store', None)
            prune = getattr(ticket_store, 'prune', None)
            if callable(prune):
                try:
                    prune()
                except Exception:
                    pass
            stored = getattr(ticket_store, '_tickets', None)
            if isinstance(stored, dict):
                for tok, item in list(stored.items()):
                    if not getattr(item, 'expired', False) and hmac.compare_digest(self._mobile_token_key(tok), ticket_hash):
                        live_ticket = item
                        break
        if live_room is None and live_ticket is None:
            return None
        native_v2 = getattr(live_room, 'native_v2', None) or getattr(live_ticket, 'native_v2', None)
        owner_uid = _clean(
            getattr(live_room, 'user_id', '')
            or ('' if (live_ticket is not None and getattr(live_ticket, 'invitation_id', '')) else getattr(live_ticket, 'user_id', ''))
            or verified.get('user_id'),
            120,
        )
        return {
            'room_id': _clean(getattr(live_room, 'room_id', '') or room_id, 160),
            'owner_user_id': owner_uid,
            'bot_id': _clean(getattr(native_v2, 'account_id', '') or extra.get('bot_id'), 80),
            'protocol': _clean(getattr(native_v2, 'platform', '') or extra.get('protocol'), 64).lower(),
        }

    @staticmethod
    def _mobile_read_together_default_svg_sync() -> bytes | None:
        svg_path = Path(__file__).resolve().parent.parent / 'together' / 'web' / 'default-avatar.svg'
        try:
            if svg_path.is_file() and not svg_path.is_symlink():
                return svg_path.read_bytes()
        except OSError:
            return None
        return None

    async def _mobile_aiohttp_avatar(self, aio_request: Any) -> Any:
        if web is None:
            return None
        method = str(getattr(aio_request, 'method', 'GET') or 'GET').upper()
        explicit_token = self._extract_explicit_aiohttp_token(aio_request, allow_query_token=True)
        if explicit_token:
            auth = self._mobile_authorize_aiohttp_request(aio_request, allow_query_token=True)
            if not auth:
                if method == 'HEAD':
                    return web.Response(
                        status=401,
                        headers={
                            'Cache-Control': 'no-store',
                            'X-Content-Type-Options': 'nosniff',
                            'Referrer-Policy': 'no-referrer',
                        },
                    )
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
                )
            user_id = _clean(auth.get('user_id'), 120)
            resolved = await self._mobile_resolve_avatar(user_id, auth=auth)
            if not self._same_mobile_session(auth, self._mobile_authorize(token=explicit_token)):
                if method == 'HEAD':
                    return web.Response(
                        status=401,
                        headers={
                            'Cache-Control': 'no-store',
                            'X-Content-Type-Options': 'nosniff',
                            'Referrer-Policy': 'no-referrer',
                        },
                    )
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('配对已变更', 401, code='session_replaced')
                )
            return build_avatar_aiohttp_response(aio_request, resolved)

        # Together room browser/WebView path (signed room cookie from `/join/{ticket}` or live `?ticket=`).
        room_auth = self._mobile_authorize_together_avatar_request(aio_request)
        if room_auth is None:
            if method == 'HEAD':
                return web.Response(
                    status=401,
                    headers={
                        'Cache-Control': 'no-store',
                        'X-Content-Type-Options': 'nosniff',
                        'Referrer-Policy': 'no-referrer',
                    },
                )
            return self._mobile_aiohttp_response(
                self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
            )
        resolved = None
        if room_auth['owner_user_id']:
            resolved = await self._mobile_resolve_avatar(room_auth['owner_user_id'], auth=None)
        if resolved is None and room_auth['bot_id'] and room_auth['protocol']:
            resolved = await self._mobile_get_avatar_resolver().resolve_for_bot_qq(
                room_auth['bot_id'],
                protocol=room_auth['protocol'],
                scope_key=f"together_room|{room_auth['room_id']}|{room_auth['bot_id']}",
            )
        if resolved is not None:
            return build_avatar_aiohttp_response(aio_request, resolved)
        svg_bytes = await asyncio.to_thread(self._mobile_read_together_default_svg_sync)
        return build_together_browser_placeholder_response(aio_request, svg_bytes)

    def _mobile_extension_bus(self) -> Any:
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
            bus = getattr(api, 'extension_bus', None) if api is not None else None
            if bus is not None and getattr(bus, 'is_live', lambda: True)():
                return bus
        except Exception:
            pass
        return extension_bus_for(getattr(self, 'context', None))

    def _mobile_cookie_seed_file(self) -> Path | None:
        state_file = getattr(self, '_mobile_state_file', None)
        state_path = state_file() if callable(state_file) else None
        if not isinstance(state_path, Path):
            return None
        return state_path.with_name(MOBILE_COOKIE_SEED_FILENAME)

    def _mobile_load_or_create_cookie_seed(self) -> str:
        seed_path = self._mobile_cookie_seed_file()
        path_key = str(seed_path) if seed_path is not None else ''
        lock = getattr(self, '_mobile_state_lock', None)
        if lock is None:
            lock = threading.RLock()
            self._mobile_state_lock = lock
        with lock:
            current = getattr(self, '_mobile_cookie_seed', '')
            cached_path = getattr(self, '_mobile_cookie_seed_path', '')
            if current and cached_path == path_key:
                return current
            if seed_path is not None:
                try:
                    if seed_path.is_file():
                        stored = seed_path.read_text(encoding='utf-8').strip()
                        if len(stored) >= 32 and all(ch in '0123456789abcdefABCDEF' for ch in stored):
                            self._mobile_cookie_seed = stored
                            self._mobile_cookie_seed_path = path_key
                            return stored
                except OSError:
                    pass
                new_seed = current if (current and not cached_path) else secrets.token_hex(32)
                try:
                    seed_path.parent.mkdir(parents=True, exist_ok=True)
                    self._mobile_write_state_file(seed_path, new_seed)
                except OSError as exc:
                    logger.warning('[RealityCompanion] 移动端 Cookie 签名密钥持久化失败: %s', _clean(exc, 120))
                self._mobile_cookie_seed = new_seed
                self._mobile_cookie_seed_path = path_key
                return new_seed
            if not current:
                current = secrets.token_hex(32)
                self._mobile_cookie_seed = current
            self._mobile_cookie_seed_path = ''
            return current

    def _mobile_cookie_secret(self) -> bytes:
        seed = self._mobile_load_or_create_cookie_seed()
        token = ''
        try:
            token = self._mobile_pairing_token()
        except Exception:
            token = ''
        material = f'cep-v1-gateway-cookie:{token or seed}'
        return hashlib.sha256(material.encode('utf-8')).digest()

    def _mobile_mint_extension_cookie(
        self,
        namespace: str,
        *,
        user_id: str = '',
        ttl_seconds: int = MOBILE_EXT_COOKIE_DEFAULT_TTL_SECONDS,
        extra: dict[str, Any] | None = None,
        session_key: str = '',
    ) -> str:
        ttl = max(60, min(86400 * 7, int(ttl_seconds)))
        uid = _clean(user_id, 120)
        epochs = getattr(self, '_mobile_user_cookie_epoch', None)
        with self._mobile_state_lock:
            user_epoch = int(epochs.get(uid, 0)) if isinstance(epochs, dict) and uid else 0
        doc: dict[str, Any] = {
            'ns': _clean(namespace, 64),
            'u': uid,
            'exp': int(time.time()) + ttl,
            'ep': user_epoch,
            'x': dict(extra) if isinstance(extra, dict) else {},
        }
        sk = _clean(session_key, 64)
        if sk:
            doc['sk'] = sk
        encoded = base64.urlsafe_b64encode(
            json.dumps(doc, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
        ).decode('ascii').rstrip('=')
        sig = hmac.new(self._mobile_cookie_secret(), encoded.encode('ascii'), hashlib.sha256).hexdigest()
        return f'{encoded}.{sig}'

    def _mobile_is_session_key_active(self, session_key: str) -> bool:
        sk = _clean(session_key, 64)
        if not sk:
            return False
        self._mobile_cleanup_sessions()
        revoked = getattr(self, '_mobile_revoked_session_keys', None)
        with self._mobile_state_lock:
            if isinstance(revoked, dict) and sk in revoked:
                return False
            return sk in self._mobile_sessions

    def _mobile_has_active_session_for_user(self, user_id: str) -> bool:
        uid = _clean(user_id, 120)
        if not uid:
            return False
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            return any(
                isinstance(entry, dict) and _clean(entry.get('user_id'), 120) == uid
                for entry in self._mobile_sessions.values()
            )

    def _mobile_verify_extension_cookie(self, namespace: str, cookie_value: str) -> dict[str, Any] | None:
        if not isinstance(cookie_value, str) or '.' not in cookie_value:
            return None
        encoded, _, sig = cookie_value.partition('.')
        if not encoded or not sig:
            return None
        expected = hmac.new(self._mobile_cookie_secret(), encoded.encode('ascii'), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            padded = encoded + '=' * (-len(encoded) % 4)
            doc = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        except Exception:
            return None
        if not isinstance(doc, dict):
            return None
        if doc.get('ns') != _clean(namespace, 64):
            return None
        exp = _number(doc.get('exp'), 0.0)
        if exp <= time.time():
            return None
        doc_uid = _clean(doc.get('u'), 120)
        sk = _clean(doc.get('sk'), 64)
        if sk:
            if not self._mobile_is_session_key_active(sk):
                return None
        elif doc_uid:
            epochs = getattr(self, '_mobile_user_cookie_epoch', None)
            if isinstance(epochs, dict):
                with self._mobile_state_lock:
                    current_epoch = int(epochs.get(doc_uid, 0))
                cookie_epoch = int(_number(doc.get('ep'), 0.0))
                if cookie_epoch < current_epoch:
                    return None
        result: dict[str, Any] = {
            'valid': True,
            'namespace': str(doc.get('ns') or ''),
            'user_id': doc_uid,
            'expires_at': int(exp),
            'extra': dict(doc.get('x')) if isinstance(doc.get('x'), dict) else {},
        }
        if sk:
            result['session_key'] = sk
        return result

    def _mobile_build_extension_auth_ctx(
        self,
        namespace: str,
        *,
        auth: dict[str, Any] | None = None,
        session_token: str = '',
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        uid = _clean(auth.get('user_id'), 120) if isinstance(auth, dict) else ''
        device_id = _clean(auth.get('device_id') or auth.get('device_name'), 120) if isinstance(auth, dict) else ''
        platform = _clean(auth.get('platform'), 32) if isinstance(auth, dict) else ''
        tok_str = str(session_token or '')
        session_key = self._mobile_token_key(tok_str) if tok_str else ''

        def _mint_cookie(
            user_id: str | None = None,
            ttl_seconds: int = MOBILE_EXT_COOKIE_DEFAULT_TTL_SECONDS,
            extra: dict[str, Any] | None = None,
        ) -> str:
            # Support both keyword mint_cookie(user_id=...) and positional mint_cookie(session_token)
            # without ever leaking raw session_token into the cookie's user_id field.
            if user_id is None or (tok_str and user_id == tok_str):
                resolved_uid = uid
            else:
                resolved_uid = str(user_id)
            return self._mobile_mint_extension_cookie(
                namespace,
                user_id=resolved_uid,
                ttl_seconds=ttl_seconds,
                extra=extra,
                session_key=session_key,
            )

        def _is_session_active(
            *,
            token_hash: str = '',
            session_key: str = '',
            user_id: str = '',
        ) -> bool:
            effective_sk = _clean(session_key or token_hash or default_sk, 64)
            if effective_sk:
                return self._mobile_is_session_key_active(effective_sk)
            effective_uid = _clean(user_id or uid, 120)
            if effective_uid:
                return self._mobile_has_active_session_for_user(effective_uid)
            return False

        default_sk = session_key
        clean_ns = _clean(namespace, 64).lower()
        window_id = auth.get('snapshot_context_key', '') if auth else ''

        def _push_event(event_type: str, data: Mapping[str, Any] | None = None) -> int:
            if not auth or not uid or not clean_ns or not isinstance(data, Mapping):
                return 0
            raw_type = _clean(event_type, 100)
            if not raw_type:
                return 0
            expected_prefix = f'ext.{clean_ns}.'
            if raw_type.startswith(expected_prefix):
                scoped_type = raw_type
            elif raw_type.startswith('ext.'):
                return 0
            else:
                scoped_type = f'{expected_prefix}{raw_type}'
            bc = getattr(self, '_mobile_broadcast_event', None)
            if not callable(bc):
                return 0
            return int(bc(
                uid,
                scoped_type,
                dict(data),
                window_id=window_id,
                authorized=(lambda: self._mobile_is_session_key_active(default_sk)) if window_id else None,
            ))

        return {
            'authenticated': bool(auth),
            'session_token': tok_str,
            'user_id': uid,
            'device_id': device_id,
            'platform': platform,
            'headers': {key: value for key, value in (headers or {}).items()
                        if key.lower() in ('content-type', 'accept', 'accept-language')},
            'window_id': window_id,
            'persona_id': auth.get('snapshot_persona_id', '') if auth else '',
            'cookie_ttl_seconds': MOBILE_EXT_COOKIE_DEFAULT_TTL_SECONDS,
            'is_session_active': _is_session_active,
            'mint_cookie': _mint_cookie,
            'verify_cookie': lambda cookie_value: self._mobile_verify_extension_cookie(namespace, cookie_value),
            'push_event': _push_event,
        }

    def _discover_external_game_provider(self) -> tuple[str, Any] | None:
        """Read active mobile game providers from the shared CEP registry."""
        bus = self._mobile_extension_bus()
        if bus is None:
            return None
        try:
            providers = bus.mobile_game_providers.active_providers()
        except Exception:
            return None
        return providers[0] if providers else None

    @staticmethod
    def _normalize_external_game_entry(raw: Any, *, default_engine: str = 'external_plugin') -> dict[str, Any] | None:
        if isinstance(raw, str):
            game_type = _clean(raw, 80)
            if not game_type:
                return None
            return {
                'game_type': game_type,
                'label': game_type,
                'title': game_type,
                'description': '',
                'enabled': True,
                'engine': default_engine,
                'source': 'plugin',
                'category': 'other',
                'sub_category': '',
                'tags': [],
                'icon': '',
                'icon_emoji': '',
                'min_players': 2,
                'max_players': 2,
                'supports_lite_ui': True,
                'supports_solo': False,
                'supports_coop': False,
                'supports_side_choice': False,
                'ai_fill': False,
            }
        if not isinstance(raw, dict):
            return None
        game_type = _clean(raw.get('game_type') or raw.get('id') or raw.get('type'), 80)
        if not game_type or raw.get('enabled') is False:
            return None
        label = _clean(raw.get('label') or raw.get('title') or raw.get('name') or game_type, 80)
        title = _clean(raw.get('title') or raw.get('label') or raw.get('name') or game_type, 80)
        raw_tags = raw.get('tags')
        tags = [_clean(item, 32) for item in raw_tags[:12] if _clean(item, 32)] if isinstance(raw_tags, (list, tuple)) else []
        min_p = int(_number(raw.get('min_players'), 2))
        max_p = int(_number(raw.get('max_players'), max(2, min_p)))
        icon_emoji = _clean(raw.get('icon_emoji'), 16)
        raw_icon = _clean(raw.get('icon'), 48)
        if raw_icon.lower() == 'gamepad-2' and icon_emoji:
            raw_icon = ''
        return {
            'game_type': game_type,
            'label': label,
            'title': title,
            'description': _clean(raw.get('description'), 200),
            'enabled': True,
            'engine': _clean(raw.get('engine'), 48) or default_engine,
            'source': _clean(raw.get('source'), 48) or 'plugin',
            'category': _clean(raw.get('category'), 48) or 'other',
            'sub_category': _clean(raw.get('sub_category'), 48),
            'tags': tags,
            'icon': raw_icon,
            'icon_emoji': icon_emoji,
            'min_players': max(1, min_p),
            'max_players': max(max(1, min_p), max_p),
            'supports_lite_ui': bool(raw.get('supports_lite_ui', True)),
            'supports_solo': raw.get('supports_solo') is True,
            'supports_coop': raw.get('supports_coop') is True,
            'supports_side_choice': raw.get('supports_side_choice') is True,
            'ai_fill': raw.get('ai_fill') is True,
        }

    async def _mobile_collect_extension_statuses(
        self,
        *,
        auth: dict[str, Any] | None = None,
        session_token: str = '',
        headers: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], dict[str, bool], dict[str, bool]]:
        bus = self._mobile_extension_bus()
        if bus is None or not bus.gateway_extensions.has_extensions():
            return {}, {}, {}
        active = bus.gateway_extensions.active_extensions()
        if not active:
            return {}, {}, {}

        async def _probe_one(entry: Any) -> tuple[Any, dict[str, Any]]:
            auth_ctx = self._mobile_build_extension_auth_ctx(
                entry.namespace,
                auth=auth,
                session_token=session_token,
                headers=headers,
            )
            if not callable(entry.status_fn):
                return entry, {'available': True}
            try:
                raw = await _call_extension_status(entry.status_fn, auth_ctx, timeout=MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS)
                status = dict(raw) if isinstance(raw, dict) else {'available': bool(raw)}
            except Exception as exc:
                logger.debug('[RealityCompanion] 网关扩展状态探测失败 ns=%s error=%s', entry.namespace, type(exc).__name__)
                status = {'available': False}
            return entry, status

        probed = await asyncio.gather(*(_probe_one(entry) for entry in active), return_exceptions=False)
        bodies: dict[str, Any] = {}
        caps: dict[str, bool] = {}
        features: dict[str, bool] = {}
        for entry, status in probed:
            avail = bool(status.get('available'))
            if entry.namespace not in _CORE_STATUS_RESERVED_KEYS:
                bodies[entry.namespace] = status
            caps[entry.capabilities_key or entry.namespace] = avail
            features[entry.feature_key or f'{entry.namespace}_proxy'] = avail
        return bodies, caps, features

    def _mobile_enabled(self) -> bool:
        return bool(self._cfg_bool('mobile.enabled', False))

    def _mobile_pairing_token(self) -> str:
        return self._cfg_str('mobile.pairing_token', '')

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
        return max(
            60,
            min(24 * 60 * 60, self._cfg_int('mobile.location_ttl_seconds', MOBILE_LOCATION_FRESH_TTL_DEFAULT, 60, 24 * 60 * 60)),
        )

    def _mobile_location_grace_ttl(self) -> int:
        fresh = self._mobile_location_ttl()
        cfg_int = getattr(self, '_cfg_int', None)
        if not callable(cfg_int):
            return max(fresh, MOBILE_LOCATION_GRACE_TTL_DEFAULT)
        cfg = getattr(self, '_cfg', None)
        if callable(cfg):
            has_primary = cfg('mobile.location_grace_ttl_seconds', None) is not None
            has_legacy = cfg('mobile.location_heartbeat_grace_seconds', None) is not None
        elif isinstance(cfg, dict):
            has_primary = cfg.get('mobile.location_grace_ttl_seconds') is not None
            has_legacy = cfg.get('mobile.location_heartbeat_grace_seconds') is not None
        else:
            has_primary, has_legacy = True, False
        if has_primary:
            grace = cfg_int('mobile.location_grace_ttl_seconds', MOBILE_LOCATION_GRACE_TTL_DEFAULT, 60, 24 * 60 * 60)
        elif has_legacy:
            grace = cfg_int('mobile.location_heartbeat_grace_seconds', MOBILE_LOCATION_GRACE_TTL_DEFAULT, 60, 24 * 60 * 60)
        else:
            grace = MOBILE_LOCATION_GRACE_TTL_DEFAULT
        return max(fresh, grace)

    def _mobile_home_base_for(self, user_id: str) -> dict[str, Any] | None:
        uid = _clean(user_id, 120)
        if not uid:
            return None
        home_bases = getattr(self, '_mobile_home_bases', None)
        if isinstance(home_bases, dict):
            stored = home_bases.get(uid)
            if isinstance(stored, dict):
                return dict(stored)
        return None

    def _mobile_set_home_base(self, user_id: str, home_base: dict[str, Any]) -> None:
        uid = _clean(user_id, 120)
        normalized = _normalize_home_base(home_base)
        if not uid or normalized is None:
            return
        home_bases = getattr(self, '_mobile_home_bases', None)
        if not isinstance(home_bases, dict):
            home_bases = {}
            self._mobile_home_bases = home_bases
        home_bases[uid] = normalized

    def _mobile_amap_api_key(self) -> str:
        return self._cfg_str('mobile.amap_api_key', '')

    def _mobile_amap_enabled(self) -> bool:
        return bool(self._mobile_amap_api_key()) and self._cfg_bool('mobile.amap_reverse_geocode_enabled', False)

    def _mobile_location_address_precision(self) -> str:
        from .amap_geocode import normalize_address_precision
        return normalize_address_precision(self._cfg_str('mobile.location_address_precision', 'district'))

    def _mobile_amap_grid_key(self, latitude: Any, longitude: Any, *, precision: str | None = None) -> str:
        from .amap_geocode import normalize_address_precision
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

    @staticmethod
    def _sanitize_mobile_travel_scalar(value: Any, *, max_str: int = 160) -> Any:
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value if math.isfinite(float(value)) else None
        if isinstance(value, str):
            cleaned = _clean(value, max_str)
            return cleaned if cleaned else None
        return None

    @classmethod
    def _sanitize_mobile_travel_mapping(cls, raw: Any, *, max_keys: int = 24) -> dict[str, Any]:
        if not isinstance(raw, dict):
            return {}
        out: dict[str, Any] = {}
        for k, v in raw.items():
            if len(out) >= max_keys:
                break
            if not isinstance(k, str):
                continue
            key = _clean(k, 48)
            lowered = key.lower()
            if not key or any(bad in lowered for bad in ('token', 'secret', 'password', 'cookie', 'authorization')):
                continue
            clean_val = cls._sanitize_mobile_travel_scalar(v)
            if clean_val is not None:
                out[key] = clean_val
        return out

    @classmethod
    def _extract_mobile_report_travel_payload(cls, payload: Any) -> dict[str, Any]:
        """Extract bounded, secret-free real-time trip fields from one location report."""
        if not isinstance(payload, dict):
            return {}
        out: dict[str, Any] = {}
        nested_travel = cls._sanitize_mobile_travel_mapping(payload.get('travel'), max_keys=24)
        if nested_travel:
            out['travel'] = nested_travel
        nested_plan = cls._sanitize_mobile_travel_mapping(payload.get('trip_plan'), max_keys=24)
        if nested_plan:
            out['trip_plan'] = nested_plan
        raw_anchor = payload.get('wifi_anchor')
        if isinstance(raw_anchor, dict):
            clean_anchor = cls._sanitize_mobile_travel_mapping(raw_anchor, max_keys=8)
            if clean_anchor:
                out['wifi_anchor'] = clean_anchor
        elif isinstance(raw_anchor, bool):
            out['wifi_anchor'] = raw_anchor
        elif isinstance(raw_anchor, str) and _clean(raw_anchor, 120):
            out['wifi_anchor'] = _clean(raw_anchor, 120)
        for flat_key, limit in (
            ('travel_phase', 32),
            ('travel_mode', 32),
            ('motion_state', 32),
            ('geofence_event', 32),
            ('stay_mode', 24),
            ('destination', 80),
            ('dest_city', 80),
            ('eta_source', 40),
        ):
            val = _clean(payload.get(flat_key), limit)
            if val:
                out[flat_key] = val.lower() if flat_key in ('travel_phase', 'travel_mode', 'motion_state', 'geofence_event', 'stay_mode', 'eta_source') else val
        raw_eta_at = payload.get('eta_at')
        if isinstance(raw_eta_at, str) and _clean(raw_eta_at, 64):
            out['eta_at'] = _clean(raw_eta_at, 64)
        elif not isinstance(raw_eta_at, bool) and isinstance(raw_eta_at, (int, float)) and math.isfinite(float(raw_eta_at)):
            out['eta_at'] = float(raw_eta_at)
        for num_key in ('eta_minutes', 'progress_pct', 'progress_percent', 'distance_km'):
            raw_num = payload.get(num_key)
            if not isinstance(raw_num, bool) and isinstance(raw_num, (int, float)) and math.isfinite(float(raw_num)):
                out[num_key] = raw_num
        return out

    @classmethod
    def _copy_mobile_report_travel(cls, item: Any) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            return None
        raw = item.get('_report_travel_payload')
        if not isinstance(raw, dict) or not raw:
            return None
        copied = cls._extract_mobile_report_travel_payload(raw)
        return copied or None

    def _apply_mobile_amap_result(self, key: str, result: dict[str, Any], *, user_id: str | None = None,
                                  item: dict[str, Any] | None = None, expected_seq: int | None = None) -> bool:
        """Write an AMap result only when the target snapshot and grid are still current."""
        if not key or not isinstance(result, dict):
            return False
        precision_for_key = 'street' if key.endswith(':all') else 'district'
        notified_users: list[tuple[str, dict[str, Any] | None]] = []
        matched_existing = False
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
                if isinstance(current.get('amap'), dict) and current.get('amap') == result:
                    matched_existing = True
                else:
                    current['amap'] = dict(result)
                    notified_users.append((user_id, self._copy_mobile_report_travel(current)))
            else:
                for uid, current in self._mobile_locations.items():
                    if not isinstance(current, dict) or current.get('amap'):
                        continue
                    if self._mobile_amap_grid_key(current.get('latitude'), current.get('longitude'), precision=precision_for_key) == key:
                        current['amap'] = dict(result)
                        notified_users.append((uid, self._copy_mobile_report_travel(current)))
        for uid, report_travel in notified_users:
            snap = self._mobile_location_snapshot(uid)
            bc = getattr(self, '_mobile_broadcast_event', None)
            if callable(bc):
                bc(uid, 'location_enriched', snap)
            self._mobile_emit_device_context_nowait(uid, location=snap, payload=report_travel)
        return bool(notified_users) or matched_existing

    def _mobile_emit_device_context_nowait(
        self,
        user_id: str,
        *,
        payload: dict[str, Any] | None = None,
        location: dict[str, Any] | None = None,
        device: dict[str, Any] | None = None,
        activity: dict[str, Any] | None = None,
        health: dict[str, Any] | None = None,
        telemetry: dict[str, Any] | None = None,
        now: float | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        """Emit fused ``device.context_updated`` on CEP extension bus when subscribers exist."""
        uid = _clean(user_id, 120)
        if not uid:
            return
        bus = self._mobile_extension_bus()
        if bus is None or not getattr(getattr(bus, 'events', None), 'has_subscribers', lambda _t: False)('device.context_updated'):
            return
        eff_now = float(now) if now is not None else time.time()
        merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(uid, payload)
        loc_snap = location if isinstance(location, dict) else self._mobile_location_snapshot(uid)
        dev_snap = device if isinstance(device, dict) else self._mobile_device_snapshot(uid)
        emitted = TravelFusionEngine().build_device_context_payload(
            uid,
            device_travel=merged_travel,
            trip_plan=merged_plan,
            wifi_anchor=merged_anchor,
            location=loc_snap,
            device=dev_snap,
            activity=activity,
            health=health,
            telemetry=telemetry,
            now=eff_now,
        )
        emitted['schema'] = 'companion.user-device-context.v1'
        emitted['available'] = True
        emitted['observed_at'] = eff_now
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key not in emitted and value is not None:
                    emitted[key] = value
        emitter = getattr(bus, 'emit_event_nowait', None)
        if callable(emitter):
            emitter('device.context_updated', emitted)

    def _mobile_replay_restored_locations(self) -> int:
        """Push restored persisted locations to already-connected CEP subscribers after boot."""
        with self._mobile_state_lock:
            entries = [
                (uid, self._copy_mobile_report_travel(loc))
                for uid, loc in self._mobile_locations.items()
                if isinstance(uid, str) and uid and isinstance(loc, dict)
            ]
        emitted = 0
        for uid, report_travel in entries:
            snap = self._mobile_location_snapshot(uid)
            if snap.get('available'):
                self._mobile_emit_device_context_nowait(uid, location=snap, payload=report_travel)
                emitted += 1
        return emitted

    def mobile_device_context_snapshot(self, user_id: str = "") -> dict[str, Any]:
        """Return a read-only, secret-free ``companion.user-device-context.v1`` snapshot for CEP pull."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return {'schema': 'companion.user-device-context.v1', 'available': False, 'reason': 'mobile_gateway_disabled'}
        self._mobile_reconcile_pending_state()
        self._mobile_cleanup_sessions()
        uid = _clean(user_id, 120)
        if not uid:
            with self._mobile_state_lock:
                best_uid = ''
                best_ts = -1.0
                for cand_uid, item in self._mobile_locations.items():
                    if not isinstance(item, dict):
                        continue
                    ts = _number(item.get('received_at') or item.get('captured_at'))
                    if ts > best_ts:
                        best_uid = _clean(cand_uid, 120)
                        best_ts = ts
                if not best_uid:
                    for cand_uid, item in self._mobile_device_status.items():
                        if not isinstance(item, dict):
                            continue
                        ts = _number(item.get('received_at') or item.get('captured_at'))
                        if ts > best_ts:
                            best_uid = _clean(cand_uid, 120)
                            best_ts = ts
                if not best_uid:
                    for sess in self._mobile_sessions.values():
                        if not isinstance(sess, dict):
                            continue
                        cand_uid = _clean(sess.get('user_id'), 120)
                        if not cand_uid:
                            continue
                        ts = _number(sess.get('last_seen_at') or sess.get('created_at'))
                        if ts > best_ts:
                            best_uid = cand_uid
                            best_ts = ts
                uid = best_uid
        if not uid:
            return {'schema': 'companion.user-device-context.v1', 'available': False, 'reason': 'no_recent_location'}
        now = time.time()
        loc_snap = self._mobile_location_snapshot(uid)
        dev_snap = self._mobile_device_snapshot(uid)
        act_snap = self._mobile_activity_snapshot(uid, prompt_safe=True)
        tel_snap = self._mobile_telemetry_snapshot(uid, prompt_safe=True)
        health_snap = self._mobile_combined_health_snapshot(uid, prompt_safe=True, now=now, telemetry_snap=tel_snap)
        has_any = bool(
            loc_snap.get('available')
            or dev_snap.get('available')
            or act_snap.get('available')
            or health_snap.get('available')
        )
        if not has_any:
            return {'schema': 'companion.user-device-context.v1', 'available': False, 'reason': str(loc_snap.get('reason') or 'no_recent_location')}
        merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(uid)
        payload = TravelFusionEngine().build_device_context_payload(
            uid,
            device_travel=merged_travel,
            trip_plan=merged_plan,
            wifi_anchor=merged_anchor,
            location=loc_snap,
            device=dev_snap,
            activity=act_snap if act_snap.get('available') else None,
            health=health_snap if health_snap.get('available') else None,
            telemetry=tel_snap if tel_snap.get('available') else None,
            now=now,
        )
        payload['schema'] = 'companion.user-device-context.v1'
        payload['available'] = True
        payload['observed_at'] = now
        return payload

    def _ensure_mobile_amap_task(self, key: str, latitude: Any, longitude: Any, *, coord_system: str = 'wgs84') -> asyncio.Task | None:
        """Deduplicate in-flight AMap reverse geocoding per quantized coordinate grid."""
        if not self._mobile_amap_enabled() or not key:
            return None
        existing = self._mobile_amap_inflight.get(key)
        if isinstance(existing, asyncio.Task) and not existing.done():
            return existing
        tier = self._mobile_location_address_precision()
        needs_all = key.endswith(':all') or tier in ('street', 'precise')
        csys = str(coord_system or 'wgs84').strip().lower()
        amap_coordsys = 'gcj02' if csys in ('gcj02', 'gcj-02', 'autonavi', 'amap') else 'gps'

        async def fetch() -> dict[str, Any] | None:
            try:
                kwargs: dict[str, Any] = {
                    'api_key': self._mobile_amap_api_key(),
                    'timeout_seconds': self._mobile_amap_timeout_seconds(),
                }
                sig_target = getattr(reverse_geocode, 'side_effect', None)
                if not callable(sig_target):
                    sig_target = reverse_geocode
                try:
                    sig_params = inspect.signature(sig_target).parameters
                except (TypeError, ValueError):
                    sig_params = {}
                accepts_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig_params.values())
                if accepts_var_kw or 'extensions' in sig_params:
                    kwargs['extensions'] = 'all' if needs_all else 'base'
                if accepts_var_kw or 'coordsys' in sig_params:
                    kwargs['coordsys'] = amap_coordsys
                result = await reverse_geocode(latitude, longitude, **kwargs)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug('[RealityCompanion] 高德区域增强失败: %s', _clean(exc, 160))
                return None
            if isinstance(result, dict):
                self._store_mobile_amap_cache(key, result)
                if self._apply_mobile_amap_result(key, result):
                    await self._mobile_save_persisted_state_async()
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
                had_amap = isinstance(item.get('amap'), dict) and bool(item.get('amap'))
                applied = self._apply_mobile_amap_result(key, cached, user_id=user_id, item=item, expected_seq=expected_seq)
                if applied and not had_amap:
                    await self._mobile_save_persisted_state_async()
                return applied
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
            logger.debug('[RealityCompanion] 高德区域增强失败: %s', _clean(exc, 160))
            return False
        if not isinstance(result, dict):
            return False
        if user_id is not None:
            had_amap = isinstance(item.get('amap'), dict) and bool(item.get('amap'))
            applied = self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=expected_seq)
            if applied and not had_amap:
                await self._mobile_save_persisted_state_async()
            return applied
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

    def _mobile_token_from_request(self, *, allow_query: bool = False) -> str:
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
        if allow_query:
            if current is not None and isinstance(current.query, dict):
                q_tok = _clean(current.query.get('token'), 240)
                if q_tok:
                    return q_tok
            elif request is not None:
                args = getattr(request, 'args', None)
                if args is not None:
                    q_tok = _clean(args.get('token'), 240)
                    if q_tok:
                        return q_tok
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
    def _mobile_remove_persisted_state(state_path: Path | None, *, include_backup: bool = True) -> None:
        if state_path is None:
            return
        if include_backup:
            bak_path = state_path.with_name(f'{state_path.name}.bak')
            if not unlink_win_safe(bak_path, ignore_errors=True):
                return
        unlink_win_safe(state_path, ignore_errors=True)

    @staticmethod
    def _mobile_disk_state_has_mismatched_pairing(state_path: Path, current_hash: str) -> bool:
        """Return True only when *state_path* is valid v1/v2 JSON bound to a different pairing_hash."""
        if not current_hash or not state_path.is_file():
            return False
        try:
            raw = json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError, TypeError, ValueError):
            return False
        if not isinstance(raw, dict) or raw.get('version') not in (1, MOBILE_STATE_SCHEMA_VERSION):
            return False
        saved_hash = raw.get('pairing_hash')
        return isinstance(saved_hash, str) and bool(saved_hash) and not hmac.compare_digest(saved_hash, current_hash)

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
                'platform': _clean(item.get('platform'), 24).lower() or 'android',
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
        for rt_hash, rt_item in getattr(self, '_mobile_refresh_tokens', {}).items():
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
                'platform': _clean(rt_item.get('platform'), 24).lower() or 'android',
                'created_at': _number(rt_item.get('created_at'), now),
                'last_used_at': _number(rt_item.get('last_used_at'), now),
                'expires_at': expires_at,
                'pairing_hash': current_hash,
                'revoked': False,
                'snapshot_subject_ref': _clean(rt_item.get('snapshot_subject_ref'), 160),
                'snapshot_context_key': _clean(rt_item.get('snapshot_context_key'), 160),
            }

        location_grace_ttl = self._mobile_location_grace_ttl()
        locations_out: dict[str, dict[str, Any]] = {}
        all_locations: dict[str, Any] = {}
        all_locations.update(getattr(self, '_mobile_pending_locations', {}))
        all_locations.update(self._mobile_locations)
        for user_id, loc in all_locations.items():
            uid = _clean(user_id, 120)
            if not uid or not isinstance(loc, dict):
                continue
            received_at = _number(loc.get('received_at') or loc.get('captured_at'))
            if not received_at or now - received_at > location_grace_ttl:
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
            if isinstance(loc.get('amap'), dict):
                entry['amap'] = dict(loc['amap'])
            for flat_key in ('motion_state', 'geofence_event', 'travel_phase', 'travel_mode', 'stay_mode'):
                val = _clean(loc.get(flat_key), 32).lower()
                if val:
                    entry[flat_key] = val
            hb = _normalize_home_base(loc.get('home_base')) or self._mobile_home_base_for(uid)
            if hb:
                entry['home_base'] = hb
            report_travel = self._copy_mobile_report_travel(loc)
            if report_travel:
                entry['report_travel_payload'] = report_travel
            locations_out[uid] = entry

        return {
            'version': MOBILE_STATE_SCHEMA_VERSION,
            'pairing_hash': current_hash,
            'saved_at': now,
            'sessions': sessions_out,
            'refresh_tokens': refresh_tokens_out,
            'locations': locations_out,
        }

    @staticmethod
    def _mobile_write_state_file(path: Path, encoded: str) -> None:
        tmp_path = path.with_name(f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
        try:
            tmp_path.write_text(encoded, encoding='utf-8')
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            atomic_replace_win_safe(tmp_path, path)
        finally:
            unlink_win_safe(tmp_path, ignore_errors=True)

    def _mobile_save_persisted_state(self, *, explicit_empty: bool = False) -> None:
        state_path = self._mobile_state_file()
        if state_path is None:
            return
        with self._mobile_state_lock:
            pairing_hash = self._mobile_pairing_scope_hash()
            disk_protected = bool(getattr(self, '_mobile_state_disk_protected', False))
            if not pairing_hash:
                had_bound_state = any(
                    isinstance(item, dict) and bool(item.get('pairing_hash'))
                    for item in (
                        *self._mobile_sessions.values(),
                        *getattr(self, '_mobile_refresh_tokens', {}).values(),
                    )
                )
                if (explicit_empty or had_bound_state) and not disk_protected:
                    self._mobile_sessions.clear()
                    getattr(self, '_mobile_refresh_tokens', {}).clear()
                    self._mobile_locations.clear()
                    getattr(self, '_mobile_pending_locations', {}).clear()
                    self._mobile_remove_persisted_state(state_path, include_backup=True)
                # A temporarily unavailable pairing token provides no authority to clear disk state.
                return
            payload = self._mobile_serialize_state_locked(time.time(), pairing_hash)
            empty = not any(payload[key] for key in ('sessions', 'refresh_tokens', 'locations'))
            if empty:
                if disk_protected:
                    logger.warning('[RealityCompanion] 移动端网关原盘状态文件处于受保护状态（版本不兼容或读取异常），拒绝空覆盖或删除')
                    return
                if not explicit_empty and not self._mobile_disk_state_has_mismatched_pairing(state_path, pairing_hash):
                    return
            try:
                state_path.parent.mkdir(parents=True, exist_ok=True)
                revision = getattr(self, '_mobile_persisted_revision', 0) + 1
                payload['write_revision'] = revision
                encoded = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
                # A newer fallback also fences the previous primary if replacing it
                # fails during revocation (for example, due to a Windows file lock).
                self._mobile_write_state_file(state_path.with_name(f'{state_path.name}.bak'), encoded)
                self._mobile_persisted_revision = revision
                self._mobile_write_state_file(state_path, encoded)
                if empty:
                    self._mobile_remove_persisted_state(state_path, include_backup=True)
                self._mobile_state_disk_protected = False
            except OSError as exc:
                logger.warning('[RealityCompanion] 移动端网关状态写入失败: %s', _clean(exc, 160))

    async def _mobile_save_persisted_state_async(self) -> None:
        """Offload mobile gateway state persistence off the asyncio event loop."""
        await asyncio.to_thread(self._mobile_save_persisted_state)

    @staticmethod
    def _mobile_write_revision(document: dict[str, Any]) -> int:
        value = document.get('write_revision')
        return value if type(value) is int and value > 0 else 0

    def _mobile_load_persisted_state(self) -> tuple[int, int]:
        """Restore unexpired hashed sessions, 30-day refresh tokens, and TTL-valid locations.

        Supports both schema v1 and v2, stages early-boot sessions as pending rather
        than dropping them, falls back to ``.bak`` on corrupt primary JSON, and
        preserves unrecognized state during empty cleanup.
        """
        state_path = self._mobile_state_file()
        if state_path is None:
            return (0, 0)
        bak_path = state_path.with_name(f'{state_path.name}.bak')
        if not state_path.is_file():
            if not bak_path.is_file():
                with self._mobile_state_lock:
                    self._mobile_state_disk_protected = False
                return (0, 0)
            source_candidates = [bak_path]
        else:
            source_candidates = [state_path, bak_path] if bak_path.is_file() else [state_path]

        expected_hash = self._mobile_pairing_scope_hash()
        if not expected_hash:
            with self._mobile_state_lock:
                self._mobile_state_disk_protected = True
            return (0, 0)

        raw: Any = None
        loaded_from_bak = False
        for candidate_path in source_candidates:
            try:
                parsed = json.loads(candidate_path.read_text(encoding='utf-8'))
                if isinstance(parsed, dict):
                    if raw is None:
                        raw = parsed
                        loaded_from_bak = candidate_path == bak_path
                        if loaded_from_bak or raw.get('version') not in (1, MOBILE_STATE_SCHEMA_VERSION):
                            break
                    elif (parsed.get('version') == MOBILE_STATE_SCHEMA_VERSION
                          and parsed.get('pairing_hash') == expected_hash):
                        previous_revision = (self._mobile_write_revision(raw)
                                             if raw.get('pairing_hash') == expected_hash else 0)
                        if self._mobile_write_revision(parsed) > previous_revision:
                            raw = parsed
                            loaded_from_bak = True
            except (OSError, TypeError, ValueError) as exc:
                logger.warning(
                    '[RealityCompanion] 移动端网关持久化文件读取/解析失败 path=%s error=%s；保留原盘文件不覆盖',
                    candidate_path.name,
                    _clean(exc, 120),
                )
        if not isinstance(raw, dict):
            with self._mobile_state_lock:
                self._mobile_state_disk_protected = True
                self._mobile_state_last_load_error = 'corrupt_or_unreadable_state_file'
            return (0, 0)

        schema_ver = raw.get('version')
        if schema_ver not in (1, MOBILE_STATE_SCHEMA_VERSION):
            logger.warning(
                '[RealityCompanion] 移动端网关持久化文件 schema version=%s 与当前支持版本 (1, %s) 不兼容，已保留原盘文件严禁删除或覆盖',
                schema_ver,
                MOBILE_STATE_SCHEMA_VERSION,
            )
            with self._mobile_state_lock:
                self._mobile_state_disk_protected = True
                self._mobile_state_last_load_error = f'unsupported_schema_version:{schema_ver}'
            return (0, 0)

        saved_hash = raw.get('pairing_hash')
        if not isinstance(saved_hash, str) or not hmac.compare_digest(saved_hash, expected_hash):
            logger.info('[RealityCompanion] 检测到主配对令牌已变更，旧配对状态文件不再适用于当前令牌')
            self._mobile_remove_persisted_state(state_path, include_backup=True)
            with self._mobile_state_lock:
                self._mobile_state_disk_protected = False
            return (0, 0)

        now = time.time()
        explicit_allowed = self._cfg_str('mobile.allowed_user_id', '') if callable(getattr(self, '_cfg_str', None)) else ''
        allowed_uid = self._mobile_allowed_user_id()
        restored_sessions = 0
        restored_refresh_tokens = 0
        restored_locations = 0
        pending_boot_count = 0
        restored_users: set[str] = set()
        raw_sessions = raw.get('sessions') if isinstance(raw.get('sessions'), dict) else {}
        raw_refresh_tokens = raw.get('refresh_tokens') if isinstance(raw.get('refresh_tokens'), dict) else {}
        raw_locations = raw.get('locations') if isinstance(raw.get('locations'), dict) else {}

        with self._mobile_state_lock:
            self._mobile_state_disk_protected = False
            self._mobile_state_last_load_error = ''
            self._mobile_persisted_revision = self._mobile_write_revision(raw)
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
                if explicit_allowed and user_id != explicit_allowed:
                    continue
                if allowed_uid and user_id != allowed_uid:
                    continue
                if by_user_count.get(user_id, 0) >= MOBILE_MAX_SESSIONS_PER_USER:
                    continue
                session: dict[str, Any] = {
                    'user_id': user_id,
                    'device_id': _clean_device_id(entry.get('device_id')) or f'sess_{token_hash[:12]}',
                    'device_name': _clean(entry.get('device_name'), 120),
                    'platform': _clean(entry.get('platform'), 24).lower() or 'android',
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
                    pending_boot_count += 1
                else:
                    restored_users.add(user_id)
                self._mobile_sessions[token_hash] = session
                by_user_count[user_id] = by_user_count.get(user_id, 0) + 1
                restored_sessions += 1

            rt_by_user_count: dict[str, int] = {}
            for existing_rt in self._mobile_refresh_tokens.values():
                if isinstance(existing_rt, dict) and existing_rt.get('user_id'):
                    uid = _clean(existing_rt['user_id'], 120)
                    rt_by_user_count[uid] = rt_by_user_count.get(uid, 0) + 1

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
                if explicit_allowed and user_id != explicit_allowed:
                    continue
                if allowed_uid and user_id != allowed_uid:
                    continue
                if rt_by_user_count.get(user_id, 0) >= MOBILE_MAX_REFRESH_TOKENS_PER_USER:
                    continue
                rt_obj: dict[str, Any] = {
                    'user_id': user_id,
                    'device_id': _clean_device_id(rt_entry.get('device_id')) or f'rt_{rt_hash[:12]}',
                    'device_name': _clean(rt_entry.get('device_name'), 120),
                    'platform': _clean(rt_entry.get('platform'), 24).lower() or 'android',
                    'created_at': _number(rt_entry.get('created_at'), now),
                    'last_used_at': _number(rt_entry.get('last_used_at'), now),
                    'expires_at': expires_at,
                    'pairing_hash': expected_hash,
                    'revoked': False,
                    'snapshot_subject_ref': _clean(rt_entry.get('snapshot_subject_ref'), 160),
                    'snapshot_context_key': _clean(rt_entry.get('snapshot_context_key'), 160),
                }
                if rt_obj['snapshot_subject_ref']:
                    rt_auth = self._mobile_host_auth_state(rt_obj)
                    if rt_auth == 'rejected':
                        continue
                    if rt_auth == 'pending':
                        rt_obj['pending_host_validation'] = True
                        pending_boot_count += 1
                self._mobile_refresh_tokens[rt_hash] = rt_obj
                rt_by_user_count[user_id] = rt_by_user_count.get(user_id, 0) + 1
                restored_refresh_tokens += 1

            for user_id in restored_users:
                restore_fn = getattr(self._mobile_snapshot_owner, 'restore_sessions', None)
                if callable(restore_fn):
                    restore_fn(user_id)

            location_grace_ttl = self._mobile_location_grace_ttl()
            for raw_uid, entry in raw_locations.items():
                user_id = _clean(raw_uid, 120)
                if not user_id or user_id in self._mobile_locations or not isinstance(entry, dict):
                    continue
                if explicit_allowed and user_id != explicit_allowed:
                    continue
                if allowed_uid and user_id != allowed_uid:
                    continue
                received_at = _number(entry.get('received_at') or entry.get('captured_at'))
                captured_at = _number(entry.get('captured_at'), received_at)
                if not received_at or now - received_at > location_grace_ttl:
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
                loc_item: dict[str, Any] = {
                    'latitude': lat,
                    'longitude': lon,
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
                if isinstance(entry.get('amap'), dict):
                    loc_item['amap'] = dict(entry['amap'])
                for flat_key in ('motion_state', 'geofence_event', 'travel_phase', 'travel_mode', 'stay_mode'):
                    val = _clean(entry.get(flat_key), 32).lower()
                    if val:
                        loc_item[flat_key] = val
                restored_hb = _normalize_home_base(entry.get('home_base'))
                if restored_hb:
                    loc_item['home_base'] = restored_hb
                    self._mobile_set_home_base(user_id, restored_hb)
                restored_travel = self._extract_mobile_report_travel_payload(entry.get('report_travel_payload'))
                if restored_travel:
                    loc_item['_report_travel_payload'] = restored_travel
                if origin_session.get('pending_host_validation'):
                    self._mobile_pending_locations[user_id] = loc_item
                else:
                    self._mobile_snapshot_owner.stamp(user_id, 'location', loc_item, session=origin_session)
                    self._mobile_locations[user_id] = loc_item
                restored_locations += 1

        if restored_sessions or restored_refresh_tokens or restored_locations:
            logger.info(
                '[RealityCompanion] 移动端网关已恢复重启前有效会话 sessions=%d refresh_tokens=%d locations=%d pending_boot=%d from_bak=%s',
                restored_sessions,
                restored_refresh_tokens,
                restored_locations,
                pending_boot_count,
                loaded_from_bak,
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
                key for key, item in getattr(self, '_mobile_refresh_tokens', {}).items()
                if not isinstance(item, dict) or item.get('revoked') is True or _number(item.get('expires_at')) <= now
            ]
            for key in expired_refresh:
                self._mobile_refresh_tokens.pop(key, None)
                persisted_dirty = True
            expired_qr = [
                key for key, item in getattr(self, '_mobile_qr_codes', {}).items()
                if not isinstance(item, dict) or now - _number(item.get('expires_at')) > 300
            ]
            for key in expired_qr:
                self._mobile_qr_codes.pop(key, None)
            location_grace_ttl = self._mobile_location_grace_ttl()
            stale_locations = [
                user_id for user_id, item in self._mobile_locations.items()
                if not isinstance(item, dict) or now - _number(item.get('received_at') or item.get('captured_at')) > location_grace_ttl
            ]
            for user_id in stale_locations:
                self._mobile_locations.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('location',))
                persisted_dirty = True
            stale_devices = [user_id for user_id, item in self._mobile_device_status.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > 24 * 60 * 60]
            for user_id in stale_devices:
                self._mobile_device_status.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('device',))
            stale_telemetry = [user_id for user_id, item in self._mobile_telemetry.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > self._mobile_telemetry_ttl()]
            for user_id in stale_telemetry:
                self._mobile_telemetry.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('telemetry',))
            stale_activity = [user_id for user_id, item in self._mobile_activity.items() if not isinstance(item, dict) or now - _number(item.get('received_at')) > self._mobile_activity_ttl()]
            for user_id in stale_activity:
                self._mobile_activity.pop(user_id, None)
                self._mobile_snapshot_owner.invalidate(user_id, ('activity',))
            stale_screen_clients = [user_id for user_id, item in self._mobile_screen_clients.items() if not isinstance(item, dict) or now - _number(item.get('last_seen_at')) > 5 * 60]
            for user_id in stale_screen_clients:
                self._mobile_screen_clients.pop(user_id, None)
        if persisted_dirty:
            self._mobile_save_persisted_state()

    def _mobile_authorize(self, *, allow_pairing: bool=False, token: str | None=None,
                          allow_query_token: bool=False) -> dict[str, Any] | None:
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return None
        if token is None:
            token = self._mobile_token_from_request(allow_query=allow_query_token)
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
            session = self._mobile_sessions.get(self._mobile_token_key(token))
            if not isinstance(session, dict):
                return None
            if not self._mobile_session_matches_pairing(session, current_pairing_hash):
                self._mobile_sessions.pop(self._mobile_token_key(token), None)
                self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                evicted = True
            else:
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    self._mobile_sessions.pop(self._mobile_token_key(token), None)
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
        user_id = ''
        with self._mobile_state_lock:
            session = self._mobile_sessions.get(key)
            if not isinstance(session, dict) or not self._mobile_session_matches_pairing(session, current_pairing_hash):
                if isinstance(session, dict):
                    self._mobile_sessions.pop(key, None)
                    self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                    evicted = True
            else:
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    self._mobile_sessions.pop(key, None)
                    self._mobile_snapshot_owner.session_changed(_clean(session.get('user_id'), 120))
                    evicted = True
                elif auth_state == 'authorized':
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

    def _mobile_location_snapshot(self, user_id: str, *, prompt_safe: bool=False, precise_location: bool = False) -> dict[str, Any]:
        self._mobile_cleanup_sessions()
        uid = _clean(user_id, 120)
        with self._mobile_state_lock:
            stored = self._mobile_locations.get(uid)
            item = dict(stored) if isinstance(stored, dict) else None
            stored_dev = self._mobile_device_status.get(uid) if isinstance(self._mobile_device_status.get(uid), dict) else {}
            report_travel = item.get('_report_travel_payload') if isinstance(item, dict) and isinstance(item.get('_report_travel_payload'), dict) else {}
            wifi_anchor = (
                item.get('wifi_anchor')
                if isinstance(item, dict) and item.get('wifi_anchor') is not None
                else (
                    report_travel.get('wifi_anchor')
                    if report_travel.get('wifi_anchor') is not None
                    else (stored_dev.get('wifi_anchor') if isinstance(stored_dev, dict) else None)
                )
            )
            home_base = _normalize_home_base(item.get('home_base')) if isinstance(item, dict) else None
            if home_base is None:
                home_base = self._mobile_home_base_for(uid)
        if not isinstance(item, dict):
            return {'available': False, 'reason': 'no_recent_location'}
        captured_at = _number(item.get('captured_at'))
        received_at = _number(item.get('received_at') or captured_at)
        now_ts = time.time()
        age = max(0, int(now_ts - captured_at)) if captured_at else 0
        retention_age = max(0, int(now_ts - received_at)) if received_at else 0
        fresh_ttl = self._mobile_location_ttl()
        grace_ttl = self._mobile_location_grace_ttl()
        if not captured_at or not received_at or retention_age > grace_ttl:
            return {'available': False, 'reason': 'location_expired', 'age_seconds': age}
        in_grace = retention_age > fresh_ttl
        place = item.get('place') if isinstance(item.get('place'), dict) else {}
        prompt_place = {'matched': bool(place.get('matched')), 'name': _clean(place.get('name'), 40), 'kind': _clean(place.get('kind'), 24), 'distance_m': round(max(0.0, _number(place.get('distance_m'))), 0), 'radius_m': round(max(0.0, _number(place.get('radius_m'))), 0)}
        confidence = _clean(place.get('confidence'), 32)
        aliases = [_clean(item, 40) for item in list(place.get('aliases') or [])[:8] if _clean(item, 40)]
        parent_name = _clean(place.get('parent_name'), 40)
        if confidence:
            prompt_place['confidence'] = confidence
        if aliases:
            prompt_place['aliases'] = aliases
        if parent_name:
            prompt_place['parent_name'] = parent_name
        amap = item.get('amap') if isinstance(item.get('amap'), dict) else {}
        if prompt_safe:
            from .amap_geocode import project_amap_for_precision
            tier = self._mobile_location_address_precision()
            projected_amap = project_amap_for_precision(amap, tier) if amap else {}
            area_label = _clean(projected_amap.get('area_label') or amap.get('area_label'), 100)
            if area_label:
                prompt_place['area_label'] = area_label
                prompt_place['area_source'] = 'amap'
            if projected_amap and tier != 'district':
                prompt_place['address_precision'] = tier
                for key in ('street_label', 'business_area', 'aoi'):
                    if projected_amap.get(key):
                        prompt_place[key] = projected_amap[key]
                if tier == 'precise':
                    for key in ('precise_label', 'formatted_address', 'poi', 'building'):
                        if projected_amap.get(key):
                            prompt_place[key] = projected_amap[key]
        elif amap:
            amap_out: dict[str, Any] = {
                key: _clean(amap.get(key), 180)
                for key in (
                    'province', 'city', 'district', 'township', 'street', 'number',
                    'poi', 'poi_type', 'business_area', 'aoi', 'building', 'neighborhood',
                    'formatted_address', 'area_label', 'street_label', 'precise_label', 'source',
                )
                if _clean(amap.get(key), 180)
            }
            if isinstance(amap.get('poi_distance_m'), (int, float)) and not isinstance(amap.get('poi_distance_m'), bool):
                amap_out['poi_distance_m'] = round(float(amap['poi_distance_m']), 1)
            prompt_place['amap'] = amap_out
        activity_note = sanitize_activity_note(item.get('label'), require_prefix=True)
        arrived_at = _number(item.get('arrived_at'), captured_at) or captured_at
        stay_seconds = max(0, int(time.time() - arrived_at)) if arrived_at else 0
        use_exact = (not prompt_safe) or precise_location
        coord_digits = 6 if use_exact else 3
        wifi_anchored, _wifi_kind = _wifi_anchor_state(wifi_anchor)
        stay_mode, distance_from_home_km = _derive_stay_context(
            item, home_base=home_base, wifi_anchor=wifi_anchor,
        )
        snapshot = {
            'available': True,
            'latitude': round(_number(item.get('latitude')), coord_digits),
            'longitude': round(_number(item.get('longitude')), coord_digits),
            'coord_precision': 'exact' if use_exact else 'coarse',
            'accuracy_m': round(max(0.0, _number(item.get('accuracy_m'))), 1),
            'altitude_m': round(_number(item.get('altitude_m')), 1) if item.get('altitude_m') is not None else None,
            'speed_mps': round(max(0.0, _number(item.get('speed_mps'))), 1),
            'bearing': round(_number(item.get('bearing')), 1) if item.get('bearing') is not None else None,
            'label': '' if prompt_safe else _clean(item.get('label'), 40),
            'place': prompt_place,
            'captured_at': captured_at,
            'received_at': received_at,
            'arrived_at': arrived_at,
            'stay_seconds': stay_seconds,
            'age_seconds': age,
            'stale': in_grace,
            'freshness': 'grace' if in_grace else 'fresh',
            'fresh_ttl_seconds': fresh_ttl,
            'grace_ttl_seconds': grace_ttl,
            'grace_remaining_seconds': max(0, grace_ttl - retention_age),
            'source': 'android_foreground_location',
        }
        if stay_mode:
            snapshot['stay_mode'] = stay_mode
        if distance_from_home_km is not None:
            snapshot['distance_from_home_km'] = distance_from_home_km
        if home_base:
            if prompt_safe:
                if home_base.get('city'):
                    snapshot['home_city'] = home_base['city']
            else:
                snapshot['home_base'] = dict(home_base)
                if home_base.get('city'):
                    snapshot['home_city'] = home_base['city']
        if precise_location and isinstance(item.get('trajectory'), list) and item['trajectory']:
            snapshot['trajectory'] = list(item['trajectory'])[-8:]
        if not prompt_safe:
            snapshot['wifi_anchored'] = wifi_anchored
            for extra_key in ('motion_state', 'geofence_event', 'travel_phase', 'travel_mode', 'coord_system', 'provider', 'baro_hpa', 'airplane_mode'):
                if item.get(extra_key) not in (None, ''):
                    snapshot[extra_key] = item[extra_key]
        if activity_note:
            snapshot['activity_note'] = activity_note
        return snapshot

    def _mobile_life_signals_snapshot(self, user_id: str, *, active_trip_active: bool = False) -> dict[str, Any]:
        normalized = _clean(user_id, 120)
        if not normalized or self._mobile_runtime_stopped or not self._mobile_enabled():
            return {'available': False, 'reason': 'mobile_gateway_disabled'}
        buf = getattr(self, '_mobile_life_signal_buffer', None)
        if buf is None:
            return {'available': False, 'cards': [], 'system_context': None, 'driving_quiet_shield': False, 'ephemeral_line': ''}
        from .mobile_life_signals_helper import MAX_EPHEMERAL_TOKENS, render_ephemeral_life_signals_line
        cards = buf.active_cards(normalized)
        sys_ctx = buf.system_context(normalized)
        line = render_ephemeral_life_signals_line(
            cards,
            sys_ctx,
            max_tokens=MAX_EPHEMERAL_TOKENS,
            active_trip_active=active_trip_active,
        )
        return {
            'available': bool(cards or sys_ctx),
            'cards': cards,
            'system_context': sys_ctx,
            'driving_quiet_shield': bool(sys_ctx and sys_ctx.get('driving_quiet_shield') is True),
            'ephemeral_line': line,
        }

    def is_driving_quiet_active(self, user_id: str) -> bool:
        buf = getattr(self, '_mobile_life_signal_buffer', None)
        if buf is None:
            return False
        return bool(buf.is_driving_quiet_active(_clean(user_id, 120)))

    def enqueue_car_quiet_notice(self, user_id: str, notice: dict[str, Any]) -> bool:
        buf = getattr(self, '_mobile_life_signal_buffer', None)
        if buf is None or not isinstance(notice, dict):
            return False
        return bool(buf.enqueue_car_quiet_notice(_clean(user_id, 120), notice))

    def drain_car_quiet_notices(self, user_id: str) -> list[dict[str, Any]]:
        buf = getattr(self, '_mobile_life_signal_buffer', None)
        if buf is None:
            return []
        return list(buf.drain_car_quiet_notices(_clean(user_id, 120)))

    def mobile_context(self, user_id: str = "", *, precise_location: bool = False) -> dict[str, Any]:
        """Return mobile facts for the authorized private window."""
        normalized = _clean(user_id, 120)
        allow_precise_coords = precise_location and self._cfg_bool('mobile.allow_prompt_coordinates', False) is True
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            snapshot = {'available': False, 'reason': 'mobile_gateway_disabled'}
        else:
            snapshot = self._mobile_location_snapshot(
                normalized, prompt_safe=True, precise_location=allow_precise_coords,
            ) if normalized else {'available': False, 'reason': 'user_missing'}
        device_snapshot = self._mobile_device_snapshot(normalized) if normalized and (not self._mobile_runtime_stopped) and self._mobile_enabled() else {'available': False, 'reason': 'mobile_gateway_disabled'}
        health_daily = self._mobile_health_daily_records(normalized) if normalized and (not self._mobile_runtime_stopped) and self._mobile_enabled() else []
        trip_active = isinstance(snapshot.get('travel'), dict) and snapshot['travel'].get('active') is True
        life_signals_snapshot = self._mobile_life_signals_snapshot(normalized, active_trip_active=trip_active) if normalized and (not self._mobile_runtime_stopped) and self._mobile_enabled() else {'available': False, 'reason': 'mobile_gateway_disabled'}
        return {
            'available': bool(snapshot.get('available')),
            'user_id': normalized,
            'location': snapshot,
            'device': device_snapshot,
            'activity': self._mobile_activity_snapshot(normalized, prompt_safe=True)
            if normalized and not self._mobile_runtime_stopped and self._mobile_enabled()
            else {'available': False, 'reason': 'mobile_gateway_disabled'},
            'telemetry': self._mobile_telemetry_snapshot(normalized, prompt_safe=True)
            if normalized and not self._mobile_runtime_stopped and self._mobile_enabled()
            else {'available': False, 'reason': 'mobile_gateway_disabled'},
            'health_daily': health_daily,
            'life_signals': life_signals_snapshot,
            'privacy': {
                'coordinates_rounded': not allow_precise_coords,
                'allow_prompt_coordinates': allow_precise_coords,
                'foreground_only': True,
                'device_status_short_lived': True,
                'telemetry_short_lived': True,
                'telemetry_prompt_safe_projection': True,
                'expires_after_seconds': self._mobile_location_ttl(),
                'grace_expires_after_seconds': self._mobile_location_grace_ttl(),
                'telemetry_expires_after_seconds': self._mobile_telemetry_ttl(),
                'activity_expires_after_seconds': self._mobile_activity_ttl(),
            },
        }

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
        label = _clean(item.get('app_label'), MOBILE_ACTIVITY_MAX_LABEL)
        if any((marker in label.lower() for marker in MOBILE_ACTIVITY_LABEL_BLOCKLIST)):
            label = '其他应用'
        result = {'available': True, 'category': category if category in MOBILE_ACTIVITY_CATEGORIES else 'other', 'app_label': label or '其他应用', 'display_title': _clean(item.get('display_title'), MOBILE_ACTIVITY_MAX_LABEL) or label or '其他应用', 'captured_at': captured_at, 'last_report_at': received_at, 'age_seconds': age, 'stale': age > 5 * 60, 'source': 'android_usage_summary', 'privacy_mode': bool(item.get('privacy_mode', True)), 'music': {'playing': bool(item.get('music_playing')), 'source': _clean(item.get('music_source'), MOBILE_ACTIVITY_MAX_LABEL)}}
        if isinstance(item.get('now_playing'), dict):
            result['now_playing'] = dict(item['now_playing'])
        if item.get('routine_signal'):
            result['routine_signal'] = item['routine_signal']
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
                        had_amap = isinstance(item.get('amap'), dict) and bool(item.get('amap'))
                        if self._apply_mobile_amap_result(key, cached, user_id=user_id, item=item, expected_seq=seq) and not had_amap:
                            await self._mobile_save_persisted_state_async()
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
                                    had_amap = isinstance(item.get('amap'), dict) and bool(item.get('amap'))
                                    if self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=seq) and not had_amap:
                                        await self._mobile_save_persisted_state_async()
                        elif amap_task is not None and amap_task.done() and not amap_task.cancelled() and amap_task.exception() is None:
                            result = amap_task.result()
                            if isinstance(result, dict):
                                had_amap = isinstance(item.get('amap'), dict) and bool(item.get('amap'))
                                if self._apply_mobile_amap_result(key, result, user_id=user_id, item=item, expected_seq=seq) and not had_amap:
                                    await self._mobile_save_persisted_state_async()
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
        return {'available': True, 'online': age <= 5 * 60, 'device_name': _clean(item.get('device_name'), 120) or 'Android 设备', 'platform': _clean(item.get('platform'), 24).lower() or 'android', 'app_state': _clean(item.get('app_state'), 24) or 'unknown', 'battery_percent': int(max(0, min(100, _number(item.get('battery_percent'))))) if item.get('battery_percent') is not None else None, 'charging': bool(item.get('charging')), 'captured_at': captured_at, 'last_report_at': received_at, 'age_seconds': age, 'stale': age > 5 * 60, 'source': 'android_device_status'}

    def _mobile_telemetry_snapshot(self, user_id: str, *, prompt_safe: bool=False) -> dict[str, Any]:
        """Return a bounded, non-diagnostic projection of external measurements."""
        if not self._mobile_telemetry_enabled():
            return {'available': False, 'reason': 'telemetry_disabled'}
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            stored = self._mobile_telemetry.get(_clean(user_id, 120))
            item = dict(stored) if isinstance(stored, dict) else None
        if not isinstance(item, dict):
            return {'available': False, 'reason': 'no_recent_telemetry'}
        received_at = _number(item.get('received_at'))
        captured_at = _number(item.get('captured_at'))
        age = max(0, int(time.time() - received_at)) if received_at else 0
        if not received_at or age > self._mobile_telemetry_ttl():
            return {'available': False, 'reason': 'telemetry_expired', 'age_seconds': age}
        measurements: list[dict[str, Any]] = []
        now = time.time()
        for key, raw in (item.get('measurements') or {}).items():
            if not isinstance(raw, dict):
                continue
            name = _clean(key, 40).lower()
            value = _number(raw.get('value'), float('nan'))
            unit = _clean(raw.get('unit'), 16)
            sample_at = _number(raw.get('captured_at'), captured_at)
            sample_max_age = (
                max(self._mobile_telemetry_ttl(), 7 * 24 * 60 * 60)
                if name in _SLOW_TELEMETRY_MEASUREMENT_TYPES
                else self._mobile_telemetry_ttl()
            )
            if not name or not math.isfinite(value) or (not unit) or (not sample_at) or (sample_at - now > 10 * 60) or (now - sample_at > sample_max_age):
                continue
            measurements.append({'type': name, 'value': round(value, 3), 'unit': unit, 'captured_at': sample_at, 'label': _telemetry_label(raw.get('label'))})
        measurements.sort(key=lambda entry: entry['type'])
        activity = item.get('activity') if isinstance(item.get('activity'), dict) else {}
        activity_state = _clean(activity.get('state'), 24).lower()
        activity_duration = _number(activity.get('duration_minutes'), 0.0)
        summary_parts: list[str] = []
        labels = {'heart_rate': '心率', 'resting_heart_rate': '静息心率', 'resting_hr': '静息心率', 'steps': '步数', 'sleep_duration': '睡眠时长', 'active_calories': '活动消耗', 'body_temperature': '体温', 'oxygen_saturation': '血氧', 'weight': '体重', 'exercise_minutes': '运动时长'}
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

    async def _mobile_game_status(self, *, session_token: str = "", user_id: str = "") -> dict[str, Any]:
        if not session_token:
            return {
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "providers": [],
                "blockers": ["请先配对手机并绑定 V2 私聊目标"],
                "games": [],
            }

        api = self.v2_host_api()
        status_callback = getattr(api, "companion_v2_mobile_game_status", None)
        if not callable(status_callback):
            return {
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "providers": [],
                "blockers": ["移动游戏状态暂不可读取"],
                "games": [],
            }
        try:
            result = status_callback(session_token)
            if inspect.isawaitable(result):
                result = await result
        except Exception as exc:
            logger.debug("[RealityCompanion] 读取移动游戏状态失败: %s", _clean(exc, 160))
            return {
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "providers": [],
                "blockers": ["暂时无法确认此手机用户的游戏授权"],
                "games": [],
            }

        if not isinstance(result, dict) or result.get("matched") is not True:
            blockers = result.get("blockers") if isinstance(result, dict) else None
            safe_blockers = [_clean(item, 120) for item in blockers[:4]
                             if isinstance(item, str) and _clean(item, 120)] if isinstance(blockers, list) else []
            return {
                "available": False,
                "enabled": False,
                "running": False,
                "ready": False,
                "providers": [],
                "blockers": safe_blockers or ["请在 V2 配置中绑定此手机用户的私聊目标"],
                "games": [],
            }

        raw_items = result.get("game_items")
        if not isinstance(raw_items, list):
            raw_items = result.get("games") if isinstance(result.get("games"), list) else []
        default_engine = _clean(result.get("engine"), 48) or "external_plugin"
        games = []
        for item in raw_items:
            normalized = self._normalize_external_game_entry(item, default_engine=default_engine)
            if normalized is not None:
                normalized["mode"] = str(item.get("mode") or normalized["engine"]) if isinstance(item, dict) else normalized["engine"]
                games.append(normalized)

        ready = bool(result.get("ready") and games)
        raw_blockers = result.get("blockers") if isinstance(result.get("blockers"), list) else []
        blockers = [_clean(item, 120) for item in raw_blockers[:4]
                    if isinstance(item, str) and _clean(item, 120)]
        if ready:
            blockers = []
        elif not blockers:
            blockers = ["外部游戏 Provider 未启用或暂无可用游戏"]

        provider_id = _clean(result.get("provider_id"), 64)
        return {
            "available": bool(result.get("available")),
            "enabled": bool(result.get("enabled")),
            "running": bool(result.get("running")),
            "ready": ready,
            "providers": [provider_id] if provider_id else [],
            "blockers": blockers,
            "games": games,
        }

    async def _mobile_status_response(self, auth: dict[str, Any], *, session_token: str='',
                                      discover_capabilities: bool=True) -> dict[str, Any]:
        user_id = _clean(auth.get('user_id'), 120)
        async def read_game_status() -> dict[str, Any]:
            try:
                return await asyncio.wait_for(
                    self._mobile_game_status(session_token=session_token, user_id=user_id),
                    timeout=MOBILE_STATUS_DISCOVERY_TIMEOUT_SECONDS)
            except Exception:
                return {'available': False, 'ready': False, 'providers': [],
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
            game_status = {'available': False, 'ready': False, 'providers': [],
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
        endpoint_info = self._mobile_gateway_endpoint_suggestions()
        capabilities = {
            'room': room_ready,
            'call': room_ready and 'call' in modes,
            'watch': room_ready and 'watch' in modes,
            'novel': together_capabilities['novel']['available'],
            'work': together_capabilities['work']['available'],
            'invite': together_capabilities['invite']['available'],
            'join': together_capabilities['join']['available'],
            'location': True,
            'moment': True,
            'life_signals': True,
            'travel': True,
            'telemetry': self._mobile_telemetry_enabled(),
            'health_snapshot': True,
            'activity': self._mobile_activity_enabled(),
            'screen_upload': self._mobile_screen_upload_enabled(),
            'games': bool(game_status.get('ready')),
            'map': False,
            'presence': True,
            'refresh_token': True,
            'qr_pairing': True,
            'qr_redeem': True,
            'events_ws': True,
        }
        data: dict[str, Any] = {
            'api_version': MOBILE_API_VERSION,
            'min_supported_api_version': MOBILE_MIN_SUPPORTED_API_VERSION,
            'paired': not bool(auth.get('pairing')),
            'user_id': user_id,
            'connections': self._mobile_connection_status(user_id),
            'reality': self._mobile_reality_status(),
            'location': self._mobile_location_snapshot(user_id),
            'device': self._mobile_device_snapshot(user_id),
            'activity': self._mobile_activity_snapshot(user_id),
            'telemetry': self._mobile_telemetry_snapshot(user_id),
            'screen': self._mobile_screen_status(user_id),
            'together': together_status,
            'games': game_status,
            'map': {'available': False},
            'suggested_urls': endpoint_info['suggested_urls'],
            'default_url': endpoint_info['default_url'],
            'gateway_port': endpoint_info['gateway_port'],
            'gateway_bind_host': endpoint_info['gateway_bind_host'],
            'bind_host_is_loopback': endpoint_info['bind_host_is_loopback'],
            'capabilities': capabilities,
        }
        if discover_capabilities:
            req_state = _mobile_request_state.get()
            headers = dict(req_state.headers) if req_state is not None else {}
            ext_bodies, ext_caps, ext_features = await self._mobile_collect_extension_statuses(
                auth=auth,
                session_token=session_token,
                headers=headers,
            )
            if ext_bodies:
                data.update({key: value for key, value in ext_bodies.items() if key not in data})
            if ext_caps:
                capabilities.update(ext_caps)
            if ext_features:
                data['features'] = ext_features
            bus = self._mobile_extension_bus()
            if bus is not None and callable(getattr(bus, 'mobile_extension_catalog', None)):
                catalog = bus.mobile_extension_catalog()
                if any(catalog.get(key) for key in (
                    'gateway_extensions', 'actions', 'media_resolvers', 'game_providers',
                )):
                    data['extensions'] = catalog
        return {'ok': True, 'data': data}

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
        capabilities: dict[str, bool] = {
            'moment': True,
            'life_signals': True,
            'travel': True,
        }
        features: dict[str, Any] = {
            'presence': True,
            'refresh_token': True,
            'qr_pairing': True,
            'qr_redeem': True,
            'device_management': True,
            'events_ws': True,
            'health_snapshot': True,
            'map_proxy': False,
        }
        data: dict[str, Any] = {
            'service': 'reality_companion_mobile',
            'api_version': MOBILE_API_VERSION,
            'min_supported_api_version': MOBILE_MIN_SUPPORTED_API_VERSION,
            'pairing_required': True,
            'owner': 'astrbot_plugin_private_companion',
            'execution_path': 'v2_native',
            'gateway_version': PRODUCT_VERSION,
            'supported_platforms': ['android', 'ios'],
            'capabilities': capabilities,
        }
        _ext_bodies, ext_caps, ext_features = await self._mobile_collect_extension_statuses(
            auth=None,
            session_token='',
            headers={},
        )
        if ext_caps:
            capabilities.update(ext_caps)
        if ext_features:
            features.update(ext_features)
        data['features'] = features
        return ({'ok': True, 'data': data}, 200)

    def _mobile_health_store(self) -> Any:
        store = getattr(self, '_mobile_unified_health_store', None)
        if store is not None:
            return store
        directory = getattr(self, 'data_dir', None)
        if directory is None:
            return None
        from astrbot_host.unified_health import UnifiedHealthStore
        store = UnifiedHealthStore(Path(directory) / UnifiedHealthStore.DATABASE_FILENAME)
        self._mobile_unified_health_store = store
        return store

    def _mobile_health_daily_records(self, user_id: str) -> list[dict[str, Any]]:
        if not user_id:
            return []
        store = self._mobile_health_store()
        if store is None:
            return []
        try:
            return store.list_recent(user_id, limit=14)
        except Exception:
            return []

    @staticmethod
    def _flatten_telemetry_health_fields(telemetry_snap: dict[str, Any]) -> dict[str, Any]:
        """Extract flat convenience metrics from a ``_mobile_telemetry_snapshot()`` payload."""
        out: dict[str, Any] = {}
        resting_hr: int | float | None = None
        for entry in telemetry_snap.get('measurements') or []:
            if not isinstance(entry, dict):
                continue
            mtype = _clean(entry.get('type'), 40).lower()
            raw_val = entry.get('value')
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)) or not math.isfinite(float(raw_val)):
                continue
            mval = float(raw_val)
            munit = _clean(entry.get('unit'), 16)
            if mtype == 'steps' and mval >= 0 and 'steps' not in out:
                out['steps'] = int(round(mval))
            elif mtype == 'heart_rate' and mval > 0 and 'heart_rate' not in out:
                out['heart_rate'] = int(round(mval)) if mval.is_integer() else round(mval, 1)
            elif mtype in ('resting_heart_rate', 'resting_hr') and mval > 0 and resting_hr is None:
                resting_hr = int(round(mval)) if mval.is_integer() else round(mval, 1)
            elif mtype == 'sleep_duration' and mval > 0 and 'sleep_duration' not in out:
                out['sleep_duration'] = round(mval, 2)
                if munit:
                    out['sleep_unit'] = munit
            elif mtype in ('active_calories', 'active_energy_kcal') and mval >= 0 and 'active_calories' not in out:
                out['active_calories'] = round(mval, 1)
        if 'heart_rate' not in out and resting_hr is not None:
            out['heart_rate'] = resting_hr
        activity = telemetry_snap.get('activity') if isinstance(telemetry_snap.get('activity'), dict) else {}
        act_state = _clean(activity.get('state') or activity.get('type'), 24).lower()
        if act_state:
            out['activity_state'] = act_state
            act_label = _clean(activity.get('label'), 48)
            if act_label:
                out['activity_label'] = act_label
            dur = _number(activity.get('duration_minutes'), 0.0)
            if dur > 0:
                out['activity_duration_minutes'] = round(dur, 1)
        return out

    def _mobile_daily_health_context_snapshot(
        self,
        user_id: str,
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Build a normalized, secret-free health summary from ``unified_health.db`` daily records."""
        from datetime import datetime, timezone
        from companion_v2.conversation.unified_health import project_daily_health_context

        uid = _clean(user_id, 120)
        if not uid:
            return {'available': False, 'reason': 'no_recent_health_snapshot'}
        records = self._mobile_health_daily_records(uid)
        if not records:
            return {'available': False, 'reason': 'no_recent_health_snapshot'}
        eff_now = float(now) if now is not None else time.time()
        now_dt = datetime.fromtimestamp(eff_now, tz=timezone.utc)
        proj = project_daily_health_context(records, observed_at=now_dt)
        if not isinstance(proj, dict):
            return {'available': False, 'reason': 'health_snapshot_expired'}

        winning_source = str(proj.get('source_platform') or '').strip().lower()
        winning_date = str(proj.get('date') or '').strip()
        matching = [
            rec for rec in records
            if isinstance(rec, dict)
            and str(rec.get('source') or '').strip().lower() == winning_source
            and str(rec.get('date') or '').strip() == winning_date
            and isinstance(rec.get('payload'), dict)
        ]
        matching.sort(
            key=lambda r: (_number(r.get('captured_at')), _number(r.get('updated_at'))),
            reverse=True,
        )
        latest = matching[0] if matching else None
        day_payload = latest['payload'] if isinstance(latest, dict) else {}
        captured_epoch = _number(latest.get('captured_at'), eff_now) if isinstance(latest, dict) else eff_now

        health: dict[str, Any] = {
            'available': True,
            'source': str(proj.get('source') or f'unified_health:{winning_source}'),
            'source_platform': winning_source,
            'date': winning_date,
            'captured_at': captured_epoch,
            'age_seconds': int(proj.get('age_seconds') or 0),
            'measurements': list(proj.get('measurements') or []),
            'summary': str(proj.get('summary') or ''),
        }
        raw_steps = day_payload.get('steps')
        if isinstance(raw_steps, int) and not isinstance(raw_steps, bool) and raw_steps >= 0:
            health['steps'] = raw_steps
        raw_rhr = day_payload.get('resting_hr')
        if isinstance(raw_rhr, int) and not isinstance(raw_rhr, bool) and raw_rhr > 0:
            health['heart_rate'] = raw_rhr
            health['resting_hr'] = raw_rhr
        sleep = day_payload.get('sleep') if isinstance(day_payload.get('sleep'), dict) else None
        if sleep and isinstance(sleep.get('asleep_min'), int) and not isinstance(sleep.get('asleep_min'), bool) and sleep['asleep_min'] > 0:
            health['sleep_duration'] = sleep['asleep_min']
            health['sleep_unit'] = 'min'
        raw_kcal = day_payload.get('active_energy_kcal')
        if not isinstance(raw_kcal, bool) and isinstance(raw_kcal, (int, float)) and math.isfinite(float(raw_kcal)) and float(raw_kcal) >= 0:
            health['active_calories'] = round(float(raw_kcal), 1)
        raw_hrv = day_payload.get('hrv_sdnn_ms')
        if not isinstance(raw_hrv, bool) and isinstance(raw_hrv, (int, float)) and math.isfinite(float(raw_hrv)) and float(raw_hrv) >= 0:
            health['hrv_sdnn_ms'] = round(float(raw_hrv), 1)
        return health

    def _mobile_combined_health_snapshot(
        self,
        user_id: str,
        *,
        prompt_safe: bool = False,
        now: float | None = None,
        telemetry_snap: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Combine live mobile telemetry and ``unified_health.db`` daily snapshot into one normalized health dict."""
        tel = (
            dict(telemetry_snap)
            if isinstance(telemetry_snap, dict)
            else self._mobile_telemetry_snapshot(user_id, prompt_safe=prompt_safe)
        )
        daily = self._mobile_daily_health_context_snapshot(user_id, now=now)
        tel_ok = bool(tel.get('available'))
        daily_ok = bool(daily.get('available'))
        if not tel_ok and not daily_ok:
            return {'available': False, 'reason': str(daily.get('reason') or tel.get('reason') or 'no_recent_health')}
        if not tel_ok:
            return daily

        enriched_tel = dict(tel)
        for key, value in self._flatten_telemetry_health_fields(tel).items():
            enriched_tel.setdefault(key, value)
        if not daily_ok:
            return enriched_tel

        daily_newer = _number(daily.get('captured_at')) >= _number(enriched_tel.get('captured_at'))
        primary, secondary = (daily, enriched_tel) if daily_newer else (enriched_tel, daily)
        merged = dict(secondary)
        for key, value in primary.items():
            if key in ('measurements', 'summary'):
                continue
            if value not in (None, ''):
                merged[key] = value
        # Always preserve live telemetry activity state when available
        for act_key in ('activity', 'activity_state', 'activity_label', 'activity_duration_minutes'):
            if enriched_tel.get(act_key) not in (None, '', {}):
                merged[act_key] = enriched_tel[act_key]
        # Merge measurements deduped by type (fresher source wins)
        meas_by_type: dict[str, dict[str, Any]] = {}
        for src_list in (secondary.get('measurements') or [], primary.get('measurements') or []):
            for item in src_list:
                if isinstance(item, dict) and item.get('type'):
                    meas_by_type[str(item['type']).strip().lower()] = dict(item)
        merged['measurements'] = list(meas_by_type.values())
        merged['summary'] = str(primary.get('summary') or secondary.get('summary') or '')
        merged['available'] = True
        return merged

    async def mobile_health_snapshot(self) -> tuple[dict[str, Any], int]:
        """Platform-agnostic daily health snapshot ingestion (POST /health/snapshot)."""
        from datetime import datetime, timezone
        from companion_v2.conversation.unified_health import (
            HealthSnapshotError,
            validate_health_snapshot_request,
        )

        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error('移动端网关未启用', 503)
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        if not user_id:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        now_dt = datetime.now(timezone.utc)
        try:
            validated = validate_health_snapshot_request(payload, now=now_dt)
        except HealthSnapshotError as exc:
            return self._mobile_json_error(exc.message, exc.status)
        store = self._mobile_health_store()
        if store is None:
            return self._mobile_json_error('健康快照存储不可用', 503)
        try:
            receipt = await asyncio.to_thread(
                store.upsert_batch,
                user_id=user_id,
                validated=validated,
                now=now_dt,
            )
        except Exception as exc:
            logger.warning('[RealityCompanion] 健康快照存储失败: %s', type(exc).__name__)
            return self._mobile_json_error('服务端处理失败', 500)
        bus = self._mobile_extension_bus()
        if bus is not None and receipt.get('accepted') and bus.events.has_subscribers('device.context_updated'):
            now_epoch = now_dt.timestamp()
            tel_snap = self._mobile_telemetry_snapshot(user_id, prompt_safe=True)
            health_snap = await asyncio.to_thread(
                self._mobile_combined_health_snapshot,
                user_id,
                prompt_safe=True,
                now=now_epoch,
                telemetry_snap=tel_snap,
            )
            act_snap = self._mobile_activity_snapshot(user_id, prompt_safe=True)
            self._mobile_emit_device_context_nowait(
                user_id,
                activity=act_snap if act_snap.get('available') else None,
                health=health_snap if health_snap.get('available') else None,
                telemetry=tel_snap if tel_snap.get('available') else None,
                now=now_epoch,
                extra={
                    'kind': 'health_snapshot',
                    'source': validated['source'],
                    'days_written': receipt['days_written'],
                    'captured_at': validated['captured_at'],
                },
            )
        return ({'ok': True, 'data': receipt}, 200)

    @staticmethod
    def _classify_mobile_moment_media(raw_payload: dict[str, Any]) -> tuple[str, str, str]:
        """Classify a moment payload as ``voice``, ``photo``, or ``none`` without mislabeling voice as photo."""
        kind = _clean(raw_payload.get('kind') or raw_payload.get('type') or raw_payload.get('media_type'), 32).lower()
        mime = _clean(
            raw_payload.get('media_mime') or raw_payload.get('mime_type') or raw_payload.get('content_type'),
            64,
        ).lower()
        audio_b64 = str(raw_payload.get('audio_base64') or raw_payload.get('voice_base64') or '').strip()
        image_b64 = str(raw_payload.get('image_base64') or '').strip()
        media_b64 = str(raw_payload.get('media_base64') or '').strip()

        is_voice = (
            kind in {'voice', 'audio', 'voice_note', 'voice_moment'}
            or mime.startswith('audio/')
            or bool(audio_b64)
        )
        if is_voice:
            return 'voice', (audio_b64 or media_b64), (mime or 'audio/m4a')
        is_photo = (
            kind in {'photo', 'image', 'picture'}
            or mime.startswith('image/')
            or bool(image_b64 or media_b64)
        )
        if is_photo:
            return 'photo', (image_b64 or media_b64), (mime or 'image/jpeg')
        return 'none', '', ''

    async def _mobile_transcribe_moment_audio(self, audio_b64: str, mime_type: str = 'audio/m4a') -> str:
        """Best-effort transcription via available audio/STT hook; never crashes when unavailable."""
        if not audio_b64:
            return ''
        import base64
        import tempfile
        try:
            payload = audio_b64.split(',', 1)[1] if (',' in audio_b64 and audio_b64.lower().startswith('data:')) else audio_b64
            raw_bytes = await asyncio.to_thread(base64.b64decode, payload, None, True)
        except Exception:
            return ''
        if not raw_bytes or len(raw_bytes) > 10 * 1024 * 1024:
            return ''

        # 1. Optional explicit audio transcription hook on gateway or host API
        for candidate in (
            getattr(self, '_mobile_transcribe_audio_hook', None),
            getattr(self.v2_host_api(), 'transcribe_mobile_audio', None) if callable(getattr(self, 'v2_host_api', None)) else None,
        ):
            if callable(candidate):
                try:
                    out = candidate(raw_bytes, mime_type=mime_type)
                    if inspect.isawaitable(out):
                        out = await asyncio.wait_for(out, timeout=15.0)
                    cleaned = _clean(out, 600)
                    if cleaned:
                        return cleaned
                except Exception:
                    continue

        # 1.5 Optional CEP v2 generic audio.transcribe service provider (respects ServiceGrants)
        bus = self._mobile_extension_bus()
        if bus is not None and hasattr(bus, 'service_providers') and bus.service_providers.has_providers('audio.transcribe'):
            try:
                api = self.v2_host_api() if callable(getattr(self, 'v2_host_api', None)) else None
                invoke_service = getattr(api, 'invoke_service_provider', None) if api is not None else None
                svc_request = {
                    'audio_bytes': raw_bytes,
                    'mime_type': str(mime_type or 'audio/m4a'),
                    'file_path': '',
                    'mode': 'simple',
                    'purpose': 'mobile_moment',
                    'timeout_seconds': 15.0,
                }
                if callable(invoke_service):
                    svc_result = await invoke_service('audio.transcribe', svc_request, timeout_seconds=15.0)
                else:
                    svc_result = await bus.invoke_service_provider('audio.transcribe', svc_request, timeout_seconds=15.0)
                if isinstance(svc_result, dict) and svc_result.get('ok') is True:
                    cleaned = _clean(svc_result.get('transcript') or svc_result.get('rich_text'), 600)
                    if cleaned:
                        return cleaned
            except Exception:
                pass

        # 2. Optional AstrBot host STT provider (`get_using_stt_provider().get_text(file_path)`)
        ctx = getattr(self, 'context', None)
        getter = getattr(ctx, 'get_using_stt_provider', None) if ctx is not None else None
        if not callable(getter):
            return ''
        try:
            stt_provider = getter()
        except Exception:
            return ''
        get_text = getattr(stt_provider, 'get_text', None) if stt_provider is not None else None
        if not callable(get_text):
            return ''
        ext_map = {
            'audio/wav': '.wav',
            'audio/x-wav': '.wav',
            'audio/ogg': '.ogg',
            'audio/mpeg': '.mp3',
            'audio/mp3': '.mp3',
            'audio/mp4': '.m4a',
            'audio/m4a': '.m4a',
            'audio/aac': '.aac',
            'audio/amr': '.amr',
            'audio/webm': '.webm',
        }
        suffix = ext_map.get(str(mime_type or '').lower(), '.m4a')
        tmp_path = None

        def _write_temp_audio() -> str:
            with tempfile.NamedTemporaryFile(prefix='mobile-moment-', suffix=suffix, delete=False) as handle:
                handle.write(raw_bytes)
                return handle.name

        def _remove_temp_audio(path: str) -> None:
            try:
                os.unlink(path)
            except OSError:
                pass

        try:
            tmp_path = await asyncio.to_thread(_write_temp_audio)
            out = get_text(tmp_path)
            if inspect.isawaitable(out):
                out = await asyncio.wait_for(out, timeout=15.0)
            return _clean(out, 600)
        except Exception:
            return ''
        finally:
            if tmp_path:
                await asyncio.to_thread(_remove_temp_audio, tmp_path)

    def _mobile_moment_dedup_lookup(self, user_id: str, idempotency_key: str, *, now: float) -> dict[str, Any] | None:
        if not user_id or not idempotency_key:
            return None
        with self._mobile_state_lock:
            cache = getattr(self, '_mobile_moment_dedup', None)
            if not isinstance(cache, OrderedDict):
                return None
            expired_keys = [
                key for key, (ts, _data) in cache.items()
                if now - ts > MOBILE_MOMENT_DEDUP_TTL_SECONDS
            ]
            for key in expired_keys:
                cache.pop(key, None)
            entry = cache.get((user_id, idempotency_key))
            if entry is None:
                return None
            cache.move_to_end((user_id, idempotency_key))
            return dict(entry[1])

    def _mobile_moment_dedup_store(self, user_id: str, idempotency_key: str, data: dict[str, Any], *, now: float) -> None:
        if not user_id or not idempotency_key:
            return
        with self._mobile_state_lock:
            cache = getattr(self, '_mobile_moment_dedup', None)
            if not isinstance(cache, OrderedDict):
                cache = OrderedDict()
                self._mobile_moment_dedup = cache
            cache[(user_id, idempotency_key)] = (now, dict(data))
            cache.move_to_end((user_id, idempotency_key))
            while len(cache) > MOBILE_MOMENT_DEDUP_MAX_ENTRIES:
                cache.popitem(last=False)

    async def mobile_moment(self) -> tuple[dict[str, Any], int]:
        """Accept a mobile moment payload, label voice/photo accurately, and fan out to subscribers."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        user_id = _clean(auth.get('user_id'), 120)
        raw_payload = dict(payload) if isinstance(payload, dict) else {}
        received_at = time.time()
        idempotency_key = _clean(raw_payload.get('idempotency_key'), 128)
        if idempotency_key:
            cached = self._mobile_moment_dedup_lookup(user_id, idempotency_key, now=received_at)
            if cached is not None:
                return ({'ok': True, 'data': {**cached, 'deduplicated': True}}, 200)
        media_kind, media_b64, media_mime = self._classify_mobile_moment_media(raw_payload)
        caption = _clean(raw_payload.get('caption') or raw_payload.get('text'), 1000)
        transcript = _clean(
            raw_payload.get('transcript') or raw_payload.get('voice_transcript') or raw_payload.get('speech_text'),
            600,
        )
        if media_kind == 'voice' and not transcript and media_b64:
            transcript = await self._mobile_transcribe_moment_audio(media_b64, mime_type=media_mime)

        media_label = '[附带手机语音]' if media_kind == 'voice' else ('[附带手机照片]' if media_kind == 'photo' else '')
        summary_parts: list[str] = []
        if caption:
            summary_parts.append(caption)
        if media_label:
            summary_parts.append(media_label)
        if media_kind == 'voice' and transcript:
            summary_parts.append(f'转写：{transcript}')
        duration_sec: float | None = None
        for duration_key in ('duration_seconds', 'audio_duration_sec'):
            raw_dur = raw_payload.get(duration_key)
            if raw_dur is not None and not isinstance(raw_dur, bool):
                parsed_dur = _number(raw_dur, float('nan'))
                if math.isfinite(parsed_dur) and parsed_dur > 0:
                    duration_sec = round(parsed_dur, 1)
                    break
        if duration_sec is None:
            raw_ms = raw_payload.get('duration_ms')
            if raw_ms is not None and not isinstance(raw_ms, bool):
                dur_ms = _number(raw_ms, float('nan'))
                if math.isfinite(dur_ms) and dur_ms > 0:
                    duration_sec = round(dur_ms / 1000.0, 1)
        if media_kind == 'voice' and duration_sec is not None and duration_sec > 0:
            summary_parts.append(f'{int(round(duration_sec))}秒')
        loc = raw_payload.get('location')
        if isinstance(loc, dict):
            loc_label = _clean(loc.get('label') or loc.get('place_name') or loc.get('city'), 60)
            if loc_label:
                summary_parts.append(f'地点：{loc_label}')
        weather_hint = _clean(raw_payload.get('weather_hint'), 80)
        if weather_hint:
            summary_parts.append(f'天气：{weather_hint}')
        kind_tag = _clean(raw_payload.get('kind'), 32) or (media_kind if media_kind != 'none' else 'moment')
        summary_text = (
            f'[手机此刻动态/{kind_tag}] ' + ' · '.join(summary_parts)
            if summary_parts
            else f'[手机此刻动态/{kind_tag}]'
        )
        moment_id = _clean(raw_payload.get('moment_id'), 80) or f'mom_{uuid4().hex[:16]}'
        wants_deliver_to_chat = raw_payload.get('deliver_to_chat') is True

        bus = self._mobile_extension_bus()
        emitted: dict[str, Any] = {'results': [], 'merged': {}}
        if bus is not None and bus.events.has_subscribers('moment.created'):
            event_payload: dict[str, Any] = {
                **raw_payload,
                'moment_id': moment_id,
                'user_id': user_id,
                'media_kind': media_kind,
                'media_label': media_label,
                'summary_text': summary_text,
                'deliver_to_chat': wants_deliver_to_chat,
                'payload': raw_payload,
                'created_at': received_at,
                'received_at': received_at,
            }
            if idempotency_key:
                event_payload['idempotency_key'] = idempotency_key
            if duration_sec is not None:
                event_payload['duration_seconds'] = duration_sec
            if transcript:
                event_payload['transcript'] = transcript
            if caption:
                event_payload.setdefault('caption', caption)
                event_payload.setdefault('text', caption)
            if media_kind == 'voice':
                if media_b64:
                    event_payload['audio_base64'] = media_b64
                # Never misclassify voice audio bytes as an image payload.
                event_payload.pop('image_base64', None)
            elif media_kind == 'photo' and media_b64:
                event_payload.setdefault('image_base64', media_b64)
                event_payload.setdefault('media_base64', media_b64)
            emitted = await bus.emit_event('moment.created', event_payload)

        delivered_to_chat = False
        if wants_deliver_to_chat:
            try:
                api = self.v2_host_api() if callable(getattr(self, 'v2_host_api', None)) else None
                rec_fn = getattr(api, 'record_reality_touch_output', None) if api is not None else None
                if callable(rec_fn):
                    rec = rec_fn(user_id, summary_text, source='mobile_moment', delivered_at=received_at)
                    if inspect.isawaitable(rec):
                        rec = await rec
                    if isinstance(rec, dict) and (rec.get('recorded') is True or rec.get('ok') is True):
                        delivered_to_chat = True
            except Exception as exc:
                logger.warning('[RealityCompanion] 手机此刻动态回写对话失败: %s', _clean(exc, 160))

        merged = emitted.get('merged') if isinstance(emitted.get('merged'), dict) else {}
        results = emitted.get('results') if isinstance(emitted.get('results'), list) else []
        pinned = bool(merged.get('pinned') or merged.get('pinned_to_map'))
        pin_id = str(merged.get('pin_id') or merged.get('map_pin_id') or '')
        final_moment_id = _clean(merged.get('moment_id'), 80) or moment_id
        moment_kind = _clean(raw_payload.get('kind'), 32).lower() or (media_kind if media_kind != 'none' else 'text')
        data: dict[str, Any] = {
            **merged,
            'moment_id': final_moment_id,
            'received_at': received_at,
            'deduplicated': False,
            'kind': moment_kind,
            'media_kind': media_kind,
            'media_label': media_label,
            'transcript': transcript,
            'summary_text': summary_text,
            'delivered_to_chat': bool(delivered_to_chat or merged.get('delivered_to_chat')),
            'pinned': pinned,
            'pin_id': pin_id,
            'pinned_to_map': pinned,
            'map_pin_id': pin_id,
            'extension_results': results,
        }
        if duration_sec is not None:
            data['duration_seconds'] = duration_sec
        if idempotency_key:
            data['idempotency_key'] = idempotency_key
            self._mobile_moment_dedup_store(user_id, idempotency_key, data, now=received_at)
        return ({'ok': True, 'data': data}, 200)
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
            return self._mobile_json_error('配对尝试过于频繁，请稍后再试', 429)
        token = self._mobile_token_from_request()
        auth = await asyncio.to_thread(self._mobile_authorize, allow_pairing=True, token=token)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error('配对令牌无效', 401)
        payload = await self._mobile_request_payload()
        auth = await asyncio.to_thread(self._mobile_authorize, allow_pairing=True, token=token)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error('配对令牌无效', 401)
        requested_user = _clean(payload.get('user_id'), 120)
        configured_user = await asyncio.to_thread(self._mobile_allowed_user_id)
        if not configured_user:
            return self._mobile_json_error('未配置可配对的主要用户 ID', 400)
        if requested_user and requested_user != configured_user:
            return self._mobile_json_error('请求绑定的用户与网关配置不一致', 403)
        user_id = configured_user
        context_getter = getattr(self, 'v2_host_api', None)
        try:
            api = context_getter() if callable(context_getter) else None
        except Exception as exc:
            logger.warning('[RealityCompanion] 获取 V2 移动端绑定上下文失败: %s', _clean(exc, 160))
            return self._mobile_json_error('暂时无法校验陪伴用户授权', 503)
        checker = getattr(api, 'reality_mobile_context', None) if api is not None else None
        if not callable(checker):
            return self._mobile_json_error('V2 未提供移动端身份校验', 503)
        try:
            host_context = checker(user_id)
        except Exception as exc:
            logger.warning('[RealityCompanion] 校验 V2 移动端绑定用户失败: %s', _clean(exc, 160))
            return self._mobile_json_error('暂时无法校验陪伴用户授权', 503)
        if (not isinstance(host_context, dict)
                or host_context.get('schema') != 'companion.reality-mobile-context.v1'
                or host_context.get('user_id') != user_id):
            return self._mobile_json_error('该用户没有可验证的 V2 私聊身份', 403)
        now = time.time()
        req_platform = _clean(payload.get('platform') or payload.get('client_platform'), 24)
        creds = self._mobile_issue_device_credentials(
            user_id,
            device_name=_clean(payload.get('device_name'), 100),
            device_id=_clean_device_id(payload.get('device_id')),
            platform=req_platform,
            now=now,
        )
        self._mobile_pair_rate_limited(succeeded=True)
        # Return the session immediately; the Android client fetches the full
        # capability status on its next request after pairing succeeds.
        result = await self._mobile_status_response(
            creds['session'], session_token=creds['session_token'], discover_capabilities=False)
        result['data']['session_token'] = creds['session_token']
        result['data']['session_expires_at'] = creds['session_expires_at']
        result['data']['refresh_token'] = creds['refresh_token']
        result['data']['refresh_expires_at'] = creds['refresh_expires_at']
        result['data']['device_id'] = creds['device_id']
        result['data']['platform'] = creds['platform']
        result['data']['api_version'] = MOBILE_API_VERSION
        logger.info('[RealityCompanion] 移动端已配对: user=%s platform=%s device=%s', user_id, creds['platform'], creds['device_name'])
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
                    native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native', 'ios_native', 'ios-native'}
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
            native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native', 'ios_native', 'ios-native'}
            if mode == 'call' and urlsplit(room_url).scheme.lower() != 'https' and (not (native_client and self._mobile_proxy_rooms_enabled())):
                return self._mobile_json_error('视频通话需要 HTTPS 安全地址，才能由手机浏览器安全申请摄像头和麦克风', 409)
            bus = self._mobile_extension_bus()
            if bus is not None:
                bus.emit_event_nowait('activity.interaction', {
                    'schema': 'cep.activity.v1',
                    'extension': 'together',
                    'source': 'together',
                    'kind': 'together_room_created',
                    'user_id': user_id,
                    'mode': mode,
                    'co_present': True,
                    'active': True,
                })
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
        native_client = _clean(payload.get('client'), 40).lower() in {'android_native', 'android-native', 'ios_native', 'ios-native'}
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

    @staticmethod
    def _mobile_game_error_message(code: str, fallback: str) -> str:
        return {
            "game_not_found": "找不到对应的游戏房间",
            "game_not_found_in_scope": "找不到当前会话对应的游戏房间",
            "external_game_plugin_missing": "请通过 CEP 注册并启用移动游戏 Provider",
            "mobile_request_id_required": "创建游戏需要保持不变的 request_id",
            "mobile_request_id_conflict": "对局请求参数与上次不一致，请重新选择游戏后开局",
            "mobile_game_unavailable": "移动游戏 Provider 暂不可用",
            "mobile_game_not_authorized": "当前私聊尚未授权此游戏",
            "mobile_game_timeout": "游戏房间准备超时，请稍后重试",
            "mobile_together_result_unknown": "对局准备超时，状态暂未同步，请稍后重试",
        }.get(code, fallback)

    def _external_game_available(self) -> bool:
        api = self.v2_host_api()
        checker = getattr(api, "companion_v2_external_game_available", None) if api is not None else None
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        return self._discover_external_game_provider() is not None

    def _mobile_game_unavailable_error(self) -> tuple[dict[str, Any], int]:
        body, status_code = self._mobile_json_error(
            "请通过 CEP 注册并启用移动游戏 Provider，也可以安装星光游戏伴侣。",
            503,
        )
        body["code"] = "external_game_plugin_missing"
        return body, status_code

    async def mobile_create_game_room(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error("未授权的移动端请求", 401)
        if not self._external_game_available():
            return self._mobile_game_unavailable_error()

        payload = await self._mobile_request_payload()
        game_type = _clean(payload.get("game_type"), 80)
        request_id = payload.get("request_id")
        if type(request_id) is not str or not _MOBILE_EXT_REQUEST_ID_RE.fullmatch(request_id):
            body, status_code = self._mobile_json_error(
                "创建游戏需要保持不变的 request_id",
                409,
            )
            body["code"] = "mobile_request_id_required"
            return body, status_code
        if not game_type:
            body, status_code = self._mobile_json_error("游戏类型不可用", 400)
            body["code"] = "mobile_game_invalid"
            return body, status_code

        api = self.v2_host_api()
        create_callback = getattr(api, "companion_v2_mobile_game_create", None)
        if not callable(create_callback):
            return self._mobile_game_unavailable_error()
        side = _clean(payload.get("side"), 32)
        difficulty = _clean(payload.get("difficulty"), 32)
        raw_ai_fill = payload.get("ai_fill")
        if not isinstance(raw_ai_fill, bool) and isinstance(payload.get("fill_ai"), bool):
            raw_ai_fill = payload.get("fill_ai")
        clean_options = self._sanitize_mobile_game_options(payload.get("options"))
        create_kwargs: dict[str, Any] = {"via_mobile_gateway": True}
        if side:
            create_kwargs["side"] = side
        if difficulty:
            create_kwargs["difficulty"] = difficulty
        if isinstance(raw_ai_fill, bool):
            create_kwargs["ai_fill"] = raw_ai_fill
        if clean_options:
            create_kwargs["options"] = clean_options
        try:
            filtered_create_kwargs = create_kwargs
            try:
                sig = inspect.signature(create_callback)
                if not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                    filtered_create_kwargs = {k: v for k, v in create_kwargs.items() if k in sig.parameters}
            except (TypeError, ValueError):
                pass
            response = await asyncio.wait_for(
                create_callback(
                    self._mobile_token_from_request(),
                    request_id,
                    game_type,
                    **filtered_create_kwargs,
                ),
                timeout=MOBILE_GAME_CREATE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            body, status_code = self._mobile_json_error(
                self._mobile_game_error_message(
                    "mobile_game_timeout",
                    "游戏房间创建超时，请保留原 request_id 稍后重试",
                ),
                504,
            )
            body["code"] = "mobile_game_timeout"
            body["uncertain"] = True
            return body, status_code
        except Exception as exc:
            code = _clean(getattr(exc, "code", ""), 100)
            message = self._mobile_game_error_message(code, _clean(exc, 180) or "游戏房间创建失败")
            status_code = 404 if code == "game_not_found_in_scope" else 409 if code else 503
            body, status_code = self._mobile_json_error(message, status_code)
            if code:
                body["code"] = code
            return body, status_code

        if not isinstance(response, dict) or response.get("state") != "succeeded":
            state = response.get("state") if isinstance(response, dict) else ""
            code = _clean(response.get("code"), 100) if isinstance(response, dict) else ""
            fallback = (
                "对局状态暂未同步，请稍后重试"
                if state == "unknown"
                else "游戏房间未能创建，请检查 Provider 状态与当前授权"
            )
            body, status_code = self._mobile_json_error(
                self._mobile_game_error_message(code, fallback),
                409,
            )
            if code:
                body["code"] = code
            body["uncertain"] = state == "unknown"
            return body, status_code

        result = response.get("result")
        if not isinstance(result, dict) or not result.get("url"):
            return self._mobile_json_error("游戏 Provider 没有返回可用房间链接", 503)
        result = dict(result)
        result["url"] = self._mobile_game_room_url_via_gateway(str(result.get("url") or ""))
        result["room_url"] = result["url"]
        result.setdefault("room_id", str(result.get("game_id") or ""))
        result.setdefault("game_type", game_type)
        result.setdefault("engine", "external_game_companion")
        result.setdefault("reused_room", False)
        result.setdefault("switched_game", False)
        result.setdefault("uncertain", False)
        return ({"ok": True, "data": result}, 200)

    @staticmethod
    def _sanitize_mobile_game_options(raw_options: Any) -> dict[str, Any]:
        if not isinstance(raw_options, Mapping):
            return {}
        sanitized: dict[str, Any] = {}
        for raw_key, raw_val in raw_options.items():
            if len(sanitized) >= 16:
                break
            if not isinstance(raw_key, str):
                continue
            key = _clean(raw_key, 48)
            if not key or key.startswith("__") or not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", key):
                continue
            if isinstance(raw_val, bool):
                sanitized[key] = raw_val
            elif isinstance(raw_val, int):
                sanitized[key] = raw_val
            elif isinstance(raw_val, float):
                if math.isfinite(raw_val):
                    sanitized[key] = raw_val
            elif isinstance(raw_val, str):
                sanitized[key] = _clean(raw_val, 128)
        return sanitized

    async def mobile_rematch_game_room(self, room_id: str = '') -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        if not self._external_game_available():
            return self._mobile_game_unavailable_error()
        payload = await self._mobile_request_payload()
        state = _mobile_request_state.get()
        resolved_room_id = _clean(
            room_id or (state.path_params.get('room_id') if state is not None else '') or payload.get('room_id'),
            128,
        )
        if not resolved_room_id:
            return self._mobile_json_error('缺少游戏房间编号', 400)
        force = payload.get('force') is True
        side = _clean(payload.get('side'), 32)
        difficulty = _clean(payload.get('difficulty'), 32)
        raw_ai_fill = payload.get('ai_fill')
        if not isinstance(raw_ai_fill, bool) and isinstance(payload.get('fill_ai'), bool):
            raw_ai_fill = payload.get('fill_ai')
        clean_options = self._sanitize_mobile_game_options(payload.get('options'))
        callback = getattr(self.v2_host_api(), 'companion_v2_mobile_game_rematch', None)
        if not callable(callback):
            return self._mobile_json_error('当前版本暂不支持游戏房间再来一局', 503)
        rematch_kwargs: dict[str, Any] = {'force': force, 'via_mobile_gateway': True}
        if side:
            rematch_kwargs['side'] = side
        if difficulty:
            rematch_kwargs['difficulty'] = difficulty
        if isinstance(raw_ai_fill, bool):
            rematch_kwargs['ai_fill'] = raw_ai_fill
        if clean_options:
            rematch_kwargs['options'] = clean_options
        filtered_rematch_kwargs = rematch_kwargs
        try:
            sig = inspect.signature(callback)
            if not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                filtered_rematch_kwargs = {k: v for k, v in rematch_kwargs.items() if k in sig.parameters}
        except (TypeError, ValueError):
            pass
        try:
            response = await asyncio.wait_for(
                callback(
                    self._mobile_token_from_request(),
                    resolved_room_id,
                    **filtered_rematch_kwargs,
                ),
                timeout=MOBILE_GAME_CREATE_TIMEOUT_SECONDS,
            )
            result = response.get('result') if isinstance(response, dict) else None
        except asyncio.TimeoutError:
            body, status_code = self._mobile_json_error(
                self._mobile_game_error_message('mobile_game_timeout', '新一局准备超时，请稍后重试'),
                504,
            )
            body['code'] = 'mobile_game_timeout'
            return body, status_code
        except Exception as exc:
            code = _clean(getattr(exc, 'code', ''), 100)
            if code:
                status = 404 if code in {'game_not_found', 'game_not_found_in_scope'} else 409
                body, status_code = self._mobile_json_error(self._mobile_game_error_message(code, str(exc)), status)
                body['code'] = code
                return body, status_code
            logger.exception('[RealityCompanion] 手机游戏再来一局失败: %s', _clean(exc, 180))
            return self._mobile_json_error('再来一局启动失败', 500)
        if not isinstance(result, dict) or not result.get('url'):
            return self._mobile_json_error('游戏伴侣没有返回新一局链接', 503)
        result = dict(result)
        result['url'] = self._mobile_game_room_url_via_gateway(str(result.get('url') or ''))
        return ({'ok': True, 'data': result}, 200)

    async def mobile_leave_game_room(self, room_id: str = '') -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        state = _mobile_request_state.get()
        resolved_room_id = _clean(
            room_id or (state.path_params.get('room_id') if state is not None else '') or payload.get('room_id'),
            128,
        )
        if not resolved_room_id:
            return self._mobile_json_error('缺少游戏房间编号', 400)
        reason = _clean(payload.get('reason'), 48) or 'mobile_leave'
        callback = getattr(self.v2_host_api(), 'companion_v2_mobile_game_leave', None)
        if not callable(callback):
            return self._mobile_json_error('当前版本暂不支持退出游戏房间接口', 503)
        try:
            result = await asyncio.wait_for(
                callback(
                    self._mobile_token_from_request(),
                    resolved_room_id,
                    reason=reason,
                ),
                timeout=MOBILE_GAME_CREATE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            body, status_code = self._mobile_json_error(
                self._mobile_game_error_message('mobile_game_timeout', '退出游戏房间超时，请稍后重试'),
                504,
            )
            body['code'] = 'mobile_game_timeout'
            return body, status_code
        except Exception as exc:
            code = _clean(getattr(exc, 'code', ''), 100)
            if code:
                status = (
                    403 if code == 'mobile_game_not_authorized'
                    else 404 if code in {'game_not_found', 'game_not_found_in_scope'}
                    else 409
                )
                body, status_code = self._mobile_json_error(self._mobile_game_error_message(code, str(exc)), status)
                body['code'] = code
                return body, status_code
            logger.warning('[RealityCompanion] 退出游戏房间失败: %s', type(exc).__name__)
            return self._mobile_json_error('退出游戏房间失败', 500)
        data = dict(result) if isinstance(result, dict) else {'room_id': resolved_room_id, 'closed': True}
        return ({'ok': True, 'data': data}, 200)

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
        if service not in {"together", "game", "ext_game"}:
            return ""
        if service in {"game", "ext_game"}:
            from ...mobile_game import external_game_local_base_url

            context = getattr(self, "context", None) or getattr(
                getattr(self, "controller", None), "context", None
            )
            base = external_game_local_base_url(context)
            if base:
                self._mobile_room_upstream_cache[service] = base
            else:
                self._mobile_room_upstream_cache.pop(service, None)
            return base

        plugin = self.native_extension("together")
        base = ""
        if plugin is not None:
            room_server = getattr(plugin, "room_server", None)
            base = str(getattr(room_server, "local_base_url", "") or "")
            if not base:
                getter = getattr(plugin, "_room_base_url", None)
                base = str(getter() or "") if callable(getter) else ""
        base = base.strip().rstrip("/")
        try:
            parsed = urlsplit(base)
            if parsed.hostname in {"127.0.0.1", ""}:
                netloc = "127.0.0.1" if parsed.port is None else f"127.0.0.1:{parsed.port}"
                base = urlunsplit((parsed.scheme or "http", netloc, parsed.path, "", ""))
        except Exception:
            pass
        if base:
            self._mobile_room_upstream_cache[service] = base
        else:
            self._mobile_room_upstream_cache.pop(service, None)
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
        """Forward browser headers while keeping mobile credentials strictly on the gateway side."""
        forward_headers: dict[str, str] = {}
        for key in (
            'Range',
            'Content-Type',
            'Accept',
            'Accept-Encoding',
            'If-None-Match',
            'If-Modified-Since',
            'Referer',
            'User-Agent',
            'X-Together-Room',
            'X-Together-Resume',
        ):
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

    def _mobile_game_room_url_via_gateway(self, room_url: str) -> str:
        """Rewrite game room URLs under ``/game-proxy/s/room/...`` to isolate static assets."""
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
            target_path = parsed.path
            if target_path.startswith('/room/') and not target_path.startswith(f'{MOBILE_GAME_PROXY_PREFIX}/'):
                target_path = f'{MOBILE_GAME_PROXY_ROOM_PREFIX}{target_path}'
            path = f"{base.path.rstrip('/')}{target_path}"
            query = f'?{parsed.query}' if parsed.query else ''
            return f'{base.scheme}://{base.netloc}{path}{query}'
        except Exception:
            return fallback

    @staticmethod
    def _strip_mobile_game_proxy_prefix(path_only: str) -> str:
        """Map isolated ``/game-proxy(/s)?/*`` paths back to upstream ``/*`` paths."""
        for prefix in (MOBILE_GAME_PROXY_ROOM_PREFIX, MOBILE_GAME_PROXY_PREFIX):
            if path_only.startswith(f'{prefix}/'):
                stripped = path_only[len(prefix):]
                if stripped.startswith(('/room/', '/api/room/', '/assets/')):
                    return stripped
        return path_only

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
        upstream_raw_path = (
            MobileGatewayMixin._strip_mobile_game_proxy_prefix(raw_path_only)
            if service in ('game', 'ext_game')
            else raw_path_only
        )
        upstream_decoded_path = (
            MobileGatewayMixin._strip_mobile_game_proxy_prefix(decoded_path)
            if service in ('game', 'ext_game')
            else decoded_path
        )
        normalized = posixpath.normpath(upstream_decoded_path)
        if not normalized.startswith('/') or normalized.startswith('//'):
            return None, None, 400
        normalized_with_slash = (
            f'{normalized}/'
            if upstream_decoded_path.endswith('/') and normalized != '/'
            else normalized
        )
        exact_allowed = MOBILE_PROXY_ALLOWED_EXACT.get(service, ())
        prefix_allowed = MOBILE_PROXY_ALLOWED_PREFIXES.get(service, ())
        if normalized not in exact_allowed and not any(
            normalized_with_slash.startswith(prefix) and len(normalized_with_slash) > len(prefix)
            for prefix in prefix_allowed
        ):
            return None, None, 403
        return upstream_raw_path, raw_query, 0

    @staticmethod
    def _decode_mobile_proxy_error_body(
        raw_body: bytes,
        content_encoding: str,
        max_bytes: int,
    ) -> tuple[bytes, str | None]:
        """Safely decode or pass through bounded upstream 4xx/5xx error payloads.

        When ``auto_decompress=False`` is active on the proxy request, slicing raw
        compressed bytes without ``Content-Encoding`` delivers binary garbage to
        the client. Decompress ``gzip``/``deflate``/``br`` with a strict output
        ceiling (``max_bytes``) so decompression bombs cannot allocate unbounded
        memory; for unknown/corrupt encodings, only preserve ``Content-Encoding``
        when the payload fits unsliced within ``max_bytes``.
        """
        enc = str(content_encoding or '').strip().lower()
        if not enc or enc == 'identity':
            return raw_body[:max_bytes], None
        if enc in ('gzip', 'x-gzip'):
            try:
                decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
                return decompressor.decompress(raw_body, max_bytes), None
            except zlib.error:
                return (raw_body, enc) if len(raw_body) <= max_bytes else (b'', None)
        if enc == 'deflate':
            for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
                try:
                    decompressor = zlib.decompressobj(wbits)
                    return decompressor.decompress(raw_body, max_bytes), None
                except zlib.error:
                    continue
            return (raw_body, enc) if len(raw_body) <= max_bytes else (b'', None)
        if enc == 'br':
            try:
                import brotli  # type: ignore[import-not-found]
                decompressor_cls = getattr(brotli, 'Decompressor', None)
                if callable(decompressor_cls):
                    decompressor = decompressor_cls()
                    out = bytearray()
                    view = memoryview(raw_body)
                    step = 4096
                    for offset in range(0, len(view), step):
                        remaining = max_bytes - len(out)
                        if remaining <= 0:
                            break
                        chunk_in = bytes(view[offset:offset + step])
                        try:
                            piece = decompressor.process(chunk_in, output_buffer_limit=remaining)
                        except TypeError:
                            piece = decompressor.process(chunk_in)
                        if piece:
                            out.extend(piece[:remaining])
                        if len(out) >= max_bytes:
                            break
                    return bytes(out[:max_bytes]), None
                if len(raw_body) <= max_bytes:
                    return brotli.decompress(raw_body)[:max_bytes], None
                return b'', None
            except Exception:
                return (raw_body, enc) if len(raw_body) <= max_bytes else (b'', None)
        return (raw_body, enc) if len(raw_body) <= max_bytes else (b'', None)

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
        for sensitive_key in list(forward_headers.keys()):
            if sensitive_key.lower() in {'authorization', 'x-companion-mobile-token', 'cookie'}:
                forward_headers.pop(sensitive_key, None)
        body = await aio_request.read() if aio_request.can_read_body else None
        shared_session = self._mobile_proxy_session
        if shared_session is not None and not getattr(shared_session, 'closed', False):
            session = shared_session
            close_session = False
        else:
            session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(
                    total=None,
                    connect=10.0,
                    sock_connect=10.0,
                    sock_read=MOBILE_PROXY_SOCK_READ_TIMEOUT_SECONDS,
                )
            )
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
                auto_decompress=False,
            ) as response:
                if response.status >= 400:
                    error_body = await response.read()
                    decoded_body, preserved_encoding = self._decode_mobile_proxy_error_body(
                        error_body,
                        response.headers.get('Content-Encoding') or '',
                        MOBILE_MAX_BODY_BYTES,
                    )
                    error_headers = {'Content-Encoding': preserved_encoding} if preserved_encoding else None
                    return web.Response(
                        status=response.status,
                        body=decoded_body,
                        content_type=response.content_type or 'text/plain',
                        headers=error_headers,
                    )
                passthrough_headers: dict[str, str] = {}
                for header in (
                    'Content-Type',
                    'Content-Range',
                    'Accept-Ranges',
                    'Cache-Control',
                    'Content-Disposition',
                    'ETag',
                    'Last-Modified',
                    'Content-Encoding',
                    'Vary',
                    'X-Content-Type-Options',
                ):
                    value = response.headers.get(header)
                    if value:
                        passthrough_headers[header] = value
                if response.status == 204:
                    passthrough_headers.pop('Content-Type', None)
                    passthrough_headers.pop('Content-Encoding', None)
                if response.status in (204, 304) or str(getattr(aio_request, 'method', '') or '').upper() == 'HEAD':
                    return web.Response(
                        status=response.status,
                        reason=response.reason,
                        headers=passthrough_headers,
                    )
                stream = web.StreamResponse(status=response.status, reason=response.reason)
                for header, value in passthrough_headers.items():
                    stream.headers[header] = value
                if service == 'together' and response.status == 200 and raw_path_only.startswith('/join/'):
                    self._mobile_attach_together_avatar_cookie(aio_request, stream, raw_path_only)
                await stream.prepare(aio_request)
                prepared = True
                async for chunk in response.content.iter_chunked(64 * 1024):
                    await stream.write(chunk)
                await stream.write_eof()
                return stream
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
                transport = getattr(aio_request, 'transport', None)
                disconnected = (transport.is_closing() if transport is not None
                                else isinstance(aio_request, web.Request))
                if disconnected:
                    logger.debug(
                        '[RealityCompanion] 房间代理客户端提前断开: service=%s path=%s',
                        service, _clean(raw_path_only, 120),
                    )
                    return stream if prepared else web.Response(status=499)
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

    def _mobile_game_end_by_token(self, access_token: str, *, reason: str = 'proxy_leave') -> bool:
        api = self.v2_host_api()
        ender = getattr(api, 'companion_v2_mobile_game_end_by_token', None) if api is not None else None
        if not callable(ender):
            return False
        try:
            res = ender(access_token, reason=reason)
            return bool(res.get('ended')) if isinstance(res, dict) else bool(res)
        except Exception:
            return False

    @staticmethod
    def _extract_mobile_game_leave_token(raw_target: Any) -> str:
        if not isinstance(raw_target, str):
            return ''
        path_only, _, _ = raw_target.partition('?')
        path_only = MobileGatewayMixin._strip_mobile_game_proxy_prefix(path_only)
        if not path_only.startswith('/api/room/'):
            return ''
        parts = [seg for seg in path_only.split('/') if seg]
        if len(parts) != 4 or parts[0] != 'api' or parts[1] != 'room' or parts[3] != 'leave':
            return ''
        token = unquote(parts[2]).strip()
        if (
            not token
            or len(token) > 160
            or '/' in token
            or '..' in token
            or any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in token)
        ):
            return ''
        return token

    async def _mobile_game_room_proxy(self, aio_request: Any) -> Any:
        """Proxy game room paths to the active CEP mobile game provider."""
        service = 'ext_game' if self._mobile_room_upstream('ext_game') else 'game'
        leave_token = ''
        is_beacon = False
        explicit_release = False
        leave_reason = 'proxy_leave'
        method = str(getattr(aio_request, 'method', '') or '').upper()
        if method == 'POST':
            raw_target = getattr(aio_request, 'raw_path', '') or getattr(aio_request, 'path', '')
            leave_token = self._extract_mobile_game_leave_token(raw_target)
            if leave_token:
                if getattr(aio_request, 'can_read_body', False) and callable(getattr(aio_request, 'read', None)):
                    try:
                        raw_body = await aio_request.read()
                        if isinstance(raw_body, (bytes, bytearray)) and 0 < len(raw_body) <= 8192:
                            parsed = json.loads(raw_body.decode('utf-8'))
                            if isinstance(parsed, dict):
                                is_beacon = parsed.get('beacon') is True
                                explicit_release = parsed.get('release') is True
                                body_reason = _clean(parsed.get('reason'), 48)
                                if body_reason:
                                    leave_reason = body_reason
                    except Exception:
                        pass
                if '?' in str(raw_target):
                    qs = parse_qs(str(raw_target).partition('?')[2], keep_blank_values=False)
                    if not explicit_release and any(v.lower() in {'1', 'true'} for v in qs.get('release', ())):
                        explicit_release = True
                    if not is_beacon and any(v.lower() in {'1', 'true'} for v in qs.get('beacon', ())):
                        is_beacon = True

        response = await self._mobile_room_proxy(aio_request, service)
        if leave_token:
            status = int(getattr(response, 'status', 0) or 0)
            response_released = False
            resp_body = getattr(response, 'body', None)
            if isinstance(resp_body, (bytes, bytearray)) and 0 < len(resp_body) <= 8192:
                try:
                    resp_json = json.loads(resp_body.decode('utf-8'))
                    if isinstance(resp_json, dict) and resp_json.get('released') is True:
                        response_released = True
                except Exception:
                    pass
            if 200 <= status < 300:
                if explicit_release or response_released or not is_beacon:
                    self._mobile_game_end_by_token(leave_token, reason=leave_reason)
            elif status in (404, 410) and (explicit_release or not is_beacon):
                self._mobile_game_end_by_token(leave_token, reason='proxy_leave_gone')
        return response

    async def _mobile_game_assets_proxy(self, aio_request: Any) -> Any:
        """Dedicated game static assets route isolated from together room assets."""
        service = 'ext_game' if self._mobile_room_upstream('ext_game') else 'game'
        return await self._mobile_room_proxy(aio_request, service)

    async def _mobile_room_assets_proxy(self, aio_request: Any) -> Any:
        referer = str(aio_request.headers.get("Referer") or "")
        if "/game-proxy/" in referer or "/room/" in referer:
            service = "ext_game" if self._mobile_room_upstream("ext_game") else "game"
            return await self._mobile_room_proxy(aio_request, service)
        if "/join/" in referer:
            return await self._mobile_room_proxy(aio_request, "together")
        first = await self._mobile_room_proxy(aio_request, "together")
        if first.status < 400 or first.status in (400, 403):
            return first
        if self._mobile_room_upstream("ext_game"):
            return await self._mobile_room_proxy(aio_request, "ext_game")
        return first

    async def mobile_extensions(self) -> tuple[dict[str, Any], int]:
        """Return the active CEP v1 mobile extension catalog for dynamic client discovery."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        bus = self._mobile_extension_bus()
        if bus is None or not callable(getattr(bus, 'mobile_extension_catalog', None)):
            return ({'ok': True, 'data': {
                'cep_version': CEP_V1_PROTOCOL_VERSION,
                'cep_v2_version': CEP_PROTOCOL_VERSION,
                'supported_cep_versions': list(SUPPORTED_CEP_VERSIONS),
                'gateway_extensions': [],
                'actions': {},
                'media_resolvers': [],
                'game_providers': [],
            }}, 200)
        return ({'ok': True, 'data': bus.mobile_extension_catalog()}, 200)

    async def _mobile_aiohttp_ext_action(self, aio_request: Any) -> Any:
        """Authorize the paired device and read its action payload through the gateway."""
        auth = self._mobile_authorize_aiohttp_request(aio_request, allow_query_token=False)
        if not auth:
            return self._mobile_aiohttp_response(
                self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
            )

        async def handle_action() -> tuple[dict[str, Any], int]:
            state = _mobile_request_state.get()
            assert state is not None
            return await self._mobile_invoke_extension_action(
                state.path_params.get('namespace'),
                state.path_params.get('action'),
                state.payload,
                auth=auth,
                session_token=self._mobile_token_from_request(),
                headers=state.headers,
            )

        # Enforce the limit during the read for chunked bodies too. The shared
        # parser checks the inclusive limit across aiohttp versions.
        bounded_request = aio_request.clone(client_max_size=MOBILE_MAX_BODY_BYTES + 1)
        return await self._mobile_aiohttp_dispatch(bounded_request, handler=handle_action)

    async def _mobile_invoke_extension_action(
        self,
        namespace: Any,
        action: Any,
        payload: Any,
        *,
        auth: dict[str, Any],
        session_token: str,
        headers: dict[str, str] | None = None,
    ) -> tuple[dict[str, Any], int]:
        namespace = _clean(namespace, 65).lower()
        action = _clean(action, 65)
        if not namespace or not action:
            return self._mobile_json_error_v2(
                '缺少扩展命名空间或动作名称', 400, code='invalid_argument',
            )
        if not isinstance(payload, dict):
            return self._mobile_json_error_v2('动作数据必须是 JSON 对象', 400, code='invalid_argument')
        bus = self._mobile_extension_bus()
        invoke = getattr(bus, 'invoke_mobile_action', None)
        if not callable(invoke):
            return self._mobile_json_error_v2(
                '扩展动作总线不可用', 404, code='extension_action_not_found',
            )
        auth_ctx = self._mobile_build_extension_auth_ctx(
            namespace, auth=auth, session_token=session_token, headers=headers,
        )
        try:
            result = await invoke(namespace, action, payload, auth_ctx=auth_ctx)
        except KeyError:
            return self._mobile_json_error_v2(
                '未注册该扩展动作或扩展未激活', 404, code='extension_action_not_found',
            )
        except asyncio.TimeoutError:
            return self._mobile_json_error_v2('扩展动作执行超时', 504, code='extension_action_timeout')
        except ValueError as exc:
            return self._mobile_json_error_v2(_clean(exc, 200) or '参数无效', 400, code='invalid_argument')
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                '[RealityCompanion] 扩展动作执行失败 ns=%s action=%s error=%s',
                namespace, action, type(exc).__name__,
            )
            return self._mobile_json_error_v2('扩展动作执行失败', 502, code='extension_action_failed')
        return ({
            'ok': True,
            'data': {
                'namespace': namespace,
                'action': action,
                'result': result,
            },
        }, 200)

    async def _mobile_extension_dispatch(self, aio_request: Any) -> Any:
        """Dynamically dispatch registered CEP v1 gateway extension prefixes; 404 otherwise."""
        if web is None:
            return None
        bus = self._mobile_extension_bus()
        if bus is None or not bus.gateway_extensions.has_extensions():
            return web.Response(status=404, text='Not Found', content_type='text/plain')
        raw_path = str(getattr(aio_request, 'path', '') or '')
        if not raw_path.startswith('/') or any(ch in raw_path for ch in ('\x00', '\r', '\n')):
            return web.Response(status=400, text='Bad Request', content_type='text/plain')
        matched = bus.gateway_extensions.match_prefix(raw_path)
        if matched is None:
            return web.Response(status=404, text='Not Found', content_type='text/plain')
        entry, subpath = matched
        headers_lower = {str(key).lower(): str(value) for key, value in getattr(aio_request, 'headers', {}).items()}
        host = str(getattr(aio_request, 'host', '') or '')
        remote_addr = str(getattr(aio_request, 'remote', '') or '')
        query_map: dict[str, str] = {}
        raw_query = getattr(aio_request, 'query', None)
        if raw_query is not None and hasattr(raw_query, 'items'):
            query_map = {str(k): str(v) for k, v in raw_query.items()}
        else:
            qs = str(getattr(aio_request, 'query_string', '') or '')
            if qs:
                query_map = {k: vals[0] for k, vals in parse_qs(qs, keep_blank_values=False).items() if vals}
        method = str(getattr(aio_request, 'method', 'GET') or 'GET').upper()
        is_ws = headers_lower.get('upgrade', '').lower() == 'websocket'
        allow_query_token = (method == 'GET') or is_ws
        state = _MobileRequestState(headers=headers_lower, host=host, remote_addr=remote_addr, query=query_map)
        ctx_token = _mobile_request_state.set(state)
        try:
            auth = self._mobile_authorize(allow_query_token=allow_query_token)
            session_token = self._mobile_token_from_request(allow_query=allow_query_token)
        finally:
            _mobile_request_state.reset(ctx_token)
        auth_ctx = self._mobile_build_extension_auth_ctx(
            entry.namespace,
            auth=auth,
            session_token=session_token,
            headers=headers_lower,
        )
        handler = entry.ws_handler if (is_ws and callable(entry.ws_handler)) else entry.http_handler
        if not callable(handler):
            return web.Response(status=404, text='Not Found', content_type='text/plain')
        try:
            result = handler(aio_request, subpath, auth_ctx)
            if inspect.isawaitable(result):
                result = await result
        except asyncio.CancelledError:
            raise
        except web.HTTPException:
            raise
        except Exception as exc:
            logger.warning(
                '[RealityCompanion] 网关扩展处理失败 ns=%s subpath=%s error=%s',
                entry.namespace,
                _clean(subpath, 120),
                type(exc).__name__,
            )
            return self._mobile_aiohttp_response(self._mobile_json_error('网关扩展处理失败', 502))
        if isinstance(result, web.StreamResponse):
            return result
        return self._mobile_aiohttp_response(result)

    async def _mobile_room_ws_proxy(self, aio_request: Any, *, forced_service: str = '') -> Any:
        if web is None or aiohttp is None:
            return web.Response(status=503, text='aiohttp unavailable', content_type='text/plain')
        if forced_service in {'ext_game', 'game', 'together'}:
            service = forced_service
        else:
            referer = str(aio_request.headers.get('Referer') or '')
            service = (
                'ext_game'
                if ('/game-proxy/' in referer or '/room/' in referer) and self._mobile_room_upstream('ext_game')
                else 'together'
            )
        upstream = self._mobile_room_upstream(service)
        if not upstream:
            label = 'game' if service in {'ext_game', 'game'} else 'together'
            return web.Response(status=503, text=f'{label} 房间服务不可用', content_type='text/plain')
        server_ws = web.WebSocketResponse(heartbeat=20.0, autoping=True, max_msg_size=MOBILE_PROXY_MAX_WS_BYTES)
        await server_ws.prepare(aio_request)
        shared_session = self._mobile_proxy_session
        if shared_session is not None and not getattr(shared_session, 'closed', False):
            session = shared_session
            close_session = False
        else:
            session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=10.0))
            close_session = True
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
            closers = (upstream_ws, session) if close_session else (upstream_ws,)
            for closer in closers:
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
        from .amap_geocode import normalize_to_wgs84
        from .mobile_life_signals_helper import normalize_mobile_coord_system
        incoming_coord_system = normalize_mobile_coord_system(
            payload.get('coord_system'), provider=payload.get('provider'),
        )
        latitude, longitude = normalize_to_wgs84(latitude, longitude, incoming_coord_system)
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
        raw_place = payload.get('place') if isinstance(payload.get('place'), dict) else {}
        place = {'matched': bool(raw_place.get('matched')), 'name': _clean(raw_place.get('name'), 40), 'kind': _clean(raw_place.get('kind'), 24), 'distance_m': max(0.0, min(100000.0, _number(raw_place.get('distance_m')))), 'radius_m': max(20.0, min(5000.0, _number(raw_place.get('radius_m'), 150.0))), 'confidence': _clean(raw_place.get('confidence'), 32), 'aliases': [_clean(item, 40) for item in list(raw_place.get('aliases') or [])[:8] if _clean(item, 40)], 'parent_name': _clean(raw_place.get('parent_name'), 40)}
        item = {
            'latitude': latitude,
            'longitude': longitude,
            'accuracy_m': max(0.0, min(100000.0, accuracy)) if math.isfinite(accuracy) else 0.0,
            'altitude_m': altitude if altitude is not None and math.isfinite(altitude) else None,
            'speed_mps': max(0.0, min(1000.0, speed)) if math.isfinite(speed) else 0.0,
            'bearing': bearing % 360.0 if bearing is not None and math.isfinite(bearing) else None,
            'label': _clean(payload.get('label'), 40),
            'place': place,
            'captured_at': captured_at,
            'received_at': now,
        }
        for flat_key, limit in (
            ('motion_state', 32),
            ('geofence_event', 32),
            ('travel_phase', 32),
            ('travel_mode', 32),
            ('stay_mode', 24),
            ('coord_system', 24),
            ('provider', 32),
        ):
            val = _clean(payload.get(flat_key), limit).lower()
            if val:
                item[flat_key] = val
        explicit_home_base = _normalize_home_base(payload.get('home_base'))
        if explicit_home_base is not None:
            item['home_base'] = explicit_home_base
        if payload.get('baro_hpa') is not None:
            baro = _number(payload.get('baro_hpa'), float('nan'))
            if math.isfinite(baro) and 300.0 <= baro <= 1200.0:
                item['baro_hpa'] = round(baro, 2)
        if 'airplane_mode' in payload and isinstance(payload.get('airplane_mode'), bool):
            item['airplane_mode'] = payload['airplane_mode']
        report_travel_payload = self._extract_mobile_report_travel_payload(payload)
        if report_travel_payload:
            item['_report_travel_payload'] = report_travel_payload
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            previous = self._mobile_locations.get(user_id)
            if explicit_home_base is not None:
                self._mobile_set_home_base(user_id, explicit_home_base)
            else:
                preserved_home = (
                    _normalize_home_base(previous.get('home_base'))
                    if isinstance(previous, dict) else None
                ) or self._mobile_home_base_for(user_id)
                if preserved_home is not None:
                    item['home_base'] = preserved_home
            arrived_at = captured_at
            if isinstance(previous, dict):
                prev_received = _number(previous.get('received_at') or previous.get('captured_at'))
                if prev_received and now - prev_received <= self._mobile_location_grace_ttl():
                    prev_place = previous.get('place') if isinstance(previous.get('place'), dict) else {}
                    same_geofence = (
                        bool(place.get('matched')) and bool(prev_place.get('matched'))
                        and bool(place.get('name')) and place.get('name') == prev_place.get('name')
                    )
                    grid_key = amap_cache_key(latitude, longitude)
                    prev_grid_key = amap_cache_key(previous.get('latitude'), previous.get('longitude'))
                    same_grid = (
                        not place.get('matched') and not prev_place.get('matched')
                        and bool(grid_key) and grid_key == prev_grid_key
                    )
                    if same_geofence or same_grid:
                        arrived_at = _number(previous.get('arrived_at') or previous.get('captured_at'), captured_at)
            seq = self._mobile_location_seq.get(user_id, 0) + 1
            self._mobile_location_seq[user_id] = seq
            item['_seq'] = seq
            item['arrived_at'] = arrived_at
            if self._mobile_amap_enabled():
                cached_amap = self._mobile_amap_cached(self._mobile_amap_grid_key(latitude, longitude), now=now)
                if cached_amap is not None:
                    item['amap'] = cached_amap
            item['_source_session_ref'] = _clean(auth.get('snapshot_session_ref'), 120)
            self._mobile_snapshot_owner.stamp(user_id, 'location', item, session=auth)
            self._mobile_locations[user_id] = item
        await self._mobile_save_persisted_state_async()
        self._schedule_v2_location_notification(user_id)
        snapshot = self._mobile_location_snapshot(user_id)
        self._mobile_emit_location_context(user_id, snapshot, now=now, payload=payload)
        return ({'ok': True, 'data': snapshot}, 200)

    def _mobile_emit_location_context(
        self, user_id: str, location: dict[str, Any], *, now: float, payload: dict[str, Any] | None = None,
    ) -> None:
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id, payload)
            TravelFusionEngine(extension_bus=bus).emit_nowait(
                user_id,
                device_travel=merged_travel,
                trip_plan=merged_plan,
                wifi_anchor=merged_anchor,
                location=location,
                device=self._mobile_device_snapshot(user_id),
                now=now,
            )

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
        token = self._mobile_token_from_request()
        user_id = _clean(auth.get('user_id'), 120)
        persona, avatar = await asyncio.gather(
            asyncio.to_thread(self._mobile_persona_read, user_id),
            self._mobile_resolve_avatar(user_id, auth=auth),
        )
        if not self._same_mobile_session(auth, self._mobile_authorize(token=token)):
            return self._mobile_json_error_v2('配对已变更', 401, code='session_replaced')
        return ({
            'ok': True,
            **persona,
            'avatar_url': avatar.avatar_url if avatar is not None else '',
            'avatar_version': avatar.version if avatar is not None else '',
        }, 200)

    async def mobile_set_persona(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        name = payload.get('bot_name')
        if type(name) is not str or not name.strip() or len(name.strip()) > 12 or any(char in name for char in '\r\n\x00'):
            return self._mobile_json_error('称呼应为 1 到 12 个字符', 400)
        user_id = _clean(auth.get('user_id'), 120)
        token = self._mobile_token_from_request()
        user = self._user(user_id, create=True)
        user['mobile_bot_name'] = name.strip()
        await asyncio.to_thread(self._save_data_sync)
        avatar = await self._mobile_resolve_avatar(user_id, auth=auth)
        if not self._same_mobile_session(auth, self._mobile_authorize(token=token)):
            return self._mobile_json_error_v2('配对已变更', 401, code='session_replaced')
        return ({
            'ok': True,
            'bot_name': name.strip(),
            'source': 'v2_mobile_alias',
            'avatar_url': avatar.avatar_url if avatar is not None else '',
            'avatar_version': avatar.version if avatar is not None else '',
        }, 200)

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
        raw_battery = payload.get('battery_percent')
        battery = _number(raw_battery) if raw_battery is not None else None
        if battery is not None and (not math.isfinite(battery) or not 0 <= battery <= 100):
            return self._mobile_json_error('电量百分比无效', 400)
        user_id = _clean(auth.get('user_id'), 120)
        item = {'device_name': _clean(payload.get('device_name'), 120), 'platform': _clean(payload.get('platform'), 24).lower() or 'android', 'app_state': app_state, 'battery_percent': round(battery, 1) if battery is not None else None, 'charging': bool(payload.get('charging')), 'captured_at': captured_at, 'received_at': now}
        if 'wifi_anchor' in payload and payload.get('wifi_anchor') is not None:
            item['wifi_anchor'] = payload.get('wifi_anchor')
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            self._mobile_snapshot_owner.stamp(user_id, 'device', item, session=auth)
            self._mobile_device_status[user_id] = item
        device_snap = self._mobile_device_snapshot(user_id)
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id, payload)
            TravelFusionEngine(extension_bus=bus).emit_nowait(
                user_id,
                device_travel=merged_travel,
                trip_plan=merged_plan,
                wifi_anchor=merged_anchor,
                location=self._mobile_location_snapshot(user_id),
                device=device_snap,
                now=now,
            )
        return ({'ok': True, 'data': device_snap}, 200)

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
        category = _clean(payload.get('category'), 24).lower()
        privacy_mode = payload.get('privacy_mode') is not False
        music_playing = bool(payload.get('music_playing'))
        music_source = _clean(payload.get('music_source'), MOBILE_ACTIVITY_MAX_LABEL)
        if category not in MOBILE_ACTIVITY_CATEGORIES:
            category = 'other'
        if not app_id and (not app_label):
            return self._mobile_json_error('活动摘要缺少应用信息', 400)
        marker_text = f'{app_id} {app_label}'.lower()
        known_media = MOBILE_MEDIA_APPS.get(app_id)
        was_redacted = False
        if known_media and category != 'private':
            category, media_label = known_media
            if privacy_mode:
                app_label = display_title = media_label
                music_source = media_label if music_playing and category == 'music' else ''
        elif privacy_mode and (category == 'private' or any(marker in marker_text for marker in MOBILE_PRIVATE_APP_MARKERS)):
            app_id = ''
            app_label = '私密应用'
            display_title = '私密应用'
            category = 'private'
            music_source = ''
            was_redacted = True
        if any((marker in display_title.lower() for marker in MOBILE_ACTIVITY_LABEL_BLOCKLIST)):
            display_title = '其他应用'
        from .mobile_life_signals_helper import normalize_now_playing, normalize_routine_signal
        raw_now_playing = normalize_now_playing(payload.get('now_playing'))
        now_playing_active = (
            isinstance(raw_now_playing, dict)
            and raw_now_playing.get('is_playing') is True
            and (not was_redacted or music_playing)
        )
        now_playing_paused = isinstance(raw_now_playing, dict) and raw_now_playing.get('is_playing') is False
        now_playing = raw_now_playing if now_playing_active else None
        if now_playing_paused:
            music_playing = False
            music_source = ''
        elif (was_redacted or category in ('private', 'video', 'game')) and not now_playing_active:
            music_playing = False
            music_source = ''
        if category != 'music' and not now_playing:
            music_source = ''
        elif not music_source and isinstance(now_playing, dict):
            music_source = now_playing.get('app') or (app_label if category == 'music' else '')
        if now_playing_active:
            music_playing = True
        routine_signal = normalize_routine_signal(payload.get('routine_signal'))
        item: dict[str, Any] = {'app_id': app_id, 'app_label': app_label or '其他应用', 'display_title': display_title or app_label or '其他应用', 'category': category, 'app_state': _clean(payload.get('app_state'), 24).lower() or 'foreground', 'privacy_mode': privacy_mode, 'music_playing': music_playing, 'music_source': music_source, 'captured_at': captured_at, 'received_at': now}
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
        activity_snap = self._mobile_activity_snapshot(user_id)
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id)
            TravelFusionEngine(extension_bus=bus).emit_nowait(
                user_id,
                device_travel=merged_travel,
                trip_plan=merged_plan,
                wifi_anchor=merged_anchor,
                location=self._mobile_location_snapshot(user_id),
                device=self._mobile_device_snapshot(user_id),
                activity=activity_snap,
                now=now,
            )
        return ({'ok': True, 'data': activity_snap}, 200)

    @staticmethod
    def _normalize_telemetry_timestamp(value: Any, fallback: float, now: float, *, max_age: float=10 * 60) -> float:
        timestamp = _number(value, fallback)
        if timestamp > 10000000000:
            timestamp /= 1000.0
        if not math.isfinite(timestamp) or abs(now - timestamp) > max_age:
            return 0.0
        return timestamp

    def _normalize_telemetry_measurements(self, raw_measurements: Any, captured_at: float, now: float, *, limit: int=MOBILE_TELEMETRY_MAX_MEASUREMENTS) -> dict[str, dict[str, Any]]:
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
            measurement_max_age = (
                7 * 24 * 60 * 60 if name in _SLOW_TELEMETRY_MEASUREMENT_TYPES else 10 * 60
            )
            sample_time = self._normalize_telemetry_timestamp(
                raw.get('captured_at'), captured_at, now, max_age=measurement_max_age
            )
            if not sample_time:
                continue
            previous = normalized.get(name)
            if previous is None or sample_time >= _number(previous.get('captured_at')):
                sample = {'type': name, 'value': round(value, 3), 'unit': unit, 'captured_at': sample_time}
                label = _telemetry_label(raw.get('label'))
                if label:
                    sample['label'] = label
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
        normalized = self._normalize_telemetry_measurements(raw_measurements, captured_at, now)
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
        activity_metrics = self._normalize_telemetry_measurements(activity_payload.get('metrics'), captured_at, now, limit=MOBILE_TELEMETRY_MAX_ACTIVITY_METRICS)
        if activity_metrics:
            activity['metrics'] = list(activity_metrics.values())
            normalized.update({f'activity.{key}': value for key, value in activity_metrics.items()})
        if not normalized and (not activity_type) and (not events):
            return None
        source = _telemetry_identifier(payload.get('source'), 48) or 'external_telemetry'
        return {'captured_at': captured_at, 'source': source, 'measurements': normalized, 'activity': activity, 'events': events}

    def _store_mobile_telemetry(self, user_id: str, normalized: dict[str, Any], *, received_at: float | None=None, session: dict[str, Any] | None=None) -> dict[str, Any]:
        user_id = _clean(user_id, 120)
        now = float(received_at or time.time())
        with self._mobile_state_lock:
            previous = self._mobile_telemetry.get(user_id)
            merged = dict(previous) if isinstance(previous, dict) else {}
            measurements = dict(merged.get('measurements') or {})
            for name, sample in (normalized.get('measurements') or {}).items():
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
        normalized = self._normalize_mobile_telemetry_payload(await self._mobile_request_payload())
        if normalized is None:
            return self._mobile_json_error('没有可用的结构化数据，或数据时间已过期', 400)
        with self._mobile_state_lock:
            auth = self._mobile_authorize()
            if not auth:
                return self._mobile_json_error('未授权的移动端请求', 401)
            user_id = _clean(auth.get('user_id'), 120)
            telemetry_snap = self._store_mobile_telemetry(user_id, normalized, session=auth)
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id)
            TravelFusionEngine(extension_bus=bus).emit_nowait(
                user_id,
                device_travel=merged_travel,
                trip_plan=merged_plan,
                wifi_anchor=merged_anchor,
                location=self._mobile_location_snapshot(user_id),
                device=self._mobile_device_snapshot(user_id),
                health=telemetry_snap,
                telemetry=telemetry_snap,
                now=time.time(),
            )
        return ({'ok': True, 'data': telemetry_snap}, 200)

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
        with self._mobile_state_lock:
            item = self._mobile_locations.get(user_id)
            now = time.time()
            origin = auth
            source_ref = _clean(item.get('_source_session_ref'), 120) if item else ''
            if source_ref and source_ref != auth.get('snapshot_session_ref'):
                origin = next((
                    session for session in self._mobile_sessions.values()
                    if isinstance(session, dict) and session.get('user_id') == user_id
                    and session.get('snapshot_session_ref') == source_ref
                    and _number(session.get('expires_at')) > now
                    and not session.get('pending_host_validation')
                    and self._mobile_session_matches_pairing(session, auth.get('pairing_hash') or '')
                ), None)
            if not item or origin is None:
                return ({
                    'ok': False,
                    'code': 'mobile_location_reacquire_required',
                    'reacquire_location': True,
                    'message': '当前没有可保活的位置，请重新获取定位',
                }, 409)
            item['received_at'] = now
            rv1 = item.get('_rv1')
            if isinstance(rv1, dict):
                grace_ttl = self._mobile_location_grace_ttl()
                expires_at = _number(origin.get('expires_at'), now + grace_ttl)
                rv1['retain_until'] = min(now + grace_ttl, expires_at)
            report_travel = self._copy_mobile_report_travel(item)
        await self._mobile_save_persisted_state_async()
        snapshot = self._mobile_location_snapshot(user_id)
        if self._mobile_locations.get(user_id) is item and snapshot.get('available'):
            self._mobile_emit_location_context(user_id, snapshot, now=now, payload=report_travel)
        return ({'ok': True, 'data': snapshot}, 200)

    def _mobile_collect_travel_inputs(
        self,
        user_id: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, Any]:
        """Combine nested travel, flat Android fields, stored trip plan, and stored Wi-Fi anchor."""
        uid = _clean(user_id, 120)
        explicit_payload = isinstance(payload, dict)
        body = payload if explicit_payload else {}
        loc_received_at = 0.0
        with self._mobile_state_lock:
            stored_travel = dict(self._mobile_travel.get(uid) or {}) if hasattr(self, '_mobile_travel') else {}
            stored_plan = dict(self._mobile_trip_plans.get(uid) or {}) if hasattr(self, '_mobile_trip_plans') and isinstance(self._mobile_trip_plans.get(uid), dict) else None
            stored_dev = self._mobile_device_status.get(uid) if isinstance(self._mobile_device_status.get(uid), dict) else {}
            stored_anchor = stored_dev.get('wifi_anchor') if isinstance(stored_dev, dict) else None
            if not explicit_payload:
                loc_item = self._mobile_locations.get(uid)
                if isinstance(loc_item, dict):
                    rec_at = _number(loc_item.get('received_at') or loc_item.get('captured_at'))
                    if rec_at and (time.time() - rec_at) <= self._mobile_location_grace_ttl():
                        loc_received_at = rec_at
                        fallback_travel = self._copy_mobile_report_travel(loc_item)
                        if fallback_travel:
                            body = fallback_travel

        stored_travel_ts = _number(stored_travel.get('updated_at')) if stored_travel else 0.0
        prefer_stored_over_fallback = (
            not explicit_payload
            and bool(stored_travel)
            and stored_travel_ts > 0.0
            and loc_received_at > 0.0
            and stored_travel_ts > loc_received_at
        )

        device_travel: dict[str, Any] = {}
        if prefer_stored_over_fallback:
            if isinstance(body.get('travel'), dict):
                device_travel.update(body['travel'])
            device_travel.update(stored_travel)
        else:
            if stored_travel:
                device_travel.update(stored_travel)
            if isinstance(body.get('travel'), dict):
                device_travel.update(body['travel'])
        flat_map = (
            ('travel_phase', 'current_phase'),
            ('travel_mode', 'mode'),
            ('motion_state', 'motion_state'),
            ('geofence_event', 'geofence_event'),
            ('destination', 'destination'),
            ('dest_city', 'dest_city'),
            ('eta_minutes', 'eta_minutes'),
            ('eta_at', 'eta_at'),
            ('eta_source', 'eta_source'),
            ('progress_pct', 'progress_pct'),
            ('progress_percent', 'progress_percent'),
            ('distance_km', 'distance_km'),
        )
        for src_key, dst_key in flat_map:
            if body.get(src_key) not in (None, '') and dst_key not in device_travel:
                device_travel[dst_key] = body[src_key]

        trip_plan = body.get('trip_plan') if isinstance(body.get('trip_plan'), dict) else stored_plan
        wifi_anchor = body.get('wifi_anchor') if body.get('wifi_anchor') is not None else stored_anchor
        return (device_travel or None), trip_plan, wifi_anchor

    @staticmethod
    def _infer_life_signal_source(card: dict[str, Any]) -> tuple[str, str]:
        """Infer normalized ``(source, transport_mode)`` from card fields & ``app_package``."""
        src = _clean(card.get('eta_source') or card.get('source') or card.get('provider') or card.get('app'), 32).lower()
        pkg = _clean(card.get('app_package') or card.get('package'), 120).lower()
        kind = _clean(card.get('kind') or card.get('card_type') or card.get('category') or card.get('type'), 40).lower()
        mode = _clean(card.get('mode') or card.get('transport_mode'), 32).lower()
        if not src and pkg:
            if 'didi' in pkg or 'caocao' in pkg or 't3go' in pkg or 'uber' in pkg:
                src = 'didi'
            elif 'autonavi' in pkg or 'minimap' in pkg or 'amap' in pkg:
                src = 'amap'
            elif 'mobileticket' in pkg or '12306' in pkg:
                src = '12306'
            elif 'baidumap' in pkg:
                src = 'baidu_map'
            else:
                src = pkg[:32]
        if not mode:
            if kind in {'rail', 'train', 'train_ticket'} or src == '12306':
                mode = 'rail'
            elif kind in {'flight', 'flight_ticket'}:
                mode = 'flight'
            elif kind in {'ride', 'ride_hailing', 'ridehail', 'taxi'} or src == 'didi':
                mode = 'taxi'
            elif kind in {'navigation', 'nav'} or src in {'amap', 'amap_nav', 'gaode', 'baidu_map'}:
                mode = 'driving'
        return src, mode

    async def mobile_life_signals(self) -> tuple[dict[str, Any], int]:
        """companion.life-signal.v1 ingestion aligned with stage, app_package, ride, and removed_card_keys."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        if not isinstance(payload, dict):
            return self._mobile_json_error('生活感知信号请求体必须是 JSON 对象', 400)
        user_id = _clean(auth.get('user_id'), 120)
        now = time.time()
        raw_cards = payload.get('cards')
        if raw_cards is None and isinstance(payload.get('card'), dict):
            raw_cards = [payload['card']]
        incoming_cards: list[dict[str, Any]] = []
        if isinstance(raw_cards, list):
            for entry in raw_cards[:32]:
                if isinstance(entry, dict):
                    incoming_cards.append(dict(entry))
        raw_removed = payload.get('removed_card_keys')
        removed_keys = list(raw_removed[:64]) if isinstance(raw_removed, (list, tuple)) else []
        system_ctx = dict(payload.get('system_context')) if isinstance(payload.get('system_context'), dict) else {}
        wifi_anchor = payload.get('wifi_anchor')
        if wifi_anchor is None and 'wifi_anchor' in system_ctx:
            wifi_anchor = system_ctx.get('wifi_anchor')
        elif wifi_anchor is not None and 'wifi_anchor' not in system_ctx:
            system_ctx['wifi_anchor'] = wifi_anchor
        detail_level = _clean(payload.get('detail_level'), 32) or 'balanced'
        proactive_mode = _clean(payload.get('proactive_travel_mode'), 32) or 'milestones'

        from .mobile_life_signals_helper import (
            LifeSignalBuffer,
            MAX_EPHEMERAL_TOKENS,
            render_ephemeral_life_signals_line,
        )
        if not hasattr(self, '_mobile_life_signal_buffer') or self._mobile_life_signal_buffer is None:
            self._mobile_life_signal_buffer = LifeSignalBuffer()
        updated = self._mobile_life_signal_buffer.apply_update(
            user_id,
            raw_cards=incoming_cards,
            removed_card_keys=removed_keys,
            system_context=system_ctx if system_ctx else None,
            now=now,
            default_detail_level=detail_level,
        )
        active_cards: list[dict[str, Any]] = list(updated['cards'])
        active_sys = updated['system_context']
        removed_count = int(updated['removed_count'])

        travel_kinds = {
            'navigation', 'nav', 'ride', 'ride_hailing', 'ridehail', 'taxi',
            'commute', 'transit', 'travel', 'rail', 'train', 'train_ticket',
            'flight', 'flight_ticket', 'travel_tickets',
        }
        derived_travel: dict[str, Any] = {}
        derived_plan: dict[str, Any] | None = None
        for card in active_cards:
            kind = _clean(card.get('kind') or card.get('card_type') or card.get('category') or card.get('type'), 40).lower()
            stage = _clean(card.get('stage') or card.get('status') or card.get('phase') or card.get('current_phase'), 32).lower()
            eta_min = card.get('eta_minutes')
            dest = _clean(card.get('destination') or card.get('dest_city') or card.get('to_station') or card.get('summary') or card.get('raw_title'), 80)
            src, mode = self._infer_life_signal_source(card)
            prog = card.get('progress_percent') if card.get('progress_percent') is not None else card.get('progress_pct')
            if kind in travel_kinds or eta_min is not None:
                derived_travel.update({
                    'active': True,
                    'source': 'life_signal',
                    **({'mode': mode} if mode else {}),
                    **({'current_phase': stage} if stage and stage != 'active' else {'current_phase': 'en_route'}),
                    **({'destination': dest} if dest else {}),
                    **({'eta_minutes': eta_min} if eta_min is not None else {}),
                    **({'eta_at': card.get('eta_at')} if card.get('eta_at') else {}),
                    **({'eta_source': src} if src else {}),
                    **({'app_package': card.get('app_package')} if card.get('app_package') else {}),
                    **({'progress_pct': prog} if prog is not None else {}),
                })
                if kind in {'rail', 'train', 'train_ticket', 'flight', 'flight_ticket', 'travel_tickets'} or src == '12306':
                    derived_plan = {
                        'plan_id': _clean(card.get('card_key') or card.get('plan_id') or card.get('id'), 80) or f'ls_{uuid4().hex[:10]}',
                        'title': dest or _clean(card.get('summary') or card.get('raw_title'), 80) or '行程卡片',
                        'mode': mode or ('flight' if 'flight' in kind else 'rail'),
                        'status': stage or 'in_transit',
                        'dest_city': _clean(card.get('dest_city') or dest, 40),
                        'destination': dest,
                        'departure_at': card.get('departure_at'),
                        'eta_at': card.get('eta_at'),
                        'eta_minutes': eta_min,
                        'source': src or 'life_signal',
                    }

        with self._mobile_state_lock:
            self._mobile_life_signals[user_id] = {
                'cards': active_cards,
                'system_context': active_sys or {},
                'detail_level': detail_level,
                'proactive_travel_mode': proactive_mode,
                'updated_at': now,
            }
            if wifi_anchor is not None and isinstance(self._mobile_device_status.get(user_id), dict):
                self._mobile_device_status[user_id]['wifi_anchor'] = wifi_anchor
            if derived_travel:
                self._mobile_travel[user_id] = {**self._mobile_travel.get(user_id, {}), **derived_travel, 'updated_at': now}
            elif removed_count > 0:
                existing_travel = self._mobile_travel.get(user_id)
                if isinstance(existing_travel, dict) and existing_travel.get('source') == 'life_signal':
                    self._mobile_travel.pop(user_id, None)
            if derived_plan is not None:
                self._mobile_trip_plans[user_id] = derived_plan
            elif removed_count > 0:
                existing_plan = self._mobile_trip_plans.get(user_id)
                if isinstance(existing_plan, dict) and existing_plan.get('source') in {'life_signal', '12306'}:
                    self._mobile_trip_plans.pop(user_id, None)

        bus = self._mobile_extension_bus()
        merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(
            user_id,
            {'travel': derived_travel or None, 'trip_plan': derived_plan, 'wifi_anchor': wifi_anchor},
        )
        fused = TravelFusionEngine(extension_bus=bus).emit_nowait(
            user_id,
            device_travel=merged_travel,
            trip_plan=merged_plan,
            wifi_anchor=merged_anchor,
            location=self._mobile_location_snapshot(user_id),
            device=self._mobile_device_snapshot(user_id),
            now=now,
        )
        ephemeral_line = render_ephemeral_life_signals_line(
            active_cards,
            active_sys,
            max_tokens=MAX_EPHEMERAL_TOKENS,
            active_trip_active=bool(isinstance(fused, dict) and fused.get('active')),
        )
        return ({
            'ok': True,
            'data': {
                'accepted': True,
                'count': len(incoming_cards),
                'active_count': len(active_cards),
                'removed_count': removed_count,
                'detail_level': detail_level,
                'proactive_travel_mode': proactive_mode,
                'car_bluetooth_connected': bool(updated['car_bluetooth_connected']),
                'driving_quiet_shield': bool(updated['driving_quiet_shield']),
                'ephemeral_line': ephemeral_line,
                'auto_trip_plans_synced': 1 if derived_plan is not None else 0,
                'travel': fused,
            },
        }, 200)

    async def mobile_get_life_signals(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        snap = self._mobile_life_signals_snapshot(user_id)
        with self._mobile_state_lock:
            entry = dict(self._mobile_life_signals.get(user_id) or {})
        cards = list(snap.get('cards') or [])
        sys_ctx = snap.get('system_context')
        return ({
            'ok': True,
            'data': {
                'available': bool(cards or sys_ctx),
                'active_count': len(cards),
                'cards': cards,
                'system_context': sys_ctx,
                'driving_quiet_shield': bool(snap.get('driving_quiet_shield')),
                'ephemeral_line': str(snap.get('ephemeral_line') or ''),
                'proactive_travel_mode': entry.get('proactive_travel_mode') or 'milestones',
            },
        }, 200)

    async def mobile_travel_event(self) -> tuple[dict[str, Any], int]:
        """Accept one idempotent travel milestone event and broadcast via TravelFusionEngine."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        if not isinstance(payload, dict):
            return self._mobile_json_error('无效的出行事件请求体', 400)
        event_id = _clean(payload.get('event_id'), 80)
        event_type = _clean(payload.get('event_type') or payload.get('type'), 48).lower()
        if not event_id or not event_type:
            return self._mobile_json_error('出行事件缺少 event_id 或 event_type', 400)
        user_id = _clean(auth.get('user_id'), 120)
        now = time.time()
        to_place = payload.get('to_place') if isinstance(payload.get('to_place'), dict) else {}
        dest = _clean(
            payload.get('destination')
            or payload.get('dest_city')
            or to_place.get('city')
            or to_place.get('name'),
            80,
        )
        mode = _clean(payload.get('mode'), 32).lower()
        arrived_types = {'arrived', 'arrived_home', 'arrived_destination', 'landed', 'trip_completed', 'cancelled'}
        depart_types = {'departed', 'departed_home', 'departed_origin', 'boarding', 'takeoff', 'commute_started'}
        if event_type in arrived_types:
            phase = 'arrived'
            active = False
        elif event_type in depart_types:
            phase = 'departing'
            active = True
        else:
            phase = _clean(payload.get('current_phase') or payload.get('phase'), 32).lower() or 'en_route'
            active = phase not in {'idle', 'anchored', 'arrived'}
        stored_event = {
            'event_id': event_id,
            'event_type': event_type,
            'mode': mode or 'unknown',
            'destination': dest,
            'occurred_at': _number(payload.get('occurred_at'), now),
            'received_at': now,
        }
        deduplicated = False
        with self._mobile_state_lock:
            tstate = dict(self._mobile_travel.get(user_id) or {})
            seen_ids = list(tstate.get('_seen_event_ids') or [])
            if event_id in seen_ids:
                deduplicated = True
            else:
                seen_ids.append(event_id)
                tstate['_seen_event_ids'] = seen_ids[-64:]
                tstate.update({
                    'active': active,
                    'current_phase': phase,
                    **({'mode': mode} if mode else {}),
                    **({'destination': dest} if dest else {}),
                    **({'eta_minutes': payload.get('eta_minutes')} if payload.get('eta_minutes') is not None else {}),
                    **({'eta_source': payload.get('eta_source')} if payload.get('eta_source') else {}),
                    **({'distance_km': payload.get('distance_km')} if payload.get('distance_km') is not None else {}),
                    **({'reaction_mode': _clean(payload.get('reaction_mode'), 32).lower()} if payload.get('reaction_mode') else {}),
                    'last_event': stored_event,
                    'updated_at': now,
                })
                self._mobile_travel[user_id] = tstate
        bus = self._mobile_extension_bus()
        merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id, payload)
        fused = TravelFusionEngine(extension_bus=bus).emit_nowait(
            user_id,
            device_travel=merged_travel,
            trip_plan=merged_plan,
            wifi_anchor=merged_anchor,
            location=self._mobile_location_snapshot(user_id),
            device=self._mobile_device_snapshot(user_id),
            now=now,
        )
        if not deduplicated:
            await self._mobile_save_persisted_state_async()
        return ({
            'ok': True,
            'data': {
                'event': stored_event,
                'deduplicated': deduplicated,
                'travel': fused,
            },
        }, 200)

    async def mobile_get_travel_plan(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        self._mobile_cleanup_sessions()
        with self._mobile_state_lock:
            plan = self._mobile_trip_plans.get(user_id)
            plan_copy = dict(plan) if isinstance(plan, dict) else None
            tstate = self._mobile_travel.get(user_id) if isinstance(self._mobile_travel.get(user_id), dict) else {}
            reaction_mode = str(tstate.get('reaction_mode') or (plan_copy or {}).get('reaction_mode') or 'milestones')
        return ({
            'ok': True,
            'data': {
                'available': plan_copy is not None,
                'plan': plan_copy,
                'reaction_mode': reaction_mode,
            },
        }, 200)

    async def mobile_set_travel_plan(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        payload = await self._mobile_request_payload()
        if not isinstance(payload, dict):
            return self._mobile_json_error('无效的出行计划请求体', 400)
        title = _clean(payload.get('title'), 80)
        origin_city = _clean(payload.get('origin_city'), 40)
        dest_city = _clean(payload.get('dest_city') or payload.get('destination'), 40)
        flight_no = _clean(payload.get('flight_no'), 24).upper()
        if not any((title, dest_city, origin_city, flight_no)):
            return self._mobile_json_error('出行计划至少需要标题、城市或航班号', 400)
        user_id = _clean(auth.get('user_id'), 120)
        now = time.time()
        plan: dict[str, Any] = {
            **payload,
            'plan_id': _clean(payload.get('plan_id'), 80) or f'tplan_{uuid4().hex[:12]}',
            'title': title or (f'{origin_city} → {dest_city}' if origin_city and dest_city else dest_city or flight_no or origin_city),
            'mode': _clean(payload.get('mode'), 32).lower() or 'flight',
            'status': _clean(payload.get('status'), 32).lower() or 'planned',
            'origin_city': origin_city,
            'dest_city': dest_city,
            'destination': dest_city or title,
            'flight_no': flight_no,
            'source': _clean(payload.get('source'), 32) or 'manual',
            'updated_at': round(now, 3),
        }
        with self._mobile_state_lock:
            self._mobile_trip_plans[user_id] = plan
            if plan.get('reaction_mode'):
                tstate = dict(self._mobile_travel.get(user_id) or {})
                tstate['reaction_mode'] = _clean(plan['reaction_mode'], 32).lower()
                tstate['updated_at'] = now
                self._mobile_travel[user_id] = tstate
        await self._mobile_save_persisted_state_async()
        bus = self._mobile_extension_bus()
        merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id)
        fused = TravelFusionEngine(extension_bus=bus).emit_nowait(
            user_id,
            device_travel=merged_travel,
            trip_plan=merged_plan,
            wifi_anchor=merged_anchor,
            location=self._mobile_location_snapshot(user_id),
            device=self._mobile_device_snapshot(user_id),
            now=now,
        )
        return ({
            'ok': True,
            'data': {
                'available': True,
                'plan': dict(plan),
                'travel': fused,
            },
        }, 200)

    async def mobile_delete_travel_plan(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        now = time.time()
        with self._mobile_state_lock:
            removed = self._mobile_trip_plans.pop(user_id, None)
        if removed is not None:
            await self._mobile_save_persisted_state_async()
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            merged_travel, merged_plan, merged_anchor = self._mobile_collect_travel_inputs(user_id)
            TravelFusionEngine(extension_bus=bus).emit_nowait(
                user_id,
                device_travel=merged_travel,
                trip_plan=merged_plan,
                wifi_anchor=merged_anchor,
                location=self._mobile_location_snapshot(user_id),
                device=self._mobile_device_snapshot(user_id),
                now=now,
            )
        return ({
            'ok': True,
            'data': {
                'deleted': removed is not None,
                'available': False,
                'plan': None,
            },
        }, 200)

    async def mobile_revoke_location(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error('未授权的移动端请求', 401)
        user_id = _clean(auth.get('user_id'), 120)
        with self._mobile_state_lock:
            self._mobile_locations.pop(user_id, None)
            self._mobile_pending_locations.pop(user_id, None)
            if hasattr(self, '_mobile_travel'):
                self._mobile_travel.pop(user_id, None)
            if hasattr(self, '_mobile_trip_plans'):
                self._mobile_trip_plans.pop(user_id, None)
            self._mobile_location_seq[user_id] = self._mobile_location_seq.get(user_id, 0) + 1
            self._mobile_location_notify_pending.discard(user_id)
            event = self._mobile_location_events.get(user_id)
            if event is not None:
                event.set()
            self._mobile_snapshot_owner.invalidate(user_id, ('location',))
        await self._mobile_save_persisted_state_async()
        bus = self._mobile_extension_bus()
        if bus is not None and bus.events.has_subscribers('device.context_updated'):
            bus.emit_event_nowait('device.context_updated', {
                'user_id': user_id,
                'available': False,
                'reason': 'revoked',
                'revoked': True,
                'location': {'available': False, 'reason': 'revoked'},
                'travel': {
                    'active': False,
                    'current_phase': 'idle',
                    'mode': '',
                    'mode_label': '',
                    'destination': '',
                    'eta_minutes': None,
                    'eta_at': '',
                    'progress_pct': None,
                    'eta_source': 'none',
                    'wifi_anchor': None,
                },
            })
        return ({'ok': True, 'data': {'revoked': True}}, 200)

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
        token_key = self._mobile_token_key(token)
        now = time.time()
        with self._mobile_state_lock:
            self._mobile_sessions.pop(token_key, None)
            revoked = getattr(self, '_mobile_revoked_session_keys', None)
            if isinstance(revoked, dict):
                revoked[token_key] = now
                cutoff = now - 86400 * 7
                for old_key, ts in list(revoked.items()):
                    if ts < cutoff:
                        revoked.pop(old_key, None)
            epochs = getattr(self, '_mobile_user_cookie_epoch', None)
            if isinstance(epochs, dict) and user_id:
                epochs[user_id] = int(epochs.get(user_id, 0)) + 1
            if revoke_refresh:
                if rt_hash and rt_hash in self._mobile_refresh_tokens:
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    self._mobile_revoked_refresh_hashes.add(rt_hash)
                if device_id:
                    for key, item in list(self._mobile_refresh_tokens.items()):
                        if (
                            isinstance(item, dict)
                            and _clean(item.get('user_id'), 120) == user_id
                            and _clean_device_id(item.get('device_id')) == device_id
                        ):
                            self._mobile_refresh_tokens.pop(key, None)
                            self._mobile_revoked_refresh_hashes.add(key)
            self._mobile_snapshot_owner.session_changed(user_id)
        await asyncio.to_thread(self._mobile_save_persisted_state, explicit_empty=True)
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

    async def _mobile_aiohttp_dispatch(self, aio_request: Any, handler: Any, *, max_body_bytes: int | None = None) -> Any:
        if web is None:
            raise RuntimeError('aiohttp 不可用')
        operation = getattr(handler, '__name__', '')
        if max_body_bytes is not None:
            body_limit = int(max_body_bytes)
        elif operation == 'mobile_moment':
            body_limit = MOBILE_MOMENT_MAX_BODY_BYTES
        else:
            body_limit = MOBILE_MAX_BODY_BYTES
        payload: dict[str, Any] = {}
        if getattr(aio_request, 'method', '').upper() == 'GET':
            try:
                payload = {str(k): str(v) for k, v in aio_request.query.items()}
            except Exception:
                payload = {}
        if aio_request.can_read_body:
            content_length = aio_request.content_length
            if content_length is not None and content_length > body_limit:
                return self._mobile_aiohttp_response(self._mobile_json_error('请求体过大', 413))
            try:
                raw_body = await aio_request.read()
            except web.HTTPRequestEntityTooLarge:
                return self._mobile_aiohttp_response(self._mobile_json_error('请求体过大', 413))
            if len(raw_body) > body_limit:
                return self._mobile_aiohttp_response(self._mobile_json_error('请求体过大', 413))
            if raw_body.strip():
                try:
                    candidate = json.loads(raw_body.decode('utf-8'))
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
        except web.HTTPException:
            raise
        except Exception as exc:
            logger.exception('[RealityCompanion] 移动端 API 处理失败: %s', _clean(exc, 180))
            result = self._mobile_json_error('移动端服务处理失败', 500)
        finally:
            _mobile_request_state.reset(context_token)
        report_handlers = {'mobile_location', 'mobile_location_heartbeat', 'mobile_device_status',
                           'mobile_device_activity', 'mobile_telemetry', 'mobile_screen_heartbeat',
                           'mobile_life_signals', 'mobile_travel_event'}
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
        if self._mobile_host() in {'0.0.0.0', '::', '*'}:
            logger.warning('[RealityCompanion] 移动端网关监听在通配地址 %s；请确保仅在可信局域网或组网环境中暴露端口 %s', self._mobile_host(), self._mobile_port())
        self._mobile_load_persisted_state()
        prefix = f'/{PLUGIN_NAME}/mobile'
        app = web.Application(client_max_size=MOBILE_EXTENSION_MAX_BODY_BYTES)
        canonical_routes = (
            ('GET', '/health', self.mobile_health),
            ('POST', '/pair', self.mobile_pair),
            ('POST', '/auth/pair', self.mobile_auth_pair),
            ('POST', '/auth/refresh', self.mobile_auth_refresh),
            ('GET', '/auth/devices', self.mobile_auth_devices),
            ('POST', '/auth/revoke', self.mobile_auth_revoke),
            ('POST', '/auth/qr-code', self.mobile_auth_qr_code),
            ('POST', '/auth/qr-issue', self.mobile_auth_qr_code),
            ('POST', '/auth/qr-init', self.mobile_auth_qr_code),
            ('GET', '/auth/qr-status', self.mobile_auth_qr_status),
            ('POST', '/auth/qr-redeem', self.mobile_auth_qr_redeem),
            ('POST', '/auth/qr-claim', self.mobile_auth_qr_redeem),
            ('GET', '/companion/presence', self.mobile_companion_presence),
            ('GET', '/status', self.mobile_status),
            ('GET', '/extensions', self.mobile_extensions),
            ('GET', '/persona', self.mobile_get_persona),
            ('POST', '/persona', self.mobile_set_persona),
            ('POST', '/moment', self.mobile_moment),
            ('POST', '/room/create', self.mobile_create_room),
            ('POST', '/room/invite', self.mobile_invite_room),
            ('POST', '/room/join', self.mobile_join_room),
            ('POST', '/game/room/create', self.mobile_create_game_room),
            ('POST', '/game/room/{room_id}/rematch', self.mobile_rematch_game_room),
            ('POST', '/game/room/{room_id}/leave', self.mobile_leave_game_room),
            ('POST', '/room/prepare', self.mobile_prepare_rooms),
            ('POST', '/location', self.mobile_location),
            ('POST', '/location/heartbeat', self.mobile_location_heartbeat),
            ('POST', '/location/revoke', self.mobile_revoke_location),
            ('POST', '/device/status', self.mobile_device_status),
            ('POST', '/device/activity', self.mobile_device_activity),
            ('POST', '/device/life-signals', self.mobile_life_signals),
            ('GET', '/device/life-signals', self.mobile_get_life_signals),
            ('POST', '/api/v2/life-signals', self.mobile_life_signals),
            ('GET', '/api/v2/life-signals', self.mobile_get_life_signals),
            ('POST', '/api/mobile/v2/life-signals', self.mobile_life_signals),
            ('GET', '/api/mobile/v2/life-signals', self.mobile_get_life_signals),
            ('POST', '/travel/event', self.mobile_travel_event),
            ('GET', '/travel/plan', self.mobile_get_travel_plan),
            ('POST', '/travel/plan', self.mobile_set_travel_plan),
            ('DELETE', '/travel/plan', self.mobile_delete_travel_plan),
            ('POST', '/health/snapshot', self.mobile_health_snapshot),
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
        for path in ('/auth/devices/{device_id}/revoke', *(f'{route_prefix}/auth/devices/{{device_id}}/revoke' for route_prefix in legacy_prefixes)):
            app.router.add_route('POST', path, self._mobile_aiohttp_delete_device)
        for path in ('/events/ws', *(f'{route_prefix}/events/ws' for route_prefix in legacy_prefixes)):
            app.router.add_route('GET', path, self._mobile_events_ws_handler)
        for path in ('/ext/{namespace}/{action}', *(f'{route_prefix}/ext/{{namespace}}/{{action}}' for route_prefix in legacy_prefixes)):
            app.router.add_route('POST', path, self._mobile_aiohttp_ext_action)
        for path in ('/avatar', *(f'{route_prefix}/avatar' for route_prefix in legacy_prefixes)):
            app.router.add_route('GET', path, self._mobile_aiohttp_avatar)
            app.router.add_route('HEAD', path, self._mobile_aiohttp_avatar)
        for path in ('/snapshot', *(f'{route_prefix}/snapshot' for route_prefix in legacy_prefixes)):
            app.router.add_route('GET', path, functools.partial(self._mobile_aiohttp_dispatch, handler=self.mobile_snapshot))
        if self._mobile_proxy_rooms_enabled() and aiohttp is not None:
            proxy_routes = (
                ('*', '/join/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')),
                ('GET', '/media/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')),
                ('*', '/api/novels/{tail:.*}', functools.partial(self._mobile_room_proxy, service='together')),
                ('*', '/assets/{name}', self._mobile_room_assets_proxy),
                ('*', '/game-proxy/assets/{name:.+}', self._mobile_game_assets_proxy),
                ('*', '/game-proxy/s/assets/{name:.+}', self._mobile_game_assets_proxy),
                ('*', '/game-proxy/api/room/{tail:.*}', self._mobile_game_room_proxy),
                ('*', '/game-proxy/s/api/room/{tail:.*}', self._mobile_game_room_proxy),
                ('GET', '/game-proxy/s/room/{access_token}', self._mobile_game_room_proxy),
                ('GET', '/game-proxy/room/{access_token}', self._mobile_game_room_proxy),
                ('*', '/api/room/{tail:.*}', self._mobile_game_room_proxy),
                ('GET', '/room/{access_token}', self._mobile_game_room_proxy),
                ('GET', '/game-proxy/ws', functools.partial(self._mobile_room_ws_proxy, forced_service='ext_game')),
                ('GET', '/game-proxy/s/ws', functools.partial(self._mobile_room_ws_proxy, forced_service='ext_game')),
                ('GET', '/together-proxy/ws', functools.partial(self._mobile_room_ws_proxy, forced_service='together')),
                ('GET', '/ws', self._mobile_room_ws_proxy),
            )
            for method, path, handler in proxy_routes:
                app.router.add_route(method, path, handler)
            self._mobile_proxy_session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(
                    total=None,
                    connect=10.0,
                    sock_connect=10.0,
                    sock_read=MOBILE_PROXY_SOCK_READ_TIMEOUT_SECONDS,
                )
            )
            logger.info('[RealityCompanion] 移动网关已启用统一房间代理')
        app.router.add_route('*', '/{ext_path:.*}', self._mobile_extension_dispatch)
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
        self._mobile_replay_restored_locations()
        logger.info('[RealityCompanion] Android 移动端网关已监听: http://%s:%s', self._mobile_host(), self._mobile_server_bound_port)
        return True

    async def _stop_mobile_server(self) -> None:
        self._mobile_save_persisted_state()
        try:
            api = self.v2_host_api()
            flusher = getattr(api, 'companion_v2_mobile_game_flush', None) if api is not None else None
            if callable(flusher):
                flusher(reason='gateway_stopped')
        except Exception:
            pass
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
                with self._mobile_state_lock:
                    self._mobile_sessions.clear()
                    self._mobile_locations.clear()
                    self._mobile_location_seq.clear()
                    self._mobile_device_status.clear()
                    self._mobile_activity.clear()
                    self._mobile_telemetry.clear()
                    self._mobile_screen_clients.clear()
                    self._mobile_pair_attempts.clear()
                    if hasattr(self, '_mobile_revoked_session_keys'):
                        self._mobile_revoked_session_keys.clear()
                    if hasattr(self, '_mobile_user_cookie_epoch'):
                        self._mobile_user_cookie_epoch.clear()
                    if hasattr(self, '_mobile_life_signals'):
                        clear_signals = (
                            getattr(self._mobile_life_signals, 'clear_all', None)
                            or getattr(self._mobile_life_signals, 'clear', None)
                        )
                        if callable(clear_signals):
                            clear_signals()
                    if hasattr(self, '_mobile_life_signal_buffer') and self._mobile_life_signal_buffer is not None:
                        clear_buf = getattr(self._mobile_life_signal_buffer, 'clear_all', None)
                        if callable(clear_buf):
                            clear_buf()
                    if hasattr(self, '_mobile_trip_plans'):
                        self._mobile_trip_plans.clear()
                    if hasattr(self, '_mobile_travel'):
                        self._mobile_travel.clear()
                    self._mobile_location_notify_pending.clear()
                    for event in self._mobile_location_events.values():
                        event.set()
                    self._mobile_location_events.clear()
                tasks_to_cancel = (
                    list(self._mobile_location_notify_tasks.values())
                    + list(self._mobile_location_enrich_tasks.values())
                    + list(self._mobile_amap_inflight.values())
                )
                if hasattr(self, '_mobile_avatar_resolver') and self._mobile_avatar_resolver is not None:
                    self._mobile_avatar_resolver.clear()
                for task in tasks_to_cancel:
                    if isinstance(task, asyncio.Task) and not task.done():
                        task.cancel()
                self._mobile_location_notify_tasks.clear()
                self._mobile_location_enrich_tasks.clear()
                self._mobile_amap_inflight.clear()
                await self._mobile_v2_stop_cleanup()
