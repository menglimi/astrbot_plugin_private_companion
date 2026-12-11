"""Zero-dependency generic microkernel for optional companion extensions (CEP v1).

This module provides thread-safe, hot-pluggable registration points for optional
extensions without hardcoding any third-party plugin identifiers. When no
extensions are registered, every lookup, context collection, event emission,
gateway dispatch, and UI card query short-circuits in O(1) with zero background
loops, zero network probes, and zero prompt overhead.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import inspect
import json
import logging
import math
import re
import threading
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode
from uuid import uuid4


logger = logging.getLogger(__name__)

CEP_PROTOCOL_VERSION = "cep.v1"
EXTENSION_BUS_ATTRIBUTE = "_private_companion_extension_bus"
DEFAULT_CONTEXT_MAX_CHARS = 480
DEFAULT_PROVIDER_TIMEOUT_SECONDS = 3.0
DEFAULT_DEFERRED_EVENT_LIMIT = 64
WORLD_GLOBE_TELEMETRY_SCHEMA = "companion.globe-telemetry.v1"
DEFAULT_WORLD_GLOBE_STATION_ID = "ext-000000000000000000000003"
WORLD_GLOBE_TIMEOUT_SECONDS = 1.5
WORLD_GLOBE_CACHE_TTL_SECONDS = 10.0
WORLD_GLOBE_LKG_TTL_SECONDS = 60.0
WORLD_GLOBE_TIMEOUT_WARN_INTERVAL_SECONDS = 60.0
ALLOWED_FURNITURE_MODELS = frozenset({
    "globe",
    "pedestal",
    "camera",
    "telephone",
    "chess",
    "gallery",
    "monitor",
})
ALLOWED_WORLD_SPACE_CATEGORIES = frozenset({
    "bedroom",
    "living_room",
    "kitchen",
    "study",
    "balcony",
    "bathroom",
    "music",
    "yard",
    "cafe",
    "outing",
    "commute",
    "other",
})
_ACTION_ROUTE_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_ACTION_ROUTE_VAL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")
_FURNITURE_KIND_RE = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_STATION_ID_RE = re.compile(r"^ext-[0-9a-f]{24}$")

STANDARD_EVENT_TOPICS = frozenset({
    "device.context_updated",
    "moment.created",
    "role.state_changed",
    "activity.interaction",
    "media.generated",
})

RESERVED_GATEWAY_PREFIXES = frozenset({
    "/",
    "/health",
    "/status",
    "/pair",
    "/snapshot",
    "/persona",
    "/room",
    "/game",
    "/native",
    "/native-assets",
    "/join",
    "/media",
    "/avatar",
    "/api",
    "/assets",
    "/location",
    "/device",
    "/telemetry",
    "/screen",
    "/session",
    "/ws",
    "/moment",
    "/travel",
    "/extensions",
    "/ext",
})

GROUP_PRIVATE_FIELD_NAMES = frozenset({
    "latitude",
    "longitude",
    "lat",
    "lon",
    "lng",
    "coords",
    "coordinates",
    "distance",
    "distance_km",
    "distance_m",
    "distance_to_user_km",
    "timezone_diff_hours",
    "tz_diff_h",
    "co_present",
    "user_city",
    "user_weather",
    "user_home",
    "user_live_context",
    "home_city",
    "owner_city",
    "past_visit",
    "recent_messages",
    "travel",
    "user_trail",
    "flight_arc",
    "trip_plan",
    "battery",
    "battery_percent",
    "charging",
    "wifi",
    "wifi_anchor",
    "ssid",
    "bssid",
    "phone",
    "device",
    "device_status",
    "user_location",
    "owner_location",
    "private_photos",
    "wishlist",
    "street",
    "address",
    "formatted_address",
    "home_address",
})

_NAMESPACE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_ACTION_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_ICON_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_COORD_TEXT_RE = re.compile(r"(?<!\d)-?\d{1,3}\.\d{3,}\s*[,，]\s*-?\d{1,3}\.\d{3,}(?!\d)")
_BATTERY_TEXT_RE = re.compile(r"(?:电量|电池|battery)\s*[:：=]?\s*\d{1,3}\s*%", re.IGNORECASE)
_DISTANCE_TEXT_RE = re.compile(r"(?:相距|距离|distance)\s*[:：=]?\s*\d+(?:\.\d+)?\s*(?:km|公里|千米|m|米)", re.IGNORECASE)
_WIFI_TEXT_RE = re.compile(r"(?:wi-?fi|ssid|bssid)\s*[:：=]\s*[^\s,，;；]+", re.IGNORECASE)


def _clean_text(value: Any, limit: int = 240) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", " ").split())[:limit]


def _derive_namespace(provider_id: str, explicit: str | None = None) -> str:
    candidate = str(explicit or "").strip().lower()
    if candidate:
        if not _NAMESPACE_RE.fullmatch(candidate):
            raise ValueError("namespace must match ^[A-Za-z][A-Za-z0-9_-]{0,63}$")
        return candidate
    head = str(provider_id or "").strip().split(".", 1)[0].lower()
    return head if _NAMESPACE_RE.fullmatch(head) else ""


def _normalize_mobile_manifest(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, Any] = {}
    display_name = _clean_text(raw.get("display_name"), 64)
    if display_name:
        out["display_name"] = display_name
    subtitle = _clean_text(raw.get("subtitle"), 120)
    if subtitle:
        out["subtitle"] = subtitle
    icon = _clean_text(raw.get("icon"), 48).lower()
    if icon and _ICON_RE.fullmatch(icon):
        out["icon"] = icon
    version = _clean_text(raw.get("version"), 32)
    if version:
        out["version"] = version
    for key in ("entry_path", "ws_path"):
        val = _clean_text(raw.get(key), 120)
        if val.startswith("/") and not val.startswith("//") and "://" not in val and "\\" not in val:
            out[key] = val
    caps_raw = raw.get("capabilities")
    if isinstance(caps_raw, (list, tuple)):
        caps = [_clean_text(item, 48) for item in caps_raw[:16]]
        caps = [item for item in caps if item]
        if caps:
            out["capabilities"] = caps
    return out


def _validate_timeout(value: Any, label: str = "timeout_seconds") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a positive finite number")
    return float(value)


def _validate_priority(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("priority must be an integer")
    return value


def _check_is_active(callback: Callable[[], Any] | None) -> bool:
    if callback is None:
        return True
    try:
        result = callback()
        if inspect.isawaitable(result):
            if inspect.iscoroutine(result):
                result.close()
            return False
        return result is True
    except Exception:
        return False


def _sanitize_route(route: Any) -> str:
    cleaned = _clean_text(route, 512)
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if any(lowered.startswith(scheme) for scheme in ("javascript:", "vbscript:", "data:", "file:")):
        raise ValueError("UI extension route uses a disallowed URL scheme")
    if not (
        cleaned.startswith("/")
        or cleaned.startswith("#")
        or lowered.startswith("http://")
        or lowered.startswith("https://")
    ):
        raise ValueError("UI extension route must be a relative path, hash route, or http(s) URL")
    return cleaned


def _normalize_prefix(prefix: Any) -> str:
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("gateway extension prefix must be a non-empty string")
    raw = prefix.strip()
    if not raw.startswith("/") or raw.startswith("//"):
        raise ValueError("gateway extension prefix must start with a single '/'")
    if any(bad in raw for bad in ("..", "\\", "\x00", "\r", "\n", "?", "#")):
        raise ValueError("gateway extension prefix contains invalid characters")
    normalized = "/" + "/".join(seg for seg in raw.split("/") if seg)
    if normalized == "/" or normalized in RESERVED_GATEWAY_PREFIXES:
        raise ValueError(f"gateway extension prefix '{normalized}' is reserved")
    first_segment = "/" + normalized.lstrip("/").split("/", 1)[0]
    if first_segment in RESERVED_GATEWAY_PREFIXES:
        raise ValueError(f"gateway extension prefix '{normalized}' conflicts with reserved route '{first_segment}'")
    return normalized


def desensitize_for_group(value: Any, *, _depth: int = 0) -> Any:
    """Recursively strip private user/device/location fields for group-chat safety."""
    if _depth > 8:
        return None
    if isinstance(value, str):
        text = _COORD_TEXT_RE.sub("[已脱敏]", value)
        text = _BATTERY_TEXT_RE.sub("", text)
        text = _DISTANCE_TEXT_RE.sub("", text)
        text = _WIFI_TEXT_RE.sub("", text)
        return " ".join(text.split())
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key or "").strip()
            if not key or key.lower() in GROUP_PRIVATE_FIELD_NAMES:
                continue
            sanitized = desensitize_for_group(item, _depth=_depth + 1)
            if sanitized not in (None, "", [], {}):
                cleaned[key] = sanitized
        return cleaned
    if isinstance(value, (list, tuple)):
        items = [
            sanitized
            for item in value
            if (sanitized := desensitize_for_group(item, _depth=_depth + 1)) not in (None, "", [], {})
        ]
        return items
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return _clean_text(str(value), 200)


def _compact_mapping_text(mapping: Mapping[str, Any], *, max_chars: int) -> str:
    """Build a bounded, human-readable summary from a mapping without truncating JSON mid-token."""
    parts: list[str] = []
    used = 0
    for raw_k, raw_v in mapping.items():
        key = _clean_text(str(raw_k or ""), 40)
        if not key or raw_v in (None, "", [], {}):
            continue
        if isinstance(raw_v, bool):
            val_str = "true" if raw_v else "false"
        elif isinstance(raw_v, (int, float)):
            val_str = str(raw_v)
        elif isinstance(raw_v, str):
            val_str = _clean_text(raw_v, 80)
        else:
            continue
        if not val_str:
            continue
        piece = f"{key}:{val_str}"
        sep_len = 2 if parts else 0
        if used + sep_len + len(piece) > max_chars:
            if not parts:
                parts.append(piece[:max_chars])
            break
        parts.append(piece)
        used += sep_len + len(piece)
    return "; ".join(parts)[:max_chars]


def _format_provider_value(value: Any, *, max_chars: int) -> str:
    if value is None or max_chars <= 0:
        return ""
    if isinstance(value, str):
        return _clean_text(value, max_chars)
    if isinstance(value, Mapping):
        for key in ("summary", "text", "prompt", "brief", "visual_brief"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return _clean_text(candidate, max_chars)
        prompt_ctx = value.get("prompt_context")
        if isinstance(prompt_ctx, Mapping):
            nested = _format_provider_value(prompt_ctx, max_chars=max_chars)
            if nested:
                return nested
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        except (TypeError, ValueError):
            encoded = ""
        if encoded and len(encoded) <= max_chars:
            return _clean_text(encoded, max_chars)
        compact = _compact_mapping_text(value, max_chars=max_chars)
        if compact:
            return compact
        return _clean_text(encoded or str(value), max_chars)
    return _clean_text(str(value), max_chars)


def _accepts_kwarg(fn: Callable[..., Any], name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            return True
        if param.name == name and param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            return True
    return False


def _provider_scope_kwargs(fn: Callable[..., Any], scope_str: str) -> dict[str, Any]:
    """Pass ``scope`` and/or ``scope_kind`` according to callback signature."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return {}
    explicit_scope = False
    explicit_scope_kind = False
    has_var_kw = False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            has_var_kw = True
        elif param.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            if param.name == "scope":
                explicit_scope = True
            elif param.name == "scope_kind":
                explicit_scope_kind = True
    kwargs: dict[str, Any] = {}
    if explicit_scope or (has_var_kw and not explicit_scope_kind):
        kwargs["scope"] = scope_str
    if explicit_scope_kind or has_var_kw:
        kwargs["scope_kind"] = scope_str
    return kwargs


def _enrich_provider_request_ctx(request_ctx: Any, scope_str: str) -> Any:
    """Ensure mapping request contexts expose both ``scope`` and ``scope_kind``."""
    if isinstance(request_ctx, Mapping):
        enriched = dict(request_ctx)
        enriched["scope"] = scope_str
        enriched["scope_kind"] = scope_str
        return enriched
    if request_ctx is None:
        return {"scope": scope_str, "scope_kind": scope_str}
    return request_ctx


def _positional_arity(fn: Callable[..., Any]) -> int:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 1
    count = 0
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            return 2
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            count += 1
    return count


def _event_callback_arity(fn: Callable[..., Any]) -> int:
    """Distinguish 0-arg, 1-arg ``(payload)``, and 2-arg ``(topic, payload)`` event callbacks."""
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 1
    positional: list[inspect.Parameter] = []
    has_var_pos = False
    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            has_var_pos = True
        elif param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ):
            positional.append(param)
    if not positional:
        return 2 if has_var_pos else 0
    required = sum(1 for p in positional if p.default is inspect.Parameter.empty)
    if required >= 2:
        return 2
    if len(positional) >= 2 and positional[0].name in ("topic", "event_topic", "event_name"):
        return 2
    return 1


async def _invoke_with_timeout(
    callback: Callable[..., Any],
    *args: Any,
    timeout_seconds: float,
    **kwargs: Any,
) -> Any:
    async def invoke() -> Any:
        if inspect.iscoroutinefunction(callback) or inspect.iscoroutinefunction(
            getattr(callback, "__call__", None)
        ):
            return await callback(*args, **kwargs)
        result = await asyncio.to_thread(callback, *args, **kwargs)
        return await result if inspect.isawaitable(result) else result

    return await asyncio.wait_for(invoke(), timeout=timeout_seconds)


@dataclass(frozen=True)
class ContextProviderEntry:
    provider_id: str
    token: str
    get_context: Callable[..., Any]
    get_visual_brief: Callable[..., Any] | None = None
    poll_proactive: Callable[..., Any] | None = None
    priority: int = 50
    is_active: Callable[[], Any] | None = None
    timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS


class ContextProviderRegistry:
    """Thread-safe registry for optional dynamic user-side context providers."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, ContextProviderEntry] = {}
        self._closed = False

    def register(
        self,
        provider_id: str,
        *,
        get_context: Callable[..., Any],
        get_visual_brief: Callable[..., Any] | None = None,
        poll_proactive: Callable[..., Any] | None = None,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> str:
        if not isinstance(provider_id, str) or not provider_id.strip() or provider_id != provider_id.strip():
            raise ValueError("provider_id must be a non-blank string")
        if not callable(get_context):
            raise ValueError("get_context must be callable")
        for label, cb in (
            ("get_visual_brief", get_visual_brief),
            ("poll_proactive", poll_proactive),
            ("is_active", is_active),
        ):
            if cb is not None and not callable(cb):
                raise ValueError(f"{label} must be callable or None")
        prio = _validate_priority(priority)
        timeout = _validate_timeout(timeout_seconds)
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("extension context provider registry is closed")
            token = f"ctx:{provider_id}:{uuid4().hex}"
            self._entries[provider_id] = ContextProviderEntry(
                provider_id=provider_id,
                token=token,
                get_context=get_context,
                get_visual_brief=get_visual_brief,
                poll_proactive=poll_proactive,
                priority=prio,
                is_active=is_active,
                timeout_seconds=timeout,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                return True
            for provider_id, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    del self._entries[provider_id]
                    return True
            return False

    def has_providers(self) -> bool:
        return not self._closed and bool(self._entries)

    def _active_entries(self) -> list[ContextProviderEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        return [entry for entry in ordered if _check_is_active(entry.is_active)]

    def list_providers(self) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        return [
            {
                "provider_id": entry.provider_id,
                "priority": entry.priority,
                "timeout_seconds": entry.timeout_seconds,
                "active": (not self._closed and self._host_active() and _check_is_active(entry.is_active)),
                "has_visual_brief": entry.get_visual_brief is not None,
                "has_proactive_poll": entry.poll_proactive is not None,
            }
            for entry in ordered
        ]

    async def collect_context(
        self,
        request_ctx: Any = None,
        *,
        scope: str = "private",
        max_chars: int = DEFAULT_CONTEXT_MAX_CHARS,
        max_providers: int = 4,
        include_visual_brief: bool = False,
    ) -> dict[str, Any]:
        """Collect dynamic context from active providers with timeout, scope filter, and budget."""
        if self._closed or not self._entries:
            return {}
        active = self._active_entries()
        if not active:
            return {}
        budget = max(32, int(max_chars))
        selected = active[: max(1, int(max_providers))]
        is_group = str(scope or "private").strip().lower() != "private"
        scope_str = "group" if is_group else "private"
        call_ctx = _enrich_provider_request_ctx(request_ctx, scope_str)

        async def _call_one(entry: ContextProviderEntry) -> tuple[str, Any, Any]:
            try:
                kwargs = _provider_scope_kwargs(entry.get_context, scope_str)
                arity = _positional_arity(entry.get_context)
                args = (call_ctx,) if arity >= 1 else ()
                raw = await _invoke_with_timeout(
                    entry.get_context,
                    *args,
                    timeout_seconds=entry.timeout_seconds,
                    **kwargs,
                )
            except Exception as exc:
                logger.debug(
                    "[ExtensionBus] context provider '%s' skipped: %s",
                    entry.provider_id,
                    type(exc).__name__,
                )
                return entry.provider_id, None, None

            visual = None
            if include_visual_brief and entry.get_visual_brief is not None:
                try:
                    v_kwargs = _provider_scope_kwargs(entry.get_visual_brief, scope_str)
                    v_arity = _positional_arity(entry.get_visual_brief)
                    v_args = (call_ctx,) if v_arity >= 1 else ()
                    visual = await _invoke_with_timeout(
                        entry.get_visual_brief,
                        *v_args,
                        timeout_seconds=entry.timeout_seconds,
                        **v_kwargs,
                    )
                except Exception:
                    visual = None
            return entry.provider_id, raw, visual

        gathered = await asyncio.gather(*(_call_one(entry) for entry in selected), return_exceptions=False)
        items: list[dict[str, Any]] = []
        summary_chunks: list[str] = []
        remaining = budget
        visual_remaining = min(160, max(64, budget // 3)) if include_visual_brief else 0

        for provider_id, raw, visual in gathered:
            if raw is None and visual is None:
                continue
            processed = desensitize_for_group(raw) if (is_group and raw is not None) else raw
            text = ""
            if processed not in (None, "", [], {}) and remaining > 0:
                text = _format_provider_value(processed, max_chars=remaining)
            piece = text[:remaining] if text else ""
            vis_text = ""
            if visual is not None and visual_remaining > 0:
                vis_clean = desensitize_for_group(visual) if is_group else visual
                vis_text = _format_provider_value(vis_clean, max_chars=min(120, visual_remaining))
            if not piece and not vis_text:
                continue
            remaining -= len(piece)
            record: dict[str, Any] = {"provider_id": provider_id, "text": piece}
            if isinstance(processed, Mapping):
                # Keep structured sanitized dict ONLY when genuinely compact so raw
                # multi-kilobyte provider dicts never inflate LLM prompt context.
                try:
                    encoded_len = len(json.dumps(processed, ensure_ascii=False, separators=(",", ":")))
                except (TypeError, ValueError):
                    encoded_len = budget + 1
                if encoded_len <= min(280, budget):
                    record["data"] = processed
            if vis_text:
                record["visual_brief"] = vis_text
                visual_remaining = max(0, visual_remaining - len(vis_text))
            items.append(record)
            if piece:
                summary_chunks.append(piece)

        if not items:
            return {}
        combined = " | ".join(summary_chunks)[:budget]
        return {
            "scope": scope_str,
            "providers": items,
            "summary": combined,
        }

    async def collect_visual_brief(
        self,
        request_ctx: Any = None,
        *,
        scope: str = "private",
        max_chars: int = 160,
        max_providers: int = 3,
    ) -> str:
        """Collect compact visual scene briefs from active providers (O(1) when idle)."""
        if self._closed or not self._entries:
            return ""
        active = [entry for entry in self._active_entries() if entry.get_visual_brief is not None]
        if not active:
            return ""
        budget = max(32, int(max_chars))
        selected = active[: max(1, int(max_providers))]
        is_group = str(scope or "private").strip().lower() != "private"
        scope_str = "group" if is_group else "private"
        call_ctx = _enrich_provider_request_ctx(request_ctx, scope_str)

        async def _visual_one(entry: ContextProviderEntry) -> str:
            cb = entry.get_visual_brief
            if cb is None:
                return ""
            try:
                kwargs = _provider_scope_kwargs(cb, scope_str)
                args = (call_ctx,) if _positional_arity(cb) >= 1 else ()
                raw = await _invoke_with_timeout(cb, *args, timeout_seconds=entry.timeout_seconds, **kwargs)
            except Exception:
                return ""
            if raw in (None, "", [], {}):
                return ""
            clean = desensitize_for_group(raw) if is_group else raw
            return _format_provider_value(clean, max_chars=min(120, budget))

        results = await asyncio.gather(*(_visual_one(entry) for entry in selected), return_exceptions=False)
        chunks = [item for item in results if item]
        return " | ".join(chunks)[:budget]

    async def poll_proactive(
        self,
        request_ctx: Any = None,
        *,
        scope: str = "private",
    ) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        active = [entry for entry in self._active_entries() if entry.poll_proactive is not None]
        if not active:
            return []
        is_group = str(scope or "private").strip().lower() != "private"
        scope_str = "group" if is_group else "private"
        call_ctx = _enrich_provider_request_ctx(request_ctx, scope_str)

        async def _poll_one(entry: ContextProviderEntry) -> dict[str, Any] | None:
            cb = entry.poll_proactive
            if cb is None:
                return None
            try:
                kwargs = _provider_scope_kwargs(cb, scope_str)
                args = (call_ctx,) if _positional_arity(cb) >= 1 else ()
                raw = await _invoke_with_timeout(cb, *args, timeout_seconds=entry.timeout_seconds, **kwargs)
            except Exception:
                return None
            if raw in (None, "", [], {}):
                return None
            clean = desensitize_for_group(raw) if is_group else raw
            if clean in (None, "", [], {}):
                return None
            return {"provider_id": entry.provider_id, "signal": clean}

        results = await asyncio.gather(*(_poll_one(entry) for entry in active), return_exceptions=False)
        return [item for item in results if item is not None]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


@dataclass(frozen=True)
class EventSubscription:
    token: str
    topic: str
    callback: Callable[..., Any]
    subscriber_id: str
    is_active: Callable[[], Any] | None = None


class ExtensionEventBus:
    """Thread-safe neutral pub/sub bus with O(1) idle no-op and fault isolation."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._by_topic: dict[str, dict[str, EventSubscription]] = {}
        self._token_topic: dict[str, str] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending_tasks: set[Any] = set()
        self._deferred_events: deque[tuple[Any, ...]] = deque()
        self._closed = False
        self._capture_loop()

    def _capture_loop(self) -> asyncio.AbstractEventLoop | None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return None
        if not loop.is_closed():
            self._loop = loop
            self._flush_deferred_events(loop, same_thread=True)
            return loop
        return None

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> asyncio.AbstractEventLoop | None:
        """Bind an active asyncio event loop and replay any buffered async events."""
        if self._closed:
            return None
        target = loop
        if target is None:
            return self._capture_loop()
        if target.is_closed():
            return None
        self._loop = target
        try:
            running = asyncio.get_running_loop()
            same_thread = running is target
        except RuntimeError:
            same_thread = False
        if same_thread or target.is_running():
            self._flush_deferred_events(target, same_thread=same_thread)
        return target

    def _track_task(self, task_or_fut: Any) -> None:
        with self._lock:
            if self._closed:
                try:
                    task_or_fut.cancel()
                except Exception:
                    pass
                return
            self._pending_tasks.add(task_or_fut)

        def _consume(done: Any) -> None:
            with self._lock:
                self._pending_tasks.discard(done)
            try:
                done.exception()
            except BaseException:
                pass

        task_or_fut.add_done_callback(_consume)

    def _schedule_coro(
        self,
        loop: asyncio.AbstractEventLoop,
        coro: Any,
        *,
        same_thread: bool,
    ) -> bool:
        if self._closed or loop.is_closed():
            if inspect.iscoroutine(coro):
                coro.close()
            return False
        try:
            if same_thread:
                task = loop.create_task(coro)
                self._track_task(task)
                return True
            if loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(coro, loop)
                self._track_task(fut)
                return True
        except Exception:
            pass
        if inspect.iscoroutine(coro):
            coro.close()
        return False

    def _enqueue_deferred(self, item: tuple[Any, ...]) -> None:
        evicted: tuple[Any, ...] | None = None
        with self._lock:
            if self._closed:
                evicted = item
            else:
                if len(self._deferred_events) >= DEFAULT_DEFERRED_EVENT_LIMIT:
                    evicted = self._deferred_events.popleft()
                self._deferred_events.append(item)
        if evicted is not None and evicted[0] == "coro" and inspect.iscoroutine(evicted[1]):
            evicted[1].close()

    async def _run_deferred_coro(self, topic: str, subscriber_id: str, coro: Any, timeout_seconds: float) -> None:
        try:
            await asyncio.wait_for(coro, timeout=timeout_seconds)
        except Exception as exc:
            logger.debug(
                "[ExtensionBus] deferred event '%s' subscriber '%s' failed: %s",
                topic,
                subscriber_id,
                type(exc).__name__,
            )

    def _flush_deferred_events(self, loop: asyncio.AbstractEventLoop, *, same_thread: bool) -> None:
        if self._closed or not self._deferred_events:
            return
        with self._lock:
            if self._closed or not self._deferred_events:
                return
            items = list(self._deferred_events)
            self._deferred_events.clear()
        for item in items:
            kind = item[0]
            if kind == "emit":
                _, topic, payload, timeout_seconds, only_tokens = item
                coro = self.emit(
                    topic,
                    payload,
                    timeout_seconds=timeout_seconds,
                    _only_tokens=only_tokens,
                )
                self._schedule_coro(loop, coro, same_thread=same_thread)
            elif kind == "coro":
                _, pending_coro, topic, subscriber_id, timeout_seconds = item
                coro = self._run_deferred_coro(topic, subscriber_id, pending_coro, timeout_seconds)
                if not self._schedule_coro(loop, coro, same_thread=same_thread):
                    if inspect.iscoroutine(pending_coro):
                        pending_coro.close()

    def subscribe(
        self,
        topic: str,
        callback: Callable[..., Any],
        *,
        subscriber_id: str | None = None,
        is_active: Callable[[], Any] | None = None,
    ) -> str:
        if not isinstance(topic, str) or not topic.strip() or topic != topic.strip():
            raise ValueError("event topic must be a non-blank string")
        if not callable(callback):
            raise ValueError("event callback must be callable")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        sub_id = _clean_text(subscriber_id, 80) if subscriber_id else ""
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("extension event bus is closed")
            token = f"evt:{topic}:{uuid4().hex}"
            entry = EventSubscription(
                token=token,
                topic=topic,
                callback=callback,
                subscriber_id=sub_id or token,
                is_active=is_active,
            )
            self._by_topic.setdefault(topic, {})[token] = entry
            self._token_topic[token] = topic
            self._capture_loop()
            return token

    def unsubscribe(self, token: str) -> bool:
        if not isinstance(token, str) or not token:
            return False
        with self._lock:
            topic = self._token_topic.pop(token, None)
            if topic is None:
                return False
            bucket = self._by_topic.get(topic)
            if bucket is not None:
                bucket.pop(token, None)
                if not bucket:
                    self._by_topic.pop(topic, None)
            return True

    def has_subscribers(self, topic: str) -> bool:
        if self._closed:
            return False
        bucket = self._by_topic.get(topic)
        return bool(bucket)

    def _active_subscribers(self, topic: str) -> list[EventSubscription]:
        if self._closed or not self._by_topic.get(topic):
            return []
        with self._lock:
            if self._closed or not self._host_active():
                return []
            bucket = self._by_topic.get(topic)
            if not bucket:
                return []
            snapshot = tuple(bucket.values())
        return [entry for entry in snapshot if _check_is_active(entry.is_active)]

    async def emit(
        self,
        topic: str,
        payload: Any = None,
        *,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
        _only_tokens: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        """Emit an event to active subscribers, isolating errors and merging dict results."""
        if self._closed or not self._by_topic.get(topic):
            return {"results": [], "merged": {}}
        self._capture_loop()
        active = self._active_subscribers(topic)
        if _only_tokens is not None:
            active = [entry for entry in active if entry.token in _only_tokens]
        if not active:
            return {"results": [], "merged": {}}
        timeout = _validate_timeout(timeout_seconds)

        async def _deliver(entry: EventSubscription) -> dict[str, Any] | None:
            event_payload = deepcopy(payload) if isinstance(payload, (dict, list)) else payload
            try:
                arity = _event_callback_arity(entry.callback)
                if arity >= 2:
                    returned = await _invoke_with_timeout(
                        entry.callback,
                        topic,
                        event_payload,
                        timeout_seconds=timeout,
                    )
                elif arity == 0:
                    returned = await _invoke_with_timeout(entry.callback, timeout_seconds=timeout)
                else:
                    returned = await _invoke_with_timeout(
                        entry.callback,
                        event_payload,
                        timeout_seconds=timeout,
                    )
                if isinstance(returned, Mapping):
                    return dict(returned)
                return None
            except Exception as exc:
                logger.debug(
                    "[ExtensionBus] event '%s' subscriber '%s' failed: %s",
                    topic,
                    entry.subscriber_id,
                    type(exc).__name__,
                )
                return None

        outcomes = await asyncio.gather(*(_deliver(entry) for entry in active), return_exceptions=False)
        results: list[dict[str, Any]] = []
        merged: dict[str, Any] = {}
        for item in outcomes:
            if isinstance(item, dict):
                results.append(item)
                merged.update(item)
        return {"results": results, "merged": merged}

    def emit_nowait(
        self,
        topic: str,
        payload: Any = None,
        *,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> None:
        """Schedule async emission if a loop is running, or dispatch cross-thread / sync; O(1) if idle."""
        if not self.has_subscribers(topic):
            return
        timeout = _validate_timeout(timeout_seconds)
        loop = self._capture_loop()
        if loop is not None and not loop.is_closed():
            if self._schedule_coro(
                loop,
                self.emit(topic, payload, timeout_seconds=timeout),
                same_thread=True,
            ):
                return
        saved_loop = self._loop
        if saved_loop is not None and saved_loop.is_running() and not saved_loop.is_closed():
            self._flush_deferred_events(saved_loop, same_thread=False)
            if self._schedule_coro(
                saved_loop,
                self.emit(topic, payload, timeout_seconds=timeout),
                same_thread=False,
            ):
                return
        deferred_async_tokens: list[str] = []
        for entry in self._active_subscribers(topic):
            if inspect.iscoroutinefunction(entry.callback) or inspect.iscoroutinefunction(
                getattr(entry.callback, "__call__", None)
            ):
                deferred_async_tokens.append(entry.token)
                continue
            event_payload = deepcopy(payload) if isinstance(payload, (dict, list)) else payload
            try:
                arity = _event_callback_arity(entry.callback)
                res = (
                    entry.callback(topic, event_payload)
                    if arity >= 2
                    else entry.callback() if arity == 0 else entry.callback(event_payload)
                )
                if inspect.iscoroutine(res):
                    self._enqueue_deferred(("coro", res, topic, entry.subscriber_id, timeout))
                    logger.warning(
                        "[ExtensionBus] emit_nowait buffered coroutine from subscriber '%s' on topic '%s' until event loop binds",
                        entry.subscriber_id,
                        topic,
                    )
            except Exception:
                pass
        if deferred_async_tokens:
            buffered_payload = deepcopy(payload) if isinstance(payload, (dict, list)) else payload
            self._enqueue_deferred(
                ("emit", topic, buffered_payload, timeout, frozenset(deferred_async_tokens))
            )
            logger.warning(
                "[ExtensionBus] emit_nowait buffered %d async subscriber(s) on topic '%s' until event loop binds",
                len(deferred_async_tokens),
                topic,
            )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._by_topic.clear()
            self._token_topic.clear()
            pending = tuple(self._pending_tasks)
            self._pending_tasks.clear()
            deferred = tuple(self._deferred_events)
            self._deferred_events.clear()
        for task in pending:
            try:
                if not task.done():
                    task.cancel()
            except Exception:
                pass
        for item in deferred:
            if item and item[0] == "coro" and inspect.iscoroutine(item[1]):
                try:
                    item[1].close()
                except Exception:
                    pass


@dataclass(frozen=True)
class GatewayExtensionEntry:
    namespace: str
    token: str
    prefix: str
    http_handler: Callable[..., Any]
    ws_handler: Callable[..., Any] | None = None
    status_fn: Callable[..., Any] | None = None
    plugin_id: str = ""
    capabilities_key: str = ""
    feature_key: str = ""
    is_active: Callable[[], Any] | None = None
    mobile_manifest: dict[str, Any] = field(default_factory=dict)


class GatewayExtensionRegistry:
    """Thread-safe dynamic prefix mount & status registry for the mobile gateway."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, GatewayExtensionEntry] = {}
        self._closed = False

    def register(
        self,
        namespace: str,
        *,
        prefix: str,
        http_handler: Callable[..., Any],
        ws_handler: Callable[..., Any] | None = None,
        status_fn: Callable[..., Any] | None = None,
        plugin_id: str | None = None,
        capabilities_key: str | None = None,
        feature_key: str | None = None,
        is_active: Callable[[], Any] | None = None,
        mobile_manifest: Mapping[str, Any] | None = None,
    ) -> str:
        if not isinstance(namespace, str) or not _NAMESPACE_RE.fullmatch(namespace):
            raise ValueError("namespace must match ^[A-Za-z][A-Za-z0-9_-]{0,63}$")
        normalized_prefix = _normalize_prefix(prefix)
        if not callable(http_handler):
            raise ValueError("http_handler must be callable")
        for label, cb in (("ws_handler", ws_handler), ("status_fn", status_fn), ("is_active", is_active)):
            if cb is not None and not callable(cb):
                raise ValueError(f"{label} must be callable or None")
        cap_key = _clean_text(capabilities_key, 64) if capabilities_key else namespace
        feat_key = _clean_text(feature_key, 80) if feature_key else f"{namespace}_proxy"
        pid = _clean_text(plugin_id, 128) if plugin_id else ""
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("gateway extension registry is closed")
            for other_ns, existing in self._entries.items():
                if other_ns != namespace and existing.prefix == normalized_prefix and _check_is_active(existing.is_active):
                    raise ValueError(f"gateway prefix '{normalized_prefix}' is already mounted by '{other_ns}'")
            token = f"gw:{namespace}:{uuid4().hex}"
            self._entries[namespace] = GatewayExtensionEntry(
                namespace=namespace,
                token=token,
                prefix=normalized_prefix,
                http_handler=http_handler,
                ws_handler=ws_handler,
                status_fn=status_fn,
                plugin_id=pid,
                capabilities_key=cap_key,
                feature_key=feat_key,
                is_active=is_active,
                mobile_manifest=_normalize_mobile_manifest(mobile_manifest),
            )
            return token

    def unregister(self, token_or_namespace: str) -> bool:
        if not isinstance(token_or_namespace, str) or not token_or_namespace:
            return False
        with self._lock:
            if token_or_namespace in self._entries:
                del self._entries[token_or_namespace]
                return True
            for namespace, entry in tuple(self._entries.items()):
                if entry.token == token_or_namespace:
                    del self._entries[namespace]
                    return True
            return False

    def has_extensions(self) -> bool:
        return not self._closed and bool(self._entries)

    def active_extensions(self) -> list[GatewayExtensionEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            snapshot = sorted(self._entries.values(), key=lambda e: e.namespace)
        return [entry for entry in snapshot if _check_is_active(entry.is_active)]

    def match_prefix(self, path: str) -> tuple[GatewayExtensionEntry, str] | None:
        if self._closed or not self._entries or not isinstance(path, str) or not path.startswith("/"):
            return None
        active = self.active_extensions()
        if not active:
            return None
        # Longest prefix wins so nested extensions never shadow more specific mounts.
        active.sort(key=lambda e: (-len(e.prefix), e.namespace))
        for entry in active:
            if path == entry.prefix:
                return entry, "/"
            if path.startswith(entry.prefix + "/"):
                return entry, path[len(entry.prefix):]
        return None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


def _clean_finite_float(value: Any, *, lo: float, hi: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    if not math.isfinite(val) or val < lo or val > hi:
        return None
    return round(val, 5)


def _normalize_furniture_spec(
    raw: Any,
    *,
    card_id: str,
    title: str,
    default_theme_sync: bool,
) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError("card_spec['furniture'] must be a mapping or None")
    raw_model = _clean_text(raw.get("model"), 32).lower()
    raw_kind = _clean_text(raw.get("kind"), 48).lower()
    if not raw_model and raw_kind == "world_globe":
        raw_model = "globe"
    model = raw_model if raw_model in ALLOWED_FURNITURE_MODELS else ("globe" if raw_kind == "world_globe" else "pedestal")
    if raw_kind and _FURNITURE_KIND_RE.fullmatch(raw_kind):
        kind = raw_kind
    else:
        kind = "world_globe" if model == "globe" else "generic"
    label = _clean_text(raw.get("label"), 80) or title
    raw_accent = _clean_text(raw.get("accent"), 16)
    default_accent = "#4e8da8" if model == "globe" else "#507e7a"
    accent = raw_accent if _HEX_COLOR_RE.fullmatch(raw_accent) else default_accent
    action_label = _clean_text(raw.get("action_label"), 48)
    supports_theme_sync = bool(raw.get("supports_theme_sync", default_theme_sync))
    raw_station = _clean_text(raw.get("station_id"), 32).lower()
    if raw_station and _STATION_ID_RE.fullmatch(raw_station):
        station_id = raw_station
    elif kind == "world_globe" or model == "globe":
        station_id = DEFAULT_WORLD_GLOBE_STATION_ID
    else:
        seed = _clean_text(raw.get("station_seed"), 80) or f"{kind}:{card_id}"
        station_id = "ext-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]
    return {
        "kind": kind,
        "model": model,
        "label": label,
        "accent": accent,
        "action_label": action_label,
        "supports_theme_sync": supports_theme_sync,
        "station_id": station_id,
    }


def _sanitize_weather_field(raw: Any, *, is_group: bool) -> Any:
    if isinstance(raw, str):
        text = _clean_text(raw, 48)
        return desensitize_for_group(text) if is_group else text
    if isinstance(raw, Mapping):
        out: dict[str, Any] = {}
        code = _clean_text(raw.get("code"), 32).lower()
        if code:
            out["code"] = code
        label = _clean_text(raw.get("label") or raw.get("condition"), 48)
        if label:
            out["label"] = desensitize_for_group(label) if is_group else label
        temp = _clean_finite_float(raw.get("temp_c", raw.get("temperature_c")), lo=-90.0, hi=70.0)
        if temp is not None:
            out["temp_c"] = round(temp, 1)
        return out or None
    return None


def _sanitize_action_route(raw: Any) -> str:
    """Validate and normalize a safe relative query fragment (e.g. ``k=v``) without XSS/path hazards."""
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if text.startswith("?"):
        text = text[1:].strip()
    if not text or len(text) > 96:
        return ""
    if any(ch in text for ch in ("<", ">", '"', "'", "\\", "#", " ", "\r", "\n", "\t", ":")):
        return ""
    if ".." in text or "//" in text:
        return ""
    pairs: list[tuple[str, str]] = []
    for key, value in parse_qsl(text, keep_blank_values=False, strict_parsing=False):
        clean_k = str(key).strip()
        clean_v = str(value).strip()
        if not _ACTION_ROUTE_KEY_RE.match(clean_k) or not _ACTION_ROUTE_VAL_RE.match(clean_v):
            return ""
        pairs.append((clean_k, clean_v))
        if len(pairs) > 4:
            return ""
    return urlencode(pairs) if pairs else ""


def _sanitize_geo_point(raw: Any, *, is_group: bool, include_peer_metrics: bool = False) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    label = _clean_text(raw.get("label") or raw.get("city"), 48)
    region = _clean_text(raw.get("region"), 48)
    sub_label = "" if is_group else _clean_text(raw.get("sub_label"), 32)
    raw_cat = "" if is_group else _clean_text(raw.get("space_category"), 24).lower()
    space_category = raw_cat if raw_cat in ALLOWED_WORLD_SPACE_CATEGORIES else ""
    action_route = "" if is_group else _sanitize_action_route(raw.get("action_route"))
    if is_group:
        label = desensitize_for_group(label) if label else ""
        region = desensitize_for_group(region) if region else ""
    lat = _clean_finite_float(raw.get("lat", raw.get("latitude")), lo=-90.0, hi=90.0)
    lon = _clean_finite_float(raw.get("lon", raw.get("lng", raw.get("longitude"))), lo=-180.0, hi=180.0)
    tz = _clean_text(raw.get("tz") or raw.get("timezone"), 64)
    local_time = _clean_text(raw.get("local_time"), 32)
    solar_phase = _clean_text(raw.get("solar_phase"), 16).lower()
    if solar_phase not in ("day", "dawn", "dusk", "night"):
        solar_phase = ""
    weather = _sanitize_weather_field(raw.get("weather"), is_group=is_group)
    status_label = _clean_text(raw.get("status_label") or raw.get("status"), 48)
    if is_group and status_label:
        status_label = desensitize_for_group(status_label)
    if not label and not region and (lat is None or lon is None):
        return None
    point: dict[str, Any] = {
        "label": label or region,
        "lat": lat,
        "lon": lon,
        "tz": tz,
        "local_time": local_time,
        "weather": weather,
    }
    if region:
        point["region"] = region
    if sub_label:
        point["sub_label"] = sub_label
    if space_category:
        point["space_category"] = space_category
    if action_route:
        point["action_route"] = action_route
    if solar_phase:
        point["solar_phase"] = solar_phase
    if status_label:
        point["status_label"] = status_label
    if include_peer_metrics and not is_group:
        if raw.get("co_present") is not None:
            point["co_present"] = bool(raw.get("co_present"))
        dist = _clean_finite_float(raw.get("distance_km"), lo=0.0, hi=45000.0)
        if dist is not None:
            point["distance_km"] = round(dist, 1)
        tz_diff = _clean_finite_float(raw.get("tz_diff_hours", raw.get("timezone_diff_hours")), lo=-24.0, hi=24.0)
        if tz_diff is not None:
            point["tz_diff_hours"] = round(tz_diff, 1)
    return point


def sanitize_world_globe_telemetry(
    raw: Any,
    *,
    scope: str = "private",
    fallback_provider_id: str = "",
) -> dict[str, Any] | None:
    """Validate and sanitize neutral globe telemetry with strict group-scope privacy stripping."""
    if not isinstance(raw, Mapping):
        return None
    is_group = str(scope or "private").strip().casefold() != "private"
    provider_id = _clean_text(raw.get("provider_id"), 80) or _clean_text(fallback_provider_id, 80)
    updated_at = _clean_text(raw.get("updated_at"), 64)
    primary = _sanitize_geo_point(raw.get("primary"), is_group=is_group)
    if is_group and primary is not None:
        # Never expose exact coordinates in group scope.
        primary["lat"] = None
        primary["lon"] = None
    companion_peer = (
        None
        if is_group
        else _sanitize_geo_point(raw.get("companion_peer"), is_group=False, include_peer_metrics=True)
    )
    arc: dict[str, Any] | None = None
    if not is_group and isinstance(raw.get("arc"), Mapping):
        raw_arc = raw["arc"]
        dist = _clean_finite_float(raw_arc.get("distance_km"), lo=0.0, hi=45000.0)
        progress = _clean_finite_float(raw_arc.get("progress"), lo=0.0, hi=1.0)
        same_city = bool(raw_arc.get("same_city", False))
        active = bool(raw_arc.get("active", bool(primary and companion_peer and not same_city)))
        mode_label = _clean_text(raw_arc.get("mode_label"), 32)
        arc = {
            "active": active,
            "distance_km": round(dist, 1) if dist is not None else None,
            "same_city": same_city,
            "progress": round(progress, 3) if progress is not None else None,
            "mode_label": mode_label,
        }
    elif not is_group and primary is not None and companion_peer is not None:
        same_city = bool(companion_peer.get("co_present")) or (
            companion_peer.get("distance_km") is not None and companion_peer["distance_km"] <= 25.0
        )
        arc = {
            "active": not same_city,
            "distance_km": companion_peer.get("distance_km"),
            "same_city": same_city,
            "progress": None,
            "mode_label": "",
        }
    waypoints: list[dict[str, Any]] = []
    raw_waypoints = raw.get("waypoints")
    if not is_group and isinstance(raw_waypoints, (list, tuple)):
        for wp in raw_waypoints:
            if len(waypoints) >= 6:
                break
            if not isinstance(wp, Mapping):
                continue
            lat = _clean_finite_float(wp.get("lat", wp.get("latitude")), lo=-90.0, hi=90.0)
            lon = _clean_finite_float(wp.get("lon", wp.get("lng", wp.get("longitude"))), lo=-180.0, hi=180.0)
            if lat is None or lon is None:
                continue
            label = _clean_text(wp.get("label") or wp.get("name"), 40)
            waypoints.append({"lat": lat, "lon": lon, "label": label})
    top_action_route = "" if is_group else _sanitize_action_route(raw.get("action_route"))
    if primary is None and companion_peer is None and not waypoints:
        return None
    result: dict[str, Any] = {
        "provider_id": provider_id,
        "updated_at": updated_at,
        "primary": primary,
        "companion_peer": companion_peer,
        "arc": arc,
        "waypoints": waypoints,
    }
    if top_action_route:
        result["action_route"] = top_action_route
    return result


@dataclass(frozen=True)
class UIExtensionCardEntry:
    card_id: str
    token: str
    title: str
    subtitle: str
    route: str
    icon: str
    supports_theme_sync: bool
    priority: int
    is_active: Callable[[], Any] | None = None
    plugin_id: str = ""
    plugin: Any = None
    furniture: dict[str, Any] | None = None
    get_telemetry: Callable[..., Any] | None = None


class UIExtensionCardRegistry:
    """Thread-safe registry for optional companion cottage UI cards and room furniture extensions."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, UIExtensionCardEntry] = {}
        self._telemetry_cache: dict[tuple[str, str, str], tuple[float, dict[str, Any] | None]] = {}
        self._telemetry_lkg: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
        self._telemetry_timeout_state: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._closed = False

    def register(self, card_spec: Mapping[str, Any]) -> str:
        if not isinstance(card_spec, Mapping):
            raise ValueError("card_spec must be a mapping")
        card_id = _clean_text(card_spec.get("id"), 80)
        title = _clean_text(card_spec.get("title"), 80)
        if not card_id or not title:
            raise ValueError("UI extension card requires non-empty 'id' and 'title'")
        subtitle = _clean_text(card_spec.get("subtitle"), 160)
        route = _sanitize_route(card_spec.get("route") or "")
        raw_icon = _clean_text(card_spec.get("icon"), 48).lower()
        icon = raw_icon if (raw_icon and _ICON_RE.fullmatch(raw_icon)) else "puzzle"
        supports_theme_sync = bool(card_spec.get("supports_theme_sync", True))
        if card_spec.get("priority") is not None:
            priority = _validate_priority(card_spec.get("priority"))
        elif card_spec.get("order") is not None:
            order_val = _validate_priority(card_spec.get("order"))
            priority = 100 - order_val
        else:
            priority = 50
        is_active = card_spec.get("is_active")
        if is_active is not None and not callable(is_active):
            raise ValueError("card_spec['is_active'] must be callable or None")
        plugin_id = _clean_text(card_spec.get("plugin_id"), 120)
        plugin_obj = card_spec.get("plugin")
        furniture = _normalize_furniture_spec(
            card_spec.get("furniture"),
            card_id=card_id,
            title=title,
            default_theme_sync=supports_theme_sync,
        )
        get_telemetry = card_spec.get("get_telemetry")
        if get_telemetry is None and "telemetry_fn" in card_spec:
            get_telemetry = card_spec.get("telemetry_fn")
        if get_telemetry is not None and not callable(get_telemetry):
            raise ValueError("card_spec['get_telemetry'] must be callable or None")
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("UI extension card registry is closed")
            token = f"ui:{card_id}:{uuid4().hex}"
            self._entries[card_id] = UIExtensionCardEntry(
                card_id=card_id,
                token=token,
                title=title,
                subtitle=subtitle,
                route=route,
                icon=icon,
                supports_theme_sync=supports_theme_sync,
                priority=priority,
                is_active=is_active,
                plugin_id=plugin_id,
                plugin=plugin_obj,
                furniture=furniture,
                get_telemetry=get_telemetry,
            )
            self._telemetry_cache.clear()
            self._telemetry_lkg.clear()
            self._telemetry_timeout_state.clear()
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                self._telemetry_cache.clear()
                self._telemetry_lkg.clear()
                self._telemetry_timeout_state.clear()
                return True
            for card_id, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    del self._entries[card_id]
                    self._telemetry_cache.clear()
                    self._telemetry_lkg.clear()
                    self._telemetry_timeout_state.clear()
                    return True
            return False

    def _active_ordered_entries(self) -> list[UIExtensionCardEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.card_id))
        return [entry for entry in ordered if _check_is_active(entry.is_active)]

    def list_cards(self) -> list[dict[str, Any]]:
        cards: list[dict[str, Any]] = []
        for entry in self._active_ordered_entries():
            card: dict[str, Any] = {
                "id": entry.card_id,
                "title": entry.title,
                "subtitle": entry.subtitle,
                "route": entry.route,
                "icon": entry.icon,
                "supports_theme_sync": entry.supports_theme_sync,
            }
            if entry.plugin_id:
                card["plugin_id"] = entry.plugin_id
            if entry.furniture is not None:
                card["furniture"] = deepcopy(entry.furniture)
            if entry.get_telemetry is not None:
                card["has_telemetry"] = True
            cards.append(card)
        return cards

    def active_world_entries(self) -> list[UIExtensionCardEntry]:
        return [
            entry
            for entry in self._active_ordered_entries()
            if isinstance(entry.furniture, dict)
            and (entry.furniture.get("kind") == "world_globe" or entry.furniture.get("model") == "globe")
        ]

    def list_world_providers(self) -> list[dict[str, Any]]:
        providers: list[dict[str, Any]] = []
        for entry in self.active_world_entries():
            furniture = deepcopy(entry.furniture) if entry.furniture else {}
            providers.append({
                "provider_id": entry.card_id,
                "plugin_id": entry.plugin_id,
                "display_name": entry.title,
                "subtitle": entry.subtitle,
                "route": entry.route,
                "icon": entry.icon,
                "supports_theme_sync": bool(furniture.get("supports_theme_sync", entry.supports_theme_sync)),
                "action_label": str(furniture.get("action_label") or ""),
                "priority": entry.priority,
                "active": True,
                "has_telemetry": entry.get_telemetry is not None,
                "furniture": furniture,
            })
        return providers

    async def collect_world_globe(
        self,
        *,
        scope: str = "private",
        role_id: str = "",
        timeout_seconds: float = WORLD_GLOBE_TIMEOUT_SECONDS,
        cache_ttl_seconds: float = WORLD_GLOBE_CACHE_TTL_SECONDS,
        lkg_ttl_seconds: float = WORLD_GLOBE_LKG_TTL_SECONDS,
    ) -> dict[str, Any]:
        """Collect sanitized read-only globe telemetry with bounded timeout, TTL cache, and LKG fallback."""
        world_entries = self.active_world_entries()
        if not world_entries:
            return {
                "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                "connected": False,
                "provider": None,
                "telemetry": None,
            }
        entry = world_entries[0]
        furniture = deepcopy(entry.furniture) if entry.furniture else {}
        provider_meta = {
            "id": entry.card_id,
            "provider_id": entry.card_id,
            "plugin_id": entry.plugin_id,
            "title": entry.title,
            "display_name": entry.title,
            "subtitle": entry.subtitle,
            "route": entry.route,
            "icon": entry.icon,
            "supports_theme_sync": bool(furniture.get("supports_theme_sync", entry.supports_theme_sync)),
            "action_label": str(furniture.get("action_label") or ""),
            "furniture": furniture,
        }
        if entry.get_telemetry is None:
            return {
                "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                "connected": True,
                "provider": provider_meta,
                "telemetry": None,
            }
        normalized_scope = "group" if str(scope or "private").strip().casefold() != "private" else "private"
        clean_role = _clean_text(role_id, 160)
        cache_key = (entry.token, normalized_scope, clean_role)
        now_mono = time.monotonic()
        with self._lock:
            cached = self._telemetry_cache.get(cache_key)
            if cached is not None and (now_mono - cached[0]) <= max(0.0, float(cache_ttl_seconds)):
                return {
                    "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                    "connected": True,
                    "provider": provider_meta,
                    "telemetry": deepcopy(cached[1]),
                }

        timeout = _validate_timeout(timeout_seconds)
        lkg_ttl = max(0.0, float(lkg_ttl_seconds))
        req_ctx = {"scope": normalized_scope, "role_id": clean_role}
        raw_result: Any = None
        try:
            cb = entry.get_telemetry
            scope_kwargs: dict[str, Any] = {}
            if _accepts_kwarg(cb, "scope"):
                scope_kwargs["scope"] = normalized_scope
            if _accepts_kwarg(cb, "role_id"):
                scope_kwargs["role_id"] = clean_role
            arity = _positional_arity(cb)
            if arity == 0:
                raw_result = await _invoke_with_timeout(cb, timeout_seconds=timeout, **scope_kwargs)
            else:
                raw_result = await _invoke_with_timeout(cb, req_ctx, timeout_seconds=timeout, **scope_kwargs)
        except (asyncio.TimeoutError, TimeoutError) as exc:
            now_err = time.monotonic()
            lkg_snapshot: dict[str, Any] | None = None
            lkg_age: float | None = None
            emit_warn = False
            consecutive_timeouts = 1
            with self._lock:
                if not self._closed:
                    if len(self._telemetry_timeout_state) >= 32 and cache_key not in self._telemetry_timeout_state:
                        self._telemetry_timeout_state.clear()
                    state = self._telemetry_timeout_state.get(cache_key)
                    if state is None:
                        state = {"count": 0, "last_warn_at": None}
                        self._telemetry_timeout_state[cache_key] = state
                    state["count"] = int(state["count"]) + 1
                    consecutive_timeouts = state["count"]
                    last_warn_at = state["last_warn_at"]
                    if consecutive_timeouts >= 2 and (
                        last_warn_at is None
                        or (now_err - float(last_warn_at)) >= WORLD_GLOBE_TIMEOUT_WARN_INTERVAL_SECONDS
                    ):
                        state["last_warn_at"] = now_err
                        emit_warn = True
                    lkg_entry = self._telemetry_lkg.get(cache_key)
                    if lkg_entry is not None and lkg_ttl > 0.0:
                        age = max(0.0, now_err - lkg_entry[0])
                        if age <= lkg_ttl:
                            lkg_snapshot = deepcopy(lkg_entry[1])
                            lkg_age = round(age, 3)
                        else:
                            self._telemetry_lkg.pop(cache_key, None)
            if lkg_snapshot is not None:
                if emit_warn:
                    logger.warning(
                        "[ExtensionBus] world globe telemetry provider '%s' repeated timeout (count=%d); "
                        "serving LKG snapshot (age=%.1fs)",
                        entry.card_id,
                        consecutive_timeouts,
                        lkg_age or 0.0,
                    )
                else:
                    logger.debug(
                        "[ExtensionBus] world globe telemetry provider '%s' timed out transiently (count=%d); "
                        "serving LKG snapshot (age=%.1fs)",
                        entry.card_id,
                        consecutive_timeouts,
                        lkg_age or 0.0,
                    )
                return {
                    "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                    "connected": True,
                    "provider": provider_meta,
                    "telemetry": lkg_snapshot,
                    "stale": True,
                    "degraded": True,
                    "fallback_reason": "timeout",
                    "lkg_age_seconds": lkg_age,
                }
            if emit_warn:
                logger.warning(
                    "[ExtensionBus] world globe telemetry provider '%s' degraded safely after repeated timeout "
                    "(count=%d): %s",
                    entry.card_id,
                    consecutive_timeouts,
                    type(exc).__name__,
                )
            else:
                logger.debug(
                    "[ExtensionBus] world globe telemetry provider '%s' timed out transiently (count=%d, no LKG): %s",
                    entry.card_id,
                    consecutive_timeouts,
                    type(exc).__name__,
                )
            return {
                "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                "connected": True,
                "provider": provider_meta,
                "telemetry": None,
                "stale": False,
                "degraded": True,
                "fallback_reason": "timeout",
            }
        except Exception as exc:
            logger.warning(
                "[ExtensionBus] world globe telemetry provider '%s' degraded safely: %s",
                entry.card_id,
                type(exc).__name__,
            )
            raw_result = None

        sanitized = sanitize_world_globe_telemetry(
            raw_result,
            scope=normalized_scope,
            fallback_provider_id=entry.card_id,
        )
        now_done = time.monotonic()
        with self._lock:
            if not self._closed:
                self._telemetry_timeout_state.pop(cache_key, None)
                if len(self._telemetry_cache) >= 32:
                    self._telemetry_cache.clear()
                self._telemetry_cache[cache_key] = (now_done, deepcopy(sanitized))
                if sanitized is not None:
                    if len(self._telemetry_lkg) >= 32 and cache_key not in self._telemetry_lkg:
                        self._telemetry_lkg.clear()
                    self._telemetry_lkg[cache_key] = (now_done, deepcopy(sanitized))
        return {
            "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
            "connected": True,
            "provider": provider_meta,
            "telemetry": sanitized,
        }

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()
            self._telemetry_cache.clear()
            self._telemetry_lkg.clear()
            self._telemetry_timeout_state.clear()


@dataclass(frozen=True)
class MobileGameProviderEntry:
    provider_id: str
    token: str
    provider: Any
    priority: int = 50
    is_active: Callable[[], Any] | None = None
    namespace: str = ""


@dataclass(slots=True)
class MediaResolverProviderEntry:
    provider_id: str
    token: str
    resolve_fn: Callable[..., Any]
    can_handle_fn: Callable[[str], Any] | None
    priority: int
    is_active: Callable[[], Any] | None
    timeout_seconds: float
    namespace: str = ""
    description: str = ""


class MediaResolverRegistry:
    """Thread-safe CEP v1 registry for optional external media URL resolvers."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._host_active = host_active
        self._lock = threading.RLock()
        self._entries: dict[str, MediaResolverProviderEntry] = {}
        self._closed = False

    def register(
        self,
        provider_id: str,
        *,
        resolve: Callable[..., Any],
        can_handle: Callable[[str], Any] | None = None,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = 20.0,
        namespace: str | None = None,
        description: str = "",
    ) -> str:
        if not isinstance(provider_id, str) or not provider_id.strip() or provider_id != provider_id.strip():
            raise ValueError("provider_id must be a non-blank string")
        pid = provider_id
        if not callable(resolve):
            raise ValueError("resolve must be callable")
        if can_handle is not None and not callable(can_handle):
            raise ValueError("can_handle must be callable or None")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        prio = _validate_priority(priority)
        timeout = max(1.0, min(60.0, float(timeout_seconds)))
        ns = _derive_namespace(pid, namespace)
        desc = _clean_text(description, 160)
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("media resolver registry is closed")
            token = f"media:{pid}:{uuid4().hex}"
            self._entries[pid] = MediaResolverProviderEntry(
                provider_id=pid,
                token=token,
                resolve_fn=resolve,
                can_handle_fn=can_handle,
                priority=prio,
                is_active=is_active,
                timeout_seconds=timeout,
                namespace=ns,
                description=desc,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                return True
            for pid, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    del self._entries[pid]
                    return True
            return False

    def active_providers(self) -> list[MediaResolverProviderEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        return [entry for entry in ordered if _check_is_active(entry.is_active)]

    async def resolve_media(self, url: str, *, context: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """Try registered media resolvers in priority order; returns normalized dict or None."""
        cleaned = _clean_text(url, 2000)
        if not cleaned:
            return None
        ctx_copy = dict(context) if isinstance(context, Mapping) else {}
        for entry in self.active_providers():
            if entry.can_handle_fn is not None:
                try:
                    if not bool(entry.can_handle_fn(cleaned)):
                        continue
                except Exception:
                    continue
            try:
                kwargs = {"context": ctx_copy} if _accepts_kwarg(entry.resolve_fn, "context") else {}
                raw = await _invoke_with_timeout(
                    entry.resolve_fn, cleaned, timeout_seconds=entry.timeout_seconds, **kwargs,
                )
                if isinstance(raw, Mapping) and str(raw.get("source_url") or "").strip():
                    result = dict(raw)
                    result.setdefault("provider_id", entry.provider_id)
                    return result
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("CEP media resolver failed id=%s error=%s", entry.provider_id, type(exc).__name__)
                continue
        return None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


class MobileGameProviderRegistry:
    """Thread-safe registry for optional external mobile game providers."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, MobileGameProviderEntry] = {}
        self._closed = False

    def register(
        self,
        provider_id: str,
        provider: Any,
        *,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        namespace: str | None = None,
    ) -> str:
        if not isinstance(provider_id, str) or not provider_id.strip() or provider_id != provider_id.strip():
            raise ValueError("provider_id must be a non-blank string")
        if provider is None:
            raise ValueError("provider must not be None")
        if not (callable(getattr(provider, "mobile_status", None)) and callable(getattr(provider, "mobile_create_room", None))):
            raise ValueError("mobile game provider must expose callable mobile_status and mobile_create_room")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        prio = _validate_priority(priority)
        ns = _derive_namespace(provider_id, namespace)
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("mobile game provider registry is closed")
            token = f"game:{provider_id}:{uuid4().hex}"
            self._entries[provider_id] = MobileGameProviderEntry(
                provider_id=provider_id,
                token=token,
                provider=provider,
                priority=prio,
                is_active=is_active,
                namespace=ns,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                return True
            for provider_id, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    del self._entries[provider_id]
                    return True
            return False

    def active_entries(self) -> list[MobileGameProviderEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        return [entry for entry in ordered if _check_is_active(entry.is_active)]

    def active_providers(self) -> list[tuple[str, Any]]:
        return [(entry.provider_id, entry.provider) for entry in self.active_entries()]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


@dataclass(slots=True)
class MobileActionEntry:
    namespace: str
    action: str
    token: str
    handler: Callable[..., Any]
    description: str = ""
    timeout_seconds: float = 15.0
    is_active: Callable[[], Any] | None = None


class MobileActionRegistry:
    """Thread-safe CEP v1 RPC registry allowing server-less plugins to expose mobile actions."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[tuple[str, str], MobileActionEntry] = {}
        self._closed = False

    def register(
        self,
        namespace: str,
        action: str,
        *,
        handler: Callable[..., Any],
        description: str = "",
        timeout_seconds: float = 15.0,
        is_active: Callable[[], Any] | None = None,
    ) -> str:
        ns = str(namespace or "").strip().lower()
        act = str(action or "").strip()
        if not ns or not _NAMESPACE_RE.fullmatch(ns):
            raise ValueError("namespace must match ^[A-Za-z][A-Za-z0-9_-]{0,63}$")
        if not act or not _ACTION_NAME_RE.fullmatch(act):
            raise ValueError("action must match ^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
        if not callable(handler):
            raise ValueError("handler must be callable")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        timeout = max(1.0, min(60.0, _validate_timeout(timeout_seconds)))
        desc = _clean_text(description, 160)
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("mobile action registry is closed")
            token = f"act:{ns}:{act}:{uuid4().hex}"
            self._entries[(ns, act)] = MobileActionEntry(
                namespace=ns,
                action=act,
                token=token,
                handler=handler,
                description=desc,
                timeout_seconds=timeout,
                is_active=is_active,
            )
            return token

    def unregister(self, token_or_key: str) -> bool:
        if not isinstance(token_or_key, str) or not token_or_key:
            return False
        with self._lock:
            for key, entry in tuple(self._entries.items()):
                if token_or_key in (entry.token, f"{entry.namespace}.{entry.action}", f"{entry.namespace}:{entry.action}"):
                    del self._entries[key]
                    return True
            return False

    def active_actions(self, namespace: str | None = None) -> list[MobileActionEntry]:
        if self._closed or not self._entries:
            return []
        ns_filter = str(namespace or "").strip().lower() if namespace is not None else None
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (e.namespace, e.action))
        return [
            entry
            for entry in ordered
            if (ns_filter is None or entry.namespace == ns_filter) and _check_is_active(entry.is_active)
        ]

    def has_namespace(self, namespace: str) -> bool:
        ns = str(namespace or "").strip().lower()
        return bool(ns and self.active_actions(ns))

    async def invoke(
        self,
        namespace: str,
        action: str,
        payload: Mapping[str, Any] | None = None,
        *,
        auth_ctx: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        ns = str(namespace or "").strip().lower()
        act = str(action or "").strip()
        if (self._closed or not self._entries
                or not _NAMESPACE_RE.fullmatch(ns) or not _ACTION_NAME_RE.fullmatch(act)):
            raise KeyError(f"unknown_extension_action:{ns}.{act}")
        with self._lock:
            if self._closed or not self._host_active():
                raise KeyError(f"unknown_extension_action:{ns}.{act}")
            entry = self._entries.get((ns, act))
        if entry is None or not _check_is_active(entry.is_active):
            raise KeyError(f"unknown_extension_action:{ns}.{act}")
        body = dict(payload) if isinstance(payload, Mapping) else {}
        ctx = dict(auth_ctx) if isinstance(auth_ctx, Mapping) else {}
        kwargs = {"auth_ctx": ctx} if _accepts_kwarg(entry.handler, "auth_ctx") else {}
        raw = await _invoke_with_timeout(
            entry.handler, body, timeout_seconds=entry.timeout_seconds, **kwargs,
        )
        if isinstance(raw, Mapping):
            return dict(raw)
        return {"result": raw}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


class CompanionExtensionBus:
    """Unified CEP v1 microkernel coordinating all five extension registries."""

    protocol_version = CEP_PROTOCOL_VERSION

    def __init__(
        self,
        host_context: Any = None,
        *,
        host_active: Callable[[], bool] = lambda: True,
        owner: Any = None,
        install: bool = True,
    ):
        self.host_context = host_context
        self._host_active = host_active
        self.owner = owner
        self._closed = False
        self.context_providers = ContextProviderRegistry(host_active=self.is_live)
        self.events = ExtensionEventBus(host_active=self.is_live)
        self.gateway_extensions = GatewayExtensionRegistry(host_active=self.is_live)
        self.ui_cards = UIExtensionCardRegistry(host_active=self.is_live)
        self.mobile_game_providers = MobileGameProviderRegistry(host_active=self.is_live)
        self.media_resolvers = MediaResolverRegistry(host_active=self.is_live)
        self.mobile_actions = MobileActionRegistry(host_active=self.is_live)
        if install and host_context is not None:
            try:
                setattr(host_context, EXTENSION_BUS_ATTRIBUTE, self)
            except Exception:
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    def is_live(self) -> bool:
        if self._closed:
            return False
        if self.owner is not None and getattr(self.owner, "_terminated", False):
            return False
        try:
            return bool(self._host_active())
        except Exception:
            return False

    # Hook 1: ContextProviderRegistry
    def register_context_provider(
        self,
        provider_id: str,
        *,
        get_context: Callable[..., Any],
        get_visual_brief: Callable[..., Any] | None = None,
        poll_proactive: Callable[..., Any] | None = None,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> str:
        return self.context_providers.register(
            provider_id,
            get_context=get_context,
            get_visual_brief=get_visual_brief,
            poll_proactive=poll_proactive,
            priority=priority,
            is_active=is_active,
            timeout_seconds=timeout_seconds,
        )

    def unregister_context_provider(self, token_or_id: str) -> bool:
        return self.context_providers.unregister(token_or_id)

    # Hook 2: ExtensionEventBus
    def subscribe_event(
        self,
        topic: str,
        callback: Callable[..., Any],
        *,
        subscriber_id: str | None = None,
        is_active: Callable[[], Any] | None = None,
    ) -> str:
        return self.events.subscribe(topic, callback, subscriber_id=subscriber_id, is_active=is_active)

    def unsubscribe_event(self, token: str) -> bool:
        return self.events.unsubscribe(token)

    async def emit_event(
        self,
        topic: str,
        payload: Any = None,
        *,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        return await self.events.emit(topic, payload, timeout_seconds=timeout_seconds)

    def emit_event_nowait(
        self,
        topic: str,
        payload: Any = None,
        *,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> None:
        self.events.emit_nowait(topic, payload, timeout_seconds=timeout_seconds)

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None = None) -> asyncio.AbstractEventLoop | None:
        return self.events.bind_loop(loop)

    # Hook 3: GatewayExtensionRegistry
    def register_gateway_extension(
        self,
        namespace: str,
        *,
        prefix: str,
        http_handler: Callable[..., Any],
        ws_handler: Callable[..., Any] | None = None,
        status_fn: Callable[..., Any] | None = None,
        plugin_id: str | None = None,
        capabilities_key: str | None = None,
        feature_key: str | None = None,
        is_active: Callable[[], Any] | None = None,
        mobile_manifest: Mapping[str, Any] | None = None,
    ) -> str:
        return self.gateway_extensions.register(
            namespace,
            prefix=prefix,
            http_handler=http_handler,
            ws_handler=ws_handler,
            status_fn=status_fn,
            plugin_id=plugin_id,
            capabilities_key=capabilities_key,
            feature_key=feature_key,
            is_active=is_active,
            mobile_manifest=mobile_manifest,
        )

    def unregister_gateway_extension(self, token_or_namespace: str) -> bool:
        return self.gateway_extensions.unregister(token_or_namespace)

    # Hook 5: UIExtensionCardRegistry
    def register_ui_extension_card(self, card_spec: Mapping[str, Any]) -> str:
        return self.ui_cards.register(card_spec)

    def unregister_ui_extension_card(self, token_or_id: str) -> bool:
        return self.ui_cards.unregister(token_or_id)

    def list_ui_extension_cards(self) -> list[dict[str, Any]]:
        return self.ui_cards.list_cards()

    def list_world_providers(self) -> list[dict[str, Any]]:
        return self.ui_cards.list_world_providers()

    async def collect_world_globe(
        self,
        *,
        scope: str = "private",
        role_id: str = "",
        timeout_seconds: float = WORLD_GLOBE_TIMEOUT_SECONDS,
        cache_ttl_seconds: float = WORLD_GLOBE_CACHE_TTL_SECONDS,
        lkg_ttl_seconds: float = WORLD_GLOBE_LKG_TTL_SECONDS,
    ) -> dict[str, Any]:
        return await self.ui_cards.collect_world_globe(
            scope=scope,
            role_id=role_id,
            timeout_seconds=timeout_seconds,
            cache_ttl_seconds=cache_ttl_seconds,
            lkg_ttl_seconds=lkg_ttl_seconds,
        )

    # External Mobile Game Provider Hook
    def register_mobile_game_provider(
        self,
        provider_id: str,
        provider: Any,
        *,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        namespace: str | None = None,
    ) -> str:
        return self.mobile_game_providers.register(
            provider_id,
            provider,
            priority=priority,
            is_active=is_active,
            namespace=namespace,
        )

    def unregister_mobile_game_provider(self, token_or_id: str) -> bool:
        return self.mobile_game_providers.unregister(token_or_id)

    # External Media Resolver Provider Hook
    def register_media_resolver(
        self,
        provider_id: str,
        *,
        resolve: Callable[..., Any],
        can_handle: Callable[[str], Any] | None = None,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = 20.0,
        namespace: str | None = None,
        description: str = "",
    ) -> str:
        return self.media_resolvers.register(
            provider_id,
            resolve=resolve,
            can_handle=can_handle,
            priority=priority,
            is_active=is_active,
            timeout_seconds=timeout_seconds,
            namespace=namespace,
            description=description,
        )

    def unregister_media_resolver(self, token_or_id: str) -> bool:
        return self.media_resolvers.unregister(token_or_id)

    async def resolve_external_media(self, url: str, *, context: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        return await self.media_resolvers.resolve_media(url, context=context)

    # External Mobile Action RPC Hook
    def register_mobile_action(
        self,
        namespace: str,
        action: str,
        *,
        handler: Callable[..., Any],
        description: str = "",
        timeout_seconds: float = 15.0,
        is_active: Callable[[], Any] | None = None,
    ) -> str:
        return self.mobile_actions.register(
            namespace,
            action,
            handler=handler,
            description=description,
            timeout_seconds=timeout_seconds,
            is_active=is_active,
        )

    def unregister_mobile_action(self, token_or_key: str) -> bool:
        return self.mobile_actions.unregister(token_or_key)

    async def invoke_mobile_action(
        self,
        namespace: str,
        action: str,
        payload: Mapping[str, Any] | None = None,
        *,
        auth_ctx: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self.mobile_actions.invoke(namespace, action, payload, auth_ctx=auth_ctx)

    def has_active_namespace(self, namespace: str) -> bool:
        ns = str(namespace or "").strip().lower()
        if not ns:
            return False
        if any(entry.namespace.lower() == ns for entry in self.gateway_extensions.active_extensions()):
            return True
        if self.mobile_actions.has_namespace(ns):
            return True
        if any(entry.namespace.lower() == ns for entry in self.media_resolvers.active_providers()):
            return True
        if any(entry.namespace.lower() == ns for entry in self.mobile_game_providers.active_entries()):
            return True
        return False

    def mobile_extension_catalog(self) -> dict[str, Any]:
        gw_list = [
            {
                "namespace": entry.namespace,
                "prefix": entry.prefix,
                "capabilities_key": entry.capabilities_key,
                "feature_key": entry.feature_key,
                "has_ws": entry.ws_handler is not None,
                "manifest": deepcopy(entry.mobile_manifest),
            }
            for entry in self.gateway_extensions.active_extensions()
        ]
        actions_by_ns: dict[str, list[dict[str, str]]] = {}
        for entry in self.mobile_actions.active_actions():
            actions_by_ns.setdefault(entry.namespace, []).append(
                {"action": entry.action, "description": entry.description}
            )
        media_list = [
            {
                "provider_id": entry.provider_id,
                "namespace": entry.namespace,
                "description": entry.description,
                "priority": entry.priority,
            }
            for entry in self.media_resolvers.active_providers()
        ]
        game_list = [
            {
                "provider_id": entry.provider_id,
                "namespace": entry.namespace,
            }
            for entry in self.mobile_game_providers.active_entries()
        ]
        return {
            "cep_version": self.protocol_version,
            "gateway_extensions": gw_list,
            "actions": actions_by_ns,
            "media_resolvers": media_list,
            "game_providers": game_list,
        }

    def close(self) -> None:
        self._closed = True
        self.context_providers.close()
        self.events.close()
        self.gateway_extensions.close()
        self.ui_cards.close()
        self.mobile_game_providers.close()
        self.media_resolvers.close()
        self.mobile_actions.close()
        if self.host_context is not None and getattr(self.host_context, EXTENSION_BUS_ATTRIBUTE, None) is self:
            try:
                delattr(self.host_context, EXTENSION_BUS_ATTRIBUTE)
            except Exception:
                pass


def extension_bus_for(host_context: Any) -> CompanionExtensionBus | None:
    """Return the active CompanionExtensionBus attached to ``host_context``, if any."""
    if host_context is None:
        return None
    bus = getattr(host_context, EXTENSION_BUS_ATTRIBUTE, None)
    if isinstance(bus, CompanionExtensionBus) and bus.is_live():
        return bus
    return None


def shared_extension_bus(
    host_context: Any,
    *,
    host_active: Callable[[], bool] = lambda: True,
    owner: Any = None,
    claim: bool = True,
) -> CompanionExtensionBus:
    """Return the single live CompanionExtensionBus for this host generation."""
    try:
        active = bool(host_active())
    except Exception:
        active = False
    if not active:
        return CompanionExtensionBus(host_context, host_active=host_active, owner=owner, install=False)
    existing = getattr(host_context, EXTENSION_BUS_ATTRIBUTE, None) if host_context is not None else None
    existing_live = isinstance(existing, CompanionExtensionBus) and existing.is_live()
    if existing_live:
        if owner is None or existing.owner is owner:
            return existing
        if not claim:
            return CompanionExtensionBus(host_context, host_active=host_active, owner=owner, install=False)
    return CompanionExtensionBus(host_context, host_active=host_active, owner=owner, install=True)


__all__ = [
    "ALLOWED_FURNITURE_MODELS",
    "CEP_PROTOCOL_VERSION",
    "CompanionExtensionBus",
    "ContextProviderEntry",
    "ContextProviderRegistry",
    "DEFAULT_CONTEXT_MAX_CHARS",
    "DEFAULT_DEFERRED_EVENT_LIMIT",
    "DEFAULT_PROVIDER_TIMEOUT_SECONDS",
    "DEFAULT_WORLD_GLOBE_STATION_ID",
    "EXTENSION_BUS_ATTRIBUTE",
    "EventSubscription",
    "ExtensionEventBus",
    "GROUP_PRIVATE_FIELD_NAMES",
    "GatewayExtensionEntry",
    "GatewayExtensionRegistry",
    "MobileActionEntry",
    "MobileActionRegistry",
    "MobileGameProviderEntry",
    "MobileGameProviderRegistry",
    "RESERVED_GATEWAY_PREFIXES",
    "STANDARD_EVENT_TOPICS",
    "UIExtensionCardEntry",
    "UIExtensionCardRegistry",
    "WORLD_GLOBE_CACHE_TTL_SECONDS",
    "WORLD_GLOBE_LKG_TTL_SECONDS",
    "WORLD_GLOBE_TELEMETRY_SCHEMA",
    "WORLD_GLOBE_TIMEOUT_SECONDS",
    "desensitize_for_group",
    "extension_bus_for",
    "sanitize_world_globe_telemetry",
    "shared_extension_bus",
]
