"""Native mobile gateway avatar resolution, validation, caching, and HTTP negotiation.

Resolution precedence for an authenticated mobile session:
  P1: Current active role's local profile avatar (`role.profile.avatar_data_url`)
      via `astrbot_host.public_avatar`, supporting safe raster JPEG/PNG/WEBP only.
  P2: Current session's exact OneBot/personal-QQ `bot_id`/`account_id` bot avatar
      (strictly whitelisted personal-QQ protocols only, never cross-bot in multi-bot
      hosts, never SVG placeholders, and never QQ's unset default gray silhouette).
  P3: None -> callers emit empty `avatar_url` in JSON endpoints and `404` with
      `X-Avatar-Placeholder: 1` on `GET`/`HEAD /avatar`.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import inspect
import io
import math
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import (
    HTTPDefaultErrorHandler,
    HTTPErrorProcessor,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    Request as UrlRequest,
    UnknownHandler,
)
import uuid

from PIL import Image, UnidentifiedImageError

from astrbot.api import logger
from astrbot_host import public_avatar as public_avatar_module
from astrbot_host.public_avatar import detect_raster_mime
from companion_v2.foundation.subprocess_kit import atomic_replace_win_safe, unlink_win_safe

try:
    from aiohttp import web
except Exception:
    web = None


MAX_MOBILE_AVATAR_BYTES = 2 * 1024 * 1024
MAX_MOBILE_AVATAR_PIXELS = 4096 * 4096
QQ_AVATAR_CACHE_TTL_SECONDS = 7 * 86400
QQ_AVATAR_NEGATIVE_TTL_SECONDS = 300.0
QQ_AVATAR_PLACEHOLDER_TTL_SECONDS = 3600.0
QQ_AVATAR_DOWNLOAD_TIMEOUT_SECONDS = 4.0
_MAX_CACHE_ENTRIES = 64
_MAX_QQ_REDIRECTS = 2

_QQ_ID_RE = re.compile(r"[1-9]\d{4,14}")
_PERSONAL_QQ_PROTOCOLS = frozenset({
    "aiocqhttp",
    "onebot",
    "onebot_v11",
    "onebot11",
    "napcat",
    "llonebot",
    "lagrange",
    "gocq",
    "gocqhttp",
    "chronocat",
})
_ALLOWED_QQ_AVATAR_HOSTS = frozenset({
    "q.qlogo.cn",
    "q1.qlogo.cn",
    "q2.qlogo.cn",
    "q3.qlogo.cn",
    "q4.qlogo.cn",
    "thirdqq.qlogo.cn",
})
_ALLOWED_DATA_URL_MIMES: dict[str, str] = {
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/png": "image/png",
    "image/webp": "image/webp",
}
_KNOWN_QQ_PLACEHOLDER_SHA256: frozenset[str] = frozenset()
_AVATAR_VARY_HEADER = "Authorization, X-Companion-Mobile-Token, Cookie"


def _clean_text(value: Any, limit: int = 160) -> str:
    return " ".join(str(value or "").replace("\x00", " ").split())[:limit]


@dataclass(frozen=True, slots=True)
class ResolvedMobileAvatar:
    """Validated raster avatar bound to one authenticated `(account_id, role_id)` scope."""

    content: bytes
    content_type: str
    version: str
    source: str
    scope_key: str

    @property
    def short_version(self) -> str:
        return self.version[:12]

    @property
    def etag(self) -> str:
        return f'"{self.version[:32]}"'

    @property
    def avatar_url(self) -> str:
        return f"/avatar?v={self.short_version}"


@dataclass(frozen=True, slots=True)
class _SessionAvatarIdentity:
    user_id: str
    account_id: str
    role_id: str
    bot_id: str
    protocol: str
    context_key: str
    exact_qq_id: str
    runtime: Any
    context: Any

    @property
    def scope_key(self) -> str:
        return f"{self.user_id}|{self.account_id}|{self.role_id}|{self.bot_id}|{self.context_key}"

    @property
    def is_personal_qq_protocol(self) -> bool:
        return self.protocol in _PERSONAL_QQ_PROTOCOLS


def validate_raster_avatar_bytes(
    raw: bytes,
    *,
    expected_mime: str | None = None,
    max_bytes: int = MAX_MOBILE_AVATAR_BYTES,
) -> tuple[bytes, str] | None:
    """Verify real raster JPEG/PNG/WEBP magic bytes, bounds, and Pillow decodability."""
    if not isinstance(raw, (bytes, bytearray)) or not raw or len(raw) > max_bytes:
        return None
    data = bytes(raw)
    detected = detect_raster_mime(data)
    if detected is None:
        return None
    canonical_mime, pillow_format = detected
    if expected_mime is not None and canonical_mime != expected_mime:
        return None
    try:
        with Image.open(io.BytesIO(data), formats=(pillow_format,)) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_MOBILE_AVATAR_PIXELS:
                return None
            image.load()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return None
    return data, canonical_mime


def decode_mobile_avatar_data_url(
    data_url: object,
    *,
    max_bytes: int = MAX_MOBILE_AVATAR_BYTES,
) -> tuple[bytes, str] | None:
    """Decode and validate a JPEG/PNG/WEBP base64 data URL; strictly reject SVG and spoofs."""
    if type(data_url) is not str or not data_url.startswith("data:"):
        return None
    header, separator, encoded = data_url.partition(",")
    if not separator or not header.lower().endswith(";base64"):
        return None
    declared = header[5:-7].strip().lower()
    expected_mime = _ALLOWED_DATA_URL_MIMES.get(declared)
    if expected_mime is None:
        return None
    max_b64_chars = ((max_bytes + 2) // 3) * 4
    if not encoded or len(encoded) > max_b64_chars:
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None
    return validate_raster_avatar_bytes(raw, expected_mime=expected_mime, max_bytes=max_bytes)


def is_qq_default_gray_avatar(
    raw: bytes,
    *,
    known_placeholder_hashes: frozenset[str] = _KNOWN_QQ_PLACEHOLDER_SHA256,
) -> bool:
    """Detect QQ's unset default gray silhouette or solid-gray placeholder image.

    Applied exclusively to P2 automatic QQ bot avatars (never to user-uploaded P1
    role avatars). Preserves colorful photos, tonally rich grayscale portraits,
    and high-contrast black-and-white line art / minimalist icons.
    """
    if not raw or len(raw) > MAX_MOBILE_AVATAR_BYTES:
        return True
    if known_placeholder_hashes and hashlib.sha256(raw).hexdigest() in known_placeholder_hashes:
        return True
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_MOBILE_AVATAR_PIXELS:
                return True
            if getattr(image, "format", None) == "JPEG":
                image.draft("RGB", (64, 64))
            image.thumbnail((64, 64), Image.Resampling.BILINEAR)
            thumb = image.convert("RGB")
            buf = thumb.tobytes()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        return True
    total = len(buf) // 3
    if total == 0:
        return True

    achromatic = 0
    dark_pixels = 0
    luma_sum = 0.0
    luma_sq_sum = 0.0
    bins = [0] * 16
    for idx in range(0, total * 3, 3):
        r = buf[idx]
        g = buf[idx + 1]
        b = buf[idx + 2]
        if max(r, g, b) - min(r, g, b) <= 8:
            achromatic += 1
        y = (r + g + b) / 3.0
        if y < 96.0:
            dark_pixels += 1
        luma_sum += y
        luma_sq_sum += y * y
        bins[min(15, int(y) // 16)] += 1

    if achromatic / total < 0.985:
        return False

    mean = luma_sum / total
    variance = max(0.0, (luma_sq_sum / total) - (mean * mean))
    std = math.sqrt(variance)

    # Pure or near-uniform gray blank image.
    if std <= 4.0 and 40.0 <= mean <= 245.0:
        return True

    # Low-contrast mid/light-gray silhouette (QQ unset default avatar):
    # strictly excludes dark line art / high-contrast B&W icons via dark-pixel
    # ceiling, std ceiling, and top-2 bin lightness floor.
    dark_ratio = dark_pixels / total
    if dark_ratio > 0.01 or std > 42.0:
        return False
    ranked_bins = sorted(enumerate(bins), key=lambda item: item[1], reverse=True)
    top1_idx, top1_cnt = ranked_bins[0]
    top2_idx, top2_cnt = ranked_bins[1]
    top2_share = (top1_cnt + top2_cnt) / total
    active_bins = sum(1 for count in bins if count / total >= 0.01)
    return (
        top2_share >= 0.88
        and active_bins <= 4
        and 120.0 <= mean <= 245.0
        and top1_idx >= 7
        and top2_idx >= 7
    )


def etag_matches_if_none_match(if_none_match: str, etag: str) -> bool:
    """Evaluate RFC 9110 weak ETag comparison against an `If-None-Match` header."""
    header = str(if_none_match or "").strip()
    if not header or not etag:
        return False
    if header == "*":
        return True
    target = etag.strip()
    if target.startswith("W/"):
        target = target[2:].strip()
    for candidate in header.split(","):
        token = candidate.strip()
        if token == "*":
            return True
        if token.startswith("W/"):
            token = token[2:].strip()
        if token == target:
            return True
    return False


def _resolve_platform_protocol(session: Any, context: Any) -> str:
    """Read the authoritative adapter protocol name, falling back to `scope.platform`."""
    scope = getattr(context, "scope", None)
    bridge = getattr(session, "bridge", None)
    platform_name_fn = getattr(bridge, "platform_name", None) if bridge is not None else None
    if callable(platform_name_fn) and scope is not None:
        try:
            resolved = _clean_text(platform_name_fn(scope), 64).lower()
            if resolved:
                return resolved
        except Exception:
            pass
    return _clean_text(getattr(scope, "platform", ""), 64).lower()


def _extract_qq_id_from_scope(protocol: str, account_id: str, bot_id: str) -> str:
    """Extract a personal QQ number strictly for whitelisted OneBot/personal-QQ protocols."""
    if protocol not in _PERSONAL_QQ_PROTOCOLS:
        return ""
    if _QQ_ID_RE.fullmatch(account_id):
        return account_id
    if _QQ_ID_RE.fullmatch(bot_id):
        return bot_id
    if ":" in bot_id:
        tail = bot_id.rsplit(":", 1)[-1].strip()
        if _QQ_ID_RE.fullmatch(tail):
            return tail
    return ""


def _validate_qq_avatar_url(url: str) -> bool:
    try:
        parsed = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme.lower() == "https"
        and parsed.username is None
        and parsed.password is None
        and parsed.port in (None, 443)
        and host in _ALLOWED_QQ_AVATAR_HOSTS
    )


class _RestrictedQQRedirectHandler(HTTPRedirectHandler):
    """Allow at most `_MAX_QQ_REDIRECTS` HTTPS redirects strictly within `*.qlogo.cn`."""

    max_redirections = _MAX_QQ_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved_url = urljoin(req.full_url, str(newurl or "").strip())
        if not _validate_qq_avatar_url(resolved_url):
            raise URLError("disallowed_qq_avatar_redirect")
        return super().redirect_request(req, fp, code, msg, headers, resolved_url)


def _build_qq_avatar_opener() -> OpenerDirector:
    """Construct an opener locked to HTTPS without Proxy/File/FTP/HTTP handlers."""
    opener = OpenerDirector()
    opener.add_handler(HTTPSHandler())
    opener.add_handler(_RestrictedQQRedirectHandler())
    opener.add_handler(HTTPErrorProcessor())
    opener.add_handler(HTTPDefaultErrorHandler())
    opener.add_handler(UnknownHandler())
    return opener


def _download_qq_avatar_bytes(qq_id: str) -> tuple[bytes, bool]:
    """Fetch QQ avatar bytes over locked HTTPS. Returns ``(bytes, explicit_placeholder)``."""
    if type(qq_id) is not str or not _QQ_ID_RE.fullmatch(qq_id):
        return b"", False
    target_url = f"https://q1.qlogo.cn/g?b=qq&nk={qq_id}&s=640"
    if not _validate_qq_avatar_url(target_url):
        return b"", False
    req = UrlRequest(
        target_url,
        headers={"User-Agent": "AstrBot-MobileGateway/2.0"},
    )
    opener = _build_qq_avatar_opener()
    with opener.open(req, timeout=QQ_AVATAR_DOWNLOAD_TIMEOUT_SECONDS) as resp:
        final_url = getattr(resp, "geturl", lambda: target_url)()
        if final_url and not _validate_qq_avatar_url(str(final_url)):
            return b"", False
        if str(resp.headers.get("X-Avatar-Placeholder") or "").strip() == "1":
            return b"", True
        content_type = str(resp.headers.get("Content-Type") or "").lower()
        if "svg" in content_type or ("image/" not in content_type and "octet-stream" not in content_type):
            return b"", False
        data = resp.read(MAX_MOBILE_AVATAR_BYTES + 1)
        if not data or len(data) > MAX_MOBILE_AVATAR_BYTES:
            return b"", False
        return data, False


class MobileAvatarResolver:
    """Thread-safe, scope-isolated avatar resolver for the `:6322` mobile gateway."""

    def __init__(self, gateway: Any):
        self._gateway = gateway
        self._lock = threading.RLock()
        self._data_url_cache: OrderedDict[tuple[str, str], ResolvedMobileAvatar | None] = OrderedDict()
        self._file_cache: OrderedDict[tuple[str, str, int, int], tuple[ResolvedMobileAvatar | None, bool]] = OrderedDict()
        self._qq_negative_cache: dict[str, float] = {}
        self._qq_inflight: dict[str, asyncio.Future[tuple[bytes, str] | None]] = {}

    def clear(self) -> None:
        with self._lock:
            self._data_url_cache.clear()
            self._file_cache.clear()
            self._qq_negative_cache.clear()
            self._qq_inflight.clear()

    def _lru_get(self, store: OrderedDict[Any, Any], key: Any) -> tuple[bool, Any]:
        with self._lock:
            if key not in store:
                return False, None
            store.move_to_end(key)
            return True, store[key]

    def _lru_put(self, store: OrderedDict[Any, Any], key: Any, value: Any) -> None:
        with self._lock:
            store[key] = value
            store.move_to_end(key)
            while len(store) > _MAX_CACHE_ENTRIES:
                store.popitem(last=False)

    def _qq_is_negatively_cached(self, qq_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            expires = self._qq_negative_cache.get(qq_id)
            if expires is None:
                return False
            if now >= expires:
                self._qq_negative_cache.pop(qq_id, None)
                return False
            return True

    def _mark_qq_negative(self, qq_id: str, ttl: float) -> None:
        with self._lock:
            if len(self._qq_negative_cache) >= _MAX_CACHE_ENTRIES:
                oldest_key = next(iter(self._qq_negative_cache))
                self._qq_negative_cache.pop(oldest_key, None)
            self._qq_negative_cache[qq_id] = time.monotonic() + ttl

    def _resolve_identity(
        self,
        user_id: str,
        *,
        auth: dict[str, Any] | None = None,
    ) -> _SessionAvatarIdentity | None:
        uid = _clean_text(user_id, 120)
        if not uid:
            return None
        getter = getattr(self._gateway, "v2_host_api", None)
        api = getter() if callable(getter) else None
        target_fn = getattr(api, "mobile_target_context", None) if api is not None else None
        if not callable(target_fn):
            return None
        try:
            resolved = target_fn(uid)
        except Exception:
            return None
        if not isinstance(resolved, tuple) or len(resolved) != 3:
            return None
        session, application, context = resolved
        if context is None:
            return None

        context_key = _clean_text(getattr(context, "key", ""), 160)
        if isinstance(auth, dict):
            expected_ctx = _clean_text(auth.get("snapshot_context_key"), 160)
            if expected_ctx and expected_ctx != context_key:
                return None

        scope = getattr(context, "scope", None)
        role_binding = getattr(context, "role_binding", None)
        role = getattr(role_binding, "role", None)
        role_id = _clean_text(getattr(role, "subject_id", ""), 160)
        account_id = _clean_text(getattr(scope, "account_id", ""), 160)
        bot_id = _clean_text(getattr(scope, "bot_id", ""), 160)
        protocol = _resolve_platform_protocol(session, context)

        controller = getattr(self._gateway, "controller", None)
        if controller is None and api is not None:
            controller = getattr(api, "controller", None)
        runtime = getattr(application, "runtime", None) or (
            getattr(controller, "runtime", None) if controller is not None else None
        )
        exact_qq_id = _extract_qq_id_from_scope(protocol, account_id, bot_id)
        return _SessionAvatarIdentity(
            user_id=uid,
            account_id=account_id,
            role_id=role_id,
            bot_id=bot_id,
            protocol=protocol,
            context_key=context_key,
            exact_qq_id=exact_qq_id,
            runtime=runtime,
            context=context,
        )

    def _resolve_p1_sync(self, ident: _SessionAvatarIdentity) -> ResolvedMobileAvatar | None:
        if ident.runtime is None or ident.context is None:
            return None
        try:
            payload = public_avatar_module.public_avatar(ident.runtime, ident.context)
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        data_url = payload.get("avatar_data_url")
        if type(data_url) is not str or not data_url:
            return None
        cache_key = (ident.scope_key, hashlib.sha256(data_url.encode("utf-8", "ignore")).hexdigest())
        hit, cached = self._lru_get(self._data_url_cache, cache_key)
        if hit:
            return cached
        decoded = decode_mobile_avatar_data_url(data_url, max_bytes=MAX_MOBILE_AVATAR_BYTES)
        if decoded is None:
            self._lru_put(self._data_url_cache, cache_key, None)
            return None
        raw, mime = decoded
        version = hashlib.sha256(raw).hexdigest()
        resolved = ResolvedMobileAvatar(
            content=raw,
            content_type=mime,
            version=version,
            source="role_profile",
            scope_key=ident.scope_key,
        )
        self._lru_put(self._data_url_cache, cache_key, resolved)
        return resolved

    def _load_validated_bot_file_sync(
        self,
        path: Path,
        *,
        scope_key: str,
        check_qq_gray: bool,
        require_fresh_ttl: float | None = None,
    ) -> tuple[ResolvedMobileAvatar | None, bool]:
        try:
            if not isinstance(path, Path):
                path = Path(path)
            if path.suffix.lower() == ".svg" or path.name.lower() == "default-avatar.svg":
                return None, False
            if not path.is_file() or path.is_symlink():
                return None, False
            stat = path.stat()
            if stat.st_size <= 0 or stat.st_size > MAX_MOBILE_AVATAR_BYTES:
                return None, False
            if require_fresh_ttl is not None and (time.time() - stat.st_mtime) >= require_fresh_ttl:
                return None, False
            cache_key = (scope_key, str(path), stat.st_mtime_ns, stat.st_size)
            hit, cached = self._lru_get(self._file_cache, cache_key)
            if hit:
                return cached
            raw = path.read_bytes()
        except OSError:
            return None, False

        validated = validate_raster_avatar_bytes(raw, max_bytes=MAX_MOBILE_AVATAR_BYTES)
        if validated is None:
            result = (None, False)
            self._lru_put(self._file_cache, cache_key, result)
            return result
        data, mime = validated
        if check_qq_gray and is_qq_default_gray_avatar(data):
            result = (None, True)
            self._lru_put(self._file_cache, cache_key, result)
            return result
        resolved = ResolvedMobileAvatar(
            content=data,
            content_type=mime,
            version=hashlib.sha256(data).hexdigest(),
            source="bot_avatar",
            scope_key=scope_key,
        )
        result = (resolved, False)
        self._lru_put(self._file_cache, cache_key, result)
        return result

    def _gateway_avatar_cache_path(self, qq_id: str) -> Path | None:
        data_dir = getattr(self._gateway, "data_dir", None)
        if data_dir is None:
            return None
        return Path(data_dir) / "avatar_cache" / f"qq-{qq_id}.jpg"

    def _save_qq_cache_file_sync(self, target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp.write_bytes(data)
            atomic_replace_win_safe(temp, target)
        finally:
            unlink_win_safe(temp, ignore_errors=True)

    def _check_local_qq_caches_sync(
        self,
        qq_id: str,
        *,
        scope_key: str,
        together: Any,
    ) -> tuple[ResolvedMobileAvatar | None, bool]:
        cache_candidates: list[Path] = []
        together_cache_dir = getattr(together, "_avatar_cache_dir", None) if together is not None else None
        if together_cache_dir is not None:
            cache_candidates.append(Path(together_cache_dir) / f"qq-{qq_id}.jpg")
        gw_cache_path = self._gateway_avatar_cache_path(qq_id)
        if gw_cache_path is not None and gw_cache_path not in cache_candidates:
            cache_candidates.append(gw_cache_path)
        for candidate_path in cache_candidates:
            resolved, was_gray = self._load_validated_bot_file_sync(
                candidate_path,
                scope_key=scope_key,
                check_qq_gray=True,
                require_fresh_ttl=QQ_AVATAR_CACHE_TTL_SECONDS,
            )
            if resolved is not None:
                return resolved, False
            if was_gray:
                return None, True
        return None, False

    async def _fetch_qq_avatar_singleflight(
        self,
        qq_id: str,
        *,
        scope_key: str,
        together: Any,
    ) -> tuple[bytes, str] | None:
        existing = self._qq_inflight.get(qq_id)
        if existing is not None:
            return await asyncio.shield(existing)
        loop = asyncio.get_running_loop()
        future: asyncio.Future[tuple[bytes, str] | None] = loop.create_future()
        self._qq_inflight[qq_id] = future
        try:
            result = await self._fetch_qq_avatar_uncached(qq_id, scope_key=scope_key, together=together)
            if not future.done():
                future.set_result(result)
            return result
        except BaseException as exc:
            if not future.done():
                future.set_result(None)
            if isinstance(exc, asyncio.CancelledError):
                raise
            return None
        finally:
            if self._qq_inflight.get(qq_id) is future:
                self._qq_inflight.pop(qq_id, None)

    async def _fetch_qq_avatar_uncached(
        self,
        qq_id: str,
        *,
        scope_key: str,
        together: Any,
    ) -> tuple[bytes, str] | None:
        # Prefer `together.resolve_avatar_path(exact_qq_id)` when `together` is loaded.
        resolver_fn = getattr(together, "resolve_avatar_path", None) if together is not None else None
        if callable(resolver_fn):
            try:
                candidate = resolver_fn(qq_id)
                if inspect.isawaitable(candidate):
                    candidate = await candidate
            except Exception:
                self._mark_qq_negative(qq_id, QQ_AVATAR_NEGATIVE_TTL_SECONDS)
                return None
            if candidate is None:
                self._mark_qq_negative(qq_id, QQ_AVATAR_NEGATIVE_TTL_SECONDS)
                return None
            resolved, was_gray = await asyncio.to_thread(
                self._load_validated_bot_file_sync,
                Path(candidate),
                scope_key=scope_key,
                check_qq_gray=True,
            )
            if resolved is not None:
                return resolved.content, resolved.content_type
            self._mark_qq_negative(
                qq_id,
                QQ_AVATAR_PLACEHOLDER_TTL_SECONDS if was_gray else QQ_AVATAR_NEGATIVE_TTL_SECONDS,
            )
            return None

        # Direct bounded HTTPS download when `together` is disabled/absent.
        try:
            raw, explicit_placeholder = await asyncio.to_thread(_download_qq_avatar_bytes, qq_id)
        except Exception as exc:
            logger.debug("[RealityCompanion] QQ 头像拉取失败: %s", type(exc).__name__)
            self._mark_qq_negative(qq_id, QQ_AVATAR_NEGATIVE_TTL_SECONDS)
            return None
        if explicit_placeholder or not raw:
            self._mark_qq_negative(
                qq_id,
                QQ_AVATAR_PLACEHOLDER_TTL_SECONDS if explicit_placeholder else QQ_AVATAR_NEGATIVE_TTL_SECONDS,
            )
            return None
        validated = await asyncio.to_thread(validate_raster_avatar_bytes, raw, max_bytes=MAX_MOBILE_AVATAR_BYTES)
        if validated is None:
            self._mark_qq_negative(qq_id, QQ_AVATAR_NEGATIVE_TTL_SECONDS)
            return None
        data, mime = validated
        if await asyncio.to_thread(is_qq_default_gray_avatar, data):
            self._mark_qq_negative(qq_id, QQ_AVATAR_PLACEHOLDER_TTL_SECONDS)
            return None
        gw_cache_path = self._gateway_avatar_cache_path(qq_id)
        if gw_cache_path is not None:
            try:
                await asyncio.to_thread(self._save_qq_cache_file_sync, gw_cache_path, data)
            except OSError:
                pass
        return data, mime

    async def _resolve_p2_async(
        self,
        ident: _SessionAvatarIdentity,
        *,
        allow_network: bool = True,
    ) -> ResolvedMobileAvatar | None:
        if not ident.is_personal_qq_protocol or not ident.exact_qq_id:
            return None

        together_getter = getattr(self._gateway, "native_extension", None)
        together = together_getter("together") if callable(together_getter) else None

        # Step 2a: Always check local disk caches first off the event loop.
        cached, was_gray = await asyncio.to_thread(
            self._check_local_qq_caches_sync,
            ident.exact_qq_id,
            scope_key=ident.scope_key,
            together=together,
        )
        if cached is not None:
            return cached
        if was_gray:
            self._mark_qq_negative(ident.exact_qq_id, QQ_AVATAR_PLACEHOLDER_TTL_SECONDS)
            return None

        # Step 2b: Honor `allow_network=False` and negative cache BEFORE any network or together call.
        if not allow_network or self._qq_is_negatively_cached(ident.exact_qq_id):
            return None

        # Step 2c: Deduplicated single-flight lookup via together or direct locked HTTPS.
        fetched = await self._fetch_qq_avatar_singleflight(
            ident.exact_qq_id,
            scope_key=ident.scope_key,
            together=together,
        )
        if fetched is None:
            return None
        data, mime = fetched
        return ResolvedMobileAvatar(
            content=data,
            content_type=mime,
            version=hashlib.sha256(data).hexdigest(),
            source="bot_avatar",
            scope_key=ident.scope_key,
        )

    async def resolve_for_bot_qq(
        self,
        qq_id: str,
        *,
        protocol: str,
        scope_key: str,
        allow_network: bool = True,
    ) -> ResolvedMobileAvatar | None:
        """Resolve a P2 QQ bot avatar directly for a verified Together room binding."""
        clean_proto = _clean_text(protocol, 64).lower()
        clean_qq = _extract_qq_id_from_scope(clean_proto, _clean_text(qq_id, 64), "")
        if not clean_qq:
            return None
        ident = _SessionAvatarIdentity(
            user_id="",
            account_id=clean_qq,
            role_id="",
            bot_id=clean_qq,
            protocol=clean_proto,
            context_key="",
            exact_qq_id=clean_qq,
            runtime=None,
            context=None,
        )
        resolved = await self._resolve_p2_async(ident, allow_network=allow_network)
        if resolved is None:
            return None
        return ResolvedMobileAvatar(
            content=resolved.content,
            content_type=resolved.content_type,
            version=resolved.version,
            source=resolved.source,
            scope_key=scope_key,
        )

    async def resolve(
        self,
        user_id: str,
        *,
        auth: dict[str, Any] | None = None,
        allow_network: bool = True,
    ) -> ResolvedMobileAvatar | None:
        ident = await asyncio.to_thread(self._resolve_identity, user_id, auth=auth)
        if ident is None:
            return None
        p1 = await asyncio.to_thread(self._resolve_p1_sync, ident)
        if p1 is not None:
            return p1
        return await self._resolve_p2_async(ident, allow_network=allow_network)


def _read_if_none_match(aio_request: Any) -> str:
    req_headers = getattr(aio_request, "headers", None)
    if req_headers is None:
        return ""
    getall = getattr(req_headers, "getall", None)
    if callable(getall):
        values = list(getall("If-None-Match", ()))
        if values:
            return ", ".join(str(v) for v in values if v)
    return str(req_headers.get("If-None-Match") or req_headers.get("if-none-match") or "")


def build_avatar_aiohttp_response(aio_request: Any, resolved: ResolvedMobileAvatar | None) -> Any:
    """Build an aiohttp response for `GET`/`HEAD /avatar` with ETag/304 and placeholder semantics."""
    if web is None:
        raise RuntimeError("aiohttp unavailable")
    method = str(getattr(aio_request, "method", "GET") or "GET").upper()
    is_head = method == "HEAD"
    base_headers = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Vary": _AVATAR_VARY_HEADER,
    }

    if resolved is None:
        headers = {
            **base_headers,
            "Cache-Control": "no-store",
            "X-Avatar-Placeholder": "1",
        }
        if is_head:
            return web.Response(status=404, headers=headers)
        return web.json_response(
            {"ok": False, "code": "avatar_not_configured", "message": "当前伙伴尚未配置头像"},
            status=404,
            headers=headers,
        )

    raw_query = getattr(aio_request, "query", None) or {}
    requested_v = _clean_text(raw_query.get("v") if hasattr(raw_query, "get") else "", 80)
    version_matches = bool(requested_v and requested_v in (resolved.short_version, resolved.version))
    cache_control = (
        "private, max-age=300, must-revalidate"
        if version_matches
        else "private, no-cache, must-revalidate"
    )
    headers = {
        **base_headers,
        "ETag": resolved.etag,
        "Cache-Control": cache_control,
        "X-Avatar-Source": resolved.source,
    }
    if etag_matches_if_none_match(_read_if_none_match(aio_request), resolved.etag):
        return web.Response(status=304, headers=headers)
    if is_head:
        return web.Response(
            status=200,
            headers={
                **headers,
                "Content-Type": resolved.content_type,
                "Content-Length": str(len(resolved.content)),
            },
        )
    return web.Response(
        status=200,
        body=resolved.content,
        content_type=resolved.content_type,
        headers=headers,
    )


def build_together_browser_placeholder_response(aio_request: Any, svg_bytes: bytes | None) -> Any:
    """Serve Together's sandboxed SVG fallback ONLY for browser room sessions (never mobile API)."""
    if web is None:
        raise RuntimeError("aiohttp unavailable")
    if not svg_bytes:
        return build_avatar_aiohttp_response(aio_request, None)
    method = str(getattr(aio_request, "method", "GET") or "GET").upper()
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Vary": _AVATAR_VARY_HEADER,
        "Cache-Control": "no-store",
        "X-Avatar-Placeholder": "1",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    if method == "HEAD":
        return web.Response(
            status=200,
            headers={
                **headers,
                "Content-Type": "image/svg+xml",
                "Content-Length": str(len(svg_bytes)),
            },
        )
    return web.Response(
        status=200,
        body=svg_bytes,
        content_type="image/svg+xml",
        headers=headers,
    )
