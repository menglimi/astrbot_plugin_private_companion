"""Mobile Gateway v2 authentication, one-time QR pairing, 30-day sliding refresh,
device management, Tailscale/LAN endpoint discovery, presence, and live events WS.

Designed as a cleanly decoupled mixin composed by :class:`MobileGatewayMixin`,
keeping full backward compatibility with v1.0 mobile clients, zero external
map-plugin coupling, and zero natural-language semantic lexicons.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
import hmac
import inspect
import ipaddress
import json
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

_IPV4_TAILSCALE_CGNAT = ipaddress.IPv4Network('100.64.0.0/10')
_IPV4_BENCHMARK_TUN = ipaddress.IPv4Network('198.18.0.0/15')  # RFC 2544 / TUN fake-IP
_IPV4_LAN_192 = ipaddress.IPv4Network('192.168.0.0/16')
_IPV4_LAN_10 = ipaddress.IPv4Network('10.0.0.0/8')
_IPV4_LAN_172_ALL = ipaddress.IPv4Network('172.16.0.0/12')
_IPV4_LAN_172_PRIMARY = ipaddress.IPv4Network('172.16.0.0/16')
_MOBILE_QR_MAX_URI_BYTES = 380  # Safe margin below local ISO/IEC 18004 v15-M 412-byte limit


def _render_qr_png_data_uri(payload: str) -> str:
    """Optional server-side PNG QR fallback when qrcode + Pillow are available."""
    text = str(payload or "").strip()
    if not text:
        return ""
    try:
        import base64
        import io
        import qrcode  # type: ignore[import-not-found]
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=3,
        )
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#1d2620", back_color="#ffffff")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"
    except Exception:
        return ""
_ASTRBOT_DASHBOARD_DEFAULT_PORT = 6185


async def _call_extension_status(status_fn, auth_ctx: dict[str, Any], *, timeout: float):
    """Apply a single timeout to sync, async and awaitable-returning status hooks."""
    try:
        params = inspect.signature(status_fn).parameters.values()
        takes_arg = any(p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.VAR_POSITIONAL) for p in params)
    except (TypeError, ValueError):
        takes_arg = True
    args = (auth_ctx,) if takes_arg else ()

    async def invoke():
        if inspect.iscoroutinefunction(status_fn):
            return await status_fn(*args)
        result = await asyncio.to_thread(status_fn, *args)
        return await result if inspect.isawaitable(result) else result

    return await asyncio.wait_for(invoke(), timeout=timeout)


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


SUPPORTED_CLIENT_PLATFORMS = ('android', 'ios', 'desktop', 'web')
_PLATFORM_DEFAULT_NAMES = {
    'android': '陪伴终端 Android',
    'ios': '陪伴终端 iOS',
    'desktop': '陪伴桌面端',
    'web': '陪伴网页端',
}


def _clean_client_platform(value: Any, *, default: str = 'android') -> str:
    """Normalize client platform identifier (android/ios/desktop/web)."""
    raw = _clean_text(value, 32).lower()
    if raw in {'android', 'android_native', 'android-v1'}:
        return 'android'
    if raw in {'ios', 'ios_native', 'ios-v1', 'iphone', 'ipad', 'ipados'}:
        return 'ios'
    if raw in {'desktop', 'macos', 'windows', 'linux'}:
        return 'desktop'
    if raw in {'web', 'browser', 'pwa'}:
        return 'web'
    return default


def _default_device_name_for_platform(platform: str) -> str:
    return _PLATFORM_DEFAULT_NAMES.get(platform, '陪伴终端')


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


MAX_REVOKED_REFRESH_HASHES = 4096
REVOKED_REFRESH_HASH_TTL_SECONDS = 30 * 86400


class _BoundedRevokedHashSet:
    """Drop-in bounded LRU+TTL set replacement for ``_mobile_revoked_refresh_hashes``."""

    def __init__(
        self,
        *,
        maxlen: int = MAX_REVOKED_REFRESH_HASHES,
        ttl_seconds: float = REVOKED_REFRESH_HASH_TTL_SECONDS,
    ) -> None:
        self._maxlen = max(16, int(maxlen))
        self._ttl_seconds = max(60.0, float(ttl_seconds))
        self._items: OrderedDict[str, float] = OrderedDict()

    def _prune(self, now: float) -> None:
        cutoff = now - self._ttl_seconds
        while self._items:
            oldest_key, ts = next(iter(self._items.items()))
            if ts >= cutoff:
                break
            self._items.pop(oldest_key, None)
        while len(self._items) > self._maxlen:
            self._items.popitem(last=False)

    def add(self, value: str) -> None:
        key = str(value or "")
        if not key:
            return
        now = time.time()
        self._items[key] = now
        self._items.move_to_end(key)
        self._prune(now)

    def discard(self, value: str) -> None:
        self._items.pop(str(value or ""), None)

    def clear(self) -> None:
        self._items.clear()

    def __contains__(self, value: object) -> bool:
        if not isinstance(value, str):
            return False
        ts = self._items.get(value)
        if ts is None:
            return False
        if time.time() - ts > self._ttl_seconds:
            self._items.pop(value, None)
            return False
        return True

    def __len__(self) -> int:
        self._prune(time.time())
        return len(self._items)

    def __iter__(self):
        self._prune(time.time())
        return iter(list(self._items.keys()))


class MobileGatewayAuthV2Mixin:
    """Gateway v2 auth, QR pairing, 30-day sliding refresh, device management,
    presence, and events WebSocket mixed into :class:`MobileGatewayMixin`."""

    def _mobile_v2_init(self) -> None:
        self._mobile_refresh_tokens: dict[str, dict[str, Any]] = {}
        self._mobile_revoked_refresh_hashes: _BoundedRevokedHashSet = _BoundedRevokedHashSet()
        self._mobile_background_tasks: set[asyncio.Task] = set()
        self._mobile_rotated_refresh_devices: dict[str, str] = {}
        self._mobile_pending_locations: dict[str, dict[str, Any]] = {}
        self._mobile_qr_codes: dict[str, dict[str, Any]] = {}
        self._mobile_event_ws_clients: dict[str, set[Any]] = {}
        self._mobile_event_ws_meta: dict[int, dict[str, Any]] = {}
        self._mobile_state_disk_protected: bool = False
        self._mobile_state_last_load_error: str = ''

    async def _mobile_v2_stop_cleanup(self) -> None:
        sockets: list[Any] = []
        with self._mobile_state_lock:
            for client_set in self._mobile_event_ws_clients.values():
                sockets.extend(list(client_set))
            self._mobile_event_ws_clients.clear()
            self._mobile_event_ws_meta.clear()
            self._mobile_refresh_tokens.clear()
            self._mobile_revoked_refresh_hashes.clear()
            self._mobile_rotated_refresh_devices.clear()
            self._mobile_pending_locations.clear()
            self._mobile_qr_codes.clear()
        for task in tuple(getattr(self, '_mobile_background_tasks', ()) or ()):
            if not task.done():
                task.cancel()
        if sockets:
            await asyncio.gather(*(asyncio.wait_for(ws.close(code=1001), timeout=2)
                                   for ws in sockets if not getattr(ws, 'closed', True)), return_exceptions=True)

    def _mobile_track_background_task(self, coro: Any, *, label: str) -> asyncio.Task | None:
        """Schedule a fire-and-forget coroutine with strong retention & exception reaping."""
        creator = getattr(self, '_create_lifecycle_background_task', None)
        if callable(creator):
            try:
                return creator(coro, label=label)
            except RuntimeError:
                close = getattr(coro, 'close', None)
                if callable(close):
                    close()
                return None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            close = getattr(coro, 'close', None)
            if callable(close):
                close()
            return None
        tasks = getattr(self, '_mobile_background_tasks', None)
        if tasks is None:
            tasks = set()
            self._mobile_background_tasks = tasks
        task = loop.create_task(coro, name=f'companion-v2:{label}')
        tasks.add(task)

        def _reap(done: asyncio.Task) -> None:
            tasks.discard(done)
            if done.cancelled():
                return
            exc = done.exception()
            if exc is not None:
                logger.debug('[RealityCompanion] 移动端后台任务失败 label=%s error_type=%s', label, type(exc).__name__)

        task.add_done_callback(_reap)
        return task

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
                    grace_fn = getattr(self, '_mobile_location_grace_ttl', None)
                    grace_ttl = grace_fn() if callable(grace_fn) else self._mobile_location_ttl()
                    if received_at and now - received_at <= grace_ttl:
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
        platform: str = '',
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = float(time.time() if now is None else now)
        resolved_device_id = _clean_device_id(device_id) or f'dev_{secrets.token_hex(8)}'
        resolved_platform = _clean_client_platform(platform, default='android')
        resolved_name = _clean_text(device_name, 100) or _default_device_name_for_platform(resolved_platform)
        session_token = secrets.token_urlsafe(32)
        refresh_token = secrets.token_urlsafe(48)
        session_expires_at = ts + self._mobile_session_ttl()
        refresh_expires_at = ts + MOBILE_REFRESH_TOKEN_TTL_SECONDS
        rt_hash = self._mobile_token_key(refresh_token)
        session = {
            'user_id': user_id,
            'device_id': resolved_device_id,
            'device_name': resolved_name,
            'platform': resolved_platform,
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
            'platform': resolved_platform,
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
            'platform': resolved_platform,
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

    async def mobile_auth_refresh(self) -> tuple[dict[str, Any], int]:
        """Rotate a 30-day sliding refresh token into a fresh session + refresh pair."""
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
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        candidate_hash = self._mobile_token_key(raw_refresh)

        matched_hash = ''
        matched_entry: dict[str, Any] | None = None
        expired_hit = False
        revoked_hit = False
        reused_hit = False
        with self._mobile_state_lock:
            reused_device = self._mobile_rotated_refresh_devices.get(candidate_hash, '')
            if reused_device:
                reused_hit = True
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
        req_platform = payload.get('platform') or payload.get('client_platform') or matched_entry.get('platform')
        resolved_platform = _clean_client_platform(req_platform, default='android')
        device_name = (
            req_device_name
            or _clean_text(matched_entry.get('device_name'), 100)
            or _default_device_name_for_platform(resolved_platform)
        )
        with self._mobile_state_lock:
            self._mobile_refresh_tokens.pop(matched_hash, None)
            self._mobile_rotated_refresh_devices[matched_hash] = device_id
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
            platform=resolved_platform,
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
                'platform': creds['platform'],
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
        current_pairing_hash = self._mobile_pairing_scope_hash()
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
                    sess_platform = _clean_client_platform(session.get('platform'), default='android')
                    by_device[dev_id] = {
                        'device_id': dev_id,
                        'device_name': _clean_text(session.get('device_name'), 100) or _default_device_name_for_platform(sess_platform),
                        'platform': sess_platform,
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
                    rt_platform = _clean_client_platform(rt.get('platform'), default='android')
                    by_device[dev_id] = {
                        'device_id': dev_id,
                        'device_name': _clean_text(rt.get('device_name'), 100) or _default_device_name_for_platform(rt_platform),
                        'platform': rt_platform,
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

    def _mobile_collect_revoke_device(self, user_id: str, device_id: str) -> tuple[dict[str, Any], list[Any]]:
        target_uid = _clean_text(user_id, 120)
        target_dev = _clean_device_id(device_id)
        if not target_dev:
            return ({'found': False, 'persisted': True, 'sessions_revoked': 0, 'refresh_tokens_revoked': 0}, [])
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
            for uid in affected_users:
                self._mobile_snapshot_owner.session_changed(uid)
                for ws in list(self._mobile_event_ws_clients.get(uid, ())):
                    meta = self._mobile_event_ws_meta.get(id(ws), {})
                    if meta.get('device_id') == target_dev:
                        sockets_to_close.append(ws)
        return ({
            'found': bool(sessions_revoked or refresh_revoked),
            'persisted': True,
            'device_id': target_dev,
            'sessions_revoked': sessions_revoked,
            'refresh_tokens_revoked': refresh_revoked,
        }, sockets_to_close)

    def _mobile_close_revoked_sockets(self, sockets_to_close: list[Any], *, reason: bytes) -> None:
        for ws in sockets_to_close:
            try:
                if not getattr(ws, 'closed', True):
                    self._mobile_track_background_task(
                        ws.close(code=4001, message=reason),
                        label='mobile_ws_revoke_close',
                    )
            except Exception:
                pass

    def _mobile_revoke_device_for_user(self, user_id: str, device_id: str) -> dict[str, Any]:
        result, sockets_to_close = self._mobile_collect_revoke_device(user_id, device_id)
        if result['found']:
            result['persisted'] = self._mobile_save_persisted_state(explicit_empty=True) is not False
            self._mobile_close_revoked_sockets(sockets_to_close, reason=b'device_revoked')
        return result

    async def _mobile_revoke_device_for_user_async(self, user_id: str, device_id: str) -> dict[str, Any]:
        result, sockets_to_close = self._mobile_collect_revoke_device(user_id, device_id)
        if result['found']:
            result['persisted'] = (
                await asyncio.to_thread(self._mobile_save_persisted_state, explicit_empty=True)
            ) is not False
            self._mobile_close_revoked_sockets(sockets_to_close, reason=b'device_revoked')
        return result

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
            self._mobile_qr_codes.clear()
            self._mobile_state_disk_protected = False
            for uid in affected_users:
                self._mobile_snapshot_owner.session_changed(uid)
                sockets_to_close.extend(list(self._mobile_event_ws_clients.get(uid, ())))
        self._mobile_save_persisted_state(explicit_empty=True)
        self._mobile_close_revoked_sockets(sockets_to_close, reason=b'pairing_token_rotated')

    async def mobile_auth_revoke(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        device_id = _clean_device_id(payload.get('device_id'))
        if not device_id:
            return self._mobile_json_error_v2('请提供有效的 device_id', 400, code='device_id_required')
        user_id = _clean_text(auth.get('user_id'), 120)
        return await self._mobile_revoke_result_async(user_id, device_id)

    def _mobile_format_revoke_response(self, res: dict[str, Any]) -> tuple[dict[str, Any], int]:
        if not res['persisted']:
            return self._mobile_json_error_v2('无法确认设备撤销状态', 503, code='mobile_state_unavailable')
        if not res['found']:
            return self._mobile_json_error_v2('未找到该已配对设备', 404, code='device_not_found')
        return ({'ok': True, 'data': {'revoked': True, **res}}, 200)

    def _mobile_revoke_result(self, user_id, device_id):
        res = self._mobile_revoke_device_for_user(user_id, device_id)
        return self._mobile_format_revoke_response(res)

    async def _mobile_revoke_result_async(self, user_id, device_id):
        res = await self._mobile_revoke_device_for_user_async(user_id, device_id)
        return self._mobile_format_revoke_response(res)

    async def mobile_auth_delete_device(self, device_id: str = '') -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        clean_id = _clean_device_id(device_id)
        if not clean_id:
            return self._mobile_json_error_v2('请提供有效的 device_id', 400, code='device_id_required')
        user_id = _clean_text(auth.get('user_id'), 120)
        return await self._mobile_revoke_result_async(user_id, clean_id)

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
            'qr_data_uri': _render_qr_png_data_uri(uri),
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
            issued = await asyncio.to_thread(
                self._mobile_issue_qr_code,
                base_url=_clean_text(payload.get('base_url') or payload.get('url'), 300),
                ttl_seconds=ttl,
                user_id=_clean_text(payload.get('user_id'), 120),
            )
        except ValueError as exc:
            return self._mobile_json_error_v2(str(exc), 400, code='qr_issue_failed')
        return ({'ok': True, 'data': issued}, 200)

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
        return ({'ok': True, 'data': self._mobile_qr_status(qr_id=qr_id, code=code)}, 200)

    def _mobile_qr_status(self, *, qr_id: str, code: str = '') -> dict[str, Any]:
        """Return status for a QR issued by this gateway after caller authorization."""
        now = time.time()
        current_pairing_hash = self._mobile_pairing_scope_hash()
        found: dict[str, Any] | None = None
        with self._mobile_state_lock:
            if code:
                candidate_hash = self._mobile_token_key(code)
                for stored_hash, entry in self._mobile_qr_codes.items():
                    if hmac.compare_digest(stored_hash, candidate_hash):
                        found = dict(entry)
                        break
            elif qr_id:
                for entry in self._mobile_qr_codes.values():
                    if entry.get('qr_id') == qr_id:
                        found = dict(entry)
                        break
        if found is None:
            return {'state': 'not_found'}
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
        }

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

        req_platform = _clean_client_platform(
            payload.get('platform') or payload.get('client_platform'),
            default='android',
        )
        creds = self._mobile_issue_device_credentials(
            configured_user,
            device_name=_clean_text(payload.get('device_name'), 100) or _default_device_name_for_platform(req_platform),
            device_id=_clean_device_id(payload.get('device_id')),
            platform=req_platform,
            now=now,
        )
        with self._mobile_state_lock:
            if matched_hash in self._mobile_qr_codes:
                self._mobile_qr_codes[matched_hash]['claimed_device_id'] = creds['device_id']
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
        result['data']['platform'] = creds['platform']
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

    _PRESENCE_MOOD_EMOJI = {
        'happy': '😊',
        'warm': '☀️',
        'calm': '🌿',
        'calm_warm': '🌿',
        'sad': '🌧️',
        'anxious': '🫧',
        'annoyed': '💢',
        'sleepy': '🌙',
        'sleeping': '🌙',
    }
    _PRESENCE_ROOM_LABELS = {
        'bedroom': '卧室',
        'study': '书房',
        'living': '客厅',
        'kitchen': '厨房',
        'balcony': '阳台',
        'studio': '工作室',
        'cafe': '咖啡馆',
        'outdoor': '户外',
        'transit': '路上',
    }

    @staticmethod
    def _presence_finite_float(value: Any) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        num = float(value)
        return num if num == num and num not in (float('inf'), float('-inf')) else None

    @classmethod
    def _presence_normalize_coords(cls, raw: Any) -> dict[str, float] | None:
        if not isinstance(raw, dict):
            return None
        lat = cls._presence_finite_float(raw.get('latitude') if raw.get('latitude') is not None else raw.get('lat'))
        lon = cls._presence_finite_float(raw.get('longitude') if raw.get('longitude') is not None else raw.get('lng'))
        if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None
        return {'latitude': round(lat, 6), 'longitude': round(lon, 6)}

    @classmethod
    def _presence_room_label(cls, location: Any, room_category: Any) -> str:
        loc_text = _clean_text(location, 64)
        if loc_text:
            return loc_text
        cat = _clean_text(room_category, 32).lower()
        return cls._PRESENCE_ROOM_LABELS.get(cat, '')

    @staticmethod
    def _presence_local_hhmm(raw_iso: Any, tz: Any) -> str:
        if not isinstance(raw_iso, str) or not raw_iso.strip():
            return ''
        try:
            dt = datetime.fromisoformat(raw_iso.strip().replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(tz).strftime('%H:%M')
        except Exception:
            return ''

    @classmethod
    def _presence_build_schedule_fields(
        cls,
        active_item: dict[str, Any] | None,
        today_items: list[dict[str, Any]],
        tz: Any,
    ) -> tuple[dict[str, Any] | None, str, str, int | None, int | None]:
        items = [item for item in today_items if isinstance(item, dict)]
        total_count = len(items) if items else None
        completed_count = (
            sum(1 for item in items if _clean_text(item.get('status'), 24).lower() == 'completed')
            if items
            else None
        )
        selected = active_item if isinstance(active_item, dict) else None
        if selected is None and items:
            selected = next(
                (item for item in items if _clean_text(item.get('status'), 24).lower() == 'upcoming'),
                None,
            )
        if not isinstance(selected, dict):
            return None, '', '', completed_count, total_count

        title = _clean_text(selected.get('title'), 80)
        if not title:
            return None, '', '', completed_count, total_count
        start_hhmm = _clean_text(selected.get('start_time'), 16) or cls._presence_local_hhmm(
            selected.get('start_at') or selected.get('start'), tz,
        )
        end_hhmm = _clean_text(selected.get('end_time'), 16) or cls._presence_local_hhmm(
            selected.get('end_at') or selected.get('end'), tz,
        )
        time_range = _clean_text(selected.get('time_range'), 40)
        if not time_range:
            if start_hhmm and end_hhmm:
                time_range = f'{start_hhmm}–{end_hhmm}'
            elif start_hhmm:
                time_range = start_hhmm
        raw_status = _clean_text(selected.get('status'), 24).lower()
        status = 'upcoming' if raw_status in ('upcoming', 'pending', 'scheduled') else 'ongoing'
        schedule_room = cls._presence_room_label(selected.get('location') or selected.get('room'), selected.get('room_category'))
        current_schedule = {
            'title': title,
            'time_range': time_range,
            'start_time': start_hhmm,
            'end_time': end_hhmm,
            'room': schedule_room,
            'status': status,
            'completed_count': completed_count,
            'total_count': total_count,
        }
        return current_schedule, title, time_range, completed_count, total_count

    @classmethod
    def _presence_merge_weather(cls, weather_out: dict[str, Any], raw_weather: Any) -> str:
        if not isinstance(raw_weather, dict):
            return ''
        loc_name = _clean_text(
            raw_weather.get('location_name') or raw_weather.get('city') or raw_weather.get('role_location'),
            48,
        )
        wmo_code = raw_weather.get('weather_code')
        adverse_level = raw_weather.get('adverse_level')
        canonical_code = _clean_text(raw_weather.get('code') or raw_weather.get('condition_group'), 32).lower()
        try:
            from companion_v2.foundation.weather_codes import (
                normalize_wmo_weather_code,
                wmo_adverse_level,
                wmo_condition_group,
            )
            wmo_code = normalize_wmo_weather_code(wmo_code)
            if wmo_code is not None:
                if not canonical_code:
                    canonical_code = wmo_condition_group(wmo_code)
                if adverse_level is None:
                    adverse_level = wmo_adverse_level(wmo_code)
        except Exception:
            if not (isinstance(wmo_code, int) and not isinstance(wmo_code, bool)):
                wmo_code = None

        raw_label = _clean_text(raw_weather.get('label') or raw_weather.get('condition'), 40)
        raw_cond = _clean_text(raw_weather.get('condition'), 32).lower()
        resolved_cond = canonical_code or (raw_cond if raw_cond.isascii() and raw_cond else '')
        resolved_icon = _clean_text(raw_weather.get('icon'), 32).lower() or resolved_cond
        temp_c = cls._presence_finite_float(raw_weather.get('temperature_c'))

        if resolved_cond and weather_out.get('condition') in ('', 'unknown'):
            weather_out['condition'] = resolved_cond
        if resolved_icon and weather_out.get('icon') in ('', 'unknown'):
            weather_out['icon'] = resolved_icon
        if raw_label and not weather_out.get('label'):
            weather_out['label'] = raw_label
        if temp_c is not None and weather_out.get('temperature_c') is None:
            weather_out['temperature_c'] = round(temp_c, 1)
        if wmo_code is not None and weather_out.get('weather_code') is None:
            weather_out['weather_code'] = wmo_code
        if (
            isinstance(adverse_level, int)
            and not isinstance(adverse_level, bool)
            and weather_out.get('adverse_level') is None
        ):
            weather_out['adverse_level'] = adverse_level
        return loc_name

    async def _presence_collect_external_signals(self, user_id: str, now: float) -> dict[str, Any]:
        signals: dict[str, Any] = {'map_available': False}
        bus_getter = getattr(self, '_mobile_extension_bus', None)
        bus = bus_getter() if callable(bus_getter) else None
        if bus is None:
            return signals

        def _absorb(payload: Any) -> None:
            if not isinstance(payload, dict):
                return
            for dest, keys, limit in (
                ('local_city', ('local_city', 'city', 'location_name'), 48),
                ('room', ('room', 'room_name'), 64),
                ('place_name', ('place_name', 'place'), 80),
                ('activity', ('activity', 'current_activity'), 80),
                ('short_quote', ('short_quote', 'narrative', 'quote'), 140),
                ('world_mode', ('world_mode',), 32),
                ('world_name', ('world_name',), 64),
            ):
                if signals.get(dest):
                    continue
                for key in keys:
                    val = _clean_text(payload.get(key), limit)
                    if val:
                        signals[dest] = val
                        break
            if signals.get('companion_coords') is None:
                coords = self._presence_normalize_coords(
                    payload.get('companion_coords') or payload.get('coords') or payload.get('location_coords'),
                )
                if coords is not None:
                    signals['companion_coords'] = coords
            if signals.get('distance_km') is None:
                dist = self._presence_finite_float(payload.get('distance_km'))
                if dist is not None and dist >= 0.0:
                    signals['distance_km'] = round(dist, 1)
            if signals.get('weather') is None and isinstance(payload.get('weather'), dict):
                signals['weather'] = dict(payload['weather'])

        try:
            list_states = getattr(bus, 'list_external_states', None)
            if callable(list_states):
                states = list_states(user_id=user_id, scope='private', now=now)
                for entry in states if isinstance(states, list) else ():
                    if not isinstance(entry, dict):
                        continue
                    ns = _clean_text(entry.get('namespace'), 64).lower()
                    if ns == 'map' or 'map' in ns:
                        signals['map_available'] = True
                    _absorb(entry.get('facts'))
                    _absorb(entry.get('payload'))
                    if not signals.get('room'):
                        cat_room = self._presence_room_label('', entry.get('room_category'))
                        if cat_room:
                            signals['room'] = cat_room
                    if not signals.get('short_quote'):
                        summary = _clean_text(entry.get('summary'), 140)
                        if summary:
                            signals['short_quote'] = summary
        except Exception:
            pass

        try:
            gw_exts = getattr(bus, 'gateway_extensions', None)
            map_entry = None
            if gw_exts is not None:
                active_list_fn = getattr(gw_exts, 'active_extensions', None)
                if callable(active_list_fn):
                    map_entry = next(
                        (
                            entry for entry in active_list_fn()
                            if _clean_text(getattr(entry, 'namespace', ''), 64).lower() == 'map'
                        ),
                        None,
                    )
                elif callable(getattr(gw_exts, 'get', None)):
                    map_entry = gw_exts.get('map')
            if map_entry is not None:
                is_active = True
                active_fn = getattr(map_entry, 'is_active', None)
                if callable(active_fn):
                    try:
                        is_active = bool(active_fn())
                    except Exception:
                        is_active = False
                if is_active:
                    status_fn = getattr(map_entry, 'status_fn', None)
                    if callable(status_fn):
                        try:
                            auth_ctx = {'user_id': user_id, 'namespace': 'map'}
                            raw = await _call_extension_status(status_fn, auth_ctx, timeout=1.5)
                            if isinstance(raw, dict):
                                if raw.get('available') is not False:
                                    signals['map_available'] = True
                                    _absorb(raw.get('presence') if isinstance(raw.get('presence'), dict) else raw)
                            elif raw:
                                signals['map_available'] = True
                        except Exception:
                            pass
                    else:
                        signals['map_available'] = True
        except Exception:
            pass

        return signals

    async def _mobile_build_presence(
        self,
        user_id: str,
        *,
        auth: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        avatar_resolver = getattr(self, '_mobile_resolve_avatar', None)
        if callable(avatar_resolver):
            ext_signals, avatar = await asyncio.gather(
                self._presence_collect_external_signals(user_id, now),
                avatar_resolver(user_id, auth=auth),
            )
        else:
            ext_signals = await self._presence_collect_external_signals(user_id, now)
            avatar = None
        return await asyncio.to_thread(
            self._presence_snapshot,
            user_id,
            now,
            ext_signals,
            avatar=avatar,
        )

    def _presence_snapshot(
        self,
        user_id: str,
        now: float,
        ext_signals: dict[str, Any],
        *,
        avatar: Any = None,
    ) -> dict[str, Any]:
        persona = self._mobile_persona_read(user_id)
        role_name = _clean_text(persona.get('bot_name'), 24) if isinstance(persona, dict) else ''
        mood = 'calm_warm'
        mood_label = '平静陪伴中'
        mood_emoji = '🌿'
        tz_name = _clean_text(getattr(self, 'environment_perception_timezone', ''), 80) or 'Asia/Shanghai'
        weather_out: dict[str, Any] = {
            'condition': 'unknown',
            'label': '',
            'icon': 'unknown',
            'temperature_c': None,
            'is_night': False,
            'weather_code': None,
            'adverse_level': None,
        }
        local_city = ''
        room_name = ''
        activity = ''
        short_quote = ''
        companion_coords: dict[str, float] | None = None
        distance_km: float | None = None
        map_available = False
        world_mode = ''
        world_name = ''
        place_name = ''
        cottage_theme = ''
        active_cal: dict[str, Any] | None = None
        today_cals: list[dict[str, Any]] = []
        source = 'defaults'

        api = self.v2_host_api()
        controller = getattr(self, 'controller', None)
        if controller is None and api is not None:
            controller = getattr(api, 'controller', None)
        if controller is not None:
            try:
                from ...extension_access import read_cottage_ui_theme
                cottage_theme = _clean_text(read_cottage_ui_theme(controller), 32).lower()
            except Exception:
                cottage_theme = ''

        observed_at = datetime.fromtimestamp(now, tz=timezone.utc)
        resolved = None
        try:
            resolved = (
                api.mobile_target_context(user_id)
                if api is not None and callable(getattr(api, 'mobile_target_context', None))
                else None
            )
        except Exception:
            resolved = None

        if isinstance(resolved, tuple) and len(resolved) == 3:
            _sess, application, context = resolved
            source = 'v2_state'
            runtime = getattr(application, 'runtime', None) or (
                getattr(controller, 'runtime', None) if controller is not None else None
            )
            tasks_now = getattr(getattr(application, 'tasks', None), 'now', None)
            if callable(tasks_now):
                try:
                    candidate_now = tasks_now()
                    if isinstance(candidate_now, datetime):
                        observed_at = (
                            candidate_now.astimezone(timezone.utc)
                            if candidate_now.tzinfo is not None
                            else candidate_now.replace(tzinfo=timezone.utc)
                        )
                except Exception:
                    pass

            try:
                from companion_v2.role_work.state.continuity import (
                    continuity_snapshot,
                    read_private_activity_label,
                    read_recent_self_utterances,
                )
                from companion_v2.role_work.state.snapshot_projection import (
                    read_body_clock_projection,
                    read_local_weather_projection,
                    read_role_state_projection,
                    read_timezone_policy_projection,
                    read_today_calendar_projection,
                )
            except Exception:
                continuity_snapshot = None
                read_private_activity_label = None
                read_recent_self_utterances = None
                read_body_clock_projection = None
                read_local_weather_projection = None
                read_role_state_projection = None
                read_timezone_policy_projection = None
                read_today_calendar_projection = None

            # 1. Timezone policy
            if callable(read_timezone_policy_projection):
                try:
                    tz_policy = read_timezone_policy_projection(application, runtime, context)
                    if isinstance(tz_policy, dict):
                        eff_tz = _clean_text(
                            tz_policy.get('effective_role_timezone') or tz_policy.get('effective_timezone'),
                            80,
                        )
                        if eff_tz:
                            tz_name = eff_tz
                except Exception:
                    pass

            # 2. Role state & mood projection
            projected_state: dict[str, Any] | None = None
            projected_mood: dict[str, Any] | None = None
            if callable(read_role_state_projection):
                try:
                    projected_state, projected_mood = read_role_state_projection(
                        application, runtime, context, now=observed_at,
                    )
                except Exception:
                    projected_state, projected_mood = None, None

            if isinstance(projected_mood, dict):
                proj_mood_key = _clean_text(projected_mood.get('mood'), 32).lower()
                proj_mood_label = _clean_text(projected_mood.get('mood_label'), 40)
                if proj_mood_key:
                    mood = proj_mood_key
                    mood_emoji = self._PRESENCE_MOOD_EMOJI.get(mood, mood_emoji)
                if proj_mood_label:
                    mood_label = proj_mood_label
                mood_summary = _clean_text(projected_mood.get('mood_summary'), 140)
                if mood_summary and not short_quote:
                    short_quote = mood_summary

            role_state = getattr(application, 'role_state', None)
            if role_state is not None and callable(getattr(role_state, 'current_mood', None)):
                try:
                    mood_info = role_state.current_mood(context)
                    if isinstance(mood_info, dict):
                        mood = _clean_text(mood_info.get('mood') or mood, 32) or mood
                        mood_label = _clean_text(mood_info.get('label') or mood_label, 40) or mood_label
                        mood_emoji = _clean_text(
                            mood_info.get('emoji') or self._PRESENCE_MOOD_EMOJI.get(mood, mood_emoji),
                            8,
                        ) or mood_emoji
                except Exception:
                    pass

            if isinstance(projected_state, dict):
                room_name = self._presence_room_label(
                    projected_state.get('location'),
                    projected_state.get('room_category'),
                )
                if not activity:
                    activity = _clean_text(projected_state.get('busy'), 80)
                if not short_quote:
                    short_quote = _clean_text(projected_state.get('mood_summary'), 140)

            # 3. Continuity (life_lease) & body clock
            if runtime is not None and callable(continuity_snapshot):
                try:
                    cont = continuity_snapshot(runtime, context, now=observed_at)
                    lease = cont.get('life_lease') if isinstance(cont, dict) else None
                    if isinstance(lease, dict):
                        lease_act = _clean_text(lease.get('activity'), 80)
                        if not lease_act and callable(read_private_activity_label):
                            lease_act = _clean_text(read_private_activity_label(runtime, context, lease), 80)
                        if lease_act:
                            activity = lease_act
                except Exception:
                    pass

            if callable(read_body_clock_projection):
                try:
                    body_clock = read_body_clock_projection(application, runtime, context, now=observed_at)
                    if isinstance(body_clock, dict) and body_clock.get('is_sleeping') is True:
                        if not activity:
                            activity = '正在休息'
                        if mood == 'calm_warm':
                            mood = 'sleepy'
                            mood_label = '休息中'
                            mood_emoji = '🌙'
                except Exception:
                    pass

            # 4. Today's calendar / schedule
            if callable(read_today_calendar_projection):
                try:
                    active_cal, today_cals = read_today_calendar_projection(
                        application, runtime, context, now=observed_at,
                    )
                except Exception:
                    active_cal, today_cals = None, []

            if isinstance(active_cal, dict):
                if not activity:
                    activity = _clean_text(active_cal.get('title'), 80)
                if not room_name:
                    room_name = self._presence_room_label(
                        active_cal.get('location'), active_cal.get('room_category'),
                    )
                if not short_quote:
                    short_quote = _clean_text(active_cal.get('detail'), 140)

            # 5. Active role activities & recent self-utterances fallback
            if not activity and role_state is not None and callable(getattr(role_state, 'activity_context', None)):
                try:
                    act_ctx = role_state.activity_context(context)
                    for item in (act_ctx.get('items') or ()) if isinstance(act_ctx, dict) else ():
                        if isinstance(item, dict) and _clean_text(item.get('state'), 24).lower() == 'active':
                            desc = _clean_text(item.get('description'), 80)
                            if desc:
                                activity = desc
                                break
                except Exception:
                    pass

            if not short_quote and runtime is not None and callable(read_recent_self_utterances):
                try:
                    utterances = read_recent_self_utterances(runtime, context, now=observed_at, limit=1)
                    if utterances and isinstance(utterances[0], dict):
                        short_quote = _clean_text(utterances[0].get('text'), 140)
                except Exception:
                    pass

            # 6. Local weather & configured role city
            if callable(read_local_weather_projection):
                try:
                    weather_proj = read_local_weather_projection(
                        application, runtime, context, controller=controller, now=observed_at,
                    )
                    weather_city = self._presence_merge_weather(weather_out, weather_proj)
                    if weather_city and not local_city:
                        local_city = weather_city
                except Exception:
                    pass

            if not local_city and role_state is not None and callable(getattr(role_state, 'settings', None)):
                try:
                    raw_settings = role_state.settings(context)
                    settings_map = (
                        raw_settings[0]
                        if isinstance(raw_settings, tuple) and raw_settings and isinstance(raw_settings[0], dict)
                        else (raw_settings if isinstance(raw_settings, dict) else None)
                    )
                    if isinstance(settings_map, dict):
                        from companion_v2.agenda.planning_config import configured_weather_location
                        cfg_loc = configured_weather_location(settings_map.get('planning_weather_location', ''))
                        if cfg_loc is not None and getattr(cfg_loc, 'name', None):
                            local_city = _clean_text(cfg_loc.name, 48)
                except Exception:
                    pass
        elif api is not None and callable(getattr(api, 'get_companion_snapshot', None)):
            try:
                snap = api.get_companion_snapshot(user_id=user_id)
                if isinstance(snap, dict) and snap.get('available'):
                    source = 'v2_state'
                    if not cottage_theme:
                        cottage_theme = _clean_text(snap.get('ui_theme'), 32).lower()
                    tz_policy = snap.get('timezone_policy')
                    if isinstance(tz_policy, dict):
                        eff_tz = _clean_text(
                            tz_policy.get('effective_role_timezone') or tz_policy.get('effective_timezone'),
                            80,
                        )
                        if eff_tz:
                            tz_name = eff_tz
                    rs = snap.get('role_state')
                    if isinstance(rs, dict):
                        room_name = self._presence_room_label(rs.get('location'), rs.get('room_category'))
                        activity = _clean_text(rs.get('busy'), 80) or activity
                        short_quote = _clean_text(rs.get('mood_summary'), 140) or short_quote
                    active_cal = snap.get('active_calendar_item') if isinstance(snap.get('active_calendar_item'), dict) else None
                    today_cals = snap.get('today_calendar_items') if isinstance(snap.get('today_calendar_items'), list) else []
                    weather_city = self._presence_merge_weather(weather_out, snap.get('weather'))
                    if weather_city and not local_city:
                        local_city = weather_city
            except Exception:
                pass

        # 7. Neutral external presence (e.g. registered map/world gateway extension)
        if ext_signals.get('map_available'):
            map_available = True
        if not local_city and ext_signals.get('local_city'):
            local_city = ext_signals['local_city']
        if not room_name and ext_signals.get('room'):
            room_name = ext_signals['room']
        if not activity and ext_signals.get('activity'):
            activity = ext_signals['activity']
        if not short_quote and ext_signals.get('short_quote'):
            short_quote = ext_signals['short_quote']
        place_name = ext_signals.get('place_name', '')
        world_mode = ext_signals.get('world_mode', '')
        world_name = ext_signals.get('world_name', '')
        if isinstance(ext_signals.get('companion_coords'), dict):
            companion_coords = ext_signals['companion_coords']
        if ext_signals.get('distance_km') is not None:
            distance_km = ext_signals['distance_km']
        if isinstance(ext_signals.get('weather'), dict):
            ext_city = self._presence_merge_weather(weather_out, ext_signals['weather'])
            if ext_city and not local_city:
                local_city = ext_city

        try:
            tz = zoneinfo.ZoneInfo(tz_name)
        except Exception:
            tz_name = 'Asia/Shanghai'
            try:
                tz = zoneinfo.ZoneInfo(tz_name)
            except Exception:
                tz = timezone.utc
        local_dt = datetime.fromtimestamp(now, tz=tz)
        weather_out['is_night'] = local_dt.hour < 6 or local_dt.hour >= 19

        (
            current_schedule,
            schedule_title,
            schedule_time_range,
            schedule_completed_count,
            schedule_total_count,
        ) = self._presence_build_schedule_fields(active_cal, today_cals, tz)

        user_city = ''
        stay_mode = ''
        user_home_city = ''
        with self._mobile_state_lock:
            stored_loc = self._mobile_locations.get(user_id)
            raw_loc = dict(stored_loc) if isinstance(stored_loc, dict) else None
        if isinstance(raw_loc, dict):
            received_at = _safe_num(raw_loc.get('received_at') or raw_loc.get('captured_at'))
            grace_fn = getattr(self, '_mobile_location_grace_ttl', None)
            grace_ttl = grace_fn() if callable(grace_fn) else self._mobile_location_ttl()
            if received_at and now - received_at <= grace_ttl:
                amap = raw_loc.get('amap') if isinstance(raw_loc.get('amap'), dict) else {}
                user_city = _clean_text(amap.get('city') or amap.get('province'), 40)
                home_base = raw_loc.get('home_base') if isinstance(raw_loc.get('home_base'), dict) else {}
                user_home_city = _clean_text(home_base.get('city') or home_base.get('home_city'), 40)
                snap_fn = getattr(self, '_mobile_location_snapshot', None)
                if callable(snap_fn):
                    try:
                        loc_snap = snap_fn(user_id)
                        if isinstance(loc_snap, dict):
                            stay_mode = _clean_text(loc_snap.get('stay_mode'), 24)
                            if not user_home_city and isinstance(loc_snap.get('home_base'), dict):
                                user_home_city = _clean_text(loc_snap['home_base'].get('city'), 40)
                    except Exception:
                        pass
                if distance_km is None and companion_coords is not None:
                    u_lat = self._presence_finite_float(raw_loc.get('latitude'))
                    u_lon = self._presence_finite_float(raw_loc.get('longitude'))
                    if u_lat is not None and u_lon is not None:
                        try:
                            from .mobile_gateway import _haversine_km
                            distance_km = round(
                                _haversine_km(u_lat, u_lon, companion_coords['latitude'], companion_coords['longitude']),
                                1,
                            )
                        except Exception:
                            pass

        together_ext = self.native_extension('together') if callable(getattr(self, 'native_extension', None)) else None
        avatar_url = avatar.avatar_url if avatar is not None else ''
        avatar_version = avatar.version if avatar is not None else ''

        return {
            'role_name': role_name,
            'avatar_url': avatar_url,
            'avatar_version': avatar_version,
            'mood': mood,
            'mood_label': mood_label,
            'mood_emoji': mood_emoji,
            'local_city': local_city,
            'timezone': tz_name,
            'local_time_iso': local_dt.isoformat(),
            'local_time_display': local_dt.strftime('%H:%M'),
            'weather': weather_out,
            'room': room_name or None,
            'activity': activity,
            'short_quote': short_quote,
            'companion_coords': companion_coords,
            'user_city': user_city,
            'distance_km': distance_km,
            'map_available': map_available,
            'world_mode': world_mode,
            'world_name': world_name,
            'place_name': place_name,
            'room_available': together_ext is not None,
            'stay_mode': stay_mode,
            'user_home_city': user_home_city,
            'current_schedule': current_schedule,
            'schedule_title': schedule_title,
            'schedule_time_range': schedule_time_range,
            'schedule_completed_count': schedule_completed_count,
            'schedule_total_count': schedule_total_count,
            'cottage_theme': cottage_theme,
            'updated_at': now,
            'source': source,
        }

    @staticmethod
    def _same_mobile_session(original: dict[str, Any] | None, current: dict[str, Any] | None) -> bool:
        if not isinstance(original, dict) or not isinstance(current, dict):
            return False
        return all(
            original.get(key) == current.get(key)
            for key in (
                'user_id',
                'device_id',
                'pairing_id',
                'snapshot_session_ref',
                'snapshot_subject_ref',
                'snapshot_context_key',
                'snapshot_persona_id',
                'pairing_hash',
            )
        )

    async def mobile_companion_presence(self) -> tuple[dict[str, Any], int]:
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        token = self._mobile_token_from_request()
        user_id = _clean_text(auth.get('user_id'), 120)
        data = await self._mobile_build_presence(user_id, auth=auth)
        if not self._same_mobile_session(auth, self._mobile_authorize(token=token)):
            return self._mobile_json_error_v2('配对已变更', 401, code='session_replaced')
        return ({'ok': True, 'data': data}, 200)

    def _mobile_broadcast_event(
        self,
        user_id: str,
        event_type: str,
        data: dict[str, Any],
        *,
        window_id: str = '',
        authorized: Any = None,
    ) -> int:
        uid = _clean_text(user_id, 120)
        if not uid:
            return 0
        if callable(authorized) and not authorized():
            return 0
        with self._mobile_state_lock:
            clients = [
                (ws, self._mobile_event_ws_meta.get(id(ws), {}).get('loop'))
                for ws in self._mobile_event_ws_clients.get(uid, ())
                if not window_id or self._mobile_event_ws_meta.get(id(ws), {}).get('window_id') in ('', None, window_id)
            ]
        if not clients:
            return 0
        payload = json.dumps({'type': event_type, 'data': data, 'ts': time.time()}, ensure_ascii=False)

        def _forget(ws: Any) -> None:
            with self._mobile_state_lock:
                group = self._mobile_event_ws_clients.get(uid)
                if group is not None:
                    group.discard(ws)
                self._mobile_event_ws_meta.pop(id(ws), None)

        async def _send(ws: Any) -> None:
            try:
                with self._mobile_state_lock:
                    registered = ws in self._mobile_event_ws_clients.get(uid, ())
                if registered and not getattr(ws, 'closed', True):
                    await ws.send_str(payload)
            except Exception:
                _forget(ws)

        def _schedule(ws: Any) -> bool:
            send = _send(ws)
            return self._mobile_track_background_task(send, label='mobile_events_ws_push') is not None

        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        scheduled = 0
        for ws, ws_loop in clients:
            if getattr(ws, 'closed', True):
                _forget(ws)
                continue
            if ws_loop is not None and ws_loop is not current_loop:
                if not ws_loop.is_running():
                    _forget(ws)
                    continue
                try:
                    ws_loop.call_soon_threadsafe(_schedule, ws)
                except RuntimeError:
                    _forget(ws)
                    continue
                scheduled += 1
            elif current_loop is not None and _schedule(ws):
                scheduled += 1
        return scheduled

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
        session_token = self._extract_explicit_aiohttp_token(aio_request, allow_query_token=True)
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
                'loop': asyncio.get_running_loop(),
                'connected_at': time.time(),
            }
        if evicted_ws is not None and not getattr(evicted_ws, 'closed', True):
            try:
                await evicted_ws.close(code=4000, message=b'too_many_connections')
            except Exception:
                pass

        try:
            await ws.send_json({
                'type': 'hello',
                'api_version': MOBILE_API_VERSION_V2,
                'server_time': time.time(),
            })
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
                            presence = await self._mobile_build_presence(user_id, auth=auth)
                            if not self._same_mobile_session(auth, self._mobile_authorize(token=session_token)):
                                await ws.close(code=4001, message=b'session_inactive')
                                break
                            await ws.send_json({'type': 'presence_update', 'data': presence})
                        elif mtype == 'ext_action':
                            ns = _clean_text(parsed.get('namespace'), 65).lower()
                            act = _clean_text(parsed.get('action'), 65)
                            reply = {
                                'type': 'ext_action_result',
                                'request_id': _clean_text(parsed.get('request_id'), 80),
                                'namespace': ns,
                                'action': act,
                            }
                            current_auth = self._mobile_authorize(token=session_token)
                            if not current_auth:
                                body, _ = self._mobile_json_error_v2(
                                    '未授权的移动端请求', 401, code='unauthorized',
                                )
                                await ws.send_json({**reply, **body})
                                await ws.close(code=4001, message=b'session_inactive')
                                break
                            body, _ = await self._mobile_invoke_extension_action(
                                ns, act, parsed.get('data', {}), auth=current_auth,
                                session_token=session_token,
                            )
                            if body['ok']:
                                body = {'ok': True, 'data': body['data']['result']}
                            await ws.send_json({**reply, **body})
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
                self._mobile_event_ws_meta.pop(id(ws), None)
            try:
                if not ws.closed:
                    await ws.close()
            except Exception:
                pass
        return ws
