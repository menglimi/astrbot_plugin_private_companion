"""Unified async management-plane endpoint guard for AstrBot Dashboard Web APIs.

Implements a strict five-stage security pipeline so new and progressively
migrated Dashboard endpoints share one auditable, fail-closed foundation:

1. **Async auth first**: enforce host termination check, Dashboard username
   validation (default-deny ``api_key:`` pseudo-credentials), and off-loop
   RBAC verification *before* reading the request body or touching storage.
2. **Single-role route scope lock**: when bound to a target/role route (e.g.
   ``TargetControllerView`` or explicit ``route_target_id``/``route_role_id``),
   reject cross-target or cross-role query/body hijacking with HTTP 403.
3. **Bounded JSON body parsing**: enforce ``Content-Length`` fast-reject and
   incremental streaming size cap (HTTP 413), duplicate-key rejection, finite
   number enforcement, and bounded nesting depth.
4. **Optional mandatory optimistic locking**: validate and verify ``edit_token``
   (or custom token field) with constant-time comparison (HTTP 409 on missing
   or stale tokens).
5. **Standardized Chinese error responses & zero leak**: map all errors to
   uniform JSON envelopes with safe Chinese reasons, security headers, and zero
   raw tracebacks or secret leakage.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields as dataclass_fields, is_dataclass
from datetime import datetime
from enum import Enum
import functools
import hmac
import inspect
import json
import logging
import re
import sqlite3
from types import MappingProxyType
from typing import Any

from astrbot.api.web import json_response, request as default_web_request

from companion_v2.capabilities.privacy import is_core
from companion_v2.capabilities.privacy_enforcer import redact_secrets
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.storage.runtime import StorageOpenError

from .management_identity import (
    current_request_username,
    require_controller_management_operator,
)
from .settings import HostControlError


logger = logging.getLogger(__name__)

DEFAULT_MAX_BODY_BYTES = 32 * 1024
DEFAULT_MAX_JSON_DEPTH = 16
MAX_SCOPE_ID_LENGTH = 256
_HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z")

SECURITY_RESPONSE_HEADERS: Mapping[str, str] = MappingProxyType(
    {
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    }
)

# Canonical machine code -> (HTTP status code, standardized safe Chinese reason).
ERROR_CATALOG: Mapping[str, tuple[int, str]] = MappingProxyType(
    {
        "dashboard_identity_required": (401, "请先使用管理员账号登录 AstrBot 控制台。"),
        "dashboard_api_key_forbidden": (403, "管理接口禁止使用 API Key 凭证访问，请使用控制台管理员登录。"),
        "core_access_required": (403, "该管理操作仅限核心管理员执行，当前账号权限不足。"),
        "authorization_denied": (403, "当前账号没有执行该管理操作的权限。"),
        "authorization_revoked": (403, "当前账号的管理授权已被撤销，请重新核对权限。"),
        "authorization_expired": (403, "当前账号的管理授权已过期，请重新授权后再试。"),
        "authorization_not_active": (403, "当前账号的管理授权尚未生效。"),
        "binding_revoked": (403, "当前账号的身份绑定已被撤销，无法访问管理接口。"),
        "binding_rebound": (403, "当前账号的身份绑定已变更，请刷新后重新登录。"),
        "binding_expired": (403, "当前账号的身份绑定已过期，请重新登录控制台。"),
        "binding_not_active": (403, "当前账号的身份绑定尚未激活。"),
        "unbound_identity": (403, "当前账号尚未完成管理身份绑定。"),
        "untrusted_identity_input": (403, "拒绝来自不可信来源的身份声明。"),
        "scope_installation_mismatch": (403, "请求作用域与当前安装实例不匹配，已拒绝访问。"),
        "account_link_permission_disabled": (403, "当前账号未启用关联访问权限。"),
        "feature_access_denied": (403, "当前账号无权访问该管理功能。"),
        "phone_admin_required": (403, "该操作仅限核心管理员执行。"),
        "dashboard_scope_mismatch": (403, "请求指定的目标或角色与当前受限路由作用域不一致，已拒绝跨作用域操作。"),
        "configuration_target_changed": (403, "请求指定的目标或角色与当前路由绑定不一致，已拒绝操作。"),
        "soul_target_changed": (403, "请求指定的角色与当前路由绑定不一致，已拒绝跨角色修改。"),
        "dashboard_scope_invalid": (400, "请求中的目标或角色标识格式无效。"),
        "dashboard_query_invalid": (400, "请求查询参数无效，请检查后重试。"),
        "dashboard_body_invalid": (400, "请求体必须是合法的 JSON 对象，请检查字段后重试。"),
        "dashboard_payload_too_large": (413, "请求体体积超过允许上限，已拒绝处理。"),
        "dashboard_edit_token_required": (409, "缺少并发乐观锁令牌（edit_token），请刷新页面后重试。"),
        "dashboard_edit_token_invalid": (400, "并发乐观锁令牌（edit_token）格式无效。"),
        "dashboard_edit_token_conflict": (409, "数据已被其他操作修改，请先刷新获取最新内容后再保存。"),
        "configuration_conflict": (409, "配置已被其他操作更新，请先刷新后再保存。"),
        "context_editor_conflict": (409, "会话内容已发生变化，请刷新后再试。"),
        "staging_host_terminated": (503, "插件服务已停止运行，暂不可执行管理操作。"),
        "staging_not_initialized": (503, "插件尚未完成初始化，请先加载配置后再试。"),
        "dashboard_storage_unavailable": (503, "数据存储暂时不可用，请稍后重试。"),
        "configuration_storage_unavailable": (503, "配置存储暂时不可用，请稍后重试。"),
        "dashboard_internal_error": (500, "管理接口处理失败，请稍后重试。"),
    }
)


class DashboardGuardError(TaskError):
    """Structured guard rejection with explicit HTTP status and safe Chinese reason."""

    def __init__(
        self,
        code: str,
        reason: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        safe_reason = redact_secrets(reason) if isinstance(reason, str) else "请求被安全守卫拒绝。"
        super().__init__(code, safe_reason, details=details)
        self.status_code = int(status_code)


@dataclass(frozen=True, slots=True)
class DashboardRequestContext:
    """Verified, immutable request context delivered to guarded endpoint handlers."""

    username: str
    operator: Any
    query: Mapping[str, str]
    body: dict[str, Any] | None
    raw_body_bytes: int
    route_target_id: str | None = None
    route_role_id: str | None = None
    target_id: str | None = None
    role_id: str | None = None
    edit_token: str | None = None


def _json_value(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _json_value(getattr(value, f.name)) for f in dataclass_fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def _sanitize_details(details: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(details, Mapping):
        return {}
    sanitized: dict[str, Any] = {}
    for raw_key, raw_value in details.items():
        key = str(raw_key)
        if key.lower() in {"traceback", "stack", "exception", "raw_error"}:
            continue
        if isinstance(raw_value, str):
            sanitized[key] = redact_secrets(raw_value)
        elif isinstance(raw_value, (int, float, bool)) or raw_value is None:
            sanitized[key] = raw_value
        elif isinstance(raw_value, Mapping):
            sanitized[key] = _sanitize_details(raw_value)
        elif isinstance(raw_value, (list, tuple)):
            sanitized[key] = [
                redact_secrets(item) if isinstance(item, str) else item
                for item in raw_value
                if isinstance(item, (str, int, float, bool)) or item is None
            ]
    return sanitized


def _error_envelope(
    code: str,
    reason: str,
    *,
    status_code: int,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    data = _sanitize_details(details)
    data["code"] = code
    data["http_status"] = int(status_code)
    return {
        "status": "error",
        "message": code,
        "reason": redact_secrets(reason),
        "data": data,
    }


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求 JSON 包含重复字段，已拒绝解析。",
                status_code=400,
            )
        result[key] = value
    return result


def _reject_nonfinite_constant(token: str) -> Any:
    raise DashboardGuardError(
        "dashboard_body_invalid",
        "请求 JSON 包含非法数值（NaN 或 Infinity），已拒绝解析。",
        status_code=400,
    )


def _check_json_depth(root: Any, *, max_depth: int) -> None:
    """Iteratively validate JSON nesting depth to prevent stack exhaustion."""
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        current, depth = stack.pop()
        if depth > max_depth:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求 JSON 嵌套层级过深，已拒绝解析。",
                status_code=400,
            )
        if isinstance(current, dict):
            for child in current.values():
                if isinstance(child, (dict, list)):
                    stack.append((child, depth + 1))
        elif isinstance(current, list):
            for child in current:
                if isinstance(child, (dict, list)):
                    stack.append((child, depth + 1))


def _extract_header(web_request: Any, name: str) -> str | None:
    headers = getattr(web_request, "headers", None)
    if headers is None:
        return None
    target = name.lower()
    if isinstance(headers, Mapping):
        for key, value in headers.items():
            if str(key).lower() == target:
                return str(value)
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        value = getter(name)
        if value is None:
            value = getter(target)
        return str(value) if value is not None else None
    return None


def _extract_query(
    web_request: Any,
    *,
    allowed_query_keys: frozenset[str] | None,
) -> dict[str, str]:
    try:
        raw_query = getattr(web_request, "query", None)
    except RuntimeError:
        raise DashboardGuardError(
            "dashboard_identity_required",
            "请先使用管理员账号登录 AstrBot 控制台。",
            status_code=401,
        ) from None
    if raw_query is None:
        return {}

    keys = list(raw_query.keys()) if hasattr(raw_query, "keys") else []
    getlist = getattr(raw_query, "getlist", None)
    result: dict[str, str] = {}
    for key in keys:
        key_str = str(key)
        if callable(getlist):
            values = getlist(key)
            if len(values) != 1:
                raise DashboardGuardError(
                    "dashboard_query_invalid",
                    "请求包含重复的查询参数，已拒绝处理。",
                    status_code=400,
                )
            raw_val = values[0]
        else:
            raw_val = raw_query[key]
        if allowed_query_keys is not None and key_str not in allowed_query_keys:
            raise DashboardGuardError(
                "dashboard_query_invalid",
                "请求包含未允许的查询参数，已拒绝处理。",
                status_code=400,
            )
        result[key_str] = "" if raw_val is None else str(raw_val)
    return result


def _validate_scope_identifier(value: Any, *, field_name: str) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise DashboardGuardError(
            "dashboard_scope_invalid",
            f"字段 {field_name} 必须是字符串。",
            status_code=400,
        )
    if value != value.strip() or len(value) > MAX_SCOPE_ID_LENGTH:
        raise DashboardGuardError(
            "dashboard_scope_invalid",
            f"字段 {field_name} 格式无效或超过长度上限。",
            status_code=400,
        )
    return value or None


def _canonical_role_id(controller: Any, role_id: str | None) -> str | None:
    if not role_id:
        return None
    settings = getattr(controller, "settings", None)
    canonical_fn = getattr(settings, "canonical_role_id", None) if settings is not None else None
    if callable(canonical_fn):
        canonical = canonical_fn(role_id)
        if isinstance(canonical, str) and canonical.strip():
            return canonical.strip()
    return role_id


async def _read_bounded_body(web_request: Any, *, max_bytes: int) -> bytes:
    """Read request body with Content-Length fast-reject and streaming byte cap."""
    raw_content_length = _extract_header(web_request, "content-length")
    if raw_content_length is not None and raw_content_length.strip():
        try:
            declared = int(raw_content_length.strip())
        except ValueError:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求头 Content-Length 格式无效。",
                status_code=400,
            ) from None
        if declared < 0:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求头 Content-Length 不能为负数。",
                status_code=400,
            )
        if declared > max_bytes:
            raise DashboardGuardError(
                "dashboard_payload_too_large",
                f"请求体大小超过上限（最大 {max_bytes} 字节），已拒绝处理。",
                status_code=413,
                details={"max_body_bytes": max_bytes},
            )

    stream_fn = getattr(web_request, "stream", None)
    if not callable(stream_fn):
        inner_req = getattr(web_request, "_request", None)
        stream_fn = getattr(inner_req, "stream", None) if inner_req is not None else None

    if callable(stream_fn):
        buffer = bytearray()
        async for chunk in stream_fn():
            if not chunk:
                continue
            if not isinstance(chunk, (bytes, bytearray)):
                raise DashboardGuardError(
                    "dashboard_body_invalid",
                    "请求体数据类型无效。",
                    status_code=400,
                )
            if len(buffer) + len(chunk) > max_bytes:
                raise DashboardGuardError(
                    "dashboard_payload_too_large",
                    f"请求体大小超过上限（最大 {max_bytes} 字节），已拒绝处理。",
                    status_code=413,
                    details={"max_body_bytes": max_bytes},
                )
            buffer.extend(chunk)
        return bytes(buffer)

    body_fn = getattr(web_request, "body", None)
    if not callable(body_fn):
        raise DashboardGuardError(
            "dashboard_body_invalid",
            "当前请求不支持读取请求体。",
            status_code=400,
        )
    raw = body_fn()
    if inspect.isawaitable(raw):
        raw = await raw
    if not isinstance(raw, (bytes, bytearray)):
        raise DashboardGuardError(
            "dashboard_body_invalid",
            "请求体数据类型无效。",
            status_code=400,
        )
    if len(raw) > max_bytes:
        raise DashboardGuardError(
            "dashboard_payload_too_large",
            f"请求体大小超过上限（最大 {max_bytes} 字节），已拒绝处理。",
            status_code=413,
            details={"max_body_bytes": max_bytes},
        )
    return bytes(raw)


def _is_raw_http_response(value: Any) -> bool:
    return hasattr(value, "status_code") and (
        hasattr(value, "body") or hasattr(value, "media_type") or hasattr(value, "headers")
    )


@dataclass(frozen=True)
class DashboardEndpointGuard:
    """Composable security pipeline for AstrBot Dashboard Web API endpoints."""

    allow_api_key: bool = False
    scope_id: str = "page.management"
    action: str = "memory.manage"
    require_runtime: bool = False
    require_core_tier: bool = False
    lock_route_scope: bool = True
    route_target_id: str | None = None
    route_role_id: str | None = None
    allowed_query_keys: frozenset[str] | None = None
    parse_json_body: bool = False
    allow_empty_body: bool = False
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    max_json_depth: int = DEFAULT_MAX_JSON_DEPTH
    required_body_keys: frozenset[str] | None = None
    allowed_body_keys: frozenset[str] | None = None
    require_edit_token: bool = False
    edit_token_field: str = "edit_token"
    edit_token_format: str = "hex64"
    edit_token_verifier: Callable[..., Any] | None = None
    auth_checker: Callable[..., Any] | None = None
    error_map: Mapping[str, tuple[int, str]] = field(default_factory=dict)
    return_json_response: bool = True
    controller_attr: str = "controller"
    request_getter: Callable[[], Any] | None = None

    def __post_init__(self) -> None:
        if type(self.max_body_bytes) is not int or self.max_body_bytes < 1:
            raise ValueError("max_body_bytes must be a positive integer")
        if type(self.max_json_depth) is not int or self.max_json_depth < 1:
            raise ValueError("max_json_depth must be a positive integer")
        if self.edit_token_format not in ("hex64", "nonempty"):
            raise ValueError("edit_token_format must be 'hex64' or 'nonempty'")
        if self.allowed_query_keys is not None and not isinstance(self.allowed_query_keys, frozenset):
            object.__setattr__(self, "allowed_query_keys", frozenset(self.allowed_query_keys))
        if self.required_body_keys is not None and not isinstance(self.required_body_keys, frozenset):
            object.__setattr__(self, "required_body_keys", frozenset(self.required_body_keys))
        if self.allowed_body_keys is not None and not isinstance(self.allowed_body_keys, frozenset):
            object.__setattr__(self, "allowed_body_keys", frozenset(self.allowed_body_keys))
        if self.require_edit_token and not self.parse_json_body:
            object.__setattr__(self, "parse_json_body", True)

    def _resolve_request(self, web_request: Any | None) -> Any:
        if web_request is not None:
            return web_request
        if self.request_getter is not None:
            return self.request_getter()
        return default_web_request

    def _format_response(self, payload: dict[str, Any], *, status_code: int = 200) -> Any:
        if self.return_json_response:
            return json_response(
                payload,
                status_code=status_code,
                headers=dict(SECURITY_RESPONSE_HEADERS),
            )
        return payload

    def _map_domain_code(self, code: str) -> tuple[int, str]:
        if code in self.error_map:
            status_code, reason = self.error_map[code]
            return int(status_code), str(reason)
        if code in ERROR_CATALOG:
            return ERROR_CATALOG[code]
        return 400, "请求未能完成，请检查参数或权限后重试。"

    def error_response(
        self,
        error: BaseException,
        *,
        handler_name: str = "unknown",
    ) -> Any:
        """Convert any exception into a standardized, secret-free Chinese error response."""
        if isinstance(error, DashboardGuardError):
            envelope = _error_envelope(
                error.code,
                error.args[0] if error.args else "请求被安全守卫拒绝。",
                status_code=error.status_code,
                details=error.details,
            )
            return self._format_response(envelope, status_code=error.status_code)

        if isinstance(error, (TaskError, ConfigurationError, HostControlError)):
            code = getattr(error, "code", "dashboard_request_failed") or "dashboard_request_failed"
            status_code, safe_reason = self._map_domain_code(code)
            details = getattr(error, "details", None)
            envelope = _error_envelope(
                code,
                safe_reason,
                status_code=status_code,
                details=details if isinstance(details, Mapping) else None,
            )
            return self._format_response(envelope, status_code=status_code)

        if isinstance(error, (StorageOpenError, sqlite3.Error)):
            logger.warning(
                "[CompanionV2] 管理面存储异常 handler=%s error_type=%s",
                handler_name,
                type(error).__name__,
            )
            status_code, safe_reason = ERROR_CATALOG["dashboard_storage_unavailable"]
            envelope = _error_envelope(
                "dashboard_storage_unavailable",
                safe_reason,
                status_code=status_code,
            )
            return self._format_response(envelope, status_code=status_code)

        # Never log raw exception messages (they may carry upstream URLs/keys)
        # and never return tracebacks or raw str(error) in the HTTP response.
        logger.warning(
            "[CompanionV2] 管理面接口未处理异常 handler=%s error_type=%s",
            handler_name,
            type(error).__name__,
        )
        status_code, safe_reason = ERROR_CATALOG["dashboard_internal_error"]
        envelope = _error_envelope(
            "dashboard_internal_error",
            safe_reason,
            status_code=status_code,
        )
        return self._format_response(envelope, status_code=status_code)

    async def _authenticate(self, controller: Any, web_request: Any) -> tuple[str, Any]:
        # Stage 1A: fast in-memory termination and username checks (zero body/DB touch).
        if getattr(controller, "_terminated", False):
            raise DashboardGuardError(
                "staging_host_terminated",
                ERROR_CATALOG["staging_host_terminated"][1],
                status_code=503,
            )

        try:
            username = current_request_username(web_request)
        except TaskError:
            raise DashboardGuardError(
                "dashboard_identity_required",
                ERROR_CATALOG["dashboard_identity_required"][1],
                status_code=401,
            ) from None

        if (
            type(username) is not str
            or not username.strip()
            or username != username.strip()
            or len(username) > 128
        ):
            raise DashboardGuardError(
                "dashboard_identity_required",
                ERROR_CATALOG["dashboard_identity_required"][1],
                status_code=401,
            )

        if username.startswith("api_key:") and not self.allow_api_key:
            raise DashboardGuardError(
                "dashboard_identity_required",
                ERROR_CATALOG["dashboard_api_key_forbidden"][1],
                status_code=403,
                details={"reason_code": "api_key_forbidden"},
            )

        # Stage 1B: asynchronous off-loop RBAC verification.
        if self.auth_checker is not None:
            if inspect.iscoroutinefunction(self.auth_checker):
                operator = await self.auth_checker(controller, username, web_request)
            else:
                operator = await asyncio.to_thread(
                    self.auth_checker, controller, username, web_request
                )
            return username, operator

        def _verify_rbac_sync() -> Any:
            op = require_controller_management_operator(
                controller,
                username,
                scope_id=self.scope_id,
                action=self.action,
                allow_api_key=self.allow_api_key,
                require_runtime=self.require_runtime,
            )
            if self.require_core_tier:
                runtime = getattr(controller, "runtime", None)
                if runtime is None or op is None or not is_core(runtime, op.subject):
                    raise DashboardGuardError(
                        "authorization_denied",
                        ERROR_CATALOG["phone_admin_required"][1],
                        status_code=403,
                    )
            return op

        operator = await asyncio.to_thread(_verify_rbac_sync)
        return username, operator

    def _resolve_bound_scope(
        self,
        controller: Any,
        *,
        route_target_id: str | None,
        route_role_id: str | None,
    ) -> tuple[str | None, str | None]:
        raw_target = (
            route_target_id
            if route_target_id is not None
            else (
                self.route_target_id
                if self.route_target_id is not None
                else getattr(controller, "target_id", None)
            )
        )
        raw_role = (
            route_role_id
            if route_role_id is not None
            else (
                self.route_role_id
                if self.route_role_id is not None
                else getattr(controller, "role_id", None)
            )
        )
        bound_target = raw_target.strip() if isinstance(raw_target, str) and raw_target.strip() else None
        bound_role_str = raw_role.strip() if isinstance(raw_role, str) and raw_role.strip() else None
        return bound_target, _canonical_role_id(controller, bound_role_str)

    def _check_scope_binding(
        self,
        controller: Any,
        *,
        bound_target: str | None,
        bound_role: str | None,
        requested_target: str | None,
        requested_role: str | None,
        source_label: str,
    ) -> None:
        if not self.lock_route_scope:
            return
        if bound_target and requested_target and requested_target != bound_target:
            raise DashboardGuardError(
                "dashboard_scope_mismatch",
                f"请求（{source_label}）中的目标标识与当前受限路由作用域不一致，已拒绝跨目标操作。",
                status_code=403,
            )
        canonical_req_role = _canonical_role_id(controller, requested_role)
        if bound_role and canonical_req_role and canonical_req_role != bound_role:
            raise DashboardGuardError(
                "dashboard_scope_mismatch",
                f"请求（{source_label}）中的角色标识与当前受限路由绑定角色不一致，已拒绝跨角色操作。",
                status_code=403,
            )

    async def _parse_bounded_json(self, web_request: Any) -> tuple[dict[str, Any], int]:
        raw = await _read_bounded_body(web_request, max_bytes=self.max_body_bytes)
        if not raw.strip():
            if self.allow_empty_body:
                return {}, len(raw)
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体不能为空，请提供合法的 JSON 对象。",
                status_code=400,
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体必须是有效的 UTF-8 编码。",
                status_code=400,
            ) from error
        try:
            parsed = json.loads(
                text,
                object_pairs_hook=_reject_duplicate_json_keys,
                parse_constant=_reject_nonfinite_constant,
            )
        except DashboardGuardError:
            raise
        except (ValueError, RecursionError) as error:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体 JSON 语法无效，请检查格式后重试。",
                status_code=400,
            ) from error
        if type(parsed) is not dict:
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体根节点必须是 JSON 对象。",
                status_code=400,
            )
        _check_json_depth(parsed, max_depth=self.max_json_depth)

        keys = set(parsed.keys())
        if self.required_body_keys is not None and not self.required_body_keys.issubset(keys):
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体缺少必填字段，请检查后重试。",
                status_code=400,
            )
        if self.allowed_body_keys is not None and not keys.issubset(self.allowed_body_keys):
            raise DashboardGuardError(
                "dashboard_body_invalid",
                "请求体包含未允许的多余字段，已拒绝处理。",
                status_code=400,
            )
        return parsed, len(raw)

    async def _verify_edit_token(
        self,
        controller: Any,
        body: dict[str, Any] | None,
        *,
        context_preview: DashboardRequestContext,
    ) -> str | None:
        raw_token = body.get(self.edit_token_field) if isinstance(body, dict) else None
        if not self.require_edit_token:
            return raw_token if isinstance(raw_token, str) and raw_token else None

        if type(raw_token) is not str or not raw_token.strip():
            raise DashboardGuardError(
                "dashboard_edit_token_required",
                ERROR_CATALOG["dashboard_edit_token_required"][1],
                status_code=409,
            )
        if raw_token != raw_token.strip():
            raise DashboardGuardError(
                "dashboard_edit_token_invalid",
                ERROR_CATALOG["dashboard_edit_token_invalid"][1],
                status_code=400,
            )
        if self.edit_token_format == "hex64" and not _HEX64_RE.fullmatch(raw_token):
            raise DashboardGuardError(
                "dashboard_edit_token_invalid",
                ERROR_CATALOG["dashboard_edit_token_invalid"][1],
                status_code=400,
            )

        if self.edit_token_verifier is not None:
            if inspect.iscoroutinefunction(self.edit_token_verifier):
                verdict = await self.edit_token_verifier(controller, raw_token, context_preview)
            else:
                verdict = await asyncio.to_thread(
                    self.edit_token_verifier, controller, raw_token, context_preview
                )
            if isinstance(verdict, bool):
                matched = verdict
            elif isinstance(verdict, str):
                matched = bool(verdict) and hmac.compare_digest(raw_token, verdict)
            else:
                matched = False
            if not matched:
                raise DashboardGuardError(
                    "dashboard_edit_token_conflict",
                    ERROR_CATALOG["dashboard_edit_token_conflict"][1],
                    status_code=409,
                )
        return raw_token

    async def verify(
        self,
        controller: Any,
        *,
        web_request: Any | None = None,
        route_target_id: str | None = None,
        route_role_id: str | None = None,
    ) -> DashboardRequestContext:
        """Execute stages 1–4 and return a verified immutable ``DashboardRequestContext``."""
        req = self._resolve_request(web_request)

        # Stage 1: Async auth & RBAC absolutely first (before query/body/storage).
        username, operator = await self._authenticate(controller, req)

        # Stage 2A: Query validation + pre-body route scope lock.
        query = _extract_query(req, allowed_query_keys=self.allowed_query_keys)
        bound_target, bound_role = self._resolve_bound_scope(
            controller,
            route_target_id=route_target_id,
            route_role_id=route_role_id,
        )
        query_target = _validate_scope_identifier(query.get("target_id"), field_name="target_id")
        query_role = _validate_scope_identifier(query.get("role_id"), field_name="role_id")
        self._check_scope_binding(
            controller,
            bound_target=bound_target,
            bound_role=bound_role,
            requested_target=query_target,
            requested_role=query_role,
            source_label="查询参数",
        )

        # Stage 3: Bounded JSON body parsing (when enabled).
        body: dict[str, Any] | None = None
        raw_body_bytes = 0
        body_target: str | None = None
        body_role: str | None = None
        if self.parse_json_body:
            body, raw_body_bytes = await self._parse_bounded_json(req)
            body_target = _validate_scope_identifier(body.get("target_id"), field_name="target_id")
            body_role = _validate_scope_identifier(body.get("role_id"), field_name="role_id")

            # Stage 2B: Body-level route scope lock & query/body consistency check.
            if query_target and body_target and query_target != body_target:
                raise DashboardGuardError(
                    "dashboard_scope_mismatch",
                    "查询参数与请求体中的 target_id 不一致，已拒绝请求。",
                    status_code=403,
                )
            q_role_canon = _canonical_role_id(controller, query_role)
            b_role_canon = _canonical_role_id(controller, body_role)
            if q_role_canon and b_role_canon and q_role_canon != b_role_canon:
                raise DashboardGuardError(
                    "dashboard_scope_mismatch",
                    "查询参数与请求体中的 role_id 不一致，已拒绝请求。",
                    status_code=403,
                )
            self._check_scope_binding(
                controller,
                bound_target=bound_target,
                bound_role=bound_role,
                requested_target=body_target,
                requested_role=body_role,
                source_label="请求体",
            )

        effective_target = bound_target if (self.lock_route_scope and bound_target) else (body_target or query_target)
        effective_role = (
            bound_role
            if (self.lock_route_scope and bound_role)
            else _canonical_role_id(controller, body_role or query_role)
        )

        preview = DashboardRequestContext(
            username=username,
            operator=operator,
            query=MappingProxyType(query),
            body=body,
            raw_body_bytes=raw_body_bytes,
            route_target_id=bound_target,
            route_role_id=bound_role,
            target_id=effective_target,
            role_id=effective_role,
            edit_token=None,
        )

        # Stage 4: Optional mandatory optimistic lock (edit_token) verification.
        edit_token = await self._verify_edit_token(controller, body, context_preview=preview)
        if edit_token is None:
            return preview
        return DashboardRequestContext(
            username=preview.username,
            operator=preview.operator,
            query=preview.query,
            body=preview.body,
            raw_body_bytes=preview.raw_body_bytes,
            route_target_id=preview.route_target_id,
            route_role_id=preview.route_role_id,
            target_id=preview.target_id,
            role_id=preview.role_id,
            edit_token=edit_token,
        )

    def _convert_handler_result(self, result: Any) -> Any:
        if _is_raw_http_response(result):
            return result
        if isinstance(result, Outcome):
            if result.failure is not None:
                status_code, safe_reason = self._map_domain_code(result.failure.code)
                envelope = _error_envelope(
                    result.failure.code,
                    safe_reason,
                    status_code=status_code,
                    details=result.failure.details if isinstance(result.failure.details, Mapping) else None,
                )
                return self._format_response(envelope, status_code=status_code)
            payload = {"status": "ok", "message": "", "data": _json_value(result.unwrap())}
            return self._format_response(payload, status_code=200)
        if isinstance(result, Mapping):
            return self._format_response(dict(result), status_code=200)
        return self._format_response({"status": "ok", "message": "", "data": _json_value(result)}, status_code=200)

    async def execute(
        self,
        controller: Any,
        handler: Callable[..., Any],
        *,
        web_request: Any | None = None,
        route_target_id: str | None = None,
        route_role_id: str | None = None,
    ) -> Any:
        """Run the complete 5-stage pipeline around ``handler(ctx)``."""
        handler_name = getattr(handler, "__name__", "unknown")
        try:
            ctx = await self.verify(
                controller,
                web_request=web_request,
                route_target_id=route_target_id,
                route_role_id=route_role_id,
            )
            result = handler(ctx)
            if inspect.isawaitable(result):
                result = await result
            return self._convert_handler_result(result)
        except Exception as error:  # noqa: BLE001 - never leak raw tracebacks/secrets
            return self.error_response(error, handler_name=handler_name)

    def wrap(
        self,
        handler: Callable[..., Any],
        *,
        controller: Any | None = None,
        controller_getter: Callable[[], Any] | None = None,
    ) -> Callable[..., Any]:
        """Decorate an API method ``(self[, ctx])`` or standalone function ``([ctx])``."""
        signature = inspect.signature(handler)
        params = [
            p
            for p in signature.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in signature.parameters.values())
        handler_name = getattr(handler, "__name__", "unknown")

        @functools.wraps(handler)
        async def wrapped(*args: Any, **kwargs: Any) -> Any:
            try:
                if controller_getter is not None:
                    resolved_controller = controller_getter()
                    target_args = args
                    expects_ctx = has_varargs or len(params) >= 1
                elif controller is not None:
                    resolved_controller = controller
                    target_args = args
                    expects_ctx = has_varargs or len(params) >= 1
                elif args:
                    owner = args[0]
                    resolved_controller = getattr(owner, self.controller_attr, None)
                    if resolved_controller is None:
                        raise DashboardGuardError(
                            "dashboard_internal_error",
                            ERROR_CATALOG["dashboard_internal_error"][1],
                            status_code=500,
                        )
                    target_args = args
                    expects_ctx = has_varargs or len(params) >= 2
                else:
                    raise DashboardGuardError(
                        "dashboard_internal_error",
                        ERROR_CATALOG["dashboard_internal_error"][1],
                        status_code=500,
                    )

                ctx = await self.verify(resolved_controller)
                call_args = (*target_args, ctx) if expects_ctx else target_args
                result = handler(*call_args, **kwargs)
                if inspect.isawaitable(result):
                    result = await result
                return self._convert_handler_result(result)
            except Exception as error:  # noqa: BLE001 - standardized safe Chinese envelope
                return self.error_response(error, handler_name=handler_name)

        wrapped._companion_dashboard_guarded = True  # type: ignore[attr-defined]
        wrapped._companion_http_wrapped = True  # type: ignore[attr-defined]
        wrapped._dashboard_guard = self  # type: ignore[attr-defined]
        return wrapped

    def __call__(self, handler: Callable[..., Any]) -> Callable[..., Any]:
        return self.wrap(handler)


def dashboard_endpoint(
    *,
    allow_api_key: bool = False,
    scope_id: str = "page.management",
    action: str = "memory.manage",
    require_runtime: bool = False,
    require_core_tier: bool = False,
    lock_route_scope: bool = True,
    route_target_id: str | None = None,
    route_role_id: str | None = None,
    allowed_query_keys: Iterable[str] | None = None,
    parse_json_body: bool | None = None,
    allow_empty_body: bool = False,
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    max_json_depth: int = DEFAULT_MAX_JSON_DEPTH,
    required_body_keys: Iterable[str] | None = None,
    allowed_body_keys: Iterable[str] | None = None,
    require_edit_token: bool = False,
    edit_token_field: str = "edit_token",
    edit_token_format: str = "hex64",
    edit_token_verifier: Callable[..., Any] | None = None,
    auth_checker: Callable[..., Any] | None = None,
    error_map: Mapping[str, tuple[int, str]] | None = None,
    return_json_response: bool = True,
    controller: Any | None = None,
    controller_getter: Callable[[], Any] | None = None,
    controller_attr: str = "controller",
    request_getter: Callable[[], Any] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator factory composing ``DashboardEndpointGuard`` over an async route handler."""
    resolved_parse_body = (
        parse_json_body
        if parse_json_body is not None
        else bool(require_edit_token or required_body_keys is not None or allowed_body_keys is not None)
    )
    guard = DashboardEndpointGuard(
        allow_api_key=allow_api_key,
        scope_id=scope_id,
        action=action,
        require_runtime=require_runtime,
        require_core_tier=require_core_tier,
        lock_route_scope=lock_route_scope,
        route_target_id=route_target_id,
        route_role_id=route_role_id,
        allowed_query_keys=frozenset(allowed_query_keys) if allowed_query_keys is not None else None,
        parse_json_body=resolved_parse_body,
        allow_empty_body=allow_empty_body,
        max_body_bytes=max_body_bytes,
        max_json_depth=max_json_depth,
        required_body_keys=frozenset(required_body_keys) if required_body_keys is not None else None,
        allowed_body_keys=frozenset(allowed_body_keys) if allowed_body_keys is not None else None,
        require_edit_token=require_edit_token,
        edit_token_field=edit_token_field,
        edit_token_format=edit_token_format,
        edit_token_verifier=edit_token_verifier,
        auth_checker=auth_checker,
        error_map=dict(error_map) if error_map is not None else {},
        return_json_response=return_json_response,
        controller_attr=controller_attr,
        request_getter=request_getter,
    )

    def decorator(handler: Callable[..., Any]) -> Callable[..., Any]:
        return guard.wrap(
            handler,
            controller=controller,
            controller_getter=controller_getter,
        )

    return decorator


__all__ = [
    "DEFAULT_MAX_BODY_BYTES",
    "DEFAULT_MAX_JSON_DEPTH",
    "DashboardEndpointGuard",
    "DashboardGuardError",
    "DashboardRequestContext",
    "ERROR_CATALOG",
    "SECURITY_RESPONSE_HEADERS",
    "dashboard_endpoint",
]
