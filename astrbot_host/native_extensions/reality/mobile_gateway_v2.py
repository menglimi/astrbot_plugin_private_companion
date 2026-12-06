"""Mobile Gateway v2 additions: 30-day sliding refresh sessions, one-time QR pairing,
living presence, realtime push WebSocket, Moment Snap, life-signal bus,
transparent location prompt preview, and accurate foreground-app classification.

Designed as a cohesive mixin composed by :class:`MobileGatewayMixin` while
keeping full backward compatibility with Reality Mobile Gateway v1.0 clients
and zero external map-plugin coupling.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
from datetime import datetime, timezone
import hmac
import inspect
import ipaddress
import json
import math
from pathlib import Path
import re
import secrets
import socket
import time
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
import zoneinfo

from astrbot.api import logger
from companion_v2.conversation.location_context import sanitize_activity_note
from .amap_geocode import normalize_address_precision, normalize_to_wgs84, project_amap_for_precision
from .mobile_life_signals import (
    DEFAULT_PROACTIVE_TRAVEL_MODE,
    LIFE_SIGNAL_ACCEPTED_SCHEMAS,
    LifeSignalStore,
    normalize_proactive_travel_mode,
    sanitize_mobile_untrusted_text,
    wrap_untrusted_mobile_data,
)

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
MOBILE_MOMENT_MAX_BODY_BYTES = 6 * 1024 * 1024
MOBILE_MOMENT_MAX_MEDIA_BYTES = 5 * 1024 * 1024
MOBILE_MOMENT_MAX_CAPTION = 300
MOBILE_MOMENT_MAX_PER_USER = 16
MOBILE_MOMENT_TTL_SECONDS = 24 * 60 * 60
MOBILE_EVENTS_WS_MAX_PER_USER = 8

MOBILE_MOMENT_PHOTO_MIMES = frozenset({'image/jpeg', 'image/png', 'image/webp'})
MOBILE_MOMENT_VOICE_MIMES = frozenset({
    'audio/mp4', 'audio/m4a', 'audio/x-m4a', 'audio/ogg', 'audio/wav', 'audio/mpeg',
})


def _validate_moment_media_magic(mime_type: str, data: bytes) -> bool:
    """Verify decoded binary header matches the declared photo/voice MIME type."""
    if not data:
        return False
    mime = (mime_type or '').strip().lower()
    if mime == 'image/jpeg':
        return len(data) >= 3 and data[:3] == b'\xff\xd8\xff'
    if mime == 'image/png':
        return len(data) >= 8 and data[:8] == b'\x89PNG\r\n\x1a\n'
    if mime == 'image/webp':
        return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    if mime in {'audio/mp4', 'audio/m4a', 'audio/x-m4a'}:
        return len(data) >= 8 and data[4:8] == b'ftyp'
    if mime == 'audio/ogg':
        return len(data) >= 4 and data[:4] == b'OggS'
    if mime == 'audio/wav':
        return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WAVE'
    if mime == 'audio/mpeg':
        if len(data) >= 3 and data[:3] == b'ID3':
            return True
        return len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0
    return False


MOBILE_ROUTINE_SIGNALS = frozenset({'bedtime_likely', 'morning_awake'})

MOBILE_HARD_PRIVATE_MARKERS = (
    'bank', 'finance', 'wallet', 'password', 'authenticator', 'otp',
    'mail', 'email', 'message', 'sms', 'gov', 'health', 'alipay', 'unionpay',
)
MOBILE_CHAT_PRIVATE_MARKERS = (
    'chat', 'wechat', '微信', 'mobileqq', 'com.tencent.mobileqq',
    'com.tencent.tim', 'com.tencent.qqlite', 'com.tencent.minihd.qq',
    'telegram', 'signal', 'whatsapp', 'com.tencent.mm', '手机qq', 'qq轻聊版',
)
MOBILE_QQ_STANDALONE_RE = re.compile(r'(?<![a-z0-9])qq(?![a-z0-9])')

# Allowlisted known non-private apps checked BEFORE private markers so media apps
# like ``com.tencent.qqmusic`` (QQ音乐) and ``com.tencent.qqlive`` (腾讯视频)
# are never misclassified as private chat apps while genuine QQ chat stays protected.
MOBILE_KNOWN_APP_EXACT: dict[str, tuple[str, str]] = {
    # Music
    'com.tencent.qqmusic': ('music', 'QQ音乐'),
    'com.tencent.qqmusicpad': ('music', 'QQ音乐'),
    'com.netease.cloudmusic': ('music', '网易云音乐'),
    'com.kugou.android': ('music', '酷狗音乐'),
    'cn.kuwo.player': ('music', '酷我音乐'),
    'com.kuwo.player': ('music', '酷我音乐'),
    'com.spotify.music': ('music', 'Spotify'),
    'com.apple.android.music': ('music', 'Apple Music'),
    'com.luna.music': ('music', '汽水音乐'),
    'com.miui.player': ('music', '小米音乐'),
    'com.heytap.music': ('music', '音乐'),
    'com.android.mediacenter': ('music', '华为音乐'),
    'com.vivo.music': ('music', 'vivo 音乐'),
    'com.google.android.apps.youtube.music': ('music', 'YouTube Music'),
    'com.ximalaya.ting.android': ('music', '喜马拉雅'),
    # Video
    'tv.danmaku.bili': ('video', '哔哩哔哩'),
    'com.bilibili.app.in': ('video', '哔哩哔哩'),
    'tv.danmaku.bilibilihd': ('video', '哔哩哔哩 HD'),
    'com.tencent.qqlive': ('video', '腾讯视频'),
    'com.tencent.qqlivepad': ('video', '腾讯视频 HD'),
    'com.qiyi.video': ('video', '爱奇艺'),
    'com.youku.phone': ('video', '优酷'),
    'com.ss.android.ugc.aweme': ('video', '抖音'),
    'com.smile.gifmaker': ('video', '快手'),
    'com.hunantv.imgo.activity': ('video', '芒果TV'),
    'com.google.android.youtube': ('video', 'YouTube'),
    'com.netflix.mediaclient': ('video', 'Netflix'),
    # Reading & Knowledge
    'com.tencent.weread': ('reading', '微信读书'),
    'com.dragon.read': ('reading', '番茄小说'),
    'com.qidian.qdreader': ('reading', '起点读书'),
    'com.zhihu.android': ('reading', '知乎'),
    'com.xingin.xhs': ('reading', '小红书'),
    'com.douban.frodo': ('reading', '豆瓣'),
    # Browser
    'com.android.chrome': ('browser', 'Chrome'),
    'org.mozilla.firefox': ('browser', 'Firefox'),
    'com.microsoft.emmx': ('browser', 'Edge'),
    'com.quark.browser': ('browser', '夸克'),
    'com.ucmobile': ('browser', 'UC浏览器'),
    'com.heytap.browser': ('browser', '浏览器'),
    'com.vivo.browser': ('browser', '浏览器'),
    # Work & Study
    'com.ss.android.lark': ('work', '飞书'),
    'com.alibaba.android.rimet': ('work', '钉钉'),
    'com.tencent.wework': ('work', '企业微信'),
    'cn.wps.moffice_eng': ('work', 'WPS Office'),
    'md.obsidian': ('work', 'Obsidian'),
    'notion.id': ('work', 'Notion'),
    'com.github.android': ('work', 'GitHub'),
}

MOBILE_KNOWN_APP_PREFIXES: tuple[tuple[str, str], ...] = (
    ('com.tencent.qqmusic', 'music'),
    ('com.tencent.qqlive', 'video'),
    ('com.netease.cloudmusic', 'music'),
    ('com.bilibili.', 'video'),
    ('tv.danmaku.bili', 'video'),
    ('com.mihoyo.', 'game'),
    ('com.hoyoverse.', 'game'),
    ('com.tencent.tmgp.', 'game'),
    ('com.hypergryph.', 'game'),
    ('com.kurogame.', 'game'),
    ('com.riotgames.', 'game'),
    ('com.supercell.', 'game'),
    ('com.microsoft.office.', 'work'),
)

MOBILE_VALID_ACTIVITY_CATEGORIES = frozenset({
    'video', 'music', 'browser', 'game', 'social', 'work', 'reading', 'navigation', 'travel', 'private', 'other',
})
# Deprecated destructive keyword blocklist replaced by structured delimiting + control-char stripping.
MOBILE_LABEL_BLOCKLIST: tuple[str, ...] = ()


def _clean_text(value: Any, limit: int = 160) -> str:
    return ' '.join(str(value or '').replace('\x00', ' ').split())[:limit]


def _safe_num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _sanitize_untrusted_text(value: Any, limit: int = 120) -> str:
    """Neutralize control characters and raw XML tags without censoring normal user words."""
    return sanitize_mobile_untrusted_text(value, limit)


def _clean_device_id(value: Any) -> str:
    raw = _clean_text(value, 80)
    if not raw or not raw.isascii():
        return ''
    cleaned = ''.join(ch for ch in raw if ch.isalnum() or ch in '_.-:')
    return cleaned[:80]


def _normalize_weather_condition(code: Any = '', label: Any = '') -> str:
    raw_code = _clean_text(code, 40).lower()
    raw_label = _clean_text(label, 40).lower()
    combined = f'{raw_code} {raw_label}'
    if any(k in combined for k in ('storm', 'thunder', '雷', '暴风', '台风')):
        return 'storm'
    if any(k in combined for k in ('snow', 'sleet', '雪', '冰雹')):
        return 'snow'
    if any(k in combined for k in ('rain', 'drizzle', 'shower', '雨')):
        return 'rain'
    if any(k in combined for k in ('fog', 'mist', 'haze', '雾', '霾')):
        return 'fog'
    if any(k in combined for k in ('partly_cloudy', 'partly', '多云', '少云', '晴间多云')):
        return 'partly_cloudy'
    if any(k in combined for k in ('cloudy', 'overcast', '阴')):
        return 'cloudy'
    if any(k in combined for k in ('clear', 'sunny', '晴')):
        return 'clear'
    return 'unknown'


_IPV4_TAILSCALE_CGNAT = ipaddress.IPv4Network('100.64.0.0/10')
_IPV4_BENCHMARK_TUN = ipaddress.IPv4Network('198.18.0.0/15')  # RFC 2544 / TUN fake-IP
_IPV4_LAN_192 = ipaddress.IPv4Network('192.168.0.0/16')
_IPV4_LAN_10 = ipaddress.IPv4Network('10.0.0.0/8')
_IPV4_LAN_172_ALL = ipaddress.IPv4Network('172.16.0.0/12')
_IPV4_LAN_172_PRIMARY = ipaddress.IPv4Network('172.16.0.0/16')
_MOBILE_QR_MAX_URI_BYTES = 380  # Safe margin below local ISO/IEC 18004 v15-M 412-byte limit


def _is_loopback_host(host: str) -> bool:
    """Return True if *host* refers to local loopback (127.0.0.0/8, ::1, localhost)."""
    clean = str(host or '').strip().strip('[]').rstrip('.').lower()
    if not clean:
        return False
    if clean == 'localhost' or clean.endswith('.localhost'):
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def _is_excluded_ipv4(addr: ipaddress.IPv4Address) -> bool:
    """Exclude loopback, link-local, unspecified, TUN fake-IP, multicast, reserved."""
    return bool(
        addr.is_loopback
        or addr.is_link_local
        or addr.is_unspecified
        or addr.is_multicast
        or addr.is_reserved
        or addr.packed[0] == 0
        or addr in _IPV4_BENCHMARK_TUN
    )


def _normalize_http_origin_url(raw: str) -> str:
    candidate = _clean_text(raw, 300).rstrip('/')
    if not candidate:
        return ''
    try:
        parsed = urlsplit(candidate if '://' in candidate else f'http://{candidate}')
    except (TypeError, ValueError):
        return ''
    scheme = parsed.scheme.lower()
    if scheme not in {'http', 'https'} or not parsed.netloc or parsed.username or parsed.password:
        return ''
    host = (parsed.hostname or '').strip()
    if not host:
        return ''
    return urlunsplit((scheme, parsed.netloc, parsed.path.rstrip('/'), '', ''))


def _url_hostname(url: str) -> str:
    try:
        return (urlsplit(url).hostname or '').strip().strip('[]').lower()
    except (TypeError, ValueError):
        return ''


def _is_excluded_url(url: str) -> bool:
    host = _url_hostname(url)
    if not host or host in {'0.0.0.0', '::', '*'} or _is_loopback_host(host):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip_obj, ipaddress.IPv4Address):
        return _is_excluded_ipv4(ip_obj)
    return bool(ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast or ip_obj.is_reserved)


def _probe_udp_route_ipv4(target_host: str, target_port: int) -> str:
    """Query OS routing table for local source IPv4 without sending any packet."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((target_host, target_port))
            local_ip = sock.getsockname()[0]
        return str(ipaddress.IPv4Address(local_ip))
    except (OSError, ValueError):
        return ''


def _probe_local_ipv4_candidates() -> tuple[list[str], set[str]]:
    """Pure-Python cross-platform enumeration of local IPv4 addresses (<5ms, zero subprocess)."""
    candidates: list[str] = []
    seen: set[str] = set()
    default_route_ips: set[str] = set()

    def _add(ip_str: str, *, is_default_route: bool = False) -> None:
        if not ip_str:
            return
        try:
            addr = ipaddress.IPv4Address(ip_str)
        except ValueError:
            return
        text = str(addr)
        if text not in seen:
            seen.add(text)
            candidates.append(text)
        if is_default_route and not _is_excluded_ipv4(addr):
            default_route_ips.add(text)

    for target_host, target_port in (('223.5.5.5', 80), ('8.8.8.8', 80)):
        _add(_probe_udp_route_ipv4(target_host, target_port), is_default_route=True)

    for target_host, target_port in (
        ('100.100.100.100', 53),
        ('100.64.0.1', 80),
        ('192.168.0.1', 80),
        ('10.0.0.1', 80),
        ('172.16.0.1', 80),
    ):
        _add(_probe_udp_route_ipv4(target_host, target_port))

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            _add(info[4][0])
    except OSError:
        pass

    return candidates, default_route_ips


def _rank_local_ipv4_candidate(
    addr: ipaddress.IPv4Address,
    *,
    default_route_ips: set[str],
) -> tuple[int, str, bool] | None:
    """Classify and prioritize a local IPv4 address."""
    if _is_excluded_ipv4(addr):
        return None
    ip_str = str(addr)
    is_default = ip_str in default_route_ips
    is_gateway_dot1 = addr.packed[3] == 1

    if addr in _IPV4_TAILSCALE_CGNAT:
        return (10, 'tailscale', False)
    if addr in _IPV4_LAN_192:
        if is_default:
            return (20, 'lan', False)
        return (28 if is_gateway_dot1 else 25, 'lan', False)
    if addr in _IPV4_LAN_10:
        if is_default:
            return (21, 'lan', False)
        return (29 if is_gateway_dot1 else 26, 'lan', False)
    if addr in _IPV4_LAN_172_PRIMARY:
        return (30 if is_default else 35, 'lan', False)
    if addr in _IPV4_LAN_172_ALL:
        return (40 if is_default else 45, 'lan', True)
    if addr.is_global:
        return (50, 'public', False)
    return None


def build_mobile_gateway_suggestions(
    *,
    gateway_port: int,
    gateway_bind_host: str = '0.0.0.0',
    public_base_url: str = '',
    local_ipv4s: list[str] | None = None,
    default_route_ips: set[str] | None = None,
    max_lan: int = 3,
) -> dict[str, Any]:
    """Build prioritized reachable gateway URLs on the actual mobile gateway port."""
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
    if configured_public and not _is_excluded_url(configured_public):
        _append_item(configured_public, 'public', '外部 / 反向代理地址（已配置）')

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
    default_url = info.get('default_url') or ''
    return _url_hostname(default_url)


def classify_mobile_app(
    app_id: str,
    app_label: str,
    requested_category: str = '',
    *,
    privacy_mode: bool = True,
) -> tuple[str, str, str, bool]:
    """Classify a foreground app cleanly without false-positive private redaction.

    Returns ``(category, normalized_app_label, normalized_app_id, was_redacted)``.
    Exact package and media allowlists are checked BEFORE private markers so
    ``com.tencent.qqmusic`` (QQ音乐) and ``com.tencent.qqlive`` (腾讯视频) are
    never misclassified as private chat apps while genuine QQ/WeChat/banking
    apps remain strictly redacted.
    """
    norm_id = _clean_text(app_id, 160).lower()
    norm_label = _clean_text(app_label, 80)
    req_cat = _clean_text(requested_category, 24).lower()
    if req_cat not in MOBILE_VALID_ACTIVITY_CATEGORIES:
        req_cat = ''

    # 1. Explicit allowlisted known apps (exact package match first).
    if norm_id in MOBILE_KNOWN_APP_EXACT:
        known_cat, known_label = MOBILE_KNOWN_APP_EXACT[norm_id]
        return (known_cat, norm_label or known_label, norm_id, False)

    # 2. Prefix match for well-known media/game/work families.
    for prefix, prefix_cat in MOBILE_KNOWN_APP_PREFIXES:
        if norm_id.startswith(prefix):
            return (prefix_cat, norm_label, norm_id, False)

    # 3. Media-specific checks (e.g. label "QQ音乐" or "腾讯视频" with missing/other app_id)
    #    run BEFORE generic chat/QQ private checks, while still blocking hard secrets.
    marker_text = f'{norm_id} {norm_label}'.lower()
    has_hard_private = any(m in marker_text for m in MOBILE_HARD_PRIVATE_MARKERS)
    if not has_hard_private:
        if 'qq音乐' in marker_text or 'qqmusic' in marker_text:
            return ('music', norm_label or 'QQ音乐', norm_id, False)
        if '腾讯视频' in marker_text or 'qqlive' in marker_text:
            return ('video', norm_label or '腾讯视频', norm_id, False)
        if req_cat == 'music' and not any(m in marker_text for m in MOBILE_CHAT_PRIVATE_MARKERS):
            return ('music', norm_label, norm_id, False)

    # 4. Privacy redaction check for genuine sensitive / chat / banking / QQ apps.
    is_private_chat = (
        any(m in marker_text for m in MOBILE_CHAT_PRIVATE_MARKERS)
        or bool(MOBILE_QQ_STANDALONE_RE.search(marker_text))
    )
    if privacy_mode and (has_hard_private or is_private_chat):
        return ('private', '私密应用', '', True)

    # 5. Fallback to requested valid category or lightweight label heuristics.
    if req_cat:
        return (req_cat, norm_label, norm_id, False)
    if any(tok in marker_text for tok in ('music', '音乐', 'spotify', '网易云')):
        return ('music', norm_label, norm_id, False)
    if any(tok in marker_text for tok in ('bili', '哔哩', 'video', 'youtube', '抖音', '爱奇艺', '优酷')):
        return ('video', norm_label, norm_id, False)
    return ('other', norm_label, norm_id, False)


def _normalize_now_playing(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    title = _sanitize_untrusted_text(raw.get('title'), 100)
    artist = _sanitize_untrusted_text(raw.get('artist'), 80)
    album = _sanitize_untrusted_text(raw.get('album'), 80)
    app_name = _sanitize_untrusted_text(raw.get('app'), 40)
    if not title and not artist:
        return None
    result: dict[str, Any] = {
        'title': title,
        'artist': artist,
        'app': app_name,
        'is_playing': bool(raw.get('is_playing', True)),
    }
    if album:
        result['album'] = album
    return result


def _normalize_routine_signal(raw: Any) -> str | None:
    if raw is None:
        return None
    value = _clean_text(raw, 32).lower()
    return value if value in MOBILE_ROUTINE_SIGNALS else None


class MobileGatewayV2Mixin:
    """Gateway v2 capabilities mixed into :class:`MobileGatewayMixin`."""

    def _mobile_v2_init(self) -> None:
        self._mobile_refresh_tokens: dict[str, dict[str, Any]] = {}
        self._mobile_revoked_refresh_hashes: set[str] = set()
        self._mobile_rotated_refresh_devices: dict[str, str] = {}
        self._mobile_pending_locations: dict[str, dict[str, Any]] = {}
        self._mobile_qr_codes: dict[str, dict[str, Any]] = {}
        self._mobile_moments: dict[str, list[dict[str, Any]]] = {}
        self._mobile_event_ws_clients: dict[str, set[Any]] = {}
        self._mobile_event_ws_meta: dict[int, dict[str, Any]] = {}
        self._mobile_life_signals: LifeSignalStore = LifeSignalStore()
        self._mobile_weather_alert_tasks: dict[str, asyncio.Task] = {}

    async def _mobile_v2_stop_cleanup(self) -> None:
        sockets: list[Any] = []
        weather_tasks: list[asyncio.Task] = []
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
            self._mobile_moments.clear()
            if getattr(self, '_mobile_life_signals', None) is not None:
                self._mobile_life_signals.clear_all()
            weather_tasks = list(getattr(self, '_mobile_weather_alert_tasks', {}).values())
            if hasattr(self, '_mobile_weather_alert_tasks'):
                self._mobile_weather_alert_tasks.clear()
        for task in weather_tasks:
            if isinstance(task, asyncio.Task) and not task.done():
                task.cancel()
        for ws in sockets:
            try:
                if not getattr(ws, 'closed', True):
                    await ws.close()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Token / Auth / Boot-Race Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _mobile_json_error_v2(message: str, status: int = 400, *, code: str = '', extra: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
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
        """Promote boot-staged sessions/locations once V2 host finishes booting."""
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
                if _number_or_zero(session.get('expires_at')) <= now:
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

            for user_id in promoted_users:
                if not user_id:
                    continue
                restore_fn = getattr(self._mobile_snapshot_owner, 'restore_sessions', None)
                if callable(restore_fn):
                    restore_fn(user_id)
                pending_loc = self._mobile_pending_locations.pop(user_id, None)
                if isinstance(pending_loc, dict) and user_id not in self._mobile_locations:
                    received_at = _safe_num(pending_loc.get('received_at') or pending_loc.get('captured_at'))
                    location_retention = (
                        self._mobile_location_stale_retention()
                        if callable(getattr(self, '_mobile_location_stale_retention', None))
                        else self._mobile_location_ttl()
                    )
                    if received_at and now - received_at <= location_retention:
                        source_ref = _clean_text(pending_loc.get('_source_session_ref'), 120)
                        matching = [
                            s for s in self._mobile_sessions.values()
                            if isinstance(s, dict) and s.get('user_id') == user_id
                            and not s.get('pending_host_validation')
                            and _safe_num(s.get('expires_at')) > now
                        ]
                        origin = (
                            next((s for s in matching if s.get('snapshot_session_ref') == source_ref), None)
                            if source_ref else (matching[0] if matching else None)
                        )
                        if origin is not None:
                            self._mobile_snapshot_owner.stamp(user_id, 'location', pending_loc, session=origin)
                            self._mobile_locations[user_id] = pending_loc

            for rt_hash, entry in list(self._mobile_refresh_tokens.items()):
                if not isinstance(entry, dict):
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    dirty = True
                    continue
                if (entry.get('revoked') is True
                        or _safe_num(entry.get('expires_at')) <= now
                        or not self._mobile_session_matches_pairing(entry, current_pairing_hash)):
                    self._mobile_refresh_tokens.pop(rt_hash, None)
                    dirty = True
                    continue
                if entry.get('pending_host_validation'):
                    uid = _clean_text(entry.get('user_id'), 120)
                    allowed_uid = self._mobile_allowed_user_id()
                    if allowed_uid and uid != allowed_uid:
                        self._mobile_refresh_tokens.pop(rt_hash, None)
                        dirty = True
                    elif allowed_uid:
                        entry['pending_host_validation'] = False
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
                    if (isinstance(old_item, dict)
                            and _clean_text(old_item.get('user_id'), 120) == user_id
                            and _clean_device_id(old_item.get('device_id')) == device_id):
                        self._mobile_refresh_tokens.pop(old_hash, None)
            existing = [
                (k, v) for k, v in self._mobile_refresh_tokens.items()
                if isinstance(v, dict) and _clean_text(v.get('user_id'), 120) == user_id
            ]
            while len(existing) >= MOBILE_MAX_REFRESH_TOKENS_PER_USER:
                oldest_key, _ = min(existing, key=lambda pair: _safe_num(pair[1].get('last_used_at') or pair[1].get('created_at')))
                self._mobile_refresh_tokens.pop(oldest_key, None)
                existing = [(k, v) for k, v in existing if k != oldest_key]
            self._mobile_refresh_tokens[rt_hash] = stored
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

    def _mobile_verify_v2_pairing_user(self, user_id: str) -> tuple[dict[str, Any] | None, tuple[dict[str, Any], int] | None]:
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
        if (not isinstance(host_context, dict)
                or host_context.get('schema') != 'companion.reality-mobile-context.v1'
                or host_context.get('user_id') != user_id):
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
                # RFC 6819 / OAuth2 reuse detection: revoke all active refresh tokens for this device.
                for tok_hash, tok_entry in list(self._mobile_refresh_tokens.items()):
                    if isinstance(tok_entry, dict) and _clean_device_id(tok_entry.get('device_id')) == reused_device:
                        self._mobile_refresh_tokens.pop(tok_hash, None)
                        self._mobile_revoked_refresh_hashes.add(tok_hash)
            elif candidate_hash in self._mobile_revoked_refresh_hashes:
                revoked_hit = True
            else:
                for stored_hash, item in list(self._mobile_refresh_tokens.items()):
                    if hmac.compare_digest(stored_hash, candidate_hash):
                        matched_hash = stored_hash
                        matched_entry = dict(item) if isinstance(item, dict) else None
                        break
                if matched_entry is not None:
                    if (matched_entry.get('revoked') is True
                            or not self._mobile_session_matches_pairing(matched_entry, current_pairing_hash)):
                        self._mobile_refresh_tokens.pop(matched_hash, None)
                        matched_entry = None
                        revoked_hit = True
                    elif _safe_num(matched_entry.get('expires_at')) <= now:
                        self._mobile_refresh_tokens.pop(matched_hash, None)
                        matched_entry = None
                        expired_hit = True
        self._mobile_reconcile_pending_state()
        if reused_hit:
            self._mobile_save_persisted_state()
            return self._mobile_json_error_v2('检测到已轮换刷新令牌被重放，已吊销该设备会话，请重新扫码配对', 401, code='refresh_token_reused')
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
            self._mobile_save_persisted_state()
            return self._mobile_json_error_v2('绑定用户已变更，请重新配对', 401, code='refresh_token_invalid')

        _host_context, host_err = self._mobile_verify_v2_pairing_user(user_id)
        if host_err is not None:
            if host_err[1] == 403:
                with self._mobile_state_lock:
                    self._mobile_refresh_tokens.pop(matched_hash, None)
                    self._mobile_revoked_refresh_hashes.add(matched_hash)
                self._mobile_save_persisted_state()
            return host_err

        # Atomic check-and-consume old refresh token so concurrent replays cannot both succeed.
        device_id = stored_device_id or req_device_id or f'dev_{secrets.token_hex(8)}'
        with self._mobile_state_lock:
            current_entry = self._mobile_refresh_tokens.pop(matched_hash, None)
            if current_entry is None:
                return self._mobile_json_error_v2('刷新令牌已被使用，请重试或重新配对', 401, code='refresh_token_reused')
            self._mobile_revoked_refresh_hashes.add(matched_hash)
            self._mobile_rotated_refresh_devices[matched_hash] = device_id
            if len(self._mobile_revoked_refresh_hashes) > 256:
                self._mobile_revoked_refresh_hashes = set(list(self._mobile_revoked_refresh_hashes)[-128:])
            if len(self._mobile_rotated_refresh_devices) > 256:
                for old_key in list(self._mobile_rotated_refresh_devices.keys())[:-128]:
                    self._mobile_rotated_refresh_devices.pop(old_key, None)

        device_name = req_device_name or _clean_text(matched_entry.get('device_name'), 100) or '陪伴终端 Android'
        creds = self._mobile_issue_device_credentials(
            user_id,
            device_name=device_name,
            device_id=device_id,
            now=now,
        )
        self._mobile_pair_rate_limited(succeeded=True)
        logger.info('[RealityCompanion] 移动端会话已通过 30 天刷新令牌续期: user=%s device=%s', user_id, device_id)
        return ({
            'ok': True,
            'data': {
                'session_token': creds['session_token'],
                'session_expires_at': creds['session_expires_at'],
                'refresh_token': creds['refresh_token'],
                'refresh_expires_at': creds['refresh_expires_at'],
                'device_id': creds['device_id'],
                'device_name': creds['device_name'],
                'user_id': user_id,
                'api_version': MOBILE_API_VERSION_V2,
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
                if not isinstance(session, dict) or _clean_text(session.get('user_id'), 120) != user_id:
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
                if not isinstance(rt, dict) or _clean_text(rt.get('user_id'), 120) != user_id:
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
            for uid in affected_users:
                self._mobile_snapshot_owner.session_changed(uid)
                for ws in list(self._mobile_event_ws_clients.get(uid, ())):
                    meta = self._mobile_event_ws_meta.get(id(ws), {})
                    if meta.get('device_id') == target_dev:
                        sockets_to_close.append(ws)
        if sessions_revoked or refresh_revoked:
            self._mobile_save_persisted_state()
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

    # ------------------------------------------------------------------
    # One-Time QR Code Pairing (120s default, atomic anti-replay)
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
            raise ValueError('未配置可配对的主要用户 ID')
        ttl = MOBILE_QR_DEFAULT_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
        ttl = max(MOBILE_QR_MIN_TTL_SECONDS, min(MOBILE_QR_MAX_TTL_SECONDS, ttl))
        now = time.time()
        expires_at = now + ttl
        ephemeral_code = secrets.token_urlsafe(24)
        code_hash = self._mobile_token_key(ephemeral_code)
        endpoint_info = self._mobile_gateway_endpoint_suggestions()
        explicit_url = _normalize_http_origin_url(base_url)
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
                'created_at': now,
                'expires_at': expires_at,
                'used': False,
                'user_id': resolved_user,
                'gateway_url': gateway_url,
                'gateway_urls': list(qr_urls),
                'pairing_hash': self._mobile_pairing_scope_hash(),
            }

        return {
            'code': ephemeral_code,
            'uri': uri,
            'gateway_url': gateway_url,
            'gateway_urls': qr_urls,
            'suggested_urls': endpoint_info['suggested_urls'],
            'default_url': endpoint_info['default_url'],
            'gateway_port': endpoint_info['gateway_port'],
            'gateway_bind_host': endpoint_info['gateway_bind_host'],
            'bind_host_is_loopback': endpoint_info['bind_host_is_loopback'],
            'expires_at': expires_at,
            'ttl_seconds': ttl,
            'role_name': role_name,
            'user_id': resolved_user,
        }

    async def mobile_auth_qr_code(self) -> tuple[dict[str, Any], int]:
        """Owner/master-pairing authenticated QR code minting (``POST /auth/qr-code``)."""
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

    async def mobile_auth_qr_redeem(self) -> tuple[dict[str, Any], int]:
        """Single-use atomic QR pairing code redemption (``POST /auth/qr-redeem``)."""
        if self._mobile_runtime_stopped or not self._mobile_enabled():
            return self._mobile_json_error_v2('移动端网关未启用', 503, code='gateway_disabled')
        if self._mobile_pair_rate_limited():
            return self._mobile_json_error_v2('配对尝试过于频繁，请稍后再试', 429, code='rate_limited')
        payload = await self._mobile_request_payload()
        code = _clean_text(payload.get('code'), 128)
        if not code:
            return self._mobile_json_error_v2('配对码无效', 401, code='qr_code_invalid')

        now = time.time()
        candidate_hash = self._mobile_token_key(code)
        current_pairing_hash = self._mobile_pairing_scope_hash()

        matched_entry: dict[str, Any] | None = None
        error_result: tuple[dict[str, Any], int] | None = None
        with self._mobile_state_lock:
            matched_key = ''
            for stored_hash in self._mobile_qr_codes:
                if hmac.compare_digest(stored_hash, candidate_hash):
                    matched_key = stored_hash
                    break
            if not matched_key:
                error_result = self._mobile_json_error_v2('配对二维码无效', 401, code='qr_code_invalid')
            else:
                entry = self._mobile_qr_codes[matched_key]
                if not hmac.compare_digest(str(entry.get('pairing_hash') or ''), current_pairing_hash):
                    self._mobile_qr_codes.pop(matched_key, None)
                    error_result = self._mobile_json_error_v2('配对二维码已随令牌轮换失效', 401, code='qr_code_invalid')
                elif entry.get('used') is True:
                    error_result = self._mobile_json_error_v2('该配对二维码已被使用，请重新生成', 409, code='qr_code_already_used')
                elif _safe_num(entry.get('expires_at')) <= now:
                    error_result = self._mobile_json_error_v2('配对二维码已过期，请重新生成', 410, code='qr_code_expired')
                else:
                    # Atomically claim this QR code before releasing the lock (strict anti-replay).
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
        logger.info('[RealityCompanion] Android 移动端已通过二维码完成配对: user=%s device=%s', configured_user, creds['device_id'])
        return (result, 200)

    # ------------------------------------------------------------------
    # aiohttp Token Extraction & Auth Helper
    # ------------------------------------------------------------------
    @staticmethod
    def _extract_explicit_aiohttp_token(aio_request: Any, *, allow_query_token: bool = True) -> str:
        """Extract explicit mobile auth token from headers or optional ``?token=`` query."""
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
        """Authenticate an aiohttp HTTP/WS request via header or optional ``?token=`` query."""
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

    # ------------------------------------------------------------------
    # Living Character Presence (`GET /companion/presence`) & `/events/ws`
    # ------------------------------------------------------------------
    async def _mobile_build_presence(self, user_id: str) -> dict[str, Any]:
        now = time.time()
        persona = self._mobile_persona_read(user_id)
        role_name = _clean_text(persona.get('bot_name'), 24) if isinstance(persona, dict) else ''
        mood = 'calm_warm'
        mood_label = '平静陪伴中'
        mood_emoji = '🌿'
        activity = ''
        short_quote = ''
        local_city = ''
        tz_name = _clean_text(getattr(self, 'environment_perception_timezone', ''), 80) or 'Asia/Shanghai'
        weather_out: dict[str, Any] = {
            'condition': 'unknown',
            'label': '',
            'icon': 'unknown',
            'temperature_c': None,
            'is_night': False,
        }
        source = 'defaults'

        try:
            api = self.v2_host_api()
            resolved = api.mobile_target_context(user_id) if api is not None and callable(getattr(api, 'mobile_target_context', None)) else None
            if isinstance(resolved, tuple) and len(resolved) == 3:
                _sess, application, context = resolved
                source = 'v2_state'
                role_state = getattr(application, 'role_state', None)
                if role_state is not None and callable(getattr(role_state, 'current_mood', None)):
                    mood_info = role_state.current_mood(context)
                    if isinstance(mood_info, dict):
                        mood = _clean_text(mood_info.get('mood') or mood, 32) or mood
                        mood_label = _clean_text(mood_info.get('label') or mood_label, 40) or mood_label
                        mood_emoji = _clean_text(mood_info.get('emoji') or mood_emoji, 8) or mood_emoji
        except Exception:
            pass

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

        user_city = ''
        with self._mobile_state_lock:
            stored_loc = self._mobile_locations.get(user_id)
            raw_loc = dict(stored_loc) if isinstance(stored_loc, dict) else None
        if isinstance(raw_loc, dict):
            received_at = _safe_num(raw_loc.get('received_at') or raw_loc.get('captured_at'))
            location_retention = (
                self._mobile_location_stale_retention()
                if callable(getattr(self, '_mobile_location_stale_retention', None))
                else self._mobile_location_ttl()
            )
            if received_at and now - received_at <= location_retention:
                amap = raw_loc.get('amap') if isinstance(raw_loc.get('amap'), dict) else {}
                user_city = _clean_text(amap.get('city') or amap.get('province'), 40)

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
            'room': None,
            'activity': activity,
            'short_quote': short_quote,
            'companion_coords': None,
            'user_city': user_city,
            'distance_km': None,
            'map_available': False,
            'world_mode': '',
            'world_name': '',
            'place_name': '',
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

    def _mobile_broadcast_event(self, user_id: str, event_type: str, data: dict[str, Any]) -> int:
        """Schedule non-blocking JSON event push to all active ``/events/ws`` clients of ``user_id``."""
        uid = _clean_text(user_id, 120)
        if not uid or self._mobile_runtime_stopped:
            return 0
        with self._mobile_state_lock:
            clients = list(self._mobile_event_ws_clients.get(uid, ()))
        if not clients:
            return 0
        payload = json.dumps({'type': event_type, 'data': data, 'server_time': time.time()}, ensure_ascii=False)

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
            self._mobile_event_ws_meta[id(ws)] = {'user_id': user_id, 'device_id': device_id, 'connected_at': time.time()}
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
                            presence = await self._mobile_build_presence(user_id)
                            await ws.send_json({'type': 'presence_update', 'data': presence})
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

    # ------------------------------------------------------------------
    # Moment Snap (`POST /moment`) — Owner-Private Direct Companion Upload
    # ------------------------------------------------------------------
    async def _mobile_moment_aiohttp_dispatch(self, aio_request: Any) -> Any:
        """Dedicated 6 MB dispatcher for ``POST /moment`` supporting JSON and multipart."""
        if web is None:
            raise RuntimeError('aiohttp 不可用')
        content_length = aio_request.content_length
        if content_length is not None and content_length > MOBILE_MOMENT_MAX_BODY_BYTES:
            return self._mobile_aiohttp_response(
                self._mobile_json_error_v2('此刻内容超过 6 MB 大小限制', 413, code='moment_too_large')
            )
        payload: dict[str, Any] = {}
        ctype = str(aio_request.content_type or '').lower()
        if ctype.startswith('multipart/'):
            try:
                reader = await aio_request.multipart()
                total_read = 0
                while True:
                    part = await reader.next()
                    if part is None:
                        break
                    name = str(part.name or '').strip()
                    if name in {'media', 'file'}:
                        chunks: list[bytes] = []
                        while True:
                            chunk = await part.read_chunk(64 * 1024)
                            if not chunk:
                                break
                            total_read += len(chunk)
                            if total_read > MOBILE_MOMENT_MAX_BODY_BYTES:
                                return self._mobile_aiohttp_response(
                                    self._mobile_json_error_v2('此刻附件超过大小限制', 413, code='moment_too_large')
                                )
                            chunks.append(chunk)
                        raw_bytes = b''.join(chunks)
                        payload['media_base64'] = base64.b64encode(raw_bytes).decode('ascii')
                        if not payload.get('mime_type') and part.headers.get('Content-Type'):
                            payload['mime_type'] = str(part.headers.get('Content-Type')).split(';', 1)[0].strip()
                    else:
                        text = await part.text()
                        total_read += len(text.encode('utf-8', errors='ignore'))
                        if total_read > MOBILE_MOMENT_MAX_BODY_BYTES:
                            return self._mobile_aiohttp_response(
                                self._mobile_json_error_v2('此刻内容超过大小限制', 413, code='moment_too_large')
                            )
                        if name == 'location':
                            try:
                                parsed_loc = json.loads(text)
                                if isinstance(parsed_loc, dict):
                                    payload['location'] = parsed_loc
                            except ValueError:
                                pass
                        elif name == 'duration_ms':
                            payload['duration_ms'] = _safe_num(text, 0)
                        elif name == 'captured_at':
                            payload['captured_at'] = _safe_num(text, time.time())
                        elif name:
                            payload[name] = text
            except Exception:
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('multipart 此刻请求格式无效', 400, code='moment_invalid_payload')
                )
        else:
            raw_body = await aio_request.read()
            if len(raw_body) > MOBILE_MOMENT_MAX_BODY_BYTES:
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('此刻内容超过 6 MB 大小限制', 413, code='moment_too_large')
                )
            try:
                candidate = json.loads(raw_body.decode('utf-8')) if raw_body else {}
            except Exception:
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('请求体必须是 JSON 对象', 400, code='moment_invalid_payload')
                )
            if not isinstance(candidate, dict):
                return self._mobile_aiohttp_response(
                    self._mobile_json_error_v2('请求体必须是 JSON 对象', 400, code='moment_invalid_payload')
                )
            payload = candidate

        from .mobile_gateway import _MobileRequestState, _mobile_request_state
        transport = getattr(aio_request, 'transport', None)
        socket_name = transport.get_extra_info('sockname') if transport is not None else None
        local_host = str(socket_name[0]) if isinstance(socket_name, tuple) and socket_name else ''
        state = _MobileRequestState(
            headers={str(k).lower(): str(v) for k, v in aio_request.headers.items()},
            host=local_host,
            remote_addr=str(aio_request.remote or ''),
            payload=payload,
        )
        ctx_tok = _mobile_request_state.set(state)
        try:
            result = await self.mobile_moment()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception('[RealityCompanion] 移动端此刻处理失败: %s', _clean_text(exc, 160))
            result = self._mobile_json_error_v2('此刻上传处理失败', 500, code='moment_failed')
        finally:
            _mobile_request_state.reset(ctx_tok)
        return self._mobile_aiohttp_response(result)

    async def mobile_moment(self) -> tuple[dict[str, Any], int]:
        """Accept an owner-private photo/voice/text moment snap directly into companion context."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        user_id = _clean_text(auth.get('user_id'), 120)

        kind = _clean_text(payload.get('kind'), 16).lower()
        if kind not in {'photo', 'voice', 'text'}:
            return self._mobile_json_error_v2('此刻类型必须是 photo、voice 或 text', 400, code='moment_invalid_kind')

        raw_caption = payload.get('caption')
        caption_clean = _sanitize_untrusted_text(raw_caption, MOBILE_MOMENT_MAX_CAPTION)
        weather_hint = _sanitize_untrusted_text(payload.get('weather_hint'), 60)
        duration_ms = int(max(0, min(600_000, _safe_num(payload.get('duration_ms'), 0))))

        mime_type = _clean_text(payload.get('mime_type'), 48).lower()
        media_bytes = b''
        if kind != 'text':
            allowed_mimes = MOBILE_MOMENT_PHOTO_MIMES if kind == 'photo' else MOBILE_MOMENT_VOICE_MIMES
            if mime_type not in allowed_mimes:
                return self._mobile_json_error_v2('不支持的媒体格式', 400, code='moment_invalid_mime')
            raw_b64 = payload.get('media_base64')
            if not isinstance(raw_b64, str) or not raw_b64.strip():
                return self._mobile_json_error_v2('缺少媒体内容', 400, code='moment_media_required')
            b64_text = raw_b64.strip()
            if b64_text.startswith('data:') and ',' in b64_text:
                b64_text = b64_text.split(',', 1)[1].strip()
            if len(b64_text) > int(MOBILE_MOMENT_MAX_MEDIA_BYTES * 1.45):
                return self._mobile_json_error_v2('媒体内容超过大小限制', 413, code='moment_too_large')
            try:
                media_bytes = base64.b64decode(b64_text, validate=True)
            except (binascii.Error, ValueError):
                return self._mobile_json_error_v2('媒体 Base64 编码无效', 400, code='moment_invalid_media')
            if not media_bytes:
                return self._mobile_json_error_v2('媒体内容为空', 400, code='moment_media_required')
            if len(media_bytes) > MOBILE_MOMENT_MAX_MEDIA_BYTES:
                return self._mobile_json_error_v2('媒体内容超过大小限制', 413, code='moment_too_large')
            if not _validate_moment_media_magic(mime_type, media_bytes):
                return self._mobile_json_error_v2('媒体文件内容与声明的格式不匹配', 400, code='moment_invalid_media')
        else:
            if not caption_clean:
                return self._mobile_json_error_v2('文字此刻不能为空', 400, code='moment_caption_required')

        now = time.time()
        captured_at = _safe_num(payload.get('captured_at'), now)
        if captured_at > 10_000_000_000:
            captured_at /= 1000.0
        if not math.isfinite(captured_at) or captured_at <= 0:
            captured_at = now

        loc_info: dict[str, Any] = {}
        raw_loc = payload.get('location')
        if isinstance(raw_loc, dict):
            lat = _safe_num(raw_loc.get('latitude', raw_loc.get('lat')), 999.0)
            lon = _safe_num(raw_loc.get('longitude', raw_loc.get('lng')), 999.0)
            if math.isfinite(lat) and math.isfinite(lon) and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                csys = self._normalize_mobile_coord_system(raw_loc.get('coord_system'))
                w_lat, w_lon = normalize_to_wgs84(lat, lon, csys)
                loc_info['latitude'] = round(w_lat, 6)
                loc_info['longitude'] = round(w_lon, 6)
                loc_info['coord_system'] = 'wgs84'
            loc_label = _sanitize_untrusted_text(raw_loc.get('label') or raw_loc.get('place_name'), 80)
            if loc_label:
                loc_info['label'] = loc_label
        else:
            raw_lat = payload.get('latitude', payload.get('lat'))
            raw_lon = payload.get('longitude', payload.get('lng'))
            if raw_lat is not None and raw_lon is not None:
                lat = _safe_num(raw_lat, 999.0)
                lon = _safe_num(raw_lon, 999.0)
                if math.isfinite(lat) and math.isfinite(lon) and -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                    csys = self._normalize_mobile_coord_system(payload.get('coord_system'))
                    w_lat, w_lon = normalize_to_wgs84(lat, lon, csys)
                    loc_info['latitude'] = round(w_lat, 6)
                    loc_info['longitude'] = round(w_lon, 6)
                    loc_info['coord_system'] = 'wgs84'
            loc_label = _sanitize_untrusted_text(payload.get('place_name') or payload.get('location_label'), 80)
            if loc_label:
                loc_info['label'] = loc_label

        moment_id = f"mom_{datetime.fromtimestamp(now, timezone.utc).strftime('%Y%m%d')}_{secrets.token_hex(4)}"

        photo_file_path = ''
        if kind == 'photo' and media_bytes:
            ext_map = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}
            ext = ext_map.get(mime_type, 'jpg')
            base_dir = getattr(self, 'data_dir', None)
            if base_dir is not None:
                try:
                    moments_dir = Path(base_dir) / 'mobile_moments'
                    moments_dir.mkdir(parents=True, exist_ok=True)
                    dest = moments_dir / f'{moment_id}.{ext}'
                    dest.write_bytes(media_bytes)
                    photo_file_path = str(dest)
                    existing_files = sorted(
                        (p for p in moments_dir.iterdir() if p.is_file()),
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )
                    for stale_file in existing_files[64:]:
                        try:
                            stale_file.unlink()
                        except OSError:
                            pass
                except Exception as exc:
                    logger.debug('[RealityCompanion] 此刻照片落盘降级: %s', type(exc).__name__)
        explicit_photo_url = _clean_text(payload.get('photo_url') or payload.get('image_url'), 320)

        record: dict[str, Any] = {
            'moment_id': moment_id,
            'user_id': user_id,
            'kind': kind,
            'caption': caption_clean,
            'mime_type': mime_type,
            'media_bytes_len': len(media_bytes),
            'duration_ms': duration_ms,
            'weather_hint': weather_hint,
            'location': loc_info,
            'captured_at': captured_at,
            'received_at': now,
            'scope': 'owner_private_only',
            'strip_in_group': True,
        }
        if photo_file_path:
            record['photo_path'] = photo_file_path
        if explicit_photo_url:
            record['photo_url'] = explicit_photo_url

        with self._mobile_state_lock:
            items = self._mobile_moments.setdefault(user_id, [])
            items.insert(0, record)
            del items[MOBILE_MOMENT_MAX_PER_USER:]

        delivered_to_chat = True
        kind_zh = {'photo': '照片', 'voice': '语音便签', 'text': '此刻动态'}[kind]
        summary_parts = [f'[手机此刻 · {kind_zh}]']
        if caption_clean:
            summary_parts.append(caption_clean)
        if loc_info.get('label'):
            summary_parts.append(f"地点：{loc_info['label']}")
        if weather_hint:
            summary_parts.append(f'天气：{weather_hint}')
        summary_text = ' · '.join(summary_parts)

        api = self.v2_host_api() if callable(getattr(self, 'v2_host_api', None)) else None
        recorder = getattr(api, 'record_reality_touch_output', None) if api is not None else None
        if callable(recorder):
            try:
                rec_res = recorder(user_id, summary_text, source='mobile_moment', delivered_at=now, operation_key=moment_id)
                if inspect.isawaitable(rec_res):
                    rec_res = await rec_res
                if isinstance(rec_res, dict) and 'recorded' in rec_res:
                    delivered_to_chat = bool(rec_res.get('recorded'))
            except Exception as exc:
                logger.debug('[RealityCompanion] 此刻回写私聊上下文降级: %s', type(exc).__name__)
                delivered_to_chat = True

        resp_data: dict[str, Any] = {
            'moment_id': moment_id,
            'kind': kind,
            'delivered_to_chat': delivered_to_chat,
            'pinned_to_map': False,
            'received_at': now,
        }
        if photo_file_path:
            resp_data['photo_path'] = photo_file_path
        if explicit_photo_url:
            resp_data['photo_url'] = explicit_photo_url
        return ({'ok': True, 'data': resp_data}, 200)

    def _mobile_moments_snapshot(self, user_id: str, *, prompt_safe: bool = False) -> list[dict[str, Any]]:
        """Return bounded owner-private moments (NEVER exposed to group scope)."""
        uid = _clean_text(user_id, 120)
        if not uid:
            return []
        now = time.time()
        with self._mobile_state_lock:
            items = list(self._mobile_moments.get(uid) or ())
        out: list[dict[str, Any]] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            received_at = _safe_num(entry.get('received_at'))
            if not received_at or now - received_at > MOBILE_MOMENT_TTL_SECONDS:
                continue
            loc = entry.get('location') if isinstance(entry.get('location'), dict) else {}
            projected: dict[str, Any] = {
                'moment_id': _clean_text(entry.get('moment_id'), 64),
                'kind': _clean_text(entry.get('kind'), 16),
                'caption': _sanitize_untrusted_text(entry.get('caption'), MOBILE_MOMENT_MAX_CAPTION),
                'weather_hint': _sanitize_untrusted_text(entry.get('weather_hint'), 60),
                'location_label': _sanitize_untrusted_text(loc.get('label'), 80),
                'captured_at': _safe_num(entry.get('captured_at'), received_at),
                'age_seconds': max(0, int(now - received_at)),
                'privacy': 'private_only',
            }
            if not prompt_safe and loc:
                projected['location'] = dict(loc)
            out.append(projected)
        return out

    # ------------------------------------------------------------------
    # Life-Signal Bus (companion.life-signal.v1 / companion.life-signals.v1)
    # ------------------------------------------------------------------
    def _mobile_life_signal_store(self) -> LifeSignalStore:
        store = getattr(self, '_mobile_life_signals', None)
        if not isinstance(store, LifeSignalStore):
            store = LifeSignalStore()
            self._mobile_life_signals = store
        return store

    def mobile_proactive_travel_mode(self, user_id: str = '') -> str:
        """Return effective proactive travel mode (default: ``minimal_quiet``)."""
        cfg_default = DEFAULT_PROACTIVE_TRAVEL_MODE
        cfg_str = getattr(self, '_cfg_str', None)
        if callable(cfg_str):
            raw_cfg = cfg_str('mobile.proactive_travel_mode', DEFAULT_PROACTIVE_TRAVEL_MODE)
            cfg_default = normalize_proactive_travel_mode(raw_cfg, default=DEFAULT_PROACTIVE_TRAVEL_MODE)
        uid = _clean_text(user_id, 120)
        if not uid:
            return cfg_default
        return self._mobile_life_signal_store().get_proactive_travel_mode(uid, default=cfg_default)

    def mobile_active_trip_plan(self, user_id: str = '') -> dict[str, Any] | None:
        """Return a copy of the active trip plan for *user_id*, or None."""
        uid = _clean_text(user_id, 120)
        if not uid or not hasattr(self, '_mobile_trip_plans'):
            return None
        with self._mobile_state_lock:
            plan = self._mobile_trip_plans.get(uid)
            return dict(plan) if isinstance(plan, dict) else None

    def is_car_bluetooth_active(self, user_id: str, *, now: float | None = None) -> bool:
        return self._mobile_life_signal_store().is_car_bluetooth_active(user_id, now=now)

    def enqueue_car_quiet_travel_event(self, user_id: str, event: dict[str, Any], *, now: float | None = None) -> bool:
        return self._mobile_life_signal_store().enqueue_car_quiet_message(user_id, event, now=now)

    def _mobile_life_signals_snapshot(self, user_id: str, *, now: float | None = None) -> dict[str, Any]:
        uid = _clean_text(user_id, 120)
        if not uid:
            return {'available': False, 'active_count': 0, 'cards': [], 'system_context': None}
        snap = self._mobile_life_signal_store().active_snapshot(uid, now=now)
        if 'proactive_travel_mode' not in snap or not snap['proactive_travel_mode']:
            snap['proactive_travel_mode'] = self.mobile_proactive_travel_mode(uid)
        return snap

    async def _notify_v2_phone_weather_alert(self, user_id: str, alert_card: dict[str, Any]) -> None:
        try:
            getter = getattr(self, 'v2_host_api', None)
            api = getter() if callable(getter) else None
            notifier = getattr(api, 'notify_mobile_weather_alert', None) if api is not None else None
            if not callable(notifier):
                return
            res = notifier(user_id, dict(alert_card))
            if inspect.isawaitable(res):
                await res
        except Exception as exc:
            logger.debug('[RealityCompanion] 手机极端天气预警转发降级: %s', _clean_text(exc, 160))

    def _schedule_v2_phone_weather_alert(self, user_id: str, alert_card: dict[str, Any]) -> None:
        uid = _clean_text(user_id, 120)
        if not uid or getattr(self, '_mobile_runtime_stopped', False):
            return
        task_key = f"{uid}:{_clean_text(alert_card.get('card_key') or alert_card.get('weather_alert_type'), 80)}"
        try:
            creator = getattr(self, '_create_lifecycle_background_task', None)
            coro = self._notify_v2_phone_weather_alert(uid, dict(alert_card))
            task = creator(coro, label='mobile_weather_alert_route') if callable(creator) else asyncio.create_task(coro)
        except RuntimeError:
            return
        tasks_map = getattr(self, '_mobile_weather_alert_tasks', None)
        if isinstance(tasks_map, dict):
            tasks_map[task_key] = task

            def _done(done: asyncio.Task) -> None:
                if tasks_map.get(task_key) is done:
                    tasks_map.pop(task_key, None)
                if not done.cancelled():
                    done.exception()
            task.add_done_callback(_done)

    def _ingest_life_signals_for_user(
        self,
        user_id: str,
        payload: dict[str, Any],
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        now_ts = float(now if now is not None else time.time())
        store = self._mobile_life_signal_store()
        res = store.ingest_batch(user_id, payload, now=now_ts)
        if not res.get('accepted'):
            return res

        auto_plans = res.get('auto_trip_plans') or []
        if auto_plans and hasattr(self, '_mobile_trip_plans'):
            with self._mobile_state_lock:
                for plan in auto_plans:
                    existing = self._mobile_trip_plans.get(user_id)
                    if isinstance(existing, dict) and existing.get('plan_id') == plan.get('plan_id'):
                        merged = dict(existing)
                        merged.update(plan)
                        self._mobile_trip_plans[user_id] = merged
                    else:
                        self._mobile_trip_plans[user_id] = dict(plan)
            saver = getattr(self, '_mobile_save_persisted_state', None)
            if callable(saver):
                try:
                    saver()
                except Exception:
                    pass

        weather_alerts = res.get('weather_alerts') or []
        for alert_card in weather_alerts:
            self._schedule_v2_phone_weather_alert(user_id, alert_card)
        cleared_weather_alerts = res.get('cleared_weather_alerts') or []
        for cleared_card in cleared_weather_alerts:
            self._schedule_v2_phone_weather_alert(user_id, cleared_card)

        queued_to_flush = res.get('queued_to_flush') or []
        if res.get('car_bt_disconnected') and queued_to_flush:
            scheduler = getattr(self, '_schedule_v2_travel_event', None)
            if callable(scheduler):
                for queued_event in queued_to_flush:
                    if isinstance(queued_event, dict):
                        replay = dict(queued_event)
                        replay['_flushed_from_car_queue'] = True
                        scheduler(user_id, replay)

        return res

    async def mobile_life_signals(self) -> tuple[dict[str, Any], int]:
        """Accept structured ``companion.life-signal.v1`` cards & native system signals."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        payload = await self._mobile_request_payload()
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        if not isinstance(payload, dict):
            return self._mobile_json_error_v2('生活感知信号请求体必须是 JSON 对象', 400, code='invalid_payload')
        schema = _clean_text(payload.get('schema'), 64)
        if schema and schema not in LIFE_SIGNAL_ACCEPTED_SCHEMAS:
            return self._mobile_json_error_v2('不支持的生活感知协议版本', 400, code='unsupported_schema')
        user_id = _clean_text(auth.get('user_id'), 120)
        res = self._ingest_life_signals_for_user(user_id, payload)
        return ({
            'ok': True,
            'data': {
                'accepted': bool(res.get('accepted')),
                'count': int(res.get('count') or 0),
                'active_count': int(res.get('active_count') or 0),
                'removed_count': int(res.get('removed_count') or 0),
                'detail_level': res.get('detail_level'),
                'proactive_travel_mode': res.get('proactive_travel_mode'),
                'car_bluetooth_connected': bool(res.get('car_bluetooth_connected')),
                'auto_trip_plans_synced': len(res.get('auto_trip_plans') or ()),
                'weather_alerts_routed': len(res.get('weather_alerts') or ()),
                'car_quiet_flushed': len(res.get('queued_to_flush') or ()),
            },
        }, 200)

    async def mobile_get_life_signals(self) -> tuple[dict[str, Any], int]:
        """Return currently active non-expired life signals for the paired owner."""
        auth = self._mobile_authorize()
        if not auth:
            return self._mobile_json_error_v2('未授权的移动端请求', 401, code='unauthorized')
        user_id = _clean_text(auth.get('user_id'), 120)
        return ({'ok': True, 'data': self._mobile_life_signals_snapshot(user_id)}, 200)

    async def mobile_life_signals_dispatch(self) -> tuple[dict[str, Any], int]:
        """Dispatch GET/POST life-signal requests cleanly for the Quart fallback API."""
        try:
            from quart import request as quart_request
        except Exception:
            quart_request = None
        method = str(getattr(quart_request, 'method', 'POST') or 'POST').upper() if quart_request is not None else 'POST'
        if method == 'GET':
            return await self.mobile_get_life_signals()
        return await self.mobile_life_signals()

    # ------------------------------------------------------------------
    # Transparent Location Prompt Preview Helper
    # ------------------------------------------------------------------
    def _mobile_effective_prompt_preview(self, item: dict[str, Any], *, precision: str | None = None) -> str:
        """Render the exact sanitized address string injected into prompts under active precision."""
        if not isinstance(item, dict):
            return ''
        tier = normalize_address_precision(
            precision if precision is not None else (
                self._mobile_location_address_precision()
                if callable(getattr(self, '_mobile_location_address_precision', None))
                else 'district'
            )
        )
        place = item.get('place') if isinstance(item.get('place'), dict) else {}
        matched_name = _clean_text(place.get('name'), 40) if place.get('matched') else ''
        amap = item.get('amap') if isinstance(item.get('amap'), dict) else {}
        projected = project_amap_for_precision(amap, tier) if amap else {}
        addr_text = ''
        if tier == 'precise':
            addr_text = _clean_text(
                projected.get('precise_label') or projected.get('formatted_address')
                or projected.get('street_label') or projected.get('area_label'),
                180,
            )
            poi = _clean_text(projected.get('poi'), 80)
            if addr_text and poi and poi not in addr_text:
                addr_text = f'{addr_text}（附近：{poi}）'
        elif tier == 'street':
            addr_text = _clean_text(projected.get('street_label') or projected.get('area_label'), 120)
        else:
            addr_text = _clean_text(projected.get('area_label'), 100)

        parts: list[str] = []
        if matched_name:
            parts.append(matched_name)
        if addr_text and addr_text != matched_name:
            parts.append(addr_text)
        note = sanitize_activity_note(item.get('label'), require_prefix=True)
        if not parts and note:
            parts.append(note)
        return ' · '.join(parts)


def _number_or_zero(value: Any) -> float:
    return _safe_num(value, 0.0)


__all__ = [
    'MOBILE_API_VERSION_V2',
    'MOBILE_EVENTS_WS_MAX_PER_USER',
    'MOBILE_KNOWN_APP_EXACT',
    'MOBILE_KNOWN_APP_PREFIXES',
    'MOBILE_LABEL_BLOCKLIST',
    'MOBILE_MIN_SUPPORTED_API_VERSION',
    'MOBILE_MOMENT_MAX_BODY_BYTES',
    'MOBILE_MOMENT_MAX_CAPTION',
    'MOBILE_MOMENT_MAX_MEDIA_BYTES',
    'MOBILE_MOMENT_PHOTO_MIMES',
    'MOBILE_MOMENT_VOICE_MIMES',
    'MOBILE_QR_DEFAULT_TTL_SECONDS',
    'MOBILE_QR_MAX_TTL_SECONDS',
    'MOBILE_QR_MIN_TTL_SECONDS',
    'MOBILE_REFRESH_TOKEN_TTL_SECONDS',
    'MOBILE_ROUTINE_SIGNALS',
    'MOBILE_STATE_SCHEMA_VERSION_V2',
    'MobileGatewayV2Mixin',
    'build_mobile_gateway_suggestions',
    'classify_mobile_app',
]
