"""Thin AstrBot host adapter for eager background group vision,
recent unquoted group image visibility, ``_companion_v2_image_observations`` emission,
and CEP v2 ``vision.caption.*`` bridging.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
import ipaddress
import logging
import os
from pathlib import Path
import socket
import time
from typing import Any
from urllib.parse import unquote, urljoin, urlparse
import weakref

from companion_v2.adapters.astrbot.group_mentions import component_kind
from companion_v2.conversation.group_lurking_buffer import scope_partition_keys
from companion_v2.conversation.media.vision_cache import (
    DEFAULT_PHOTO_MAX_TOKENS,
    DEFAULT_STALE_PENDING_AGE_SECONDS,
    DEFAULT_STICKER_MAX_TOKENS,
    DEFAULT_SWEEP_BATCH_LIMIT,
    DEFAULT_THUMB_CACHE_MB,
    DEFAULT_VISION_TIMEOUT_SECONDS,
    STICKER_CAPTION_PROMPT,
    VISION_CAPTION_PROMPT,
    VisionAssetRecord,
    compute_md5,
    compute_sha256,
    detect_image_mime,
)
from companion_v2.foundation.refs import ScopeKind

from .group_lurking_runtime import (
    LURKING_CONTEXT_EXTRA,
    _safe_str,
    dedupe_host_group_icl_parts,
    extract_lossless_group_components as _extract_base_lossless_components,
    extract_sender_identity,
)

logger = logging.getLogger(__name__)

IMAGE_OBSERVATIONS_EXTRA = "_companion_v2_image_observations"
QUOTED_CAPTION_FALLBACKS_EXTRA = "_companion_v2_quoted_image_caption_fallbacks"
RECENT_GROUP_IMAGE_ID_PREFIX = "companion-recent-group-image:"
MAX_INBOUND_IMAGE_DOWNLOAD_BYTES = 15 * 1024 * 1024
_MAX_INBOUND_IMAGE_BASE64_CHARS = (MAX_INBOUND_IMAGE_DOWNLOAD_BYTES + 2) // 3 * 4 + 512
_MAX_HTTP_REDIRECT_HOPS = 3
_HTTP_SESSIONS_BY_LOOP: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Any] = weakref.WeakKeyDictionary()


@dataclass(frozen=True)
class InboundGroupImageTarget:
    slot_index: int
    url: str = ""
    file_ref: str = ""
    file_id: str = ""
    base64_data: str = ""
    md5: str = ""
    is_sticker: bool = False
    is_animated: bool = False
    summary: str = ""


def extract_lossless_group_components(
    event: Any,
    account_id: str,
    *,
    parsed_forwards: Mapping[str, Any] | None = None,
    display_names: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], tuple[InboundGroupImageTarget, ...]]:
    """Extract lossless group components plus ``InboundGroupImageTarget`` descriptors."""
    return _extract_base_lossless_components(
        event,
        account_id,
        parsed_forwards=parsed_forwards,
        display_names=display_names,
        image_collector=lambda **kw: InboundGroupImageTarget(**kw),
    )


def host_astrbot_image_caption_enabled(native_context: Any, event: Any) -> bool:
    """Read-only probe for whether AstrBot built-in ``image_caption`` is active for this UMO."""
    if native_context is None:
        return False
    getter = getattr(native_context, "get_config", None)
    if not callable(getter):
        return False
    umo = getattr(event, "unified_msg_origin", None) if event is not None else None
    try:
        cfg = getter(umo=umo) if umo else getter()
    except TypeError:
        try:
            cfg = getter()
        except Exception:
            return False
    except Exception:
        return False
    if not isinstance(cfg, Mapping):
        return False
    ltm = cfg.get("provider_ltm_settings")
    if not isinstance(ltm, Mapping):
        return False
    return bool(ltm.get("image_caption"))


def _is_unc_or_network_path(raw: str) -> bool:
    s = str(raw or "").strip()
    if not s or "\x00" in s:
        return True
    if s.startswith(("\\\\", "//")):
        return True
    lowered = s.lower()
    if lowered.startswith("file://"):
        parsed = urlparse(s)
        if parsed.netloc and parsed.netloc.lower() not in ("",):
            return True
    return False


def _authorized_local_image_roots(extra_roots: Sequence[Path | str] = ()) -> tuple[Path, ...]:
    roots: list[Path] = []

    def _add(candidate: Any) -> None:
        if not candidate:
            return
        try:
            p = Path(candidate).resolve()
            if p not in roots:
                roots.append(p)
        except OSError:
            pass

    for r in extra_roots or ():
        _add(r)
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path, get_astrbot_temp_path

        _add(get_astrbot_temp_path())
        _add(get_astrbot_data_path())
    except Exception:
        pass
    env_root = os.environ.get("ASTRBOT_ROOT", "").strip()
    if env_root:
        _add(env_root)
    return tuple(roots)


def _resolve_contained_local_path(raw_path: Path, roots: Sequence[Path]) -> Path | None:
    if not roots:
        return None
    try:
        if raw_path.is_symlink():
            return None
        resolved = raw_path.resolve(strict=True)
    except OSError:
        return None
    for root in roots:
        try:
            resolved_root = root.resolve()
            if not resolved.is_relative_to(resolved_root):
                continue
            rel = resolved.relative_to(resolved_root)
            cur = resolved_root
            escaped = False
            for part in rel.parts:
                cur = cur / part
                if cur.is_symlink():
                    escaped = True
                    break
            if not escaped:
                return resolved
        except (OSError, ValueError):
            continue
    return None


def _decode_bounded_base64_image(payload: str) -> bytes | None:
    if not isinstance(payload, str):
        return None
    s = payload.strip()
    if not s or len(s) > _MAX_INBOUND_IMAGE_BASE64_CHARS:
        return None
    try:
        raw = base64.b64decode(s, validate=False)
    except Exception:
        return None
    if not (0 < len(raw) <= MAX_INBOUND_IMAGE_DOWNLOAD_BYTES):
        return None
    return raw if detect_image_mime(raw) else None


def _read_local_or_data_image_bytes(
    ref: str,
    *,
    allowed_roots: Sequence[Path | str] = (),
) -> bytes | None:
    if not ref or not isinstance(ref, str):
        return None
    s = ref.strip()
    if not s or "\x00" in s:
        return None
    if s.startswith("base64://"):
        return _decode_bounded_base64_image(s[len("base64://"):])
    if s.startswith("data:image/") and ";base64," in s:
        return _decode_bounded_base64_image(s.split(";base64,", 1)[1])
    if s.lower().startswith(("http://", "https://")):
        return None
    if _is_unc_or_network_path(s):
        return None

    candidate_path: Path | None = None
    if s.lower().startswith("file://"):
        parsed = urlparse(s)
        raw_p = unquote(parsed.path or "")
        if raw_p.startswith("/") and len(raw_p) > 2 and raw_p[2] == ":":
            raw_p = raw_p[1:]
        if not raw_p or _is_unc_or_network_path(raw_p):
            return None
        candidate_path = Path(raw_p)
    else:
        try:
            candidate_path = Path(s)
        except (OSError, ValueError):
            return None

    roots = _authorized_local_image_roots(allowed_roots)
    safe_path = _resolve_contained_local_path(candidate_path, roots)
    if safe_path is None:
        return None
    try:
        if not safe_path.is_file():
            return None
        size = safe_path.stat().st_size
        if size <= 0 or size > MAX_INBOUND_IMAGE_DOWNLOAD_BYTES:
            return None
        with safe_path.open("rb") as stream:
            raw = stream.read(MAX_INBOUND_IMAGE_DOWNLOAD_BYTES + 1)
        if not raw or len(raw) > MAX_INBOUND_IMAGE_DOWNLOAD_BYTES:
            return None
        return raw if detect_image_mime(raw) else None
    except OSError:
        return None


def _read_and_hash_local_or_data_image(
    ref: str,
    *,
    allowed_roots: Sequence[Path | str] = (),
) -> tuple[bytes, str, str] | None:
    raw = _read_local_or_data_image_bytes(ref, allowed_roots=allowed_roots)
    if not raw:
        return None
    return raw, compute_sha256(raw), compute_md5(raw)


def _is_global_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_global
        and not ip_obj.is_private
        and not ip_obj.is_loopback
        and not ip_obj.is_link_local
        and not ip_obj.is_multicast
        and not ip_obj.is_reserved
        and not ip_obj.is_unspecified
    )


async def _is_safe_http_image_url(url: str) -> bool:
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in ("localhost", "ip6-localhost", "ip6-loopback") or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ip_lit = ipaddress.ip_address(host)
        return _is_global_ip(ip_lit)
    except ValueError:
        pass
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            return False
        try:
            ip_obj = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            return False
        if not _is_global_ip(ip_obj):
            return False
    return True


def _get_shared_http_session():
    import aiohttp

    loop = asyncio.get_running_loop()
    session = _HTTP_SESSIONS_BY_LOOP.get(loop)
    if session is None or getattr(session, "closed", True):
        connector = aiohttp.TCPConnector(limit=16, limit_per_host=8)
        session = aiohttp.ClientSession(connector=connector)
        _HTTP_SESSIONS_BY_LOOP[loop] = session
    return session


async def download_group_image_bytes(
    target: InboundGroupImageTarget,
    *,
    event: Any = None,
    timeout_seconds: float = 12.0,
    allowed_roots: Sequence[Path | str] = (),
) -> bytes | None:
    """Fetch raw bytes for one inbound group image while QQ ``rkey`` is fresh."""
    if target.base64_data:
        raw = await asyncio.to_thread(_decode_bounded_base64_image, target.base64_data)
        if raw is not None:
            return raw
    for candidate in (target.file_ref, target.url):
        local = await asyncio.to_thread(
            _read_local_or_data_image_bytes,
            candidate,
            allowed_roots=allowed_roots,
        )
        if local is not None:
            return local
    http_url = next(
        (c for c in (target.url, target.file_ref) if isinstance(c, str) and c.lower().startswith(("http://", "https://"))),
        "",
    )
    if http_url:
        try:
            import aiohttp

            session = _get_shared_http_session()
            timeout = aiohttp.ClientTimeout(total=max(2.0, float(timeout_seconds)))
            current_url = http_url
            for _hop in range(_MAX_HTTP_REDIRECT_HOPS + 1):
                if not await _is_safe_http_image_url(current_url):
                    return None
                async with session.get(current_url, timeout=timeout, allow_redirects=False) as resp:
                    if resp.status in (301, 302, 303, 307, 308):
                        location = resp.headers.get("Location") or ""
                        if not location:
                            return None
                        current_url = urljoin(current_url, location)
                        continue
                    if resp.status == 200:
                        chunks: list[bytes] = []
                        total = 0
                        async for chunk in resp.content.iter_chunked(65536):
                            total += len(chunk)
                            if total > MAX_INBOUND_IMAGE_DOWNLOAD_BYTES:
                                return None
                            chunks.append(chunk)
                        data = b"".join(chunks)
                        if data and detect_image_mime(data):
                            return data
                    break
        except Exception:
            pass
    if event is not None and (target.file_ref or target.file_id):
        try:
            from .core_reply_media import OneBotClient, _onebot_call_with_routing, _unwrap_onebot_data

            call_action = OneBotClient._resolve_call_action(event)
            if callable(call_action):
                res = await _onebot_call_with_routing(
                    call_action,
                    event,
                    "get_image",
                    {"file": target.file_id or target.file_ref},
                    timeout=min(8.0, float(timeout_seconds)),
                )
                data = _unwrap_onebot_data(res)
                if isinstance(data, Mapping):
                    for key in ("file", "url"):
                        val = str(data.get(key) or "").strip()
                        if not val:
                            continue
                        local = await asyncio.to_thread(
                            _read_local_or_data_image_bytes,
                            val,
                            allowed_roots=allowed_roots,
                        )
                        if local is not None:
                            return local
        except Exception:
            pass
    return None


DEFAULT_GROUP_VISION_THINKING_EFFORT = "minimal"


def _resolve_host_caption_provider_id(native_context: Any, *, umo: Any = None) -> str:
    """Read AstrBot's dedicated image-captioning provider ID if configured."""
    getter = getattr(native_context, "get_config", None)
    if not callable(getter):
        return ""
    try:
        cfg = getter(umo=umo) if umo else getter()
    except TypeError:
        try:
            cfg = getter()
        except Exception:
            return ""
    except Exception:
        return ""
    if not isinstance(cfg, Mapping):
        return ""
    for section_key, field_keys in (
        ("provider_settings", ("default_image_caption_provider_id", "image_caption_provider_id")),
        ("provider_ltm_settings", ("image_caption_provider_id",)),
    ):
        section = cfg.get(section_key)
        if not isinstance(section, Mapping):
            continue
        for field in field_keys:
            val = str(section.get(field) or "").strip()
            if val:
                return val
    top_val = str(cfg.get("default_image_caption_provider_id") or cfg.get("image_caption_provider_id") or "").strip()
    return top_val


def _lookup_provider_by_id(native_context: Any, req_id: str) -> tuple[str, Any | None]:
    if not req_id:
        return "", None
    getter = getattr(native_context, "get_provider_by_id", None)
    if callable(getter):
        try:
            prov = getter(req_id)
            if prov is not None and callable(getattr(prov, "text_chat", None)):
                return req_id, prov
        except Exception:
            pass
    all_fn = getattr(native_context, "get_all_providers", None)
    if callable(all_fn):
        try:
            for prov in all_fn() or ():
                meta = prov.meta() if callable(getattr(prov, "meta", None)) else None
                pid = str(getattr(meta, "id", "") or getattr(prov, "provider_id", "") or "")
                if pid == req_id and callable(getattr(prov, "text_chat", None)):
                    return pid, prov
        except Exception:
            pass
    return "", None


def resolve_group_vision_thinking_effort(controller: Any = None) -> str:
    """Resolve independent thinking effort for background group image pre-captioning.

    Never touches foreground chat thinking effort. Defaults to ``"minimal"`` so
    30-char background sticker/photo captions stop inheriting foreground
    ``reasoning_effort="high"`` and burning thousands of hidden thinking tokens.
    """
    from .aux_llm import THINKING_EFFORT_CHOICES

    base = getattr(controller, "controller", controller) if controller is not None else None
    cfg = getattr(base, "config", None) if base is not None else None
    if isinstance(cfg, Mapping):
        for section_name in ("media", "runtime", "model"):
            section = cfg.get(section_name)
            if isinstance(section, Mapping):
                raw = str(section.get("group_vision_thinking_effort") or "").strip().lower()
                if raw in THINKING_EFFORT_CHOICES:
                    return raw
        raw_top = str(cfg.get("group_vision_thinking_effort") or "").strip().lower()
        if raw_top in THINKING_EFFORT_CHOICES:
            return raw_top
    return DEFAULT_GROUP_VISION_THINKING_EFFORT


def resolve_group_vision_provider(
    native_context: Any,
    *,
    configured_provider_id: str = "",
    event: Any = None,
) -> tuple[str, Any | None]:
    """Resolve the multimodal provider for companion-owned background group vision.

    Resolution order (never mutating foreground chat provider settings):
    1. Explicit plugin ``group_vision_provider_id``;
    2. AstrBot's dedicated ``default_image_caption_provider_id`` / ``image_caption_provider_id``;
    3. Fallback to current chat provider ``get_using_provider(umo)``.
    """
    if native_context is None:
        return "", None
    req_id = str(configured_provider_id or "").strip()
    if req_id:
        pid, prov = _lookup_provider_by_id(native_context, req_id)
        if prov is not None:
            return pid, prov
    umo = getattr(event, "unified_msg_origin", None) if event is not None else None
    host_caption_id = _resolve_host_caption_provider_id(native_context, umo=umo)
    if host_caption_id:
        pid, prov = _lookup_provider_by_id(native_context, host_caption_id)
        if prov is not None:
            return pid, prov
    using_fn = getattr(native_context, "get_using_provider", None)
    if callable(using_fn):
        try:
            prov = using_fn(umo=umo) if umo else using_fn()
            if prov is not None and callable(getattr(prov, "text_chat", None)):
                meta = prov.meta() if callable(getattr(prov, "meta", None)) else None
                pid = str(getattr(meta, "id", "") or getattr(prov, "provider_id", "") or "active_chat")
                return pid, prov
        except Exception:
            pass
    return "", None


def make_host_vision_caller(
    native_context: Any,
    *,
    configured_provider_id: str = "",
    event: Any = None,
    controller: Any = None,
):
    """Build an async ``VisionCaptionCallable`` backed by AstrBot's multimodal provider."""
    provider_id, provider = resolve_group_vision_provider(
        native_context,
        configured_provider_id=configured_provider_id,
        event=event,
    )
    if provider is None:
        return None

    async def _caller(img_bytes: bytes, mime_type: str, prompt: str, timeout_seconds: float) -> tuple[str, str]:
        from .aux_llm import configured_thinking_output_cap, safe_aux_text_chat

        b64 = base64.b64encode(img_bytes).decode("ascii")
        data_url = f"data:{mime_type or 'image/webp'};base64,{b64}"
        model_name = ""
        try:
            if callable(getattr(provider, "get_model", None)):
                model_name = str(provider.get_model() or "")
            else:
                meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
                model_name = str(getattr(meta, "model", "") or "")
        except Exception:
            model_name = ""
        effective_prompt = prompt or VISION_CAPTION_PROMPT
        is_sticker_prompt = effective_prompt == STICKER_CAPTION_PROMPT
        base_max_tokens = DEFAULT_STICKER_MAX_TOKENS if is_sticker_prompt else DEFAULT_PHOTO_MAX_TOKENS
        default_thinking_cap = 512 if is_sticker_prompt else 1024
        user_cap = configured_thinking_output_cap(controller=controller)
        effective_thinking_cap = min(user_cap, default_thinking_cap) if user_cap is not None else default_thinking_cap
        vision_effort = resolve_group_vision_thinking_effort(controller)
        resp = await asyncio.wait_for(
            safe_aux_text_chat(
                provider,
                prompt=effective_prompt,
                image_urls=[data_url],
                max_tokens=base_max_tokens,
                model_name=model_name,
                thinking_effort=vision_effort,
                thinking_output_cap=effective_thinking_cap,
                controller=controller,
                task_kind="vision",
            ),
            timeout=float(timeout_seconds),
        )
        caption = str(
            getattr(resp, "completion_text", None)
            or getattr(resp, "text", None)
            or (resp if isinstance(resp, str) else "")
        ).strip()
        model_key = f"{provider_id}:{model_name}" if model_name else provider_id
        return caption, model_key

    return _caller


def maybe_schedule_stale_pending_sweep(
    application: Any,
    *,
    settings: Mapping[str, Any] | None = None,
    native_context: Any = None,
    event: Any = None,
    controller: Any = None,
    min_interval_seconds: float = 120.0,
    min_age_seconds: int = DEFAULT_STALE_PENDING_AGE_SECONDS,
    limit: int = DEFAULT_SWEEP_BATCH_LIMIT,
) -> asyncio.Task[Any] | None:
    """Rate-limited bounded sweeper for stale ``pending`` vision rows (>5 min old)."""
    vision_cache = getattr(application, "vision_cache", None)
    if vision_cache is None or getattr(vision_cache, "_closed", False):
        return None
    sweep_fn = getattr(vision_cache, "sweep_stale_pending", None)
    if not callable(sweep_fn):
        return None
    now_mono = time.monotonic()
    last_mono = float(getattr(vision_cache, "_last_stale_sweep_mono", 0.0) or 0.0)
    if last_mono > 0.0 and (now_mono - last_mono) < max(5.0, float(min_interval_seconds)):
        return None
    setattr(vision_cache, "_last_stale_sweep_mono", now_mono)

    cfg = settings if isinstance(settings, Mapping) else {}
    mode = str(cfg.get("group_vision_caption_mode") or "off").strip()
    sticker_policy = str(cfg.get("group_vision_sticker_policy") or "dedup_once").strip()
    timeout_seconds = int(cfg.get("group_vision_timeout_seconds") or DEFAULT_VISION_TIMEOUT_SECONDS)
    coexistence = str(cfg.get("group_vision_coexistence_mode") or "auto_yield").strip()
    provider_id = str(cfg.get("group_vision_provider_id") or "").strip()

    async def _run_sweep() -> dict[str, int]:
        yield_to_host = (
            coexistence == "auto_yield"
            and host_astrbot_image_caption_enabled(native_context, event)
        )
        caller = (
            make_host_vision_caller(
                native_context,
                configured_provider_id=provider_id,
                event=event,
                controller=controller,
            )
            if (mode == "eager_background" and not yield_to_host)
            else None
        )
        async_sweep = getattr(vision_cache, "sweep_stale_pending_async", None)
        if callable(async_sweep):
            return await async_sweep(
                vision_caller=caller,
                min_age_seconds=min_age_seconds,
                limit=limit,
                timeout_seconds=timeout_seconds,
                sticker_policy=sticker_policy,
            )
        return await asyncio.to_thread(
            sweep_fn,
            vision_caller=caller,
            min_age_seconds=min_age_seconds,
            limit=limit,
            timeout_seconds=timeout_seconds,
            sticker_policy=sticker_policy,
        )

    try:
        task = asyncio.create_task(_run_sweep(), name="companion-vision-stale-sweep")
        bg = getattr(vision_cache, "_bg_tasks", None)
        if isinstance(bg, set):
            bg.add(task)
            task.add_done_callback(bg.discard)
        return task
    except RuntimeError:
        return None


def schedule_inbound_group_vision_intake(
    application: Any,
    context: Any,
    event: Any,
    *,
    image_targets: Sequence[InboundGroupImageTarget],
    settings: Mapping[str, Any],
    message_id: str,
    speaker_id: str,
    received_at: datetime,
    native_context: Any = None,
    controller: Any = None,
) -> asyncio.Task[Any] | None:
    """Spawn a non-blocking background task to preserve local WebP thumbs & eagerly caption."""
    scope = getattr(context, "scope", None) if context is not None else None
    if scope is not None and getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return None
    vision_cache = getattr(application, "vision_cache", None)
    if vision_cache is None or not image_targets:
        return None
    mode = str(settings.get("group_vision_caption_mode") or "off").strip()
    if mode == "off":
        return None

    sticker_policy = str(settings.get("group_vision_sticker_policy") or "dedup_once").strip()
    timeout_seconds = int(settings.get("group_vision_timeout_seconds") or DEFAULT_VISION_TIMEOUT_SECONDS)
    max_concurrency = int(settings.get("group_vision_max_concurrency") or 3)
    thumb_ttl_days = int(settings.get("group_vision_thumb_ttl_days") or 7)
    caption_ttl_days = int(settings.get("group_vision_caption_ttl_days") or 30)
    thumb_cache_mb = int(settings.get("group_vision_thumb_cache_mb") or DEFAULT_THUMB_CACHE_MB)
    coexistence = str(settings.get("group_vision_coexistence_mode") or "auto_yield").strip()
    provider_id = str(settings.get("group_vision_provider_id") or "").strip()
    if callable(getattr(vision_cache, "update_limits", None)):
        try:
            vision_cache.update_limits(
                max_concurrency=max_concurrency,
                thumb_cache_mb=thumb_cache_mb,
                thumb_ttl_days=thumb_ttl_days,
                caption_ttl_days=caption_ttl_days,
            )
        except Exception:
            pass
    ensure_vision_cep_bridge(native_context, application)
    scope_key, _ = scope_partition_keys(context)
    scope = getattr(context, "scope", None)
    event_meta = {
        "scope_key": scope_key,
        "group_id": str(getattr(scope, "native_scope_id", "") or ""),
        "platform": str(getattr(scope, "platform", "") or ""),
        "bot_id": str(getattr(scope, "bot_id", "") or ""),
        "account_id": str(getattr(scope, "account_id", "") or ""),
        "speaker_id": str(speaker_id or ""),
        "received_at": received_at.isoformat(),
    }

    inflight_keys = getattr(vision_cache, "_inflight_intake_keys", None)
    if not isinstance(inflight_keys, set):
        inflight_keys = set()
        try:
            setattr(vision_cache, "_inflight_intake_keys", inflight_keys)
        except Exception:
            pass
    claimed_targets: list[tuple[tuple[str, str, int], InboundGroupImageTarget]] = []
    for target in image_targets:
        intake_key = (scope_key, str(message_id or "").strip(), int(target.slot_index))
        if intake_key[1] and intake_key in inflight_keys:
            continue
        if intake_key[1]:
            inflight_keys.add(intake_key)
        claimed_targets.append((intake_key, target))
    if not claimed_targets:
        return None

    async def _run() -> None:
        try:
            yield_to_host = (
                coexistence == "auto_yield"
                and host_astrbot_image_caption_enabled(native_context, event)
            )
            caller = (
                make_host_vision_caller(
                    native_context,
                    configured_provider_id=provider_id,
                    event=event,
                    controller=controller,
                )
                if (mode == "eager_background" and not yield_to_host)
                else None
            )
            thumb_root = getattr(vision_cache, "thumb_root", None)
            extra_roots = (thumb_root,) if thumb_root is not None else ()
            for intake_key, target in claimed_targets:
                try:
                    raw = await download_group_image_bytes(
                        target,
                        event=event,
                        allowed_roots=extra_roots,
                    )
                    if not raw:
                        continue
                    asset = await asyncio.to_thread(
                        vision_cache.preserve_image_bytes,
                        context,
                        raw,
                        message_id=message_id,
                        slot_index=target.slot_index,
                        speaker_id=speaker_id,
                        is_sticker=target.is_sticker,
                        is_animated=target.is_animated,
                        received_at=received_at,
                        thumb_ttl_days=thumb_ttl_days,
                        thumb_cache_mb=thumb_cache_mb,
                        sticker_policy=sticker_policy,
                    )
                    if mode == "eager_background" and caller is not None and not yield_to_host:
                        vision_cache.schedule_eager_caption(
                            asset,
                            vision_caller=caller,
                            timeout_seconds=timeout_seconds,
                            sticker_policy=sticker_policy,
                            scope_key=scope_key,
                            event_meta=event_meta,
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.debug(
                        "[CompanionV2] 群图后台保鲜/预看图跳过 msg=%s slot=%d error_type=%s detail=%s",
                        message_id,
                        target.slot_index,
                        type(exc).__name__,
                        _safe_str(exc, 240),
                    )
                finally:
                    if intake_key[1]:
                        inflight_keys.discard(intake_key)
        finally:
            for intake_key, _ in claimed_targets:
                if intake_key[1]:
                    inflight_keys.discard(intake_key)

    try:
        maybe_schedule_stale_pending_sweep(
            application,
            settings=settings,
            native_context=native_context,
            event=event,
            controller=controller,
        )
        task = asyncio.create_task(_run(), name=f"companion-group-vision-intake:{message_id[:16]}")
        bg = getattr(vision_cache, "_bg_tasks", None)
        if isinstance(bg, set):
            bg.add(task)
            task.add_done_callback(bg.discard)
        return task
    except RuntimeError:
        for intake_key, _ in claimed_targets:
            if intake_key[1]:
                inflight_keys.discard(intake_key)
        return None


def _request_already_carries_images(event: Any, request: Any) -> bool:
    if getattr(request, "image_urls", None):
        return True
    parts = getattr(request, "extra_user_content_parts", None)
    if isinstance(parts, list):
        for p in parts:
            if isinstance(p, Mapping) and (p.get("type") == "image_url" or "image_url" in p):
                return True
            if hasattr(p, "image_url") and getattr(p, "image_url", None) is not None:
                return True
    msg_obj = getattr(event, "message_obj", None) if event is not None else None
    for part in getattr(msg_obj, "message", ()) or ():
        kind = component_kind(part)
        if kind == "Image":
            return True
        if kind == "Reply":
            for child in getattr(part, "chain", ()) or ():
                if component_kind(child) == "Image":
                    return True
    return False


async def attach_recent_unquoted_group_images_to_request(
    application: Any,
    context: Any,
    event: Any,
    request: Any,
    *,
    at: datetime,
    exclude_message_ids: Sequence[str] = (),
    max_age_seconds: int = 300,
    max_images: int = 2,
) -> tuple[VisionAssetRecord, ...]:
    """Attach recent unquoted group images from local WebP cache as temporary Zone C visuals."""
    scope = getattr(context, "scope", None) if context is not None else None
    if scope is not None and getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return ()
    vision_cache = getattr(application, "vision_cache", None)
    if vision_cache is None or context is None or request is None:
        return ()
    if _request_already_carries_images(event, request):
        return ()
    assets = await asyncio.to_thread(
        vision_cache.recent_unquoted_images,
        context,
        at=at,
        exclude_message_ids=exclude_message_ids,
        max_age_seconds=max_age_seconds,
        max_images=max_images,
        include_stickers=False,
    )
    if not assets:
        return ()

    from astrbot.core.agent.message import ImageURLPart, TextPart

    parts = getattr(request, "extra_user_content_parts", None)
    if not isinstance(parts, list):
        parts = []
        try:
            request.extra_user_content_parts = parts
        except Exception:
            return ()

    def _read_thumb_if_file(path_str: str) -> bytes | None:
        p = Path(path_str)
        if not p.is_file():
            return None
        return p.read_bytes()

    attached: list[VisionAssetRecord] = []
    for idx, asset in enumerate(assets):
        img_id = f"{RECENT_GROUP_IMAGE_ID_PREFIX}{idx}"
        if any(
            getattr(getattr(p, "image_url", None), "id", None) == img_id
            for p in parts
        ):
            continue
        if not asset.thumb_path:
            continue
        try:
            raw = await asyncio.to_thread(_read_thumb_if_file, asset.thumb_path)
        except OSError:
            continue
        if not raw:
            continue
        b64 = base64.b64encode(raw).decode("ascii")
        data_url = f"data:{asset.mime_type or 'image/webp'};base64,{b64}"
        parts.append(ImageURLPart(image_url=ImageURLPart.ImageURL(url=data_url, id=img_id)).mark_as_temp())
        attached.append(asset)

    if attached:
        note = (
            f"[近期群聊图片上下文] 群里刚刚发过 {len(attached)} 张图片（本条消息未显式引用），"
            "已为你附上本地保鲜画面以便直接查看；如本轮讨论的是这些图片可直接结合画面回答。"
        )
        parts.append(TextPart(text=note).mark_as_temp())
    return tuple(attached)


async def emit_companion_image_observations(
    application: Any,
    context: Any,
    event: Any,
    request: Any,
    *,
    extra_assets: Sequence[VisionAssetRecord] = (),
    settings: Mapping[str, Any] | None = None,
    native_context: Any = None,
    controller: Any = None,
) -> list[dict[str, Any]]:
    """Populate ``_companion_v2_image_observations`` on group turns when group vision is enabled."""
    # Strict scope guard: never apply group vision pipeline or settings to private chats.
    scope = getattr(context, "scope", None) if context is not None else None
    scope_kind = getattr(scope, "kind", None)
    if scope is not None and scope_kind is not ScopeKind.GROUP:
        return []

    vision_cache = getattr(application, "vision_cache", None)
    observations: list[dict[str, Any]] = []
    seen_shas: set[str] = set()
    pending_to_caption: list[VisionAssetRecord] = []

    def _append_asset(asset: VisionAssetRecord) -> None:
        if asset.sha256 and asset.sha256 in seen_shas:
            return
        if asset.sha256:
            seen_shas.add(asset.sha256)
        observations.append(asset.to_observation_dict())
        if asset.caption_status == "pending" and asset.thumb_exists:
            pending_to_caption.append(asset)

    for asset in extra_assets or ():
        if isinstance(asset, VisionAssetRecord):
            _append_asset(asset)

    resolved_settings: Mapping[str, Any] = settings if isinstance(settings, Mapping) else {}
    if not resolved_settings and vision_cache is not None and context is not None:
        runtime = getattr(application, "runtime", None)
        if runtime is not None:
            try:
                from companion_v2.conversation.participation import group_participation_settings

                resolved_settings = await asyncio.to_thread(group_participation_settings, runtime, context)
            except Exception:
                resolved_settings = {}
    mode = str(resolved_settings.get("group_vision_caption_mode") or "off").strip()
    if mode == "off":
        # Opt-in invariant: zero disk I/O, zero SQLite writes, zero VLM calls when mode == "off".
        if observations:
            setter = getattr(event, "set_extra", None)
            if callable(setter):
                try:
                    setter(IMAGE_OBSERVATIONS_EXTRA, observations)
                except Exception:
                    pass
            try:
                setattr(request, IMAGE_OBSERVATIONS_EXTRA, observations)
            except Exception:
                pass
        return observations

    sticker_policy = str(resolved_settings.get("group_vision_sticker_policy") or "dedup_once").strip()
    thumb_root = getattr(vision_cache, "thumb_root", None) if vision_cache is not None else None
    extra_roots = (thumb_root,) if thumb_root is not None else ()

    if vision_cache is not None and context is not None and event is not None:
        msg_obj = getattr(event, "message_obj", None)
        msg_id = _safe_str(getattr(msg_obj, "message_id", ""), 128)
        if msg_id:
            try:
                cur_assets = await asyncio.to_thread(
                    vision_cache.lookup_recoverable_media,
                    context,
                    message_id=msg_id,
                )
                for a in cur_assets:
                    _append_asset(a)
            except Exception:
                pass
        for raw_url in getattr(request, "image_urls", ()) or ():
            if not isinstance(raw_url, str) or not raw_url.strip():
                continue
            read_res = await asyncio.to_thread(
                _read_and_hash_local_or_data_image,
                raw_url,
                allowed_roots=extra_roots,
            )
            if read_res is None:
                continue
            raw_bytes, sha, md5_hex = read_res
            if sha in seen_shas:
                continue
            existing = await asyncio.to_thread(vision_cache.lookup_asset, sha256=sha)
            if existing is not None:
                _append_asset(existing)
            else:
                try:
                    preserved = await asyncio.to_thread(
                        vision_cache.preserve_image_bytes,
                        context,
                        raw_bytes,
                        message_id=msg_id,
                        speaker_id=_safe_str(
                            getattr(getattr(context, "actor", None), "principal", None)
                            and getattr(context.actor.principal, "native_account_id", ""),
                            128,
                        ),
                        sticker_policy=sticker_policy,
                    )
                    _append_asset(preserved)
                except Exception:
                    seen_shas.add(sha)
                    observations.append({
                        "schema_version": "companion.vision-caption.v1",
                        "sha256": sha,
                        "md5": md5_hex,
                        "dhash64": "",
                        "caption": "",
                        "caption_status": "pending",
                        "thumb_path": "",
                        "mime_type": detect_image_mime(raw_bytes) or "image/jpeg",
                        "is_sticker": False,
                        "is_animated": False,
                        "message_id": msg_id,
                    })

        coexistence = str(resolved_settings.get("group_vision_coexistence_mode") or "auto_yield").strip()
        yield_to_host = (
            coexistence == "auto_yield"
            and host_astrbot_image_caption_enabled(native_context, event)
        )
        if mode == "eager_background" and not yield_to_host and native_context is not None:
            provider_id = str(resolved_settings.get("group_vision_provider_id") or "").strip()
            timeout_seconds = int(resolved_settings.get("group_vision_timeout_seconds") or DEFAULT_VISION_TIMEOUT_SECONDS)
            if pending_to_caption:
                caller = make_host_vision_caller(
                    native_context,
                    configured_provider_id=provider_id,
                    event=event,
                    controller=controller,
                )
                if caller is not None:
                    scope_key, _ = scope_partition_keys(context)
                    scope = getattr(context, "scope", None)
                    speaker_id = _safe_str(
                        getattr(getattr(context, "actor", None), "principal", None)
                        and getattr(context.actor.principal, "native_account_id", ""),
                        128,
                    )
                    event_meta = {
                        "scope_key": scope_key,
                        "group_id": str(getattr(scope, "native_scope_id", "") or ""),
                        "platform": str(getattr(scope, "platform", "") or ""),
                        "bot_id": str(getattr(scope, "bot_id", "") or ""),
                        "account_id": str(getattr(scope, "account_id", "") or ""),
                        "speaker_id": speaker_id,
                    }
                    for pending_asset in pending_to_caption:
                        try:
                            vision_cache.schedule_eager_caption(
                                pending_asset,
                                vision_caller=caller,
                                timeout_seconds=timeout_seconds,
                                sticker_policy=sticker_policy,
                                scope_key=scope_key,
                                event_meta=event_meta,
                            )
                        except RuntimeError:
                            pass
            maybe_schedule_stale_pending_sweep(
                application,
                settings=resolved_settings,
                native_context=native_context,
                event=event,
                controller=controller,
            )

    if observations:
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter(IMAGE_OBSERVATIONS_EXTRA, observations)
            except Exception:
                pass
        try:
            setattr(request, IMAGE_OBSERVATIONS_EXTRA, observations)
        except Exception:
            pass
    return observations


def ensure_vision_cep_bridge(native_context: Any, application: Any) -> bool:
    """Lazily register CEP v2 ``vision.caption.*`` bridge once per *application* (safe on lurking turns)."""
    if application is None or getattr(application, "_vision_cep_bridge_registered", False):
        return bool(getattr(application, "_vision_cep_bridge_registered", False))
    try:
        from .extension_bus import extension_bus_for

        bus = extension_bus_for(native_context)
        if bus is None:
            return False
        tokens = register_vision_cep_bridge(bus, application)
        if tokens:
            setattr(application, "_vision_cep_bridge_registered", True)
            return True
    except Exception:
        pass
    return False


def register_vision_cep_bridge(bus: Any, application: Any) -> dict[str, str]:
    """Wire CEP v2 ``vision.caption.lookup`` & ``vision.caption.ready`` on ``extension_bus``."""
    tokens: dict[str, str] = {}
    vision_cache = getattr(application, "vision_cache", None)
    if bus is None or vision_cache is None:
        return tokens

    def _emit_ready(payload: dict[str, Any]) -> None:
        emit_fn = getattr(bus, "emit_event_nowait", None)
        if callable(emit_fn):
            try:
                emit_fn("vision.caption.ready", payload)
            except Exception:
                pass

    vision_cache.on_caption_ready = _emit_ready

    def _lookup_handler(query: Mapping[str, Any]) -> dict[str, Any]:
        return vision_cache.lookup_for_cep(query)

    sub_fn = getattr(bus, "subscribe_event", None)
    if callable(sub_fn):
        try:
            tokens["lookup_event"] = sub_fn(
                "vision.caption.lookup",
                _lookup_handler,
                subscriber_id="private_companion.vision_cache",
            )
        except Exception:
            pass

    return tokens


__all__ = [
    "IMAGE_OBSERVATIONS_EXTRA",
    "LURKING_CONTEXT_EXTRA",
    "QUOTED_CAPTION_FALLBACKS_EXTRA",
    "InboundGroupImageTarget",
    "attach_recent_unquoted_group_images_to_request",
    "dedupe_host_group_icl_parts",
    "download_group_image_bytes",
    "emit_companion_image_observations",
    "ensure_vision_cep_bridge",
    "extract_lossless_group_components",
    "extract_sender_identity",
    "host_astrbot_image_caption_enabled",
    "make_host_vision_caller",
    "maybe_schedule_stale_pending_sweep",
    "register_vision_cep_bridge",
    "resolve_group_vision_provider",
    "schedule_inbound_group_vision_intake",
]
