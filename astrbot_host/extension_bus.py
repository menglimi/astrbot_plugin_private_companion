"""Zero-dependency generic microkernel for optional companion extensions (CEP v2).

This module provides thread-safe, hot-pluggable registration points for optional
extensions without hardcoding any third-party plugin identifiers. When no
extensions are registered, every lookup, context collection, event emission,
external state query, activity lease check, afterglow query, proactive ability
evaluation, gateway dispatch, and UI card query short-circuits in O(1) with zero
background loops, zero network probes, and zero prompt overhead.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping
import contextvars
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import hmac
import inspect
import json
import logging
import math
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode
from uuid import uuid4

from companion_v2.cep import (
    ALLOWED_CONTRIBUTION_SLOTS,
    ActivityEventBus,
    CEP_PROTOCOL_TAG as CEP_V25_PROTOCOL_TAG,
    CEP_PROTOCOL_VERSION as CEP_V25_PROTOCOL_VERSION,
    CepContributionRegistry,
)
from companion_v2.cep.capabilities import (
    EXTENSION_CAPABILITY_DECISION_INFER,
    EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE,
    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
    VisionCaptionCache,
)


logger = logging.getLogger(__name__)


def _safe_token_equal(expected: Any, candidate: Any) -> bool:
    if not isinstance(expected, str) or not isinstance(candidate, str):
        return False
    if not expected or not candidate:
        return False
    return hmac.compare_digest(
        expected.encode("utf-8", "surrogatepass"),
        candidate.encode("utf-8", "surrogatepass"),
    )

CEP_V1_PROTOCOL_VERSION = "cep.v1"
CEP_V2_PROTOCOL_VERSION = "cep.v2"
CEP_PROTOCOL_VERSION = CEP_V2_PROTOCOL_VERSION
SUPPORTED_CEP_VERSIONS = (CEP_V1_PROTOCOL_VERSION, CEP_V2_PROTOCOL_VERSION, CEP_V25_PROTOCOL_TAG)
_CEP_VERSION_RE = re.compile(r"^cep\.v[0-9]+(?:\.[0-9]+)?$")
_CEP_BARE_VERSION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
EXTERNAL_STATE_PROTOCOL_VERSION = "companion.external-state.v1"
EXTERNAL_PROACTIVE_PROTOCOL_VERSION = "companion.external-proactive.v1"
GAME_SESSION_PROTOCOL_VERSION = "companion.game-session.v1"
EXTENSION_ARTIFACT_PROTOCOL_VERSION = "companion.extension-artifact.v1"
CAPABILITY_PANEL_PROTOCOL_VERSION = "companion.capability-panel.v1"
CAPABILITY_STATUS_SCHEMA = "companion.capability-status.v1"
SERVICE_PROVIDER_PROTOCOL_VERSION = "companion.service-provider.v1"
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

EXTERNAL_STATE_MAX_SUMMARY_CHARS = 160
EXTERNAL_STATE_DEFAULT_TTL_SECONDS = 900
EXTERNAL_STATE_MIN_TTL_SECONDS = 10
EXTERNAL_STATE_MAX_TTL_SECONDS = 86400
EXTERNAL_STATE_MAX_SLOTS = 256
ALLOWED_BUSY_HINTS = frozenset({"none", "soft", "hard"})

ACTIVITY_LEASE_MIN_TTL_SECONDS = 60
ACTIVITY_LEASE_MAX_TTL_SECONDS = 1800
ACTIVITY_LEASE_DEFAULT_TTL_SECONDS = 300
ACTIVITY_LEASE_MAX_ENTRIES = 128

AFTERGLOW_MAX_SUMMARY_CHARS = 300
AFTERGLOW_MAX_MOOD_CUE_CHARS = 80
AFTERGLOW_DEFAULT_TTL_SECONDS = 7200
AFTERGLOW_MIN_TTL_SECONDS = 60
AFTERGLOW_MAX_TTL_SECONDS = 86400
AFTERGLOW_MAX_ENTRIES = 128

ALLOWED_PROACTIVE_URGENCIES = frozenset({"ambient", "timely"})
FORBIDDEN_EXTERNAL_PROACTIVE_URGENCIES = frozenset({"user_explicit"})
PROACTIVE_ABILITY_MIN_COOLDOWN_HOURS = 0.1
PROACTIVE_ABILITY_MAX_COOLDOWN_HOURS = 168.0
PROACTIVE_SIGNAL_LEDGER_MAX = 512

EXTENSION_CAPABILITY_ARTIFACTS_READ = "artifacts.read"
EXTENSION_CAPABILITY_IMAGE_GENERATE = "image.generate"
EXTENSION_CAPABILITY_SCENE_REPLY = "scene_chat.reply"
EXTENSION_CAPABILITY_SCENE_DELIVER = "scene_chat.deliver"
EXTENSION_CAPABILITY_ROLE_ACTIVITIES_READ = "role_activities.read"
EXTENSION_CAPABILITY_TOGETHER_TOOLS = "together.tools"
EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ = "device_context.read"
EXTENSION_CAPABILITY_PROACTIVE_SIGNAL = "proactive.signal"
EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE = "external_state.write"
EXTENSION_CAPABILITY_EXTERNAL_STATE_READ = "external_state.read"
EXTENSION_CAPABILITY_ACTIVITY_LEASE = "activity_lease.manage"
EXTENSION_CAPABILITY_AFTERGLOW_RECORD = "afterglow.record"
EXTENSION_CAPABILITY_PROACTIVE_ABILITY = "proactive.ability"
EXTENSION_CAPABILITY_ROOM_SYNC = "room_state.sync"
EXTENSION_CAPABILITY_MEDIA_MOMENT = "media_moment.submit"
EXTENSION_CAPABILITY_ALBUM_WRITE = "album.write"
EXTENSION_CAPABILITY_ROLE_IDENTITY_READ = "role_identity.read"
EXTENSION_CAPABILITY_MEMORY_SYNC = "memory.sync"
EXTENSION_CAPABILITY_ROLE_CONTEXT_READ = "role_context.read"

ALLOWED_EXTENSION_DATA_CAPABILITIES = frozenset({
    EXTENSION_CAPABILITY_ARTIFACTS_READ,
    EXTENSION_CAPABILITY_IMAGE_GENERATE,
    EXTENSION_CAPABILITY_SCENE_REPLY,
    EXTENSION_CAPABILITY_SCENE_DELIVER,
    EXTENSION_CAPABILITY_ROLE_ACTIVITIES_READ,
    EXTENSION_CAPABILITY_TOGETHER_TOOLS,
    EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ,
    EXTENSION_CAPABILITY_PROACTIVE_SIGNAL,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE,
    EXTENSION_CAPABILITY_EXTERNAL_STATE_READ,
    EXTENSION_CAPABILITY_ACTIVITY_LEASE,
    EXTENSION_CAPABILITY_AFTERGLOW_RECORD,
    EXTENSION_CAPABILITY_PROACTIVE_ABILITY,
    EXTENSION_CAPABILITY_ROOM_SYNC,
    EXTENSION_CAPABILITY_MEDIA_MOMENT,
    EXTENSION_CAPABILITY_ALBUM_WRITE,
    EXTENSION_CAPABILITY_ROLE_IDENTITY_READ,
    EXTENSION_CAPABILITY_MEMORY_SYNC,
    EXTENSION_CAPABILITY_ROLE_CONTEXT_READ,
    EXTENSION_CAPABILITY_DECISION_INFER,
    EXTENSION_CAPABILITY_MEDIA_VISION_READ,
    EXTENSION_CAPABILITY_MEDIA_VISION_WRITE,
})

_CAPABILITY_ALIASES: dict[str, str] = {
    EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE: EXTENSION_CAPABILITY_IMAGE_GENERATE,
}

ALLOWED_CAPABILITY_SLOTS = frozenset({
    "understanding.web",
    "understanding.voice",
    "understanding.image",
    "understanding.video",
    "understanding.file",
    "models.search",
    "models.voice",
    "action.capabilities",
    "perception.external",
})
ALLOWED_SERVICE_TYPES = frozenset({
    "web.fetch_article",
    "audio.transcribe",
})
ALLOWED_CAPABILITY_SETTING_TYPES = frozenset({
    "bool",
    "int",
    "float",
    "select",
    "text_readonly",
})
ALLOWED_CAPABILITY_ICONS = frozenset({
    "activity",
    "alert-triangle",
    "arrow-up-right",
    "audio-lines",
    "audio-waveform",
    "ban",
    "book-open",
    "bot",
    "box",
    "broom",
    "camera",
    "check",
    "check-circle",
    "circle-check",
    "circle-x",
    "clock",
    "cloud",
    "compass",
    "cpu",
    "database",
    "download",
    "ear",
    "eraser",
    "external-link",
    "eye",
    "file",
    "file-text",
    "flame",
    "folder",
    "gauge",
    "globe",
    "hard-drive",
    "headphones",
    "heart-pulse",
    "image",
    "info",
    "layers",
    "link",
    "list-checks",
    "log-out",
    "mic",
    "monitor",
    "network",
    "play",
    "plug",
    "power",
    "puzzle",
    "radar",
    "radio",
    "refresh-cw",
    "rotate-cw",
    "scan",
    "search",
    "server",
    "settings",
    "shield",
    "shield-check",
    "sliders",
    "sliders-horizontal",
    "smartphone",
    "sparkles",
    "square",
    "stethoscope",
    "terminal",
    "trash",
    "trash-2",
    "upload",
    "video",
    "volume-2",
    "wand-2",
    "waveform",
    "wifi",
    "wind",
    "wrench",
    "x-circle",
    "zap",
})
CAPABILITY_PANEL_STATUS_TIMEOUT_SECONDS = 1.5
CAPABILITY_PANEL_CACHE_TTL_SECONDS = 3.0
CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS = 10.0
CAPABILITY_PANEL_MAX_SETTINGS = 12
CAPABILITY_PANEL_MAX_ACTIONS = 4
CAPABILITY_PANEL_MAX_SECONDARY_SLOTS = 2
CAPABILITY_PANEL_MAX_TITLE_CHARS = 48
CAPABILITY_PANEL_MAX_SUBTITLE_CHARS = 120
SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS = 60.0
SERVICE_ARTICLE_MAX_CHARS = 24000
SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS = 8192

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
    "living",
    "living_room",
    "kitchen",
    "study",
    "balcony",
    "bathroom",
    "music",
    "studio",
    "yard",
    "cafe",
    "outdoor",
    "outing",
    "transit",
    "commute",
    "other",
})
_ACTION_ROUTE_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_ACTION_ROUTE_VAL_RE = re.compile(r"^[A-Za-z0-9_.-]{1,48}$")
_FURNITURE_KIND_RE = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_STATION_ID_RE = re.compile(r"^ext-[0-9a-f]{24}$")
_STATE_NS_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_STATE_SLOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_ABILITY_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_EXTENSION_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
_PANEL_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,79}$")
_SETTING_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_ACTION_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")
_PROVIDER_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
_FORBIDDEN_SETTING_SUBSTRINGS = (
    "secret",
    "password",
    "passwd",
    "token",
    "cookie",
    "credential",
    "apikey",
    "api_key",
    "private_key",
    "access_key",
    "bearer",
    "proxy",
    "whitelist",
    "allowed_users",
    "admin_only",
    "enable_evaluate",
    "enable_upload",
    "block_private_network",
)
_FORBIDDEN_SETTING_TOKENS = frozenset({
    "key",
    "keys",
    "path",
    "paths",
    "dir",
    "dirs",
    "pwd",
    "cert",
    "pem",
    "auth",
    "cred",
    "creds",
})
_URL_CREDS_RE = re.compile(r"://[^/\s:@]{1,128}:[^/\s@]{1,256}@")
_SECRET_TOKEN_RE = re.compile(
    r"(?:(?:sk|pk|rk|ghp|gho|ghu|ghs|xox[baprs]|AIza)-[A-Za-z0-9._-]{8,}|Bearer\s+[A-Za-z0-9._~+/-]{10,})",
    re.IGNORECASE,
)
_WIN_PATH_RE = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s\"'<>|]{2,}")
_UNIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_/#])/(?:Users|home|root|etc|var|tmp|opt|srv|mnt|proc|sys|private)/[^\s\"'<>|]+"
)
_UNC_PATH_RE = re.compile(r"\\\\[A-Za-z0-9._-]+\\[^\s\"'<>|]+")
_SERVICE_INVOKE_STACK: contextvars.ContextVar[frozenset[tuple[str, str]]] = contextvars.ContextVar(
    "cep_service_invoke_stack",
    default=frozenset(),
)

STANDARD_EVENT_TOPICS = frozenset({
    "device.context_updated",
    "moment.created",
    "role.state_changed",
    "activity.interaction",
    "media.generated",
    "world.presence_changed",
    "external.state.updated",
    "external.activity.changed",
    "external.afterglow.recorded",
    "game.session.ended",
    "proactive.contact.delivered",
    "turn.semantics_resolved",
    "room.state_synced",
    "extension.media_moment.active_chat",
    "extension.permissions_changed",
    "vision.caption.ready",
    "vision.caption.lookup",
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


def _normalize_scope(scope: Any) -> str:
    if scope is None:
        return "private"
    if not isinstance(scope, str):
        raise ValueError("scope must be 'private' or 'group'")
    cleaned = scope.strip().lower()
    if cleaned not in ("private", "group"):
        raise ValueError("scope must be 'private' or 'group'")
    return cleaned


def _normalize_optional_id(value: Any, *, label: str, max_len: int = 160, required: bool = False) -> str:
    if value is None:
        if required:
            raise ValueError(f"{label} is required")
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    text = value.strip()
    if not text:
        if required:
            raise ValueError(f"{label} must be a non-empty string")
        return ""
    if len(text) > max_len or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError(f"{label} contains invalid characters or exceeds {max_len} chars")
    return text


def _clamp_ttl(value: Any, *, lo: float, hi: float, default: float, label: str = "ttl_seconds") -> float:
    if value is None:
        return float(default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be a positive finite number")
    return max(float(lo), min(float(hi), float(value)))


def _sanitize_json_value(value: Any, *, depth: int = 0, max_depth: int = 3, max_str: int = 200) -> Any:
    if depth > max_depth or value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return _clean_text(value, max_str)
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for raw_k, raw_v in value.items():
            if len(out) >= 24:
                break
            k = _clean_text(str(raw_k or ""), 64)
            if not k:
                continue
            cleaned = _sanitize_json_value(raw_v, depth=depth + 1, max_depth=max_depth, max_str=max_str)
            if cleaned is not None:
                out[k] = cleaned
        return out
    if isinstance(value, (list, tuple)):
        items = []
        for item in value[:16]:
            cleaned = _sanitize_json_value(item, depth=depth + 1, max_depth=max_depth, max_str=max_str)
            if cleaned is not None:
                items.append(cleaned)
        return items
    return _clean_text(str(value), max_str)


def _sanitize_bounded_mapping(
    raw: Any,
    *,
    max_keys: int = 24,
    max_depth: int = 3,
    max_str: int = 200,
    max_bytes: int = 2048,
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, Any] = {}
    for raw_k, raw_v in raw.items():
        if len(out) >= max_keys:
            break
        key = _clean_text(str(raw_k or ""), 64)
        if not key:
            continue
        cleaned = _sanitize_json_value(raw_v, depth=1, max_depth=max_depth, max_str=max_str)
        if cleaned in (None, "", [], {}):
            continue
        candidate = {**out, key: cleaned}
        try:
            encoded = json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            continue
        if len(encoded.encode("utf-8")) > max_bytes:
            break
        out[key] = cleaned
    return out


def _clean_tag_tuple(
    raw: Any,
    *,
    max_items: int = 16,
    max_len: int = 48,
    lowercase: bool = True,
) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        return ()
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        if len(result) >= max_items:
            break
        if not isinstance(item, str):
            continue
        cleaned = _clean_text(item, max_len)
        if lowercase:
            cleaned = cleaned.lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return tuple(result)


def _plugin_id_from(plugin: Any) -> str:
    if isinstance(plugin, str):
        return _clean_text(plugin, 120)
    if plugin is None:
        return ""
    for attr in ("plugin_id", "root_dir_name", "name"):
        val = getattr(plugin, attr, None)
        if isinstance(val, str) and val.strip():
            return _clean_text(val, 120)
    cls_name = getattr(type(plugin), "__name__", "")
    return _clean_text(cls_name, 120)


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
    stability: str = "turn_dynamic"
    cache_ttl_seconds: float = 0.0
    owner_extension_id: str = ""


_CONTRACT_EXCEPTION_TYPES = (TypeError, AttributeError, NameError)
_CONTRACT_WARN_INTERVAL_SECONDS = 300.0
_CONTRACT_WARN_MAX_KEYS = 64
_CONTRACT_WARN_DETAIL_LIMIT = 160


class ContextProviderRegistry:
    """Thread-safe registry for optional dynamic user-side context providers."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        contract_warn_interval_seconds: float = _CONTRACT_WARN_INTERVAL_SECONDS,
        monotonic_clock: Callable[[], float] = time.monotonic,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, ContextProviderEntry] = {}
        self._cache: dict[tuple, tuple[float, str]] = {}
        self._contract_warn_interval = max(0.0, float(contract_warn_interval_seconds))
        self._clock = monotonic_clock
        self._contract_warns: dict[tuple[str, str, str], tuple[float, int]] = {}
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
        stability: str = "turn_dynamic",
        cache_ttl_seconds: float = 0.0,
        owner_extension_id: str = "",
    ) -> str:
        if stability not in ("stable", "session", "turn_dynamic"):
            raise ValueError("unknown context provider stability")
        ttl = float(cache_ttl_seconds or 0)
        if not math.isfinite(ttl) or ttl < 0:
            raise ValueError("cache_ttl_seconds must be finite and non-negative")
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
            self._evict(provider_id)
            self._entries[provider_id] = ContextProviderEntry(
                provider_id=provider_id,
                token=token,
                get_context=get_context,
                get_visual_brief=get_visual_brief,
                poll_proactive=poll_proactive,
                priority=prio,
                is_active=is_active,
                timeout_seconds=timeout,
                stability=stability,
                cache_ttl_seconds=ttl if stability != "turn_dynamic" else 0.0,
                owner_extension_id=_clean_text(owner_extension_id, 120) if owner_extension_id else provider_id,
            )
            return token

    def _evict(self, provider_id: str) -> None:
        with self._lock:
            for key in tuple(self._cache):
                if key[0] == provider_id:
                    del self._cache[key]
            for warn_key in tuple(self._contract_warns):
                if warn_key[0] == provider_id:
                    del self._contract_warns[warn_key]

    def _log_provider_exception(self, provider_id: str, hook: str, exc: Exception) -> None:
        exc_type = type(exc).__name__
        if isinstance(exc, _CONTRACT_EXCEPTION_TYPES):
            detail = _clean_text(str(exc), _CONTRACT_WARN_DETAIL_LIMIT)
            key = (provider_id, hook, exc_type)
            now = self._clock()
            emit_warn = False
            suppressed = 0
            with self._lock:
                prev = self._contract_warns.get(key)
                if prev is None or (now - prev[0]) >= self._contract_warn_interval:
                    emit_warn = True
                    suppressed = prev[1] if prev is not None else 0
                    self._contract_warns[key] = (now, 0)
                    if len(self._contract_warns) > _CONTRACT_WARN_MAX_KEYS:
                        oldest = min(self._contract_warns, key=lambda item: self._contract_warns[item][0])
                        self._contract_warns.pop(oldest, None)
                else:
                    self._contract_warns[key] = (prev[0], prev[1] + 1)
            if emit_warn:
                suppressed_note = f" (suppressed={suppressed})" if suppressed > 0 else ""
                if detail:
                    logger.warning(
                        "[ExtensionBus] context provider '%s' %s contract error: %s: %s%s",
                        provider_id,
                        hook,
                        exc_type,
                        detail,
                        suppressed_note,
                    )
                else:
                    logger.warning(
                        "[ExtensionBus] context provider '%s' %s contract error: %s%s",
                        provider_id,
                        hook,
                        exc_type,
                        suppressed_note,
                    )
            else:
                logger.debug(
                    "[ExtensionBus] context provider '%s' %s skipped: %s%s",
                    provider_id,
                    hook,
                    exc_type,
                    f": {detail}" if detail else "",
                )
            return
        logger.debug(
            "[ExtensionBus] context provider '%s' skipped: %s",
            provider_id,
            exc_type,
        )

    def _cache_key(self, entry, ctx, scope):
        if not entry.cache_ttl_seconds or not isinstance(ctx, Mapping):
            return None
        context = ctx.get("context")
        window = getattr(context, "key", None)
        if not isinstance(window, str) or not window:
            return None
        revision = getattr(getattr(context, "actor", None), "policy_revision", None)
        return (entry.provider_id, entry.token, scope, window, revision,
                str(ctx.get("role_id", "")), str(ctx.get("user_id", "")))

    def _remember(self, entry, key, value):
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError, RecursionError):
            return
        if len(encoded) > 8192:
            return
        with self._lock:
            if self._entries.get(entry.provider_id) is not entry:
                return
            if len(self._cache) >= 256:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (time.monotonic() + entry.cache_ttl_seconds, encoded)

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                self._evict(token_or_id)
                del self._entries[token_or_id]
                return True
            for provider_id, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    self._evict(provider_id)
                    del self._entries[provider_id]
                    return True
            return False

    def unregister_extension(self, extension_id: str) -> int:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        target = extension_id.strip()
        removed = 0
        with self._lock:
            for provider_id, entry in tuple(self._entries.items()):
                owner = entry.owner_extension_id or provider_id
                if owner == target:
                    self._evict(provider_id)
                    del self._entries[provider_id]
                    removed += 1
        return removed

    def has_providers(self) -> bool:
        return not self._closed and bool(self._entries)

    def _active_entries(self) -> list[ContextProviderEntry]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        active = []
        for entry in ordered:
            if _check_is_active(entry.is_active):
                active.append(entry)
            elif entry.cache_ttl_seconds:
                self._evict(entry.provider_id)
        return active

    def list_providers(self) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.provider_id))
        return [
            {
                "provider_id": entry.provider_id,
                "priority": entry.priority,
                "stability": entry.stability,
                "cache_ttl_seconds": entry.cache_ttl_seconds,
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
        """Apply the shared budget in prefix order after selecting providers by priority."""
        if self._closed or not self._entries:
            return {}
        active = self._active_entries()
        if not active:
            return {}
        budget = max(32, int(max_chars))
        selected = active[: max(1, int(max_providers))]
        selected.sort(key=lambda entry: ("stable", "session", "turn_dynamic").index(entry.stability))
        is_group = str(scope or "private").strip().lower() != "private"
        scope_str = "group" if is_group else "private"
        call_ctx = _enrich_provider_request_ctx(request_ctx, scope_str)

        async def _call_one(entry: ContextProviderEntry) -> tuple[str, Any, Any]:
            try:
                key = self._cache_key(entry, call_ctx, scope_str)
                with self._lock:
                    cached = self._cache.get(key) if key else None
                if cached and cached[0] > time.monotonic():
                    raw = json.loads(cached[1])
                else:
                    kwargs = _provider_scope_kwargs(entry.get_context, scope_str)
                    arity = _positional_arity(entry.get_context)
                    args = (call_ctx,) if arity >= 1 else ()
                    raw = await _invoke_with_timeout(
                        entry.get_context,
                        *args,
                        timeout_seconds=entry.timeout_seconds,
                        **kwargs,
                    )
                    if raw is not None:
                        if is_group:
                            raw = desensitize_for_group(raw)
                        if key:
                            self._remember(entry, key, raw)
            except Exception as exc:
                self._log_provider_exception(entry.provider_id, "get_context", exc)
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
                except Exception as exc:
                    self._log_provider_exception(entry.provider_id, "get_visual_brief", exc)
                    visual = None
            return entry.provider_id, raw, visual

        gathered = await asyncio.gather(*(_call_one(entry) for entry in selected), return_exceptions=False)
        items: list[dict[str, Any]] = []
        summary_chunks: list[str] = []
        remaining = budget
        visual_remaining = min(160, max(64, budget // 3)) if include_visual_brief else 0

        for entry, (provider_id, raw, visual) in zip(selected, gathered):
            if raw is None and visual is None:
                continue
            with self._lock:
                if self._entries.get(provider_id) is not entry:
                    continue
            processed = raw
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
            if entry.stability != "turn_dynamic":
                record["stability"] = entry.stability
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
            except Exception as exc:
                self._log_provider_exception(entry.provider_id, "get_visual_brief", exc)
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
            except Exception as exc:
                self._log_provider_exception(entry.provider_id, "poll_proactive", exc)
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
            self._cache.clear()
            self._contract_warns.clear()


@dataclass(frozen=True)
class EventSubscription:
    token: str
    topic: str
    callback: Callable[..., Any]
    subscriber_id: str
    is_active: Callable[[], Any] | None = None
    owner_extension_id: str = ""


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
        owner_extension_id: str = "",
    ) -> str:
        if not isinstance(topic, str) or not topic.strip() or topic != topic.strip():
            raise ValueError("event topic must be a non-blank string")
        if not callable(callback):
            raise ValueError("event callback must be callable")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        sub_id = _clean_text(subscriber_id, 80) if subscriber_id else ""
        owner_id = _clean_text(owner_extension_id, 120) if owner_extension_id else sub_id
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
                owner_extension_id=owner_id,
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

    def unsubscribe_subscriber(self, subscriber_id: str) -> int:
        if not isinstance(subscriber_id, str) or not subscriber_id.strip():
            return 0
        target = subscriber_id.strip()
        removed = 0
        with self._lock:
            for topic, bucket in tuple(self._by_topic.items()):
                for token, entry in tuple(bucket.items()):
                    owner = entry.owner_extension_id or entry.subscriber_id
                    if owner == target:
                        bucket.pop(token, None)
                        self._token_topic.pop(token, None)
                        removed += 1
                if not bucket:
                    self._by_topic.pop(topic, None)
        return removed

    def has_subscribers(self, topic: str) -> bool:
        if self._closed:
            return False
        bucket = self._by_topic.get(topic)
        return bool(bucket)

    def has_active_subscribers(self, topic: str) -> bool:
        return bool(self._active_subscribers(topic))

    def emit_with_receipt(
        self,
        topic: str,
        payload: Any = None,
        *,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """Dispatch to active subscribers and report truthful sync results vs async scheduling."""
        active = self._active_subscribers(topic)
        if not active:
            return {"subscribers": 0, "results": [], "merged": {}, "scheduled_async": 0}
        timeout = _validate_timeout(timeout_seconds)
        sync_entries: list[EventSubscription] = []
        async_tokens: list[str] = []
        for entry in active:
            if inspect.iscoroutinefunction(entry.callback) or inspect.iscoroutinefunction(
                getattr(entry.callback, "__call__", None)
            ):
                async_tokens.append(entry.token)
            else:
                sync_entries.append(entry)

        results: list[dict[str, Any]] = []
        merged: dict[str, Any] = {}
        scheduled_async = 0
        running_loop = self._capture_loop()

        for entry in sync_entries:
            event_payload = deepcopy(payload) if isinstance(payload, (dict, list)) else payload
            try:
                arity = _event_callback_arity(entry.callback)
                res = (
                    entry.callback(topic, event_payload)
                    if arity >= 2
                    else entry.callback() if arity == 0 else entry.callback(event_payload)
                )
                if inspect.iscoroutine(res):
                    if running_loop is not None and not running_loop.is_closed():
                        coro = self._run_deferred_coro(topic, entry.subscriber_id, res, timeout)
                        if self._schedule_coro(running_loop, coro, same_thread=True):
                            scheduled_async += 1
                    else:
                        try:
                            awaited = asyncio.run(asyncio.wait_for(res, timeout=timeout))
                            if isinstance(awaited, Mapping):
                                d = dict(awaited)
                                results.append(d)
                                merged.update(d)
                        except Exception:
                            pass
                elif isinstance(res, Mapping):
                    d = dict(res)
                    results.append(d)
                    merged.update(d)
            except Exception as exc:
                logger.debug(
                    "[ExtensionBus] sync event '%s' subscriber '%s' failed: %s",
                    topic,
                    entry.subscriber_id,
                    type(exc).__name__,
                )

        if async_tokens:
            token_set = frozenset(async_tokens)
            if running_loop is not None and not running_loop.is_closed():
                if self._schedule_coro(
                    running_loop,
                    self.emit(topic, payload, timeout_seconds=timeout, _only_tokens=token_set),
                    same_thread=True,
                ):
                    scheduled_async += len(async_tokens)
            elif self._loop is not None and self._loop.is_running() and not self._loop.is_closed():
                if self._schedule_coro(
                    self._loop,
                    self.emit(topic, payload, timeout_seconds=timeout, _only_tokens=token_set),
                    same_thread=False,
                ):
                    scheduled_async += len(async_tokens)
            else:
                try:
                    awaited_out = asyncio.run(
                        self.emit(topic, payload, timeout_seconds=timeout, _only_tokens=token_set)
                    )
                    for item in awaited_out.get("results") or ():
                        if isinstance(item, dict):
                            results.append(item)
                            merged.update(item)
                except Exception:
                    pass

        return {
            "subscribers": len(active),
            "results": results,
            "merged": merged,
            "scheduled_async": scheduled_async,
        }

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

    def emit_sync(
        self,
        topic: str,
        payload: Any = None,
    ) -> int:
        """Deliver an event immediately to active sync subscribers (used before shutdown/close)."""
        if self._closed or not self.has_subscribers(topic):
            return 0
        delivered = 0
        for entry in self._active_subscribers(topic):
            if inspect.iscoroutinefunction(entry.callback) or inspect.iscoroutinefunction(
                getattr(entry.callback, "__call__", None)
            ):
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
                    res.close()
                else:
                    delivered += 1
            except Exception:
                pass
        return delivered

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

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for namespace, entry in tuple(self._entries.items()):
                owner = entry.plugin_id or entry.namespace
                if owner == target:
                    del self._entries[namespace]
                    removed += 1
        return removed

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
    owner_extension_id: str = ""


class UIExtensionCardRegistry:
    """Thread-safe registry for optional companion cottage UI cards and room furniture extensions."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._entries: dict[str, UIExtensionCardEntry] = {}
        self._telemetry_cache: dict[tuple[str, str, str, str, str, str], tuple[float, dict[str, Any] | None]] = {}
        self._telemetry_lkg: dict[tuple[str, str, str, str, str, str], tuple[float, dict[str, Any]]] = {}
        self._telemetry_timeout_state: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}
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
        owner_extension_id = _clean_text(card_spec.get("owner_extension_id"), 120) or plugin_id or card_id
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
                owner_extension_id=owner_extension_id,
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

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for card_id, entry in tuple(self._entries.items()):
                owner = entry.owner_extension_id or entry.plugin_id or card_id
                if owner == target:
                    del self._entries[card_id]
                    removed += 1
            if removed:
                self._telemetry_cache.clear()
                self._telemetry_lkg.clear()
                self._telemetry_timeout_state.clear()
        return removed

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
        window_id: str = "",
        user_id: str = "",
        account_id: str = "",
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
        clean_window = _clean_text(window_id, 256) if normalized_scope == "private" else ""
        clean_user = _clean_text(user_id, 160) if normalized_scope == "private" else ""
        clean_account = _clean_text(account_id, 160) if normalized_scope == "private" else ""
        cache_key = (entry.token, normalized_scope, clean_role, clean_window, clean_user, clean_account)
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
        req_ctx: dict[str, Any] = {"scope": normalized_scope, "role_id": clean_role}
        if clean_window:
            req_ctx["window_id"] = clean_window
        if clean_user:
            req_ctx["user_id"] = clean_user
        if clean_account:
            req_ctx["account_id"] = clean_account
        raw_result: Any = None
        try:
            cb = entry.get_telemetry
            scope_kwargs: dict[str, Any] = {}
            if _accepts_kwarg(cb, "scope"):
                scope_kwargs["scope"] = normalized_scope
            if _accepts_kwarg(cb, "role_id"):
                scope_kwargs["role_id"] = clean_role
            if clean_window and _accepts_kwarg(cb, "window_id"):
                scope_kwargs["window_id"] = clean_window
            if clean_user and _accepts_kwarg(cb, "user_id"):
                scope_kwargs["user_id"] = clean_user
            if clean_account and _accepts_kwarg(cb, "account_id"):
                scope_kwargs["account_id"] = clean_account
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
    owner_extension_id: str = ""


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
    owner_extension_id: str = ""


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
        owner_extension_id: str = "",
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
                owner_extension_id=_clean_text(owner_extension_id, 120) if owner_extension_id else pid,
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

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for pid, entry in tuple(self._entries.items()):
                owner = entry.owner_extension_id or pid
                if owner == target:
                    del self._entries[pid]
                    removed += 1
        return removed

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
        self._unregister_listeners: list[Callable[[str], Any]] = []
        self._closed = False

    def add_unregister_listener(self, callback: Callable[[str], Any]) -> None:
        if not callable(callback):
            return
        with self._lock:
            if callback not in self._unregister_listeners:
                self._unregister_listeners.append(callback)

    def _notify_unregistered(self, provider_ids: list[str]) -> None:
        if not provider_ids:
            return
        with self._lock:
            listeners = tuple(self._unregister_listeners)
        for pid in provider_ids:
            for listener in listeners:
                try:
                    listener(pid)
                except Exception:
                    pass

    def register(
        self,
        provider_id: str,
        provider: Any,
        *,
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        namespace: str | None = None,
        owner_extension_id: str = "",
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
                owner_extension_id=_clean_text(owner_extension_id, 120) if owner_extension_id else provider_id,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        removed_id = ""
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                removed_id = token_or_id
            else:
                for provider_id, entry in tuple(self._entries.items()):
                    if entry.token == token_or_id:
                        del self._entries[provider_id]
                        removed_id = provider_id
                        break
        if not removed_id:
            return False
        self._notify_unregistered([removed_id])
        return True

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed_ids: list[str] = []
        with self._lock:
            for provider_id, entry in tuple(self._entries.items()):
                owner = entry.owner_extension_id or provider_id
                if owner == target:
                    del self._entries[provider_id]
                    removed_ids.append(provider_id)
        if removed_ids:
            self._notify_unregistered(removed_ids)
        return len(removed_ids)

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

    def notify_closing(self) -> None:
        with self._lock:
            provider_ids = list(self._entries.keys())
        self._notify_unregistered(provider_ids)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()
            self._unregister_listeners.clear()


@dataclass(slots=True)
class MobileActionEntry:
    namespace: str
    action: str
    token: str
    handler: Callable[..., Any]
    description: str = ""
    timeout_seconds: float = 15.0
    is_active: Callable[[], Any] | None = None
    plugin_id: str = ""
    owner_extension_id: str = ""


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
        plugin_id: str = "",
        owner_extension_id: str = "",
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
        pid = _clean_text(plugin_id, 120) if plugin_id else ""
        owner_id = _clean_text(owner_extension_id, 120) if owner_extension_id else (pid or ns)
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
                plugin_id=pid,
                owner_extension_id=owner_id,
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

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for key, entry in tuple(self._entries.items()):
                owner = entry.owner_extension_id or entry.plugin_id or entry.namespace
                if owner == target:
                    del self._entries[key]
                    removed += 1
        return removed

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


def _normalize_id_set(raw: Any, *, label: str, max_items: int = 128, max_len: int = 160) -> frozenset[str]:
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        raise ValueError(f"{label} must be a sequence or set of strings")
    out: set[str] = set()
    for item in items:
        if len(out) >= max_items:
            break
        cleaned = _normalize_optional_id(item, label=label, max_len=max_len, required=True)
        if cleaned == "*" or "*" in cleaned:
            raise ValueError(f"{label} must not contain wildcard '*'")
        out.add(cleaned)
    return frozenset(out)


def _normalize_scope_tuples(
    raw: Any,
    *,
    label: str = "authorized_scopes",
    max_items: int = 128,
    max_len: int = 160,
) -> frozenset[tuple[str, str, str]]:
    if raw is None:
        return frozenset()
    if not isinstance(raw, (list, tuple, set, frozenset)):
        raise ValueError(f"{label} must be a sequence or set of (account_id, role_id, window_id) tuples")
    out: set[tuple[str, str, str]] = set()
    for item in raw:
        if len(out) >= max_items:
            break
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise ValueError(f"{label} entries must be 3-tuples of (account_id, role_id, window_id)")
        raw_account, raw_role, raw_window = item
        account = _normalize_optional_id(raw_account, label=f"{label}.account_id", max_len=max_len, required=True)
        role = _normalize_optional_id(raw_role, label=f"{label}.role_id", max_len=max_len, required=False)
        window = _normalize_optional_id(raw_window, label=f"{label}.window_id", max_len=max_len, required=False)
        for field_name, val in (("account_id", account), ("role_id", role), ("window_id", window)):
            if val and "*" in val:
                raise ValueError(f"{label}.{field_name} must not contain wildcard '*'")
        out.add((account, role, window))
    return frozenset(out)


def _normalize_capability_set(raw: Any) -> frozenset[str]:
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        raise ValueError("capabilities must be a sequence or set of strings")
    out: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            raise ValueError("capability must be a string")
        cleaned = _CAPABILITY_ALIASES.get(item.strip().lower(), item.strip().lower())
        if cleaned not in ALLOWED_EXTENSION_DATA_CAPABILITIES:
            raise ValueError(f"unsupported extension capability '{cleaned}'")
        out.add(cleaned)
    return frozenset(out)


@dataclass(frozen=True)
class TogetherTool:
    """A CEP extension's explicit offer to one-to-one Together rooms."""

    name: str
    description: str
    parameters_json: str
    handler: Callable[..., Any] = field(repr=False)

    @classmethod
    def from_spec(cls, spec):
        if not isinstance(spec, Mapping):
            raise ValueError("a room tool must be a mapping")
        name = spec.get("name")
        description = spec.get("description")
        parameters = spec.get("parameters")
        handler = spec.get("handler")
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,53}", name):
            raise ValueError("invalid room tool name")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("room tool description required")
        if not isinstance(parameters, dict) or parameters.get("type") != "object":
            raise ValueError("room tool parameters must be an object schema")
        if not inspect.iscoroutinefunction(handler):
            raise ValueError("room tools require an async handler")
        from jsonschema.validators import validator_for

        validator_for(parameters).check_schema(parameters)
        schema = json.dumps(parameters, ensure_ascii=False, allow_nan=False)
        return cls("room_tool_" + name, description.strip(), schema, handler)


@dataclass(frozen=True)
class ExtensionRegistration:
    extension_id: str
    token: str
    plugin_id: str = ""
    display_name: str = ""
    capabilities: frozenset[str] = frozenset()
    together_tools: tuple[TogetherTool, ...] = ()
    enabled: bool = True
    is_active: Callable[[], Any] | None = None
    registered_at: float = 0.0
    plugin: Any = None


@dataclass(frozen=True)
class ExtensionAccountGrant:
    """Host-issued account/role/window scope grant (never self-declared by extensions)."""

    extension_id: str
    authorized_accounts: frozenset[str] = frozenset()
    authorized_roles: frozenset[str] = frozenset()
    authorized_windows: frozenset[str] = frozenset()
    granted_capabilities: frozenset[str] | None = None
    granted_at: float = 0.0
    authorized_scopes: frozenset[tuple[str, str, str]] = frozenset()


class ExtensionRegistry:
    """Thread-safe registry separating extension credentials from host-granted account scopes."""

    def __init__(self, *, host_active: Callable[[], bool] = lambda: True, grant_authority: Any = None):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._grant_authority = grant_authority if grant_authority is not None else object()
        self._entries: dict[str, ExtensionRegistration] = {}
        self._host_grants: dict[str, ExtensionAccountGrant] = {}
        self._closed = False

    def _is_host_authorized(self, grant_authority: Any) -> bool:
        return grant_authority is not None and grant_authority is self._grant_authority

    def _require_host_grant_authority(self, grant_authority: Any) -> None:
        if not self._is_host_authorized(grant_authority):
            raise PermissionError("host_account_grant_required")

    def register(
        self,
        extension_id: str,
        *,
        capabilities: Any = (),
        together_tools=(),
        authorized_accounts: Any = (),
        authorized_roles: Any = (),
        authorized_windows: Any = (),
        plugin_id: str = "",
        display_name: str = "",
        plugin: Any = None,
        enabled: bool = True,
        is_active: Callable[[], Any] | None = None,
        extension_token: str = "",
        grant_authority: Any = None,
    ) -> str:
        if not isinstance(extension_id, str) or not _EXTENSION_ID_RE.fullmatch(extension_id.strip()):
            raise ValueError("extension_id must match ^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a bool")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        clean_id = extension_id.strip()
        clean_plugin = _normalize_optional_id(plugin_id, label="plugin_id", max_len=120) if plugin_id else ""
        clean_display_name = _clean_text(display_name, 64) if display_name else ""
        caps = _normalize_capability_set(capabilities)
        room_tools = tuple(TogetherTool.from_spec(spec) for spec in together_tools)
        if room_tools and EXTENSION_CAPABILITY_TOGETHER_TOOLS not in caps:
            raise ValueError("room tools require the together.tools capability")
        if len({tool.name for tool in room_tools}) != len(room_tools):
            raise ValueError("duplicate room tool name")
        accounts = _normalize_id_set(authorized_accounts, label="authorized_accounts")
        roles = _normalize_id_set(authorized_roles, label="authorized_roles")
        windows = _normalize_id_set(authorized_windows, label="authorized_windows")
        host_auth = self._is_host_authorized(grant_authority)
        if (accounts or roles or windows) and not host_auth:
            raise PermissionError("host_account_grant_required")
        caller_token = extension_token.strip() if isinstance(extension_token, str) else ""
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("extension registry is closed")
            existing = self._entries.get(clean_id)
            if existing is not None and not host_auth:
                if not caller_token or not _safe_token_equal(existing.token, caller_token):
                    raise PermissionError("extension_id_already_registered")
            token = f"ext:{clean_id}:{secrets.token_hex(24)}"
            now_ts = time.time()
            self._entries[clean_id] = ExtensionRegistration(
                extension_id=clean_id,
                token=token,
                plugin_id=clean_plugin,
                display_name=clean_display_name,
                plugin=plugin,
                capabilities=caps,
                together_tools=room_tools,
                enabled=enabled,
                is_active=is_active,
                registered_at=now_ts,
            )
            if host_auth and (accounts or roles or windows):
                self._host_grants[clean_id] = ExtensionAccountGrant(
                    extension_id=clean_id,
                    authorized_accounts=accounts,
                    authorized_roles=roles,
                    authorized_windows=windows,
                    granted_capabilities=None,
                    granted_at=now_ts,
                )
            return token

    def unregister_and_resolve(
        self,
        token_or_id: str,
        *,
        extension_token: str = "",
        grant_authority: Any = None,
        plugin: Any = None,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> tuple[bool, str]:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False, ""
        raw = token_or_id.strip()
        caller_token = extension_token.strip() if isinstance(extension_token, str) else ""
        host_auth = self._is_host_authorized(grant_authority)
        verified_live_plugin: bool | None = None
        if not host_auth and not caller_token and plugin is not None and callable(plugin_verifier):
            try:
                verified_live_plugin = bool(plugin_verifier(raw, plugin))
            except Exception:
                verified_live_plugin = False
        with self._lock:
            for ext_id, entry in tuple(self._entries.items()):
                if _safe_token_equal(entry.token, raw):
                    del self._entries[ext_id]
                    return True, ext_id
            existing = self._entries.get(raw)
            if existing is not None:
                if not host_auth:
                    if caller_token:
                        if not _safe_token_equal(existing.token, caller_token):
                            raise PermissionError("extension_credential_mismatch")
                    elif plugin is not None:
                        if existing.plugin is not None:
                            if existing.plugin is not plugin:
                                raise PermissionError("extension_credential_mismatch")
                        elif not verified_live_plugin:
                            raise PermissionError("extension_credential_mismatch")
                    else:
                        if grant_authority is not None:
                            raise PermissionError("extension_credential_mismatch")
                        raise PermissionError("extension_credential_required")
                del self._entries[raw]
                return True, raw
            return False, ""

    def unregister(
        self,
        token_or_id: str,
        *,
        extension_token: str = "",
        grant_authority: Any = None,
        plugin: Any = None,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> bool:
        removed, _ = self.unregister_and_resolve(
            token_or_id,
            extension_token=extension_token,
            grant_authority=grant_authority,
            plugin=plugin,
            plugin_verifier=plugin_verifier,
        )
        return removed

    def set_enabled(
        self,
        extension_id: str,
        enabled: bool,
        *,
        extension_token: str = "",
        grant_authority: Any = None,
    ) -> bool:
        if not isinstance(extension_id, str) or not extension_id.strip() or not isinstance(enabled, bool):
            return False
        clean_id = extension_id.strip()
        caller_token = extension_token.strip() if isinstance(extension_token, str) else ""
        host_auth = self._is_host_authorized(grant_authority)
        with self._lock:
            existing = self._entries.get(clean_id)
            if existing is None or self._closed:
                return False
            if not host_auth:
                if not caller_token:
                    raise PermissionError("extension_credential_required")
                if not _safe_token_equal(existing.token, caller_token):
                    raise PermissionError("extension_credential_mismatch")
            self._entries[clean_id] = ExtensionRegistration(
                extension_id=existing.extension_id,
                token=existing.token,
                plugin_id=existing.plugin_id,
                display_name=existing.display_name,
                plugin=existing.plugin,
                capabilities=existing.capabilities,
                together_tools=existing.together_tools,
                enabled=enabled,
                is_active=existing.is_active,
                registered_at=existing.registered_at,
            )
            return True

    def grant_accounts(
        self,
        extension_id: str,
        authorized_accounts: Any,
        *,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        authorized_scopes: Any = None,
        capabilities: Any = None,
        replace: bool = False,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        """Host-only grant of authorized accounts/roles/windows (and optional capability ceiling)."""
        self._require_host_grant_authority(grant_authority)
        if not isinstance(extension_id, str) or not _EXTENSION_ID_RE.fullmatch(extension_id.strip()):
            raise ValueError("extension_id must match ^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
        clean_id = extension_id.strip()
        new_accounts = _normalize_id_set(authorized_accounts, label="authorized_accounts")
        new_roles = _normalize_id_set(authorized_roles, label="authorized_roles") if authorized_roles is not None else None
        new_windows = _normalize_id_set(authorized_windows, label="authorized_windows") if authorized_windows is not None else None
        new_scopes = _normalize_scope_tuples(authorized_scopes) if authorized_scopes is not None else None
        new_caps = _normalize_capability_set(capabilities) if capabilities is not None else None
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("extension registry is closed")
            existing = self._host_grants.get(clean_id)
            prev_accounts = existing.authorized_accounts if existing is not None else frozenset()
            prev_roles = existing.authorized_roles if existing is not None else frozenset()
            prev_windows = existing.authorized_windows if existing is not None else frozenset()
            prev_scopes = existing.authorized_scopes if existing is not None else frozenset()
            prev_caps = existing.granted_capabilities if existing is not None else None
            if new_scopes is None:
                merged_scopes = frozenset() if replace else prev_scopes
            else:
                merged_scopes = new_scopes if replace else (prev_scopes | new_scopes)
            scope_accounts = frozenset(a for a, _, _ in merged_scopes if a)
            scope_roles = frozenset(r for _, r, _ in merged_scopes if r)
            scope_windows = frozenset(w for _, _, w in merged_scopes if w)
            merged_accounts = (new_accounts if replace else (prev_accounts | new_accounts)) | scope_accounts
            merged_roles = (
                (frozenset() if replace else prev_roles)
                if new_roles is None
                else (new_roles if replace else (prev_roles | new_roles))
            ) | scope_roles
            merged_windows = (
                (frozenset() if replace else prev_windows)
                if new_windows is None
                else (new_windows if replace else (prev_windows | new_windows))
            ) | scope_windows
            if new_caps is None:
                merged_caps = None if replace else prev_caps
            elif replace or prev_caps is None:
                merged_caps = new_caps
            else:
                merged_caps = prev_caps | new_caps
            updated = ExtensionAccountGrant(
                extension_id=clean_id,
                authorized_accounts=merged_accounts,
                authorized_roles=merged_roles,
                authorized_windows=merged_windows,
                granted_capabilities=merged_caps,
                granted_at=time.time(),
                authorized_scopes=merged_scopes,
            )
            self._host_grants[clean_id] = updated
        return {
            "ok": True,
            "extension_id": updated.extension_id,
            "authorized_accounts": sorted(updated.authorized_accounts),
            "authorized_roles": sorted(updated.authorized_roles),
            "authorized_windows": sorted(updated.authorized_windows),
            "granted_capabilities": sorted(updated.granted_capabilities) if updated.granted_capabilities is not None else None,
        }

    def revoke_accounts(
        self,
        extension_id: str,
        *,
        authorized_accounts: Any = None,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        """Host-only revocation of full or partial extension account/role/window grants."""
        self._require_host_grant_authority(grant_authority)
        if not isinstance(extension_id, str) or not extension_id.strip():
            raise ValueError("extension_id must be a non-empty string")
        clean_id = extension_id.strip()
        rem_accounts = _normalize_id_set(authorized_accounts, label="authorized_accounts") if authorized_accounts is not None else None
        rem_roles = _normalize_id_set(authorized_roles, label="authorized_roles") if authorized_roles is not None else None
        rem_windows = _normalize_id_set(authorized_windows, label="authorized_windows") if authorized_windows is not None else None
        with self._lock:
            if self._closed:
                return {
                    "ok": True,
                    "extension_id": clean_id,
                    "authorized_accounts": [],
                    "authorized_roles": [],
                    "authorized_windows": [],
                    "revoked": True,
                }
            if rem_accounts is None and rem_roles is None and rem_windows is None:
                existed = self._host_grants.pop(clean_id, None) is not None
                return {
                    "ok": True,
                    "extension_id": clean_id,
                    "authorized_accounts": [],
                    "authorized_roles": [],
                    "authorized_windows": [],
                    "revoked": existed,
                }
            existing = self._host_grants.get(clean_id)
            if existing is None:
                return {
                    "ok": True,
                    "extension_id": clean_id,
                    "authorized_accounts": [],
                    "authorized_roles": [],
                    "authorized_windows": [],
                    "revoked": False,
                }
            if existing.authorized_scopes:
                next_scopes = frozenset(
                    (acct, role, win)
                    for acct, role, win in existing.authorized_scopes
                    if not (
                        (rem_accounts and acct in rem_accounts)
                        or (rem_roles and role in rem_roles)
                        or (rem_windows and win in rem_windows)
                    )
                )
                next_accounts = frozenset(a for a, _, _ in next_scopes if a)
                next_roles = frozenset(r for _, r, _ in next_scopes if r)
                next_windows = frozenset(w for _, _, w in next_scopes if w)
            else:
                next_scopes = frozenset()
                next_accounts = existing.authorized_accounts - (rem_accounts or frozenset())
                next_roles = existing.authorized_roles - (rem_roles or frozenset())
                next_windows = existing.authorized_windows - (rem_windows or frozenset())
            updated = ExtensionAccountGrant(
                extension_id=clean_id,
                authorized_accounts=next_accounts,
                authorized_roles=next_roles,
                authorized_windows=next_windows,
                granted_capabilities=existing.granted_capabilities,
                granted_at=time.time(),
                authorized_scopes=next_scopes,
            )
            self._host_grants[clean_id] = updated
        return {
            "ok": True,
            "extension_id": updated.extension_id,
            "authorized_accounts": sorted(updated.authorized_accounts),
            "authorized_roles": sorted(updated.authorized_roles),
            "authorized_windows": sorted(updated.authorized_windows),
            "revoked": True,
        }

    def bind_accounts(
        self,
        extension_id: str,
        authorized_accounts: Any,
        *,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        capabilities: Any = None,
        replace: bool = False,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        self._require_host_grant_authority(grant_authority)
        if not isinstance(extension_id, str) or not extension_id.strip():
            raise ValueError("extension_id must be a non-empty string")
        clean_id = extension_id.strip()
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("extension registry is closed")
            if clean_id not in self._entries:
                raise KeyError(f"unregistered_extension:{clean_id}")
        return self.grant_accounts(
            clean_id,
            authorized_accounts,
            authorized_roles=authorized_roles,
            authorized_windows=authorized_windows,
            capabilities=capabilities,
            replace=replace,
            grant_authority=grant_authority,
        )

    def get(self, extension_id: str) -> ExtensionRegistration | None:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return None
        with self._lock:
            if self._closed:
                return None
            return self._entries.get(extension_id.strip())

    def has_together_tools(self) -> bool:
        with self._lock:
            return any(entry.enabled and entry.together_tools for entry in self._entries.values())

    def together_tools_for(self, *, user_id: str, role_id: str, window_ids: tuple[str, ...]):
        """Only explicitly scoped grants may offer tools, with ambiguous names omitted."""
        with self._lock:
            offers = [entry for entry in self._entries.values() if entry.together_tools]
        tools = {}
        duplicates = set()
        for entry in offers:
            grant = self.get_grant(entry.extension_id)
            if not grant or not grant.authorized_roles or not grant.authorized_windows:
                continue
            if (grant.granted_capabilities is not None
                    and EXTENSION_CAPABILITY_TOGETHER_TOOLS not in grant.granted_capabilities):
                continue
            if grant.authorized_scopes and not any(
                a == user_id and r == role_id and w and w in window_ids
                for a, r, w in grant.authorized_scopes
            ):
                continue
            allowed, _ = self.authorize_target(entry, account_id=user_id, role_id=role_id,
                                               window_ids=window_ids)
            if not allowed or self.get_grant(entry.extension_id) is not grant:
                continue
            for tool in entry.together_tools:
                if tool.name in tools:
                    duplicates.add(tool.name)
                tools[tool.name] = tool
        return {name: tool for name, tool in tools.items() if name not in duplicates}

    def get_grant(self, extension_id: str) -> ExtensionAccountGrant | None:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return None
        with self._lock:
            if self._closed or not self._host_active():
                return None
            return self._host_grants.get(extension_id.strip())

    def _active_entry(self, extension_id: Any) -> tuple[ExtensionRegistration | None, str]:
        if self._closed or not self._host_active():
            return None, "lifecycle_stopped"
        if not isinstance(extension_id, str) or not extension_id.strip():
            return None, "unregistered_extension"
        clean_id = extension_id.strip()
        with self._lock:
            if self._closed or not self._host_active():
                return None, "lifecycle_stopped"
            entry = self._entries.get(clean_id)
        if entry is None or not entry.enabled or not _check_is_active(entry.is_active):
            return None, "unregistered_extension"
        return entry, "authorized"

    def authenticate(
        self,
        extension_id: Any,
        *,
        extension_token: Any = "",
    ) -> tuple[ExtensionRegistration | None, str]:
        entry, err = self._active_entry(extension_id)
        if entry is None:
            return None, err
        if not isinstance(extension_token, str) or not extension_token.strip():
            return None, "extension_credential_required"
        if not _safe_token_equal(entry.token, extension_token.strip()):
            return None, "extension_credential_mismatch"
        return entry, "authorized"

    def validate_caller(
        self,
        extension_id: Any,
        *,
        capability: str,
        extension_token: Any = "",
    ) -> tuple[ExtensionRegistration | None, str]:
        entry, err = self.authenticate(extension_id, extension_token=extension_token)
        if entry is None:
            return None, err
        clean_cap = str(capability or "").strip().lower()
        clean_cap = _CAPABILITY_ALIASES.get(clean_cap, clean_cap)
        if not clean_cap or clean_cap not in entry.capabilities:
            return None, "capability_denied"
        with self._lock:
            grant = self._host_grants.get(entry.extension_id)
        if grant is not None and grant.granted_capabilities is not None and clean_cap not in grant.granted_capabilities:
            return None, "capability_denied"
        return entry, "authorized"

    def authorize_target(
        self,
        entry_or_id: ExtensionRegistration | str,
        *,
        account_id: str = "",
        role_id: str = "",
        window_ids: tuple[str, ...] = (),
        require_account: bool = True,
    ) -> tuple[bool, str]:
        if isinstance(entry_or_id, ExtensionRegistration):
            if self._closed or not self._host_active():
                return False, "lifecycle_stopped"
            with self._lock:
                live = self._entries.get(entry_or_id.extension_id)
                grant = self._host_grants.get(entry_or_id.extension_id)
            if live is None or not _safe_token_equal(live.token, entry_or_id.token):
                return False, "unregistered_extension"
            if not live.enabled or not _check_is_active(live.is_active):
                return False, "unregistered_extension"
        else:
            entry, err = self._active_entry(entry_or_id)
            if entry is None:
                return False, err
            with self._lock:
                grant = self._host_grants.get(entry.extension_id)
        clean_account = str(account_id or "").strip()
        clean_role = str(role_id or "").strip()
        clean_windows = {str(w or "").strip() for w in window_ids if isinstance(w, str) and w.strip()}
        if grant is not None and grant.authorized_scopes:
            for scope_account, scope_role, scope_window in grant.authorized_scopes:
                if require_account:
                    if not clean_account or clean_account != scope_account:
                        continue
                elif clean_account and clean_account != scope_account:
                    continue
                if scope_role and clean_role != scope_role:
                    continue
                if scope_window and (not clean_windows or scope_window not in clean_windows):
                    continue
                return True, "authorized"
            return False, "account_not_authorized"
        granted_accounts = grant.authorized_accounts if grant is not None else frozenset()
        granted_roles = grant.authorized_roles if grant is not None else frozenset()
        granted_windows = grant.authorized_windows if grant is not None else frozenset()
        if require_account:
            if not clean_account or not granted_accounts or clean_account not in granted_accounts:
                return False, "account_not_authorized"
        if granted_roles:
            if not clean_role or clean_role not in granted_roles:
                return False, "account_not_authorized"
        if granted_windows:
            if not clean_windows or not granted_windows.intersection(clean_windows):
                return False, "account_not_authorized"
        return True, "authorized"

    def authorize(
        self,
        extension_id: Any,
        *,
        capability: str,
        extension_token: Any = "",
        account_id: str = "",
        role_id: str = "",
        window_ids: tuple[str, ...] = (),
        require_account: bool = True,
    ) -> tuple[bool, str]:
        entry, err = self.validate_caller(
            extension_id,
            capability=capability,
            extension_token=extension_token,
        )
        if entry is None:
            return False, err
        return self.authorize_target(
            entry,
            account_id=account_id,
            role_id=role_id,
            window_ids=window_ids,
            require_account=require_account,
        )

    def list_extensions(self) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            ordered = sorted(self._entries.values(), key=lambda e: e.extension_id)
            grants = dict(self._host_grants)
        result: list[dict[str, Any]] = []
        for entry in ordered:
            grant = grants.get(entry.extension_id)
            result.append({
                "extension_id": entry.extension_id,
                "plugin_id": entry.plugin_id,
                "display_name": entry.display_name,
                "capabilities": sorted(entry.capabilities),
                "authorized_accounts": sorted(grant.authorized_accounts) if grant is not None else [],
                "authorized_roles": sorted(grant.authorized_roles) if grant is not None else [],
                "authorized_windows": sorted(grant.authorized_windows) if grant is not None else [],
                "host_granted": bool(grant is not None and grant.authorized_accounts),
                "enabled": entry.enabled,
                "active": (
                    not self._closed
                    and self._host_active()
                    and entry.enabled
                    and _check_is_active(entry.is_active)
                ),
            })
        return result

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()
            self._host_grants.clear()


def negotiate_cep_capabilities(
    host_capabilities: Mapping[str, Any] | None,
    *,
    client_versions: Any = (CEP_V2_PROTOCOL_VERSION, CEP_V1_PROTOCOL_VERSION),
    required_primitives: Any = (),
    required_capabilities: Any = (),
    expected_api_version: str = "",
) -> dict[str, Any]:
    """Validate CEP client negotiation against both legacy and dual-stack capability fields.

    Inspects legacy fields (``cep_protocol_version``, ``cep_version``, ``cep_primitives``,
    ``api_version``, ``lifecycle_state``) alongside dual-stack v2 fields
    (``supported_cep_versions``, ``cep``, ``cep_v2_version``, ``protocols.cep``,
    ``extension_data_capabilities``). Never fabricates ``cep.v2`` on a legacy v1-only host.
    """
    def _fail(code: str, **extra: Any) -> dict[str, Any]:
        return {
            "ok": False,
            "negotiated_version": "",
            "error": code,
            "reason": code,
            **extra,
        }

    if not isinstance(host_capabilities, Mapping):
        return _fail("invalid_capabilities")

    lifecycle = str(host_capabilities.get("lifecycle_state") or "").strip().lower()
    if lifecycle == "stopped":
        return _fail("lifecycle_stopped")

    if expected_api_version:
        host_api_ver = str(host_capabilities.get("api_version") or "").strip()
        if host_api_ver != str(expected_api_version).strip():
            return _fail("api_version_mismatch", host_api_version=host_api_ver)

    def _clean_version(raw: Any) -> str:
        if not isinstance(raw, str):
            return ""
        text = raw.strip().lower()
        if _CEP_BARE_VERSION_RE.fullmatch(text):
            text = f"cep.v{text}"
        return text if _CEP_VERSION_RE.fullmatch(text) else ""

    if isinstance(client_versions, str):
        raw_client_versions = [client_versions]
    elif isinstance(client_versions, (list, tuple)):
        raw_client_versions = list(client_versions)
    else:
        return _fail("invalid_client_versions")
    req_versions: list[str] = []
    for item in raw_client_versions:
        ver = _clean_version(item)
        if not ver:
            return _fail("invalid_client_versions")
        if ver not in req_versions:
            req_versions.append(ver)
    if not req_versions:
        return _fail("invalid_client_versions")

    legacy_proto = _clean_version(host_capabilities.get("cep_protocol_version"))
    legacy_catalog = _clean_version(host_capabilities.get("cep_version"))
    legacy_version = legacy_proto or legacy_catalog

    host_versions: list[str] = []

    def _add_host_ver(val: Any) -> None:
        v = _clean_version(val)
        if v and v not in host_versions:
            host_versions.append(v)

    if legacy_proto:
        _add_host_ver(legacy_proto)
    if legacy_catalog:
        _add_host_ver(legacy_catalog)

    has_v2_version_fields = False
    for list_key in ("supported_cep_versions", "supported_versions"):
        raw_supported = host_capabilities.get(list_key)
        if isinstance(raw_supported, (list, tuple, set, frozenset)):
            for item in raw_supported:
                v = _clean_version(item)
                if v:
                    has_v2_version_fields = True
                    _add_host_ver(v)
    for key in ("cep", "cep_v2_version", "cep_v25_version", "protocol_version"):
        v = _clean_version(host_capabilities.get(key))
        if v:
            has_v2_version_fields = True
            _add_host_ver(v)
    protocols = host_capabilities.get("protocols")
    if isinstance(protocols, Mapping):
        v = _clean_version(protocols.get("cep"))
        if v:
            has_v2_version_fields = True
            _add_host_ver(v)

    if not host_versions:
        return _fail("cep_version_missing", host_versions=[])

    chosen = next((v for v in req_versions if v in host_versions), "")
    if not chosen:
        return _fail(
            "cep_version_unsupported",
            legacy_version=legacy_version,
            host_versions=host_versions,
            using_legacy_fields=bool(legacy_version and not has_v2_version_fields),
        )

    is_v2_plus = chosen != CEP_V1_PROTOCOL_VERSION

    def _clean_str_list(raw: Any, label: str) -> tuple[list[str] | None, str]:
        if raw is None or raw == ():
            return [], ""
        if isinstance(raw, str):
            items = [raw]
        elif isinstance(raw, (list, tuple, set, frozenset)):
            items = list(raw)
        else:
            return None, f"invalid_{label}"
        cleaned: list[str] = []
        for item in items:
            if not isinstance(item, str) or not item.strip():
                return None, f"invalid_{label}"
            val = item.strip()
            if val not in cleaned:
                cleaned.append(val)
        return cleaned, ""

    req_prims, prim_err = _clean_str_list(required_primitives, "required_primitives")
    if prim_err or req_prims is None:
        return _fail(prim_err or "invalid_required_primitives")
    if req_prims:
        host_prims: set[str] = set()
        raw_legacy_prims = host_capabilities.get("cep_primitives")
        if isinstance(raw_legacy_prims, (list, tuple, set, frozenset)):
            host_prims.update(str(p).strip() for p in raw_legacy_prims if isinstance(p, str) and p.strip())
        if is_v2_plus:
            raw_v2_prims = host_capabilities.get("cep_v2_primitives")
            if isinstance(raw_v2_prims, (list, tuple, set, frozenset)):
                host_prims.update(str(p).strip() for p in raw_v2_prims if isinstance(p, str) and p.strip())
            method_sigs = host_capabilities.get("method_signatures")
            if isinstance(method_sigs, Mapping):
                host_prims.update(str(k).strip() for k in method_sigs.keys() if isinstance(k, str) and k.strip())
        missing_prims = [p for p in req_prims if p not in host_prims]
        if missing_prims:
            return _fail(
                "missing_primitives",
                negotiated_candidate=chosen,
                legacy_version=legacy_version,
                host_versions=host_versions,
                missing_primitives=missing_prims,
                using_legacy_fields=bool(legacy_version and not has_v2_version_fields),
            )

    req_caps, cap_err = _clean_str_list(required_capabilities, "required_capabilities")
    if cap_err or req_caps is None:
        return _fail(cap_err or "invalid_required_capabilities")
    if req_caps:
        host_caps: set[str] = set()
        if is_v2_plus:
            for cap_key in ("extension_data_capabilities", "capabilities"):
                raw_host_caps = host_capabilities.get(cap_key)
                if isinstance(raw_host_caps, (list, tuple, set, frozenset)):
                    for c in raw_host_caps:
                        if isinstance(c, str) and c.strip():
                            low = c.strip().lower()
                            host_caps.add(_CAPABILITY_ALIASES.get(low, low))
        missing_caps = [
            c for c in req_caps
            if _CAPABILITY_ALIASES.get(c.lower(), c.lower()) not in host_caps
        ]
        if missing_caps:
            return _fail(
                "missing_capabilities",
                negotiated_candidate=chosen,
                legacy_version=legacy_version,
                host_versions=host_versions,
                missing_capabilities=missing_caps,
                using_legacy_fields=bool(legacy_version and not has_v2_version_fields),
            )

    return {
        "ok": True,
        "negotiated_version": chosen,
        "legacy_version": legacy_version,
        "host_versions": host_versions,
        "using_legacy_fields": bool(legacy_version and not has_v2_version_fields),
        "primitives_verified": req_prims,
        "capabilities_verified": [c.lower() for c in req_caps],
        "reason": "negotiated",
    }


@dataclass(frozen=True)
class ExternalStateEntry:
    token: str
    namespace: str
    slot: str
    scope: str
    user_id: str
    role_id: str
    summary: str
    facts: dict[str, Any]
    room_category: str
    busy_hint: str
    usage_hints: tuple[str, ...]
    exclude_actions: tuple[str, ...]
    revision: int
    priority: int
    ttl_seconds: float
    updated_at: float
    expires_at: float
    owner_extension_id: str = ""
    window_id: str = ""


class ExternalStateRegistry:
    """Thread-safe, TTL-bounded registry for declarative external state slots."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        emit_event: Callable[[str, dict[str, Any]], None] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._emit_event = emit_event
        self._entries: dict[tuple[str, str, str, str, str, str], ExternalStateEntry] = {}
        self._closed = False

    def has_states(self) -> bool:
        return not self._closed and bool(self._entries)

    def _prune_locked(self, now_ts: float) -> int:
        if not self._entries:
            return 0
        expired = [k for k, entry in self._entries.items() if entry.expires_at <= now_ts]
        for k in expired:
            self._entries.pop(k, None)
        return len(expired)

    def _emit_safe(self, payload: dict[str, Any]) -> None:
        if callable(self._emit_event):
            try:
                self._emit_event("external.state.updated", payload)
            except Exception:
                pass

    def put(
        self,
        namespace: str,
        slot: str,
        payload: Mapping[str, Any],
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str = "private",
        ttl_seconds: float = EXTERNAL_STATE_DEFAULT_TTL_SECONDS,
        priority: int = 50,
        token: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        if not isinstance(namespace, str) or not _STATE_NS_RE.fullmatch(namespace.strip()):
            raise ValueError("namespace must match ^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
        if not isinstance(slot, str) or not _STATE_SLOT_RE.fullmatch(slot.strip()):
            raise ValueError("slot must match ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
        if not isinstance(payload, Mapping):
            raise ValueError("external state payload must be a mapping")
        clean_ns = namespace.strip()
        clean_slot = slot.strip()
        clean_scope = _normalize_scope(scope)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        ttl = _clamp_ttl(
            ttl_seconds,
            lo=EXTERNAL_STATE_MIN_TTL_SECONDS,
            hi=EXTERNAL_STATE_MAX_TTL_SECONDS,
            default=EXTERNAL_STATE_DEFAULT_TTL_SECONDS,
        )
        prio = _validate_priority(priority)
        clean_token = _normalize_optional_id(token, label="token", max_len=160) if token is not None else ""
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)

        raw_summary = _clean_text(payload.get("summary"), EXTERNAL_STATE_MAX_SUMMARY_CHARS)
        raw_facts = _sanitize_bounded_mapping(payload.get("facts"), max_keys=24, max_depth=3, max_str=160, max_bytes=2048)
        raw_room_cat = _clean_text(payload.get("room_category"), 32).lower()
        if raw_room_cat and raw_room_cat not in ALLOWED_WORLD_SPACE_CATEGORIES:
            raise ValueError(f"unsupported room_category '{raw_room_cat}'")
        raw_busy = _clean_text(payload.get("busy_hint") or "none", 16).lower() or "none"
        if raw_busy not in ALLOWED_BUSY_HINTS:
            raise ValueError("busy_hint must be 'none', 'soft', or 'hard'")
        usage_hints = _clean_tag_tuple(payload.get("usage_hints"), max_items=12, max_len=40, lowercase=True)
        exclude_actions = _clean_tag_tuple(payload.get("exclude_actions"), max_items=16, max_len=48, lowercase=True)

        if clean_scope == "group":
            raw_summary = desensitize_for_group(raw_summary) if raw_summary else ""
            raw_facts = desensitize_for_group(raw_facts) if raw_facts else {}
            if not isinstance(raw_facts, dict):
                raw_facts = {}

        explicit_rev = payload.get("revision")
        if explicit_rev is not None and (isinstance(explicit_rev, bool) or not isinstance(explicit_rev, int) or explicit_rev < 0):
            raise ValueError("revision must be a non-negative integer")

        now_ts = float(now if now is not None else time.time())
        clean_window = _normalize_optional_id(window_id, label="window_id", max_len=160) if window_id else ""
        key = (clean_ns, clean_slot, clean_scope, clean_user, clean_role, clean_window)

        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("external state registry is closed")
            self._prune_locked(now_ts)
            if clean_token:
                for existing in self._entries.values():
                    if existing.token == clean_token and (
                        existing.namespace != clean_ns or existing.window_id != clean_window
                        or (existing.user_id and clean_user and existing.user_id != clean_user)
                        or (existing.owner_extension_id and clean_owner_ext and existing.owner_extension_id != clean_owner_ext)
                    ):
                        raise PermissionError("account_not_authorized" if (existing.owner_extension_id and clean_owner_ext and existing.owner_extension_id != clean_owner_ext) else "external_state_token_scope_mismatch")
            previous = self._entries.get(key)
            if previous is not None and previous.owner_extension_id and clean_owner_ext and previous.owner_extension_id != clean_owner_ext:
                raise PermissionError("account_not_authorized")
            if previous is not None and clean_token and previous.token != clean_token:
                raise PermissionError("external_state_token_owner_mismatch")
            resolved_token = clean_token or (previous.token if previous is not None else f"extstate:{clean_ns}:{uuid4().hex}")
            revision = (
                int(explicit_rev)
                if explicit_rev is not None
                else ((previous.revision + 1) if previous is not None else 1)
            )
            entry = ExternalStateEntry(
                token=resolved_token,
                namespace=clean_ns,
                slot=clean_slot,
                scope=clean_scope,
                user_id=clean_user,
                role_id=clean_role,
                summary=raw_summary,
                facts=raw_facts,
                room_category=raw_room_cat,
                busy_hint=raw_busy,
                usage_hints=usage_hints,
                exclude_actions=exclude_actions,
                revision=revision,
                priority=prio,
                ttl_seconds=ttl,
                updated_at=now_ts,
                expires_at=now_ts + ttl,
                owner_extension_id=clean_owner_ext or (previous.owner_extension_id if previous is not None else ""),
                window_id=clean_window,
            )
            self._entries[key] = entry
            if len(self._entries) > EXTERNAL_STATE_MAX_SLOTS:
                oldest_key = min(self._entries.items(), key=lambda pair: pair[1].updated_at)[0]
                if oldest_key != key:
                    self._entries.pop(oldest_key, None)

        receipt = {
            "ok": True,
            "token": entry.token,
            "namespace": entry.namespace,
            "slot": entry.slot,
            "scope": entry.scope,
            "user_id": entry.user_id,
            "role_id": entry.role_id,
            "revision": entry.revision,
            "priority": entry.priority,
            "busy_hint": entry.busy_hint,
            "room_category": entry.room_category,
            "ttl_seconds": entry.ttl_seconds,
            "expires_at": round(entry.expires_at, 3),
        }
        self._emit_safe({
            "action": "put",
            "namespace": entry.namespace,
            "slot": entry.slot,
            "scope": entry.scope,
            "role_id": entry.role_id,
            "revision": entry.revision,
            "busy_hint": entry.busy_hint,
            "room_category": entry.room_category,
            "updated_at": round(entry.updated_at, 3),
            **({"user_id": entry.user_id} if entry.scope == "private" and entry.user_id else {}),
        })
        return receipt

    def clear(
        self,
        namespace: str | None = None,
        slot: str | None = None,
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str | None = None,
        token: str | None = None,
        owner_extension_id: str = "",
        authorized_accounts: frozenset[str] | None = None,
        now: float | None = None,
    ) -> int:
        if self._closed or not self._entries:
            return 0
        if token is None and slot is None and isinstance(namespace, str) and namespace.startswith("extstate:"):
            token = namespace
            namespace = None
        clean_token = _normalize_optional_id(token, label="token", max_len=160) if token is not None else ""
        clean_ns = namespace.strip() if isinstance(namespace, str) and namespace.strip() else ""
        clean_slot = slot.strip() if isinstance(slot, str) and slot.strip() else ""
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_window = _normalize_optional_id(window_id, label="window_id", max_len=160) if window_id else ""
        clean_scope = _normalize_scope(scope) if scope is not None else None
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)
        now_ts = float(now if now is not None else time.time())
        removed: list[ExternalStateEntry] = []

        with self._lock:
            self._prune_locked(now_ts)
            for key, entry in tuple(self._entries.items()):
                if clean_token:
                    if entry.token != clean_token:
                        continue
                    if clean_owner_ext and entry.owner_extension_id and entry.owner_extension_id != clean_owner_ext:
                        raise PermissionError("account_not_authorized")
                    if authorized_accounts is not None and entry.user_id and entry.user_id not in authorized_accounts:
                        raise PermissionError("account_not_authorized")
                    if clean_user and entry.user_id and entry.user_id != clean_user:
                        continue
                    if clean_window and entry.window_id != clean_window:
                        continue
                else:
                    if clean_owner_ext and entry.owner_extension_id and entry.owner_extension_id != clean_owner_ext:
                        continue
                    if authorized_accounts is not None and entry.user_id and entry.user_id not in authorized_accounts:
                        continue
                    if clean_ns and entry.namespace != clean_ns:
                        continue
                    if clean_slot and entry.slot != clean_slot:
                        continue
                    if clean_scope is not None and entry.scope != clean_scope:
                        continue
                    if clean_role and entry.role_id != clean_role:
                        continue
                    if clean_window and entry.window_id != clean_window:
                        continue
                    if clean_user:
                        if entry.user_id != clean_user:
                            continue
                    elif clean_slot and entry.user_id:
                        # Prevent unauthenticated clear of another user's private slot.
                        continue
                self._entries.pop(key, None)
                removed.append(entry)

        for entry in removed:
            self._emit_safe({
                "action": "clear",
                "namespace": entry.namespace,
                "slot": entry.slot,
                "scope": entry.scope,
                "role_id": entry.role_id,
                "revision": entry.revision,
                "updated_at": round(now_ts, 3),
                **({"user_id": entry.user_id} if entry.scope == "private" and entry.user_id else {}),
            })
        return len(removed)

    def clear_extension(self, extension_id: str, *, now: float | None = None) -> int:
        if self._closed or not self._entries or not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        target = extension_id.strip()
        now_ts = float(now if now is not None else time.time())
        removed: list[ExternalStateEntry] = []
        with self._lock:
            self._prune_locked(now_ts)
            for key, entry in tuple(self._entries.items()):
                if entry.owner_extension_id == target:
                    self._entries.pop(key, None)
                    removed.append(entry)
        for entry in removed:
            self._emit_safe({
                "action": "clear",
                "namespace": entry.namespace,
                "slot": entry.slot,
                "scope": entry.scope,
                "role_id": entry.role_id,
                "revision": entry.revision,
                "updated_at": round(now_ts, 3),
                **({"user_id": entry.user_id} if entry.scope == "private" and entry.user_id else {}),
            })
        return len(removed)

    def list_states(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str = "private",
        action: str | list[str] | tuple[str, ...] | set[str] | frozenset[str] | None = None,
        usage_hint: str | None = None,
        namespace: str | None = None,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        clean_scope = _normalize_scope(scope)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_window = _normalize_optional_id(window_id, label="window_id", max_len=160) if window_id else ""
        clean_ns = namespace.strip() if isinstance(namespace, str) and namespace.strip() else ""
        excluded_probe = set(_clean_tag_tuple(action, max_items=16, max_len=48, lowercase=True))
        want_hint = _clean_text(usage_hint, 40).lower() if isinstance(usage_hint, str) and usage_hint.strip() else ""
        now_ts = float(now if now is not None else time.time())

        with self._lock:
            if self._closed or not self._host_active():
                return []
            self._prune_locked(now_ts)
            if not self._entries:
                return []
            snapshot = sorted(
                self._entries.values(),
                key=lambda e: (-e.priority, e.namespace, e.slot),
            )

        out: list[dict[str, Any]] = []
        for entry in snapshot:
            if clean_ns and entry.namespace != clean_ns:
                continue
            if clean_role and entry.role_id and entry.role_id != clean_role:
                continue
            if clean_window and entry.window_id and entry.window_id != clean_window:
                continue
            if clean_scope == "group":
                # Strict group privacy: private user-scoped state never leaks into group chat.
                if entry.scope == "private" and entry.user_id:
                    continue
            else:
                if entry.scope != "private":
                    continue
                if entry.user_id:
                    if not clean_user or entry.user_id != clean_user:
                        continue
            if excluded_probe and excluded_probe.intersection(entry.exclude_actions):
                continue
            if want_hint and entry.usage_hints and want_hint not in entry.usage_hints:
                continue

            summary = entry.summary
            facts = deepcopy(entry.facts)
            if clean_scope == "group":
                summary = desensitize_for_group(summary) if summary else ""
                facts = desensitize_for_group(facts) if facts else {}
                if not isinstance(facts, dict):
                    facts = {}
            out.append({
                "namespace": entry.namespace,
                "slot": entry.slot,
                "scope": clean_scope if clean_scope == "group" else entry.scope,
                "role_id": entry.role_id,
                "summary": summary,
                "facts": facts,
                "room_category": entry.room_category,
                "busy_hint": entry.busy_hint,
                "usage_hints": list(entry.usage_hints),
                "exclude_actions": list(entry.exclude_actions),
                "revision": entry.revision,
                "priority": entry.priority,
                "updated_at": round(entry.updated_at, 3),
                "expires_at": round(entry.expires_at, 3),
                "remaining_seconds": max(0.0, round(entry.expires_at - now_ts, 3)),
                **({"user_id": entry.user_id} if clean_scope == "private" and entry.user_id else {}),
            })
        return out

    def has_hard_busy(self, *, user_id: str = "", role_id: str = "", window_id: str = "", now: float | None = None) -> bool:
        if self._closed or not self._entries:
            return False
        now_ts = float(now if now is not None else time.time())
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_window = _normalize_optional_id(window_id, label="window_id", max_len=160) if window_id else ""
        with self._lock:
            if self._closed or not self._host_active():
                return False
            self._prune_locked(now_ts)
            for entry in self._entries.values():
                if entry.busy_hint != "hard":
                    continue
                if clean_role and entry.role_id and entry.role_id != clean_role:
                    continue
                if clean_window and entry.window_id and entry.window_id != clean_window:
                    continue
                if entry.user_id and clean_user and entry.user_id != clean_user:
                    continue
                if entry.user_id and not clean_user:
                    continue
                return True
        return False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


@dataclass
class ActivityLeaseEntry:
    lease_id: str
    user_id: str
    role_id: str
    source_plugin: str
    kind: str
    label: str
    ttl_seconds: float
    metadata: dict[str, Any]
    started_at: float
    updated_at: float
    expires_at: float
    heartbeat_count: int = 0
    owner_extension_id: str = ""


class ActivityLeaseRegistry:
    """Thread-safe, heartbeat-renewed shared-activity lease registry (60..1800s TTL)."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        emit_event: Callable[[str, dict[str, Any]], None] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._emit_event = emit_event
        self._entries: dict[str, ActivityLeaseEntry] = {}
        self._closed = False

    def has_leases(self) -> bool:
        return not self._closed and bool(self._entries)

    def _emit_safe(self, payload: dict[str, Any]) -> None:
        if callable(self._emit_event):
            try:
                self._emit_event("external.activity.changed", payload)
            except Exception:
                pass

    def _prune_locked(self, now_ts: float) -> list[ActivityLeaseEntry]:
        if not self._entries:
            return []
        expired: list[ActivityLeaseEntry] = []
        for lid, entry in tuple(self._entries.items()):
            if entry.expires_at <= now_ts:
                self._entries.pop(lid, None)
                expired.append(entry)
        return expired

    def _emit_expired(self, expired: list[ActivityLeaseEntry], now_ts: float) -> None:
        for entry in expired:
            self._emit_safe({
                "action": "expired",
                "lease_id": entry.lease_id,
                "user_id": entry.user_id,
                "role_id": entry.role_id,
                "source_plugin": entry.source_plugin,
                "kind": entry.kind,
                "label": entry.label,
                "updated_at": round(now_ts, 3),
            })

    def get_lease(self, lease_id: str, *, now: float | None = None) -> dict[str, Any] | None:
        if self._closed or not isinstance(lease_id, str) or not lease_id.strip():
            return None
        clean_id = lease_id.strip()
        now_ts = float(now if now is not None else time.time())
        expired: list[ActivityLeaseEntry] = []
        with self._lock:
            if self._closed or not self._host_active():
                return None
            expired = self._prune_locked(now_ts)
            entry = self._entries.get(clean_id)
            snap = (
                {
                    "lease_id": entry.lease_id,
                    "user_id": entry.user_id,
                    "role_id": entry.role_id,
                    "source_plugin": entry.source_plugin,
                    "owner_extension_id": entry.owner_extension_id,
                    "kind": entry.kind,
                    "label": entry.label,
                }
                if entry is not None
                else None
            )
        if expired:
            self._emit_expired(expired, now_ts)
        return snap

    def begin(
        self,
        lease_id: str,
        *,
        user_id: str,
        role_id: str = "",
        source_plugin: str,
        kind: str,
        label: str,
        ttl_seconds: float = ACTIVITY_LEASE_DEFAULT_TTL_SECONDS,
        metadata: Mapping[str, Any] | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        clean_id = _normalize_optional_id(lease_id, label="lease_id", max_len=120, required=True)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160, required=True)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_plugin = _normalize_optional_id(source_plugin, label="source_plugin", max_len=80, required=True)
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)
        clean_kind = _clean_text(kind, 48).lower()
        if not clean_kind:
            raise ValueError("kind must be a non-empty string")
        clean_label = _clean_text(label, 80)
        if not clean_label:
            raise ValueError("label must be a non-empty string")
        ttl = _clamp_ttl(
            ttl_seconds,
            lo=ACTIVITY_LEASE_MIN_TTL_SECONDS,
            hi=ACTIVITY_LEASE_MAX_TTL_SECONDS,
            default=ACTIVITY_LEASE_DEFAULT_TTL_SECONDS,
        )
        clean_meta = _sanitize_bounded_mapping(metadata, max_keys=16, max_depth=2, max_str=120, max_bytes=1024)
        now_ts = float(now if now is not None else time.time())

        expired: list[ActivityLeaseEntry] = []
        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("activity lease registry is closed")
            expired = self._prune_locked(now_ts)
            existing = self._entries.get(clean_id)
            if existing is not None and (
                existing.user_id != clean_user
                or existing.source_plugin != clean_plugin
                or (existing.owner_extension_id and clean_owner_ext and existing.owner_extension_id != clean_owner_ext)
            ):
                raise PermissionError("account_not_authorized" if (existing.owner_extension_id and clean_owner_ext and existing.owner_extension_id != clean_owner_ext) else "activity_lease_owner_mismatch")
            entry = ActivityLeaseEntry(
                lease_id=clean_id,
                user_id=clean_user,
                role_id=clean_role,
                source_plugin=clean_plugin,
                kind=clean_kind,
                label=clean_label,
                ttl_seconds=ttl,
                metadata=clean_meta,
                started_at=existing.started_at if existing is not None else now_ts,
                updated_at=now_ts,
                expires_at=now_ts + ttl,
                heartbeat_count=existing.heartbeat_count if existing is not None else 0,
                owner_extension_id=clean_owner_ext or (existing.owner_extension_id if existing is not None else ""),
            )
            self._entries[clean_id] = entry
            if len(self._entries) > ACTIVITY_LEASE_MAX_ENTRIES:
                oldest_id = min(self._entries.items(), key=lambda pair: pair[1].expires_at)[0]
                if oldest_id != clean_id:
                    self._entries.pop(oldest_id, None)

        self._emit_expired(expired, now_ts)
        out = {
            "ok": True,
            "active": True,
            "lease_id": entry.lease_id,
            "user_id": entry.user_id,
            "role_id": entry.role_id,
            "source_plugin": entry.source_plugin,
            "kind": entry.kind,
            "label": entry.label,
            "ttl_seconds": entry.ttl_seconds,
            "started_at": round(entry.started_at, 3),
            "updated_at": round(entry.updated_at, 3),
            "expires_at": round(entry.expires_at, 3),
            "metadata": deepcopy(entry.metadata),
        }
        self._emit_safe({"action": "started", **{k: v for k, v in out.items() if k != "ok"}})
        return out

    def heartbeat(
        self,
        lease_id: str,
        *,
        ttl_seconds: float | None = None,
        metadata: Mapping[str, Any] | None = None,
        user_id: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        clean_id = _normalize_optional_id(lease_id, label="lease_id", max_len=120, required=True)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160) if user_id is not None else ""
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)
        now_ts = float(now if now is not None else time.time())
        expired: list[ActivityLeaseEntry] = []

        with self._lock:
            if self._closed or not self._host_active():
                return {"ok": False, "active": False, "lease_id": clean_id, "error": "registry_closed", "reason": "registry_closed"}
            expired = self._prune_locked(now_ts)
            entry = self._entries.get(clean_id)
            if entry is None:
                found = None
            elif clean_owner_ext and entry.owner_extension_id and entry.owner_extension_id != clean_owner_ext:
                found = "owner_mismatch"
            elif clean_user and entry.user_id != clean_user:
                found = "mismatch"
            else:
                ttl = (
                    _clamp_ttl(
                        ttl_seconds,
                        lo=ACTIVITY_LEASE_MIN_TTL_SECONDS,
                        hi=ACTIVITY_LEASE_MAX_TTL_SECONDS,
                        default=entry.ttl_seconds,
                    )
                    if ttl_seconds is not None
                    else entry.ttl_seconds
                )
                entry.ttl_seconds = ttl
                entry.updated_at = now_ts
                entry.expires_at = now_ts + ttl
                entry.heartbeat_count += 1
                if isinstance(metadata, Mapping):
                    merged = {**entry.metadata, **_sanitize_bounded_mapping(metadata, max_keys=16, max_depth=2, max_str=120, max_bytes=1024)}
                    entry.metadata = _sanitize_bounded_mapping(merged, max_keys=16, max_depth=2, max_str=120, max_bytes=1024)
                found = {
                    "ok": True,
                    "active": True,
                    "lease_id": entry.lease_id,
                    "user_id": entry.user_id,
                    "role_id": entry.role_id,
                    "source_plugin": entry.source_plugin,
                    "kind": entry.kind,
                    "label": entry.label,
                    "ttl_seconds": entry.ttl_seconds,
                    "heartbeat_count": entry.heartbeat_count,
                    "updated_at": round(entry.updated_at, 3),
                    "expires_at": round(entry.expires_at, 3),
                    "metadata": deepcopy(entry.metadata),
                }

        self._emit_expired(expired, now_ts)
        if found is None:
            return {"ok": False, "active": False, "lease_id": clean_id, "error": "target_not_found", "reason": "target_not_found"}
        if found == "owner_mismatch":
            return {"ok": False, "active": False, "lease_id": clean_id, "error": "account_not_authorized", "reason": "account_not_authorized"}
        if found == "mismatch":
            return {"ok": False, "active": False, "lease_id": clean_id, "error": "account_not_authorized", "reason": "user_mismatch"}
        self._emit_safe({"action": "heartbeat", **{k: v for k, v in found.items() if k != "ok"}})
        return found

    def end(
        self,
        lease_id: str,
        *,
        outcome: str = "completed",
        summary: str = "",
        user_id: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        clean_id = _normalize_optional_id(lease_id, label="lease_id", max_len=120, required=True)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160) if user_id is not None else ""
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)
        clean_outcome = _clean_text(outcome, 40) or "completed"
        clean_summary = _clean_text(summary, 200)
        now_ts = float(now if now is not None else time.time())
        expired: list[ActivityLeaseEntry] = []

        with self._lock:
            expired = self._prune_locked(now_ts)
            entry = self._entries.get(clean_id)
            if entry is None:
                removed = None
            elif clean_owner_ext and entry.owner_extension_id and entry.owner_extension_id != clean_owner_ext:
                removed = "owner_mismatch"
            elif clean_user and entry.user_id != clean_user:
                removed = "mismatch"
            else:
                removed = self._entries.pop(clean_id)

        self._emit_expired(expired, now_ts)
        if removed is None:
            return {"ok": False, "ended": False, "lease_id": clean_id, "error": "target_not_found", "reason": "target_not_found"}
        if removed == "owner_mismatch":
            return {"ok": False, "ended": False, "lease_id": clean_id, "error": "account_not_authorized", "reason": "account_not_authorized"}
        if removed == "mismatch":
            return {"ok": False, "ended": False, "lease_id": clean_id, "error": "account_not_authorized", "reason": "user_mismatch"}
        result = {
            "ok": True,
            "ended": True,
            "lease_id": removed.lease_id,
            "user_id": removed.user_id,
            "role_id": removed.role_id,
            "source_plugin": removed.source_plugin,
            "kind": removed.kind,
            "label": removed.label,
            "outcome": clean_outcome,
            "summary": clean_summary,
            "ended_at": round(now_ts, 3),
        }
        self._emit_safe({"action": "ended", **{k: v for k, v in result.items() if k != "ok"}})
        return result

    def active_leases(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        source_plugin: str = "",
        kind: str = "",
        scope: str = "private",
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        clean_scope = _normalize_scope(scope)
        if clean_scope == "group":
            return []
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_plugin = _normalize_optional_id(source_plugin, label="source_plugin", max_len=80)
        clean_kind = _clean_text(kind, 48).lower()
        now_ts = float(now if now is not None else time.time())
        expired: list[ActivityLeaseEntry] = []

        with self._lock:
            if self._closed or not self._host_active():
                return []
            expired = self._prune_locked(now_ts)
            if not self._entries:
                snapshot: list[ActivityLeaseEntry] = []
            else:
                snapshot = sorted(self._entries.values(), key=lambda e: (-e.updated_at, e.lease_id))

        if expired:
            self._emit_expired(expired, now_ts)

        out: list[dict[str, Any]] = []
        for entry in snapshot:
            if clean_user and entry.user_id != clean_user:
                continue
            if clean_role and entry.role_id and entry.role_id != clean_role:
                continue
            if clean_plugin and entry.source_plugin != clean_plugin:
                continue
            if clean_kind and entry.kind != clean_kind:
                continue
            out.append({
                "lease_id": entry.lease_id,
                "user_id": entry.user_id,
                "role_id": entry.role_id,
                "source_plugin": entry.source_plugin,
                "kind": entry.kind,
                "label": entry.label,
                "ttl_seconds": entry.ttl_seconds,
                "started_at": round(entry.started_at, 3),
                "updated_at": round(entry.updated_at, 3),
                "expires_at": round(entry.expires_at, 3),
                "remaining_seconds": max(0.0, round(entry.expires_at - now_ts, 3)),
                "heartbeat_count": entry.heartbeat_count,
                "metadata": deepcopy(entry.metadata),
            })
        return out

    def is_busy(self, *, user_id: str = "", role_id: str = "", now: float | None = None) -> bool:
        if self._closed or not self._entries:
            return False
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        now_ts = float(now if now is not None else time.time())
        expired: list[ActivityLeaseEntry] = []
        busy = False
        with self._lock:
            if self._closed or not self._host_active():
                return False
            expired = self._prune_locked(now_ts)
            for entry in self._entries.values():
                if clean_user and entry.user_id != clean_user:
                    continue
                if clean_role and entry.role_id and entry.role_id != clean_role:
                    continue
                busy = True
                break
        if expired:
            self._emit_expired(expired, now_ts)
        return busy

    def clear_source(self, source_plugin: str, *, now: float | None = None) -> int:
        if self._closed or not self._entries or not isinstance(source_plugin, str) or not source_plugin.strip():
            return 0
        target = source_plugin.strip()
        now_ts = float(now if now is not None else time.time())
        removed: list[ActivityLeaseEntry] = []
        with self._lock:
            for lid, entry in tuple(self._entries.items()):
                if entry.source_plugin == target:
                    self._entries.pop(lid, None)
                    removed.append(entry)
        for entry in removed:
            self._emit_safe({
                "action": "ended",
                "lease_id": entry.lease_id,
                "user_id": entry.user_id,
                "role_id": entry.role_id,
                "source_plugin": entry.source_plugin,
                "kind": entry.kind,
                "label": entry.label,
                "outcome": "unregistered",
                "ended_at": round(now_ts, 3),
            })
        return len(removed)

    def clear_extension(self, extension_id: str, *, now: float | None = None) -> int:
        if self._closed or not self._entries or not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        target = extension_id.strip()
        now_ts = float(now if now is not None else time.time())
        removed: list[ActivityLeaseEntry] = []
        with self._lock:
            for lid, entry in tuple(self._entries.items()):
                if entry.owner_extension_id == target or entry.source_plugin == target:
                    self._entries.pop(lid, None)
                    removed.append(entry)
        for entry in removed:
            self._emit_safe({
                "action": "ended",
                "lease_id": entry.lease_id,
                "user_id": entry.user_id,
                "role_id": entry.role_id,
                "source_plugin": entry.source_plugin,
                "kind": entry.kind,
                "label": entry.label,
                "outcome": "unregistered",
                "ended_at": round(now_ts, 3),
            })
        return len(removed)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


@dataclass(frozen=True)
class ExternalAfterglowEntry:
    event_id: str
    source_plugin: str
    user_id: str
    role_id: str
    kind: str
    summary: str
    mood_cue: str
    invite_interest: float | bool | None
    metadata: dict[str, Any]
    ttl_seconds: float
    recorded_at: float
    expires_at: float
    owner_extension_id: str = ""


class ExternalAfterglowRegistry:
    """Thread-safe, idempotent, decaying short-term afterglow pool for external events."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        emit_event: Callable[[str, dict[str, Any]], None] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._emit_event = emit_event
        self._entries: dict[tuple[str, str], ExternalAfterglowEntry] = {}
        self._closed = False

    def has_afterglows(self) -> bool:
        return not self._closed and bool(self._entries)

    def _prune_locked(self, now_ts: float) -> int:
        if not self._entries:
            return 0
        expired = [k for k, entry in self._entries.items() if entry.expires_at <= now_ts]
        for k in expired:
            self._entries.pop(k, None)
        return len(expired)

    def _emit_safe(self, topic: str, payload: dict[str, Any]) -> None:
        if callable(self._emit_event):
            try:
                self._emit_event(topic, payload)
            except Exception:
                pass

    def record(
        self,
        event_id: str,
        *,
        user_id: str,
        role_id: str = "",
        source_plugin: str,
        kind: str,
        summary: str,
        mood_cue: str = "",
        invite_interest: float | bool | None = None,
        ttl_seconds: float = AFTERGLOW_DEFAULT_TTL_SECONDS,
        metadata: Mapping[str, Any] | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        clean_id = _normalize_optional_id(event_id, label="event_id", max_len=120, required=True)
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160, required=True)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_plugin = _normalize_optional_id(source_plugin, label="source_plugin", max_len=80, required=True)
        clean_owner_ext = _normalize_optional_id(owner_extension_id, label="extension_id", max_len=120)
        clean_kind = _clean_text(kind, 48).lower()
        if not clean_kind:
            raise ValueError("kind must be a non-empty string")
        clean_summary = _clean_text(summary, AFTERGLOW_MAX_SUMMARY_CHARS)
        if not clean_summary:
            raise ValueError("summary must be a non-empty string")
        clean_mood = _clean_text(mood_cue, AFTERGLOW_MAX_MOOD_CUE_CHARS)
        clean_interest: float | bool | None
        if invite_interest is None or isinstance(invite_interest, bool):
            clean_interest = invite_interest
        elif isinstance(invite_interest, (int, float)) and math.isfinite(invite_interest):
            clean_interest = max(0.0, min(1.0, round(float(invite_interest), 3)))
        else:
            raise ValueError("invite_interest must be None, bool, or a finite float")
        ttl = _clamp_ttl(
            ttl_seconds,
            lo=AFTERGLOW_MIN_TTL_SECONDS,
            hi=AFTERGLOW_MAX_TTL_SECONDS,
            default=AFTERGLOW_DEFAULT_TTL_SECONDS,
        )
        clean_meta = _sanitize_bounded_mapping(metadata, max_keys=16, max_depth=2, max_str=120, max_bytes=1024)
        now_ts = float(now if now is not None else time.time())
        key = (clean_plugin, clean_id)

        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("external afterglow registry is closed")
            self._prune_locked(now_ts)
            existing = self._entries.get(key)
            if existing is not None:
                if existing.user_id != clean_user or (
                    existing.owner_extension_id and clean_owner_ext and existing.owner_extension_id != clean_owner_ext
                ):
                    raise PermissionError("account_not_authorized")
                return {
                    "ok": True,
                    "deduplicated": True,
                    "event_id": existing.event_id,
                    "source_plugin": existing.source_plugin,
                    "user_id": existing.user_id,
                    "role_id": existing.role_id,
                    "kind": existing.kind,
                    "summary": existing.summary,
                    "mood_cue": existing.mood_cue,
                    "invite_interest": existing.invite_interest,
                    "recorded_at": round(existing.recorded_at, 3),
                    "expires_at": round(existing.expires_at, 3),
                }
            entry = ExternalAfterglowEntry(
                event_id=clean_id,
                source_plugin=clean_plugin,
                user_id=clean_user,
                role_id=clean_role,
                kind=clean_kind,
                summary=clean_summary,
                mood_cue=clean_mood,
                invite_interest=clean_interest,
                metadata=clean_meta,
                ttl_seconds=ttl,
                recorded_at=now_ts,
                expires_at=now_ts + ttl,
                owner_extension_id=clean_owner_ext,
            )
            self._entries[key] = entry
            if len(self._entries) > AFTERGLOW_MAX_ENTRIES:
                oldest_key = min(self._entries.items(), key=lambda pair: pair[1].recorded_at)[0]
                if oldest_key != key:
                    self._entries.pop(oldest_key, None)

        receipt = {
            "ok": True,
            "deduplicated": False,
            "event_id": entry.event_id,
            "source_plugin": entry.source_plugin,
            "user_id": entry.user_id,
            "role_id": entry.role_id,
            "kind": entry.kind,
            "summary": entry.summary,
            "mood_cue": entry.mood_cue,
            "invite_interest": entry.invite_interest,
            "ttl_seconds": entry.ttl_seconds,
            "recorded_at": round(entry.recorded_at, 3),
            "expires_at": round(entry.expires_at, 3),
            "metadata": deepcopy(entry.metadata),
        }
        event_doc = {k: v for k, v in receipt.items() if k not in ("ok", "deduplicated")}
        if entry.kind in ("game", "shared_game"):
            self._emit_safe("game.session.ended", event_doc)
        self._emit_safe("external.afterglow.recorded", event_doc)
        return receipt

    def recent(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        source_plugin: str = "",
        kind: str = "",
        scope: str = "private",
        limit: int = 8,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        clean_scope = _normalize_scope(scope)
        if clean_scope == "group":
            return []
        clean_user = _normalize_optional_id(user_id, label="user_id", max_len=160)
        clean_role = _normalize_optional_id(role_id, label="role_id", max_len=160)
        clean_plugin = _normalize_optional_id(source_plugin, label="source_plugin", max_len=80)
        clean_kind = _clean_text(kind, 48).lower()
        max_items = max(1, min(32, int(limit)))
        now_ts = float(now if now is not None else time.time())

        with self._lock:
            if self._closed or not self._host_active():
                return []
            self._prune_locked(now_ts)
            if not self._entries:
                return []
            snapshot = sorted(self._entries.values(), key=lambda e: (-e.recorded_at, e.event_id))

        out: list[dict[str, Any]] = []
        for entry in snapshot:
            if clean_user and entry.user_id != clean_user:
                continue
            if not clean_user and entry.user_id:
                continue
            if clean_role and entry.role_id and entry.role_id != clean_role:
                continue
            if clean_plugin and entry.source_plugin != clean_plugin:
                continue
            if clean_kind and entry.kind != clean_kind:
                continue
            remaining = max(0.0, entry.expires_at - now_ts)
            decay_weight = max(0.0, min(1.0, round(remaining / max(1.0, entry.ttl_seconds), 3)))
            out.append({
                "event_id": entry.event_id,
                "source_plugin": entry.source_plugin,
                "user_id": entry.user_id,
                "role_id": entry.role_id,
                "kind": entry.kind,
                "summary": entry.summary,
                "mood_cue": entry.mood_cue,
                "invite_interest": entry.invite_interest,
                "decay_weight": decay_weight,
                "age_seconds": max(0.0, round(now_ts - entry.recorded_at, 3)),
                "remaining_seconds": round(remaining, 3),
                "recorded_at": round(entry.recorded_at, 3),
                "expires_at": round(entry.expires_at, 3),
                "metadata": deepcopy(entry.metadata),
            })
            if len(out) >= max_items:
                break
        return out

    def clear_source(self, source_plugin: str) -> int:
        if self._closed or not self._entries or not isinstance(source_plugin, str) or not source_plugin.strip():
            return 0
        target = source_plugin.strip()
        removed = 0
        with self._lock:
            for key, entry in tuple(self._entries.items()):
                if entry.source_plugin == target:
                    self._entries.pop(key, None)
                    removed += 1
        return removed

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


@dataclass(frozen=True)
class ProactiveAbilityEntry:
    ability_id: str
    token: str
    plugin_id: str
    label: str
    purpose: str
    description: str
    when: str
    avoid: str
    cooldown_hours: float
    probability: float
    is_available: Callable[..., Any]
    build_material: Callable[..., Any]
    is_active: Callable[[], Any] | None = None
    timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS
    extension_id: str = ""
    extension_token: str = ""


class ProactiveAbilityRegistry:
    """Thread-safe registry for declarative pull-based proactive abilities."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        authorize_fn: Callable[..., tuple[bool, str]] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._authorize_fn = authorize_fn
        self._entries: dict[str, ProactiveAbilityEntry] = {}
        self._last_triggered: dict[tuple[str, str], float] = {}
        self._closed = False

    def has_abilities(self) -> bool:
        return not self._closed and bool(self._entries)

    def register(
        self,
        ability_id: str,
        *,
        plugin: Any,
        label: str,
        purpose: str,
        description: str,
        when: str,
        avoid: str = "",
        cooldown_hours: float = 6.0,
        probability: float = 0.3,
        is_available: Callable[..., Any],
        build_material: Callable[..., Any],
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
        extension_id: str = "",
        extension_token: str = "",
    ) -> str:
        if not isinstance(ability_id, str) or not _ABILITY_ID_RE.fullmatch(ability_id.strip()):
            raise ValueError("ability_id must match ^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
        if not callable(is_available):
            raise ValueError("is_available must be callable")
        if not callable(build_material):
            raise ValueError("build_material must be callable")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        clean_id = ability_id.strip()
        clean_plugin = _plugin_id_from(plugin)
        if not clean_plugin:
            raise ValueError("plugin must identify the owning plugin")
        clean_label = _clean_text(label, 80)
        clean_purpose = _clean_text(purpose, 40).lower() or "chat"
        clean_desc = _clean_text(description, 240)
        clean_when = _clean_text(when, 240)
        clean_avoid = _clean_text(avoid, 240)
        if not clean_label or not clean_desc or not clean_when:
            raise ValueError("label, description, and when must be non-empty strings")
        if (
            isinstance(cooldown_hours, bool)
            or not isinstance(cooldown_hours, (int, float))
            or not math.isfinite(cooldown_hours)
            or cooldown_hours <= 0
        ):
            raise ValueError("cooldown_hours must be a positive finite number")
        clamped_cd = max(PROACTIVE_ABILITY_MIN_COOLDOWN_HOURS, min(PROACTIVE_ABILITY_MAX_COOLDOWN_HOURS, float(cooldown_hours)))
        if (
            isinstance(probability, bool)
            or not isinstance(probability, (int, float))
            or not math.isfinite(probability)
            or not (0.0 <= float(probability) <= 1.0)
        ):
            raise ValueError("probability must be a finite number in [0.0, 1.0]")
        timeout = _validate_timeout(timeout_seconds)
        clean_ext = _normalize_optional_id(extension_id, label="extension_id", max_len=120)
        clean_ext_tok = extension_token.strip() if isinstance(extension_token, str) else ""

        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("proactive ability registry is closed")
            token = f"pab:{clean_id}:{uuid4().hex}"
            self._entries[clean_id] = ProactiveAbilityEntry(
                ability_id=clean_id,
                token=token,
                plugin_id=clean_plugin,
                label=clean_label,
                purpose=clean_purpose,
                description=clean_desc,
                when=clean_when,
                avoid=clean_avoid,
                cooldown_hours=clamped_cd,
                probability=float(probability),
                is_available=is_available,
                build_material=build_material,
                is_active=is_active,
                timeout_seconds=timeout,
                extension_id=clean_ext,
                extension_token=clean_ext_tok,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            removed_id: str | None = None
            if token_or_id in self._entries:
                removed_id = token_or_id
                del self._entries[token_or_id]
            else:
                for aid, entry in tuple(self._entries.items()):
                    if entry.token == token_or_id:
                        removed_id = aid
                        del self._entries[aid]
                        break
            if removed_id is not None:
                for key in tuple(self._last_triggered):
                    if key[0] == removed_id:
                        self._last_triggered.pop(key, None)
                return True
            return False

    def unregister_extension(self, extension_id: str) -> int:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        target = extension_id.strip()
        removed_ids: list[str] = []
        with self._lock:
            for aid, entry in tuple(self._entries.items()):
                if entry.extension_id == target or entry.plugin_id == target:
                    del self._entries[aid]
                    removed_ids.append(aid)
            if removed_ids:
                removed_set = set(removed_ids)
                for key in tuple(self._last_triggered):
                    if key[0] in removed_set:
                        self._last_triggered.pop(key, None)
        return len(removed_ids)

    def list_abilities(self) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        with self._lock:
            ordered = sorted(self._entries.values(), key=lambda e: e.ability_id)
        return [
            {
                "ability_id": entry.ability_id,
                "plugin_id": entry.plugin_id,
                "label": entry.label,
                "purpose": entry.purpose,
                "description": entry.description,
                "when": entry.when,
                "avoid": entry.avoid,
                "cooldown_hours": entry.cooldown_hours,
                "probability": entry.probability,
                "active": (not self._closed and self._host_active() and _check_is_active(entry.is_active)),
            }
            for entry in ordered
        ]

    def mark_triggered(self, ability_id: str, *, context_key: str = "", now: float | None = None) -> None:
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            if not self._closed:
                self._last_triggered[(ability_id, str(context_key or ""))] = now_ts

    def _cooldown_ready(self, ability_id: str, context_key: str, cooldown_hours: float, now_ts: float) -> bool:
        with self._lock:
            last = self._last_triggered.get((ability_id, str(context_key or "")))
        if last is None:
            return True
        return (now_ts - last) >= (cooldown_hours * 3600.0)

    @staticmethod
    def _probability_passes(ability_id: str, context_key: str, rng_seed: str, probability: float) -> bool:
        if probability >= 1.0:
            return True
        if probability <= 0.0:
            return False
        raw = f"{ability_id}|{context_key}|{rng_seed}".encode("utf-8")
        unit = int(hashlib.sha256(raw).hexdigest()[:8], 16) / float(0xFFFFFFFF)
        return unit < probability

    async def evaluate(
        self,
        readonly_ctx: Mapping[str, Any] | None,
        *,
        context_key: str = "",
        user_id: str = "",
        role_id: str = "",
        window_ids: tuple[str, ...] = (),
        now: float | None = None,
        rng_seed: str = "",
        max_candidates: int = 2,
    ) -> list[dict[str, Any]]:
        """Evaluate registered proactive abilities with timeout, error, cooldown, and probability isolation."""
        if self._closed or not self._entries:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: e.ability_id)
        active = [entry for entry in ordered if _check_is_active(entry.is_active)]
        if not active:
            return []

        now_ts = float(now if now is not None else time.time())
        safe_ctx = deepcopy(dict(readonly_ctx)) if isinstance(readonly_ctx, Mapping) else {}
        seed = str(rng_seed or f"{int(now_ts // 60)}")
        cap = max(1, min(8, int(max_candidates)))
        clean_user = str(user_id or "").strip()
        clean_role = str(role_id or "").strip()
        win_tuple = tuple(w for w in (*window_ids, str(context_key or "").strip()) if w)
        candidates: list[dict[str, Any]] = []

        for entry in active:
            if len(candidates) >= cap:
                break
            if entry.extension_id and callable(self._authorize_fn):
                allowed, _reason = await asyncio.to_thread(
                    self._authorize_fn,
                    entry.extension_id,
                    capability=EXTENSION_CAPABILITY_PROACTIVE_ABILITY,
                    extension_token=entry.extension_token,
                    account_id=clean_user,
                    role_id=clean_role,
                    window_ids=win_tuple,
                    require_account=True,
                )
                if not allowed:
                    continue
            if not self._cooldown_ready(entry.ability_id, context_key, entry.cooldown_hours, now_ts):
                continue
            try:
                arity = _positional_arity(entry.is_available)
                args = (deepcopy(safe_ctx),) if arity >= 1 else ()
                avail = await _invoke_with_timeout(
                    entry.is_available,
                    *args,
                    timeout_seconds=min(entry.timeout_seconds, 2.0),
                )
            except Exception as exc:
                logger.debug(
                    "[ExtensionBus] proactive ability '%s' is_available skipped: %s",
                    entry.ability_id,
                    type(exc).__name__,
                )
                continue
            if avail is not True:
                continue
            if not self._probability_passes(entry.ability_id, context_key, seed, entry.probability):
                continue
            try:
                m_arity = _positional_arity(entry.build_material)
                m_args = (deepcopy(safe_ctx),) if m_arity >= 1 else ()
                raw_mat = await _invoke_with_timeout(
                    entry.build_material,
                    *m_args,
                    timeout_seconds=entry.timeout_seconds,
                )
            except Exception as exc:
                logger.debug(
                    "[ExtensionBus] proactive ability '%s' build_material skipped: %s",
                    entry.ability_id,
                    type(exc).__name__,
                )
                continue
            if raw_mat in (None, "", {}):
                continue
            if isinstance(raw_mat, Mapping):
                if raw_mat.get("user_explicit") is True or str(raw_mat.get("urgency") or "").strip().lower() == "user_explicit":
                    logger.warning(
                        "[ExtensionBus] proactive ability '%s' rejected forbidden user_explicit claim",
                        entry.ability_id,
                    )
                    continue
                summary = _clean_text(
                    raw_mat.get("summary") or raw_mat.get("prompt_hint") or raw_mat.get("text") or raw_mat.get("caption"),
                    500,
                )
                facts = _sanitize_bounded_mapping(
                    raw_mat.get("facts") if isinstance(raw_mat.get("facts"), Mapping) else raw_mat,
                    max_keys=24,
                    max_depth=3,
                    max_str=160,
                    max_bytes=2048,
                )
                facts.pop("user_explicit", None)
            elif isinstance(raw_mat, str):
                summary = _clean_text(raw_mat, 500)
                facts = {}
            else:
                continue
            if not summary and not facts:
                continue
            self.mark_triggered(entry.ability_id, context_key=context_key, now=now_ts)
            candidates.append({
                "signal_id": f"ability:{entry.ability_id}:{int(now_ts)}",
                "ability_id": entry.ability_id,
                "extension_id": entry.extension_id,
                "source_plugin": entry.plugin_id,
                "label": entry.label,
                "purpose": entry.purpose,
                "description": entry.description,
                "when": entry.when,
                "avoid": entry.avoid,
                "summary": summary or _compact_mapping_text(facts, max_chars=240),
                "facts": facts,
                "urgency": "ambient",
                "user_explicit": False,
                "ttl_seconds": 1800,
            })
        return candidates

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()
            self._last_triggered.clear()


class ProactiveSignalLedger:
    """Thread-safe, TTL-bounded idempotency & contact-status tracker for pushed proactive signals."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._idem: dict[tuple[str, str, str], tuple[str, float]] = {}
        self._by_contact: dict[str, dict[str, Any]] = {}

    def _prune_locked(self, now_ts: float) -> None:
        for k, (_cid, exp) in tuple(self._idem.items()):
            if exp <= now_ts:
                self._idem.pop(k, None)
        for cid, rec in tuple(self._by_contact.items()):
            # Retain status slightly past signal TTL so polling sees 'skipped/expired' cleanly.
            if float(rec.get("retain_until") or 0.0) <= now_ts:
                self._by_contact.pop(cid, None)

    def lookup_duplicate(
        self,
        *,
        user_id: str,
        source_plugin: str,
        idempotency_key: str,
        now: float | None = None,
    ) -> str | None:
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_locked(now_ts)
            existing = self._idem.get((user_id, source_plugin, idempotency_key))
            if existing is not None and existing[1] > now_ts:
                return existing[0]
        return None

    def record(
        self,
        *,
        contact_id: str,
        origin_key: str,
        user_id: str,
        signal_id: str,
        source_plugin: str,
        idempotency_key: str,
        urgency: str,
        ttl_seconds: float,
        now: float | None = None,
    ) -> None:
        now_ts = float(now if now is not None else time.time())
        expires_at = now_ts + float(ttl_seconds)
        with self._lock:
            self._prune_locked(now_ts)
            self._idem[(user_id, source_plugin, idempotency_key)] = (contact_id, expires_at)
            self._by_contact[contact_id] = {
                "contact_id": contact_id,
                "origin_key": origin_key,
                "user_id": user_id,
                "signal_id": signal_id,
                "source_plugin": source_plugin,
                "urgency": urgency,
                "status": "pending",
                "reason": "queued_in_schedule",
                "linked_contact_id": "",
                "created_at": now_ts,
                "expires_at": expires_at,
                "retain_until": expires_at + 3600.0,
            }
            if len(self._by_contact) > PROACTIVE_SIGNAL_LEDGER_MAX:
                oldest = min(self._by_contact.items(), key=lambda p: float(p[1].get("created_at") or 0.0))[0]
                if oldest != contact_id:
                    self._by_contact.pop(oldest, None)

    def link_dispatched(self, contact_id: str, *, linked_contact_id: str = "", status: str = "pending", reason: str = "") -> None:
        if not contact_id:
            return
        with self._lock:
            rec = self._by_contact.get(contact_id)
            if rec is None:
                return
            if linked_contact_id:
                rec["linked_contact_id"] = str(linked_contact_id)
            if status:
                rec["status"] = str(status)
            if reason:
                rec["reason"] = str(reason)

    def get_for_origin(self, *, origin_key: str, contact_id: str, now: float | None = None) -> dict[str, Any] | None:
        if not origin_key or not contact_id:
            return None
        now_ts = float(now if now is not None else time.time())
        with self._lock:
            self._prune_locked(now_ts)
            rec = self._by_contact.get(contact_id)
            if rec is None or rec.get("origin_key") != origin_key:
                return None
            out = dict(rec)
        if out.get("status") == "pending" and not out.get("linked_contact_id") and float(out.get("expires_at") or 0.0) <= now_ts:
            out["status"] = "skipped"
            out["reason"] = "signal_expired"
        return out

    def close(self) -> None:
        with self._lock:
            self._idem.clear()
            self._by_contact.clear()


def _is_forbidden_setting_key(key: str) -> bool:
    if not isinstance(key, str) or not key.strip():
        return True
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key.strip()).lower()
    if any(sub in expanded for sub in _FORBIDDEN_SETTING_SUBSTRINGS):
        return True
    tokens = {tok for tok in re.split(r"[^a-z0-9]+", expanded) if tok}
    return bool(tokens & _FORBIDDEN_SETTING_TOKENS)


def _sanitize_capability_text(value: Any, limit: int = 240, *, preserve_newlines: bool = False) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", " ")
    text = _URL_CREDS_RE.sub("://***@", text)
    text = _SECRET_TOKEN_RE.sub("[redacted]", text)
    text = _UNC_PATH_RE.sub("[local-path]", text)
    text = _WIN_PATH_RE.sub("[local-path]", text)
    text = _UNIX_PATH_RE.sub("[local-path]", text)
    if preserve_newlines:
        lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return cleaned[:limit]
    return " ".join(text.split())[:limit]


def _sanitize_service_content(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return text[:limit]


def _strip_secret_mapping_keys(raw: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return None
    if isinstance(raw, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in raw.items():
            key = str(k or "").strip()
            if not key or _is_forbidden_setting_key(key):
                continue
            cleaned[key] = _strip_secret_mapping_keys(v, depth=depth + 1)
        return cleaned
    if isinstance(raw, (list, tuple)):
        return [_strip_secret_mapping_keys(item, depth=depth + 1) for item in raw]
    if isinstance(raw, str):
        return _sanitize_capability_text(raw, 400)
    return raw


def _normalize_capability_schema(raw_schema: Any) -> list[dict[str, Any]]:
    if raw_schema is None:
        return []
    if not isinstance(raw_schema, (list, tuple)):
        raise ValueError("settings_schema must be a list or tuple")
    if len(raw_schema) > CAPABILITY_PANEL_MAX_SETTINGS:
        raise ValueError(f"settings_schema supports at most {CAPABILITY_PANEL_MAX_SETTINGS} items")
    normalized: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for item in raw_schema:
        if not isinstance(item, Mapping):
            raise ValueError("each settings_schema item must be a mapping")
        raw_key = item.get("key")
        if not isinstance(raw_key, str) or not _SETTING_KEY_RE.fullmatch(raw_key.strip()):
            raise ValueError("settings_schema item has invalid 'key'")
        key = raw_key.strip()
        if _is_forbidden_setting_key(key):
            raise ValueError(f"settings_schema key '{key}' is forbidden")
        if key in seen_keys:
            raise ValueError(f"duplicate settings_schema key '{key}'")
        seen_keys.add(key)

        raw_type = item.get("type")
        if not isinstance(raw_type, str) or raw_type.strip().lower() not in ALLOWED_CAPABILITY_SETTING_TYPES:
            raise ValueError(f"settings_schema key '{key}' uses disallowed type")
        field_type = raw_type.strip().lower()

        label = _sanitize_capability_text(item.get("label"), 64)
        if not label:
            raise ValueError(f"settings_schema key '{key}' requires non-empty 'label'")

        spec: dict[str, Any] = {
            "key": key,
            "type": field_type,
            "label": label,
            "readonly": field_type == "text_readonly" or bool(item.get("readonly", False)),
        }
        help_text = _sanitize_capability_text(item.get("help") or item.get("description"), 200)
        if help_text:
            spec["help"] = help_text
        unit = _sanitize_capability_text(item.get("unit"), 24)
        if unit:
            spec["unit"] = unit
        section = _sanitize_capability_text(item.get("section") or item.get("group"), 48)
        if section:
            spec["section"] = section

        if field_type == "bool":
            if "default" in item and item["default"] is not None:
                if type(item["default"]) is not bool:
                    raise ValueError(f"bool setting '{key}' default must be bool")
                spec["default"] = item["default"]
        elif field_type == "int":
            lo = item.get("min")
            hi = item.get("max")
            step = item.get("step")
            if lo is not None:
                if type(lo) is not int:
                    raise ValueError(f"int setting '{key}' min must be int")
                spec["min"] = lo
            if hi is not None:
                if type(hi) is not int:
                    raise ValueError(f"int setting '{key}' max must be int")
                spec["max"] = hi
            if "min" in spec and "max" in spec and spec["min"] > spec["max"]:
                raise ValueError(f"int setting '{key}' min exceeds max")
            if step is not None:
                if type(step) is not int or step <= 0:
                    raise ValueError(f"int setting '{key}' step must be positive int")
                spec["step"] = step
            if "default" in item and item["default"] is not None:
                default_val = item["default"]
                if type(default_val) is not int:
                    raise ValueError(f"int setting '{key}' default must be int")
                if "min" in spec and default_val < spec["min"]:
                    raise ValueError(f"int setting '{key}' default below min")
                if "max" in spec and default_val > spec["max"]:
                    raise ValueError(f"int setting '{key}' default above max")
                spec["default"] = default_val
        elif field_type == "float":
            lo = item.get("min")
            hi = item.get("max")
            step = item.get("step")
            if lo is not None:
                if isinstance(lo, bool) or not isinstance(lo, (int, float)) or not math.isfinite(lo):
                    raise ValueError(f"float setting '{key}' min must be finite number")
                spec["min"] = float(lo)
            if hi is not None:
                if isinstance(hi, bool) or not isinstance(hi, (int, float)) or not math.isfinite(hi):
                    raise ValueError(f"float setting '{key}' max must be finite number")
                spec["max"] = float(hi)
            if "min" in spec and "max" in spec and spec["min"] > spec["max"]:
                raise ValueError(f"float setting '{key}' min exceeds max")
            if step is not None:
                if isinstance(step, bool) or not isinstance(step, (int, float)) or not math.isfinite(step) or step <= 0:
                    raise ValueError(f"float setting '{key}' step must be positive finite number")
                spec["step"] = float(step)
            if "default" in item and item["default"] is not None:
                default_val = item["default"]
                if isinstance(default_val, bool) or not isinstance(default_val, (int, float)) or not math.isfinite(default_val):
                    raise ValueError(f"float setting '{key}' default must be finite number")
                default_f = float(default_val)
                if "min" in spec and default_f < spec["min"]:
                    raise ValueError(f"float setting '{key}' default below min")
                if "max" in spec and default_f > spec["max"]:
                    raise ValueError(f"float setting '{key}' default above max")
                spec["default"] = default_f
        elif field_type == "select":
            raw_opts = item.get("options")
            if not isinstance(raw_opts, (list, tuple)) or not raw_opts or len(raw_opts) > 32:
                raise ValueError(f"select setting '{key}' requires 1..32 options")
            options: list[dict[str, str]] = []
            seen_vals: set[str] = set()
            for opt in raw_opts:
                if isinstance(opt, str):
                    opt_val = _clean_text(opt, 80)
                    opt_label = _sanitize_capability_text(opt, 80)
                elif isinstance(opt, Mapping):
                    opt_val = _clean_text(opt.get("value"), 80)
                    opt_label = _sanitize_capability_text(opt.get("label") or opt_val, 80)
                else:
                    raise ValueError(f"select setting '{key}' has invalid option entry")
                if not opt_val or opt_val in seen_vals:
                    raise ValueError(f"select setting '{key}' has empty or duplicate option value")
                seen_vals.add(opt_val)
                options.append({"value": opt_val, "label": opt_label or opt_val})
            spec["options"] = options
            if "default" in item and item["default"] is not None:
                default_val = _clean_text(item["default"], 80)
                if default_val not in seen_vals:
                    raise ValueError(f"select setting '{key}' default not in options")
                spec["default"] = default_val
        elif field_type == "text_readonly":
            if "default" in item and item["default"] is not None:
                spec["default"] = _sanitize_capability_text(str(item["default"]), 200)

        normalized.append(spec)
    return normalized


def _normalize_capability_actions(raw_actions: Any) -> list[dict[str, Any]]:
    if raw_actions is None:
        return []
    if not isinstance(raw_actions, (list, tuple)):
        raise ValueError("actions must be a list or tuple")
    if len(raw_actions) > CAPABILITY_PANEL_MAX_ACTIONS:
        raise ValueError(f"actions supports at most {CAPABILITY_PANEL_MAX_ACTIONS} items")
    normalized: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_actions:
        if not isinstance(item, Mapping):
            raise ValueError("each action must be a mapping")
        raw_id = item.get("id")
        if not isinstance(raw_id, str) or not _ACTION_ID_RE.fullmatch(raw_id.strip()):
            raise ValueError("action has invalid 'id'")
        action_id = raw_id.strip()
        if action_id in seen_ids:
            raise ValueError(f"duplicate action id '{action_id}'")
        seen_ids.add(action_id)
        label = _sanitize_capability_text(item.get("label"), 48)
        if not label:
            raise ValueError(f"action '{action_id}' requires non-empty 'label'")
        raw_icon = item.get("icon")
        icon = ""
        if raw_icon is not None and str(raw_icon).strip():
            cand_icon = str(raw_icon).strip().lower()
            if cand_icon not in ALLOWED_CAPABILITY_ICONS:
                raise ValueError(f"action '{action_id}' uses disallowed icon '{cand_icon}'")
            icon = cand_icon
        tone = str(item.get("tone") or "neutral").strip().lower()
        if tone not in ("neutral", "warn", "primary", "danger"):
            raise ValueError(f"action '{action_id}' uses invalid tone")
        confirm = _sanitize_capability_text(item.get("confirm"), 200)
        description = _sanitize_capability_text(item.get("description"), 160)
        action_doc: dict[str, Any] = {
            "id": action_id,
            "label": label,
            "icon": icon,
            "tone": tone,
            "disabled": bool(item.get("disabled", False)),
        }
        if confirm:
            action_doc["confirm"] = confirm
        if description:
            action_doc["description"] = description
        normalized.append(action_doc)
    return normalized


def _validate_capability_settings_changes(
    schema: list[dict[str, Any]],
    changes: Mapping[str, Any],
) -> dict[str, Any]:
    if not isinstance(changes, Mapping) or not changes:
        raise ValueError("changes must be a non-empty mapping")
    if len(changes) > CAPABILITY_PANEL_MAX_SETTINGS:
        raise ValueError("too many setting changes in one request")
    by_key = {item["key"]: item for item in schema}
    validated: dict[str, Any] = {}
    for raw_key, raw_value in changes.items():
        if not isinstance(raw_key, str) or not raw_key.strip():
            raise ValueError("setting key must be a non-empty string")
        key = raw_key.strip()
        if _is_forbidden_setting_key(key):
            raise ValueError(f"setting key '{key}' is forbidden")
        field = by_key.get(key)
        if field is None:
            raise ValueError(f"unknown setting key '{key}'")
        field_type = field["type"]
        if field_type == "text_readonly" or field.get("readonly") is True:
            raise ValueError(f"setting '{key}' is read-only")
        if field_type == "bool":
            if type(raw_value) is not bool:
                raise ValueError(f"setting '{key}' expects a boolean")
            validated[key] = raw_value
        elif field_type == "int":
            if type(raw_value) is not int:
                raise ValueError(f"setting '{key}' expects an integer")
            if "min" in field and raw_value < field["min"]:
                raise ValueError(f"setting '{key}' is below minimum {field['min']}")
            if "max" in field and raw_value > field["max"]:
                raise ValueError(f"setting '{key}' exceeds maximum {field['max']}")
            validated[key] = raw_value
        elif field_type == "float":
            if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)) or not math.isfinite(raw_value):
                raise ValueError(f"setting '{key}' expects a finite number")
            val_f = float(raw_value)
            if "min" in field and val_f < field["min"]:
                raise ValueError(f"setting '{key}' is below minimum {field['min']}")
            if "max" in field and val_f > field["max"]:
                raise ValueError(f"setting '{key}' exceeds maximum {field['max']}")
            validated[key] = val_f
        elif field_type == "select":
            if type(raw_value) is not str:
                raise ValueError(f"setting '{key}' expects a string option")
            allowed_vals = {opt["value"] for opt in field.get("options", ())}
            if raw_value not in allowed_vals:
                raise ValueError(f"setting '{key}' value is not in allowed options")
            validated[key] = raw_value
        else:
            raise ValueError(f"setting '{key}' has unsupported type")
    return validated


@dataclass(slots=True)
class CapabilityPanelEntry:
    panel_id: str
    token: str
    plugin_id: str
    plugin: Any
    slot: str
    secondary_slots: tuple[str, ...]
    title: str
    subtitle: str
    icon: str
    priority: int
    is_active: Callable[[], Any] | None = None
    get_status: Callable[..., Any] | None = None
    settings_schema: Any = None
    update_settings: Callable[..., Any] | None = None
    actions: Any = None
    run_action: Callable[..., Any] | None = None
    service_types: tuple[str, ...] = ()
    config_route: str = "/#/extension/plugins"
    plugin_verifier: Callable[[str, Any], bool] | None = None


class CapabilityPanelRegistry:
    """Thread-safe declarative capability panel registry (companion.capability-panel.v1)."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._plugin_verifier = plugin_verifier
        self._entries: dict[str, CapabilityPanelEntry] = {}
        self._status_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._closed = False

    def _verify_plugin(self, plugin_id: str, plugin: Any, entry_verifier: Callable[[str, Any], bool] | None = None) -> bool:
        verifier = entry_verifier or self._plugin_verifier
        if verifier is None:
            return True
        if plugin is None:
            return False
        try:
            return bool(verifier(plugin_id, plugin))
        except Exception:
            return False

    def register(
        self,
        panel_id: str,
        *,
        plugin_id: str,
        plugin: Any,
        slot: str,
        secondary_slots: Any = (),
        title: str,
        subtitle: str = "",
        icon: str = "puzzle",
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        get_status: Callable[..., Any] | None = None,
        settings_schema: Any = None,
        update_settings: Callable[..., Any] | None = None,
        actions: Any = None,
        run_action: Callable[..., Any] | None = None,
        service_types: Any = (),
        config_route: str = "/#/extension/plugins",
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> str:
        if not isinstance(panel_id, str) or not _PANEL_ID_RE.fullmatch(panel_id.strip()):
            raise ValueError("panel_id must match ^[A-Za-z][A-Za-z0-9_.:-]{0,79}$")
        clean_panel_id = panel_id.strip()
        clean_plugin_id = _normalize_optional_id(plugin_id, label="plugin_id", max_len=120, required=True)
        if not self._verify_plugin(clean_plugin_id, plugin, plugin_verifier):
            raise PermissionError("extension_instance_mismatch")
        if not isinstance(slot, str) or slot.strip() not in ALLOWED_CAPABILITY_SLOTS:
            raise ValueError("slot must be in ALLOWED_CAPABILITY_SLOTS")
        clean_slot = slot.strip()

        sec_list: list[str] = []
        if secondary_slots:
            if isinstance(secondary_slots, str) or not isinstance(secondary_slots, (list, tuple, set, frozenset)):
                raise ValueError("secondary_slots must be an iterable of slot names")
            for s in secondary_slots:
                if not isinstance(s, str) or s.strip() not in ALLOWED_CAPABILITY_SLOTS:
                    raise ValueError("secondary_slots contains disallowed slot")
                cs = s.strip()
                if cs == clean_slot:
                    raise ValueError("secondary_slots must not duplicate primary slot")
                if cs not in sec_list:
                    sec_list.append(cs)
            if len(sec_list) > CAPABILITY_PANEL_MAX_SECONDARY_SLOTS:
                raise ValueError(f"secondary_slots allows at most {CAPABILITY_PANEL_MAX_SECONDARY_SLOTS} entries")

        if not isinstance(title, str) or not title.strip() or len(title.strip()) > CAPABILITY_PANEL_MAX_TITLE_CHARS:
            raise ValueError(f"title must be a non-empty string of at most {CAPABILITY_PANEL_MAX_TITLE_CHARS} chars")
        clean_title = _sanitize_capability_text(title, CAPABILITY_PANEL_MAX_TITLE_CHARS)
        if not clean_title:
            raise ValueError("title must be non-empty")

        if subtitle is None:
            clean_subtitle = ""
        elif not isinstance(subtitle, str) or len(subtitle.strip()) > CAPABILITY_PANEL_MAX_SUBTITLE_CHARS:
            raise ValueError(f"subtitle must be a string of at most {CAPABILITY_PANEL_MAX_SUBTITLE_CHARS} chars")
        else:
            clean_subtitle = _sanitize_capability_text(subtitle, CAPABILITY_PANEL_MAX_SUBTITLE_CHARS)

        if icon is None or (isinstance(icon, str) and not icon.strip()):
            clean_icon = "puzzle"
        elif isinstance(icon, str) and icon.strip().lower() in ALLOWED_CAPABILITY_ICONS:
            clean_icon = icon.strip().lower()
        else:
            raise ValueError("icon must be in ALLOWED_CAPABILITY_ICONS")

        prio = _validate_priority(priority)
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        if get_status is not None and not callable(get_status):
            raise ValueError("get_status must be callable or None")
        if update_settings is not None and not callable(update_settings):
            raise ValueError("update_settings must be callable or None")
        if run_action is not None and not callable(run_action):
            raise ValueError("run_action must be callable or None")

        if settings_schema is not None and not callable(settings_schema):
            normalized_schema: Any = tuple(_normalize_capability_schema(settings_schema))
        else:
            normalized_schema = settings_schema

        if actions is not None and not callable(actions):
            normalized_actions: Any = tuple(_normalize_capability_actions(actions))
        else:
            normalized_actions = actions

        clean_services: list[str] = []
        if service_types:
            if isinstance(service_types, str) or not isinstance(service_types, (list, tuple, set, frozenset)):
                raise ValueError("service_types must be an iterable of allowed service types")
            for st in service_types:
                if not isinstance(st, str) or st.strip() not in ALLOWED_SERVICE_TYPES:
                    raise ValueError("service_types contains disallowed service type")
                cst = st.strip()
                if cst not in clean_services:
                    clean_services.append(cst)

        clean_route = _sanitize_route(config_route) if config_route else ""

        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("capability panel registry is closed")
            existing = self._entries.get(clean_panel_id)
            if existing is not None:
                same_owner = existing.plugin_id == clean_plugin_id and existing.plugin is plugin
                if not same_owner and self._verify_plugin(existing.plugin_id, existing.plugin, existing.plugin_verifier) and _check_is_active(existing.is_active):
                    raise PermissionError("panel_id_already_registered")
            token = f"panel:{clean_panel_id}:{uuid4().hex}"
            self._entries[clean_panel_id] = CapabilityPanelEntry(
                panel_id=clean_panel_id,
                token=token,
                plugin_id=clean_plugin_id,
                plugin=plugin,
                slot=clean_slot,
                secondary_slots=tuple(sec_list),
                title=clean_title,
                subtitle=clean_subtitle,
                icon=clean_icon,
                priority=prio,
                is_active=is_active,
                get_status=get_status,
                settings_schema=normalized_schema,
                update_settings=update_settings,
                actions=normalized_actions,
                run_action=run_action,
                service_types=tuple(clean_services),
                config_route=clean_route,
                plugin_verifier=plugin_verifier,
            )
            self._status_cache.pop(clean_panel_id, None)
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        with self._lock:
            if token_or_id in self._entries:
                del self._entries[token_or_id]
                self._status_cache.pop(token_or_id, None)
                return True
            for pid, entry in tuple(self._entries.items()):
                if entry.token == token_or_id:
                    del self._entries[pid]
                    self._status_cache.pop(pid, None)
                    return True
            return False

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for pid, entry in tuple(self._entries.items()):
                if entry.plugin_id == target:
                    del self._entries[pid]
                    self._status_cache.pop(pid, None)
                    removed += 1
        return removed

    def has_panels(self) -> bool:
        return (not self._closed) and bool(self._entries)

    def invalidate_cache(self, panel_id: str | None = None) -> None:
        with self._lock:
            if panel_id is None:
                self._status_cache.clear()
            else:
                self._status_cache.pop(panel_id, None)

    def _entry_is_live(self, entry: CapabilityPanelEntry) -> bool:
        if not self._verify_plugin(entry.plugin_id, entry.plugin, entry.plugin_verifier):
            return False
        return _check_is_active(entry.is_active)

    def active_entries(self, slot: str | None = None) -> list[CapabilityPanelEntry]:
        if self._closed or not self._entries:
            return []
        if slot is not None:
            if not isinstance(slot, str) or slot.strip() not in ALLOWED_CAPABILITY_SLOTS:
                return []
            target_slot = slot.strip()
        else:
            target_slot = None
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            ordered = sorted(self._entries.values(), key=lambda e: (-e.priority, e.panel_id))
        result: list[CapabilityPanelEntry] = []
        for entry in ordered:
            if target_slot is not None and entry.slot != target_slot and target_slot not in entry.secondary_slots:
                continue
            if self._entry_is_live(entry):
                result.append(entry)
        return result

    def _get_live_entry(self, panel_id: str) -> CapabilityPanelEntry | None:
        if self._closed or not self._entries or not isinstance(panel_id, str) or not panel_id.strip():
            return None
        with self._lock:
            if self._closed or not self._host_active():
                return None
            entry = self._entries.get(panel_id.strip())
        if entry is None or not self._entry_is_live(entry):
            return None
        return entry

    def _resolve_schema(self, entry: CapabilityPanelEntry) -> list[dict[str, Any]]:
        raw = entry.settings_schema
        if raw is None:
            return []
        if callable(raw):
            try:
                resolved = raw()
                if inspect.isawaitable(resolved):
                    if inspect.iscoroutine(resolved):
                        resolved.close()
                    return []
                return _normalize_capability_schema(resolved)
            except Exception:
                return []
        return [deepcopy(item) for item in raw]

    def _resolve_actions(self, entry: CapabilityPanelEntry) -> list[dict[str, Any]]:
        raw = entry.actions
        if raw is None:
            return []
        if callable(raw):
            try:
                resolved = raw()
                if inspect.isawaitable(resolved):
                    if inspect.iscoroutine(resolved):
                        resolved.close()
                    return []
                return _normalize_capability_actions(resolved)
            except Exception:
                return []
        return [deepcopy(item) for item in raw]

    def list_panels(self, slot: str | None = None) -> list[dict[str, Any]]:
        entries = self.active_entries(slot)
        if not entries:
            return []
        return [
            {
                "panel_id": entry.panel_id,
                "plugin_id": entry.plugin_id,
                "slot": entry.slot,
                "secondary_slots": list(entry.secondary_slots),
                "title": entry.title,
                "subtitle": entry.subtitle,
                "icon": entry.icon,
                "priority": entry.priority,
                "service_types": list(entry.service_types),
                "config_route": entry.config_route,
            }
            for entry in entries
        ]

    def _sanitize_status_snapshot(
        self,
        entry: CapabilityPanelEntry,
        raw_status: Any,
        schema: list[dict[str, Any]],
        actions: list[dict[str, Any]],
        services: list[dict[str, Any]],
        *,
        fallback_state: str = "ready",
        fallback_warning: str = "",
    ) -> dict[str, Any]:
        default_labels = {
            "ready": "运行正常",
            "degraded": "部分降级",
            "disabled": "已暂停",
            "unavailable": "暂不可用",
        }
        status_map = raw_status if isinstance(raw_status, Mapping) else {}
        clean_map = _strip_secret_mapping_keys(status_map)
        if not isinstance(clean_map, dict):
            clean_map = {}

        raw_state = str(clean_map.get("state") or fallback_state).strip().lower()
        state = raw_state if raw_state in default_labels else fallback_state
        state_label = _sanitize_capability_text(clean_map.get("state_label"), 32) or default_labels[state]
        summary = _sanitize_capability_text(clean_map.get("summary"), 160)
        version = _sanitize_capability_text(clean_map.get("version"), 32)

        metrics: list[dict[str, Any]] = []
        raw_metrics = status_map.get("metrics") if isinstance(status_map, Mapping) else None
        if isinstance(raw_metrics, (list, tuple)):
            for item in raw_metrics[:6]:
                if not isinstance(item, Mapping):
                    continue
                label = _sanitize_capability_text(item.get("label"), 32)
                raw_val = item.get("value")
                val_str = _sanitize_capability_text(str(raw_val) if raw_val is not None else "", 48)
                if not label or not val_str:
                    continue
                metric: dict[str, Any] = {"label": label, "value": val_str}
                detail = _sanitize_capability_text(item.get("detail"), 96)
                if detail:
                    metric["detail"] = detail
                tone = str(item.get("tone") or "").strip().lower()
                if tone in ("ok", "warn", "danger", "neutral", "accent"):
                    metric["tone"] = tone
                metrics.append(metric)

        badges: list[dict[str, Any]] = []
        raw_badges = status_map.get("badges") if isinstance(status_map, Mapping) else None
        if isinstance(raw_badges, (list, tuple)):
            for item in raw_badges[:6]:
                if not isinstance(item, Mapping):
                    continue
                label = _sanitize_capability_text(item.get("label"), 48)
                if not label:
                    continue
                tone = str(item.get("tone") or "neutral").strip().lower()
                if tone not in ("ok", "warn", "danger", "neutral", "accent"):
                    tone = "neutral"
                badges.append({"label": label, "tone": tone})

        warnings: list[str] = []
        raw_warnings = status_map.get("warnings") if isinstance(status_map, Mapping) else None
        if isinstance(raw_warnings, (list, tuple)):
            for item in raw_warnings[:4]:
                msg = _sanitize_capability_text(str(item), 180)
                if msg:
                    warnings.append(msg)
        if fallback_warning and fallback_warning not in warnings and len(warnings) < 4:
            warnings.append(fallback_warning)

        raw_values = status_map.get("values") if isinstance(status_map, Mapping) else None
        raw_values_map = raw_values if isinstance(raw_values, Mapping) else {}
        values: dict[str, Any] = {}
        for field in schema:
            key = field["key"]
            if _is_forbidden_setting_key(key):
                continue
            ftype = field["type"]
            if key in raw_values_map:
                cand = raw_values_map[key]
                if ftype == "bool" and type(cand) is bool:
                    values[key] = cand
                    continue
                if ftype == "int" and type(cand) is int:
                    values[key] = cand
                    continue
                if ftype == "float" and not isinstance(cand, bool) and isinstance(cand, (int, float)) and math.isfinite(cand):
                    values[key] = float(cand)
                    continue
                if ftype == "select" and isinstance(cand, str):
                    allowed = {opt["value"] for opt in field.get("options", ())}
                    if cand in allowed:
                        values[key] = cand
                        continue
                if ftype == "text_readonly" and cand is not None:
                    values[key] = _sanitize_capability_text(str(cand), 200)
                    continue
            if "default" in field:
                values[key] = field["default"]

        raw_rev = _clean_text(clean_map.get("revision"), 80)
        if raw_rev:
            revision = raw_rev
        else:
            digest_src = json.dumps(
                {"panel_id": entry.panel_id, "schema": schema, "values": values},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            revision = hashlib.sha256(digest_src).hexdigest()[:16]

        return {
            "schema_version": CAPABILITY_STATUS_SCHEMA,
            "panel_id": entry.panel_id,
            "plugin_id": entry.plugin_id,
            "slot": entry.slot,
            "secondary_slots": list(entry.secondary_slots),
            "title": entry.title,
            "subtitle": entry.subtitle,
            "icon": entry.icon,
            "priority": entry.priority,
            "state": state,
            "state_label": state_label,
            "summary": summary,
            "version": version,
            "metrics": metrics,
            "badges": badges,
            "warnings": warnings,
            "schema": schema,
            "values": values,
            "revision": revision,
            "actions": actions,
            "can_update_settings": entry.update_settings is not None and any(
                item["type"] != "text_readonly" and not item.get("readonly") for item in schema
            ),
            "service_types": list(entry.service_types),
            "services": deepcopy(services),
            "config_route": entry.config_route,
        }

    async def _collect_one(
        self,
        entry: CapabilityPanelEntry,
        *,
        force_refresh: bool = False,
        services_lookup: Callable[[CapabilityPanelEntry], list[dict[str, Any]]] | None = None,
        status_timeout_seconds: float = CAPABILITY_PANEL_STATUS_TIMEOUT_SECONDS,
        cache_ttl_seconds: float = CAPABILITY_PANEL_CACHE_TTL_SECONDS,
    ) -> dict[str, Any]:
        services = services_lookup(entry) if callable(services_lookup) else []
        now_mono = time.monotonic()
        if not force_refresh and cache_ttl_seconds > 0:
            with self._lock:
                cached = self._status_cache.get(entry.panel_id)
                if (
                    cached is not None
                    and cached[1].get("_entry_token") == entry.token
                    and (now_mono - cached[0]) <= float(cache_ttl_seconds)
                ):
                    snap = deepcopy(cached[1]["snapshot"])
                    snap["services"] = deepcopy(services)
                    return snap

        schema = self._resolve_schema(entry)
        actions = self._resolve_actions(entry)
        raw_status: Any = None
        fallback_state = "ready"
        fallback_warning = ""
        if entry.get_status is not None:
            try:
                raw_status = await _invoke_with_timeout(
                    entry.get_status,
                    timeout_seconds=min(float(status_timeout_seconds), 5.0),
                )
            except (asyncio.TimeoutError, TimeoutError):
                fallback_state = "degraded"
                fallback_warning = "面板状态读取超时，已自动隔离"
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("CEP capability panel get_status failed id=%s err=%s", entry.panel_id, type(exc).__name__)
                fallback_state = "degraded"
                fallback_warning = "面板状态读取异常，已自动隔离"

        snapshot = self._sanitize_status_snapshot(
            entry,
            raw_status,
            schema,
            actions,
            services,
            fallback_state=fallback_state,
            fallback_warning=fallback_warning,
        )
        if fallback_state == "ready" and cache_ttl_seconds > 0:
            with self._lock:
                if not self._closed and entry.panel_id in self._entries:
                    self._status_cache[entry.panel_id] = (
                        time.monotonic(),
                        {"_entry_token": entry.token, "snapshot": deepcopy(snapshot)},
                    )
        return snapshot

    async def collect_panels(
        self,
        slot: str | None = None,
        *,
        force_refresh: bool = False,
        services_lookup: Callable[[CapabilityPanelEntry], list[dict[str, Any]]] | None = None,
        status_timeout_seconds: float = CAPABILITY_PANEL_STATUS_TIMEOUT_SECONDS,
        cache_ttl_seconds: float = CAPABILITY_PANEL_CACHE_TTL_SECONDS,
    ) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        entries = self.active_entries(slot)
        if not entries:
            return []
        return list(
            await asyncio.gather(
                *(
                    self._collect_one(
                        entry,
                        force_refresh=force_refresh,
                        services_lookup=services_lookup,
                        status_timeout_seconds=status_timeout_seconds,
                        cache_ttl_seconds=cache_ttl_seconds,
                    )
                    for entry in entries
                )
            )
        )

    async def apply_settings(
        self,
        panel_id: str,
        *,
        revision: str,
        changes: Mapping[str, Any],
        services_lookup: Callable[[CapabilityPanelEntry], list[dict[str, Any]]] | None = None,
        timeout_seconds: float = CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        entry = self._get_live_entry(panel_id)
        if entry is None:
            raise KeyError("panel_not_found")
        if entry.update_settings is None:
            raise PermissionError("panel_settings_readonly")
        current = await self._collect_one(
            entry,
            force_refresh=True,
            services_lookup=services_lookup,
        )
        clean_rev = _clean_text(revision, 80)
        if not clean_rev or clean_rev != current["revision"]:
            err = RuntimeError("panel_revision_conflict")
            setattr(err, "panel", current)
            raise err
        validated = _validate_capability_settings_changes(current["schema"], changes)
        raw_result = await _invoke_with_timeout(
            entry.update_settings,
            dict(validated),
            timeout_seconds=min(float(timeout_seconds), CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS),
        )
        self.invalidate_cache(entry.panel_id)
        refreshed = await self._collect_one(
            entry,
            force_refresh=True,
            services_lookup=services_lookup,
        )
        ok = True
        message = ""
        if isinstance(raw_result, Mapping):
            if "ok" in raw_result:
                ok = bool(raw_result.get("ok"))
            message = _sanitize_capability_text(raw_result.get("message") or raw_result.get("reason"), 240)
        return {"ok": ok, "message": message, "panel": refreshed}

    async def execute_action(
        self,
        panel_id: str,
        action_id: str,
        *,
        services_lookup: Callable[[CapabilityPanelEntry], list[dict[str, Any]]] | None = None,
        timeout_seconds: float = CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        entry = self._get_live_entry(panel_id)
        if entry is None:
            raise KeyError("panel_not_found")
        if entry.run_action is None:
            raise PermissionError("panel_actions_unavailable")
        clean_action = _clean_text(action_id, 64)
        actions = self._resolve_actions(entry)
        matched = next((act for act in actions if act["id"] == clean_action), None)
        if matched is None:
            raise ValueError("unknown_panel_action")
        if matched.get("disabled"):
            raise ValueError("panel_action_disabled")
        try:
            raw_result = await _invoke_with_timeout(
                entry.run_action,
                clean_action,
                timeout_seconds=min(float(timeout_seconds), CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS),
            )
            ok = True
            message = ""
            if isinstance(raw_result, Mapping):
                if "ok" in raw_result:
                    ok = bool(raw_result.get("ok"))
                message = _sanitize_capability_text(raw_result.get("message") or raw_result.get("reason"), 240)
            elif isinstance(raw_result, bool):
                ok = raw_result
            elif isinstance(raw_result, str):
                message = _sanitize_capability_text(raw_result, 240)
        except (asyncio.TimeoutError, TimeoutError):
            ok = False
            message = "操作执行超时（10 秒）"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("CEP capability panel action failed id=%s action=%s err=%s", entry.panel_id, clean_action, type(exc).__name__)
            ok = False
            message = "操作执行失败"
        self.invalidate_cache(entry.panel_id)
        refreshed = await self._collect_one(
            entry,
            force_refresh=True,
            services_lookup=services_lookup,
        )
        return {"ok": ok, "message": message, "panel": refreshed}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()
            self._status_cache.clear()


@dataclass(slots=True)
class ServiceProviderEntry:
    service_type: str
    provider_id: str
    token: str
    plugin_id: str
    plugin: Any
    display_name: str
    handler: Callable[..., Any]
    priority: int = 50
    timeout_seconds: float = 12.0
    is_active: Callable[[], Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    plugin_verifier: Callable[[str, Any], bool] | None = None
    explicit_display_name: str = ""


class ServiceProviderRegistry:
    """Thread-safe generic stateless service provider registry (companion.service-provider.v1)."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
        metadata_resolver: Callable[[str], Mapping[str, str]] | None = None,
    ):
        self._lock = threading.RLock()
        self._host_active = host_active
        self._plugin_verifier = plugin_verifier
        self._metadata_resolver = metadata_resolver
        self._entries: dict[tuple[str, str], ServiceProviderEntry] = {}
        self._closed = False

    def _resolve_metadata(self, plugin_id: str) -> dict[str, str]:
        resolver = self._metadata_resolver
        if not callable(resolver) or not plugin_id:
            return {"display_name": "", "description": ""}
        try:
            raw = resolver(plugin_id)
        except Exception:
            return {"display_name": "", "description": ""}
        if not isinstance(raw, Mapping):
            return {"display_name": "", "description": ""}
        return {
            "display_name": _sanitize_capability_text(raw.get("display_name"), 64),
            "description": _sanitize_capability_text(raw.get("description"), 80),
        }

    def get_entry(self, service_type: str, provider_id: str) -> ServiceProviderEntry | None:
        if self._closed or not service_type or not provider_id:
            return None
        with self._lock:
            return self._entries.get((service_type, provider_id))

    def _verify_plugin(self, plugin_id: str, plugin: Any, entry_verifier: Callable[[str, Any], bool] | None = None) -> bool:
        verifier = entry_verifier or self._plugin_verifier
        if verifier is None:
            return True
        if plugin is None:
            return False
        try:
            return bool(verifier(plugin_id, plugin))
        except Exception:
            return False

    def register(
        self,
        service_type: str,
        provider_id: str,
        *,
        plugin_id: str,
        plugin: Any,
        display_name: str = "",
        handler: Callable[..., Any],
        priority: int = 50,
        timeout_seconds: float = 12.0,
        is_active: Callable[[], Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> str:
        if not isinstance(service_type, str) or service_type.strip() not in ALLOWED_SERVICE_TYPES:
            raise ValueError("service_type must be in ALLOWED_SERVICE_TYPES")
        clean_type = service_type.strip()
        if not isinstance(provider_id, str) or not _PROVIDER_ID_RE.fullmatch(provider_id.strip()):
            raise ValueError("provider_id must match ^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
        clean_pid = provider_id.strip()
        clean_plugin_id = _normalize_optional_id(plugin_id, label="plugin_id", max_len=120, required=True)
        if not self._verify_plugin(clean_plugin_id, plugin, plugin_verifier):
            raise PermissionError("extension_instance_mismatch")
        if not callable(handler):
            raise ValueError("handler must be callable")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable or None")
        prio = _validate_priority(priority)
        timeout = min(SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS, max(0.5, _validate_timeout(timeout_seconds)))
        explicit_name = _sanitize_capability_text(display_name, 64)
        meta = self._resolve_metadata(clean_plugin_id)
        clean_name = explicit_name or meta["display_name"] or clean_plugin_id or clean_pid
        clean_meta = _sanitize_bounded_mapping(_strip_secret_mapping_keys(metadata) if metadata else None)
        key = (clean_type, clean_pid)

        with self._lock:
            if self._closed or not self._host_active():
                raise ValueError("service provider registry is closed")
            existing = self._entries.get(key)
            if existing is not None:
                same_owner = existing.plugin_id == clean_plugin_id and existing.plugin is plugin
                if not same_owner and self._verify_plugin(existing.plugin_id, existing.plugin, existing.plugin_verifier) and _check_is_active(existing.is_active):
                    raise PermissionError("service_provider_already_registered")
            token = f"svc:{clean_type}:{clean_pid}:{uuid4().hex}"
            self._entries[key] = ServiceProviderEntry(
                service_type=clean_type,
                provider_id=clean_pid,
                token=token,
                plugin_id=clean_plugin_id,
                plugin=plugin,
                display_name=clean_name,
                handler=handler,
                priority=prio,
                timeout_seconds=timeout,
                is_active=is_active,
                metadata=clean_meta,
                plugin_verifier=plugin_verifier,
                explicit_display_name=explicit_name,
            )
            return token

    def unregister(self, token_or_id: str) -> bool:
        if not isinstance(token_or_id, str) or not token_or_id:
            return False
        removed = False
        with self._lock:
            for key, entry in tuple(self._entries.items()):
                if entry.token == token_or_id or entry.provider_id == token_or_id:
                    del self._entries[key]
                    removed = True
        return removed

    def unregister_plugin(self, plugin_id: str) -> int:
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return 0
        target = plugin_id.strip()
        removed = 0
        with self._lock:
            for key, entry in tuple(self._entries.items()):
                if entry.plugin_id == target:
                    del self._entries[key]
                    removed += 1
        return removed

    def has_providers(self, service_type: str | None = None) -> bool:
        if self._closed or not self._entries:
            return False
        if service_type is None:
            return True
        if service_type not in ALLOWED_SERVICE_TYPES:
            return False
        with self._lock:
            return any(key[0] == service_type for key in self._entries)

    def _entry_is_live(self, entry: ServiceProviderEntry) -> bool:
        if not self._verify_plugin(entry.plugin_id, entry.plugin, entry.plugin_verifier):
            return False
        return _check_is_active(entry.is_active)

    def active_entries(self, service_type: str | None = None) -> list[ServiceProviderEntry]:
        if self._closed or not self._entries:
            return []
        if service_type is not None and service_type not in ALLOWED_SERVICE_TYPES:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            candidates = [
                entry
                for entry in self._entries.values()
                if service_type is None or entry.service_type == service_type
            ]
        ordered = sorted(candidates, key=lambda e: (-e.priority, e.provider_id))
        return [entry for entry in ordered if self._entry_is_live(entry)]

    def list_providers(self, service_type: str | None = None) -> list[dict[str, Any]]:
        if self._closed or not self._entries:
            return []
        if service_type is not None and service_type not in ALLOWED_SERVICE_TYPES:
            return []
        with self._lock:
            if self._closed or not self._entries or not self._host_active():
                return []
            candidates = [
                entry
                for entry in self._entries.values()
                if service_type is None or entry.service_type == service_type
            ]
        ordered = sorted(candidates, key=lambda e: (e.service_type, -e.priority, e.provider_id))
        result: list[dict[str, Any]] = []
        for entry in ordered:
            if not self._verify_plugin(entry.plugin_id, entry.plugin, entry.plugin_verifier):
                continue
            meta = self._resolve_metadata(entry.plugin_id)
            resolved_name = (
                entry.explicit_display_name
                or meta["display_name"]
                or entry.plugin_id
                or entry.provider_id
            )
            result.append({
                "service_type": entry.service_type,
                "provider_id": entry.provider_id,
                "plugin_id": entry.plugin_id,
                "display_name": resolved_name,
                "description": meta["description"],
                "priority": entry.priority,
                "active": _check_is_active(entry.is_active),
                "metadata": deepcopy(entry.metadata),
            })
        return result

    @staticmethod
    def _normalize_article_fetch_response(
        entry: ServiceProviderEntry,
        raw: Mapping[str, Any],
        request_url: str,
    ) -> tuple[dict[str, Any] | None, bool]:
        """Return ``(normalized_result, hard_stop)`` for ``web.fetch_article``."""
        raw_status = _clean_text(raw.get("status"), 32).lower()
        final_url = _clean_text(raw.get("final_url") or request_url, 2048)
        if not final_url.lower().startswith(("http://", "https://")):
            final_url = request_url
        title = _clean_text(raw.get("title"), 240)
        source_tier = _clean_text(raw.get("source_tier"), 48)
        reason = _clean_text(raw.get("reason"), 240)
        if raw_status in ("blocked", "challenge"):
            return (
                {
                    "ok": False,
                    "status": raw_status,
                    "title": title,
                    "content": "",
                    "final_url": final_url,
                    "source_tier": source_tier,
                    "from_cache": False,
                    "reason": reason or raw_status,
                    "provider_id": entry.provider_id,
                    "plugin_id": entry.plugin_id,
                },
                True,
            )
        if raw.get("ok") is not True:
            return None, False
        content = _sanitize_service_content(raw.get("content"), SERVICE_ARTICLE_MAX_CHARS)
        status = (
            raw_status
            if raw_status in ("full", "title_only", "unsupported", "error")
            else ("full" if content else "title_only")
        )
        return (
            {
                "ok": True,
                "status": status,
                "title": title,
                "content": content,
                "final_url": final_url,
                "source_tier": source_tier,
                "from_cache": bool(raw.get("from_cache", False)),
                "reason": reason,
                "provider_id": entry.provider_id,
                "plugin_id": entry.plugin_id,
            },
            False,
        )

    @staticmethod
    def _normalize_audio_transcribe_response(
        entry: ServiceProviderEntry,
        raw: Mapping[str, Any],
    ) -> dict[str, Any] | None:
        if raw.get("ok") is not True:
            return None
        transcript = _sanitize_service_content(raw.get("transcript"), SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS)
        rich_text = _sanitize_service_content(raw.get("rich_text"), SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS)
        if not transcript and not rich_text:
            return None
        return {
            "ok": True,
            "transcript": transcript,
            "rich_text": rich_text,
            "emotion": _clean_text(raw.get("emotion"), 64),
            "emotion_tag": _clean_text(raw.get("emotion_tag"), 48),
            "speaker": _clean_text(raw.get("speaker"), 64),
            "speed": _clean_text(raw.get("speed"), 48),
            "ambient": _clean_text(raw.get("ambient"), 120),
            "summary": _clean_text(raw.get("summary"), 1000),
            "engine": _clean_text(raw.get("engine"), 64),
            "model": _clean_text(raw.get("model"), 96),
            "fallback_used": bool(raw.get("fallback_used", False)),
            "from_cache": bool(raw.get("from_cache", False)),
            "reason": _clean_text(raw.get("reason"), 240),
            "provider_id": entry.provider_id,
            "plugin_id": entry.plugin_id,
        }

    async def invoke(
        self,
        service_type: str,
        request: Mapping[str, Any],
        *,
        enabled_checker: Callable[[str, str], bool] | None = None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any] | None:
        if self._closed or not self._entries or service_type not in ALLOWED_SERVICE_TYPES:
            return None
        if not isinstance(request, Mapping):
            return None
        entries = self.active_entries(service_type)
        if not entries:
            return None

        req_timeout_cap = SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS
        if timeout_seconds is not None:
            try:
                req_timeout_cap = min(SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS, max(0.5, _validate_timeout(timeout_seconds)))
            except ValueError:
                req_timeout_cap = SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS
        elif request.get("timeout_seconds") is not None:
            try:
                req_timeout_cap = min(
                    SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS,
                    max(0.5, _validate_timeout(request.get("timeout_seconds"))),
                )
            except ValueError:
                req_timeout_cap = SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS

        active_stack = _SERVICE_INVOKE_STACK.get()
        request_url = _clean_text(request.get("url"), 2048) if service_type == "web.fetch_article" else ""

        for entry in entries:
            call_key = (service_type, entry.provider_id)
            if call_key in active_stack:
                continue
            if enabled_checker is not None:
                try:
                    if not bool(enabled_checker(service_type, entry.provider_id)):
                        continue
                except Exception:
                    continue
            effective_timeout = min(SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS, entry.timeout_seconds, req_timeout_cap)
            req_copy = dict(request)
            req_copy["timeout_seconds"] = effective_timeout
            if service_type == "web.fetch_article" and req_copy.get("max_chars") is not None:
                try:
                    req_copy["max_chars"] = max(200, min(SERVICE_ARTICLE_MAX_CHARS, int(req_copy["max_chars"])))
                except (TypeError, ValueError):
                    req_copy["max_chars"] = 4000
            token = _SERVICE_INVOKE_STACK.set(active_stack | {call_key})
            try:
                raw = await _invoke_with_timeout(
                    entry.handler,
                    req_copy,
                    timeout_seconds=effective_timeout,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug(
                    "CEP service provider failed type=%s id=%s error=%s",
                    service_type,
                    entry.provider_id,
                    type(exc).__name__,
                )
                continue
            finally:
                _SERVICE_INVOKE_STACK.reset(token)

            if not isinstance(raw, Mapping):
                continue
            if service_type == "web.fetch_article":
                normalized, hard_stop = self._normalize_article_fetch_response(entry, raw, request_url)
                if normalized is not None:
                    return normalized
                if hard_stop:
                    return normalized
            elif service_type == "audio.transcribe":
                normalized = self._normalize_audio_transcribe_response(entry, raw)
                if normalized is not None:
                    return normalized
        return None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._entries.clear()


class CompanionExtensionBus:
    """Unified CEP v2 microkernel coordinating all extension registries."""

    protocol_version = CEP_PROTOCOL_VERSION
    legacy_protocol_version = CEP_V1_PROTOCOL_VERSION
    supported_protocol_versions = SUPPORTED_CEP_VERSIONS

    def __init__(
        self,
        host_context: Any = None,
        *,
        host_active: Callable[[], bool] = lambda: True,
        owner: Any = None,
        install: bool = True,
        grant_authority: Any = None,
    ):
        self.host_context = host_context
        self._host_active = host_active
        self.owner = owner
        self._closed = False
        self.extensions = ExtensionRegistry(host_active=self.is_live, grant_authority=grant_authority)
        self._rollback_lock = threading.RLock()
        self._rollback_extras: dict[str, tuple[str, tuple[str, ...], Callable | None]] = {}
        self.context_providers = ContextProviderRegistry(host_active=self.is_live)
        self.events = ExtensionEventBus(host_active=self.is_live)
        self.gateway_extensions = GatewayExtensionRegistry(host_active=self.is_live)
        self.ui_cards = UIExtensionCardRegistry(host_active=self.is_live)
        self.mobile_game_providers = MobileGameProviderRegistry(host_active=self.is_live)
        self.media_resolvers = MediaResolverRegistry(host_active=self.is_live)
        self.mobile_actions = MobileActionRegistry(host_active=self.is_live)
        self.external_states = ExternalStateRegistry(
            host_active=self.is_live,
            emit_event=self.emit_event_nowait,
        )
        self.activity_leases = ActivityLeaseRegistry(
            host_active=self.is_live,
            emit_event=self.emit_event_nowait,
        )
        self.afterglows = ExternalAfterglowRegistry(
            host_active=self.is_live,
            emit_event=self.emit_event_nowait,
        )
        self.proactive_abilities = ProactiveAbilityRegistry(
            host_active=self.is_live,
            authorize_fn=self.extensions.authorize,
        )
        self.proactive_signals = ProactiveSignalLedger()
        self.capability_panels = CapabilityPanelRegistry(host_active=self.is_live)
        self.service_providers = ServiceProviderRegistry(
            host_active=self.is_live,
            metadata_resolver=self._resolve_star_metadata,
        )
        # CEP v2.5 pure-domain registries (standalone-ready, zero host coupling)
        self.contributions = CepContributionRegistry(host_active=self.is_live)
        self.activity_events = ActivityEventBus(host_active=self.is_live)
        self.vision_captions = VisionCaptionCache()
        if install and host_context is not None:
            try:
                setattr(host_context, EXTENSION_BUS_ATTRIBUTE, self)
            except Exception:
                pass

    def _resolve_star_metadata(self, plugin_id: str) -> dict[str, str]:
        from .extension_access import _resolve_plugin_metadata

        target = self.owner if self.owner is not None else self.host_context
        return _resolve_plugin_metadata(target, plugin_id)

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

    def register_rollback_extras(
        self,
        provider_id: str,
        *,
        keys,
        is_active=None,
        owner_extension_id: str = "",
    ) -> str:
        """Opt in to carrying exact, provider-owned receipt keys across soft rollbacks."""
        if not isinstance(provider_id, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]*", provider_id):
            raise ValueError("expected an extension namespace")
        prefixes = tuple(provider_id + separator for separator in (".", ":", "_"))
        if not isinstance(keys, (tuple, list, set, frozenset)) or not keys or any(
            not isinstance(key, str) or not key.startswith(prefixes) or len(key) <= len(provider_id) + 1
            or key.startswith(("companion_v2_", "private_companion_", "astrbot_plugin_private_companion_"))
            for key in keys
        ):
            raise ValueError("rollback keys must be exact names in the provider namespace")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active must be callable")
        owner_id = _clean_text(owner_extension_id, 120) if owner_extension_id else provider_id
        token = f"rollback:{provider_id}:{uuid4().hex}"
        with self._rollback_lock:
            if not self.is_live():
                raise ValueError("extension host is stopped")
            self._rollback_extras[provider_id] = (token, tuple(dict.fromkeys(keys)), is_active, owner_id)
        return token

    def unregister_rollback_extras(self, token: str) -> bool:
        with self._rollback_lock:
            for provider_id, registration in self._rollback_extras.items():
                if registration[0] == token:
                    del self._rollback_extras[provider_id]
                    return True
        return False

    def inherit_rollback_extras(self, source, destination) -> None:
        with self._rollback_lock:
            registrations = tuple(self._rollback_extras.values())
        missing = object()
        for reg in registrations:
            _, keys, active = reg[:3]
            if not self.is_live() or not _check_is_active(active):
                continue
            for key in keys:
                try:
                    if destination.get_extra(key, missing) is not missing:
                        continue
                    value = source.get_extra(key, missing)
                    if value is not missing and not callable(value):
                        destination.set_extra(key, deepcopy(value))
                except Exception:
                    logger.debug("[ExtensionBus] skipped unavailable rollback receipt")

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
        stability: str = "turn_dynamic",
        cache_ttl_seconds: float = 0.0,
        owner_extension_id: str = "",
    ) -> str:
        return self.context_providers.register(
            provider_id,
            get_context=get_context,
            get_visual_brief=get_visual_brief,
            poll_proactive=poll_proactive,
            priority=priority,
            is_active=is_active,
            timeout_seconds=timeout_seconds,
            stability=stability,
            cache_ttl_seconds=cache_ttl_seconds,
            owner_extension_id=owner_extension_id,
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
        owner_extension_id: str = "",
    ) -> str:
        return self.events.subscribe(
            topic,
            callback,
            subscriber_id=subscriber_id,
            is_active=is_active,
            owner_extension_id=owner_extension_id,
        )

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

    def emit_event_sync(self, topic: str, payload: Any = None) -> int:
        return self.events.emit_sync(topic, payload)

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
        window_id: str = "",
        user_id: str = "",
        account_id: str = "",
        timeout_seconds: float = WORLD_GLOBE_TIMEOUT_SECONDS,
        cache_ttl_seconds: float = WORLD_GLOBE_CACHE_TTL_SECONDS,
        lkg_ttl_seconds: float = WORLD_GLOBE_LKG_TTL_SECONDS,
    ) -> dict[str, Any]:
        return await self.ui_cards.collect_world_globe(
            scope=scope,
            role_id=role_id,
            window_id=window_id,
            user_id=user_id,
            account_id=account_id,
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
        owner_extension_id: str = "",
    ) -> str:
        return self.mobile_game_providers.register(
            provider_id,
            provider,
            priority=priority,
            is_active=is_active,
            namespace=namespace,
            owner_extension_id=owner_extension_id,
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
        owner_extension_id: str = "",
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
            owner_extension_id=owner_extension_id,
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
        plugin_id: str = "",
        owner_extension_id: str = "",
    ) -> str:
        return self.mobile_actions.register(
            namespace,
            action,
            handler=handler,
            description=description,
            timeout_seconds=timeout_seconds,
            is_active=is_active,
            plugin_id=plugin_id,
            owner_extension_id=owner_extension_id,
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
            "cep_version": self.legacy_protocol_version,
            "cep_v2_version": self.protocol_version,
            "supported_cep_versions": list(self.supported_protocol_versions),
            "gateway_extensions": gw_list,
            "actions": actions_by_ns,
            "media_resolvers": media_list,
            "game_providers": game_list,
        }

    # CEP v2: Extension identity credentials & host-granted account scopes
    def register_extension(
        self,
        extension_id: str,
        *,
        capabilities: Any = (),
        together_tools=(),
        authorized_accounts: Any = (),
        authorized_roles: Any = (),
        authorized_windows: Any = (),
        plugin_id: str = "",
        display_name: str = "",
        plugin: Any = None,
        enabled: bool = True,
        is_active: Callable[[], Any] | None = None,
        extension_token: str = "",
        grant_authority: Any = None,
    ) -> str:
        return self.extensions.register(
            extension_id,
            capabilities=capabilities,
            together_tools=together_tools,
            authorized_accounts=authorized_accounts,
            authorized_roles=authorized_roles,
            authorized_windows=authorized_windows,
            plugin_id=plugin_id,
            display_name=display_name,
            plugin=plugin,
            enabled=enabled,
            is_active=is_active,
            extension_token=extension_token,
            grant_authority=grant_authority,
        )

    def _cleanup_extension_resources(self, extension_id: str) -> bool:
        """Purge all bus resources owned by ``extension_id`` to prevent zombie handles on reload."""
        clean_id = extension_id.strip() if isinstance(extension_id, str) else ""
        if not clean_id:
            return False
        contrib_receipt = self.contributions.unregister_extension(clean_id)
        removed_activity_subs = self.activity_events.unsubscribe_extension(clean_id)
        removed_abilities = self.proactive_abilities.unregister_extension(clean_id)
        removed_leases = self.activity_leases.clear_extension(clean_id)
        removed_panels = self.capability_panels.unregister_plugin(clean_id)
        removed_services = self.service_providers.unregister_plugin(clean_id)
        removed_events = self.events.unsubscribe_subscriber(clean_id)
        removed_states = self.external_states.clear_extension(clean_id)
        removed_ctx_providers = self.context_providers.unregister_extension(clean_id)
        removed_gateways = self.gateway_extensions.unregister_plugin(clean_id)
        removed_ui_cards = self.ui_cards.unregister_plugin(clean_id)
        removed_mobile_games = self.mobile_game_providers.unregister_plugin(clean_id)
        removed_mobile_actions = self.mobile_actions.unregister_plugin(clean_id)
        removed_media_resolvers = self.media_resolvers.unregister_plugin(clean_id)
        removed_rollbacks = 0
        with self._rollback_lock:
            for pid, reg in tuple(self._rollback_extras.items()):
                owner = reg[3] if len(reg) >= 4 else pid
                if owner == clean_id:
                    self._rollback_extras.pop(pid, None)
                    removed_rollbacks += 1
        return bool(
            contrib_receipt.get("removed_contributions")
            or contrib_receipt.get("removed_diagnostics")
            or contrib_receipt.get("cleanup_callbacks_run")
            or removed_activity_subs
            or removed_abilities
            or removed_leases
            or removed_panels
            or removed_services
            or removed_events
            or removed_states
            or removed_ctx_providers
            or removed_gateways
            or removed_ui_cards
            or removed_mobile_games
            or removed_mobile_actions
            or removed_media_resolvers
            or removed_rollbacks
        )

    def _has_extension_resources(self, extension_id: str) -> bool:
        clean_id = extension_id.strip() if isinstance(extension_id, str) else ""
        if not clean_id:
            return False
        if self.contributions.has_extension_resources(clean_id):
            return True
        if self.activity_events.subscriber_count(extension_id=clean_id) > 0:
            return True
        if self.activity_events.list_active_activities(extension_id=clean_id):
            return True
        with self.capability_panels._lock:
            if any(e.plugin_id == clean_id for e in self.capability_panels._entries.values()):
                return True
        with self.service_providers._lock:
            if any(e.plugin_id == clean_id for e in self.service_providers._entries.values()):
                return True
        with self.proactive_abilities._lock:
            if any(e.extension_id == clean_id for e in self.proactive_abilities._entries.values()):
                return True
        with self.activity_leases._lock:
            if any(e.owner_extension_id == clean_id for e in self.activity_leases._entries.values()):
                return True
        with self.external_states._lock:
            if any(e.owner_extension_id == clean_id for e in self.external_states._entries.values()):
                return True
        with self.events._lock:
            if any(
                (s.owner_extension_id or s.subscriber_id) == clean_id
                for bucket in self.events._by_topic.values()
                for s in bucket.values()
            ):
                return True
        with self.context_providers._lock:
            if any(
                (e.owner_extension_id or pid) == clean_id
                for pid, e in self.context_providers._entries.items()
            ):
                return True
        with self.gateway_extensions._lock:
            if any(
                (e.plugin_id or e.namespace) == clean_id
                for e in self.gateway_extensions._entries.values()
            ):
                return True
        with self.ui_cards._lock:
            if any(
                (e.owner_extension_id or e.plugin_id or cid) == clean_id
                for cid, e in self.ui_cards._entries.items()
            ):
                return True
        with self.mobile_game_providers._lock:
            if any(
                (e.owner_extension_id or pid) == clean_id
                for pid, e in self.mobile_game_providers._entries.items()
            ):
                return True
        with self.mobile_actions._lock:
            if any(
                (e.owner_extension_id or e.plugin_id or e.namespace) == clean_id
                for e in self.mobile_actions._entries.values()
            ):
                return True
        with self.media_resolvers._lock:
            if any(
                (e.owner_extension_id or pid) == clean_id
                for pid, e in self.media_resolvers._entries.items()
            ):
                return True
        with self._rollback_lock:
            if any(
                (reg[3] if len(reg) >= 4 else pid) == clean_id
                for pid, reg in self._rollback_extras.items()
            ):
                return True
        return False

    def _has_authenticated_extension_resources(self, extension_id: str) -> bool:
        """Return True only when caller-authenticated resources exist (contributions, panels, services).

        Matches ``_plugin_instance_owns_resources`` and ``_token_owns_resources`` 1-to-1 so
        unauthenticated CEP v1 registrations (subscribe_event, context_providers, etc.) cannot
        block legacy CEP v1+v2 ``register_extension(same_id)`` calls or DoS other extensions.
        """
        clean_id = extension_id.strip() if isinstance(extension_id, str) else ""
        if not clean_id:
            return False
        if self.contributions.has_extension_resources(clean_id):
            return True
        with self.capability_panels._lock:
            if any(e.plugin_id == clean_id for e in self.capability_panels._entries.values()):
                return True
        with self.service_providers._lock:
            if any(e.plugin_id == clean_id for e in self.service_providers._entries.values()):
                return True
        return False

    def _plugin_instance_owns_resources(self, extension_id: str, plugin: Any) -> bool:
        """Verify ownership strictly against caller-authenticated registries (contributions, panels, services)."""
        if plugin is None or not isinstance(extension_id, str) or not extension_id.strip():
            return False
        clean_id = extension_id.strip()
        if self.contributions.verify_owner_or_token(clean_id, owner_ref=plugin):
            return True
        with self.capability_panels._lock:
            if any(e.plugin_id == clean_id and e.plugin is plugin for e in self.capability_panels._entries.values()):
                return True
        with self.service_providers._lock:
            if any(e.plugin_id == clean_id and e.plugin is plugin for e in self.service_providers._entries.values()):
                return True
        return False

    def _token_owns_resources(self, extension_id: str, caller_token: str) -> bool:
        """Verify ownership strictly against caller-authenticated tokens (contributions, panels, services).

        Unauthenticated CEP v1 registrations (subscribe_event, context_providers, gateway_extensions,
        ui_cards, mobile_game_providers, mobile_actions, media_resolvers, rollback_extras) accept
        unverified owner_extension_id strings and MUST NEVER be accepted as extension ownership proof.
        """
        if not isinstance(caller_token, str) or not caller_token.strip():
            return False
        tok = caller_token.strip()
        clean_id = extension_id.strip() if isinstance(extension_id, str) else ""
        if not clean_id:
            return False
        if self.contributions.verify_owner_or_token(clean_id, token=tok):
            return True
        with self.capability_panels._lock:
            if any(
                e.plugin_id == clean_id and _safe_token_equal(e.token, tok)
                for e in self.capability_panels._entries.values()
            ):
                return True
        with self.service_providers._lock:
            if any(
                e.plugin_id == clean_id and _safe_token_equal(e.token, tok)
                for e in self.service_providers._entries.values()
            ):
                return True
        return False

    def unregister_extension(
        self,
        token_or_id: str,
        *,
        extension_token: str = "",
        grant_authority: Any = None,
        plugin: Any = None,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> bool:
        removed, resolved_ext_id = self.extensions.unregister_and_resolve(
            token_or_id,
            extension_token=extension_token,
            grant_authority=grant_authority,
            plugin=plugin,
            plugin_verifier=plugin_verifier,
        )
        if removed:
            cleaned = self._cleanup_extension_resources(resolved_ext_id) if resolved_ext_id else False
            return bool(removed or cleaned)

        raw = token_or_id.strip() if isinstance(token_or_id, str) else ""
        if not raw or raw.startswith("ext:"):
            return False
        if not self._has_extension_resources(raw):
            return False

        host_auth = self.extensions._is_host_authorized(grant_authority)
        plugin_ok = False
        if plugin is not None:
            if callable(plugin_verifier):
                try:
                    plugin_ok = bool(plugin_verifier(raw, plugin))
                except Exception:
                    plugin_ok = False
            if not plugin_ok:
                plugin_ok = self._plugin_instance_owns_resources(raw, plugin)
        token_ok = bool(extension_token) and self._token_owns_resources(raw, extension_token)
        if not (host_auth or plugin_ok or token_ok):
            if extension_token or plugin is not None or grant_authority is not None:
                raise PermissionError("extension_credential_mismatch")
            raise PermissionError("extension_credential_required")

        return self._cleanup_extension_resources(raw)

    def set_extension_enabled(
        self,
        extension_id: str,
        enabled: bool,
        *,
        extension_token: str = "",
        grant_authority: Any = None,
    ) -> bool:
        return self.extensions.set_enabled(
            extension_id,
            enabled,
            extension_token=extension_token,
            grant_authority=grant_authority,
        )

    def grant_extension_accounts(
        self,
        extension_id: str,
        authorized_accounts: Any,
        *,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        authorized_scopes: Any = None,
        capabilities: Any = None,
        replace: bool = False,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        return self.extensions.grant_accounts(
            extension_id,
            authorized_accounts,
            authorized_roles=authorized_roles,
            authorized_windows=authorized_windows,
            authorized_scopes=authorized_scopes,
            capabilities=capabilities,
            replace=replace,
            grant_authority=grant_authority,
        )

    def revoke_extension_accounts(
        self,
        extension_id: str,
        *,
        authorized_accounts: Any = None,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        return self.extensions.revoke_accounts(
            extension_id,
            authorized_accounts=authorized_accounts,
            authorized_roles=authorized_roles,
            authorized_windows=authorized_windows,
            grant_authority=grant_authority,
        )

    def bind_extension_accounts(
        self,
        extension_id: str,
        authorized_accounts: Any,
        *,
        authorized_roles: Any = None,
        authorized_windows: Any = None,
        capabilities: Any = None,
        replace: bool = False,
        grant_authority: Any = None,
    ) -> dict[str, Any]:
        return self.extensions.bind_accounts(
            extension_id,
            authorized_accounts,
            authorized_roles=authorized_roles,
            authorized_windows=authorized_windows,
            capabilities=capabilities,
            replace=replace,
            grant_authority=grant_authority,
        )

    def list_extensions(self) -> list[dict[str, Any]]:
        return self.extensions.list_extensions()

    def authorize_extension(
        self,
        extension_id: Any,
        *,
        capability: str,
        extension_token: Any = "",
        account_id: str = "",
        role_id: str = "",
        window_ids: tuple[str, ...] = (),
        require_account: bool = True,
    ) -> tuple[bool, str]:
        return self.extensions.authorize(
            extension_id,
            capability=capability,
            extension_token=extension_token,
            account_id=account_id,
            role_id=role_id,
            window_ids=window_ids,
            require_account=require_account,
        )

    # CEP v2: companion.external-state.v1
    def put_external_state(
        self,
        namespace: str,
        slot: str,
        payload: Mapping[str, Any],
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str = "private",
        ttl_seconds: float = EXTERNAL_STATE_DEFAULT_TTL_SECONDS,
        priority: int = 50,
        token: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        return self.external_states.put(
            namespace,
            slot,
            payload,
            user_id=user_id,
            role_id=role_id,
            window_id=window_id,
            scope=scope,
            ttl_seconds=ttl_seconds,
            priority=priority,
            token=token,
            owner_extension_id=owner_extension_id,
            now=now,
        )

    def clear_external_state(
        self,
        namespace: str | None = None,
        slot: str | None = None,
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str | None = None,
        token: str | None = None,
        owner_extension_id: str = "",
        authorized_accounts: frozenset[str] | None = None,
        now: float | None = None,
    ) -> int:
        return self.external_states.clear(
            namespace,
            slot,
            user_id=user_id,
            role_id=role_id,
            window_id=window_id,
            scope=scope,
            token=token,
            owner_extension_id=owner_extension_id,
            authorized_accounts=authorized_accounts,
            now=now,
        )

    def list_external_states(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str = "private",
        action: str | list[str] | tuple[str, ...] | set[str] | frozenset[str] | None = None,
        usage_hint: str | None = None,
        namespace: str | None = None,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        return self.external_states.list_states(
            user_id=user_id,
            role_id=role_id,
            window_id=window_id,
            scope=scope,
            action=action,
            usage_hint=usage_hint,
            namespace=namespace,
            now=now,
        )

    def begin_activity_lease(
        self,
        lease_id: str,
        *,
        user_id: str,
        role_id: str = "",
        source_plugin: str,
        kind: str,
        label: str,
        ttl_seconds: float = ACTIVITY_LEASE_DEFAULT_TTL_SECONDS,
        metadata: Mapping[str, Any] | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        return self.activity_leases.begin(
            lease_id,
            user_id=user_id,
            role_id=role_id,
            source_plugin=source_plugin,
            kind=kind,
            label=label,
            ttl_seconds=ttl_seconds,
            metadata=metadata,
            owner_extension_id=owner_extension_id,
            now=now,
        )

    def heartbeat_activity_lease(
        self,
        lease_id: str,
        *,
        ttl_seconds: float | None = None,
        metadata: Mapping[str, Any] | None = None,
        user_id: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        return self.activity_leases.heartbeat(
            lease_id,
            ttl_seconds=ttl_seconds,
            metadata=metadata,
            user_id=user_id,
            owner_extension_id=owner_extension_id,
            now=now,
        )

    def end_activity_lease(
        self,
        lease_id: str,
        *,
        outcome: str = "completed",
        summary: str = "",
        user_id: str | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        return self.activity_leases.end(
            lease_id,
            outcome=outcome,
            summary=summary,
            user_id=user_id,
            owner_extension_id=owner_extension_id,
            now=now,
        )

    def active_activity_leases(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        source_plugin: str = "",
        kind: str = "",
        scope: str = "private",
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        return self.activity_leases.active_leases(
            user_id=user_id,
            role_id=role_id,
            source_plugin=source_plugin,
            kind=kind,
            scope=scope,
            now=now,
        )

    def record_external_afterglow(
        self,
        event_id: str,
        *,
        user_id: str,
        role_id: str = "",
        source_plugin: str,
        kind: str,
        summary: str,
        mood_cue: str = "",
        invite_interest: float | bool | None = None,
        ttl_seconds: float = AFTERGLOW_DEFAULT_TTL_SECONDS,
        metadata: Mapping[str, Any] | None = None,
        owner_extension_id: str = "",
        now: float | None = None,
    ) -> dict[str, Any]:
        return self.afterglows.record(
            event_id,
            user_id=user_id,
            role_id=role_id,
            source_plugin=source_plugin,
            kind=kind,
            summary=summary,
            mood_cue=mood_cue,
            invite_interest=invite_interest,
            ttl_seconds=ttl_seconds,
            metadata=metadata,
            owner_extension_id=owner_extension_id,
            now=now,
        )

    def recent_external_afterglows(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        source_plugin: str = "",
        kind: str = "",
        scope: str = "private",
        limit: int = 8,
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        return self.afterglows.recent(
            user_id=user_id,
            role_id=role_id,
            source_plugin=source_plugin,
            kind=kind,
            scope=scope,
            limit=limit,
            now=now,
        )

    # CEP v2: companion.external-proactive.v1 (pull abilities)
    def register_proactive_ability(
        self,
        ability_id: str,
        *,
        plugin: Any,
        label: str,
        purpose: str,
        description: str,
        when: str,
        avoid: str = "",
        cooldown_hours: float = 6.0,
        probability: float = 0.3,
        is_available: Callable[..., Any],
        build_material: Callable[..., Any],
        is_active: Callable[[], Any] | None = None,
        timeout_seconds: float = DEFAULT_PROVIDER_TIMEOUT_SECONDS,
        extension_id: str = "",
        extension_token: str = "",
    ) -> str:
        return self.proactive_abilities.register(
            ability_id,
            plugin=plugin,
            label=label,
            purpose=purpose,
            description=description,
            when=when,
            avoid=avoid,
            cooldown_hours=cooldown_hours,
            probability=probability,
            is_available=is_available,
            build_material=build_material,
            is_active=is_active,
            timeout_seconds=timeout_seconds,
            extension_id=extension_id,
            extension_token=extension_token,
        )

    def unregister_proactive_ability(self, token_or_id: str) -> bool:
        return self.proactive_abilities.unregister(token_or_id)

    def list_proactive_abilities(self) -> list[dict[str, Any]]:
        return self.proactive_abilities.list_abilities()

    # CEP v2: companion.capability-panel.v1 & companion.service-provider.v1
    def register_capability_panel(
        self,
        panel_id: str,
        *,
        plugin_id: str,
        plugin: Any,
        slot: str,
        secondary_slots: Any = (),
        title: str,
        subtitle: str = "",
        icon: str = "puzzle",
        priority: int = 50,
        is_active: Callable[[], Any] | None = None,
        get_status: Callable[..., Any] | None = None,
        settings_schema: Any = None,
        update_settings: Callable[..., Any] | None = None,
        actions: Any = None,
        run_action: Callable[..., Any] | None = None,
        service_types: Any = (),
        config_route: str = "/#/extension/plugins",
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> str:
        return self.capability_panels.register(
            panel_id,
            plugin_id=plugin_id,
            plugin=plugin,
            slot=slot,
            secondary_slots=secondary_slots,
            title=title,
            subtitle=subtitle,
            icon=icon,
            priority=priority,
            is_active=is_active,
            get_status=get_status,
            settings_schema=settings_schema,
            update_settings=update_settings,
            actions=actions,
            run_action=run_action,
            service_types=service_types,
            config_route=config_route,
            plugin_verifier=plugin_verifier,
        )

    def unregister_capability_panel(self, token_or_id: str) -> bool:
        return self.capability_panels.unregister(token_or_id)

    def list_capability_panels(self, slot: str | None = None) -> list[dict[str, Any]]:
        return self.capability_panels.list_panels(slot)

    async def collect_capability_panels(
        self,
        slot: str | None = None,
        *,
        force_refresh: bool = False,
        services_lookup: Callable[[CapabilityPanelEntry], list[dict[str, Any]]] | None = None,
    ) -> list[dict[str, Any]]:
        return await self.capability_panels.collect_panels(
            slot,
            force_refresh=force_refresh,
            services_lookup=services_lookup,
        )

    def register_service_provider(
        self,
        service_type: str,
        provider_id: str,
        *,
        plugin_id: str,
        plugin: Any,
        display_name: str = "",
        handler: Callable[..., Any],
        priority: int = 50,
        timeout_seconds: float = 12.0,
        is_active: Callable[[], Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
        plugin_verifier: Callable[[str, Any], bool] | None = None,
    ) -> str:
        return self.service_providers.register(
            service_type,
            provider_id,
            plugin_id=plugin_id,
            plugin=plugin,
            display_name=display_name,
            handler=handler,
            priority=priority,
            timeout_seconds=timeout_seconds,
            is_active=is_active,
            metadata=metadata,
            plugin_verifier=plugin_verifier,
        )

    def unregister_service_provider(self, token_or_id: str) -> bool:
        return self.service_providers.unregister(token_or_id)

    def list_service_providers(self, service_type: str | None = None) -> list[dict[str, Any]]:
        return self.service_providers.list_providers(service_type)

    async def invoke_service_provider(
        self,
        service_type: str,
        request: Mapping[str, Any],
        *,
        enabled_checker: Callable[[str, str], bool] | None = None,
        timeout_seconds: float | None = None,
    ) -> dict[str, Any] | None:
        return await self.service_providers.invoke(
            service_type,
            request,
            enabled_checker=enabled_checker,
            timeout_seconds=timeout_seconds,
        )

    def has_external_scene_data(self) -> bool:
        return (
            self.external_states.has_states()
            or self.activity_leases.has_leases()
            or self.afterglows.has_afterglows()
        )

    def is_external_busy(self, *, user_id: str = "", role_id: str = "", window_id: str = "", now: float | None = None) -> bool:
        if self._closed:
            return False
        if self.activity_leases.is_busy(user_id=user_id, role_id=role_id, now=now):
            return True
        return self.external_states.has_hard_busy(user_id=user_id, role_id=role_id, window_id=window_id, now=now)

    def build_scene_snapshot(
        self,
        *,
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        scope: str = "private",
        action: str | list[str] | tuple[str, ...] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Collect bounded Zone C scene snapshot (O(1) empty return when idle)."""
        if self._closed or not self.has_external_scene_data():
            return {}
        states = self.list_external_states(
            user_id=user_id,
            role_id=role_id,
            window_id=window_id,
            scope=scope,
            action=action,
            now=now,
        )
        activities = (
            self.active_activity_leases(user_id=user_id, role_id=role_id, scope=scope, now=now)
            if (scope == "private" and user_id)
            else []
        )
        afterglows = (
            self.recent_external_afterglows(user_id=user_id, role_id=role_id, scope=scope, limit=4, now=now)
            if (scope == "private" and user_id)
            else []
        )
        if not states and not activities and not afterglows:
            return {}
        scene: dict[str, Any] = {}
        if states:
            scene["external_states"] = [
                {
                    "slot": f"{item['namespace']}.{item['slot']}",
                    **({"summary": item["summary"]} if item.get("summary") else {}),
                    **({"room_category": item["room_category"]} if item.get("room_category") else {}),
                    **({"busy_hint": item["busy_hint"]} if item.get("busy_hint") not in ("", "none") else {}),
                    **({"facts": item["facts"]} if item.get("facts") else {}),
                }
                for item in states[:6]
            ]
        if activities:
            scene["active_activities"] = [
                {
                    "kind": item["kind"],
                    "label": item["label"],
                    "source": item["source_plugin"],
                }
                for item in activities[:4]
            ]
        if afterglows:
            scene["recent_afterglows"] = [
                {
                    "kind": item["kind"],
                    "summary": item["summary"],
                    **({"mood_cue": item["mood_cue"]} if item.get("mood_cue") else {}),
                    "decay_weight": item["decay_weight"],
                }
                for item in afterglows[:4]
            ]
        return scene

    async def collect_visual_brief_v2(
        self,
        request_ctx: Any = None,
        *,
        scope: str = "private",
        user_id: str = "",
        window_id: str = "",
        role_id: str = "",
        action: str | list[str] | tuple[str, ...] = "",
        max_chars: int = 160,
        now: float | None = None,
    ) -> str:
        """Collect action-aware visual brief honoring ``exclude_actions`` (O(1) when idle)."""
        if self._closed:
            return ""
        has_states = self.external_states.has_states()
        has_providers = self.context_providers.has_providers()
        if not has_states and not has_providers:
            return ""
        action_tags = set(_clean_tag_tuple(action, max_items=16, max_len=48, lowercase=True))
        budget = max(32, int(max_chars))
        chunks: list[str] = []

        if has_states:
            context = request_ctx.get("context") if isinstance(request_ctx, Mapping) else None
            eff_window_id = (
                window_id
                or (request_ctx.get("window_id", "") if isinstance(request_ctx, Mapping) else "")
                or getattr(context, "key", "")
            )
            states = self.list_external_states(
                user_id=user_id,
                window_id=eff_window_id,
                role_id=role_id,
                scope=scope,
                action=list(action_tags) if action_tags else None,
                now=now,
            )
            for item in states:
                hints = item.get("usage_hints") or ()
                if hints and not any(h in hints for h in ("daily_selfie", "visual_brief", "image", "image.generate")):
                    continue
                summary = item.get("summary") or ""
                if summary:
                    chunks.append(summary[:120])

        # Legacy CEP v1 visual brief providers do not carry explicit exclude_actions;
        # suppress them on edit/cosplay intents so room scenes never pollute edits.
        if has_providers and not action_tags.intersection({"image.edit", "image.mask_edit", "cosplay"}):
            enriched_ctx = dict(request_ctx) if isinstance(request_ctx, Mapping) else {}
            if action_tags:
                enriched_ctx["actions"] = sorted(action_tags)
                enriched_ctx["action"] = sorted(action_tags)[0]
            legacy_brief = await self.context_providers.collect_visual_brief(
                enriched_ctx,
                scope=scope,
                max_chars=budget,
            )
            if legacy_brief:
                chunks.append(legacy_brief)

        return " | ".join(dict.fromkeys(c for c in chunks if c))[:budget]

    def close(self) -> None:
        self.mobile_game_providers.notify_closing()
        self._closed = True
        self.extensions.close()
        with self._rollback_lock:
            self._rollback_extras.clear()
        self.context_providers.close()
        self.events.close()
        self.gateway_extensions.close()
        self.ui_cards.close()
        self.mobile_game_providers.close()
        self.media_resolvers.close()
        self.mobile_actions.close()
        self.external_states.close()
        self.activity_leases.close()
        self.afterglows.close()
        self.proactive_abilities.close()
        self.proactive_signals.close()
        self.capability_panels.close()
        self.service_providers.close()
        self.contributions.close()
        self.activity_events.close()
        self.vision_captions.clear()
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


def bind_extension_vision_cache(controller: Any, application: Any) -> None:
    """Clear only the cache owned by the controller that loaded this session."""
    bus = extension_bus_for(controller.context)
    if bus is not None and bus.owner is controller:
        application.clear_extension_vision_cache = bus.vision_captions.clear


def shared_extension_bus(
    host_context: Any,
    *,
    host_active: Callable[[], bool] = lambda: True,
    owner: Any = None,
    claim: bool = True,
    grant_authority: Any = None,
) -> CompanionExtensionBus:
    """Return the single live CompanionExtensionBus for this host generation."""
    try:
        active = bool(host_active())
    except Exception:
        active = False
    if not active:
        return CompanionExtensionBus(
            host_context,
            host_active=host_active,
            owner=owner,
            install=False,
            grant_authority=grant_authority,
        )
    existing = getattr(host_context, EXTENSION_BUS_ATTRIBUTE, None) if host_context is not None else None
    existing_live = isinstance(existing, CompanionExtensionBus) and existing.is_live()
    if existing_live:
        if owner is None or existing.owner is owner:
            return existing
        if not claim:
            return CompanionExtensionBus(
                host_context,
                host_active=host_active,
                owner=owner,
                install=False,
                grant_authority=grant_authority,
            )
    return CompanionExtensionBus(
        host_context,
        host_active=host_active,
        owner=owner,
        install=True,
        grant_authority=grant_authority,
    )


__all__ = [
    "ACTIVITY_LEASE_DEFAULT_TTL_SECONDS",
    "ACTIVITY_LEASE_MAX_TTL_SECONDS",
    "ACTIVITY_LEASE_MIN_TTL_SECONDS",
    "AFTERGLOW_DEFAULT_TTL_SECONDS",
    "AFTERGLOW_MAX_MOOD_CUE_CHARS",
    "AFTERGLOW_MAX_SUMMARY_CHARS",
    "AFTERGLOW_MAX_TTL_SECONDS",
    "ALLOWED_BUSY_HINTS",
    "ALLOWED_CAPABILITY_ICONS",
    "ALLOWED_CAPABILITY_SETTING_TYPES",
    "ALLOWED_CAPABILITY_SLOTS",
    "ALLOWED_EXTENSION_DATA_CAPABILITIES",
    "ALLOWED_FURNITURE_MODELS",
    "ALLOWED_PROACTIVE_URGENCIES",
    "ALLOWED_SERVICE_TYPES",
    "ActivityLeaseEntry",
    "ActivityLeaseRegistry",
    "CAPABILITY_PANEL_ACTION_TIMEOUT_SECONDS",
    "CAPABILITY_PANEL_CACHE_TTL_SECONDS",
    "CAPABILITY_PANEL_PROTOCOL_VERSION",
    "CAPABILITY_PANEL_STATUS_TIMEOUT_SECONDS",
    "CAPABILITY_STATUS_SCHEMA",
    "CEP_PROTOCOL_VERSION",
    "CEP_V1_PROTOCOL_VERSION",
    "CEP_V2_PROTOCOL_VERSION",
    "CEP_V25_PROTOCOL_TAG",
    "CapabilityPanelEntry",
    "CapabilityPanelRegistry",
    "CompanionExtensionBus",
    "ContextProviderEntry",
    "ContextProviderRegistry",
    "DEFAULT_CONTEXT_MAX_CHARS",
    "DEFAULT_DEFERRED_EVENT_LIMIT",
    "DEFAULT_PROVIDER_TIMEOUT_SECONDS",
    "DEFAULT_WORLD_GLOBE_STATION_ID",
    "EXTENSION_ARTIFACT_PROTOCOL_VERSION",
    "EXTENSION_BUS_ATTRIBUTE",
    "EXTENSION_CAPABILITY_ACTIVITY_LEASE",
    "EXTENSION_CAPABILITY_AFTERGLOW_RECORD",
    "EXTENSION_CAPABILITY_ALBUM_WRITE",
    "EXTENSION_CAPABILITY_ARTIFACTS_READ",
    "EXTENSION_CAPABILITY_DECISION_INFER",
    "EXTENSION_CAPABILITY_IMAGE_GENERATE",
    "EXTENSION_CAPABILITY_MEDIA_IMAGE_GENERATE",
    "EXTENSION_CAPABILITY_MEDIA_VISION_READ",
    "EXTENSION_CAPABILITY_MEDIA_VISION_WRITE",
    "EXTENSION_CAPABILITY_SCENE_REPLY",
    "EXTENSION_CAPABILITY_SCENE_DELIVER",
    "EXTENSION_CAPABILITY_ROLE_ACTIVITIES_READ",
    "EXTENSION_CAPABILITY_TOGETHER_TOOLS",
    "EXTENSION_CAPABILITY_DEVICE_CONTEXT_READ",
    "EXTENSION_CAPABILITY_EXTERNAL_STATE_READ",
    "EXTENSION_CAPABILITY_EXTERNAL_STATE_WRITE",
    "EXTENSION_CAPABILITY_MEDIA_MOMENT",
    "EXTENSION_CAPABILITY_PROACTIVE_ABILITY",
    "EXTENSION_CAPABILITY_PROACTIVE_SIGNAL",
    "EXTENSION_CAPABILITY_ROLE_IDENTITY_READ",
    "EXTENSION_CAPABILITY_MEMORY_SYNC",
    "EXTENSION_CAPABILITY_ROLE_CONTEXT_READ",
    "EXTENSION_CAPABILITY_ROOM_SYNC",
    "EXTERNAL_PROACTIVE_PROTOCOL_VERSION",
    "EXTERNAL_STATE_DEFAULT_TTL_SECONDS",
    "EXTERNAL_STATE_MAX_SUMMARY_CHARS",
    "EXTERNAL_STATE_PROTOCOL_VERSION",
    "EventSubscription",
    "ExtensionAccountGrant",
    "ExtensionEventBus",
    "ExtensionRegistration",
    "ExtensionRegistry",
    "ExternalAfterglowEntry",
    "ExternalAfterglowRegistry",
    "ExternalStateEntry",
    "ExternalStateRegistry",
    "FORBIDDEN_EXTERNAL_PROACTIVE_URGENCIES",
    "GAME_SESSION_PROTOCOL_VERSION",
    "GROUP_PRIVATE_FIELD_NAMES",
    "GatewayExtensionEntry",
    "GatewayExtensionRegistry",
    "MobileActionEntry",
    "MobileActionRegistry",
    "MobileGameProviderEntry",
    "MobileGameProviderRegistry",
    "ProactiveAbilityEntry",
    "ProactiveAbilityRegistry",
    "ProactiveSignalLedger",
    "RESERVED_GATEWAY_PREFIXES",
    "SERVICE_ARTICLE_MAX_CHARS",
    "SERVICE_AUDIO_TRANSCRIBE_MAX_CHARS",
    "SERVICE_PROVIDER_MAX_TIMEOUT_SECONDS",
    "SERVICE_PROVIDER_PROTOCOL_VERSION",
    "STANDARD_EVENT_TOPICS",
    "SUPPORTED_CEP_VERSIONS",
    "ServiceProviderEntry",
    "ServiceProviderRegistry",
    "UIExtensionCardEntry",
    "UIExtensionCardRegistry",
    "WORLD_GLOBE_CACHE_TTL_SECONDS",
    "WORLD_GLOBE_LKG_TTL_SECONDS",
    "WORLD_GLOBE_TELEMETRY_SCHEMA",
    "WORLD_GLOBE_TIMEOUT_SECONDS",
    "desensitize_for_group",
    "extension_bus_for",
    "negotiate_cep_capabilities",
    "sanitize_world_globe_telemetry",
    "shared_extension_bus",
]
