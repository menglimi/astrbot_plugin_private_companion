"""Mobile Gateway v2 authentication, one-time QR pairing, 30-day sliding refresh,
device management, Tailscale/LAN endpoint discovery, presence, and live events WS.

Designed as a cleanly decoupled mixin composed by :class:`MobileGatewayMixin`,
keeping full backward compatibility with v1.0 mobile clients, zero external
map-plugin coupling, and zero natural-language semantic lexicons.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import inspect
import ipaddress
import json
import math
import re
import secrets
import socket
import time
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
import zoneinfo

from astrbot.api import logger

try:
    import aiohttp
    from aiohttp import web
except Exception:  # pragma: no cover
    aiohttp = None
    web = None


MOBILE_API_VERSION_V2 = '2.0'
MOBILE_MIN_SUPPORTED_API_VERSION = '1.0'
MOBILE_STATE_SCHEMA_VERSION_V2 = 2
MOBILE_REFRESH_TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days sliding
MOBILE_MAX_REFRESH_TOKENS_PER_USER = 16
MOBILE_QR_DEFAULT_TTL_SECONDS = 120
MOBILE_QR_MIN_TTL_SECONDS = 30
MOBILE_QR_MAX_TTL_SECONDS = 300
MOBILE_QR_MAX_ACTIVE = 8
MOBILE_EVENTS_WS_MAX_PER_USER = 8
MOBILE_REFRESH_RETRY_GRACE_SECONDS = 15.0
MOBILE_REFRESH_RETRY_GRACE_MAX = 128
MOBILE_WS_BROADCAST_THROTTLE_SECONDS = 2.0
MOBILE_WS_STATE_WATCH_INTERVAL_SECONDS = 5.0
MOBILE_MOMENT_IDEMPOTENCY_TTL_SECONDS = 24 * 60 * 60
MOBILE_MOMENT_IDEMPOTENCY_MAX = 256

_IPV4_TAILSCALE_CGNAT = ipaddress.IPv4Network('100.64.0.0/10')
_IPV4_BENCHMARK_TUN = ipaddress.IPv4Network('198.18.0.0/15')  # RFC 2544 / TUN fake-IP
_IPV4_LAN_192 = ipaddress.IPv4Network('192.168.0.0/16')
_IPV4_LAN_10 = ipaddress.IPv4Network('10.0.0.0/8')
_IPV4_LAN_172_ALL = ipaddress.IPv4Network('172.16.0.0/12')
_IPV4_LAN_172_PRIMARY = ipaddress.IPv4Network('172.16.0.0/16')
_MOBILE_QR_MAX_URI_BYTES = 380  # Safe margin below local ISO/IEC 18004 v15-M 412-byte limit
_ASTRBOT_DASHBOARD_DEFAULT_PORT = 6185


def _clean_text(value: Any, limit: int = 160) -> str:
    text = str(value or '').strip()
    text = re.sub(r'[\x00-\x1f\x7f]+', ' ', text).strip()
    return text[:limit]


def _safe_num(value: Any, default: float = 0.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if num == num and num not in (float('inf'), float('-inf')) else default


def _clean_device_id(value: Any) -> str:
    raw = _clean_text(value, 80)
    if not raw:
        return ''
    return re.sub(r'[^a-zA-Z0-9._:-]+', '', raw)[:64]


def _clean_retry_nonce(value: Any) -> str:
    raw = _clean_text(value, 128)
    if len(raw) < 8:
        return ''
    cleaned = re.sub(r'[^a-zA-Z0-9._:-]+', '', raw)[:128]
    return cleaned if len(cleaned) >= 8 else ''


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return round(2.0 * earth_radius_km * math.asin(min(1.0, math.sqrt(max(0.0, a)))), 2)


def _extract_finite_coord(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) and low <= num <= high else None


def _derive_mood_from_axes(axes: Mapping[str, Any]) -> tuple[str, str]:
    """Derive a neutral mood code and emoji strictly from numeric valence/arousal axes."""
    valence = _safe_num(axes.get('valence'), 0.0)
    arousal = _safe_num(axes.get('arousal'), 0.0)
    if valence >= 0.35:
        return ('bright_warm', '✨') if arousal >= 0.25 else ('calm_warm', '🌿')
    if valence <= -0.35:
        return ('tense', '🌧️') if arousal >= 0.25 else ('melancholy', '🌙')
    if arousal >= 0.45:
        return ('focused', '⚡')
    if arousal <= -0.35:
        return ('sleepy', '😴')
    return ('calm_warm', '🌿')


def _normalize_presence_weather(raw: Any, *, default_is_night: bool = False) -> dict[str, Any]:
    """Ensure ``weather`` is always a non-null structured object for mobile clients."""
    out: dict[str, Any] = {
        'condition': 'unknown',
        'label': '',
        'icon': 'unknown',
        'temperature_c': None,
        'is_night': bool(default_is_night),
    }
    if not isinstance(raw, Mapping):
        return out
    cond = _clean_text(raw.get('condition') or raw.get('code') or raw.get('skycon'), 40)
    label = _clean_text(raw.get('label') or raw.get('text') or raw.get('summary') or cond, 48)
    icon = _clean_text(raw.get('icon') or cond, 40)
    if cond:
        out['condition'] = cond
    if label:
        out['label'] = label
    if icon:
        out['icon'] = icon
    temp_raw = raw.get('temperature_c')
    if temp_raw is None:
        temp_raw = raw.get('temp_c') if raw.get('temp_c') is not None else raw.get('temperature')
    if temp_raw is not None and not isinstance(temp_raw, bool):
        try:
            temp_val = float(temp_raw)
            if math.isfinite(temp_val) and -90.0 <= temp_val <= 70.0:
                out['temperature_c'] = round(temp_val, 1)
        except (TypeError, ValueError):
            pass
    if isinstance(raw.get('is_night'), bool):
        out['is_night'] = raw['is_night']
    wmo = raw.get('weather_code')
    if isinstance(wmo, int) and not isinstance(wmo, bool):
        out['weather_code'] = wmo
    return out


def _is_loopback_host(host: str) -> bool:
    """Return True if *host* refers to localhost or a loopback IP address."""
    cleaned = _clean_text(host, 120).strip().strip('[]').rstrip('.').lower()
    if not cleaned:
        return False
    if cleaned in {'localhost', 'ip6-localhost', 'ip6-loopback'} or cleaned.endswith('.localhost'):
        return True
    try:
        return ipaddress.ip_address(cleaned).is_loopback
    except ValueError:
        return False


def _is_excluded_ipv4(addr: ipaddress.IPv4Address) -> bool:
    """Return True for non-routable / loopback / link-local / TUN fake-IP ranges."""
    return (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_unspecified
        or addr in _IPV4_BENCHMARK_TUN
    )


def _normalize_http_origin_url(raw: str) -> str:
    """Normalize an ``http(s)://host[:port][/path]`` URL, stripping query/fragment."""
    candidate = _clean_text(raw, 300).rstrip('/')
    if not candidate:
        return ''
    if '://' not in candidate:
        candidate = f'http://{candidate}'
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return ''
    scheme = (parsed.scheme or '').lower()
    if scheme not in {'http', 'https'} or not parsed.hostname:
        return ''
    try:
        port = parsed.port
    except ValueError:
        return ''
    host = parsed.hostname.strip().rstrip('.')
    if not host:
        return ''
    netloc = f'[{host}]' if ':' in host else host
    if port is not None:
        if (scheme == 'http' and port != 80) or (scheme == 'https' and port != 443):
            netloc = f'{netloc}:{port}'
    path = (parsed.path or '').rstrip('/')
    return urlunsplit((scheme, netloc, path, '', ''))


def _url_hostname(url: str) -> str:
    norm = _normalize_http_origin_url(url)
    if not norm:
        return ''
    try:
        return str(urlsplit(norm).hostname or '').strip().rstrip('.').lower()
    except ValueError:
        return ''


def _url_port(url: str) -> int | None:
    norm = _normalize_http_origin_url(url)
    if not norm:
        return None
    try:
        parsed = urlsplit(norm)
        if parsed.port is not None:
            return int(parsed.port)
        return 443 if parsed.scheme == 'https' else 80
    except ValueError:
        return None


def _is_excluded_url(url: str) -> bool:
    host = _url_hostname(url)
    if not host or _is_loopback_host(host):
        return True
    try:
        addr = ipaddress.ip_address(host)
        if isinstance(addr, ipaddress.IPv4Address):
            return _is_excluded_ipv4(addr)
        return addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified
    except ValueError:
        return False


def _probe_udp_route_ipv4(target_host: str, target_port: int) -> str:
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.15)
        sock.connect((target_host, target_port))
        local_ip = sock.getsockname()[0]
        return str(local_ip or '').strip()
    except OSError:
        return ''
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


def _probe_local_ipv4_candidates() -> tuple[list[str], set[str]]:
    """Enumerate local IPv4 addresses without external traffic or blocking DNS."""
    candidates: list[str] = []
    seen: set[str] = set()
    default_route_ips: set[str] = set()

    def _add(ip_str: str, *, is_default_route: bool = False) -> None:
        text = str(ip_str or '').strip()
        if not text:
            return
        try:
            addr = ipaddress.IPv4Address(text)
        except ValueError:
            return
        if _is_excluded_ipv4(addr):
            return
        normalized = str(addr)
        if is_default_route:
            default_route_ips.add(normalized)
        if normalized not in seen:
            seen.add(normalized)
            candidates.append(normalized)

    for target_host, target_port, is_default in (
        ('100.100.100.100', 53, False),
        ('100.64.0.1', 80, False),
        ('223.5.5.5', 53, True),
        ('8.8.8.8', 80, True),
    ):
        _add(_probe_udp_route_ipv4(target_host, target_port), is_default_route=is_default)

    try:
        host_name = socket.gethostname()
        for info in socket.getaddrinfo(host_name, None, socket.AF_INET):
            if info and len(info) >= 5 and info[4]:
                _add(info[4][0])
    except OSError:
        pass

    return candidates, default_route_ips


def _rank_local_ipv4_candidate(
    addr: ipaddress.IPv4Address,
    *,
    default_route_ips: set[str],
) -> tuple[int, str, bool] | None:
    """Classify and prioritize an IPv4 address for phone connectivity."""
    if _is_excluded_ipv4(addr):
        return None
    ip_str = str(addr)
    if addr in _IPV4_TAILSCALE_CGNAT:
        return (10, 'tailscale', False)
    if addr in _IPV4_LAN_192:
        last_octet = int(ip_str.rsplit('.', 1)[-1])
        is_virtual = last_octet == 1 and ip_str not in default_route_ips
        rank = 22 if ip_str in default_route_ips else (45 if is_virtual else 28)
        return (rank, 'lan', is_virtual)
    if addr in _IPV4_LAN_10:
        rank = 24 if ip_str in default_route_ips else 34
        return (rank, 'lan', False)
    if addr in _IPV4_LAN_172_ALL:
        is_primary = addr in _IPV4_LAN_172_PRIMARY
        is_virtual = not is_primary and ip_str not in default_route_ips
        rank = 26 if ip_str in default_route_ips else (36 if is_primary else 52)
        return (rank, 'lan', is_virtual)
    if addr.is_global:
        return (60, 'public', False)
    return None


def build_mobile_gateway_suggestions(
    *,
    gateway_port: int,
    gateway_bind_host: str = '0.0.0.0',
    public_base_url: str = '',
    local_ipv4s: list[str] | tuple[str, ...] | None = None,
    default_route_ips: set[str] | None = None,
    max_lan: int = 3,
) -> dict[str, Any]:
    """Build prioritized phone-reachable gateway URLs on the actual mobile port."""
    port = max(1, min(65535, int(gateway_port or 6322)))
    bind_host = _clean_text(gateway_bind_host, 120).strip().strip('[]') or '0.0.0.0'
    bind_is_wildcard = bind_host in {'', '0.0.0.0', '::', '*'}
    bind_is_loopback = _is_loopback_host(bind_host)

    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    def _append_item(url: str, kind: str, label: str, *, is_virtual: bool = False) -> None:
        norm = _normalize_http_origin_url(url)
        if not norm or _is_excluded_url(norm):
            return
        key = norm.rstrip('/').lower()
        if key in seen_urls:
            return
        seen_urls.add(key)
        entry: dict[str, Any] = {
            'url': norm,
            'kind': kind,
            'label': label,
            'recommended': False,
        }
        if is_virtual:
            entry['virtual'] = True
        items.append(entry)

    configured_public = _normalize_http_origin_url(public_base_url)
    if (
        configured_public
        and not _is_excluded_url(configured_public)
        and not (_url_port(configured_public) == _ASTRBOT_DASHBOARD_DEFAULT_PORT and port != _ASTRBOT_DASHBOARD_DEFAULT_PORT)
    ):
        _append_item(configured_public, 'public', '已配置外部地址')

    if not bind_is_wildcard and not bind_is_loopback:
        netloc = f'[{bind_host}]:{port}' if ':' in bind_host else f'{bind_host}:{port}'
        pinned_url = f'http://{netloc}'
        if not _is_excluded_url(pinned_url):
            kind = 'public'
            label = '指定监听地址'
            try:
                ip_obj = ipaddress.ip_address(bind_host)
                if isinstance(ip_obj, ipaddress.IPv4Address):
                    if ip_obj in _IPV4_TAILSCALE_CGNAT:
                        kind = 'tailscale'
                        label = 'Tailscale 异地直连（推荐）'
                    elif ip_obj.is_private:
                        kind = 'lan'
                        label = '局域网 Wi-Fi 直连'
            except ValueError:
                pass
            _append_item(pinned_url, kind, label)
    else:
        if local_ipv4s is None:
            raw_candidates, detected_defaults = _probe_local_ipv4_candidates()
        else:
            raw_candidates = list(local_ipv4s)
            detected_defaults = set()
        effective_defaults = detected_defaults if default_route_ips is None else set(default_route_ips)

        ranked: list[tuple[int, int, str, str, bool]] = []
        seen_ips: set[str] = set()
        for idx, raw_ip in enumerate(raw_candidates):
            try:
                addr = ipaddress.IPv4Address(str(raw_ip).strip())
            except ValueError:
                continue
            ip_str = str(addr)
            if ip_str in seen_ips:
                continue
            seen_ips.add(ip_str)
            classified = _rank_local_ipv4_candidate(addr, default_route_ips=effective_defaults)
            if classified is None:
                continue
            rank, kind, is_virtual = classified
            ranked.append((rank, idx, ip_str, kind, is_virtual))

        ranked.sort(key=lambda row: (row[0], row[1]))

        tailscale_count = 0
        lan_count = 0
        public_ip_count = 0
        has_real_lan = any(row[3] == 'lan' and not row[4] for row in ranked)

        for _rank, _idx, ip_str, kind, is_virtual in ranked:
            url = f'http://{ip_str}:{port}'
            if kind == 'tailscale':
                if tailscale_count >= 2:
                    continue
                tailscale_count += 1
                label = 'Tailscale 异地直连（推荐）' if not items else 'Tailscale 异地直连'
                _append_item(url, 'tailscale', label)
            elif kind == 'lan':
                if lan_count >= max(1, int(max_lan)):
                    continue
                lan_count += 1
                label = '虚拟网卡 / 局域网' if (is_virtual and has_real_lan) else '局域网 Wi-Fi 直连'
                _append_item(url, 'lan', label, is_virtual=is_virtual)
            elif kind == 'public':
                if public_ip_count >= 1:
                    continue
                public_ip_count += 1
                _append_item(url, 'public', '公网直连地址')

    if items:
        items[0]['recommended'] = True
        if items[0]['kind'] == 'tailscale' and '推荐' not in items[0]['label']:
            items[0]['label'] = 'Tailscale 异地直连（推荐）'

    return {
        'suggested_urls': items,
        'default_url': items[0]['url'] if items else '',
        'gateway_port': port,
        'gateway_bind_host': bind_host,
        'bind_host_is_loopback': bind_is_loopback,
    }


def _detect_local_mobile_ip() -> str:
    """Best-effort non-blocking detection of Tailscale or private LAN IPv4."""
    info = build_mobile_gateway_suggestions(gateway_port=6322, gateway_bind_host='0.0.0.0')
    return _url_hostname(str(info.get('default_url') or ''))


class MobileGatewayAuthV2Mixin:
    """Gateway v2 auth, QR pairing, 30-day sliding refresh, device management,
    presence, and events WebSocket mixed into :class:`MobileGatewayMixin`."""

    def _mobile_v2_init(self) -> None:
        self._mobile_refresh_tokens: dict[str, dict[str, Any]] = {}
        self._mobile_revoked_refresh_hashes: set[str] = set()
        self._mobile_rotated_refresh_devices: dict[str, str] = {}
        self._mobile_refresh_retry_grace: dict[str, dict[str, Any]] = {}
        self._mobile_pending_locations: dict[str, dict[str, Any]] = {}
        self._mobile_qr_codes: dict[str, dict[str, Any]] = {}
        self._mobile_event_ws_clients: dict[str, set[Any]] = {}
        self._mobile_event_ws_meta: dict[int, dict[str, Any]] = {}
        self._mobile_ws_throttle_seconds: float = MOBILE_WS_BROADCAST_THROTTLE_SECONDS
        self._mobile_ws_last_sent: dict[tuple[str, str], float] = {}
        self._mobile_ws_pending_payloads: dict[tuple[str, str], dict[str, Any]] = {}
        self._mobile_ws_throttle_handles: dict[tuple[str, str], Any] = {}
        self._mobile_ws_presence_handles: dict[str, Any] = {}
        self._mobile_ws_last_revisions: dict[str, tuple[Any, ...]] = {}
        self._mobile_ws_watcher_task: asyncio.Task | None = None
        self._mobile_bus_unsubscribers: list[Any] = []
        self._mobile_moment_idempotency: dict[tuple[str, str], dict[str, Any]] = {}
        self._mobile_moment_inflight: set[tuple[str, str]] = set()
        self._mobile_state_disk_protected: bool = False
        self._mobile_state_last_load_error: str = ''

    def _mobile_detach_host_event_hooks(self) -> None:
        unsubs = list(getattr(self, '_mobile_bus_unsubscribers', ()) or ())
        self._mobile_bus_unsubscribers = []
        for unsub in unsubs:
            try:
                if callable(unsub):
                    unsub()
            except Exception:
                pass
        watcher = getattr(self, '_mobile_ws_watcher_task', None)
        self._mobile_ws_watcher_task = None
        if isinstance(watcher, asyncio.Task) and not watcher.done():
            watcher.cancel()

    async def _mobile_v2_stop_cleanup(self) -> None:
        self._mobile_detach_host_event_hooks()
        sockets: list[Any] = []
        handles: list[Any] = []
        with self._mobile_state_lock:
            for client_set in self._mobile_event_ws_clients.values():
                sockets.extend(list(client_set))
            handles.extend(list(self._mobile_ws_throttle_handles.values()))
            handles.extend(list(self._mobile_ws_presence_handles.values()))
            self._mobile_ws_throttle_handles.clear()
            self._mobile_ws_presence_handles.clear()
            self._mobile_ws_pending_payloads.clear()
            self._mobile_ws_last_sent.clear()
            self._mobile_ws_last_revisions.clear()
            self._mobile_event_ws_clients.clear()
            self._mobile_event_ws_meta.clear()
            self._mobile_refresh_tokens.clear()
            self._mobile_revoked_refresh_hashes.clear()
            self._mobile_rotated_refresh_devices.clear()
            self._mobile_refresh_retry_grace.clear()
            self._mobile_pending_locations.clear()
            self._mobile_qr_codes.clear()
            self._mobile_moment_idempotency.clear()
            self._mobile_moment_inflight.clear()
        for handle in handles:
            try:
                cancel = getattr(handle, 'cancel', None)
                if callable(cancel):
                    cancel()
            except Exception:
                pass
        for ws in sockets:
            try:
                if not getattr(ws, 'closed', True):
                    await ws.close()
            except Exception:
                pass

    @staticmethod
    def _mobile_json_error_v2(
        message: str,
        status: int = 400,
        *,
        code: str = '',
        extra: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], int]:
        body: dict[str, Any] = {'ok': False, 'message': _clean_text(message, 240)}
        if code:
            body['code'] = _clean_text(code, 80)
        if isinstance(extra, dict):
            body.update(extra)
        return (body, status)

    def _mobile_host_auth_state(self, session: dict[str, Any]) -> str:
        owner = self._mobile_snapshot_owner
        state_fn = getattr(owner, 'session_authorization_state', None)
        if callable(state_fn):
            return state_fn(session)
        return 'authorized' if owner.session_authorized(session) else 'rejected'

    def _mobile_reconcile_pending_state(self) -> bool:
        """Promote boot-staged sessions/refresh-tokens/locations once V2 host is ready."""
        if not callable(getattr(self, '_cfg_str', None)):
            return False
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        dirty = False
        promoted_users: set[str] = set()
        with self._mobile_state_lock:
            for token_hash, session in list(self._mobile_sessions.items()):
                if not isinstance(session, dict):
                    continue
                if _safe_num(session.get('expires_at')) <= now:
                    self._mobile_sessions.pop(token_hash, None)
                    dirty = True
                    continue
                if not self._mobile_session_matches_pairing(session, current_pairing_hash):
                    self._mobile_sessions.pop(token_hash, None)
                    dirty = True
                    continue
                if not session.get('pending_host_validation'):
                    continue
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'authorized':
                    session['pending_host_validation'] = False
                    promoted_users.add(_clean_text(session.get('user_id'), 120))
                elif auth_state == 'rejected':
                    uid = _clean_text(session.get('user_id'), 120)
                    self._mobile_sessions.pop(token_hash, None)
                    if uid:
                        self._mobile_snapshot_owner.session_changed(uid)
                    dirty = True

            for rt_hash, rt in list(self._mobile_refresh_tokens.items()):
                if not isinstance(rt, dict):
                    continue
                if _safe_num(rt.get('expires_at')) <= now:
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    dirty = True
                    continue
                if not self._mobile_session_matches_pairing(rt, current_pairing_hash):
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    dirty = True
                    continue
                if not rt.get('pending_host_validation'):
                    continue
                probe = {
                    'user_id': _clean_text(rt.get('user_id'), 120),
                    'snapshot_subject_ref': _clean_text(rt.get('snapshot_subject_ref'), 160),
                    'snapshot_context_key': _clean_text(rt.get('snapshot_context_key'), 160),
                }
                if probe['snapshot_subject_ref']:
                    auth_state = self._mobile_host_auth_state(probe)
                    if auth_state == 'authorized':
                        rt['pending_host_validation'] = False
                        promoted_users.add(probe['user_id'])
                    elif auth_state == 'rejected':
                        self._mobile_refresh_tokens.pop(rt_hash, None)
                        dirty = True
                else:
                    rt['pending_host_validation'] = False

            for user_id in promoted_users:
                if not user_id:
                    continue
                restore_fn = getattr(self._mobile_snapshot_owner, 'restore_sessions', None)
                if callable(restore_fn):
                    restore_fn(user_id)
                pending_loc = self._mobile_pending_locations.pop(user_id, None)
                if isinstance(pending_loc, dict) and user_id not in self._mobile_locations:
                    received_at = _safe_num(pending_loc.get('received_at') or pending_loc.get('captured_at'))
                    if received_at and now - received_at <= self._mobile_location_ttl():
                        matching = [
                            s for s in self._mobile_sessions.values()
                            if isinstance(s, dict)
                            and s.get('user_id') == user_id
                            and not s.get('pending_host_validation')
                            and _safe_num(s.get('expires_at')) > now
                        ]
                        if matching:
                            source_ref = _clean_text(pending_loc.get('_source_session_ref'), 120)
                            origin = (
                                next((s for s in matching if s.get('snapshot_session_ref') == source_ref), None)
                                if source_ref else matching[0]
                            ) or matching[0]
                            self._mobile_snapshot_owner.stamp(user_id, 'location', pending_loc, session=origin)
                            self._mobile_locations[user_id] = pending_loc
        if dirty:
            self._mobile_save_persisted_state()
        return bool(promoted_users)

    def _mobile_store_refresh_token(self, refresh_token: str, entry: dict[str, Any]) -> str:
        """Persist only the SHA-256 hash of a 30-day sliding refresh token."""
        rt_hash = self._mobile_token_key(refresh_token)
        user_id = _clean_text(entry.get('user_id'), 120)
        device_id = _clean_device_id(entry.get('device_id'))
        pairing_hash = self._mobile_pairing_scope_hash()
        stored = dict(entry)
        if pairing_hash:
            stored['pairing_hash'] = pairing_hash
        stored['revoked'] = False
        with self._mobile_state_lock:
            if device_id:
                for old_hash, old_item in list(self._mobile_refresh_tokens.items()):
                    if (
                        isinstance(old_item, dict)
                        and _clean_text(old_item.get('user_id'), 120) == user_id
                        and _clean_device_id(old_item.get('device_id')) == device_id
                    ):
                        self._mobile_refresh_tokens.pop(old_hash, None)
            existing = [
                (k, v) for k, v in self._mobile_refresh_tokens.items()
                if isinstance(v, dict) and _clean_text(v.get('user_id'), 120) == user_id
            ]
            while len(existing) >= MOBILE_MAX_REFRESH_TOKENS_PER_USER:
                oldest_key, _ = min(
                    existing,
                    key=lambda pair: _safe_num(pair[1].get('last_used_at') or pair[1].get('created_at')),
                )
                self._mobile_refresh_tokens.pop(oldest_key, None)
                existing = [(k, v) for k, v in existing if k != oldest_key]
            self._mobile_refresh_tokens[rt_hash] = stored
            self._mobile_state_disk_protected = False
        self._mobile_save_persisted_state()
        return rt_hash

    def _mobile_issue_device_credentials(
        self,
        user_id: str,
        *,
        device_name: str,
        device_id: str = '',
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = float(time.time() if now is None else now)
        resolved_device_id = _clean_device_id(device_id) or f'dev_{secrets.token_hex(8)}'
        resolved_name = _clean_text(device_name, 100) or '陪伴终端 Android'
        session_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(48)
        session_expires_at = ts + self._mobile_session_ttl()
        refresh_expires_at = ts + MOBILE_REFRESH_TOKEN_TTL_SECONDS
        rt_hash = self._mobile_token_key(refresh_token)
        session = {
            'user_id': user_id,
            'device_id': resolved_device_id,
            'device_name': resolved_name,
            'created_at': ts,
            'last_seen_at': ts,
            'expires_at': session_expires_at,
            'refresh_token_hash': rt_hash,
        }
        self._mobile_store_session(session_token, session)
        refresh_entry = {
            'user_id': user_id,
            'device_id': resolved_device_id,
            'device_name': resolved_name,
            'created_at': ts,
            'last_used_at': ts,
            'expires_at': refresh_expires_at,
            'revoked': False,
            'snapshot_subject_ref': _clean_text(session.get('snapshot_subject_ref'), 160),
            'snapshot_context_key': _clean_text(session.get('snapshot_context_key'), 160),
        }
        self._mobile_store_refresh_token(refresh_token, refresh_entry)
        return {
            'session': session,
            'session_token': session_token,
            'session_expires_at': session_expires_at,
            'refresh_token': refresh_token,
            'refresh_expires_at': refresh_expires_at,
            'device_id': resolved_device_id,
            'device_name': resolved_name,
        }

    def _mobile_verify_v2_pairing_user(
        self,
        user_id: str,
    ) -> tuple[dict[str, Any] | None, tuple[dict[str, Any], int] | None]:
        context_getter = getattr(self, 'v2_host_api', None)
        try:
            api = context_getter() if callable(context_getter) else None
        except Exception as exc:
            logger.warning('[RealityCompanion] 获取 V2 移动端绑定上下文失败: %s', _clean_text(exc, 160))
            return None, self._mobile_json_error_v2('暂时无法校验陪伴用户授权', 503, code='host_not_ready')
        checker = getattr(api, 'reality_mobile_context', None) if api is not None else None
        if not callable(checker):
            return None, self._mobile_json_error_v2('V2 未提供移动端身份校验', 503, code='host_not_ready')
        try:
            host_context = checker(user_id)
        except Exception as exc:
            logger.warning('[RealityCompanion] 校验 V2 移动端绑定用户失败: %s', _clean_text(exc, 160))
            return None, self._mobile_json_error_v2('暂时无法校验陪伴用户授权', 503, code='host_not_ready')
        if (
            not isinstance(host_context, dict)
            or host_context.get('schema') != 'companion.reality-mobile-context.v1'
            or host_context.get('user_id') != user_id
        ):
            return None, self._mobile_json_error_v2('该用户没有可验证的 V2 私聊身份', 403, code='user_not_authorized')
        return host_context, None

    async def mobile_auth_pair(self) -> tuple[dict[str, Any], int]:
        """Gateway v2 canonical alias for ``POST /pair``."""
        return await self.mobile_pair()

    def _mobile_retry_nonce_digest(self, retry_nonce: str, token_hash: str, device_id: str) -> str:
        """Bind a single-use refresh retry_nonce to its rotated token hash & device_id via HMAC."""
        secret = self._mobile_pairing_scope_hash() or 'mobile-v2-grace'
        msg = f'retry-grace:{token_hash}:{device_id}:{retry_nonce}'.encode('utf-8')
        return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()

    def _mobile_prune_retry_grace_locked(self, now: float) -> None:
        for key, entry in list(self._mobile_refresh_retry_grace.items()):
            if not isinstance(entry, dict) or _safe_num(entry.get('expires_at')) <= now:
                self._mobile_refresh_retry_grace.pop(key, None)
        if len(self._mobile_refresh_retry_grace) > MOBILE_REFRESH_RETRY_GRACE_MAX:
            oldest = sorted(
                self._mobile_refresh_retry_grace.items(),
                key=lambda pair: _safe_num(pair[1].get('expires_at')),
            )[: max(1, len(self._mobile_refresh_retry_grace) - MOBILE_REFRESH_RETRY_GRACE_MAX)]
            for key, _ in oldest:
                self._mobile_refresh_retry_grace.pop(key, None)

    def _mobile_purge_device_retry_grace_locked(self, device_id: str) -> None:
        if not device_id:
            return
        for key, entry in list(self._mobile_refresh_retry_grace.items()):
            if isinstance(entry, dict) and _clean_device_id(entry.get('device_id')) == device_id:
                self._mobile_refresh_retry_grace.pop(key, None)

    async def mobile_auth_refresh(self) -> tuple[dict[str, Any], int]:
        """Rotate a 30-day sliding refresh token into a fresh session + refresh pair.

        Supports a strictly scoped, zero-plaintext single-use network-failover
        retry grace window (<= 15s) ONLY when both non-empty ``retry_nonce`` and
        non-empty ``device_id`` match the immediately preceding rotation and the
        child refresh token has not yet been rotated or revoked. Any replay
        without a matching ``retry_nonce``, after 15s, or a second replay after
        grace consumption triggers full RFC 6819 device revocation.
        """
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        if self._mobile_pair_rate_limited():
            return self._mobile_json_error_v2('刷新请求过于频繁，请稍后再试', 429, code='rate_limited')
        payload = await self._mobile_request_payload()
        raw_refresh = _clean_text(payload.get('refresh_token'), 260)
        if not raw_refresh:
            return self._mobile_json_error_v2('刷新令牌无效', 401, code='refresh_token_invalid')
        req_device_id = _clean_device_id(payload.get('device_id'))
        req_device_name = _clean_text(payload.get('device_name'), 100)
        req_retry_nonce = _clean_retry_nonce(payload.get('retry_nonce') or payload.get('idempotency_key'))
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        candidate_hash = self._mobile_token_key(raw_refresh)

        matched_hash = ''
        matched_entry: dict[str, Any] | None = None
        grace_match: dict[str, Any] | None = None
        expired_hit = False
        revoked_hit = False
        reused_hit = False
        with self._mobile_state_lock:
            self._mobile_prune_retry_grace_locked(now)
            reused_device = self._mobile_rotated_refresh_devices.get(candidate_hash, '')
            if reused_device:
                grace_entry = self._mobile_refresh_retry_grace.get(candidate_hash)
                grace_ok = False
                if (
                    isinstance(grace_entry, dict)
                    and req_retry_nonce
                    and req_device_id
                    and _safe_num(grace_entry.get('expires_at')) >= now
                    and hmac.compare_digest(req_device_id, _clean_device_id(grace_entry.get('device_id')))
                    and hmac.compare_digest(req_device_id, reused_device)
                ):
                    expected_digest = _clean_text(grace_entry.get('nonce_digest'), 128)
                    actual_digest = self._mobile_retry_nonce_digest(req_retry_nonce, candidate_hash, req_device_id)
                    child_hash = _clean_text(grace_entry.get('issued_refresh_hash'), 128)
                    child_entry = self._mobile_refresh_tokens.get(child_hash) if child_hash else None
                    if (
                        expected_digest
                        and hmac.compare_digest(expected_digest, actual_digest)
                        and isinstance(child_entry, dict)
                        and child_entry.get('revoked') is not True
                        and self._mobile_session_matches_pairing(child_entry, current_pairing_hash)
                        and _safe_num(child_entry.get('expires_at')) > now
                    ):
                        # Single-use: atomically destroy the grace record on hit!
                        self._mobile_refresh_retry_grace.pop(candidate_hash, None)
                        grace_match = dict(grace_entry)
                        grace_ok = True
                if not grace_ok:
                    reused_hit = True
                    self._mobile_purge_device_retry_grace_locked(reused_device)
                    # RFC 6819 / OAuth2 reuse detection: revoke all active sessions & refresh tokens for this device.
                    for tok_hash, tok_entry in list(self._mobile_refresh_tokens.items()):
                        if isinstance(tok_entry, dict) and _clean_device_id(tok_entry.get('device_id')) == reused_device:
                            self._mobile_refresh_tokens.pop(tok_hash, None)
                            self._mobile_revoked_refresh_hashes.add(tok_hash)
                    for sess_hash, sess_entry in list(self._mobile_sessions.items()):
                        if isinstance(sess_entry, dict) and _clean_device_id(sess_entry.get('device_id')) == reused_device:
                            self._mobile_sessions.pop(sess_hash, None)
            elif candidate_hash in self._mobile_revoked_refresh_hashes:
                revoked_hit = True
            else:
                for stored_hash, item in list(self._mobile_refresh_tokens.items()):
                    if hmac.compare_digest(stored_hash, candidate_hash):
                        matched_hash = stored_hash
                        matched_entry = dict(item) if isinstance(item, dict) else None
                        break
                if matched_entry is not None:
                    if (
                        matched_entry.get('revoked') is True
                        or not self._mobile_session_matches_pairing(matched_entry, current_pairing_hash)
                    ):
                        self._mobile_refresh_tokens.pop(matched_hash, None)
                        matched_entry = None
                        revoked_hit = True
                    elif _safe_num(matched_entry.get('expires_at')) <= now:
                        self._mobile_refresh_tokens.pop(matched_hash, None)
                        matched_entry = None
                        expired_hit = True
        self._mobile_reconcile_pending_state()
        if grace_match is not None:
            user_id = _clean_text(grace_match.get('user_id'), 120)
            device_id = _clean_device_id(grace_match.get('device_id'))
            device_name = req_device_name or _clean_text(grace_match.get('device_name'), 100) or '陪伴终端 Android'
            configured_user = self._mobile_allowed_user_id()
            if configured_user and user_id != configured_user:
                return self._mobile_json_error_v2('绑定用户已变更，请重新配对', 401, code='refresh_token_invalid')
            _host_context, host_err = self._mobile_verify_v2_pairing_user(user_id)
            if host_err is not None:
                return host_err
            superseded_refresh_hash = _clean_text(grace_match.get('issued_refresh_hash'), 128)
            with self._mobile_state_lock:
                if superseded_refresh_hash:
                    self._mobile_refresh_tokens.pop(superseded_refresh_hash, None)
                    self._mobile_rotated_refresh_devices[superseded_refresh_hash] = device_id
                for old_sess_hash, old_sess in list(self._mobile_sessions.items()):
                    if (
                        isinstance(old_sess, dict)
                        and _clean_text(old_sess.get('user_id'), 120) == user_id
                        and _clean_device_id(old_sess.get('device_id')) == device_id
                    ):
                        self._mobile_sessions.pop(old_sess_hash, None)
            # Re-issue fresh credentials without ever storing plaintext tokens in memory or disk.
            creds = self._mobile_issue_device_credentials(
                user_id,
                device_name=device_name,
                device_id=device_id,
                now=now,
            )
            self._mobile_pair_rate_limited(succeeded=True)
            return ({
                'ok': True,
                'data': {
                    'api_version': MOBILE_API_VERSION_V2,
                    'user_id': user_id,
                    'device_id': creds['device_id'],
                    'device_name': creds['device_name'],
                    'session_token': creds['session_token'],
                    'session_expires_at': creds['session_expires_at'],
                    'refresh_token': creds['refresh_token'],
                    'refresh_expires_at': creds['refresh_expires_at'],
                    'grace_retry': True,
                },
            }, 200)
        if reused_hit:
            self._mobile_save_persisted_state(explicit_empty=True)
            return self._mobile_json_error_v2(
                '检测到已轮换刷新令牌被重放，已吊销该设备会话，请重新扫码配对',
                401,
                code='refresh_token_reused',
            )
        if expired_hit:
            self._mobile_save_persisted_state()
            return self._mobile_json_error_v2('刷新令牌已过期，请重新扫码配对', 401, code='refresh_token_expired')
        if revoked_hit or matched_entry is None:
            if revoked_hit:
                self._mobile_save_persisted_state()
            return self._mobile_json_error_v2('刷新令牌无效或已被吊销', 401, code='refresh_token_invalid')

        stored_device_id = _clean_device_id(matched_entry.get('device_id'))
        if req_device_id and stored_device_id and req_device_id != stored_device_id:
            return self._mobile_json_error_v2('设备标识与刷新令牌不匹配', 401, code='refresh_token_invalid')

        user_id = _clean_text(matched_entry.get('user_id'), 120)
        configured_user = self._mobile_allowed_user_id()
        if configured_user and user_id != configured_user:
            with self._mobile_state_lock:
                self._mobile_refresh_tokens.pop(matched_hash, None)
                self._mobile_revoked_refresh_hashes.add(matched_hash)
            self._mobile_save_persisted_state(explicit_empty=True)
            return self._mobile_json_error_v2('绑定用户已变更，请重新配对', 401, code='refresh_token_invalid')

        _host_context, host_err = self._mobile_verify_v2_pairing_user(user_id)
        if host_err is not None:
            if host_err[1] == 403:
                with self._mobile_state_lock:
                    self._mobile_refresh_tokens.pop(matched_hash, None)
                    self._mobile_revoked_refresh_hashes.add(matched_hash)
                self._mobile_save_persisted_state(explicit_empty=True)
            return host_err

        device_id = stored_device_id or req_device_id or f'dev_{secrets.token_hex(8)}'
        device_name = req_device_name or _clean_text(matched_entry.get('device_name'), 100) or '陪伴终端 Android'
        with self._mobile_state_lock:
            self._mobile_refresh_tokens.pop(matched_hash, None)
            self._mobile_rotated_refresh_devices[matched_hash] = device_id
            self._mobile_purge_device_retry_grace_locked(device_id)
            if len(self._mobile_rotated_refresh_devices) > 256:
                for stale_key in list(self._mobile_rotated_refresh_devices.keys())[:64]:
                    self._mobile_rotated_refresh_devices.pop(stale_key, None)
            for old_sess_hash, old_sess in list(self._mobile_sessions.items()):
                if (
                    isinstance(old_sess, dict)
                    and _clean_text(old_sess.get('user_id'), 120) == user_id
                    and _clean_device_id(old_sess.get('device_id')) == device_id
                ):
                    self._mobile_sessions.pop(old_sess_hash, None)

        creds = self._mobile_issue_device_credentials(
            user_id,
            device_name=device_name,
            device_id=device_id,
            now=now,
        )
        if req_retry_nonce and req_device_id and hmac.compare_digest(req_device_id, device_id):
            issued_refresh_hash = self._mobile_token_key(creds['refresh_token'])
            with self._mobile_state_lock:
                self._mobile_prune_retry_grace_locked(now)
                self._mobile_refresh_retry_grace[matched_hash] = {
                    'user_id': user_id,
                    'device_id': device_id,
                    'device_name': device_name,
                    'nonce_digest': self._mobile_retry_nonce_digest(req_retry_nonce, matched_hash, device_id),
                    'issued_refresh_hash': issued_refresh_hash,
                    'expires_at': now + MOBILE_REFRESH_RETRY_GRACE_SECONDS,
                }
        self._mobile_pair_rate_limited(succeeded=True)
        return ({
            'ok': True,
            'data': {
                'api_version': MOBILE_API_VERSION_V2,
                'user_id': user_id,
                'device_id': creds['device_id'],
                'device_name': creds['device_name'],
                'session_token': creds['session_token'],
                'session_expires_at': creds['session_expires_at'],
                'refresh_token': creds['refresh_token'],
                'refresh_expires_at': creds['refresh_expires_at'],
            },
        }, 200)

    def _mobile_list_devices_for_user(
        self,
        user_id: str,
        *,
        current_device_id: str = '',
        current_session_ref: str = '',
    ) -> list[dict[str, Any]]:
        self._mobile_reconcile_pending_state()
        self._mobile_cleanup_sessions()
        now = time.time()
        current_pairing_hash = (
            self._mobile_pairing_scope_hash()
            if callable(getattr(self, '_cfg_str', None))
            else ''
        )
        by_device: dict[str, dict[str, Any]] = {}
        with self._mobile_state_lock:
            for token_hash, session in self._mobile_sessions.items():
                if not isinstance(session, dict):
                    continue
                if user_id and _clean_text(session.get('user_id'), 120) != user_id:
                    continue
                if not self._mobile_session_matches_pairing(session, current_pairing_hash):
                    continue
                if _safe_num(session.get('expires_at')) <= now:
                    continue
                auth_state = self._mobile_host_auth_state(session)
                if auth_state == 'rejected':
                    continue
                dev_id = _clean_device_id(session.get('device_id')) or f'sess_{token_hash[:12]}'
                last_seen = _safe_num(session.get('last_seen_at'))
                created_at = _safe_num(session.get('created_at'), now)
                sess_exp = _safe_num(session.get('expires_at'))
                sess_ref = _clean_text(session.get('snapshot_session_ref'), 120)
                age = max(0, int(now - last_seen)) if last_seen else None
                is_current = bool(
                    (current_device_id and dev_id == current_device_id)
                    or (current_session_ref and sess_ref == current_session_ref)
                )
                row = by_device.get(dev_id)
                if row is None:
                    by_device[dev_id] = {
                        'device_id': dev_id,
                        'device_name': _clean_text(session.get('device_name'), 100) or 'Android 设备',
                        'created_at': created_at,
                        'paired_at': created_at,
                        'last_seen_at': last_seen or None,
                        'age_seconds': age,
                        'online': age is not None and age <= 90,
                        'session_expires_at': sess_exp,
                        'refresh_expires_at': None,
                        'has_refresh_token': False,
                        'current': is_current,
                        'pending_host_validation': bool(session.get('pending_host_validation')),
                        'reports': {
                            kind: {'accepted_at': r_at, 'age_seconds': max(0, int(now - r_at))}
                            for kind, r_at in (session.get('report_receipts') or {}).items()
                        },
                    }
                else:
                    row['created_at'] = min(row['created_at'], created_at)
                    row['paired_at'] = row['created_at']
                    if last_seen and (row['last_seen_at'] is None or last_seen > row['last_seen_at']):
                        row['last_seen_at'] = last_seen
                        row['age_seconds'] = age
                        row['online'] = age is not None and age <= 90
                    row['session_expires_at'] = max(_safe_num(row.get('session_expires_at')), sess_exp)
                    row['current'] = bool(row['current'] or is_current)

            for rt_hash, rt in self._mobile_refresh_tokens.items():
                if not isinstance(rt, dict):
                    continue
                if user_id and _clean_text(rt.get('user_id'), 120) != user_id:
                    continue
                if rt.get('revoked') is True or _safe_num(rt.get('expires_at')) <= now:
                    continue
                if not self._mobile_session_matches_pairing(rt, current_pairing_hash):
                    continue
                dev_id = _clean_device_id(rt.get('device_id')) or f'rt_{rt_hash[:12]}'
                rt_exp = _safe_num(rt.get('expires_at'))
                rt_used = _safe_num(rt.get('last_used_at') or rt.get('created_at'))
                rt_created = _safe_num(rt.get('created_at'), now)
                row = by_device.get(dev_id)
                if row is None:
                    by_device[dev_id] = {
                        'device_id': dev_id,
                        'device_name': _clean_text(rt.get('device_name'), 100) or 'Android 设备',
                        'created_at': rt_created,
                        'paired_at': rt_created,
                        'last_seen_at': rt_used or None,
                        'age_seconds': max(0, int(now - rt_used)) if rt_used else None,
                        'online': False,
                        'session_expires_at': None,
                        'refresh_expires_at': rt_exp,
                        'has_refresh_token': True,
                        'current': bool(current_device_id and dev_id == current_device_id),
                        'pending_host_validation': bool(rt.get('pending_host_validation')),
                        'reports': {},
                    }
                else:
                    row['refresh_expires_at'] = max(_safe_num(row.get('refresh_expires_at')), rt_exp)
                    row['has_refresh_token'] = True
                    if not row['device_name'] and rt.get('device_name'):
                        row['device_name'] = _clean_text(rt.get('device_name'), 100)
        return sorted(
            by_device.values(),
            key=lambda item: (not bool(item.get('current')), -_safe_num(item.get('last_seen_at') or item.get('created_at'))),
        )

    async def mobile_auth_devices(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        user_id = _clean_text(auth.get('user_id'), 120)
        devices = self._mobile_list_devices_for_user(
            user_id,
            current_device_id=_clean_device_id(auth.get('device_id')),
            current_session_ref=_clean_text(auth.get('snapshot_session_ref'), 120),
        )
        return ({'ok': True, 'data': {'devices': devices, 'count': len(devices)}}, 200)

    def _mobile_revoke_device_for_user(self, user_id: str, device_id: str) -> dict[str, Any]:
        target_uid = _clean_text(user_id, 120)
        target_dev = _clean_device_id(device_id)
        if not target_dev:
            return {'found': False, 'sessions_revoked': 0, 'refresh_tokens_revoked': 0}
        sessions_revoked = 0
        refresh_revoked = 0
        sockets_to_close: list[Any] = []
        affected_users: set[str] = set()
        with self._mobile_state_lock:
            for token_hash, session in list(self._mobile_sessions.items()):
                if not isinstance(session, dict):
                    continue
                uid = _clean_text(session.get('user_id'), 120)
                if target_uid and uid != target_uid:
                    continue
                sess_dev = _clean_device_id(session.get('device_id')) or f'sess_{token_hash[:12]}'
                if sess_dev == target_dev:
                    self._mobile_sessions.pop(token_hash, None)
                    sessions_revoked += 1
                    if uid:
                        affected_users.add(uid)
            for rt_hash, rt in list(self._mobile_refresh_tokens.items()):
                if not isinstance(rt, dict):
                    continue
                uid = _clean_text(rt.get('user_id'), 120)
                if target_uid and uid != target_uid:
                    continue
                rt_dev = _clean_device_id(rt.get('device_id')) or f'rt_{rt_hash[:12]}'
                if rt_dev == target_dev:
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    self._mobile_revoked_refresh_hashes.add(rt_hash)
                    refresh_revoked += 1
                    if uid:
                        affected_users.add(uid)
            self._mobile_purge_device_retry_grace_locked(target_dev)
            for uid in affected_users:
                self._mobile_snapshot_owner.session_changed(uid)
                for ws in list(self._mobile_event_ws_clients.get(uid, ())):
                    meta = self._mobile_event_ws_meta.get(id(ws), {})
                    if meta.get('device_id') == target_dev:
                        sockets_to_close.append(ws)
        if sessions_revoked or refresh_revoked:
            self._mobile_save_persisted_state(explicit_empty=True)
            for ws in sockets_to_close:
                try:
                    loop = asyncio.get_running_loop()
                    if not getattr(ws, 'closed', True):
                        loop.create_task(ws.close(code=4001, message=b'device_revoked'))
                except Exception:
                    pass
        return {
            'found': bool(sessions_revoked or refresh_revoked),
            'device_id': target_dev,
            'sessions_revoked': sessions_revoked,
            'refresh_tokens_revoked': refresh_revoked,
        }

    def _mobile_revoke_all_on_token_rotation(self) -> None:
        """Invalidate all in-memory sessions, refresh tokens, and active QR codes on token rotation."""
        sockets_to_close: list[Any] = []
        affected_users: set[str] = set()
        with self._mobile_state_lock:
            for session in self._mobile_sessions.values():
                if isinstance(session, dict) and session.get('user_id'):
                    affected_users.add(_clean_text(session.get('user_id'), 120))
            for rt_hash, rt in self._mobile_refresh_tokens.items():
                self._mobile_revoked_refresh_hashes.add(rt_hash)
                if isinstance(rt, dict) and rt.get('user_id'):
                    affected_users.add(_clean_text(rt.get('user_id'), 120))
            self._mobile_sessions.clear()
            self._mobile_refresh_tokens.clear()
            self._mobile_refresh_retry_grace.clear()
            self._mobile_qr_codes.clear()
            self._mobile_state_disk_protected = False
            for uid in affected_users:
                self._mobile_snapshot_owner.session_changed(uid)
                sockets_to_close.extend(list(self._mobile_event_ws_clients.get(uid, ())))
        self._mobile_save_persisted_state(explicit_empty=True)
        for ws in sockets_to_close:
            try:
                loop = asyncio.get_running_loop()
                if not getattr(ws, 'closed', True):
                    loop.create_task(ws.close(code=4001, message=b'pairing_token_rotated'))
            except Exception:
                pass

    async def mobile_auth_revoke(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        device_id = _clean_device_id(payload.get('device_id'))
        if not device_id:
            return self._mobile_json_error_v2('请提供有效的 device_id', 400, code='device_id_required')
        user_id = _clean_text(auth.get('user_id'), 120)
        res = self._mobile_revoke_device_for_user(user_id, device_id)
        if not res['found']:
            return self._mobile_json_error_v2('未找到该已配对设备', 404, code='device_not_found')
        return ({'ok': True, 'data': {'revoked': True, **res}}, 200)

    async def mobile_auth_delete_device(self, device_id: str = '') -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        clean_id = _clean_device_id(device_id)
        if not clean_id:
            return self._mobile_json_error_v2('请提供有效的 device_id', 400, code='device_id_required')
        user_id = _clean_text(auth.get('user_id'), 120)
        res = self._mobile_revoke_device_for_user(user_id, clean_id)
        if not res['found']:
            return self._mobile_json_error_v2('未找到该已配对设备', 404, code='device_not_found')
        return ({'ok': True, 'data': {'revoked': True, **res}}, 200)

    async def _mobile_aiohttp_delete_device(self, aio_request: Any) -> Any:
        device_id = _clean_device_id(aio_request.match_info.get('device_id', ''))
        return await self._mobile_aiohttp_dispatch(
            aio_request,
            handler=lambda: self.mobile_auth_delete_device(device_id=device_id),
        )

    # ------------------------------------------------------------------
    # Gateway Endpoint Suggestions & One-Time QR Code Pairing
    # ------------------------------------------------------------------
    def _mobile_gateway_port(self) -> int:
        bound = int(getattr(self, '_mobile_server_bound_port', 0) or 0)
        if bound > 0:
            return bound
        if callable(getattr(self, '_cfg_int', None)):
            return self._mobile_port()
        return 6322

    def _mobile_gateway_endpoint_suggestions(self) -> dict[str, Any]:
        """Enumerate phone-reachable gateway URLs on the actual mobile gateway port."""
        cfg_str = getattr(self, '_cfg_str', None)
        bind_host = self._mobile_host() if callable(cfg_str) else '0.0.0.0'
        public_base = cfg_str('mobile.public_base_url', '').rstrip('/') if callable(cfg_str) else ''
        return build_mobile_gateway_suggestions(
            gateway_port=self._mobile_gateway_port(),
            gateway_bind_host=bind_host,
            public_base_url=public_base,
        )

    def _mobile_detect_suggested_gateway_url(self, override_url: str = '') -> str:
        normalized = _normalize_http_origin_url(override_url)
        if normalized:
            return normalized
        return str(self._mobile_gateway_endpoint_suggestions().get('default_url') or '')

    def _mobile_build_qr_uri(
        self,
        *,
        gateway_url: str,
        ephemeral_code: str,
        fallback_urls: list[str],
        role_name: str = '',
    ) -> tuple[str, list[str]]:
        """Build backward-compatible single/multi-endpoint ``companion://pair`` URI."""
        ordered: list[str] = []
        seen: set[str] = set()
        for raw in [gateway_url, *fallback_urls]:
            norm = _normalize_http_origin_url(raw)
            if not norm or ',' in norm:
                continue
            key = norm.rstrip('/').lower()
            if key in seen:
                continue
            if ordered and _is_excluded_url(norm):
                continue
            seen.add(key)
            ordered.append(norm)
            if len(ordered) >= 4:
                break

        base_prefix = f'companion://pair?url={quote(gateway_url, safe="")}&code={quote(ephemeral_code, safe="")}'
        tail = '&v=2'
        if role_name:
            tail += f'&name={quote(role_name, safe="")}'

        chosen = list(ordered)
        while chosen:
            urls_part = f'&urls={quote(",".join(chosen), safe=",")}'
            candidate_uri = f'{base_prefix}{urls_part}{tail}'
            if len(candidate_uri.encode('utf-8')) <= _MOBILE_QR_MAX_URI_BYTES:
                return candidate_uri, chosen
            if len(chosen) == 1:
                break
            chosen.pop()

        return f'{base_prefix}{tail}', ([gateway_url] if gateway_url else [])

    def _mobile_issue_qr_code(
        self,
        *,
        base_url: str = '',
        ttl_seconds: int | None = None,
        user_id: str = '',
    ) -> dict[str, Any]:
        """Mint a short-lived single-use QR pairing code without exposing pairing_token."""
        if not self._mobile_enabled() or not self._mobile_pairing_token():
            raise ValueError('请先启用手机端连接网关并生成配对令牌')
        resolved_user = _clean_text(user_id, 120) or self._mobile_allowed_user_id()
        if not resolved_user:
            raise ValueError('未配置可配对的主要用户 ID，请先完成角色私聊绑定')

        ttl = MOBILE_QR_DEFAULT_TTL_SECONDS if ttl_seconds is None else max(
            MOBILE_QR_MIN_TTL_SECONDS, min(MOBILE_QR_MAX_TTL_SECONDS, int(ttl_seconds))
        )
        now = time.time()
        expires_at = now + ttl
        ephemeral_code = secrets.token_urlsafe(24)
        code_hash = self._mobile_token_key(ephemeral_code)
        qr_id = f'qr_{secrets.token_hex(8)}'
        endpoint_info = self._mobile_gateway_endpoint_suggestions()
        explicit_url = _normalize_http_origin_url(base_url)
        if base_url and not explicit_url:
            raise ValueError('手机访问地址格式无效，请使用 http:// 或 https:// 开头')
        if explicit_url:
            if _is_loopback_host(_url_hostname(explicit_url)):
                raise ValueError('不能使用 127.0.0.1 / localhost 本机回环地址，手机无法连接电脑本机回环')
            if _url_port(explicit_url) == _ASTRBOT_DASHBOARD_DEFAULT_PORT and self._mobile_gateway_port() != _ASTRBOT_DASHBOARD_DEFAULT_PORT:
                raise ValueError(f'6185 是 AstrBot 控制台端口，请改为移动端网关端口 {self._mobile_gateway_port()}')
        gateway_url = explicit_url or str(endpoint_info.get('default_url') or '')
        if not gateway_url:
            raise ValueError('未检测到可供手机访问的 Tailscale 或局域网地址，请手动填写手机访问地址')

        role_info = self._mobile_persona_read(resolved_user)
        role_name = _clean_text(role_info.get('bot_name'), 24) if isinstance(role_info, dict) else ''

        suggested_items = endpoint_info.get('suggested_urls') or []
        non_virtual_fallbacks = [
            str(item.get('url') or '')
            for item in suggested_items
            if isinstance(item, dict) and not item.get('virtual')
        ]
        fallback_pool = non_virtual_fallbacks or [
            str(item.get('url') or '') for item in suggested_items if isinstance(item, dict)
        ]
        uri, qr_urls = self._mobile_build_qr_uri(
            gateway_url=gateway_url,
            ephemeral_code=ephemeral_code,
            fallback_urls=fallback_pool,
            role_name=role_name,
        )

        with self._mobile_state_lock:
            for old_hash, entry in list(self._mobile_qr_codes.items()):
                if now - _safe_num(entry.get('expires_at')) > 300:
                    self._mobile_qr_codes.pop(old_hash, None)
            if len(self._mobile_qr_codes) >= MOBILE_QR_MAX_ACTIVE:
                oldest = min(self._mobile_qr_codes.items(), key=lambda p: _safe_num(p[1].get('created_at')))[0]
                self._mobile_qr_codes.pop(oldest, None)
            self._mobile_qr_codes[code_hash] = {
                'qr_id': qr_id,
                'created_at': now,
                'expires_at': expires_at,
                'used': False,
                'used_at': None,
                'claimed_device_id': '',
                'user_id': resolved_user,
                'gateway_url': gateway_url,
                'gateway_urls': list(qr_urls),
                'pairing_hash': self._mobile_pairing_scope_hash(),
            }

        return {
            'qr_id': qr_id,
            'code': ephemeral_code,
            'qr_code': ephemeral_code,
            'uri': uri,
            'qr_uri': uri,
            'gateway_url': gateway_url,
            'base_url': gateway_url,
            'gateway_urls': qr_urls,
            'suggested_urls': endpoint_info['suggested_urls'],
            'default_url': endpoint_info['default_url'],
            'gateway_port': endpoint_info['gateway_port'],
            'gateway_bind_host': endpoint_info['gateway_bind_host'],
            'bind_host_is_loopback': endpoint_info['bind_host_is_loopback'],
            'expires_at': expires_at,
            'ttl_seconds': ttl,
            'expires_in': ttl,
            'role_name': role_name,
            'user_id': resolved_user,
        }

    async def mobile_auth_qr_code(self) -> tuple[dict[str, Any], int]:
        """Owner/master-pairing authenticated QR code minting (``POST /auth/qr-code`` / ``/auth/qr-issue`` / ``/auth/qr-init``)."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        if self._mobile_pair_rate_limited():
            return self._mobile_json_error_v2('配对尝试过于频繁，请稍后再试', 429, code='rate_limited')
        auth = self._mobile_authorize(allow_pairing=True)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error_v2('仅允许持有主配对凭据的宿主生成配对二维码', 401, code='unauthorized')
        self._mobile_pair_rate_limited(succeeded=True)
        payload = await self._mobile_request_payload()
        raw_ttl = payload.get('ttl_seconds')
        ttl: int | None = None
        if raw_ttl is not None:
            try:
                ttl = int(raw_ttl)
            except (TypeError, ValueError):
                return self._mobile_json_error_v2('二维码有效期参数无效', 400, code='invalid_ttl')
        try:
            issued = self._mobile_issue_qr_code(
                base_url=_clean_text(payload.get('base_url') or payload.get('url'), 300),
                ttl_seconds=ttl,
                user_id=_clean_text(payload.get('user_id'), 120),
            )
        except ValueError as exc:
            return self._mobile_json_error_v2(str(exc), 400, code='qr_issue_failed')
        return ({'ok': True, 'data': issued}, 200)

    def _mobile_qr_status_lookup(self, *, qr_id: str = '', code: str = '') -> dict[str, Any]:
        """Inspect status of a minted QR code by ``qr_id`` or raw ``code``."""
        clean_id = _clean_text(qr_id, 64)
        clean_code = _clean_text(code, 128)
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        found: dict[str, Any] | None = None
        with self._mobile_state_lock:
            if clean_code:
                candidate_hash = self._mobile_token_key(clean_code)
                for stored_hash, entry in self._mobile_qr_codes.items():
                    if hmac.compare_digest(stored_hash, candidate_hash):
                        found = dict(entry)
                        break
            elif clean_id:
                for entry in self._mobile_qr_codes.values():
                    if entry.get('qr_id') == clean_id:
                        found = dict(entry)
                        break
        if found is None:
            return {'qr_id': clean_id, 'state': 'not_found'}
        if not self._mobile_session_matches_pairing(found, current_pairing_hash):
            state = 'invalidated'
        elif found.get('used'):
            state = 'claimed'
        elif _safe_num(found.get('expires_at')) <= now:
            state = 'expired'
        else:
            state = 'pending'
        return {
            'qr_id': _clean_text(found.get('qr_id'), 64),
            'state': state,
            'expires_at': _safe_num(found.get('expires_at')),
            'claimed_at': found.get('used_at'),
            'device_id': _clean_device_id(found.get('claimed_device_id')),
            'device_name': _clean_text(found.get('claimed_device_name'), 100),
        }

    async def mobile_auth_qr_status(self) -> tuple[dict[str, Any], int]:
        """Inspect status of a minted QR code (``GET /auth/qr-status``)."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        auth = self._mobile_authorize(allow_pairing=True)
        if not auth or not auth.get('pairing'):
            return self._mobile_json_error_v2('未授权的二维码状态查询', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        qr_id = _clean_text(payload.get('qr_id'), 64)
        code = _clean_text(payload.get('code'), 128)
        if not qr_id and not code:
            return self._mobile_json_error_v2('缺少 qr_id 或 code 参数', 400, code='qr_id_required')
        status_data = self._mobile_qr_status_lookup(qr_id=qr_id, code=code)
        return ({'ok': True, 'data': status_data}, 200)

    async def mobile_auth_qr_redeem(self) -> tuple[dict[str, Any], int]:
        """Single-use atomic QR pairing code redemption (``POST /auth/qr-redeem`` / ``/auth/qr-claim``)."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        if self._mobile_pair_rate_limited():
            return self._mobile_json_error_v2('配对尝试过于频繁，请稍后再试', 429, code='rate_limited')
        payload = await self._mobile_request_payload()
        code = _clean_text(payload.get('code'), 128)
        if not code:
            return self._mobile_json_error_v2('二维码配对码无效', 401, code='qr_code_invalid')
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        candidate_hash = self._mobile_token_key(code)

        matched_entry: dict[str, Any] | None = None
        matched_hash = ''
        error_result: tuple[dict[str, Any], int] | None = None
        with self._mobile_state_lock:
            entry: dict[str, Any] | None = None
            for stored_hash, candidate in list(self._mobile_qr_codes.items()):
                if hmac.compare_digest(stored_hash, candidate_hash):
                    matched_hash = stored_hash
                    entry = candidate
                    break
            if entry is None:
                error_result = self._mobile_json_error_v2('二维码无效或已失效，请重新生成', 401, code='qr_code_invalid')
            elif not self._mobile_session_matches_pairing(entry, current_pairing_hash):
                self._mobile_qr_codes.pop(matched_hash, None)
                error_result = self._mobile_json_error_v2('配对令牌已更新，请重新生成二维码', 401, code='qr_code_invalid')
            elif entry.get('used'):
                error_result = self._mobile_json_error_v2('该二维码已被使用，请重新生成', 401, code='qr_code_used')
            elif _safe_num(entry.get('expires_at')) <= now:
                error_result = self._mobile_json_error_v2('二维码已过期，请重新生成', 401, code='qr_code_expired')
            else:
                # Atomically claim before releasing the lock (strict anti-replay).
                entry['used'] = True
                entry['used_at'] = now
                matched_entry = dict(entry)

        if error_result is not None:
            return error_result
        assert matched_entry is not None

        requested_user = _clean_text(payload.get('user_id'), 120)
        configured_user = self._mobile_allowed_user_id() or _clean_text(matched_entry.get('user_id'), 120)
        if not configured_user:
            return self._mobile_json_error_v2('未配置可配对的主要用户 ID', 400, code='user_not_configured')
        if requested_user and requested_user != configured_user:
            return self._mobile_json_error_v2('请求绑定的用户与网关配置不一致', 403, code='user_mismatch')

        _host_ctx, host_err = self._mobile_verify_v2_pairing_user(configured_user)
        if host_err is not None:
            return host_err

        creds = self._mobile_issue_device_credentials(
            configured_user,
            device_name=_clean_text(payload.get('device_name'), 100) or '陪伴终端 Android',
            device_id=_clean_device_id(payload.get('device_id')),
            now=now,
        )
        with self._mobile_state_lock:
            if matched_hash in self._mobile_qr_codes:
                self._mobile_qr_codes[matched_hash]['claimed_device_id'] = creds['device_id']
                self._mobile_qr_codes[matched_hash]['claimed_device_name'] = creds['device_name']
        self._mobile_pair_rate_limited(succeeded=True)
        result = await self._mobile_status_response(
            creds['session'], session_token=creds['session_token'], discover_capabilities=False,
        )
        persona_info = self._mobile_persona_read(configured_user)
        result['data']['session_token'] = creds['session_token']
        result['data']['session_expires_at'] = creds['session_expires_at']
        result['data']['refresh_token'] = creds['refresh_token']
        result['data']['refresh_expires_at'] = creds['refresh_expires_at']
        result['data']['device_id'] = creds['device_id']
        result['data']['api_version'] = MOBILE_API_VERSION_V2
        result['data']['role_name'] = _clean_text(persona_info.get('bot_name'), 24)
        logger.info(
            '[RealityCompanion] Android 移动端已通过二维码完成配对: user=%s device=%s',
            configured_user,
            creds['device_id'],
        )
        return (result, 200)

    # ------------------------------------------------------------------
    # aiohttp Token Extraction, Living Presence & `/events/ws`
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_explicit_aiohttp_token(aio_request: Any, *, allow_query_token: bool = True) -> str:
        headers = {str(k).lower(): str(v) for k, v in getattr(aio_request, 'headers', {}).items()}
        direct = _clean_text(headers.get('x-companion-mobile-token'), 240)
        if direct:
            return direct
        auth_hdr = _clean_text(headers.get('authorization'), 260)
        if auth_hdr.lower().startswith('bearer '):
            bearer = auth_hdr[7:].strip()[:240]
            if bearer:
                return bearer
        if allow_query_token:
            try:
                q_token = _clean_text(aio_request.query.get('token'), 240)
            except Exception:
                q_token = ''
            if q_token:
                return q_token
        return ''

    def _mobile_authorize_aiohttp_request(
        self,
        aio_request: Any,
        *,
        allow_query_token: bool = True,
    ) -> dict[str, Any] | None:
        headers = {str(k).lower(): str(v) for k, v in getattr(aio_request, 'headers', {}).items()}
        explicit_token = self._extract_explicit_aiohttp_token(aio_request, allow_query_token=allow_query_token)
        if not explicit_token:
            return None
        if not headers.get('x-companion-mobile-token') and not headers.get('authorization'):
            headers['x-companion-mobile-token'] = explicit_token
        from .mobile_gateway import _MobileRequestState, _mobile_request_state
        state = _MobileRequestState(
            headers=headers,
            host='',
            remote_addr=str(getattr(aio_request, 'remote', '') or ''),
            payload={},
        )
        ctx_tok = _mobile_request_state.set(state)
        try:
            return self._mobile_authorize()
        finally:
            _mobile_request_state.reset(ctx_tok)

    def _mobile_resolve_extension_bus(self, api: Any | None = None) -> Any | None:
        getter = getattr(self, '_mobile_extension_bus', None)
        if callable(getter):
            try:
                bus = getter()
                if bus is not None:
                    return bus
            except Exception:
                pass
        controller = getattr(self, 'controller', None)
        host_api = api
        if host_api is None and callable(getattr(self, 'v2_host_api', None)):
            try:
                host_api = self.v2_host_api()
            except Exception:
                host_api = None
        for owner in (
            host_api,
            controller,
            getattr(controller, 'extension_api', None) if controller is not None else None,
        ):
            if owner is None:
                continue
            for attr in ('extension_bus', '_extension_bus'):
                bus = getattr(owner, attr, None)
                if bus is not None:
                    return bus
        return None

    def _mobile_has_map_extension(self, api: Any | None = None) -> bool:
        resolved_api = api
        if resolved_api is None and callable(getattr(self, 'v2_host_api', None)):
            try:
                resolved_api = self.v2_host_api()
            except Exception:
                resolved_api = None
        if resolved_api is not None:
            list_world_fn = getattr(resolved_api, 'list_world_providers', None)
            if callable(list_world_fn):
                try:
                    world_items = list_world_fn()
                    if world_items and len(world_items) > 0:
                        return True
                except Exception:
                    pass
        bus = self._mobile_resolve_extension_bus(resolved_api)
        if bus is not None:
            mounts = getattr(bus, 'http_mounts', None)
            if mounts is not None:
                for attr in ('has_prefix', 'has_mount'):
                    fn = getattr(mounts, attr, None)
                    if callable(fn):
                        try:
                            if fn('/map'):
                                return True
                        except Exception:
                            pass
                entries = getattr(mounts, '_mounts', None) or getattr(mounts, 'mounts', None)
                if isinstance(entries, Mapping) and any(str(k).startswith('/map') for k in entries):
                    return True
            bus_list_world = getattr(bus, 'list_world_providers', None)
            if callable(bus_list_world):
                try:
                    world_items = bus_list_world()
                    if world_items and len(world_items) > 0:
                        return True
                except Exception:
                    pass
            ui_cards = getattr(bus, 'ui_cards', None)
            if ui_cards is not None:
                for attr in ('active_world_entries', 'list_world_providers'):
                    fn = getattr(ui_cards, attr, None)
                    if callable(fn):
                        try:
                            world_items = fn()
                            if world_items and len(world_items) > 0:
                                return True
                        except Exception:
                            pass
            providers = getattr(bus, 'world_globe', None) or getattr(bus, 'globe_providers', None)
            if providers:
                try:
                    if len(providers) > 0:
                        return True
                except Exception:
                    pass
        if resolved_api is not None:
            caps_fn = getattr(resolved_api, 'capabilities', None)
            if callable(caps_fn):
                try:
                    caps = caps_fn()
                    if isinstance(caps, Mapping) and caps.get('map_proxy') is True:
                        return True
                except Exception:
                    pass
        return False

    def _mobile_read_cached_weather(self, application: Any, location_city: str) -> dict[str, Any] | None:
        """Read already-cached weather from host ports without blocking on external HTTP."""
        for attr_owner in (application, getattr(application, 'calendar_planning', None), getattr(application, 'daily_outfit', None)):
            if attr_owner is None:
                continue
            port = getattr(attr_owner, 'weather_port', None)
            if port is None:
                continue
            for method_name in ('cached_weather', 'peek', 'get_cached', 'last_weather', 'snapshot'):
                fn = getattr(port, method_name, None)
                if not callable(fn):
                    continue
                try:
                    raw = fn(location_city) if location_city else fn()
                except TypeError:
                    try:
                        raw = fn()
                    except Exception:
                        continue
                except Exception:
                    continue
                if isinstance(raw, Mapping) and raw:
                    return dict(raw)
            cache = getattr(port, '_cache', None) or getattr(port, 'cache', None)
            if isinstance(cache, Mapping) and cache:
                entry = cache.get(location_city) if location_city else None
                if entry is None:
                    entry = next(iter(cache.values()), None)
                if isinstance(entry, tuple) and entry:
                    for item in entry:
                        if isinstance(item, Mapping):
                            return dict(item)
                elif isinstance(entry, Mapping):
                    inner = entry.get('weather') or entry.get('data') or entry
                    if isinstance(inner, Mapping):
                        return dict(inner)
        return None

    async def _mobile_build_presence(self, user_id: str) -> dict[str, Any]:
        now = time.time()
        at_utc = datetime.fromtimestamp(now, tz=timezone.utc)
        persona = self._mobile_persona_read(user_id)
        role_name = _clean_text(persona.get('bot_name'), 24) if isinstance(persona, dict) else ''
        mood = 'calm_warm'
        mood_label = '平静陪伴中'
        mood_emoji = '🌿'
        tz_name = _clean_text(getattr(self, 'environment_perception_timezone', ''), 80) or 'Asia/Shanghai'
        local_city = ''
        room = ''
        activity = ''
        short_quote = ''
        companion_coords: dict[str, float] | None = None
        world_mode = ''
        world_name = ''
        place_name = ''
        raw_weather: Mapping[str, Any] | None = None
        source = 'defaults'
        map_available = False

        api = None
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
        except Exception:
            api = None

        application = None
        context = None
        if api is not None:
            map_available = self._mobile_has_map_extension(api)
            try:
                resolved = (
                    api.mobile_target_context(user_id)
                    if callable(getattr(api, 'mobile_target_context', None))
                    else None
                )
                if isinstance(resolved, tuple) and len(resolved) == 3:
                    _sess, application, context = resolved
                    source = 'v2_state'
            except Exception:
                application, context = None, None

            # 1. Optional timezone policy from host API (compatible with both key conventions)
            tz_from_policy = False
            tz_getter = getattr(api, 'get_timezone_policy', None)
            if callable(tz_getter):
                try:
                    tz_doc = tz_getter(context=context) if context is not None else tz_getter()
                except TypeError:
                    try:
                        tz_doc = tz_getter()
                    except Exception:
                        tz_doc = None
                except Exception:
                    tz_doc = None
                if isinstance(tz_doc, Mapping):
                    candidate_tz = _clean_text(
                        tz_doc.get('effective_role_timezone') or tz_doc.get('effective_timezone') or tz_doc.get('timezone'),
                        80,
                    )
                    if candidate_tz:
                        tz_name = candidate_tz
                        tz_from_policy = True

            # 2. Optional companion mood bridge API
            mood_getter = getattr(api, 'get_companion_mood', None)
            if callable(mood_getter):
                try:
                    mood_doc = mood_getter(user_id=user_id)
                except TypeError:
                    try:
                        mood_doc = mood_getter(user_id)
                    except Exception:
                        mood_doc = None
                except Exception:
                    mood_doc = None
                if isinstance(mood_doc, Mapping):
                    source = 'v2_state'
                    m_axes = mood_doc.get('axes') if isinstance(mood_doc.get('axes'), Mapping) else None
                    if m_axes:
                        mood, mood_emoji = _derive_mood_from_axes(m_axes)
                    m_code = _clean_text(mood_doc.get('mood') or mood_doc.get('code'), 32)
                    m_label = _clean_text(mood_doc.get('label') or mood_doc.get('description') or mood_doc.get('summary'), 60)
                    m_emoji = _clean_text(mood_doc.get('emoji'), 8)
                    if m_code:
                        mood = m_code
                    if m_label:
                        mood_label = m_label
                    if m_emoji:
                        mood_emoji = m_emoji

            # 3. Direct V2 role_state / calendar / continuity read (never calls nonexistent current_mood!)
            if application is not None and context is not None:
                role_state_svc = getattr(application, 'role_state', None)
                state_settings: Mapping[str, Any] = {}
                if role_state_svc is not None:
                    settings_fn = getattr(role_state_svc, 'settings', None)
                    if callable(settings_fn):
                        try:
                            raw_settings = settings_fn(context)
                            if isinstance(raw_settings, tuple) and raw_settings and isinstance(raw_settings[0], Mapping):
                                state_settings = raw_settings[0]
                            elif isinstance(raw_settings, Mapping):
                                state_settings = raw_settings
                        except Exception:
                            state_settings = {}
                    if state_settings:
                        cfg_tz = _clean_text(state_settings.get('timezone') or state_settings.get('role_timezone'), 80)
                        if cfg_tz:
                            tz_name = cfg_tz
                        cfg_city = _clean_text(
                            state_settings.get('weather_location')
                            or state_settings.get('city')
                            or state_settings.get('location_city'),
                            48,
                        )
                        if cfg_city:
                            local_city = cfg_city
                    read_fn = getattr(role_state_svc, 'read', None)
                    if callable(read_fn):
                        raw_state = None
                        try:
                            raw_state = read_fn(context, at=at_utc, injection=True)
                        except TypeError:
                            try:
                                raw_state = read_fn(context, at=at_utc)
                            except TypeError:
                                try:
                                    raw_state = read_fn(context)
                                except Exception:
                                    raw_state = None
                            except Exception:
                                raw_state = None
                        except Exception:
                            raw_state = None
                        if isinstance(raw_state, Mapping):
                            values = raw_state.get('values') if isinstance(raw_state.get('values'), Mapping) else raw_state
                            raw_mood = values.get('mood')
                            if isinstance(raw_mood, Mapping):
                                axes = raw_mood.get('axes') if isinstance(raw_mood.get('axes'), Mapping) else None
                                if axes:
                                    mood, mood_emoji = _derive_mood_from_axes(axes)
                                m_code = _clean_text(raw_mood.get('mood') or raw_mood.get('code'), 32)
                                m_desc = _clean_text(raw_mood.get('description') or raw_mood.get('label'), 60)
                                m_emoji = _clean_text(raw_mood.get('emoji'), 8)
                                if m_code:
                                    mood = m_code
                                if m_desc:
                                    mood_label = m_desc
                                if m_emoji:
                                    mood_emoji = m_emoji
                            elif isinstance(raw_mood, str) and raw_mood.strip():
                                mood_label = _clean_text(raw_mood, 60)
                            loc_text = _clean_text(values.get('location'), 60)
                            room_cat = _clean_text(values.get('room_category'), 40)
                            busy_text = _clean_text(values.get('busy'), 60)
                            if room_cat:
                                room = room_cat
                            elif loc_text:
                                place_name = loc_text
                            if loc_text and not place_name:
                                place_name = loc_text
                            if busy_text and not activity:
                                activity = busy_text
                            sleep_exec = raw_state.get('sleep_execution')
                            if isinstance(sleep_exec, Mapping):
                                sleep_tz = _clean_text(sleep_exec.get('timezone'), 80)
                                if sleep_tz:
                                    tz_name = sleep_tz
                            lease = raw_state.get('life_lease') or raw_state.get('active_episode')
                            if isinstance(lease, Mapping):
                                lease_act = _clean_text(lease.get('activity'), 80)
                                if lease_act:
                                    activity = lease_act
                            state_weather = raw_state.get('weather') or values.get('weather')
                            if isinstance(state_weather, Mapping):
                                raw_weather = state_weather

                # Active calendar item provides current real activity when present
                cal_svc = getattr(application, 'calendar', None)
                if cal_svc is not None and callable(getattr(cal_svc, 'occurrences', None)):
                    try:
                        occ = cal_svc.occurrences(context, start=at_utc - timedelta(hours=2), end=at_utc + timedelta(hours=2))
                        items = occ.get('items', ()) if isinstance(occ, Mapping) else ()
                        for item in items:
                            if not isinstance(item, Mapping):
                                continue
                            if _clean_text(item.get('state'), 32) == 'cancelled':
                                continue
                            s_raw = _clean_text(item.get('start') or item.get('start_at'), 64)
                            e_raw = _clean_text(item.get('end') or item.get('end_at'), 64)
                            try:
                                s_dt = datetime.fromisoformat(s_raw.replace('Z', '+00:00')) if s_raw else None
                                e_dt = datetime.fromisoformat(e_raw.replace('Z', '+00:00')) if e_raw else None
                            except ValueError:
                                s_dt, e_dt = None, None
                            if s_dt is not None and e_dt is not None:
                                if s_dt.tzinfo is None:
                                    s_dt = s_dt.replace(tzinfo=timezone.utc)
                                if e_dt.tzinfo is None:
                                    e_dt = e_dt.replace(tzinfo=timezone.utc)
                                if s_dt <= at_utc <= e_dt:
                                    title = _clean_text(item.get('title'), 80)
                                    if title:
                                        activity = title
                                    item_room = _clean_text(item.get('room_category'), 40)
                                    if item_room and not room:
                                        room = item_room
                                    item_loc = _clean_text(item.get('location'), 60)
                                    if item_loc and not place_name:
                                        place_name = item_loc
                                    break
                    except Exception:
                        pass

                # Non-blocking cached weather lookup from host weather_port
                if raw_weather is None:
                    cached_w = self._mobile_read_cached_weather(application, local_city)
                    if isinstance(cached_w, Mapping):
                        raw_weather = cached_w
                        if not local_city:
                            local_city = _clean_text(cached_w.get('city') or cached_w.get('location'), 48)

            # 4. Optional continuity snapshot (get_companion_snapshot)
            snap_fn = getattr(api, 'get_companion_snapshot', None)
            if callable(snap_fn):
                try:
                    snap = snap_fn(context=context, now=at_utc) if context is not None else snap_fn(now=at_utc)
                except TypeError:
                    try:
                        snap = snap_fn()
                    except Exception:
                        snap = None
                except Exception:
                    snap = None
                if isinstance(snap, Mapping):
                    lease = snap.get('life_lease') or snap.get('active_episode')
                    if isinstance(lease, Mapping) and not activity:
                        activity = _clean_text(lease.get('activity'), 80)
                    tz_pol = snap.get('timezone_policy')
                    if isinstance(tz_pol, Mapping):
                        snap_tz = _clean_text(
                            tz_pol.get('effective_role_timezone') or tz_pol.get('effective_timezone'),
                            80,
                        )
                        if snap_tz:
                            tz_name = snap_tz
                            tz_from_policy = True
                    if isinstance(snap.get('weather'), Mapping) and raw_weather is None:
                        raw_weather = snap['weather']
                    if not local_city:
                        local_city = _clean_text(snap.get('local_city') or snap.get('city'), 48)

            # 5. Optional world/map telemetry (collect_world_globe) - never blocks or errors when map absent
            globe_fn = getattr(api, 'collect_world_globe', None)
            if callable(globe_fn):
                try:
                    globe = globe_fn(user_id=user_id)
                    if inspect.isawaitable(globe):
                        globe = await asyncio.wait_for(globe, timeout=1.5)
                except TypeError:
                    try:
                        globe = globe_fn()
                        if inspect.isawaitable(globe):
                            globe = await asyncio.wait_for(globe, timeout=1.5)
                    except Exception:
                        globe = None
                except Exception:
                    globe = None
                if isinstance(globe, Mapping):
                    globe_connected = globe.get('connected') is True
                    provider_meta = globe.get('provider') if isinstance(globe.get('provider'), Mapping) else None
                    telemetry = globe.get('telemetry') if isinstance(globe.get('telemetry'), Mapping) else None
                    primary = (
                        telemetry.get('primary')
                        if telemetry is not None and isinstance(telemetry.get('primary'), Mapping)
                        else None
                    )
                    has_flat_globe = bool(
                        globe.get('available') is True
                        or globe.get('world_mode')
                        or globe.get('place_name')
                        or globe.get('coordinates')
                        or globe.get('companion_coords')
                    )
                    has_envelope_globe = bool(
                        globe_connected
                        or (
                            telemetry is not None
                            and (
                                primary is not None
                                or telemetry.get('coordinates')
                                or telemetry.get('companion_coords')
                                or telemetry.get('place_name')
                                or telemetry.get('city')
                                or telemetry.get('local_city')
                            )
                        )
                    )
                    if has_envelope_globe or has_flat_globe:
                        map_available = True
                        source = 'map_world' if source == 'defaults' else 'v2_state+map'
                        world_mode = _clean_text(
                            globe.get('world_mode')
                            or globe.get('mode')
                            or (telemetry.get('world_mode') if telemetry is not None else '')
                            or (telemetry.get('mode') if telemetry is not None else '')
                            or (primary.get('space_category') if primary is not None else ''),
                            40,
                        )
                        world_name = _clean_text(
                            globe.get('world_name')
                            or globe.get('world')
                            or (telemetry.get('world_name') if telemetry is not None else '')
                            or (telemetry.get('world') if telemetry is not None else '')
                            or (
                                (provider_meta.get('display_name') or provider_meta.get('title'))
                                if provider_meta is not None
                                else ''
                            ),
                            60,
                        )
                        g_place = _clean_text(
                            globe.get('place_name')
                            or globe.get('place')
                            or (telemetry.get('place_name') if telemetry is not None else '')
                            or (telemetry.get('place') if telemetry is not None else '')
                            or (primary.get('label') if primary is not None else ''),
                            60,
                        )
                        if g_place:
                            place_name = g_place
                        g_city = _clean_text(
                            globe.get('city')
                            or globe.get('local_city')
                            or (telemetry.get('city') if telemetry is not None else '')
                            or (telemetry.get('local_city') if telemetry is not None else '')
                            or (
                                (
                                    primary.get('city')
                                    or primary.get('local_city')
                                    or primary.get('region')
                                    or primary.get('label')
                                )
                                if primary is not None
                                else ''
                            ),
                            48,
                        )
                        if g_city:
                            local_city = g_city
                        g_room = _clean_text(
                            globe.get('room')
                            or globe.get('room_name')
                            or (telemetry.get('room') if telemetry is not None else '')
                            or (telemetry.get('room_name') if telemetry is not None else '')
                            or (
                                (primary.get('room') or primary.get('room_name') or primary.get('sub_label'))
                                if primary is not None
                                else ''
                            ),
                            48,
                        )
                        if g_room:
                            room = g_room
                        g_act = _clean_text(
                            globe.get('activity')
                            or (telemetry.get('activity') if telemetry is not None else '')
                            or (
                                (primary.get('activity') or primary.get('status_label'))
                                if primary is not None
                                else ''
                            ),
                            80,
                        )
                        if g_act and not activity:
                            activity = g_act
                        g_quote = _clean_text(
                            globe.get('short_quote')
                            or globe.get('quote')
                            or (telemetry.get('short_quote') if telemetry is not None else '')
                            or (telemetry.get('quote') if telemetry is not None else ''),
                            120,
                        )
                        if g_quote:
                            short_quote = g_quote
                        g_tz = _clean_text(
                            globe.get('timezone')
                            or (telemetry.get('timezone') if telemetry is not None else ''),
                            80,
                        )
                        if not g_tz and not tz_from_policy and primary is not None:
                            g_tz = _clean_text(primary.get('timezone') or primary.get('tz'), 80)
                        if g_tz:
                            tz_name = g_tz
                        if isinstance(globe.get('weather'), Mapping):
                            raw_weather = globe['weather']
                        elif telemetry is not None and isinstance(telemetry.get('weather'), Mapping):
                            raw_weather = telemetry['weather']
                        elif primary is not None and isinstance(primary.get('weather'), Mapping):
                            raw_weather = primary['weather']
                        elif (
                            raw_weather is None
                            and primary is not None
                            and isinstance(primary.get('weather'), str)
                            and primary['weather'].strip()
                        ):
                            w_str = _clean_text(primary['weather'], 48)
                            if w_str:
                                raw_weather = {'condition': w_str, 'label': w_str}
                        for coords_obj in (
                            globe.get('coordinates'),
                            globe.get('companion_coords'),
                            telemetry.get('coordinates') if telemetry is not None else None,
                            telemetry.get('companion_coords') if telemetry is not None else None,
                            primary,
                            telemetry,
                            globe,
                        ):
                            if not isinstance(coords_obj, Mapping):
                                continue
                            raw_lat = coords_obj.get('lat')
                            if raw_lat is None:
                                raw_lat = coords_obj.get('latitude')
                            raw_lng = coords_obj.get('lng')
                            if raw_lng is None:
                                raw_lng = coords_obj.get('lon')
                            if raw_lng is None:
                                raw_lng = coords_obj.get('longitude')
                            c_lat = _extract_finite_coord(raw_lat, -90.0, 90.0)
                            c_lng = _extract_finite_coord(raw_lng, -180.0, 180.0)
                            if c_lat is not None and c_lng is not None:
                                companion_coords = {'lat': c_lat, 'lng': c_lng}
                                break

        try:
            tz = zoneinfo.ZoneInfo(tz_name)
        except Exception:
            tz_name = 'Asia/Shanghai'
            try:
                tz = zoneinfo.ZoneInfo(tz_name)
            except Exception:
                tz = timezone.utc
        local_dt = datetime.fromtimestamp(now, tz=tz)
        default_is_night = local_dt.hour < 6 or local_dt.hour >= 19
        weather_out = _normalize_presence_weather(raw_weather, default_is_night=default_is_night)

        user_city = ''
        distance_km: float | None = None
        with self._mobile_state_lock:
            stored_loc = self._mobile_locations.get(user_id)
            raw_loc = dict(stored_loc) if isinstance(stored_loc, dict) else None
        if isinstance(raw_loc, dict):
            received_at = _safe_num(raw_loc.get('received_at') or raw_loc.get('captured_at'))
            if received_at and now - received_at <= self._mobile_location_ttl():
                amap = raw_loc.get('amap') if isinstance(raw_loc.get('amap'), dict) else {}
                user_city = _clean_text(amap.get('city') or amap.get('province'), 40)
                if companion_coords is not None:
                    u_lat = _extract_finite_coord(raw_loc.get('latitude'), -90.0, 90.0)
                    u_lng = _extract_finite_coord(raw_loc.get('longitude'), -180.0, 180.0)
                    if u_lat is not None and u_lng is not None:
                        distance_km = _haversine_km(u_lat, u_lng, companion_coords['lat'], companion_coords['lng'])

        together_ext = self.native_extension('together') if callable(getattr(self, 'native_extension', None)) else None
        avatar_url = '/avatar' if together_ext is not None else ''

        return {
            'role_name': role_name,
            'avatar_url': avatar_url,
            'mood': mood,
            'mood_label': mood_label,
            'mood_emoji': mood_emoji,
            'local_city': local_city,
            'timezone': tz_name,
            'local_time_iso': local_dt.isoformat(),
            'local_time_display': local_dt.strftime('%H:%M'),
            'weather': weather_out,
            'room': room or '',
            'activity': activity,
            'short_quote': short_quote,
            'companion_coords': companion_coords,
            'user_city': user_city,
            'distance_km': distance_km,
            'map_available': bool(map_available),
            'world_mode': world_mode if map_available else '',
            'world_name': world_name if map_available else '',
            'place_name': place_name,
            'room_available': together_ext is not None,
            'updated_at': now,
            'source': source,
        }

    async def mobile_companion_presence(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        user_id = _clean_text(auth.get('user_id'), 120)
        data = await self._mobile_build_presence(user_id)
        return ({'ok': True, 'data': data}, 200)

    def _mobile_send_ws_payload_now(self, uid: str, event_type: str, data: dict[str, Any]) -> int:
        with self._mobile_state_lock:
            clients = list(self._mobile_event_ws_clients.get(uid, ()))
        if not clients:
            return 0
        payload = json.dumps({'type': event_type, 'data': data, 'ts': time.time()}, ensure_ascii=False)

        async def _send(ws: Any) -> None:
            try:
                if not getattr(ws, 'closed', True):
                    await ws.send_str(payload)
            except Exception:
                with self._mobile_state_lock:
                    group = self._mobile_event_ws_clients.get(uid)
                    if group is not None:
                        group.discard(ws)
                    self._mobile_event_ws_meta.pop(id(ws), None)

        scheduled = 0
        for ws in clients:
            if getattr(ws, 'closed', True):
                with self._mobile_state_lock:
                    group = self._mobile_event_ws_clients.get(uid)
                    if group is not None:
                        group.discard(ws)
                    self._mobile_event_ws_meta.pop(id(ws), None)
                continue
            try:
                creator = getattr(self, '_create_lifecycle_background_task', None)
                if callable(creator):
                    creator(_send(ws), label='mobile_events_ws_push')
                else:
                    asyncio.create_task(_send(ws))
                scheduled += 1
            except RuntimeError:
                break
        if scheduled > 0:
            with self._mobile_state_lock:
                self._mobile_ws_last_sent[(uid, event_type)] = time.monotonic()
        return scheduled

    def _mobile_broadcast_event(
        self,
        user_id: str,
        event_type: str,
        data: dict[str, Any],
        *,
        immediate: bool = False,
    ) -> int:
        """Broadcast a WS event to *user_id* with per-(user_id, event_type) trailing-edge throttling."""
        uid = _clean_text(user_id, 120)
        ev_type = _clean_text(event_type, 64)
        if not uid or not ev_type or self._mobile_runtime_stopped:
            return 0
        throttle = max(0.0, float(getattr(self, '_mobile_ws_throttle_seconds', MOBILE_WS_BROADCAST_THROTTLE_SECONDS)))
        key = (uid, ev_type)
        now_mono = time.monotonic()
        with self._mobile_state_lock:
            clients = self._mobile_event_ws_clients.get(uid)
            if not clients:
                return 0
            last_sent = self._mobile_ws_last_sent.get(key, 0.0)
            elapsed = now_mono - last_sent if last_sent > 0.0 else throttle
            if immediate or throttle <= 0.0 or (elapsed >= throttle and key not in self._mobile_ws_throttle_handles):
                existing_handle = self._mobile_ws_throttle_handles.pop(key, None)
                self._mobile_ws_pending_payloads.pop(key, None)
                self._mobile_ws_last_sent[key] = now_mono
                send_now = True
                delay = 0.0
            else:
                self._mobile_ws_pending_payloads[key] = dict(data) if isinstance(data, Mapping) else {}
                send_now = False
                existing_handle = None
                delay = max(0.01, throttle - elapsed) if last_sent > 0.0 else throttle
                already_scheduled = key in self._mobile_ws_throttle_handles
        if existing_handle is not None:
            try:
                existing_handle.cancel()
            except Exception:
                pass
        if send_now:
            return self._mobile_send_ws_payload_now(uid, ev_type, dict(data) if isinstance(data, Mapping) else {})

        if already_scheduled:
            return 0
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return 0

        def _flush_trailing() -> None:
            with self._mobile_state_lock:
                self._mobile_ws_throttle_handles.pop(key, None)
                pending = self._mobile_ws_pending_payloads.pop(key, None)
            if pending is not None and not self._mobile_runtime_stopped:
                self._mobile_send_ws_payload_now(uid, ev_type, pending)

        handle = loop.call_later(delay, _flush_trailing)
        with self._mobile_state_lock:
            self._mobile_ws_throttle_handles[key] = handle
        return 1

    def _mobile_notify_presence_changed(
        self,
        user_id: str | None = None,
        *,
        reason: str = '',
    ) -> int:
        """Schedule a trailing-edge throttled ``presence_update`` rebuild + WS push."""
        if self._mobile_runtime_stopped:
            return 0
        with self._mobile_state_lock:
            if user_id:
                uid = _clean_text(user_id, 120)
                targets = [uid] if uid and self._mobile_event_ws_clients.get(uid) else []
            else:
                targets = [uid for uid, group in self._mobile_event_ws_clients.items() if group]
        if not targets:
            return 0
        throttle = max(0.0, float(getattr(self, '_mobile_ws_throttle_seconds', MOBILE_WS_BROADCAST_THROTTLE_SECONDS)))
        scheduled = 0
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return 0

        for uid in targets:
            key = (uid, 'presence_update')
            now_mono = time.monotonic()
            with self._mobile_state_lock:
                if uid in self._mobile_ws_presence_handles:
                    continue
                last_sent = self._mobile_ws_last_sent.get(key, 0.0)
                elapsed = now_mono - last_sent if last_sent > 0.0 else throttle
                delay = 0.0 if (throttle <= 0.0 or elapsed >= throttle) else max(0.01, throttle - elapsed)

            async def _rebuild_and_push(target_uid: str = uid) -> None:
                try:
                    presence = await self._mobile_build_presence(target_uid)
                    self._mobile_send_ws_payload_now(target_uid, 'presence_update', presence)
                except Exception:
                    logger.debug('[RealityCompanion] 推送 presence_update 失败: user=%s reason=%s', target_uid, reason)

            def _trigger(target_uid: str = uid) -> None:
                with self._mobile_state_lock:
                    self._mobile_ws_presence_handles.pop(target_uid, None)
                    has_clients = bool(self._mobile_event_ws_clients.get(target_uid))
                if not has_clients or self._mobile_runtime_stopped:
                    return
                try:
                    creator = getattr(self, '_create_lifecycle_background_task', None)
                    if callable(creator):
                        creator(_rebuild_and_push(target_uid), label='mobile_ws_presence_push')
                    else:
                        asyncio.create_task(_rebuild_and_push(target_uid))
                except RuntimeError:
                    pass

            if delay <= 0.0:
                with self._mobile_state_lock:
                    self._mobile_ws_last_sent[key] = now_mono
                _trigger(uid)
            else:
                handle = loop.call_later(delay, _trigger)
                with self._mobile_state_lock:
                    self._mobile_ws_presence_handles[uid] = handle
            scheduled += 1
        return scheduled

    def _mobile_attach_host_event_hooks(self) -> None:
        """Subscribe to host extension bus events (when available) for live WS push."""
        self._mobile_detach_host_event_hooks()
        bus = self._mobile_resolve_extension_bus()
        events_hub = getattr(bus, 'events', None) if bus is not None else None
        subscribe = getattr(events_hub, 'subscribe', None) if events_hub is not None else None
        if not callable(subscribe):
            return

        event_map = (
            ('role.state_changed', 'presence_update'),
            ('calendar.changed', 'presence_update'),
            ('agenda.changed', 'presence_update'),
            ('world.presence_changed', 'presence_update'),
            ('chat.message_sent', 'presence_update'),
            ('device.context_updated', 'location_enriched'),
            ('room.cobuild_delta', 'room_cobuild_delta'),
            ('room.proposal_created', 'room_proposal_created'),
            ('room.proposal_decided', 'room_proposal_decided'),
            ('indoor.layout_updated', 'indoor_layout_updated'),
            ('photo.pinned', 'photo_pinned'),
            ('memory.added', 'memory_added'),
        )
        for bus_event, ws_event in event_map:
            def _make_handler(ev_name: str = bus_event, ws_type: str = ws_event):
                def _on_event(payload: Any = None) -> None:
                    data = dict(payload) if isinstance(payload, Mapping) else {}
                    uid = _clean_text(data.get('user_id'), 120) or self._mobile_allowed_user_id()
                    if ws_type == 'presence_update':
                        self._mobile_notify_presence_changed(uid or None, reason=ev_name)
                    elif uid:
                        self._mobile_broadcast_event(uid, ws_type, data)
                return _on_event

            try:
                token = subscribe(bus_event, _make_handler())
            except TypeError:
                try:
                    token = subscribe(bus_event, _make_handler(), subscriber_id=f'mobile_ws:{bus_event}')
                except Exception:
                    continue
            except Exception:
                continue
            if callable(token):
                self._mobile_bus_unsubscribers.append(token)
            else:
                unsub_fn = getattr(events_hub, 'unsubscribe', None)
                if callable(unsub_fn) and token is not None:
                    self._mobile_bus_unsubscribers.append(lambda t=token, fn=unsub_fn: fn(t))

    def _mobile_presence_fingerprint(self, user_id: str) -> tuple[Any, ...]:
        """Lightweight revision signature for state/schedule change detection while WS is connected."""
        api = None
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
        except Exception:
            api = None
        if api is None or not callable(getattr(api, 'mobile_target_context', None)):
            return ()
        try:
            resolved = api.mobile_target_context(user_id)
        except Exception:
            return ()
        if not isinstance(resolved, tuple) or len(resolved) != 3:
            return ()
        _sess, application, context = resolved
        state_rev = None
        active_cal_id = ''
        role_state_svc = getattr(application, 'role_state', None)
        if role_state_svc is not None and callable(getattr(role_state_svc, 'read', None)):
            try:
                raw_state = role_state_svc.read(context)
                if isinstance(raw_state, Mapping):
                    state_rev = (raw_state.get('revision'), raw_state.get('updated_at'))
            except Exception:
                pass
        cal_svc = getattr(application, 'calendar', None)
        if cal_svc is not None and callable(getattr(cal_svc, 'occurrences', None)):
            try:
                at_utc = datetime.now(timezone.utc)
                occ = cal_svc.occurrences(context, start=at_utc - timedelta(hours=1), end=at_utc + timedelta(hours=1))
                for item in (occ.get('items', ()) if isinstance(occ, Mapping) else ()):
                    if isinstance(item, Mapping) and _clean_text(item.get('state'), 32) != 'cancelled':
                        active_cal_id = f"{item.get('id', '')}:{item.get('title', '')}"
                        break
            except Exception:
                pass
        return (state_rev, active_cal_id)

    def _mobile_ensure_ws_state_watcher(self) -> None:
        if self._mobile_runtime_stopped:
            return
        existing = getattr(self, '_mobile_ws_watcher_task', None)
        if isinstance(existing, asyncio.Task) and not existing.done():
            return

        async def _watch() -> None:
            try:
                while not self._mobile_runtime_stopped:
                    await asyncio.sleep(MOBILE_WS_STATE_WATCH_INTERVAL_SECONDS)
                    with self._mobile_state_lock:
                        active_users = [uid for uid, group in self._mobile_event_ws_clients.items() if group]
                    if not active_users:
                        return
                    for uid in active_users:
                        sig = self._mobile_presence_fingerprint(uid)
                        if not sig:
                            continue
                        prev = self._mobile_ws_last_revisions.get(uid)
                        self._mobile_ws_last_revisions[uid] = sig
                        if prev is not None and sig != prev:
                            self._mobile_notify_presence_changed(uid, reason='state_revision_changed')
            except asyncio.CancelledError:
                raise
            except Exception:
                pass

        try:
            creator = getattr(self, '_create_lifecycle_background_task', None)
            self._mobile_ws_watcher_task = (
                creator(_watch(), label='mobile_ws_state_watcher')
                if callable(creator)
                else asyncio.create_task(_watch())
            )
        except RuntimeError:
            self._mobile_ws_watcher_task = None

    async def _mobile_deliver_moment_to_chat(
        self,
        user_id: str,
        *,
        moment_id: str,
        kind: str,
        caption: str,
        has_media: bool,
        location: Mapping[str, Any] | None,
        weather_hint: str,
        received_at: float,
    ) -> tuple[bool, str]:
        """Deliver a mobile moment into the verified V2 private chat observation/proactive pipeline."""
        getter = getattr(self, 'v2_host_api', None)
        try:
            api = getter() if callable(getter) else None
        except Exception:
            api = None
        if api is None:
            return False, 'host_not_ready'

        custom_deliver = getattr(api, 'deliver_mobile_moment', None)
        if callable(custom_deliver):
            try:
                res = custom_deliver(
                    user_id,
                    moment_id=moment_id,
                    kind=kind,
                    caption=caption,
                    has_media=has_media,
                    location=dict(location) if isinstance(location, Mapping) else None,
                    weather_hint=weather_hint,
                    received_at=received_at,
                )
                if inspect.isawaitable(res):
                    res = await res
                if isinstance(res, Mapping):
                    delivered = bool(res.get('delivered') or res.get('delivered_to_chat') or res.get('ok'))
                    return delivered, _clean_text(res.get('reason'), 80) or ('delivered' if delivered else 'rejected')
                if res is True:
                    return True, 'delivered'
            except Exception as exc:
                logger.debug('[RealityCompanion] deliver_mobile_moment 失败: %s', _clean_text(exc, 160))

        summary_parts: list[str] = []
        if caption:
            summary_parts.append(caption)
        if has_media:
            summary_parts.append('[附带手机照片]')
        if isinstance(location, Mapping):
            loc_label = _clean_text(location.get('label') or location.get('place_name') or location.get('city'), 60)
            if loc_label:
                summary_parts.append(f'地点：{loc_label}')
        if weather_hint:
            summary_parts.append(f'天气：{weather_hint}')
        summary_text = f'[手机此刻动态/{kind}] ' + ' · '.join(summary_parts) if summary_parts else f'[手机此刻动态/{kind}]'

        delivered = False
        reason = 'chat_delivery_unavailable'

        # 1. Record into private chat observations so companion sees it in context immediately.
        record_fn = getattr(api, 'record_reality_touch_output', None)
        if callable(record_fn):
            try:
                rec = record_fn(
                    user_id,
                    summary_text,
                    source='mobile_moment',
                    delivered_at=received_at,
                    operation_key=f'moment:{moment_id}',
                )
                if inspect.isawaitable(rec):
                    rec = await rec
                if isinstance(rec, Mapping) and (rec.get('recorded') is True or rec.get('ok') is True or rec.get('source_id')):
                    delivered = True
                    reason = 'recorded_to_private_chat'
            except Exception as exc:
                logger.debug('[RealityCompanion] moment 写入私聊观测失败: %s', _clean_text(exc, 160))

        # 2. Submit proactive conversation opportunity when V2 application & proactive pipeline exist.
        target_fn = getattr(api, 'mobile_target_context', None)
        if callable(target_fn):
            try:
                resolved = target_fn(user_id)
                if isinstance(resolved, tuple) and len(resolved) == 3:
                    _sess, application, context = resolved
                    proactive = getattr(application, 'proactive', None)
                    sources = getattr(proactive, 'sources', None) if proactive is not None else None
                    contact_fn = getattr(proactive, 'contact', None) if proactive is not None else None
                    if sources is not None and callable(getattr(sources, 'publish', None)) and callable(contact_fn):
                        from companion_v2.execution.models import digest, encode, require
                        from companion_v2.foundation.refs import SourceRef, VersionRef
                        from companion_v2.proactive.models import ContactIntent, EvidenceSnapshot, Opportunity, Thought, ThoughtKind
                        from companion_v2.sources.models import SourceRecord
                        at = datetime.fromtimestamp(received_at, tz=timezone.utc)
                        ref = SourceRef(
                            'mobile.moment',
                            f'mobile-moment:{moment_id}',
                            VersionRef(moment_id, 1),
                            at,
                            at + timedelta(minutes=15),
                        )
                        src_payload = encode({
                            'event': 'mobile_moment_shared',
                            'moment_id': moment_id,
                            'kind': kind,
                            'caption': caption,
                            'has_media': has_media,
                            'weather_hint': weather_hint,
                            'received_at': received_at,
                        })
                        require(sources.publish(SourceRecord(ref, context.audience, digest(src_payload), src_payload), observed_at=at))
                        opp = Opportunity(f'mobile-moment-{moment_id}', context.scope, at, at + timedelta(minutes=15))
                        thought = Thought(
                            f'mobile-moment-thought-{moment_id}',
                            opp,
                            ThoughtKind.CONVERSATION,
                            f'用户从手机发来一条此刻动态：{summary_text}。请用原人格自然回应这份分享。',
                            EvidenceSnapshot(context.scope, at, (ref,)),
                            1.0,
                        )
                        contact_res = await contact_fn(
                            context,
                            opp,
                            (ContactIntent('environment', thought),),
                            selection_seed=opp.opportunity_id,
                        )
                        if getattr(contact_res, 'is_success', False):
                            delivered = True
                            reason = 'delivered_to_private_chat'
            except Exception as exc:
                logger.debug('[RealityCompanion] moment 提交私聊主动回应失败: %s', _clean_text(exc, 160))

        return delivered, reason

    async def mobile_moment(self) -> tuple[dict[str, Any], int]:
        """Accept a mobile moment (``POST /moment``) with stable IDs, idempotency, map pin, and private chat delivery."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        user_id = _clean_text(auth.get('user_id'), 120)
        raw_payload = dict(payload) if isinstance(payload, Mapping) else {}
        kind = _clean_text(raw_payload.get('kind'), 32) or 'moment'
        caption = _clean_text(raw_payload.get('caption') or raw_payload.get('text'), 1000)
        media_base64 = str(raw_payload.get('media_base64') or raw_payload.get('image_base64') or '').strip()
        photo_id = _clean_text(raw_payload.get('photo_id') or raw_payload.get('media_id'), 128)
        if not caption and not media_base64 and not photo_id:
            return self._mobile_json_error_v2('动态正文和图片不能同时为空', 400, code='moment_content_required')
        pin_to_map = bool(raw_payload.get('pin_to_map', True))
        deliver_to_chat_requested = (not pin_to_map) or (raw_payload.get('deliver_to_chat') is not False)
        idempotency_key = _clean_text(raw_payload.get('idempotency_key') or raw_payload.get('client_moment_id'), 128)
        weather_hint = _clean_text(raw_payload.get('weather_hint'), 80)
        location_obj = raw_payload.get('location') if isinstance(raw_payload.get('location'), Mapping) else None

        now = time.time()
        idem_cache_key = (user_id, idempotency_key) if idempotency_key else None
        if idem_cache_key is not None:
            with self._mobile_state_lock:
                for k, entry in list(self._mobile_moment_idempotency.items()):
                    if now - _safe_num(entry.get('received_at')) > MOBILE_MOMENT_IDEMPOTENCY_TTL_SECONDS:
                        self._mobile_moment_idempotency.pop(k, None)
                cached = self._mobile_moment_idempotency.get(idem_cache_key)
                if isinstance(cached, dict):
                    return ({'ok': True, 'data': {**cached, 'deduplicated': True}}, 200)
                if idem_cache_key in self._mobile_moment_inflight:
                    return self._mobile_json_error_v2('相同动态正在处理中，请稍后重试', 409, code='moment_in_flight')
                self._mobile_moment_inflight.add(idem_cache_key)

        try:
            moment_id = f'mom_{secrets.token_hex(12)}'
            received_at = now
            emitted: dict[str, Any] = {'results': [], 'merged': {}}
            if pin_to_map:
                bus = self._mobile_resolve_extension_bus()
                events_hub = getattr(bus, 'events', None) if bus is not None else None
                has_subs = callable(getattr(events_hub, 'has_subscribers', None)) and events_hub.has_subscribers('moment.created')
                if bus is not None and has_subs and callable(getattr(bus, 'emit_event', None)):
                    event_payload: dict[str, Any] = {
                        **raw_payload,
                        'moment_id': moment_id,
                        'received_at': received_at,
                        'created_at': received_at,
                        'user_id': user_id,
                        'kind': kind,
                        'caption': caption,
                        'text': caption,
                        'pin_to_map': True,
                        'idempotency_key': idempotency_key,
                        'payload': raw_payload,
                    }
                    if media_base64:
                        event_payload['media_base64'] = media_base64
                        event_payload['image_base64'] = media_base64
                    emitted_res = bus.emit_event('moment.created', event_payload)
                    if inspect.isawaitable(emitted_res):
                        emitted_res = await emitted_res
                    if isinstance(emitted_res, Mapping):
                        emitted = dict(emitted_res)

            merged = emitted.get('merged') if isinstance(emitted.get('merged'), dict) else {}
            results = emitted.get('results') if isinstance(emitted.get('results'), list) else []
            pinned = bool(pin_to_map and (merged.get('pinned') or merged.get('pinned_to_map')))
            pin_id = str(merged.get('pin_id') or merged.get('map_pin_id') or '') if pinned else ''

            delivered_to_chat = False
            delivery_reason = 'skipped_by_request'
            if deliver_to_chat_requested:
                delivered_to_chat, delivery_reason = await self._mobile_deliver_moment_to_chat(
                    user_id,
                    moment_id=moment_id,
                    kind=kind,
                    caption=caption,
                    has_media=bool(media_base64 or photo_id),
                    location=location_obj,
                    weather_hint=weather_hint,
                    received_at=received_at,
                )

            data: dict[str, Any] = {
                **merged,
                'moment_id': moment_id,
                'received_at': received_at,
                'idempotency_key': idempotency_key,
                'deduplicated': False,
                'delivered_to_chat': delivered_to_chat,
                'delivery_reason': delivery_reason,
                'pinned': pinned,
                'pin_id': pin_id,
                'pinned_to_map': pinned,
                'map_pin_id': pin_id,
                'extension_results': results,
            }
            if idem_cache_key is not None:
                with self._mobile_state_lock:
                    self._mobile_moment_idempotency[idem_cache_key] = dict(data)
                    if len(self._mobile_moment_idempotency) > MOBILE_MOMENT_IDEMPOTENCY_MAX:
                        oldest = sorted(
                            self._mobile_moment_idempotency.items(),
                            key=lambda pair: _safe_num(pair[1].get('received_at')),
                        )[: max(1, len(self._mobile_moment_idempotency) - MOBILE_MOMENT_IDEMPOTENCY_MAX)]
                        for old_k, _ in oldest:
                            self._mobile_moment_idempotency.pop(old_k, None)
            if pinned:
                self._mobile_broadcast_event(user_id, 'photo_pinned', {
                    'moment_id': moment_id,
                    'pin_id': pin_id,
                    'caption': caption[:120],
                    'received_at': received_at,
                })
            if delivered_to_chat:
                self._mobile_notify_presence_changed(user_id, reason='moment_delivered')
            return ({'ok': True, 'data': data}, 200)
        finally:
            if idem_cache_key is not None:
                with self._mobile_state_lock:
                    self._mobile_moment_inflight.discard(idem_cache_key)

    async def _mobile_events_ws_handler(self, aio_request: Any) -> Any:
        if web is None or aiohttp is None:
            return self._mobile_aiohttp_response(
                self._mobile_json_error_v2('aiohttp 不可用', 503, code='aiohttp_unavailable')
            )
        auth = self._mobile_authorize_aiohttp_request(aio_request, allow_query_token=True)
        if not auth:
            return self._mobile_aiohttp_response(
                self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
            )
        user_id = _clean_text(auth.get('user_id'), 120)
        device_id = _clean_device_id(auth.get('device_id'))
        ws = web.WebSocketResponse(heartbeat=25.0, autoping=True, max_msg_size=65536)
        await ws.prepare(aio_request)

        evicted_ws = None
        with self._mobile_state_lock:
            group = self._mobile_event_ws_clients.setdefault(user_id, set())
            if len(group) >= MOBILE_EVENTS_WS_MAX_PER_USER:
                evicted_ws = next(iter(group))
                group.discard(evicted_ws)
                self._mobile_event_ws_meta.pop(id(evicted_ws), None)
            group.add(ws)
            self._mobile_event_ws_meta[id(ws)] = {
                'user_id': user_id,
                'device_id': device_id,
                'connected_at': time.time(),
            }
        if evicted_ws is not None and not getattr(evicted_ws, 'closed', True):
            try:
                await evicted_ws.close(code=4000, message=b'too_many_connections')
            except Exception:
                pass
        self._mobile_ensure_ws_state_watcher()

        try:
            await ws.send_json({
                'type': 'hello',
                'api_version': MOBILE_API_VERSION_V2,
                'server_time': time.time(),
            })
            # Push real presence immediately upon WS connect and seed throttle window.
            initial_presence = await self._mobile_build_presence(user_id)
            with self._mobile_state_lock:
                self._mobile_ws_last_sent[(user_id, 'presence_update')] = time.monotonic()
            self._mobile_ws_last_revisions[user_id] = self._mobile_presence_fingerprint(user_id)
            await ws.send_json({'type': 'presence_update', 'data': initial_presence, 'ts': time.time()})
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    raw = msg.data.strip()
                    if raw.lower() == 'ping':
                        await ws.send_json({'type': 'pong', 'server_time': time.time()})
                        continue
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(parsed, dict):
                        mtype = str(parsed.get('type') or '').strip().lower()
                        if mtype == 'ping':
                            await ws.send_json({'type': 'pong', 'server_time': time.time()})
                        elif mtype == 'request_presence':
                            presence = await self._mobile_build_presence(user_id)
                            with self._mobile_state_lock:
                                self._mobile_ws_last_sent[(user_id, 'presence_update')] = time.monotonic()
                            await ws.send_json({'type': 'presence_update', 'data': presence, 'ts': time.time()})
                elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                    break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug('[RealityCompanion] /events/ws 连接结束: %s', type(exc).__name__)
        finally:
            with self._mobile_state_lock:
                group = self._mobile_event_ws_clients.get(user_id)
                if group is not None:
                    group.discard(ws)
                    if not group:
                        self._mobile_event_ws_clients.pop(user_id, None)
                        self._mobile_ws_last_revisions.pop(user_id, None)
                self._mobile_event_ws_meta.pop(id(ws), None)
            try:
                if not ws.closed:
                    await ws.close()
            except Exception:
                pass
        return ws
