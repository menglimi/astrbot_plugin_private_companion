"""Pure-domain CEP v2.5 contracts, declarative multi-slot registry, and diagnostics.

This module intentionally has ZERO imports from ``astrbot`` or ``astrbot_host``.
All schemas, manifests, contribution records, and diagnostic records are pure
Python stdlib data structures that serialize directly to JSON so a future
standalone Companion Engine can transport CEP v2.5 over HTTP, Unix/TCP sockets,
or MCP without rewriting protocol logic.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hmac
import inspect
import logging
import math
import re
import secrets
import threading
import time
from typing import Any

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

CEP_PROTOCOL_VERSION = "2.5"
CEP_PROTOCOL_TAG = "cep.v2.5"

MANIFEST_SCHEMA_VERSION = "cep.manifest.v2.5"
CONTRIBUTIONS_SCHEMA_VERSION = "cep.contributions.v2.5"
CONTRIBUTION_ITEM_SCHEMA_VERSION = "cep.contribution.v2.5"
CONTRIBUTION_PATCH_SCHEMA_VERSION = "cep.contribution_patch.v2.5"
DIAGNOSTICS_SCHEMA_VERSION = "cep.diagnostics.v2.5"

ALLOWED_CONTRIBUTION_SLOTS: tuple[str, ...] = (
    "laya_center",
    "smart_upgrade",
    "performance_tuning",
    "maintenance",
    "cottage_furniture",
)
MOUNTED_CONTRIBUTION_SLOTS: tuple[str, ...] = (
    "laya_center",
    "smart_upgrade",
    "performance_tuning",
    "maintenance",
)
RESERVED_CONTRIBUTION_SLOTS: tuple[str, ...] = (
    "cottage_furniture",
)
_ALLOWED_SLOT_SET = frozenset(ALLOWED_CONTRIBUTION_SLOTS)

ALLOWED_FIELD_TYPES: tuple[str, ...] = (
    "bool",
    "enum",
    "select",
    "number",
    "text",
    "tags",
)
_ALLOWED_FIELD_TYPE_SET = frozenset(ALLOWED_FIELD_TYPES)

ALLOWED_DIAGNOSTIC_STATUSES: tuple[str, ...] = (
    "ready",
    "needs_authorization",
    "error",
    "incompatible",
)
_DIAGNOSTIC_SEVERITY: dict[str, int] = {
    "ready": 0,
    "needs_authorization": 1,
    "error": 2,
    "incompatible": 3,
}

_EXTENSION_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,119}$")
_SECTION_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,79}$")
_FIELD_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
_LAYA_HEAD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_ICON_RE = re.compile(r"^[a-z0-9-]{1,40}$")

_FORBIDDEN_KEY_TOKENS = frozenset({
    "apikey",
    "secret",
    "password",
    "passwd",
    "pwd",
    "authtoken",
    "accesstoken",
    "refreshtoken",
    "sessiontoken",
    "apitoken",
    "bearertoken",
    "bottoken",
    "oauthtoken",
    "csrftoken",
    "edittoken",
    "extensiontoken",
    "secrettoken",
    "tokensecret",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "cred",
    "creds",
    "privatekey",
    "accesskey",
    "key",
    "keys",
    "bearer",
    "auth",
    "authorization",
    "cert",
    "pem",
    "path",
    "paths",
    "dir",
    "dirs",
    "proxy",
    "whitelist",
    "shell",
    "eval",
    "evaluate",
    "exec",
    "upload",
})
_FORBIDDEN_KEY_SUBSTRINGS = (
    "apikey",
    "api_key",
    "secret",
    "password",
    "passwd",
    "auth_token",
    "access_token",
    "refresh_token",
    "session_token",
    "api_token",
    "bearer_token",
    "bot_token",
    "oauth_token",
    "csrf_token",
    "edit_token",
    "extension_token",
    "secret_token",
    "token_secret",
    "private_key",
    "access_key",
    "bearer",
    "cookie",
    "credential",
    "proxy",
    "whitelist",
    "allowed_users",
    "binary_path",
    "executable_path",
    "admin_only",
    "enable_eval",
    "enable_evaluate",
    "enable_upload",
    "block_private_network",
    "shell_cmd",
)

_ALLOWED_TOKEN_METRIC_KEYS = frozenset({
    "token_budget",
    "max_token",
    "max_tokens",
    "prompt_tokens",
    "completion_tokens",
    "cache_tokens",
    "input_tokens",
    "output_tokens",
    "context_tokens",
    "token_limit",
    "token_count",
})
_ALLOWED_TOKEN_METRIC_SUFFIXES = frozenset({"budget", "limit", "count"})

_URL_CREDS_RE = re.compile(r"://[^/\s:@]{1,120}:[^/\s@]{1,120}@")
_SECRET_TOKEN_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/=-]{12,}|sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,}|abk_[A-Za-z0-9_-]{12,}|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{20,})",
    re.IGNORECASE,
)
_UNC_PATH_RE = re.compile(r"\\\\[A-Za-z0-9._-]+\\[^\s\"']+")
_WIN_PATH_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?:[^\s\"'<>|]+)")
_UNIX_PATH_RE = re.compile(r"(?<![A-Za-z0-9:/])/(?:home|Users|root|etc|var|opt|srv|private)/[^\s\"']+")

MAX_FIELDS_PER_SECTION = 40
MAX_OPTIONS_PER_FIELD = 64
MAX_LAYA_HEADS = 16
MAX_TAGS_PER_SPEC = 16
MAX_DIAGNOSTICS_PER_EXTENSION = 24
MAX_NUMBER_ABS = 1e9
DEFAULT_GET_TIMEOUT_SECONDS = 3.0
DEFAULT_PATCH_TIMEOUT_SECONDS = 5.0


class _InvalidSlotError(ValueError):
    """Internal marker for invalid contribution slot validation errors."""


def is_forbidden_setting_key(key: str) -> bool:
    """Reject keys that look like credentials, tokens, shell commands, or local paths."""
    if not isinstance(key, str) or not key.strip():
        return True
    expanded = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key.strip()).lower()
    if any(sub in expanded for sub in _FORBIDDEN_KEY_SUBSTRINGS):
        return True
    compact = re.sub(r"[^a-z0-9]+", "", expanded)
    if compact == "token" or compact in _FORBIDDEN_KEY_TOKENS:
        return True
    tokens = [tok for tok in re.split(r"[^a-z0-9]+", expanded) if tok]
    if any(tok in _FORBIDDEN_KEY_TOKENS for tok in tokens):
        return True
    if "token" in tokens or "tokens" in tokens:
        normalized = "_".join(tokens)
        if normalized in _ALLOWED_TOKEN_METRIC_KEYS:
            return False
        if tokens[-1] in _ALLOWED_TOKEN_METRIC_SUFFIXES:
            return False
        if len(tokens) >= 2 and tokens[-2] == "max" and tokens[-1] in ("token", "tokens"):
            return False
        return True
    return False


def sanitize_text(value: Any, limit: int = 240, *, preserve_newlines: bool = False) -> str:
    """Strip control bytes, embedded secrets, and host filesystem paths."""
    if not isinstance(value, str):
        return ""
    text = value.replace("\x00", " ")
    text = _URL_CREDS_RE.sub("://***@", text)
    text = _SECRET_TOKEN_RE.sub("[redacted]", text)
    text = _UNC_PATH_RE.sub("[local-path]", text)
    text = _WIN_PATH_RE.sub("[local-path]", text)
    text = _UNIX_PATH_RE.sub("[local-path]", text)
    if preserve_newlines:
        lines = [
            " ".join(
                "".join(ch if (ord(ch) >= 32 and ord(ch) != 127) else " " for ch in line).split()
            )
            for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        ]
        cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return cleaned[:limit]
    clean_chars = "".join(ch if (ord(ch) >= 32 and ord(ch) != 127) else " " for ch in text)
    return " ".join(clean_chars.split())[:limit]


def redact_mapping(raw: Any, *, depth: int = 0) -> Any:
    """Recursively remove forbidden keys and redact secret-like text values."""
    if depth > 6:
        return None
    if isinstance(raw, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in raw.items():
            key = str(k or "").strip()
            if not key or is_forbidden_setting_key(key):
                continue
            cleaned[key] = redact_mapping(v, depth=depth + 1)
        return cleaned
    if isinstance(raw, (list, tuple)):
        return [redact_mapping(item, depth=depth + 1) for item in raw]
    if isinstance(raw, str):
        return sanitize_text(raw, 2000, preserve_newlines=True)
    if isinstance(raw, bool) or raw is None:
        return raw
    if isinstance(raw, (int, float)):
        return raw if math.isfinite(raw) else None
    return sanitize_text(str(raw), 240)


def _iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _normalize_options(raw_options: Any, field_key: str) -> tuple[dict[str, str], ...]:
    if not isinstance(raw_options, (list, tuple)) or not raw_options:
        raise ValueError(f"字段 '{field_key}' 必须提供非空 options 列表")
    if len(raw_options) > MAX_OPTIONS_PER_FIELD:
        raise ValueError(f"字段 '{field_key}' 选项数量超过上限 {MAX_OPTIONS_PER_FIELD}")
    normalized: list[dict[str, str]] = []
    seen_values: set[str] = set()
    for item in raw_options:
        if isinstance(item, str):
            val = sanitize_text(item, 80)
            label = val
            desc = ""
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            val = sanitize_text(str(item[0]), 80)
            label = sanitize_text(str(item[1]), 80) or val
            desc = sanitize_text(str(item[2]), 160) if len(item) >= 3 and item[2] is not None else ""
        elif isinstance(item, Mapping):
            raw_val = item.get("value")
            if not isinstance(raw_val, str) or not raw_val.strip():
                raise ValueError(f"字段 '{field_key}' 存在无效选项 value")
            val = sanitize_text(raw_val, 80)
            raw_label = item.get("label")
            label = sanitize_text(raw_label, 80) if isinstance(raw_label, str) and raw_label.strip() else val
            raw_desc = item.get("description")
            desc = sanitize_text(raw_desc, 160) if isinstance(raw_desc, str) else ""
        else:
            raise ValueError(f"字段 '{field_key}' 选项格式不受支持")
        if not val or val in seen_values:
            raise ValueError(f"字段 '{field_key}' 存在空值或重复选项 '{val}'")
        seen_values.add(val)
        option_obj: dict[str, str] = {"value": val, "label": label}
        if desc:
            option_obj["description"] = desc
        normalized.append(option_obj)
    return tuple(normalized)


@dataclass(frozen=True)
class ContributionFieldSpec:
    """Declarative JSON-Schema descriptor for one extension settings field."""

    key: str
    type: str
    label: str
    description: str = ""
    default: Any = None
    readonly: bool = False
    restart_required: bool = False
    laya_head: str = ""
    badge: str = ""
    # Type-specific metadata
    options: tuple[dict[str, str], ...] = ()
    min: int | float | None = None
    max: int | float | None = None
    step: int | float | None = None
    integer: bool = False
    unit: str = ""
    max_length: int = 240
    placeholder: str = ""
    multiline: bool = False
    max_items: int = 24
    max_item_length: int = 48
    suggestions: tuple[str, ...] = ()

    @classmethod
    def from_raw(cls, raw: ContributionFieldSpec | Mapping[str, Any]) -> ContributionFieldSpec:
        """Validate a field specification; unknown optional keys are ignored for forward compatibility."""
        if isinstance(raw, cls):
            raw_map: Mapping[str, Any] = {
                "key": raw.key,
                "type": raw.type,
                "label": raw.label,
                "description": raw.description,
                "default": raw.default,
                "readonly": raw.readonly,
                "restart_required": raw.restart_required,
                "laya_head": raw.laya_head,
                "badge": raw.badge,
                "options": list(raw.options),
                "min": raw.min,
                "max": raw.max,
                "step": raw.step,
                "integer": raw.integer,
                "unit": raw.unit,
                "max_length": raw.max_length,
                "placeholder": raw.placeholder,
                "multiline": raw.multiline,
                "max_items": raw.max_items,
                "max_item_length": raw.max_item_length,
                "suggestions": list(raw.suggestions),
            }
        elif isinstance(raw, Mapping):
            raw_map = raw
        else:
            raise ValueError("字段定义必须为映射或 ContributionFieldSpec")

        raw_key = raw_map.get("key")
        if not isinstance(raw_key, str) or not _FIELD_KEY_RE.fullmatch(raw_key.strip()):
            raise ValueError("字段 key 格式无效（须为字母开头的 1-64 位标识符）")
        key = raw_key.strip()
        if is_forbidden_setting_key(key):
            raise ValueError(f"字段 key '{key}' 涉及敏感凭据或高危指令，禁止声明到前端配置槽位")

        raw_type = raw_map.get("type")
        if not isinstance(raw_type, str) or raw_type.strip().lower() not in _ALLOWED_FIELD_TYPE_SET:
            raise ValueError(
                f"字段 '{key}' 类型无效：仅支持 {', '.join(ALLOWED_FIELD_TYPES)}"
            )
        field_type = raw_type.strip().lower()

        raw_label = raw_map.get("label")
        label = sanitize_text(raw_label, 64) if isinstance(raw_label, str) else ""
        if not label:
            raise ValueError(f"字段 '{key}' 必须提供非空 label")

        description = sanitize_text(raw_map.get("description", ""), 240)
        readonly = bool(raw_map.get("readonly", False))
        restart_required = bool(raw_map.get("restart_required", False))
        badge = sanitize_text(raw_map.get("badge", ""), 32)

        raw_head = raw_map.get("laya_head", "")
        laya_head = ""
        if raw_head is not None and str(raw_head).strip():
            if not isinstance(raw_head, str) or not _LAYA_HEAD_RE.fullmatch(raw_head.strip()):
                raise ValueError(f"字段 '{key}' 的 laya_head 标识符格式无效")
            laya_head = raw_head.strip()

        options: tuple[dict[str, str], ...] = ()
        num_min: int | float | None = None
        num_max: int | float | None = None
        num_step: int | float | None = None
        num_integer = False
        unit = ""
        max_length = 240
        placeholder = ""
        multiline = False
        max_items = 24
        max_item_length = 48
        suggestions: tuple[str, ...] = ()

        if field_type in ("enum", "select"):
            options = _normalize_options(raw_map.get("options"), key)
        elif field_type == "number":
            num_integer = bool(raw_map.get("integer", False))
            raw_min = raw_map.get("min")
            raw_max = raw_map.get("max")
            raw_step = raw_map.get("step")
            if raw_min is not None:
                if not _is_finite_number(raw_min) or abs(float(raw_min)) > MAX_NUMBER_ABS:
                    raise ValueError(f"字段 '{key}' 的 min 超出合理有限数值范围")
                num_min = int(raw_min) if (num_integer and float(raw_min).is_integer()) else float(raw_min)
            if raw_max is not None:
                if not _is_finite_number(raw_max) or abs(float(raw_max)) > MAX_NUMBER_ABS:
                    raise ValueError(f"字段 '{key}' 的 max 超出合理有限数值范围")
                num_max = int(raw_max) if (num_integer and float(raw_max).is_integer()) else float(raw_max)
            if num_min is not None and num_max is not None and float(num_min) > float(num_max):
                raise ValueError(f"字段 '{key}' 的 min 不能大于 max")
            if raw_step is not None:
                if not _is_finite_number(raw_step) or float(raw_step) <= 0:
                    raise ValueError(f"字段 '{key}' 的 step 必须为正数")
                num_step = int(raw_step) if (num_integer and float(raw_step).is_integer()) else float(raw_step)
            unit = sanitize_text(raw_map.get("unit", ""), 24)
        elif field_type == "text":
            raw_max_len = raw_map.get("max_length", 240)
            if isinstance(raw_max_len, bool) or not isinstance(raw_max_len, int) or not (1 <= raw_max_len <= 2000):
                raise ValueError(f"字段 '{key}' 的 max_length 须为 1..2000 的整数")
            max_length = raw_max_len
            placeholder = sanitize_text(raw_map.get("placeholder", ""), 120)
            multiline = bool(raw_map.get("multiline", False))
        elif field_type == "tags":
            raw_max_items = raw_map.get("max_items", 24)
            if isinstance(raw_max_items, bool) or not isinstance(raw_max_items, int) or not (1 <= raw_max_items <= 64):
                raise ValueError(f"字段 '{key}' 的 max_items 须为 1..64 的整数")
            raw_max_item_len = raw_map.get("max_item_length", 48)
            if (
                isinstance(raw_max_item_len, bool)
                or not isinstance(raw_max_item_len, int)
                or not (1 <= raw_max_item_len <= 120)
            ):
                raise ValueError(f"字段 '{key}' 的 max_item_length 须为 1..120 的整数")
            max_items = raw_max_items
            max_item_length = raw_max_item_len
            raw_sug = raw_map.get("suggestions") or ()
            if isinstance(raw_sug, (list, tuple)):
                cleaned_sug: list[str] = []
                for item in raw_sug[:MAX_OPTIONS_PER_FIELD]:
                    if isinstance(item, str):
                        s = sanitize_text(item, max_item_length)
                        if s and s not in cleaned_sug:
                            cleaned_sug.append(s)
                suggestions = tuple(cleaned_sug)

        spec = cls(
            key=key,
            type=field_type,
            label=label,
            description=description,
            default=None,
            readonly=readonly,
            restart_required=restart_required,
            laya_head=laya_head,
            badge=badge,
            options=options,
            min=num_min,
            max=num_max,
            step=num_step,
            integer=num_integer,
            unit=unit,
            max_length=max_length,
            placeholder=placeholder,
            multiline=multiline,
            max_items=max_items,
            max_item_length=max_item_length,
            suggestions=suggestions,
        )

        raw_default = raw_map.get("default")
        if raw_default is None:
            resolved_default: Any
            if field_type == "bool":
                resolved_default = False
            elif field_type in ("enum", "select"):
                resolved_default = options[0]["value"]
            elif field_type == "number":
                if num_min is not None and num_max is not None:
                    resolved_default = num_min if float(num_min) > 0 or float(num_max) < 0 else (0 if num_integer else 0.0)
                elif num_min is not None:
                    resolved_default = num_min
                elif num_max is not None and float(num_max) < 0:
                    resolved_default = num_max
                else:
                    resolved_default = 0 if num_integer else 0.0
            elif field_type == "text":
                resolved_default = ""
            else:
                resolved_default = []
        else:
            resolved_default = spec.validate_value(raw_default)

        return cls(
            key=spec.key,
            type=spec.type,
            label=spec.label,
            description=spec.description,
            default=resolved_default,
            readonly=spec.readonly,
            restart_required=spec.restart_required,
            laya_head=spec.laya_head,
            badge=spec.badge,
            options=spec.options,
            min=spec.min,
            max=spec.max,
            step=spec.step,
            integer=spec.integer,
            unit=spec.unit,
            max_length=spec.max_length,
            placeholder=spec.placeholder,
            multiline=spec.multiline,
            max_items=spec.max_items,
            max_item_length=spec.max_item_length,
            suggestions=spec.suggestions,
        )

    def validate_value(self, raw_value: Any) -> Any:
        """Validate and sanitize a concrete value against this field specification."""
        if self.type == "bool":
            if not isinstance(raw_value, bool):
                raise ValueError(f"字段 '{self.key}' 必须为布尔值")
            return raw_value

        if self.type in ("enum", "select"):
            if not isinstance(raw_value, str):
                raise ValueError(f"字段 '{self.key}' 必须为字符串选项")
            cleaned = raw_value.strip()
            allowed = {opt["value"] for opt in self.options}
            if cleaned not in allowed:
                raise ValueError(f"字段 '{self.key}' 的值 '{cleaned}' 不在允许选项中")
            return cleaned

        if self.type == "number":
            if not _is_finite_number(raw_value):
                raise ValueError(f"字段 '{self.key}' 必须为有限数值")
            num_float = float(raw_value)
            if abs(num_float) > MAX_NUMBER_ABS:
                raise ValueError(f"字段 '{self.key}' 超出最大允许数值范围")
            if self.integer:
                if isinstance(raw_value, float) and not raw_value.is_integer():
                    raise ValueError(f"字段 '{self.key}' 必须为整数")
                value: int | float = int(num_float)
            else:
                value = int(raw_value) if isinstance(raw_value, int) else num_float
            if self.min is not None and float(value) < float(self.min):
                raise ValueError(f"字段 '{self.key}' 不能小于 {self.min}")
            if self.max is not None and float(value) > float(self.max):
                raise ValueError(f"字段 '{self.key}' 不能大于 {self.max}")
            return value

        if self.type == "text":
            if not isinstance(raw_value, str):
                raise ValueError(f"字段 '{self.key}' 必须为字符串")
            if len(raw_value) > self.max_length:
                raise ValueError(f"字段 '{self.key}' 文本长度超过上限 {self.max_length}")
            return sanitize_text(raw_value, self.max_length, preserve_newlines=self.multiline)

        if self.type == "tags":
            if not isinstance(raw_value, (list, tuple)):
                raise ValueError(f"字段 '{self.key}' 必须为标签列表")
            if len(raw_value) > self.max_items:
                raise ValueError(f"字段 '{self.key}' 标签数量超过上限 {self.max_items}")
            cleaned_tags: list[str] = []
            for item in raw_value:
                if not isinstance(item, str):
                    raise ValueError(f"字段 '{self.key}' 的标签项必须为字符串")
                tag = sanitize_text(item, self.max_item_length)
                if not tag:
                    continue
                if tag not in cleaned_tags:
                    cleaned_tags.append(tag)
            return cleaned_tags

        raise ValueError(f"字段 '{self.key}' 类型不受支持: {self.type}")

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "key": self.key,
            "type": self.type,
            "label": self.label,
            "description": self.description,
            "default": deepcopy(self.default),
            "readonly": self.readonly,
            "restart_required": self.restart_required,
            "laya_head": self.laya_head,
            "badge": self.badge,
        }
        if self.type in ("enum", "select"):
            payload["options"] = [dict(opt) for opt in self.options]
        elif self.type == "number":
            payload["min"] = self.min
            payload["max"] = self.max
            payload["step"] = self.step
            payload["integer"] = self.integer
            payload["unit"] = self.unit
        elif self.type == "text":
            payload["max_length"] = self.max_length
            payload["placeholder"] = self.placeholder
            payload["multiline"] = self.multiline
        elif self.type == "tags":
            payload["max_items"] = self.max_items
            payload["max_item_length"] = self.max_item_length
            payload["suggestions"] = list(self.suggestions)
        return payload


@dataclass(frozen=True)
class SettingsContributionSpec:
    """Declarative multi-slot settings contribution owned by one registered extension."""

    extension_id: str
    slot: str
    section_id: str
    title: str
    description: str = ""
    order: int = 100
    version: str = "1.0.0"
    laya_heads: tuple[str, ...] = ()
    fields: tuple[ContributionFieldSpec, ...] = ()
    get_values: Callable[[], Any] | None = None
    patch_values: Callable[[dict[str, Any]], Any] | None = None
    display_name: str = ""
    icon: str = ""
    tags: tuple[str, ...] = ()
    is_active: Callable[[], Any] | None = None
    on_unregister: Callable[[], Any] | None = None
    schema_version: str = CONTRIBUTION_ITEM_SCHEMA_VERSION

    @classmethod
    def from_raw(
        cls,
        raw: SettingsContributionSpec | Mapping[str, Any],
    ) -> SettingsContributionSpec:
        """Validate a contribution spec; unknown optional fields are ignored for forward compatibility."""
        if isinstance(raw, cls):
            raw_map: Mapping[str, Any] = {
                "extension_id": raw.extension_id,
                "slot": raw.slot,
                "section_id": raw.section_id,
                "title": raw.title,
                "description": raw.description,
                "order": raw.order,
                "version": raw.version,
                "laya_heads": raw.laya_heads,
                "fields": raw.fields,
                "get_values": raw.get_values,
                "patch_values": raw.patch_values,
                "display_name": raw.display_name,
                "icon": raw.icon,
                "tags": raw.tags,
                "is_active": raw.is_active,
                "on_unregister": raw.on_unregister,
                "schema_version": raw.schema_version,
            }
        elif isinstance(raw, Mapping):
            raw_map = raw
        else:
            raise ValueError("contribution 必须为 SettingsContributionSpec 或映射")

        raw_ext = raw_map.get("extension_id")
        if not isinstance(raw_ext, str) or not _EXTENSION_ID_RE.fullmatch(raw_ext.strip()):
            raise ValueError("extension_id 格式无效")
        extension_id = raw_ext.strip()

        raw_slot = raw_map.get("slot")
        if not isinstance(raw_slot, str) or raw_slot.strip() not in _ALLOWED_SLOT_SET:
            raise _InvalidSlotError(
                f"不支持的槽位 '{raw_slot}'；允许槽位：{', '.join(ALLOWED_CONTRIBUTION_SLOTS)}"
            )
        slot = raw_slot.strip()

        raw_sec = raw_map.get("section_id")
        if not isinstance(raw_sec, str) or not _SECTION_ID_RE.fullmatch(raw_sec.strip()):
            raise ValueError("section_id 格式无效")
        section_id = raw_sec.strip()

        raw_title = raw_map.get("title")
        title = sanitize_text(raw_title, 64) if isinstance(raw_title, str) else ""
        if not title:
            raise ValueError("title 不能为空")

        description = sanitize_text(raw_map.get("description", ""), 240)
        raw_order = raw_map.get("order", 100)
        if isinstance(raw_order, bool) or not isinstance(raw_order, int):
            raise ValueError("order 必须为整数")
        order = max(-1000, min(10000, raw_order))

        version = sanitize_text(str(raw_map.get("version") or "1.0.0"), 40) or "1.0.0"
        display_name = sanitize_text(raw_map.get("display_name", ""), 64) or extension_id

        raw_icon = raw_map.get("icon", "")
        icon = ""
        if isinstance(raw_icon, str) and raw_icon.strip():
            cand = raw_icon.strip().lower()
            if _ICON_RE.fullmatch(cand):
                icon = cand

        raw_heads = raw_map.get("laya_heads") or ()
        if isinstance(raw_heads, str) or not isinstance(raw_heads, (list, tuple, set, frozenset)):
            raise ValueError("laya_heads 必须为字符串元组或列表")
        cleaned_heads: list[str] = []
        for head in raw_heads:
            if not isinstance(head, str) or not _LAYA_HEAD_RE.fullmatch(head.strip()):
                raise ValueError(f"laya_heads 包含非法标识符: {head!r}")
            h = head.strip()
            if h not in cleaned_heads:
                cleaned_heads.append(h)
            if len(cleaned_heads) > MAX_LAYA_HEADS:
                raise ValueError(f"laya_heads 数量不能超过 {MAX_LAYA_HEADS}")

        raw_tags = raw_map.get("tags") or ()
        cleaned_tags: list[str] = []
        if isinstance(raw_tags, (list, tuple, set, frozenset)):
            for item in raw_tags:
                if isinstance(item, str):
                    t = sanitize_text(item, 32)
                    if t and t not in cleaned_tags:
                        cleaned_tags.append(t)
                    if len(cleaned_tags) >= MAX_TAGS_PER_SPEC:
                        break

        raw_fields = raw_map.get("fields")
        if raw_fields is None:
            raw_fields = ()
        if not isinstance(raw_fields, (list, tuple)):
            raise ValueError("fields 必须为字段定义列表或元组")
        if len(raw_fields) > MAX_FIELDS_PER_SECTION:
            raise ValueError(f"单个 section 最多声明 {MAX_FIELDS_PER_SECTION} 个字段")
        parsed_fields: list[ContributionFieldSpec] = []
        seen_keys: set[str] = set()
        for item in raw_fields:
            field_spec = ContributionFieldSpec.from_raw(item)
            if field_spec.key in seen_keys:
                raise ValueError(f"fields 中存在重复字段 key '{field_spec.key}'")
            seen_keys.add(field_spec.key)
            parsed_fields.append(field_spec)

        get_values = raw_map.get("get_values")
        if get_values is not None and not callable(get_values):
            raise ValueError("get_values 必须为可调用对象或 None")
        patch_values = raw_map.get("patch_values")
        if patch_values is not None and not callable(patch_values):
            raise ValueError("patch_values 必须为可调用对象或 None")
        is_active = raw_map.get("is_active")
        if is_active is not None and not callable(is_active):
            raise ValueError("is_active 必须为可调用对象或 None")
        on_unregister = raw_map.get("on_unregister")
        if on_unregister is not None and not callable(on_unregister):
            raise ValueError("on_unregister 必须为可调用对象或 None")

        raw_sv = raw_map.get("schema_version")
        schema_version = (
            sanitize_text(raw_sv, 48)
            if isinstance(raw_sv, str) and raw_sv.strip()
            else CONTRIBUTION_ITEM_SCHEMA_VERSION
        )

        return cls(
            extension_id=extension_id,
            slot=slot,
            section_id=section_id,
            title=title,
            description=description,
            order=order,
            version=version,
            laya_heads=tuple(cleaned_heads),
            fields=tuple(parsed_fields),
            get_values=get_values,
            patch_values=patch_values,
            display_name=display_name,
            icon=icon,
            tags=tuple(cleaned_tags),
            is_active=is_active,
            on_unregister=on_unregister,
            schema_version=schema_version,
        )

    @property
    def contribution_id(self) -> str:
        return f"{self.extension_id}:{self.slot}:{self.section_id}"

    @property
    def field_map(self) -> dict[str, ContributionFieldSpec]:
        return {item.key: item for item in self.fields}

    def sanitize_values(self, raw_values: Mapping[str, Any] | None) -> dict[str, Any]:
        """Filter values to declared fields, apply defaults, and redact forbidden keys."""
        source = redact_mapping(raw_values) if isinstance(raw_values, Mapping) else {}
        if not isinstance(source, dict):
            source = {}
        result: dict[str, Any] = {}
        for field_spec in self.fields:
            if field_spec.key in source:
                try:
                    result[field_spec.key] = field_spec.validate_value(source[field_spec.key])
                except ValueError:
                    result[field_spec.key] = deepcopy(field_spec.default)
            else:
                result[field_spec.key] = deepcopy(field_spec.default)
        return result


@dataclass(frozen=True)
class ExtensionDiagnosticRecord:
    """Honest runtime health & compatibility record for one extension (or method call)."""

    extension_id: str
    status: str
    code: str
    message_zh: str
    missing_capabilities: tuple[str, ...] = ()
    method_name: str = ""
    protocol_version: str = CEP_PROTOCOL_VERSION
    updated_at: float = field(default_factory=time.time)
    display_name: str = ""

    def __post_init__(self) -> None:
        if self.status not in _DIAGNOSTIC_SEVERITY:
            raise ValueError(
                f"invalid diagnostic status '{self.status}'; expected one of {ALLOWED_DIAGNOSTIC_STATUSES}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "extension_id": self.extension_id,
            "display_name": self.display_name or self.extension_id,
            "status": self.status,
            "code": self.code,
            "message_zh": self.message_zh,
            "missing_capabilities": list(self.missing_capabilities),
            "method_name": self.method_name,
            "protocol_version": self.protocol_version,
            "updated_at": float(self.updated_at),
            "updated_at_iso": _iso_utc(self.updated_at),
        }


def _check_callable_active(checker: Callable[[], Any] | None) -> bool:
    if checker is None:
        return True
    try:
        return bool(checker())
    except Exception:
        return False


def _invoke_sync(func: Callable[..., Any], *args: Any, timeout_seconds: float) -> Any:
    """Invoke a sync or async callback from synchronous callers with timeout safety."""
    result = func(*args)
    if inspect.isawaitable(result):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(asyncio.wait_for(result, timeout=timeout_seconds))
        if inspect.iscoroutine(result):
            result.close()
        raise RuntimeError("async_callback_requires_await")
    return result


async def _invoke_async(func: Callable[..., Any], *args: Any, timeout_seconds: float) -> Any:
    """Invoke a sync or async callback from async callers with timeout safety."""
    is_coro_fn = inspect.iscoroutinefunction(func) or inspect.iscoroutinefunction(getattr(func, "__call__", None))
    if is_coro_fn:
        return await asyncio.wait_for(func(*args), timeout=timeout_seconds)
    result = await asyncio.wait_for(asyncio.to_thread(func, *args), timeout=timeout_seconds)
    if inspect.isawaitable(result):
        return await asyncio.wait_for(result, timeout=timeout_seconds)
    return result


class CepContributionRegistry:
    """Thread-safe pure-domain registry for CEP v2.5 multi-slot contributions & diagnostics."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        extension_active_checker: Callable[[str], bool] | None = None,
        get_timeout_seconds: float = DEFAULT_GET_TIMEOUT_SECONDS,
        patch_timeout_seconds: float = DEFAULT_PATCH_TIMEOUT_SECONDS,
    ) -> None:
        self._lock = threading.RLock()
        self._host_active = host_active
        self._extension_active_checker = extension_active_checker
        self._get_timeout = max(0.2, float(get_timeout_seconds))
        self._patch_timeout = max(0.2, float(patch_timeout_seconds))
        self._closed = False
        # Keyed by (extension_id, slot, section_id)
        self._contributions: dict[tuple[str, str, str], SettingsContributionSpec] = {}
        self._contribution_tokens: dict[tuple[str, str, str], str] = {}
        self._contribution_owners: dict[tuple[str, str, str], Any] = {}
        # Keyed by (extension_id, method_name)
        self._diagnostics: dict[tuple[str, str], ExtensionDiagnosticRecord] = {}
        # Extra teardown hooks registered per extension_id
        self._cleanup_callbacks: dict[str, list[Callable[[], Any]]] = {}

    @property
    def closed(self) -> bool:
        return self._closed

    def _is_live(self) -> bool:
        if self._closed:
            return False
        try:
            return bool(self._host_active())
        except Exception:
            return False

    def _is_extension_active(self, extension_id: str, spec: SettingsContributionSpec) -> bool:
        if not self._is_live():
            return False
        if not _check_callable_active(spec.is_active):
            return False
        if self._extension_active_checker is not None:
            try:
                return bool(self._extension_active_checker(extension_id))
            except Exception:
                return False
        return True

    def register_cleanup_callback(
        self,
        extension_id: str,
        callback: Callable[[], Any],
    ) -> bool:
        """Attach an additional teardown callback executed on ``unregister_extension``."""
        if not isinstance(extension_id, str) or not extension_id.strip() or not callable(callback):
            return False
        clean_id = extension_id.strip()
        with self._lock:
            if self._closed:
                return False
            bucket = self._cleanup_callbacks.setdefault(clean_id, [])
            if callback not in bucket:
                bucket.append(callback)
            return True

    def register_contribution(
        self,
        spec: SettingsContributionSpec | Mapping[str, Any],
        *,
        on_unregister: Callable[[], Any] | None = None,
        owner_ref: Any = None,
    ) -> dict[str, Any]:
        """Validate and register a declarative slot contribution.

        Validation failures are recorded as honest diagnostic errors rather than
        crashing plugin initialization or silently disappearing.
        """
        raw_ext_id = ""
        raw_display = ""
        raw_slot = ""
        raw_section = ""
        if isinstance(spec, SettingsContributionSpec):
            raw_ext_id = str(spec.extension_id or "").strip()
            raw_display = str(spec.display_name or "").strip()
            raw_slot = str(spec.slot or "").strip()
            raw_section = str(spec.section_id or "").strip()
        elif isinstance(spec, Mapping):
            raw_ext_id = str(spec.get("extension_id") or "").strip()
            raw_display = str(spec.get("display_name") or "").strip()
            raw_slot = str(spec.get("slot") or "").strip()
            raw_section = str(spec.get("section_id") or "").strip()

        if not self._is_live():
            return {
                "ok": False,
                "error": "registry_closed",
                "reason": "registry_closed",
                "message_zh": "扩展宿主当前未运行，无法注册配置槽位",
            }

        try:
            validated = SettingsContributionSpec.from_raw(spec)
            if on_unregister is not None:
                if not callable(on_unregister):
                    raise ValueError("on_unregister 必须为可调用对象")
                validated = SettingsContributionSpec(
                    extension_id=validated.extension_id,
                    slot=validated.slot,
                    section_id=validated.section_id,
                    title=validated.title,
                    description=validated.description,
                    order=validated.order,
                    version=validated.version,
                    laya_heads=validated.laya_heads,
                    fields=validated.fields,
                    get_values=validated.get_values,
                    patch_values=validated.patch_values,
                    display_name=validated.display_name,
                    icon=validated.icon,
                    tags=validated.tags,
                    is_active=validated.is_active,
                    on_unregister=on_unregister,
                    schema_version=validated.schema_version,
                )
        except Exception as exc:
            err_msg = sanitize_text(str(exc), 220) or "配置槽位声明不符合 CEP v2.5 规范"
            code = "invalid_contribution_slot" if isinstance(exc, _InvalidSlotError) else "invalid_contribution_schema"
            diag_dict = None
            diag_ext = raw_ext_id if _EXTENSION_ID_RE.fullmatch(raw_ext_id) else "unknown_extension"
            reg_method = self._section_diag_method("register_contribution", raw_slot, raw_section)
            record = self.record_diagnostic(
                diag_ext,
                status="error",
                code=code,
                message_zh=f"配置槽位注册失败：{err_msg}",
                method_name=reg_method,
                display_name=raw_display or diag_ext,
            )
            diag_dict = record.to_dict()
            return {
                "ok": False,
                "error": code,
                "reason": err_msg,
                "message_zh": record.message_zh,
                "diagnostic": diag_dict,
            }

        key = (validated.extension_id, validated.slot, validated.section_id)
        contrib_token = f"contrib:{validated.extension_id}:{validated.slot}:{validated.section_id}:{secrets.token_hex(16)}"
        with self._lock:
            if not self._is_live():
                return {
                    "ok": False,
                    "error": "registry_closed",
                    "reason": "registry_closed",
                    "message_zh": "扩展宿主当前未运行，无法注册配置槽位",
                }
            self._contributions[key] = validated
            self._contribution_tokens[key] = contrib_token
            if owner_ref is not None:
                self._contribution_owners[key] = owner_ref
            else:
                self._contribution_owners.pop(key, None)
            # Clear a prior register_contribution error ONLY for this exact (slot, section_id),
            # never wiping a failing sibling section or unrelated needs_authorization / incompatible issues.
            reg_method = self._section_diag_method("register_contribution", validated.slot, validated.section_id)
            for candidate_key in ((validated.extension_id, reg_method), (validated.extension_id, "register_contribution")):
                prior_reg = self._diagnostics.get(candidate_key)
                if prior_reg is not None and prior_reg.status == "error":
                    self._diagnostics.pop(candidate_key, None)
            has_any_diag = any(ext == validated.extension_id for ext, _ in self._diagnostics)
            if not has_any_diag:
                self._diagnostics[(validated.extension_id, "")] = ExtensionDiagnosticRecord(
                    extension_id=validated.extension_id,
                    status="ready",
                    code="ok",
                    message_zh="扩展已注册并就绪",
                    method_name="",
                    protocol_version=CEP_PROTOCOL_VERSION,
                    updated_at=time.time(),
                    display_name=validated.display_name,
                )

        return {
            "ok": True,
            "contribution_id": validated.contribution_id,
            "contribution_token": contrib_token,
            "extension_id": validated.extension_id,
            "slot": validated.slot,
            "section_id": validated.section_id,
            "version": validated.version,
        }

    def _snapshot_entries(self, slot: str | None = None) -> list[SettingsContributionSpec]:
        if slot is not None:
            if not isinstance(slot, str) or slot.strip() not in _ALLOWED_SLOT_SET:
                raise ValueError(f"unsupported_contribution_slot:{slot}")
            slot = slot.strip()
        if self._closed or not self._contributions:
            return []
        with self._lock:
            if not self._is_live():
                return []
            items = [
                spec
                for spec in self._contributions.values()
                if (slot is None or spec.slot == slot)
                and self._is_extension_active(spec.extension_id, spec)
            ]
        items.sort(key=lambda s: (s.order, s.extension_id, s.section_id))
        return items

    def _build_contribution_item(
        self,
        spec: SettingsContributionSpec,
        *,
        values: dict[str, Any],
        values_error: bool = False,
        error_message_zh: str = "",
    ) -> dict[str, Any]:
        return {
            "contribution_id": spec.contribution_id,
            "schema_version": spec.schema_version,
            "extension_id": spec.extension_id,
            "display_name": spec.display_name or spec.extension_id,
            "slot": spec.slot,
            "section_id": spec.section_id,
            "title": spec.title,
            "description": spec.description,
            "order": spec.order,
            "version": spec.version,
            "icon": spec.icon,
            "laya_heads": list(spec.laya_heads),
            "tags": list(spec.tags),
            "readonly": spec.patch_values is None,
            "values_error": values_error,
            "error_message_zh": error_message_zh,
            "fields": [f.to_dict() for f in spec.fields],
            "values": values,
        }

    @staticmethod
    def _section_diag_method(base: str, slot: str, section_id: str) -> str:
        clean_slot = sanitize_text(str(slot or ""), 40)
        clean_sec = sanitize_text(str(section_id or ""), 64)
        if clean_slot and clean_sec:
            return f"{base}:{clean_slot}:{clean_sec}"
        return base

    def list_contributions(self, slot: str | None = None) -> list[dict[str, Any]]:
        """Return JSON-ready descriptors + live values ONLY for currently active extensions."""
        entries = self._snapshot_entries(slot=slot)
        if not entries:
            return []
        result: list[dict[str, Any]] = []
        for spec in entries:
            values_error = False
            error_msg = ""
            raw_values: Mapping[str, Any] | None = None
            get_method = self._section_diag_method("get_values", spec.slot, spec.section_id)
            if spec.get_values is not None:
                try:
                    loaded = _invoke_sync(spec.get_values, timeout_seconds=self._get_timeout)
                    if loaded is not None and not isinstance(loaded, Mapping):
                        raise TypeError("get_values 返回值必须为字典映射")
                    raw_values = loaded
                    self.clear_diagnostic(spec.extension_id, method_name=get_method)
                except Exception as exc:
                    values_error = True
                    error_msg = f"读取扩展配置失败：{sanitize_text(str(exc), 160) or type(exc).__name__}"
                    self.record_diagnostic(
                        spec.extension_id,
                        status="error",
                        code="contribution_read_failed",
                        message_zh=error_msg,
                        method_name=get_method,
                        display_name=spec.display_name,
                    )
            values = spec.sanitize_values(raw_values)
            result.append(
                self._build_contribution_item(
                    spec,
                    values=values,
                    values_error=values_error,
                    error_message_zh=error_msg,
                )
            )
        return result

    async def alist_contributions(self, slot: str | None = None) -> list[dict[str, Any]]:
        """Async variant of ``list_contributions`` safe for async HTTP servers & async callbacks."""
        entries = self._snapshot_entries(slot=slot)
        if not entries:
            return []
        result: list[dict[str, Any]] = []
        for spec in entries:
            values_error = False
            error_msg = ""
            raw_values: Mapping[str, Any] | None = None
            get_method = self._section_diag_method("get_values", spec.slot, spec.section_id)
            if spec.get_values is not None:
                try:
                    loaded = await _invoke_async(spec.get_values, timeout_seconds=self._get_timeout)
                    if loaded is not None and not isinstance(loaded, Mapping):
                        raise TypeError("get_values 返回值必须为字典映射")
                    raw_values = loaded
                    self.clear_diagnostic(spec.extension_id, method_name=get_method)
                except Exception as exc:
                    values_error = True
                    error_msg = f"读取扩展配置失败：{sanitize_text(str(exc), 160) or type(exc).__name__}"
                    self.record_diagnostic(
                        spec.extension_id,
                        status="error",
                        code="contribution_read_failed",
                        message_zh=error_msg,
                        method_name=get_method,
                        display_name=spec.display_name,
                    )
            values = spec.sanitize_values(raw_values)
            result.append(
                self._build_contribution_item(
                    spec,
                    values=values,
                    values_error=values_error,
                    error_message_zh=error_msg,
                )
            )
        return result

    def _prepare_patch(
        self,
        extension_id: str,
        slot: str,
        section_id: str,
        patch_dict: Mapping[str, Any],
    ) -> tuple[SettingsContributionSpec | None, dict[str, Any] | None, dict[str, Any] | None]:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return None, None, {
                "ok": False,
                "error": "invalid_extension_id",
                "message_zh": "extension_id 不能为空",
            }
        if not isinstance(slot, str) or slot.strip() not in _ALLOWED_SLOT_SET:
            return None, None, {
                "ok": False,
                "error": "invalid_contribution_slot",
                "message_zh": f"不支持的配置槽位 '{slot}'",
            }
        if not isinstance(section_id, str) or not section_id.strip():
            return None, None, {
                "ok": False,
                "error": "invalid_section_id",
                "message_zh": "section_id 不能为空",
            }
        if not isinstance(patch_dict, Mapping) or not patch_dict:
            return None, None, {
                "ok": False,
                "error": "invalid_patch_payload",
                "message_zh": "patch 必须为非空对象",
            }

        key = (extension_id.strip(), slot.strip(), section_id.strip())
        with self._lock:
            spec = self._contributions.get(key)
            if spec is None or not self._is_extension_active(spec.extension_id, spec):
                return None, None, {
                    "ok": False,
                    "error": "contribution_not_found",
                    "message_zh": "未找到对应的扩展配置项（扩展可能已卸载或未启用）",
                }

        if spec.patch_values is None:
            return None, None, {
                "ok": False,
                "error": "contribution_readonly",
                "message_zh": "该扩展配置项为只读，无法保存修改",
            }

        field_map = spec.field_map
        validated_patch: dict[str, Any] = {}
        for raw_k, raw_v in patch_dict.items():
            if not isinstance(raw_k, str) or raw_k not in field_map:
                return None, None, {
                    "ok": False,
                    "error": "unknown_field",
                    "message_zh": f"未知配置字段 '{raw_k}'",
                }
            field_spec = field_map[raw_k]
            if field_spec.readonly:
                return None, None, {
                    "ok": False,
                    "error": "readonly_field",
                    "message_zh": f"字段 '{field_spec.label}' 为只读项，禁止修改",
                }
            try:
                validated_patch[raw_k] = field_spec.validate_value(raw_v)
            except ValueError as exc:
                return None, None, {
                    "ok": False,
                    "error": "invalid_field_value",
                    "message_zh": sanitize_text(str(exc), 200),
                }

        return spec, validated_patch, None

    @staticmethod
    def _extract_patch_failure(callback_output: Any) -> tuple[str, str] | None:
        if callback_output is False:
            return "contribution_patch_failed", "保存扩展配置失败：扩展拒绝了本次修改"
        if isinstance(callback_output, Mapping) and callback_output.get("ok") is False:
            raw_code = callback_output.get("error") or callback_output.get("error_code") or "contribution_patch_failed"
            code = sanitize_text(str(raw_code), 80) or "contribution_patch_failed"
            raw_msg = (
                callback_output.get("message_zh")
                or callback_output.get("message")
                or callback_output.get("reason")
                or callback_output.get("error")
                or ""
            )
            msg = sanitize_text(str(raw_msg), 180) or f"保存扩展配置失败：{code}"
            return code, msg
        return None

    @staticmethod
    def _parse_patch_callback_output(
        spec: SettingsContributionSpec,
        callback_output: Any,
    ) -> tuple[dict[str, Any], str, bool]:
        """Parse callback output into ``(explicit_field_values, message, needs_fallback)``."""
        field_map = spec.field_map
        message = ""
        explicit_values: dict[str, Any] = {}
        if isinstance(callback_output, Mapping):
            is_envelope = (
                "values" in callback_output
                or "ok" in callback_output
                or ("message" in callback_output and "message" not in field_map)
                or ("message_zh" in callback_output and "message_zh" not in field_map)
            )
            if is_envelope:
                raw_msg = callback_output.get("message") or callback_output.get("message_zh") or ""
                if isinstance(raw_msg, str):
                    message = sanitize_text(raw_msg, 160)
            if "values" in callback_output and isinstance(callback_output.get("values"), Mapping):
                for k, v in callback_output["values"].items():
                    if k in field_map:
                        explicit_values[k] = v
            else:
                for k, v in callback_output.items():
                    if k in field_map:
                        explicit_values[k] = v
        needs_fallback = len(explicit_values) < len(field_map)
        return explicit_values, message, needs_fallback

    @staticmethod
    def _extract_patch_result(
        spec: SettingsContributionSpec,
        callback_output: Any,
        validated_patch: dict[str, Any],
        fallback_values: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], str]:
        explicit_values, message, needs_fallback = CepContributionRegistry._parse_patch_callback_output(
            spec,
            callback_output,
        )
        if not needs_fallback or isinstance(fallback_values, Mapping):
            merged: dict[str, Any] = dict(validated_patch)
            if isinstance(fallback_values, Mapping):
                for k, v in fallback_values.items():
                    if k in spec.field_map:
                        merged[k] = v
            merged.update(explicit_values)
            return spec.sanitize_values(merged), message
        # When patch_values returns partial keys and get_values is absent or failed transiently,
        # return ONLY the sanitized patched/explicit keys so untouched sibling fields are never wiped to defaults.
        partial_merged: dict[str, Any] = dict(validated_patch)
        partial_merged.update(explicit_values)
        full_sanitized = spec.sanitize_values(partial_merged)
        return {k: full_sanitized[k] for k in partial_merged if k in full_sanitized}, message

    def patch_contribution_values(
        self,
        extension_id: str,
        slot: str,
        section_id: str,
        patch_dict: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Validate field types/bounds, invoke ``patch_values``, and return sanitized values."""
        spec, validated_patch, err = self._prepare_patch(extension_id, slot, section_id, patch_dict)
        if err is not None or spec is None or validated_patch is None:
            return err or {"ok": False, "error": "invalid_patch_payload", "message_zh": "无效的配置更新请求"}

        assert spec.patch_values is not None
        patch_method = self._section_diag_method("patch_values", spec.slot, spec.section_id)
        get_method = self._section_diag_method("get_values", spec.slot, spec.section_id)
        try:
            callback_output = _invoke_sync(
                spec.patch_values,
                dict(validated_patch),
                timeout_seconds=self._patch_timeout,
            )
        except Exception as exc:
            err_msg = f"保存扩展配置失败：{sanitize_text(str(exc), 180) or type(exc).__name__}"
            self.record_diagnostic(
                spec.extension_id,
                status="error",
                code="contribution_patch_failed",
                message_zh=err_msg,
                method_name=patch_method,
                display_name=spec.display_name,
            )
            return {
                "ok": False,
                "error": "contribution_patch_failed",
                "reason": err_msg,
                "message_zh": err_msg,
            }

        failure = self._extract_patch_failure(callback_output)
        if failure is not None:
            err_code, err_msg = failure
            self.record_diagnostic(
                spec.extension_id,
                status="error",
                code=err_code,
                message_zh=err_msg,
                method_name=patch_method,
                display_name=spec.display_name,
            )
            return {
                "ok": False,
                "error": err_code,
                "reason": err_msg,
                "message_zh": err_msg,
                "message": err_msg,
            }

        _, _, needs_fallback = self._parse_patch_callback_output(spec, callback_output)
        fallback_values: Mapping[str, Any] | None = None
        if needs_fallback and spec.get_values is not None:
            try:
                loaded = _invoke_sync(spec.get_values, timeout_seconds=self._get_timeout)
                if isinstance(loaded, Mapping):
                    fallback_values = loaded
            except Exception as exc:
                read_err = f"保存成功但回读扩展配置失败：{sanitize_text(str(exc), 160) or type(exc).__name__}"
                self.record_diagnostic(
                    spec.extension_id,
                    status="error",
                    code="contribution_read_failed",
                    message_zh=read_err,
                    method_name=get_method,
                    display_name=spec.display_name,
                )
        values, message = self._extract_patch_result(spec, callback_output, validated_patch, fallback_values)
        self.clear_diagnostic(spec.extension_id, method_name=patch_method)

        return {
            "ok": True,
            "schema_version": CONTRIBUTION_PATCH_SCHEMA_VERSION,
            "extension_id": spec.extension_id,
            "slot": spec.slot,
            "section_id": spec.section_id,
            "values": values,
            "message": message,
        }

    async def apatch_contribution_values(
        self,
        extension_id: str,
        slot: str,
        section_id: str,
        patch_dict: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Async variant of ``patch_contribution_values`` supporting async extension callbacks."""
        spec, validated_patch, err = self._prepare_patch(extension_id, slot, section_id, patch_dict)
        if err is not None or spec is None or validated_patch is None:
            return err or {"ok": False, "error": "invalid_patch_payload", "message_zh": "无效的配置更新请求"}

        assert spec.patch_values is not None
        patch_method = self._section_diag_method("patch_values", spec.slot, spec.section_id)
        get_method = self._section_diag_method("get_values", spec.slot, spec.section_id)
        try:
            callback_output = await _invoke_async(
                spec.patch_values,
                dict(validated_patch),
                timeout_seconds=self._patch_timeout,
            )
        except Exception as exc:
            err_msg = f"保存扩展配置失败：{sanitize_text(str(exc), 180) or type(exc).__name__}"
            self.record_diagnostic(
                spec.extension_id,
                status="error",
                code="contribution_patch_failed",
                message_zh=err_msg,
                method_name=patch_method,
                display_name=spec.display_name,
            )
            return {
                "ok": False,
                "error": "contribution_patch_failed",
                "reason": err_msg,
                "message_zh": err_msg,
            }

        failure = self._extract_patch_failure(callback_output)
        if failure is not None:
            err_code, err_msg = failure
            self.record_diagnostic(
                spec.extension_id,
                status="error",
                code=err_code,
                message_zh=err_msg,
                method_name=patch_method,
                display_name=spec.display_name,
            )
            return {
                "ok": False,
                "error": err_code,
                "reason": err_msg,
                "message_zh": err_msg,
                "message": err_msg,
            }

        _, _, needs_fallback = self._parse_patch_callback_output(spec, callback_output)
        fallback_values: Mapping[str, Any] | None = None
        if needs_fallback and spec.get_values is not None:
            try:
                loaded = await _invoke_async(spec.get_values, timeout_seconds=self._get_timeout)
                if isinstance(loaded, Mapping):
                    fallback_values = loaded
            except Exception as exc:
                read_err = f"保存成功但回读扩展配置失败：{sanitize_text(str(exc), 160) or type(exc).__name__}"
                self.record_diagnostic(
                    spec.extension_id,
                    status="error",
                    code="contribution_read_failed",
                    message_zh=read_err,
                    method_name=get_method,
                    display_name=spec.display_name,
                )
        values, message = self._extract_patch_result(spec, callback_output, validated_patch, fallback_values)
        self.clear_diagnostic(spec.extension_id, method_name=patch_method)

        return {
            "ok": True,
            "schema_version": CONTRIBUTION_PATCH_SCHEMA_VERSION,
            "extension_id": spec.extension_id,
            "slot": spec.slot,
            "section_id": spec.section_id,
            "values": values,
            "message": message,
        }

    def has_extension_resources(self, extension_id: str) -> bool:
        if not isinstance(extension_id, str) or not extension_id.strip():
            return False
        clean_id = extension_id.strip()
        with self._lock:
            return (
                any(k[0] == clean_id for k in self._contributions)
                or any(k[0] == clean_id for k in self._diagnostics)
                or bool(self._cleanup_callbacks.get(clean_id))
            )

    def resolve_contribution_keys(
        self,
        contribution_id_or_ext: str,
        *,
        slot: str = "",
        section_id: str = "",
    ) -> list[tuple[str, str, str]]:
        if not isinstance(contribution_id_or_ext, str) or not contribution_id_or_ext.strip():
            return []
        raw = contribution_id_or_ext.strip()
        clean_slot = slot.strip() if isinstance(slot, str) else ""
        clean_sec = section_id.strip() if isinstance(section_id, str) else ""
        with self._lock:
            # 1. Exact match against secret contribution_token
            for key, tok in self._contribution_tokens.items():
                if _safe_token_equal(tok, raw):
                    if clean_slot and key[1] != clean_slot:
                        return []
                    if clean_sec and key[2] != clean_sec:
                        return []
                    return [key]
            # 2. Exact match against public contribution_id ("ext:slot:section")
            for key, spec in self._contributions.items():
                if spec.contribution_id == raw:
                    if clean_slot and key[1] != clean_slot:
                        return []
                    if clean_sec and key[2] != clean_sec:
                        return []
                    return [key]
            # 3. Match by extension_id (+ optional slot / section_id filters)
            matched = [
                key
                for key in self._contributions
                if key[0] == raw
                and (not clean_slot or key[1] == clean_slot)
                and (not clean_sec or key[2] == clean_sec)
            ]
            return matched

    def verify_owner_or_token(
        self,
        keys_or_ext: str | Iterable[tuple[str, str, str]],
        *,
        token: str = "",
        owner_ref: Any = None,
    ) -> bool:
        clean_tok = token.strip() if isinstance(token, str) else ""
        with self._lock:
            if isinstance(keys_or_ext, str):
                clean_ext = keys_or_ext.strip()
                keys = [k for k in self._contributions if k[0] == clean_ext]
            else:
                keys = list(keys_or_ext)
            if not keys:
                return False
            if clean_tok:
                for key in keys:
                    stored_tok = self._contribution_tokens.get(key)
                    if stored_tok and _safe_token_equal(stored_tok, clean_tok):
                        return True
            if owner_ref is not None:
                for key in keys:
                    if self._contribution_owners.get(key) is owner_ref:
                        return True
        return False

    def unregister_contribution(
        self,
        contribution_id_or_ext: str,
        *,
        slot: str = "",
        section_id: str = "",
        keep_ready_check: Callable[[str], bool] | None = None,
    ) -> dict[str, Any]:
        """Remove one or more contributions matching token, contribution_id, or (extension_id, slot, section_id)."""
        keys = self.resolve_contribution_keys(
            contribution_id_or_ext,
            slot=slot,
            section_id=section_id,
        )
        if not keys:
            return {
                "ok": True,
                "removed_contributions": 0,
                "cleanup_callbacks_run": 0,
                "extension_ids": [],
            }
        callbacks: list[tuple[str, Callable[[], Any]]] = []
        removed = 0
        touched_exts: set[str] = set()
        with self._lock:
            for key in keys:
                spec = self._contributions.pop(key, None)
                self._contribution_tokens.pop(key, None)
                self._contribution_owners.pop(key, None)
                if spec is not None:
                    removed += 1
                    touched_exts.add(key[0])
                    for base in ("register_contribution", "get_values", "patch_values"):
                        self._diagnostics.pop((key[0], self._section_diag_method(base, key[1], key[2])), None)
                    if spec.on_unregister is not None:
                        callbacks.append((key[0], spec.on_unregister))
            for ext_id in touched_exts:
                if not any(k[0] == ext_id for k in self._contributions):
                    preserve_ready = False
                    if callable(keep_ready_check):
                        try:
                            preserve_ready = bool(keep_ready_check(ext_id))
                        except Exception:
                            preserve_ready = False
                    for diag_key in tuple(self._diagnostics.keys()):
                        if diag_key[0] != ext_id:
                            continue
                        method = diag_key[1]
                        if method == "":
                            rec = self._diagnostics.get(diag_key)
                            if not preserve_ready and rec is not None and rec.status == "ready":
                                self._diagnostics.pop(diag_key, None)
                        elif method in ("register_contribution", "get_values", "patch_values") or method.startswith(
                            ("register_contribution:", "get_values:", "patch_values:")
                        ):
                            self._diagnostics.pop(diag_key, None)

        ran = 0
        for ext_id, cb in callbacks:
            try:
                cb()
                ran += 1
            except Exception as exc:
                logger.warning(
                    "[CEP v2.5] contribution cleanup callback failed extension_id=%s error=%s",
                    ext_id,
                    type(exc).__name__,
                )
        return {
            "ok": True,
            "removed_contributions": removed,
            "cleanup_callbacks_run": ran,
            "extension_ids": sorted(touched_exts),
        }

    def unregister_extension(self, extension_id: str, *, owner_ref: Any = None) -> dict[str, Any]:
        """Atomically purge contributions & diagnostics for ``extension_id`` (optionally scoped to ``owner_ref``)."""
        if not isinstance(extension_id, str) or not extension_id.strip():
            return {
                "ok": False,
                "extension_id": "",
                "removed_contributions": 0,
                "removed_diagnostics": 0,
                "cleanup_callbacks_run": 0,
            }
        clean_id = extension_id.strip()
        callbacks: list[Callable[[], Any]] = []
        removed_contributions = 0
        removed_diagnostics = 0

        with self._lock:
            for key in tuple(self._contributions.keys()):
                if key[0] != clean_id:
                    continue
                if owner_ref is not None and self._contribution_owners.get(key) is not owner_ref:
                    continue
                spec = self._contributions.pop(key)
                self._contribution_tokens.pop(key, None)
                self._contribution_owners.pop(key, None)
                removed_contributions += 1
                if owner_ref is not None:
                    for base in ("register_contribution", "get_values", "patch_values"):
                        if self._diagnostics.pop((key[0], self._section_diag_method(base, key[1], key[2])), None) is not None:
                            removed_diagnostics += 1
                if spec.on_unregister is not None:
                    callbacks.append(spec.on_unregister)
            if owner_ref is None:
                for diag_key in tuple(self._diagnostics.keys()):
                    if diag_key[0] == clean_id:
                        self._diagnostics.pop(diag_key, None)
                        removed_diagnostics += 1
                extra_cbs = self._cleanup_callbacks.pop(clean_id, [])
                callbacks.extend(extra_cbs)

        ran = 0
        for cb in callbacks:
            try:
                cb()
                ran += 1
            except Exception as exc:
                logger.warning(
                    "[CEP v2.5] cleanup callback failed extension_id=%s error=%s",
                    clean_id,
                    type(exc).__name__,
                )

        return {
            "ok": True,
            "extension_id": clean_id,
            "removed_contributions": removed_contributions,
            "removed_diagnostics": removed_diagnostics,
            "cleanup_callbacks_run": ran,
        }

    def record_diagnostic(
        self,
        extension_id: str,
        *,
        status: str,
        code: str,
        message_zh: str,
        missing_capabilities: Iterable[str] = (),
        method_name: str = "",
        protocol_version: str = CEP_PROTOCOL_VERSION,
        display_name: str = "",
        updated_at: float | None = None,
    ) -> ExtensionDiagnosticRecord:
        """Record an honest diagnostic state for an extension or specific method."""
        clean_ext = sanitize_text(str(extension_id or ""), 120) or "unknown_extension"
        clean_status = str(status or "").strip().lower()
        if clean_status not in _DIAGNOSTIC_SEVERITY:
            raise ValueError(
                f"invalid diagnostic status '{status}'; allowed: {', '.join(ALLOWED_DIAGNOSTIC_STATUSES)}"
            )
        clean_code = sanitize_text(str(code or "unknown"), 80) or "unknown"
        clean_msg = sanitize_text(str(message_zh or ""), 300) or clean_code
        clean_method = sanitize_text(str(method_name or ""), 80)
        clean_proto = sanitize_text(str(protocol_version or CEP_PROTOCOL_VERSION), 32) or CEP_PROTOCOL_VERSION
        clean_display = sanitize_text(str(display_name or ""), 64) or clean_ext
        caps_list: list[str] = []
        if isinstance(missing_capabilities, str):
            raw_caps: Iterable[Any] = (missing_capabilities,)
        else:
            raw_caps = missing_capabilities or ()
        for cap in raw_caps:
            if isinstance(cap, str):
                c = sanitize_text(cap, 80)
                if c and c not in caps_list:
                    caps_list.append(c)

        record = ExtensionDiagnosticRecord(
            extension_id=clean_ext,
            status=clean_status,
            code=clean_code,
            message_zh=clean_msg,
            missing_capabilities=tuple(caps_list),
            method_name=clean_method,
            protocol_version=clean_proto,
            updated_at=float(updated_at if updated_at is not None else time.time()),
            display_name=clean_display,
        )

        with self._lock:
            if not self._closed:
                # Enforce bounded entries per extension.
                ext_keys = [k for k in self._diagnostics if k[0] == clean_ext]
                diag_key = (clean_ext, clean_method)
                if diag_key not in self._diagnostics and len(ext_keys) >= MAX_DIAGNOSTICS_PER_EXTENSION:
                    oldest_key = min(ext_keys, key=lambda k: self._diagnostics[k].updated_at)
                    self._diagnostics.pop(oldest_key, None)
                self._diagnostics[diag_key] = record
        return record

    def clear_diagnostic(self, extension_id: str, *, method_name: str | None = None) -> int:
        """Clear diagnostics for one extension (or one specific method)."""
        if not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        clean_id = extension_id.strip()
        removed = 0
        with self._lock:
            for key in tuple(self._diagnostics.keys()):
                if key[0] != clean_id:
                    continue
                if method_name is not None and key[1] != method_name.strip():
                    continue
                self._diagnostics.pop(key, None)
                removed += 1
        return removed

    def list_diagnostics(self, extension_id: str | None = None) -> list[dict[str, Any]]:
        """List raw diagnostic records ordered by severity (worst first) then recency."""
        if self._closed or not self._diagnostics:
            return []
        target_ext = extension_id.strip() if isinstance(extension_id, str) and extension_id.strip() else None
        with self._lock:
            records = [
                rec
                for rec in self._diagnostics.values()
                if target_ext is None or rec.extension_id == target_ext
            ]
        records.sort(
            key=lambda r: (-_DIAGNOSTIC_SEVERITY.get(r.status, 0), -r.updated_at, r.extension_id, r.method_name)
        )
        return [rec.to_dict() for rec in records]

    def summarize_diagnostics(self, extension_id: str | None = None) -> dict[str, Any]:
        """Aggregate diagnostics per extension without ever masking errors as green."""
        raw = self.list_diagnostics(extension_id=extension_id)
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in raw:
            grouped.setdefault(item["extension_id"], []).append(item)

        extensions: list[dict[str, Any]] = []
        counts = {"total": 0, "ready": 0, "needs_authorization": 0, "error": 0, "incompatible": 0}
        for ext_id, items in grouped.items():
            # items are already sorted worst-severity first, newest first.
            primary = items[0]
            missing: list[str] = []
            for item in items:
                for cap in item.get("missing_capabilities") or ():
                    if cap not in missing:
                        missing.append(cap)
            non_ready = [item for item in items if item["status"] != "ready"]
            status = primary["status"]
            counts["total"] += 1
            counts[status] = counts.get(status, 0) + 1
            extensions.append({
                "extension_id": ext_id,
                "display_name": primary["display_name"],
                "status": status,
                "code": primary["code"],
                "message_zh": primary["message_zh"],
                "missing_capabilities": missing,
                "method_name": primary["method_name"],
                "protocol_version": primary["protocol_version"],
                "updated_at": primary["updated_at"],
                "updated_at_iso": primary["updated_at_iso"],
                "issues": non_ready,
            })

        extensions.sort(
            key=lambda e: (-_DIAGNOSTIC_SEVERITY.get(e["status"], 0), -e["updated_at"], e["extension_id"])
        )
        return {
            "ok": True,
            "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
            "protocol_version": CEP_PROTOCOL_VERSION,
            "diagnostics": raw,
            "extensions": extensions,
            "summary": counts,
        }

    def active_slots(self) -> list[str]:
        """Return ordered slots that currently have at least one active contribution."""
        if self._closed or not self._contributions:
            return []
        with self._lock:
            present = {
                spec.slot
                for spec in self._contributions.values()
                if self._is_extension_active(spec.extension_id, spec)
            }
        return [slot for slot in ALLOWED_CONTRIBUTION_SLOTS if slot in present]

    def active_extension_ids(self) -> list[str]:
        """Return sorted extension IDs with at least one active contribution."""
        if self._closed or not self._contributions:
            return []
        with self._lock:
            return sorted({
                spec.extension_id
                for spec in self._contributions.values()
                if self._is_extension_active(spec.extension_id, spec)
            })

    def build_capabilities_manifest(
        self,
        registered_capabilities: Iterable[str],
        method_signatures: Mapping[str, Any],
        *,
        supported_versions: Iterable[str] = ("cep.v1", "cep.v2", CEP_PROTOCOL_TAG),
        mounted_slots: Iterable[str] = MOUNTED_CONTRIBUTION_SLOTS,
        reserved_slots: Iterable[str] = RESERVED_CONTRIBUTION_SLOTS,
        extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build a pure-JSON CEP v2.5 capabilities manifest for safe extension negotiation."""
        clean_caps = sorted({
            sanitize_text(c, 80)
            for c in (registered_capabilities or ())
            if isinstance(c, str) and c.strip()
        })
        clean_versions: list[str] = []
        for ver in supported_versions or ():
            if isinstance(ver, str) and ver.strip():
                v = ver.strip()
                if v not in clean_versions:
                    clean_versions.append(v)
        if CEP_PROTOCOL_TAG not in clean_versions:
            clean_versions.append(CEP_PROTOCOL_TAG)

        clean_mounted = [
            s for s in (str(slot).strip() for slot in (mounted_slots or ()))
            if s in _ALLOWED_SLOT_SET
        ]
        clean_reserved = [
            s for s in (str(slot).strip() for slot in (reserved_slots or ()))
            if s in _ALLOWED_SLOT_SET and s not in clean_mounted
        ]

        clean_sigs: dict[str, Any] = {}
        if isinstance(method_signatures, Mapping):
            for name, meta in sorted(method_signatures.items()):
                clean_name = sanitize_text(str(name), 80)
                if not clean_name:
                    continue
                if isinstance(meta, Mapping):
                    clean_sigs[clean_name] = redact_mapping(meta)
                elif isinstance(meta, str):
                    clean_sigs[clean_name] = {"version": sanitize_text(meta, 32)}
                else:
                    clean_sigs[clean_name] = {"version": CEP_PROTOCOL_VERSION}

        active_slots = self.active_slots()
        active_exts = self.active_extension_ids()
        with self._lock:
            active_count = sum(
                1
                for spec in self._contributions.values()
                if self._is_extension_active(spec.extension_id, spec)
            )

        manifest: dict[str, Any] = {
            "ok": True,
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "protocol_version": CEP_PROTOCOL_VERSION,
            "cep_protocol_version": CEP_PROTOCOL_VERSION,
            "supported_versions": clean_versions,
            "capabilities": clean_caps,
            "contribution_slots": list(ALLOWED_CONTRIBUTION_SLOTS),
            "mounted_slots": clean_mounted,
            "reserved_slots": clean_reserved,
            "active_slots": active_slots,
            "active_contribution_count": active_count,
            "active_extensions": active_exts,
            "method_signatures": clean_sigs,
            "events": {
                "activity_interaction": {
                    "topic": "activity.interaction",
                    "schema_version": "cep.activity.v2.5",
                    "phases": ["start", "update", "end"],
                    "domains": ["game", "video", "map", "music", "custom"],
                }
            },
        }
        if isinstance(extra, Mapping):
            for key, value in extra.items():
                k = str(key or "").strip()
                if k and k not in manifest and not is_forbidden_setting_key(k):
                    manifest[k] = redact_mapping(value)
        return manifest

    def close(self) -> None:
        """Close the registry and purge all in-memory state cleanly."""
        with self._lock:
            self._closed = True
            self._contributions.clear()
            self._contribution_tokens.clear()
            self._contribution_owners.clear()
            self._diagnostics.clear()
            self._cleanup_callbacks.clear()
