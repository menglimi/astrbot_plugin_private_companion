"""Native image routing through V2-only API queues and local backend connections."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import math
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from io import BytesIO
from pathlib import Path
from urllib.request import getproxies, proxy_bypass
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import aiohttp

from .backends import NativeTransportBackend
from .comfyui_service import ComfyUIIdleUnloader
from .image_native_client import ObjectInfoCache
from .nai_backend import NAIImageBackend
from .output_configuration import (XAI_PLATFORM, accepted_request_fields, endpoint_timeout_seconds,
                                   image_model_family, is_official_openai_image_host, is_xai_image_host,
                                   normalize_comfyui_idle_unload_seconds, uses_minimax_h3)
from .owner import checked
from .types import (MAX_REFERENCE_IMAGES, BackendResult, NativeImageError,
                    aspect_ratio_dimensions, fingerprint, normalize_characters, normalize_preferred_route)

logger = logging.getLogger(__name__)
_PREFERRED_ROUTE_ALIASES = {
    "novelai": "nai",
    "novel-ai": "nai",
    "novel_ai": "nai",
    "nai_image": "nai",
    "comfy-ui": "comfyui",
    "comfy_ui": "comfyui",
    "sd-webui": "sd_webui",
    "sdwebui": "sd_webui",
}


def resolve_preferred_route(preferred_route: str | None, candidate_routes) -> str | None:
    """Resolve a per-call preferred_route against configured enabled candidate route tokens."""
    if not isinstance(preferred_route, str):
        return None
    raw = preferred_route.strip()
    if not raw:
        return None
    candidates = [route for route in candidate_routes if isinstance(route, str) and route]
    if not candidates:
        return None
    if raw in candidates:
        return raw
    lowered = raw.casefold()
    ci_matches = [route for route in candidates if route.casefold() == lowered]
    if len(ci_matches) == 1:
        return ci_matches[0]
    alias = _PREFERRED_ROUTE_ALIASES.get(lowered)
    if alias and alias in candidates:
        return alias
    exact_short = [route for route in candidates if route.startswith("online:") and route[7:] == raw]
    if len(exact_short) == 1:
        return exact_short[0]
    ci_short = [route for route in candidates if route.startswith("online:") and route[7:].casefold() == lowered]
    if len(ci_short) == 1:
        return ci_short[0]
    return None

OPENAI_COMPATIBLE_PLATFORMS = frozenset({"openai", "openrouter", "agnes", "sensenova", "doubao"})
DOUBAO_PLATFORM = "doubao"
DOUBAO_SIZE_LABELS = frozenset({"1K", "2K", "3K", "4K"})
MODELSCOPE_PLATFORM = "modelscope"
MODELSCOPE_TASK_TYPE = "image_generation"
MODELSCOPE_DEFAULT_POLL_INTERVAL_SECONDS = 2.0
MODELSCOPE_SUCCESS_STATUSES = frozenset({"SUCCEED", "SUCCEEDED", "SUCCESS", "COMPLETED"})
MODELSCOPE_FAILURE_STATUSES = frozenset({"FAILED", "FAIL", "ERROR", "CANCELED", "CANCELLED"})
MODELSCOPE_PENDING_STATUSES = frozenset({"PENDING", "RUNNING", "PROCESSING", "QUEUED", "SUBMITTED", "CREATED", ""})
OPENAI_IMAGE_SUFFIXES = ("/images/generations", "/images/edits")
MINIMAX_IMAGE_SUFFIX = "/image_generation"
BAILIAN_IMAGE_SUFFIX = "/api/v1/services/aigc/multimodal-generation/generation"
BAILIAN_KNOWN_SUFFIXES = (
    BAILIAN_IMAGE_SUFFIX,
    "/api/v1/services/aigc/text2image/image-synthesis",
)
# Grok Imagine (xAI) sizes images with ``aspect_ratio``/``resolution`` and
# rejects the OpenAI ``size`` field outright:
#   400 {"code":"400","error":"Argument not supported: size"}
# The ratios below are the provider's own enum.  A configured canvas that does
# not reduce to one of them is left to the provider (no ratio is invented and
# no neighbouring ratio is substituted).
XAI_ASPECT_RATIOS = frozenset({
    "1:1", "3:4", "4:3", "9:16", "16:9", "2:3", "3:2", "9:19.5", "19.5:9",
    "9:20", "20:9", "1:2", "2:1", "21:9", "5:2",
})
XAI_RESOLUTIONS = frozenset({"1k", "1.5k", "2k"})
# Grok Imagine edits accept at most five reference images (Files API ids or
# URLs); the endpoint setting is clamped instead of failing a migrated config.
XAI_MAX_REFERENCE_IMAGES = 5
XAI_FILES_SUFFIX = "/files"

# The dispatch fence is crossed before the POST is attempted, so ``dispatching``
# only proves that a request *may* have left the process.  A 4xx response is a
# definitive refusal: the provider answered and did not execute the generation,
# so the owner may record ``failed`` (retryable) instead of ``unknown``.
#
# What differs between 4xx responses is the *scope* of the refusal:
#   account : 401 credentials / 402 billing.  A retry against another endpoint
#             reuses the same broken credential or unpaid account in the normal
#             single-account deployment and cannot help; it can also trip
#             credential-abuse lockouts.  Stop and let the operator fix it.
#   endpoint: 400 request shape, 403 model/key entitlement, 404/405 path/method,
#             413 payload limit and 422 schema validation.  Each endpoint owns
#             its own ``base_url``/``api_key``/``model``/limits (see
#             ``output_configuration.py``), so the same body may be accepted by
#             another endpoint.  No request executed, so switching cannot
#             double-bill.
#   rate    : 429 admission refusal; one alternative endpoint is tried.
#   unknown : 408/409/5xx/transport.  The provider may already have executed the
#             request; never retried.
#
# A switchable status can still be global when the provider's own detail names a
# content-policy/moderation refusal (the same prompt would be rejected
# everywhere; retrying is policy shopping) or a credential/account condition
# reported with the wrong status code.  ``failure_scope()`` applies those
# overrides from the bounded, redacted error detail.
STOP_FAILURE_STATUSES = frozenset({401, 402})
SWITCH_FAILURE_STATUSES = frozenset({400, 403, 404, 405, 413, 422})
RATE_LIMIT_STATUSES = frozenset({429})
DEFINITIVE_FAILURE_STATUSES = STOP_FAILURE_STATUSES | SWITCH_FAILURE_STATUSES | RATE_LIMIT_STATUSES
RATE_LIMIT_ATTEMPTS = 2
GATEWAY_HTML_STATUSES = frozenset({502, 503, 521, 522, 523, 525, 526, 530})
UPSTREAM_OVERLOAD_STATUSES = frozenset({503})
GATEWAY_COOLDOWN_REASONS = frozenset({"gateway_unavailable", "connect_error"})
GATEWAY_COOLDOWN_DEFAULT_SECONDS = 60.0
GATEWAY_COOLDOWN_MIN_SECONDS = 30.0
GATEWAY_COOLDOWN_MAX_SECONDS = 180.0
ACCOUNT_COOLDOWN_REASONS = frozenset({"payment_required", "insufficient_balance"})
ACCOUNT_COOLDOWN_DEFAULT_SECONDS = 600.0
ACCOUNT_COOLDOWN_MIN_SECONDS = 60.0
ACCOUNT_COOLDOWN_MAX_SECONDS = 1800.0
_UPSTREAM_OVERLOAD_MARKERS = (
    "upstream_overloaded",
    "model_overloaded",
    "server_overloaded",
    "overloaded_error",
    "engine_overloaded",
    "service_unavailable",
    "capacity_exhausted",
    "resource_exhausted",
    "no_available_channel",
    "no available channel",
    "no available upstream",
    "no healthy upstream",
    "upstream unavailable",
    "model is overloaded",
    "currently overloaded",
    "temporarily overloaded",
    "too many concurrent",
    "上游拥挤",
    "上游负载过高",
    "无可用渠道",
    "渠道不可用",
    "模型负载过高",
    "服务过载",
    "切换其他模型",
)
_GATEWAY_HTML_TAG_MARKERS = (
    "<!doctype html",
    "<html",
    "<head",
    "<title",
    "<body",
    "<center",
    "<h1",
)
_GATEWAY_HTML_PROXY_MARKERS = (
    "bad gateway",
    "service unavailable",
    "service temporarily unavailable",
    "cloudflare",
    "cf-error",
    "cf-wrapper",
    "nginx",
    "openresty",
    "haproxy",
    "envoy",
    "web server is down",
    "origin is unreachable",
    "connection timed out",
    "ssl handshake failed",
    "invalid ssl certificate",
    "502",
    "503",
    "521",
    "522",
    "523",
    "525",
    "526",
    "530",
)

# Scopes of a definitive refusal; carried in every diagnostic so an operator can
# see why a 403 stopped or switched without re-deriving it from the status.
SCOPE_ACCOUNT = "account"
SCOPE_CONTENT = "content"
SCOPE_ENDPOINT = "endpoint"
SCOPE_RATE = "rate"
SCOPE_UNCONFIRMED = "unconfirmed"

# ``failure_scope()`` reads only the bounded, redacted detail produced by
# ``_error_detail``.  Markers are deliberately specific: "the api key has not
# enabled this model" is an endpoint entitlement (switch), while "incorrect API
# key" is a credential failure (stop).  The Chinese markers cover the providers
# this build ships (MiniMax / Bailian / Doubao / ModelScope).
CONTENT_REFUSAL_MARKERS = (
    "content_policy", "content policy", "contentpolicy",
    "moderation", "moderated", "safety system", "safety_violation",
    "safety check", "blocked by safety",
    "nsfw", "prohibited content", "policy violation",
    "violates our", "violates the", "content filter", "content_filter",
    "内容审核", "内容违规", "违规内容", "敏感内容",
)
# Request-schema / unknown-field 400/422 errors (e.g. "unknown parameter 'safety_checker'")
# are endpoint parameter incompatibilities and must switch endpoints rather than halt as SCOPE_CONTENT.
_PARAMETER_ERROR_MARKERS = (
    "unknown parameter",
    "unrecognized request argument",
    "extra inputs are not permitted",
    "unexpected keyword",
    "invalid parameter",
    "unsupported parameter",
    "unknown field",
    "additional properties are not allowed",
)
_RESPONSE_FORMAT_REJECT_MARKERS = (
    "unknown",
    "unrecognized",
    "unsupported",
    "not supported",
    "invalid",
    "unexpected",
    "not permitted",
    "not allowed",
    "extra",
)
CREDENTIAL_REFUSAL_MARKERS = (
    "invalid_api_key", "invalid api key", "incorrect api key",
    "api key not valid", "api key is invalid", "missing api key",
    "no api key", "invalid token", "invalid_token",
    "authentication failed", "authentication_error", "unauthenticated",
    "invalid credentials", "credentials are invalid",
    "鉴权失败", "认证失败", "密钥无效", "无效的api", "无效api", "无效密钥",
)
_UPSTREAM_CHANNEL_BALANCE_MARKERS = (
    "upstream_balance_insufficient",
    "upstream provider balance insufficient",
    "上游供应商余额不足",
    "上游渠道余额不足",
    "上游通道余额不足",
    "上游余额不足",
)
BILLING_QUOTA_REFUSAL_MARKERS = (
    "insufficient_quota", "insufficient quota", "quota exceeded", "quota_exceeded",
    "quota_exhausted", "quota exhausted",
    "insufficient_balance", "insufficient balance",
    "balance_insufficient", "balance insufficient",
    "upstream_balance_insufficient",
    "billing_hard_limit", "billing hard limit", "billing limit",
    "billing_not_active", "billing disabled", "billing error", "billing_error",
    "payment required", "payment_required",
    "credit balance", "credit_balance", "credit_exhausted", "credits_exhausted",
    "insufficient credit", "insufficient credits",
    "out of credit", "out_of_credit", "no credit", "no_credit",
    "余额不足", "余额已用尽", "余额为0", "欠费", "额度不足", "额度已用尽", "点数不足",
)
ACCOUNT_REFUSAL_MARKERS = BILLING_QUOTA_REFUSAL_MARKERS + (
    "account suspended",
    "account is not active", "account deactivated",
    "organization must be verified", "verify your organization",
    "账户已被", "账户被停", "未实名", "实名认证",
)

# Rejection kinds carried by ``Rejected``; the router maps them to a terminal
# code without re-deriving anything from strings.
REJECTED_STOP = "stop"
REJECTED_UNAVAILABLE = "unavailable"
REJECTED_ENDPOINT = "endpoint"
REJECTED_RATE = "rate_limited"
REJECTED_REQUEST = "request_invalid"

# Structured trailing variant/tier/resolution modifiers stripped when deriving
# an online model's content-policy family stem.
_CONTENT_FAMILY_VARIANT_TOKENS = frozenset({
    "flare", "sunburst", "hd", "uhd", "high", "low", "medium", "standard",
    "pro", "plus", "max", "ultra", "lite", "fast", "turbo", "mini",
    "preview", "latest", "beta", "alpha", "exp", "upscale",
    "超分", "高清", "极速", "增强",
})
_CONTENT_FAMILY_STRUCTURAL_SUFFIX_RE = re.compile(r"^(?:\d+k|\d+x\d+|\d+p|\d{6,8})$")
_CONTENT_FAMILY_INT_REVISION_RE = re.compile(r"^(?:v)?\d+$")
_CONTENT_FAMILY_TOKEN_SPLIT_RE = re.compile(r"[-_\s]+")


def content_route_family(backend) -> str:
    """Return a coarse heterogeneous model-family key for content-policy failover.

    ``nai`` and local backends (``local:comfyui`` / ``local:sd_webui``) are each
    independent families.  Online endpoints are grouped by their normalized model
    stem after stripping provider prefixes, tag suffixes and trailing variant/
    resolution modifiers so same-family relays (e.g. ``gpt-image-2.6-flare`` and
    ``gpt-image-2.6-flare-超分``) share one family while distinct model families
    (e.g. ``gemini-nano-banana-3``) remain eligible fallbacks.
    """
    if isinstance(backend, NAIImageBackend):
        return "nai"
    if isinstance(backend, NativeTransportBackend):
        return f"local:{backend.name}"
    config = _backend_config(backend)
    raw_model = str(config.get("model") or "").strip().casefold()
    if raw_model:
        if "/" in raw_model:
            raw_model = next((part for part in reversed(raw_model.split("/")) if part), raw_model)
        if ":" in raw_model:
            raw_model = raw_model.split(":", 1)[0]
        tokens = [token for token in _CONTENT_FAMILY_TOKEN_SPLIT_RE.split(raw_model) if token]
        while len(tokens) > 1:
            tail = tokens[-1]
            if tail in _CONTENT_FAMILY_VARIANT_TOKENS or _CONTENT_FAMILY_STRUCTURAL_SUFFIX_RE.fullmatch(tail):
                tokens.pop()
                continue
            if (_CONTENT_FAMILY_INT_REVISION_RE.fullmatch(tail)
                    and sum(1 for item in tokens[:-1] if not _CONTENT_FAMILY_INT_REVISION_RE.fullmatch(item)) >= 2):
                tokens.pop()
                continue
            break
        if tokens:
            return "online:" + "-".join(tokens)
    endpoint_id = str(config.get("id") or "").strip().casefold()
    return f"online:{endpoint_id}" if endpoint_id else "online"


def account_fingerprint(backend) -> tuple[str, ...]:
    """Return a secret-free identity for the billing/credential account of a route.

    Routes sharing the exact same non-empty API key belong to the same account
    and are skipped together after a 401/402/credential refusal, while routes
    backed by distinct keys, distinct hosts, or independent backends remain
    eligible for failover.
    """
    if isinstance(backend, NAIImageBackend):
        return ("nai",)
    config = _backend_config(backend)
    api_key = str(config.get("api_key") or "").strip()
    if api_key:
        return ("api_key", hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16])
    base_url = str(config.get("base_url") or "").strip()
    host = ""
    if base_url:
        try:
            parsed = urlsplit(base_url)
            host = (parsed.netloc or parsed.path).strip().lower()
        except ValueError:
            host = base_url.lower()
    headers = config.get("custom_headers")
    header_fp = ""
    if isinstance(headers, dict) and headers:
        canonical = json.dumps(headers, sort_keys=True, ensure_ascii=False)
        header_fp = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    kind = str(getattr(backend, "name", "online") or "online")
    return (kind, host, header_fp)

# Local, pre-execution codes that must abort routing instead of being read as
# "this endpoint is unavailable".  Anything else raised before the fence is
# endpoint-local configuration and may fall through to the next route.
ABORTING_CODES = frozenset({"image_authority_revoked", "image_provider_stopped",
                           "image_usage_unavailable", "model_budget_exhausted", "model_budget_policy_changed",
                           "image_model_task_mismatch", "image_model_provider_unavailable",
                           "image_model_session_closed", "model_request_already_started",
                           "invalid_image_characters"})

MAX_ERROR_BODY_BYTES = 4096
MAX_ERROR_DETAIL_CHARS = 160
FAILURE_REASONS = {
    400: "bad_request", 401: "unauthorized", 402: "payment_required", 403: "forbidden",
    404: "endpoint_not_found", 405: "method_not_allowed", 408: "request_timeout",
    409: "conflict", 413: "payload_too_large", 422: "unprocessable", 429: "rate_limited",
}
_CONTROL_CHARS = {code: " " for code in (*range(0, 32), *range(127, 160))}
_SENSITIVE_KEY_EXACT = frozenset({
    "api_key", "apikey", "secret_key", "secretkey", "access_key", "accesskey",
    "auth_key", "authkey", "private_key", "privatekey", "client_secret", "clientsecret",
    "access_token", "accesstoken", "refresh_token", "refreshtoken", "id_token", "idtoken",
    "session_token", "sessiontoken", "x_api_key", "x_auth_key", "authorization",
    "proxy_authorization", "auth", "token", "secret", "password", "passwd",
    "session_id", "sessionid", "signature", "credential", "cookie", "set_cookie",
})
_SENSITIVE_KEY_SUFFIXES = (
    "api_key", "secret_key", "access_key", "auth_key", "private_key",
    "access_token", "refresh_token", "id_token", "session_token",
    "client_secret", "session_id", "token", "secret", "password", "passwd",
    "authorization", "signature",
)
_DIAGNOSTIC_PROSE_WORDS = frozenset({
    "invalid", "invalid_api_key", "invalid_token", "invalid_key", "invalid_auth",
    "insufficient_quota", "insufficient_balance", "insufficient_funds", "quota_exceeded",
    "authentication", "authorization", "unauthenticated", "unauthorized", "forbidden",
    "expired", "expired_token", "token_expired", "missing", "required", "revoked",
    "disabled", "suspended", "inactive", "denied", "failed", "failure", "error",
    "rejected", "blocked", "not", "no", "is", "are", "was", "has", "cannot", "must",
    "incorrect", "wrong", "bad", "empty", "null", "none", "true", "false",
    "credentials", "credential", "header", "headers", "api", "value", "format",
    "check", "refused", "policy", "the", "your", "this", "please", "request",
    "access", "account", "user", "client", "service", "server", "upstream", "parameter",
})
_AUTH_HEADER_KEYS = frozenset({"authorization", "proxy_authorization"})
_COOKIE_KEYS = frozenset({"cookie", "set_cookie"})
_USERINFO = re.compile(r"(?i)(?<![A-Za-z0-9+.-])([a-z][a-z0-9+.-]{0,15}://)[^/?#\s@]+@")
_KV_HEADER_START = re.compile(
    r"""(?<![A-Za-z0-9_-])([A-Za-z][A-Za-z0-9_-]{1,47})(?:\\{0,7}["'])?\s*([=:])\s*"""
)
_AUTH_SCHEME_VALUE = re.compile(
    r"""([A-Za-z][A-Za-z0-9_-]{1,31})\s+"""
    r"""(?:[A-Za-z0-9_.-]+\s*=\s*(?:[^\s,"'\\&}\]]+|"(?:\\[^\r\n]|[^"\\\r\n])*(?:"|$)|'(?:\\[^\r\n]|[^'\\\r\n])*(?:'|$))"""
    r"""(?:\s*,\s*[A-Za-z0-9_.-]+\s*=\s*(?:[^\s,"'\\&}\]]+|"(?:\\[^\r\n]|[^"\\\r\n])*(?:"|$)|'(?:\\[^\r\n]|[^'\\\r\n])*(?:'|$)))*"""
    r"""|[^\s,;"'\\&}\]]+)"""
)
_COOKIE_BARE_VALUE = re.compile(r"""[^\s,;"'\\&}\]]+(?:\s*;\s*[^\s,;"'\\&}\]]+)*""")
_BARE_SECRET_VALUE = re.compile(r"""[^\s,;"'\\&}\]]+""")
_BEARER_START = re.compile(r"(?i)\bBearer\s+")
_QUERY_KEY_PARAM = re.compile(r"(?i)([?&]key=)[^&\s\"'<>]+")
_GENERIC_SECRET_TOKEN = re.compile(
    r"(?i)(?:\bsk-(?:proj-)?[A-Za-z0-9._-]{8,}"
    r"|\b(?:pk|pst|abk|gh[pousr])[_-][A-Za-z0-9._-]{8,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bAIza[0-9A-Za-z_-]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b)"
)
_RETRY_AFTER = re.compile(r"[0-9]{1,6}")
_IMAGE_RESULT_DEPTH = 4
_FAILED_IMAGE_STATES = frozenset({
    "failed", "error", "incomplete", "cancelled", "canceled",
})
_NONFINAL_IMAGE_STATES = _FAILED_IMAGE_STATES | {
    "queued", "pending", "running", "processing", "in_progress", "partial_image", "progress",
}


def _image_payload_states(payload, *, event=""):
    states = {event.lower().rsplit(".", 1)[-1]}
    if isinstance(payload, dict):
        states.add(str(payload.get("status") or "").strip().lower())
        states.add(str(payload.get("type") or "").lower().rsplit(".", 1)[-1])
        if payload.get("error"):
            states.add("error")
    return states


def _may_have_image_result(payload):
    if _NONFINAL_IMAGE_STATES & _image_payload_states(payload):
        return False
    return not isinstance(payload, dict) or payload.get("type") not in (
        "input_image", "input_text", "function_call", "function_call_output",
    )


def _image_location(value):
    if isinstance(value, dict):
        value = value.get("url")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if value.lower().startswith("data:image/"):
        return {"b64_json": value}
    try:
        remote = urlsplit(value)
    except ValueError:
        return None
    if remote.scheme in {"http", "https"} and remote.hostname and not (remote.username or remote.password):
        return {"url": value}
    return None


def _compatible_image_entry(payload, *, depth=0, image_collection=False):
    """Find the first image in known gateway result containers."""
    if depth > _IMAGE_RESULT_DEPTH or not _may_have_image_result(payload):
        return None
    if isinstance(payload, list):
        for item in payload:
            entry = _compatible_image_entry(item, depth=depth + 1, image_collection=image_collection)
            if entry is not None:
                return entry
        return None
    if not isinstance(payload, dict):
        return _image_location(payload) if image_collection else None
    kind = payload.get("type")
    for key in ("b64_json", "b64", "image_base64", "base64"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return {"b64_json": value}
    if kind == "image_generation_call":
        result = payload.get("result")
        if isinstance(result, str) and result.strip():
            return _image_location(result) or {"b64_json": result}
    for key in (("image_url", "image", "url") if image_collection else ("image_url", "image")):
        entry = _image_location(payload.get(key))
        if entry is not None:
            return entry
    if image_collection:
        for key in ("image_base64", "image_urls"):
            values = payload.get(key)
            if isinstance(values, list):
                for value in values:
                    if isinstance(value, str) and value.strip():
                        entry = {"b64_json": value} if key == "image_base64" else _image_location(value)
                        if entry is not None:
                            return entry
    for key in ("data", "images", "output", "results"):
        if key in payload:
            entry = _compatible_image_entry(
                payload[key], depth=depth + 1, image_collection=key in {"data", "images"},
            )
            if entry is not None:
                return entry
    if kind in ("response.completed", "response.done"):
        return _compatible_image_entry(payload.get("response"), depth=depth + 1)
    return None


def _parse_compatible_image_payload(raw):
    """Use complete image results in SSE bodies, including those followed by metadata."""
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError) as original_error:
        try:
            lines = raw.decode("utf-8-sig").splitlines()
        except UnicodeError:
            raise original_error from None
        data = []
        event = ""
        last_payload = image_payload = None
        has_json_frame = False
        lines.append("")
        for line in lines:
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                value = line[5:].lstrip(" ")
                if value != "[DONE]":
                    data.append(value)
            elif not line.strip():
                if data:
                    try:
                        payload = json.loads("\n".join(data))
                    except ValueError:
                        payload = None
                    if isinstance(payload, (dict, list)):
                        has_json_frame = True
                        states = _image_payload_states(payload, event=event)
                        if _FAILED_IMAGE_STATES & states:
                            image_payload = last_payload = None
                        elif not _NONFINAL_IMAGE_STATES & states:
                            last_payload = payload
                            if _compatible_image_entry(payload) is not None:
                                image_payload = payload
                data.clear()
                event = ""
        if not has_json_frame:
            raise
        return image_payload if image_payload is not None else last_payload


def _flatten(value: str) -> str:
    """One line of printable text: no newlines, tabs, NULs or control bytes."""
    return " ".join(str(value).translate(_CONTROL_CHARS).split())


def is_upstream_channel_balance_refusal(status: int, detail: str) -> bool:
    """Return True when HTTP 403 signals per-model upstream relay balance exhaustion."""
    if status != 403:
        return False
    text = str(detail or "").lower()
    if any(marker in text for marker in CREDENTIAL_REFUSAL_MARKERS):
        return False
    return any(marker in text for marker in _UPSTREAM_CHANNEL_BALANCE_MARKERS)


def is_billing_quota_refusal(status: int, detail: str) -> bool:
    """Return True when HTTP 402/403 signals billing/balance/quota exhaustion."""
    if status == 402:
        return True
    if status != 403:
        return False
    text = str(detail or "").lower()
    if any(marker in text for marker in CREDENTIAL_REFUSAL_MARKERS):
        return False
    return any(marker in text for marker in BILLING_QUOTA_REFUSAL_MARKERS)


def _parse_retry_after_seconds(retry_after: str = "", *, now: datetime | None = None) -> float | None:
    """Parse RFC 9110 Retry-After (integer delta-seconds or HTTP-date) into seconds."""
    raw = str(retry_after or "").strip()
    if not raw:
        return None
    if _RETRY_AFTER.fullmatch(raw):
        return float(int(raw))
    try:
        target = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if target is None:
        return None
    if target.tzinfo is None:
        target = target.replace(tzinfo=timezone.utc)
    reference = now if now is not None else datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    return max(0.0, (target - reference).total_seconds())


def _account_cooldown_seconds(retry_after: str = "") -> float:
    parsed = _parse_retry_after_seconds(retry_after)
    seconds = ACCOUNT_COOLDOWN_DEFAULT_SECONDS if parsed is None else parsed
    return max(ACCOUNT_COOLDOWN_MIN_SECONDS, min(seconds, ACCOUNT_COOLDOWN_MAX_SECONDS))


def failure_scope(status: int, detail: str) -> str:
    """Return the scope of a definitive refusal from its status and detail.

    ``detail`` is the already bounded and redacted output of ``_error_detail``:
    classification can neither leak a prompt/key nor read past the diagnostic
    budget.  A 4xx is always definitive (the provider answered and did not
    execute); only its scope is being derived here.
    """
    if status in STOP_FAILURE_STATUSES:
        return SCOPE_ACCOUNT
    if status in RATE_LIMIT_STATUSES:
        return SCOPE_RATE
    if status not in SWITCH_FAILURE_STATUSES:
        return SCOPE_UNCONFIRMED
    text = str(detail).lower()
    if status in (400, 422) and any(marker in text for marker in _PARAMETER_ERROR_MARKERS):
        return SCOPE_ENDPOINT
    if any(marker in text for marker in CONTENT_REFUSAL_MARKERS):
        return SCOPE_CONTENT
    if any(marker in text for marker in CREDENTIAL_REFUSAL_MARKERS):
        return SCOPE_ACCOUNT
    if is_upstream_channel_balance_refusal(status, detail):
        return SCOPE_ENDPOINT
    if any(marker in text for marker in ACCOUNT_REFUSAL_MARKERS):
        return SCOPE_ACCOUNT
    return SCOPE_ENDPOINT


def _is_sensitive_key_name(raw_key: str) -> bool:
    norm = raw_key.lower().replace("-", "_")
    if norm in _SENSITIVE_KEY_EXACT:
        return True
    return any(norm.endswith("_" + suffix) for suffix in _SENSITIVE_KEY_SUFFIXES)


def _scan_quoted_value_end(text: str, start: int) -> int | None:
    """Scan a quoted or JSON-escaped quoted string value in O(N) time without regex backtracking.

    Handles plain quotes (``"..."`` / ``'...'`` with ``\\"`` escapes) and multi-level
    JSON-escaped quotes (``\\"...\\"``, ``\\\\\\"...\\\\\\"``) using exact backslash-run
    parity for delimiter vs. escaped-inner-quote disambiguation.
    Returns the end offset right after the closing delimiter, or ``None`` if ``text[start:]``
    does not begin with a quote delimiter.
    """
    n = len(text)
    if start >= n:
        return None
    j = start
    while j < n and text[j] == "\\" and (j - start) < 7:
        j += 1
    if j >= n or text[j] not in ('"', "'"):
        return None
    k = j - start
    if (k + 1) & k != 0:
        return None
    quote = text[j]
    step = k + 1
    cycle = step * 2
    i = j + 1
    while i < n:
        ch = text[i]
        if ch in ("\r", "\n"):
            return i
        if ch == "\\":
            bs_start = i
            while i < n and text[i] == "\\":
                i += 1
            bs_count = i - bs_start
            if i < n and text[i] == quote:
                if bs_count % step != k:
                    # Outer enclosing quote delimiter; stop before it.
                    return bs_start
                if bs_count % cycle == k:
                    return i + 1
                i += 1
            continue
        if ch == quote:
            return i + 1 if k == 0 else i
        i += 1
    return n


def _redact_kv_pairs(text: str) -> str:
    """Linear O(N) redaction for sensitive key=value / header: value / JSON escaped pairs."""
    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        match = _KV_HEADER_START.search(text, pos)
        if match is None:
            out.append(text[pos:])
            break
        key_raw, sep = match.group(1), match.group(2)
        val_start = match.end()
        norm_key = key_raw.lower().replace("-", "_")
        if not _is_sensitive_key_name(key_raw) or val_start >= n:
            out.append(text[pos:val_start])
            pos = val_start
            continue
        quoted_end = _scan_quoted_value_end(text, val_start)
        if quoted_end is not None:
            out.append(text[pos:val_start])
            out.append("***")
            pos = quoted_end
            continue
        if norm_key in _AUTH_HEADER_KEYS:
            scheme_match = _AUTH_SCHEME_VALUE.match(text, val_start)
            if scheme_match is not None:
                scheme = scheme_match.group(1)
                if scheme.lower() in _DIAGNOSTIC_PROSE_WORDS:
                    out.append(text[pos:val_start])
                    pos = val_start
                    continue
                val_end = scheme_match.end()
                out.append(text[pos:val_start])
                out.append("***")
                pos = val_end
                continue
        if norm_key in _COOKIE_KEYS:
            cookie_match = _COOKIE_BARE_VALUE.match(text, val_start)
            if cookie_match is not None:
                out.append(text[pos:val_start])
                out.append("***")
                pos = cookie_match.end()
                continue
        bare_match = _BARE_SECRET_VALUE.match(text, val_start)
        if bare_match is None:
            out.append(text[pos:val_start])
            pos = val_start
            continue
        raw_val = bare_match.group(0)
        if sep == ":" and raw_val.rstrip(".,!?;:)]}").lower() in _DIAGNOSTIC_PROSE_WORDS:
            out.append(text[pos:bare_match.end()])
            pos = bare_match.end()
            continue
        out.append(text[pos:val_start])
        out.append("***")
        pos = bare_match.end()
    return "".join(out)


def _scan_bare_bearer_end(text: str, start: int) -> int:
    """Scan a bare Bearer token value in O(N), consuming embedded escaped quotes without crossing delimiters."""
    n = len(text)
    i = start
    while i < n:
        ch = text[i]
        if ch.isspace() or ch in ",;&}]":
            break
        if ch in ('"', "'"):
            break
        if ch == "\\":
            bs_start = i
            while i < n and text[i] == "\\":
                i += 1
            bs_count = i - bs_start
            if i < n and text[i] in ('"', "'"):
                next_idx = i + 1
                if bs_count == 1 and (
                    next_idx >= n
                    or text[next_idx].isspace()
                    or text[next_idx] in ",;:}])"
                ):
                    return bs_start
                i = next_idx
                continue
            continue
        i += 1
    return i


def _redact_bearer_tokens(text: str) -> str:
    """Linear O(N) redaction for standalone Bearer tokens including quoted/escaped payloads."""
    out: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        match = _BEARER_START.search(text, pos)
        if match is None:
            out.append(text[pos:])
            break
        val_start = match.end()
        quoted_end = _scan_quoted_value_end(text, val_start)
        if quoted_end is not None:
            out.append(text[pos:match.start()])
            out.append("Bearer ***")
            pos = quoted_end
            continue
        bare_end = _scan_bare_bearer_end(text, val_start)
        if bare_end > val_start:
            out.append(text[pos:match.start()])
            out.append("Bearer ***")
            pos = bare_end
            continue
        out.append(text[pos:val_start])
        pos = val_start
    return "".join(out)


def _redact(value: str, secrets) -> str:
    """Remove every configured secret, auth header, credential pair, bearer token, JWT and URL userinfo."""
    result = value
    for secret in secrets:
        if isinstance(secret, str) and len(secret) >= 4 and secret in result:
            result = result.replace(secret, "***")
    if "://" in result and "@" in result:
        result = _USERINFO.sub(r"\1***@", result)
    if "=" in result:
        result = _QUERY_KEY_PARAM.sub(r"\1***", result)
    if "=" in result or ":" in result:
        result = _redact_kv_pairs(result)
    if "bearer" in result.lower():
        result = _redact_bearer_tokens(result)
    return _GENERIC_SECRET_TOKEN.sub("***", result)


def _sanitize_log_detail(detail, secrets=(), *, max_chars: int = MAX_ERROR_DETAIL_CHARS) -> str:
    """Return a single-line, redacted, length-bounded error detail safe for logs."""
    if not isinstance(detail, str) or not detail.strip():
        return ""
    scan_budget = max(MAX_ERROR_BODY_BYTES, max_chars * 4)
    flattened = _flatten(detail[:scan_budget])
    cleaned = _flatten(_redact(flattened, secrets))
    if len(cleaned) > max_chars:
        return cleaned[: max(1, max_chars - 1)].rstrip() + "…"
    return cleaned


def _secrets(config, invocation):
    values = [config.get("api_key")]
    headers = config.get("custom_headers")
    if isinstance(headers, dict):
        values.extend(headers.values())
    values.extend((invocation.prompt, invocation.negative_prompt))
    nai_prompt = invocation.envelope.get("nai_prompt")
    if isinstance(nai_prompt, dict):
        values.extend((nai_prompt.get("positive"), nai_prompt.get("negative")))
    arguments = invocation.envelope.get("arguments")
    if isinstance(arguments, dict):
        values.append(arguments.get("prompt"))
        characters = arguments.get("characters")
        if isinstance(characters, list):
            values.extend(entry["prompt"].strip() for entry in characters
                          if isinstance(entry, dict) and isinstance(entry.get("prompt"), str))
    return tuple(sorted({value for value in values if isinstance(value, str) and len(value) >= 4},
                        key=len, reverse=True))


def _error_fields(raw: bytes) -> dict:
    """Whitelist the diagnostic fields of an error body, never the whole body."""
    try:
        payload = json.loads(raw.decode("utf-8", "strict"))
    except (ValueError, UnicodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    source = payload.get("error")
    if not isinstance(source, dict):
        base_resp = payload.get("base_resp")
        source = base_resp if isinstance(base_resp, dict) else payload
    names = {"code": ("code", "status_code"), "type": ("type",),
             "param": ("param",), "message": ("message", "msg", "status_msg", "error")}
    fields = {}
    for name, keys in names.items():
        for key in keys:
            value = source.get(key)
            if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
                fields[name] = str(value).strip()
                break
    return fields


def _error_detail(raw: bytes, secrets=()) -> str:
    """A single bounded, redacted line derived from at most one error body."""
    fields = _error_fields(raw)
    parts = [f"{name}={_flatten(fields[name])}" for name in ("code", "type", "param", "message")
             if fields.get(name)]
    if not parts:
        parts = [_flatten(raw.decode("utf-8", "replace"))]
    return _redact(" ".join(part for part in parts if part), secrets)[:MAX_ERROR_DETAIL_CHARS]


async def _error_body(response) -> bytes:
    """Read at most ``MAX_ERROR_BODY_BYTES`` of a rejection body."""
    raw = bytearray()
    try:
        async for chunk in response.content.iter_chunked(1024):
            raw.extend(chunk)
            if len(raw) >= MAX_ERROR_BODY_BYTES:
                break
    except Exception:  # a broken body must never replace the status diagnosis
        return bytes(raw[:MAX_ERROR_BODY_BYTES])
    return bytes(raw[:MAX_ERROR_BODY_BYTES])


def _header_value(response, name: str) -> str:
    headers = getattr(response, "headers", None)
    if headers is None:
        return ""
    value = headers.get(name)
    if value is not None:
        return str(value).strip()
    target = name.lower()
    if hasattr(headers, "items"):
        for key, item in headers.items():
            if str(key).lower() == target:
                return str(item).strip()
    return ""


def _retry_after(response) -> str:
    value = _header_value(response, "Retry-After")
    if not value:
        return ""
    if _RETRY_AFTER.fullmatch(value):
        return value
    parsed = _parse_retry_after_seconds(value)
    if parsed is not None:
        return str(int(math.ceil(parsed)))
    return ""


def _gateway_cooldown_seconds(retry_after: str = "") -> float:
    parsed = _parse_retry_after_seconds(retry_after)
    seconds = GATEWAY_COOLDOWN_DEFAULT_SECONDS if parsed is None else parsed
    return max(GATEWAY_COOLDOWN_MIN_SECONDS, min(seconds, GATEWAY_COOLDOWN_MAX_SECONDS))


def _is_gateway_html_error(status: int, content_type: str, raw: bytes) -> bool:
    """Return True when a 502/503/52x response is a reverse-proxy/CDN HTML gateway error."""
    if status not in GATEWAY_HTML_STATUSES:
        return False
    media_type = str(content_type or "").split(";", 1)[0].strip().lower()
    if media_type in {"application/json", "text/json"} or media_type.endswith("+json"):
        return False
    text = raw.decode("utf-8", "replace") if raw else ""
    stripped = text.lstrip("\ufeff \t\r\n")
    lowered = stripped.lower()
    if lowered.startswith(("{", "[")):
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            return False
    if media_type in {"text/html", "application/xhtml+xml"}:
        return True
    if lowered.startswith(("<!doctype html", "<html")):
        return True
    return (
        any(tag in lowered for tag in _GATEWAY_HTML_TAG_MARKERS)
        and any(marker in lowered for marker in _GATEWAY_HTML_PROXY_MARKERS)
    )


def _is_upstream_overload_error(status: int, detail: str) -> bool:
    """Return True when an HTTP 503 explicitly signals upstream overload / no-channel refusal."""
    if status not in UPSTREAM_OVERLOAD_STATUSES:
        return False
    lowered = str(detail or "").lower()
    if not lowered:
        return False
    return any(marker in lowered for marker in _UPSTREAM_OVERLOAD_MARKERS)


def _diagnostic(config, status: int, reason: str, detail: str, retry_after: str = "",
                scope: str = SCOPE_UNCONFIRMED) -> dict:
    return {"endpoint_id": str(config.get("id", "")), "status": status,
            "reason": reason, "detail": detail, "retry_after": retry_after,
            "scope": scope}


_SAFE_FAILURE_REASON_MAP = {
    "timeout": "timeout",
    "task_timeout": "timeout",
    "nai_generation_timed_out": "timeout",
    "gateway_unavailable": "gateway_unavailable",
    "connect_error": "connect_error",
    "upload_transport_error": "connect_error",
    "rate_limited": "rate_limited",
    "content_policy": "content_policy",
    "transport_error": "transport_error",
    "poll_transport_error": "transport_error",
    "download_transport_error": "transport_error",
    "server_error": "server_error",
    "nai_plugin_unavailable": "nai_plugin_unavailable",
}


def _is_timeout_diagnostic(diag: object) -> bool:
    """Return True when one diagnostic entry records a timeout failure."""
    if not isinstance(diag, dict):
        return False
    reason = str(diag.get("reason") or "").strip().lower()
    detail = str(diag.get("detail") or "").strip().lower()
    error_type = str(diag.get("error_type") or "").strip().lower()
    if reason in {"timeout", "task_timeout", "nai_generation_timed_out"}:
        return True
    if reason in {"transport_error", "poll_transport_error", "download_transport_error"}:
        return "timeout" in detail or "timeout" in error_type
    return "timeout" in error_type


def _is_timeout_failure(exc: BaseException) -> bool:
    """Return True when *exc* represents an upstream image timeout."""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return True
    if isinstance(exc.__cause__, (TimeoutError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, NativeImageError):
        if exc.code == "nai_generation_timed_out":
            return True
        if any(_is_timeout_diagnostic(item) for item in (exc.diagnostics or ())):
            return True
    return False


def safe_image_failure_reason(diagnostics, *, fallback_code: str = "") -> str:
    """Return a bounded, secret-free failure reason token derived from diagnostics."""
    items = [item for item in (diagnostics or ()) if isinstance(item, dict)]
    if fallback_code == "nai_generation_timed_out" or any(_is_timeout_diagnostic(item) for item in items):
        return "timeout"
    for item in reversed(items):
        scope = str(item.get("scope") or "").strip().lower()
        if scope == SCOPE_CONTENT:
            return "content_policy"
        if scope == SCOPE_RATE:
            return "rate_limited"
        if scope == SCOPE_ACCOUNT:
            return "account_rejected"
        reason = str(item.get("reason") or "").strip().lower()
        mapped = _SAFE_FAILURE_REASON_MAP.get(reason)
        if mapped:
            return mapped
    return str(fallback_code or "")


def _unconfirmed_image_response(config, *, status, content_type, raw, url, reason,
                                payload=None, entries=None):
    """Keep redacted structure evidence when a successful HTTP body has no usable image."""
    keys = []
    if isinstance(payload, dict):
        keys = sorted(str(key)[:64] for key in payload)[:8]
    entry_type = type(entries).__name__ if entries is not None else "missing"
    entry_count = len(entries) if isinstance(entries, list) else 0
    model = str(config.get("model") or "").replace("\r", "").replace("\n", "")[:80]
    content_type = str(content_type or "").replace("\r", "").replace("\n", "")[:96]
    try:
        path = urlsplit(url).path[:160]
    except (TypeError, ValueError):
        path = ""
    detail = (
        f"model={model} path={path} ct={content_type} len={len(raw)} "
        f"keys={json.dumps(keys, ensure_ascii=False)} entries_type={entry_type} entries_count={entry_count}"
    )
    return NativeImageError(
        "backend_result_unconfirmed",
        unconfirmed=True,
        diagnostics=(_diagnostic(config, int(status or 0), reason, detail),),
    )


def _decode_openai_image_b64(value):
    """Decode plain or data-URL base64 while allowing transport whitespace."""
    if not isinstance(value, str):
        raise ValueError("image base64 must be text")
    encoded = value.strip()
    if encoded[:5].lower() == "data:":
        header, separator, encoded = encoded.partition(",")
        if not separator or ";base64" not in header.lower():
            raise ValueError("image data URL is malformed")
    encoded = re.sub(r"\s+", "", encoded)
    if not encoded:
        raise ValueError("image base64 is empty")
    remainder = len(encoded) % 4
    if remainder in (2, 3) and "=" not in encoded:
        encoded += "=" * (4 - remainder)
    return base64.b64decode(encoded, validate=True)


def _backend_config(backend) -> dict:
    config = getattr(backend, "config", None)
    return config if isinstance(config, dict) else {}


class Rejected(NativeImageError):
    """A definitive refusal that the provider did not execute (so nothing billed).

    ``switchable`` says whether another configured endpoint may still accept the
    same request.  ``scope`` records *why*: an account/content refusal is
    global, while an endpoint-scoped refusal is local to this endpoint's key,
    model entitlement, payload limit or request schema.
    """

    def __init__(self, code: str = "backend_rejected", *, endpoint_id: str = "", status: int = 0,
                 reason: str = "", detail: str = "", retry_after: str = "", switchable: bool = True,
                 kind: str = REJECTED_UNAVAILABLE, scope: str = SCOPE_ENDPOINT,
                 submitted: bool | None = None, may_be_billed: bool | None = None,
                 failure_stage: str = "", retryable: bool | None = None):
        self.endpoint_id = endpoint_id
        self.status = status
        self.reason = reason
        self.detail = detail
        self.retry_after = retry_after
        self.switchable = bool(switchable)
        self.kind = kind
        self.scope = scope
        diagnostic = {"endpoint_id": endpoint_id, "status": status, "reason": reason,
                      "detail": detail, "retry_after": retry_after, "scope": scope}
        if isinstance(submitted, bool):
            diagnostic["submitted"] = submitted
        if isinstance(may_be_billed, bool):
            diagnostic["may_be_billed"] = may_be_billed
        if failure_stage:
            diagnostic["failure_stage"] = failure_stage
        if isinstance(retryable, bool):
            diagnostic["retryable"] = retryable
        super().__init__(code, diagnostics=(diagnostic,), unconfirmed=False)


def _is_response_format_rejection(failure: Rejected) -> bool:
    """Whether a definitive 400/422 refusal specifically rejects ``response_format``."""
    if failure.status not in {400, 422} or failure.scope != SCOPE_ENDPOINT:
        return False
    detail = str(failure.detail or "").lower()
    if "response_format" not in detail:
        return False
    return "param=response_format" in detail or any(
        marker in detail for marker in _RESPONSE_FORMAT_REJECT_MARKERS
    )


def _build_openai_request_kwargs(operation: str, platform: str, body: dict, references, *,
                                 mask_payload: tuple[bytes, bytes] | None = None) -> dict:
    if operation == "mask_edit":
        assert mask_payload is not None
        source_png, mask_rgba_png = mask_payload
        form = aiohttp.FormData()
        for key, value in body.items():
            form.add_field(key, str(value))
        form.add_field("image", source_png, filename="image.png", content_type="image/png")
        form.add_field("mask", mask_rgba_png, filename="mask.png", content_type="image/png")
        return {"data": form}
    if operation == "edit":
        if platform == XAI_PLATFORM:
            return {"json": body}
        if platform == DOUBAO_PLATFORM:
            body["image"] = [_reference_data_url(reference.data) for reference in references]
            return {"json": body}
        form = aiohttp.FormData()
        for key, value in body.items():
            form.add_field(key, str(value))
        field_name = "image" if len(references) == 1 else "image[]"
        for index, reference in enumerate(references, start=1):
            form.add_field(field_name, reference.data, filename=f"reference-{index}.png",
                           content_type="image/png")
        return {"data": form}
    return {"json": body}


def operation_url(base: str, operation: str, platform: str, *, minimax_h3: bool = False) -> str:
    """Return the final request URL without nesting a second operation path.

    An admin may paste a root address, a complete operation URL or a URL that
    carries provider query parameters (for example ``?api-version=``).  Only the
    path is rewritten, so a query is preserved and an address belonging to the
    other operation is replaced instead of appended.
    """
    parsed = urlsplit(base)
    path = parsed.path.rstrip("/")
    if platform == "bailian":
        for candidate in BAILIAN_KNOWN_SUFFIXES:
            if path.endswith(candidate):
                path = path[:-len(candidate)]
                break
        if path.endswith("/api/v1"):
            path = path[:-len("/api/v1")]
        return urlunsplit((parsed.scheme, parsed.netloc, path + BAILIAN_IMAGE_SUFFIX,
                           parsed.query, ""))
    if platform == "minimax":
        suffix = "/images/generations" if minimax_h3 else MINIMAX_IMAGE_SUFFIX
        known = (MINIMAX_IMAGE_SUFFIX, "/images/generations")
    elif platform in {DOUBAO_PLATFORM, MODELSCOPE_PLATFORM}:
        # Volcengine Ark Seedream accepts both text-to-image and reference-image
        # edits on /images/generations as JSON; ModelScope submits async tasks
        # to /images/generations as well.
        suffix = "/images/generations"
        known = OPENAI_IMAGE_SUFFIXES
    else:
        suffix = "/images/edits" if operation in {"edit", "mask_edit"} else "/images/generations"
        known = OPENAI_IMAGE_SUFFIXES
    for candidate in known:
        if path.endswith(candidate):
            path = path[:-len(candidate)]
            break
    if minimax_h3 and not path:
        path = "/v1"
    return urlunsplit((parsed.scheme, parsed.netloc, path + suffix, parsed.query, ""))


def modelscope_task_url(base: str, task_id: str) -> str:
    """Build ModelScope's async task status URL (``<base>/tasks/<task_id>``)."""
    parsed = urlsplit(base)
    path = parsed.path.rstrip("/")
    for candidate in OPENAI_IMAGE_SUFFIXES:
        if path.endswith(candidate):
            path = path[:-len(candidate)]
            break
    return urlunsplit((parsed.scheme, parsed.netloc, path + "/tasks/" + quote(str(task_id), safe=""),
                       parsed.query, ""))


def modelscope_image_body(
    config,
    prompt: str,
    negative_prompt: str = "",
    *,
    requested_ratio: str | None = None,
) -> dict:
    """Minimal ModelScope async image-generation payload."""
    payload = {"model": config.get("model", ""), "prompt": prompt}
    if isinstance(negative_prompt, str) and negative_prompt.strip():
        payload["negative_prompt"] = negative_prompt.strip()
    if requested_ratio:
        width, height = aspect_ratio_dimensions(
            requested_ratio,
            base_width=int(config.get("width", 1024) or 1024),
            base_height=int(config.get("height", 1024) or 1024),
        )
        payload["size"] = f"{width}x{height}"
    return payload


def modelscope_image_entries(payload: object) -> list:
    """Extract image URL / base64 entries from a ModelScope task or sync reply."""
    if not isinstance(payload, dict):
        return []
    entries = []
    for key in ("output_images", "images", "results", "data"):
        raw = payload.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw:
            if isinstance(item, str) and item.strip():
                entries.append({"url": item.strip()})
            elif isinstance(item, dict):
                url = item.get("url") or item.get("image")
                b64 = item.get("b64_json")
                if isinstance(b64, str) and b64:
                    entries.append({"b64_json": b64})
                elif isinstance(url, str) and url.strip():
                    entries.append({"url": url.strip()})
        if entries:
            return entries
    return entries


def _reference_data_url(raw: bytes) -> str:
    """Encode reference image bytes as a lowercase-MIME RFC 2397 data URL for Ark Seedream."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    elif raw.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    else:
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def bailian_image_body(
    config,
    prompt: str,
    negative_prompt: str = "",
    *,
    width: int | None = None,
    height: int | None = None,
) -> dict:
    """The DashScope multimodal image-generation request.

    Wan/Qwen image models use ``input.messages``/``parameters.size`` rather than
    the OpenAI Images shape.  ``size`` is the provider's ``WIDTH*HEIGHT`` string;
    the same body is accepted by the native multimodal endpoint.
    """
    resolved_width = int(width if width is not None else config.get("width", 1024))
    resolved_height = int(height if height is not None else config.get("height", 1024))
    payload = {
        "model": config.get("model", ""),
        "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]},
        "parameters": {"size": f"{resolved_width}*{resolved_height}", "n": 1, "watermark": False},
    }
    if isinstance(negative_prompt, str) and negative_prompt.strip():
        payload["input"]["negative_prompt"] = negative_prompt.strip()
    return payload


_LANDSCAPE_RATIOS = frozenset({"3:2", "4:3", "16:9"})
_PORTRAIT_RATIOS = frozenset({"2:3", "3:4", "9:16"})


def openai_aspect_size(config: dict, aspect_ratio: str) -> str:
    """Resolve one requested aspect ratio to a provider-compatible ``WxH`` size."""
    family = image_model_family(config.get("model", ""))
    if family == "gpt-image":
        if aspect_ratio in _LANDSCAPE_RATIOS:
            return "1536x1024"
        if aspect_ratio in _PORTRAIT_RATIOS:
            return "1024x1536"
        return "1024x1024"
    if family == "dall-e":
        if aspect_ratio in _LANDSCAPE_RATIOS:
            return "1792x1024"
        if aspect_ratio in _PORTRAIT_RATIOS:
            return "1024x1792"
        return "1024x1024"
    width, height = aspect_ratio_dimensions(
        aspect_ratio,
        base_width=int(config.get("width", 1024) or 1024),
        base_height=int(config.get("height", 1024) or 1024),
    )
    return f"{width}x{height}"


def minimax_h3_image_entries(payload, config, secrets):
    entries = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(entries, list):
        images = [item for item in entries if isinstance(item, dict) and "error" not in item
                  and (item.get("b64_json") or item.get("url"))]
        if images:
            return images
        # A single-image call with a per-image error was definitively rejected.
        if len(entries) == 1 and isinstance(entries[0], dict):
            error = entries[0].get("error")
            if isinstance(error, dict) and error.get("code"):
                detail = _error_detail(json.dumps({"error": error}).encode(), secrets)
                diagnostic = _diagnostic(config, 200, "image_failed", detail, scope=failure_scope(422, detail))
                raise NativeImageError("native_endpoint_rejected", unconfirmed=False, diagnostics=(diagnostic,))
    raise NativeImageError("backend_result_unconfirmed")


def bailian_image_entries(payload: dict) -> list:
    """Extract image URLs from DashScope's multimodal-generation response."""
    output = payload.get("output") if isinstance(payload, dict) else None
    if not isinstance(output, dict):
        return []
    entries = []
    for choice in output.get("choices") or []:
        message = choice.get("message") if isinstance(choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        for part in content or []:
            if isinstance(part, dict):
                url = part.get("image") or part.get("url")
                if isinstance(url, str) and url:
                    entries.append({"url": url})
    for result in output.get("results") or []:
        if isinstance(result, dict) and isinstance(result.get("url"), str) and result["url"]:
            entries.append({"url": result["url"]})
    return entries


def xai_aspect_ratio(width: int, height: int) -> str:
    """The provider-supported output ratio for a canvas, or ``""`` when exact."""
    divisor = math.gcd(width, height)
    ratio = f"{width // divisor}:{height // divisor}"
    return ratio if ratio in XAI_ASPECT_RATIOS else ""


def effective_platform(config):
    """The protocol that actually runs, including 7.1.x xAI compatibility.

    A saved ``openai`` endpoint pointing at ``api.x.ai`` predates the dedicated
    protocol; it keeps working because the host proves whose contract it is.
    Any other gateway keeps the platform the administrator selected.
    """
    platform = resolve_platform(config)
    if platform in OPENAI_COMPATIBLE_PLATFORMS and is_xai_image_host(config.get("base_url", "")):
        return XAI_PLATFORM
    if platform == "openai":
        parsed = urlsplit(str(config.get("base_url") or ""))
        host = (parsed.hostname or "").lower()
        # A 7.1.x endpoint saved as OpenAI against the DashScope root never
        # worked: Images API has no /images/generations there.  Route Wan/Qwen
        # models through the native multimodal endpoint instead.  An explicit
        # /compatible-mode/ path keeps the OpenAI contract.
        if (host == "dashscope.aliyuncs.com" or host.endswith(".dashscope.aliyuncs.com")) \
                and "/compatible-mode/" not in (parsed.path or "").lower():
            return "bailian"
        if (host == "volces.com" or host.endswith(".volces.com")
                or host == "volcengine.com" or host.endswith(".volcengine.com")):
            return DOUBAO_PLATFORM
        if host == "modelscope.cn" or host.endswith(".modelscope.cn"):
            return MODELSCOPE_PLATFORM
    return platform


def xai_ratio(config) -> str:
    """The output ratio for an endpoint: an explicit ratio, else the canvas."""
    ratio = config.get("ratio")
    if isinstance(ratio, str):
        text = ratio.strip()
        if text.lower() == "auto":
            return "auto"
        if text in XAI_ASPECT_RATIOS:
            return text
    width, height = config.get("width"), config.get("height")
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        return ""
    return xai_aspect_ratio(width, height)


def xai_resolution(size_label) -> str:
    """The optional Grok Imagine resolution carried by the endpoint's size label."""
    text = str(size_label or "").strip().lower()
    return text if text in XAI_RESOLUTIONS else ""


def xai_reference_limit(config) -> int:
    """The effective reference count: xAI accepts at most five edit references."""
    value = config.get("max_reference_images", XAI_MAX_REFERENCE_IMAGES)
    if type(value) is not int:
        value = XAI_MAX_REFERENCE_IMAGES
    return max(0, min(value, XAI_MAX_REFERENCE_IMAGES))


def xai_files_url(base: str, file_id: str = "") -> str:
    """The Files API URL derived from a root or complete images endpoint."""
    parsed = urlsplit(base)
    path = parsed.path.rstrip("/")
    for suffix in OPENAI_IMAGE_SUFFIXES:
        if path.endswith(suffix):
            path = path[:-len(suffix)]
            break
    path = path + XAI_FILES_SUFFIX + ("/" + file_id if file_id else "")
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def resolve_platform(config):
    platform = config.get("platform", "auto")
    if platform != "auto":
        return platform
    base = config.get("base_url", "").lower()
    model = config.get("model", "").lower()
    host = urlsplit(base).hostname or ""
    if host == "x.ai" or host.endswith(".x.ai"):
        return XAI_PLATFORM
    if uses_minimax_h3(config) or "minimax" in host or model in {"image-01", "image-01-live"}:
        return "minimax"
    if "openrouter.ai" in host:
        return "openrouter"
    if "agnes-ai.com" in host or model.startswith("agnes-image-"):
        return "agnes"
    if "sensenova.cn" in host or model.startswith("senova-"):
        return "sensenova"
    if "volces.com" in host or "volcengine" in host:
        return "doubao"
    if host == "dashscope.aliyuncs.com" or host.endswith(".dashscope.aliyuncs.com"):
        return "bailian"
    if host == "modelscope.cn" or host.endswith(".modelscope.cn"):
        return "modelscope"
    if host == "generativelanguage.googleapis.com":
        return "gemini"
    return "openai"


def _prompt_with_exclusions(prompt, negative_prompt):
    negative = str(negative_prompt or "").strip()
    if not negative:
        return prompt
    return prompt.rstrip() + "\nAvoid: " + negative


_REFERENCE_ROLE_INSTRUCTIONS = {
    "identity": (
        "character identity, fixed facial/hair appearance, and original art style, "
        "linework, and cel/shading texture only"
    ),
    "co_character": (
        "associated character identity only: preserve face, hair, eyes and build; "
        "use the clothing described in the prompt"
    ),
    "outfit": "clothing and outfit reference only",
    "pose": (
        "body pose, action, expression, and framing reference only; "
        "do not copy its art style, face, color palette, or thick outlines"
    ),
    "scene": "scene and environment reference only",
    "style": "visual style reference only",
    "background": "background reference only",
    "continuity": "visual continuity reference only",
    "edit_source": "source image to edit",
    "edit_mask": "edit mask only",
}
_CO_CHARACTER_LOCKED_OUTFIT_INSTRUCTION = (
    "associated character identity and fixed appearance including reference outfit"
)


def _prompt_with_reference_roles(prompt, references):
    """Bind each uploaded image to its role in the provider-visible prompt."""
    if len(references) < 2:
        return prompt
    instructions = []
    for reference in references:
        base = _REFERENCE_ROLE_INSTRUCTIONS.get(reference.role)
        if base is None:
            return prompt
        if (reference.role == "co_character"
                and getattr(reference, "outfit_lock", "") == "reference"):
            base = _CO_CHARACTER_LOCKED_OUTFIT_INSTRUCTION
        instructions.append(base)
    lines = []
    for index, (reference, role) in enumerate(zip(references, instructions), start=1):
        subject_label = str(getattr(reference, "subject_label", "") or "").strip()
        detail = f"{role}; subject: {subject_label}" if subject_label else role
        lines.append(f"image {index} = {reference.role} ({detail})")
    assignments = "\n".join(lines)
    return (
        "Reference images are uploaded in this exact order:\n" + assignments +
        "\nUse each uploaded image only for its assigned role. "
        "Do not replace an uploaded reference with a text-only description.\n"
        "User request:\n" + prompt
    )


def _supports_openai_mask_edit(config: dict, platform: str) -> bool:
    """Return True when an online endpoint supports OpenAI ``/v1/images/edits`` ``mask``."""
    if platform != "openai":
        return False
    max_refs = config.get("max_reference_images", MAX_REFERENCE_IMAGES)
    if type(max_refs) is not int or max_refs <= 0:
        return False
    explicit = config.get("supports_mask_edit")
    if explicit is False:
        return False
    if explicit is True:
        return True
    model = str(config.get("model", "") or "").strip()
    if image_model_family(model) == "gpt-image":
        return True
    base_name = model.rsplit("/", 1)[-1].casefold()
    return base_name.startswith(("dall-e-2", "dalle-2"))


def _openai_mask_png_bytes(source_bytes: bytes, mask_bytes: bytes) -> tuple[bytes, bytes]:
    """Convert V2 source + grayscale mask (255=edit, 0=keep) to OpenAI RGBA PNG (alpha=0 edit, 255 keep)."""
    try:
        from PIL import Image, ImageChops, ImageOps
    except ImportError as exc:
        raise NativeImageError("native_image_dependency_missing", unconfirmed=False) from exc
    try:
        source_img = Image.open(BytesIO(source_bytes))
        source_img.load()
        source_rgba = source_img.convert("RGBA")
    except (OSError, ValueError) as exc:
        raise NativeImageError("mask_source_invalid", unconfirmed=False) from exc
    try:
        mask_img = Image.open(BytesIO(mask_bytes))
        mask_img.load()
        if mask_img.mode == "RGB":
            red, green, blue = mask_img.split()
            if ImageChops.difference(red, green).getbbox() or ImageChops.difference(red, blue).getbbox():
                raise ValueError("RGB mask channels must agree")
            mask_l = red
        elif mask_img.mode == "L":
            mask_l = mask_img
        else:
            mask_l = mask_img.convert("L")
    except (OSError, ValueError) as exc:
        raise NativeImageError("edit_mask_invalid", unconfirmed=False) from exc
    if source_rgba.size != mask_l.size:
        raise NativeImageError("mask_dimension_mismatch", unconfirmed=False)
    low, high = mask_l.getextrema()
    if low != 0 or high == 0:
        raise NativeImageError("edit_mask_empty", unconfirmed=False)
    # V2 mask polarity: white (255) = edit, black (0) = preserve.
    # OpenAI /images/edits mask PNG: transparent (alpha=0) = edit, opaque (alpha=255) = preserve.
    alpha = ImageOps.invert(mask_l)
    mask_rgba = Image.new("RGBA", mask_l.size, (0, 0, 0, 255))
    mask_rgba.putalpha(alpha)
    src_buf = BytesIO()
    source_rgba.save(src_buf, format="PNG")
    mask_buf = BytesIO()
    mask_rgba.save(mask_buf, format="PNG")
    return src_buf.getvalue(), mask_buf.getvalue()


class OnlineImageBackend:
    def __init__(self, config, network=None):
        self.config = config
        self.network = network if isinstance(network, dict) else {}

    def _request_options(self, url):
        proxy = str(self.network.get("download_proxy", "") or "").strip()
        if proxy:
            return {"proxy": proxy}
        if self.network.get("use_environment_proxy"):
            host = urlsplit(url).hostname or ""
            if host and not proxy_bypass(host):
                proxies = getproxies()
                proxy = proxies.get(urlsplit(url).scheme) or proxies.get("all") or ""
                if proxy:
                    return {"proxy": proxy}
        return {}

    def _api_request_options(self, url):
        if self.network.get("proxy_api_requests") is True:
            return self._request_options(url)
        return {}

    @property
    def operations(self):
        config = self.config
        base = config.get("base_url", "").rstrip("/")
        parsed = urlsplit(base)
        if (config.get("enabled") is not True or not config.get("model")
                or parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.fragment):
            return ()
        platform = effective_platform(config)
        if platform == "minimax":
            return ("generate",)
        if platform == "bailian":
            return ("generate",)
        if platform == MODELSCOPE_PLATFORM:
            return ("generate",)
        if platform == XAI_PLATFORM:
            return (("generate", "edit") if xai_reference_limit(config) > 0 else ("generate",))
        if platform in OPENAI_COMPATIBLE_PLATFORMS:
            if config.get("max_reference_images", MAX_REFERENCE_IMAGES) > 0:
                if _supports_openai_mask_edit(config, platform):
                    return ("generate", "edit", "mask_edit")
                return ("generate", "edit")
            return ("generate",)
        return ()

    async def execute(self, invocation, references, before_dispatch):
        config = self.config
        base = config.get("base_url", "").rstrip("/")
        if not base or not config.get("model"):
            raise NativeImageError("native_endpoint_unconfigured", unconfirmed=False)
        platform = effective_platform(config)
        if invocation.operation == "mask_edit" and not _supports_openai_mask_edit(config, platform):
            raise NativeImageError("unsupported_image_operation", unconfirmed=False)
        if platform == "minimax" and invocation.operation != "generate":
            raise NativeImageError("unsupported_image_operation", unconfirmed=False)
        if platform in {"bailian", MODELSCOPE_PLATFORM} and invocation.operation != "generate":
            raise NativeImageError("unsupported_image_operation", unconfirmed=False)
        if platform not in OPENAI_COMPATIBLE_PLATFORMS and platform not in {
            "minimax", XAI_PLATFORM, "bailian", MODELSCOPE_PLATFORM,
        }:
            raise NativeImageError("unsupported_image_platform", unconfirmed=False)
        minimax_h3 = platform == "minimax" and uses_minimax_h3(config)
        url = operation_url(base, invocation.operation, platform, minimax_h3=minimax_h3)
        requested_ratio = invocation.parameters.get("aspect_ratio")
        if minimax_h3:
            body = {"model": config["model"], "n": 1, "response_format": "b64_json",
                    "prompt": _prompt_with_exclusions(invocation.prompt, invocation.negative_prompt)}
            ratio = requested_ratio or config.get("ratio")
            if ratio:
                # H3 defaults to 4K when only a ratio is provided. Use the
                # largest supported area within the saved canvas budget.
                pixels = config["width"] * config["height"]
                area = "1K"
                if pixels >= 4096**2:
                    area = "4K"
                elif pixels >= 2048**2:
                    area = "2K"
                body.update(aspect_ratio=ratio, area=area)
            else:
                body["size"] = f"{config['width']}x{config['height']}"
        elif platform == "bailian":
            if requested_ratio:
                bailian_w, bailian_h = aspect_ratio_dimensions(
                    requested_ratio,
                    base_width=int(config.get("width", 1024) or 1024),
                    base_height=int(config.get("height", 1024) or 1024),
                )
            else:
                bailian_w = bailian_h = None
            body = bailian_image_body(
                config,
                invocation.prompt,
                invocation.negative_prompt,
                width=bailian_w,
                height=bailian_h,
            )
            kwargs = {"json": body}
        elif platform == MODELSCOPE_PLATFORM:
            body = modelscope_image_body(
                config,
                invocation.prompt,
                invocation.negative_prompt,
                requested_ratio=requested_ratio,
            )
            kwargs = {"json": body}
        else:
            raw_size_label = str(config.get("size_label") or "").strip()
            size_label = raw_size_label.upper()
            model_family = image_model_family(config.get("model", ""))
            if platform == "agnes" and size_label in {"1K", "2K", "3K", "4K"}:
                size = size_label
            elif requested_ratio:
                size = openai_aspect_size(config, requested_ratio)
            elif platform == DOUBAO_PLATFORM and size_label in DOUBAO_SIZE_LABELS:
                size = size_label
            elif (platform in {"openai", "openrouter"}
                  and model_family != "dall-e"
                  and size_label == "AUTO"):
                size = "auto"
            elif (platform in {"openai", "openrouter"}
                  and model_family != "dall-e"
                  and not is_official_openai_image_host(base)
                  and size_label in {"1K", "2K", "3K", "4K"}):
                size = raw_size_label
            else:
                size = f"{config['width']}x{config['height']}"
            # The optional request fields follow the model's protocol.  The official
            # GPT Image family accepts no ``response_format`` and only
            # auto/low/medium/high quality; 7.0.7's stored ``standard`` is a legacy
            # default there, while a dall-e endpoint keeps an explicit standard/hd.
            accepted = accepted_request_fields(platform, config.get("model", ""),
                                               quality=config.get("quality", ""),
                                               response_format=config.get("response_format", ""),
                                               base_url=config.get("base_url", ""))
            prompt_with_exclusions = _prompt_with_exclusions(invocation.prompt, invocation.negative_prompt)
            request_prompt = (_prompt_with_reference_roles(prompt_with_exclusions, references)
                              if invocation.operation == "edit" else prompt_with_exclusions)
            body = {"model": config["model"], "prompt": request_prompt}
            if platform != DOUBAO_PLATFORM:
                body["n"] = 1
            if platform == XAI_PLATFORM:
                # Grok Imagine rejects OpenAI's ``size`` field.  Generation takes a
                # native ``aspect_ratio``/``resolution`` pair; an edit keeps the
                # source image's framing unless an explicit aspect_ratio was requested.
                if invocation.operation == "generate":
                    aspect_ratio = requested_ratio or xai_ratio(config)
                    if aspect_ratio:
                        body["aspect_ratio"] = aspect_ratio
                    resolution = xai_resolution(config.get("size_label"))
                    if resolution:
                        body["resolution"] = resolution
                elif requested_ratio:
                    body["aspect_ratio"] = requested_ratio
            else:
                body["size"] = size
            if accepted["response_format"]:
                body["response_format"] = accepted["response_format"]
            if platform == "minimax":
                if requested_ratio:
                    ratio = requested_ratio
                else:
                    divisor = math.gcd(config["width"], config["height"])
                    ratio = config.get("ratio") or f"{config['width'] // divisor}:{config['height'] // divisor}"
                body = {"model": config["model"], "prompt": prompt_with_exclusions,
                        "n": 1, "aspect_ratio": ratio,
                        "response_format": "base64"}
            elif accepted["quality"]:
                body["quality"] = accepted["quality"]
            kwargs = None
        mask_payload = None
        if invocation.operation == "mask_edit":
            sources = [ref for ref in references if getattr(ref, "role", "") == "edit_source"]
            masks = [ref for ref in references if getattr(ref, "role", "") == "edit_mask"]
            if len(sources) != 1 or len(masks) != 1:
                raise NativeImageError("mask_references_unavailable", unconfirmed=False)
            mask_payload = _openai_mask_png_bytes(sources[0].data, masks[0].data)
            kwargs = _build_openai_request_kwargs(
                invocation.operation, platform, body, references, mask_payload=mask_payload,
            )
        elif invocation.operation == "edit":
            max_reference_images = (xai_reference_limit(config) if platform == XAI_PLATFORM
                                    else config.get("max_reference_images", MAX_REFERENCE_IMAGES))
            if (type(max_reference_images) is not int or max_reference_images < 1
                    or len(references) > max_reference_images):
                # Per-endpoint configuration, rejected before any I/O: nothing was
                # sent, but another endpoint may accept this many references.
                ext_meta = (
                    {"submitted": False, "may_be_billed": False,
                     "failure_stage": "prepare", "retryable": False}
                    if invocation.envelope.get("extension_request") else {}
                )
                raise Rejected("backend_request_invalid", endpoint_id=str(config.get("id", "")),
                               reason="reference_limit",
                               detail=f"max={max_reference_images} provided={len(references)}",
                               switchable=True, kind=REJECTED_REQUEST, scope=SCOPE_ENDPOINT, **ext_meta)
            kwargs = _build_openai_request_kwargs(invocation.operation, platform, body, references)
        else:
            kwargs = {"json":body}
        headers = ({"Authorization": "Bearer " + config["api_key"]}
                   if config.get("api_key") else {})
        custom_headers = config.get("custom_headers")
        if isinstance(custom_headers, dict):
            headers.update(custom_headers)
        submit_headers = dict(headers)
        if platform == MODELSCOPE_PLATFORM:
            submit_headers["X-ModelScope-Async-Mode"] = "true"
        secrets = _secrets(config, invocation)
        timeout = aiohttp.ClientTimeout(total=endpoint_timeout_seconds(config))
        extra_receipt = {}
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            uploaded = ()
            request_started = False
            response_received = False
            extension_request = bool(invocation.envelope.get("extension_request"))
            try:
                if platform == XAI_PLATFORM and invocation.operation == "edit":
                    # Upload every reference to xAI's Files API first; the edit
                    # request itself carries only the returned ids.
                    await checked(getattr(before_dispatch, "read", before_dispatch))
                    uploaded = await self._xai_upload(
                        session, references, headers, secrets, extension_request=extension_request,
                    )
                    if len(uploaded) == 1:
                        body["image"] = {"file_id": uploaded[0]}
                    else:
                        body["images"] = [{"file_id": file_id} for file_id in uploaded]
                await checked(before_dispatch)
                from ..image_prompt_capture import write_submission
                if platform == "bailian":
                    final_prompts = {key: body["input"].get(key) for key in ("messages", "negative_prompt")
                                     if key in body.get("input", {})}
                    parameters = dict(body.get("parameters", {}))
                else:
                    final_prompts = {"prompt": body.get("prompt", "")}
                    parameters = {key: body[key] for key in
                                  ("size", "quality", "aspect_ratio", "area", "resolution", "n") if key in body}
                write_submission("online:" + platform, final_prompts, model=config.get("model", ""),
                                 parameters=parameters, reference_roles=[ref.role for ref in references],
                                 boundary="http_request_body")
                request_started = True
                can_strip_response_format = (
                    platform in {"openai", "openrouter"}
                    and image_model_family(config.get("model", "")) == "gpt-image"
                    and isinstance(body, dict)
                    and bool(body.get("response_format"))
                )
                retried_without_response_format = False
                while True:
                    response_received = False
                    async with session.post(url, headers=submit_headers, allow_redirects=False,
                                            **self._api_request_options(url), **kwargs) as response:
                        response_received = True
                        if response.status >= 300:
                            failure = await self._failure(response, secrets, extension_request=extension_request)
                            if (can_strip_response_format and not retried_without_response_format
                                    and isinstance(failure, Rejected)
                                    and _is_response_format_rejection(failure)):
                                # OpenAI-strict relays reject ``response_format`` on
                                # ``gpt-image-*`` with 400/422 (definitive, unbilled).
                                # Retry once without ``response_format`` while preserving
                                # explicit opt-in for compatible gateways that accept it.
                                retried_without_response_format = True
                                body.pop("response_format", None)
                                kwargs = _build_openai_request_kwargs(
                                    invocation.operation, platform, body, references,
                                    mask_payload=mask_payload,
                                )
                                await checked(before_dispatch)
                                continue
                            if minimax_h3 and isinstance(failure, Rejected):
                                # Never automatically resubmit an H3 generation.
                                failure.switchable = False
                            raise failure
                        raw = await self._read(response)
                        break
            except NativeImageError:
                raise
            except (aiohttp.ClientConnectorError, aiohttp.ClientProxyConnectionError,
                    aiohttp.ClientConnectorSSLError) as exc:
                if response_received:
                    raise NativeImageError(
                        "backend_result_unconfirmed", unconfirmed=True,
                        diagnostics=(_diagnostic(config, 0, "transport_error", type(exc).__name__),)) from exc
                reason = ("upload_transport_error"
                          if platform == XAI_PLATFORM and invocation.operation == "edit" and not request_started
                          else "connect_error")
                raise Rejected(
                    "native_endpoint_rejected",
                    endpoint_id=str(config.get("id", "")),
                    reason=reason,
                    detail=type(exc).__name__,
                    switchable=True,
                    kind=REJECTED_UNAVAILABLE,
                    scope=SCOPE_ENDPOINT,
                    submitted=False,
                    may_be_billed=False,
                    failure_stage="connect",
                    retryable=True,
                ) from exc
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                if platform == XAI_PLATFORM and invocation.operation == "edit" and not request_started:
                    ext_meta = (
                        {"submitted": False, "may_be_billed": False,
                         "failure_stage": "submit", "retryable": True}
                        if extension_request else {}
                    )
                    raise Rejected("native_endpoint_rejected", endpoint_id=str(config.get("id", "")),
                                   reason="upload_transport_error", detail=type(exc).__name__,
                                   switchable=True, kind=REJECTED_UNAVAILABLE,
                                   scope=SCOPE_ENDPOINT, **ext_meta) from exc
                # The fence is already crossed: the provider may have accepted the
                # request even though no response reached us.  Never retried.
                raise NativeImageError(
                    "backend_result_unconfirmed", unconfirmed=True,
                    diagnostics=(_diagnostic(config, 0, "transport_error", type(exc).__name__),)) from exc
            finally:
                if uploaded:
                    await self._xai_release(session, uploaded, headers)
            compatible_gateway = platform in OPENAI_COMPATIBLE_PLATFORMS or platform == XAI_PLATFORM
            try:
                payload = _parse_compatible_image_payload(raw) if compatible_gateway else json.loads(raw)
            except (ValueError, UnicodeError) as exc:
                raise _unconfirmed_image_response(
                    config,
                    status=response.status,
                    content_type=getattr(response, "headers", {}).get("Content-Type", ""),
                    raw=raw,
                    url=url,
                    reason="unparsable_body",
                ) from exc
            if minimax_h3:
                entries = minimax_h3_image_entries(payload, config, secrets)
            elif platform == "bailian":
                entries = bailian_image_entries(payload)
            elif platform == MODELSCOPE_PLATFORM:
                task_id = payload.get("task_id") if isinstance(payload, dict) else None
                if isinstance(task_id, str) and task_id.strip():
                    entries, extra_receipt = await self._poll_modelscope_task(
                        session, base, task_id.strip(), headers, secrets, before_dispatch,
                    )
                else:
                    entries = modelscope_image_entries(payload)
            else:
                entries = payload.get("data", []) if isinstance(payload, dict) else []
                if compatible_gateway:
                    if not _may_have_image_result(payload):
                        entries = []
                    else:
                        image_entry = _compatible_image_entry(payload)
                        if image_entry is not None:
                            entries = [image_entry]
                        elif isinstance(entries, list):
                            entries = [entry for entry in entries if _may_have_image_result(entry)]
            if isinstance(entries, dict):
                entries = [{"b64_json":item} for item in entries.get("image_base64", [])] or [
                    {"url":item} for item in entries.get("image_urls", [])]
            if not isinstance(entries, list) or not entries:
                raise _unconfirmed_image_response(
                    config,
                    status=response.status,
                    content_type=getattr(response, "headers", {}).get("Content-Type", ""),
                    raw=raw,
                    url=url,
                    reason="image_entries_missing",
                    payload=payload,
                    entries=entries,
                )
            entry = entries[0]
            if not isinstance(entry, dict):
                raise _unconfirmed_image_response(
                    config,
                    status=response.status,
                    content_type=getattr(response, "headers", {}).get("Content-Type", ""),
                    raw=raw,
                    url=url,
                    reason="image_entry_invalid",
                    payload=payload,
                    entries=entries,
                )
            if entry.get("b64_json"):
                try:
                    image = _decode_openai_image_b64(entry["b64_json"])
                except (TypeError, ValueError) as exc:
                    raise _unconfirmed_image_response(
                        config,
                        status=response.status,
                        content_type=getattr(response, "headers", {}).get("Content-Type", ""),
                        raw=raw,
                        url=url,
                        reason="invalid_base64",
                        payload=payload,
                        entries=entries,
                    ) from exc
            elif entry.get("url"):
                image = await self._download_remote_image(session, entry["url"], before_dispatch)
            else:
                raise _unconfirmed_image_response(
                    config,
                    status=response.status,
                    content_type=getattr(response, "headers", {}).get("Content-Type", ""),
                    raw=raw,
                    url=url,
                    reason="image_entry_missing_data",
                    payload=payload,
                    entries=entries,
                )
            if platform == "bailian":
                saved_prompt = invocation.outfit_prompt_receipt(
                    invocation.prompt, body["input"].get("negative_prompt", ""))
            elif platform == MODELSCOPE_PLATFORM:
                saved_prompt = invocation.outfit_prompt_receipt(
                    body["prompt"], body.get("negative_prompt", ""))
            else:
                saved_prompt = invocation.outfit_prompt_receipt(body["prompt"], "")
            return BackendResult((image,), receipt={"backend":"online_api", "endpoint_id":config["id"],
                                                   "model":config["model"], "response_received":True,
                                                   **extra_receipt, **saved_prompt})

    async def _poll_modelscope_task(self, session, base: str, task_id: str, base_headers: dict,
                                    secrets, before_dispatch) -> tuple[list, dict]:
        """Poll ModelScope's async image task endpoint until completion or timeout."""
        config = self.config
        task_url = modelscope_task_url(base, task_id)
        poll_headers = {**base_headers, "X-ModelScope-Task-Type": MODELSCOPE_TASK_TYPE}
        raw_interval = config.get("poll_interval_seconds", MODELSCOPE_DEFAULT_POLL_INTERVAL_SECONDS)
        if isinstance(raw_interval, bool) or not isinstance(raw_interval, (int, float)) or raw_interval <= 0:
            poll_interval: int | float = MODELSCOPE_DEFAULT_POLL_INTERVAL_SECONDS
        else:
            poll_interval = raw_interval
        timeout_seconds = config.get("timeout_seconds", 180)
        budget = float(timeout_seconds) if isinstance(timeout_seconds, (int, float)) and timeout_seconds > 0 else 180.0
        deadline = time.monotonic() + max(5.0, budget)
        read_guard = getattr(before_dispatch, "read", before_dispatch)
        while True:
            await checked(read_guard)
            try:
                async with session.get(
                    task_url,
                    headers=poll_headers,
                    allow_redirects=False,
                    **self._request_options(task_url),
                ) as response:
                    if response.status >= 300:
                        failure = await self._failure(response, secrets)
                        raise NativeImageError(
                            "backend_result_unconfirmed",
                            unconfirmed=True,
                            diagnostics=getattr(failure, "diagnostics", ()),
                        )
                    task_raw = await self._read(response)
            except NativeImageError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                raise NativeImageError(
                    "backend_result_unconfirmed",
                    unconfirmed=True,
                    diagnostics=(_diagnostic(config, 0, "poll_transport_error", type(exc).__name__),),
                ) from exc
            try:
                task_payload = json.loads(task_raw)
            except (ValueError, UnicodeError) as exc:
                raise NativeImageError("backend_result_unconfirmed", unconfirmed=True) from exc
            if not isinstance(task_payload, dict):
                raise NativeImageError("backend_result_unconfirmed", unconfirmed=True)
            task_status = str(task_payload.get("task_status") or task_payload.get("status") or "").strip().upper()
            if task_status in MODELSCOPE_SUCCESS_STATUSES:
                entries = modelscope_image_entries(task_payload)
                if not entries:
                    raise NativeImageError("backend_result_unconfirmed", unconfirmed=True)
                return entries, {"task_id": task_id, "task_status": task_status}
            if task_status in MODELSCOPE_FAILURE_STATUSES:
                detail = _error_detail(task_raw, secrets)
                raise NativeImageError(
                    "backend_result_failed",
                    unconfirmed=False,
                    diagnostics=(_diagnostic(config, 200, "task_failed", detail, scope=SCOPE_ENDPOINT),),
                )
            if task_status not in MODELSCOPE_PENDING_STATUSES:
                raise NativeImageError(
                    "backend_result_unconfirmed",
                    unconfirmed=True,
                    diagnostics=(_diagnostic(config, 200, "task_status_unknown", _flatten(task_status)[:64]),),
                )
            if time.monotonic() >= deadline:
                raise NativeImageError(
                    "backend_result_unconfirmed",
                    unconfirmed=True,
                    diagnostics=(_diagnostic(config, 0, "task_timeout", f"task_id={task_id}"),),
                )
            await asyncio.sleep(poll_interval)

    _DOWNLOAD_RETRY_DELAYS = (0.3, 0.9)
    _DOWNLOAD_RETRY_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 520, 521, 522, 524})
    _DOWNLOAD_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
    _DOWNLOAD_MAX_REDIRECTS = 2

    @staticmethod
    def _is_blocked_redirect_host(hostname: str) -> bool:
        host = (hostname or "").strip().lower().rstrip(".")
        if not host or host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
            return True
        try:
            addr = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            return False
        return (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        )

    async def _download_remote_image(self, session, url: str, before_dispatch) -> bytes:
        """Idempotently download a paid remote image URL with bounded retries and safe HTTPS redirects."""
        try:
            remote = urlsplit(url)
        except (TypeError, ValueError, AttributeError) as error:
            raise NativeImageError("backend_image_url_invalid") from error
        if remote.scheme not in {"http", "https"} or not remote.hostname or remote.username or remote.password:
            raise NativeImageError("backend_image_url_invalid")
        delays = tuple(self._DOWNLOAD_RETRY_DELAYS)
        read_guard = getattr(before_dispatch, "read", before_dispatch)
        last_diag = None
        for attempt in range(len(delays) + 1):
            current_url = url
            try:
                for hop in range(self._DOWNLOAD_MAX_REDIRECTS + 1):
                    await checked(read_guard)
                    async with session.get(
                        current_url,
                        allow_redirects=False,
                        **self._request_options(current_url),
                    ) as response:
                        status = int(response.status)
                        if status == 200:
                            return await self._read(response)
                        if status in self._DOWNLOAD_REDIRECT_STATUSES:
                            location = response.headers.get("Location") or response.headers.get("location")
                            if not location or hop >= self._DOWNLOAD_MAX_REDIRECTS:
                                last_diag = _diagnostic(self.config, status, "download_redirect_failed", f"hop={hop}")
                                raise NativeImageError("backend_result_unconfirmed", diagnostics=(last_diag,))
                            src_parts = urlsplit(current_url)
                            next_url = urljoin(current_url, location.strip())
                            dst_parts = urlsplit(next_url)
                            if (
                                src_parts.scheme != "https"
                                or dst_parts.scheme != "https"
                                or not dst_parts.hostname
                                or dst_parts.username
                                or dst_parts.password
                                or self._is_blocked_redirect_host(dst_parts.hostname)
                            ):
                                raise NativeImageError("backend_image_url_invalid")
                            current_url = next_url
                            continue
                        last_diag = _diagnostic(self.config, status, "download_http_error", f"status={status}")
                        if status in self._DOWNLOAD_RETRY_STATUSES and attempt < len(delays):
                            break
                        raise NativeImageError("backend_result_unconfirmed", diagnostics=(last_diag,))
            except NativeImageError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_diag = _diagnostic(self.config, 0, "download_transport_error", type(exc).__name__)
                if attempt >= len(delays):
                    raise NativeImageError("backend_result_unconfirmed", diagnostics=(last_diag,)) from exc
            if attempt < len(delays):
                delay = delays[attempt]
                if delay > 0:
                    await asyncio.sleep(delay)
        raise NativeImageError("backend_result_unconfirmed", diagnostics=(last_diag,) if last_diag else ())

    async def _failure(self, response, secrets, *, extension_request: bool = False):
        """Classify one response into a definitive refusal or an unconfirmed one."""
        config = self.config
        status = int(response.status)
        reason = FAILURE_REASONS.get(status, "server_error" if status >= 500 else "unexpected_status")
        raw = await _error_body(response)
        detail = _error_detail(raw, secrets)
        retry_after = _retry_after(response)
        endpoint_id = str(config.get("id", ""))
        content_type = _header_value(response, "Content-Type")
        if _is_gateway_html_error(status, content_type, raw) or _is_upstream_overload_error(status, detail):
            return Rejected(
                "native_endpoint_rejected",
                endpoint_id=endpoint_id,
                status=status,
                reason="gateway_unavailable",
                detail=detail,
                retry_after=retry_after,
                switchable=True,
                kind=REJECTED_UNAVAILABLE,
                scope=SCOPE_ENDPOINT,
                submitted=False,
                may_be_billed=False,
                failure_stage="response",
                retryable=True,
            )
        scope = failure_scope(status, detail)
        if is_billing_quota_refusal(status, detail) and status != 402:
            reason = "insufficient_balance"
        ext_meta = (
            {"submitted": False, "may_be_billed": False, "failure_stage": "response"}
            if extension_request else {}
        )
        if scope == SCOPE_RATE:
            return Rejected("backend_rate_limited", endpoint_id=endpoint_id, status=status,
                            reason=reason, detail=detail, retry_after=retry_after,
                            switchable=True, kind=REJECTED_RATE, scope=SCOPE_RATE,
                            **({**ext_meta, "retryable": True} if extension_request else {}))
        if scope in {SCOPE_ACCOUNT, SCOPE_CONTENT}:
            # A credential/account/content refusal is global to this deployment
            # even when a provider reported it as 400/403/422; repeating the same
            # body or the same key against every endpoint cannot help.
            return Rejected("native_endpoint_rejected", endpoint_id=endpoint_id, status=status,
                            reason=reason, detail=detail, retry_after=retry_after,
                            switchable=False, kind=REJECTED_STOP, scope=scope,
                            **({**ext_meta, "retryable": False} if extension_request else {}))
        if scope == SCOPE_ENDPOINT:
            # Endpoint-scoped refusal: another endpoint owns a different key,
            # model entitlement, payload limit and request schema.  No request
            # executed, so trying the next endpoint cannot double-bill.
            kind = REJECTED_UNAVAILABLE if status in {404, 405} else REJECTED_ENDPOINT
            return Rejected("native_endpoint_rejected", endpoint_id=endpoint_id, status=status,
                            reason=reason, detail=detail, retry_after=retry_after,
                            switchable=True, kind=kind, scope=SCOPE_ENDPOINT,
                            **({**ext_meta, "retryable": False} if extension_request else {}))
        # 408/409/5xx and anything unexpected may already have been executed.
        return NativeImageError(
            "backend_result_unconfirmed", unconfirmed=True,
            diagnostics=(_diagnostic(config, status, reason, detail, retry_after),))

    @staticmethod
    async def _read(response):
        raw = bytearray()
        async for chunk in response.content.iter_chunked(65536):
            raw.extend(chunk)
            if len(raw) > 32 * 1024 * 1024:
                raise NativeImageError("backend_response_too_large")
        return bytes(raw)

    def _xai_files_url(self, file_id=""):
        return xai_files_url(str(self.config.get("base_url", "")).rstrip("/"), file_id)

    async def _xai_upload(self, session, references, headers, secrets, *, extension_request: bool = False):
        """Upload edit references to xAI's Files API and return their file ids.

        Grok Imagine edits reference images either by URL or by Files API id and
        reject multipart edit bodies, while this plugin holds the references as
        bytes.  Uploading them first keeps the edit request JSON-only.
        """
        uploaded = []
        url = self._xai_files_url()
        try:
            for index, reference in enumerate(references, start=1):
                form = aiohttp.FormData()
                form.add_field("file", reference.data, filename=f"reference-{index}.png",
                               content_type="image/png")
                async with session.post(url, headers=headers, data=form, allow_redirects=False,
                                        **self._api_request_options(url)) as response:
                    if response.status >= 300:
                        failure = await self._failure(response, secrets, extension_request=extension_request)
                        if isinstance(failure, Rejected):
                            raise failure
                        # A Files API failure cannot have generated an image,
                        # even when the upload response itself is uncertain.
                        diagnostic = failure.diagnostics[0]
                        ext_meta = (
                            {"submitted": False, "may_be_billed": False,
                             "failure_stage": "submit", "retryable": True}
                            if extension_request else {}
                        )
                        raise Rejected("native_endpoint_rejected", endpoint_id=str(self.config.get("id", "")),
                                       status=response.status, reason="upload_unavailable",
                                       detail=diagnostic.get("detail", ""), switchable=True,
                                       kind=REJECTED_UNAVAILABLE, scope=SCOPE_ENDPOINT, **ext_meta)
                    raw = await self._read(response)
                try:
                    payload = json.loads(raw)
                except (ValueError, UnicodeError) as exc:
                    raise NativeImageError("backend_result_unconfirmed") from exc
                file_id = payload.get("id") if isinstance(payload, dict) else None
                if not isinstance(file_id, str) or not file_id.startswith("file_"):
                    raise NativeImageError("backend_result_unconfirmed")
                uploaded.append(file_id)
        except BaseException:
            await self._xai_release(session, uploaded, headers)
            raise
        return tuple(uploaded)

    async def _xai_release(self, session, file_ids, headers):
        """Best-effort deletion of uploaded references; never masks the result."""
        for file_id in file_ids:
            try:
                url = self._xai_files_url(file_id)
                async with session.delete(url, headers=headers, allow_redirects=False,
                                          **self._api_request_options(url)) as response:
                    reader = getattr(response, "read", None)
                    if callable(reader):
                        await reader()
            except Exception:
                continue


def _flatten_characters_for_fallback(prompt: str, characters) -> str:
    """Merge NAI multi-character slot descriptions into the base prompt for non-NAI backends."""
    base = prompt.strip() if isinstance(prompt, str) else ""
    if not isinstance(characters, (list, tuple)) or not characters:
        return prompt if isinstance(prompt, str) else ""
    segments: list[str] = []
    for entry in characters:
        if not isinstance(entry, dict):
            continue
        raw_desc = entry.get("prompt")
        if not isinstance(raw_desc, str):
            continue
        desc = raw_desc.strip()
        if not desc:
            continue
        raw_x = entry.get("x", 0.5)
        if type(raw_x) in (int, float) and math.isfinite(float(raw_x)):
            pos_x = float(raw_x)
        else:
            pos_x = 0.5
        lowered = desc.casefold()
        if pos_x < 0.38 and "on the left" not in lowered:
            desc = f"{desc}, on the left"
        elif pos_x > 0.62 and "on the right" not in lowered:
            desc = f"{desc}, on the right"
        segments.append(desc)
    if not segments:
        return prompt if isinstance(prompt, str) else ""
    joined = "; ".join(segments)
    if not base:
        return joined
    return f"{base.rstrip(' ,，;；.')}; {joined}"


class OutputRoutingBackend:
    def __init__(self, settings, directory, *, context=None):
        self.config = json.loads(json.dumps(settings))
        self.backend = settings["backend"]
        self.directory = Path(directory)
        self.context = context
        self.revision = fingerprint(settings)
        self._closed = False
        self._comfyui_unloaders: dict[str, ComfyUIIdleUnloader] = {}
        self._comfyui_object_info_caches: dict[str, ObjectInfoCache] = {}
        self._comfyui_ws_results: dict[str, dict] = {}
        self._gateway_cooldowns: dict[str, float] = {}
        self._account_cooldowns: dict[tuple[str, ...], float] = {}

    @staticmethod
    def _endpoint_cooldown_key(route_id: str, backend) -> str:
        endpoint_id = str(_backend_config(backend).get("id") or "").strip()
        if endpoint_id:
            return endpoint_id
        if isinstance(route_id, str) and route_id.startswith("online:"):
            return route_id[7:].strip()
        return ""

    def _is_gateway_cooled_down(self, endpoint_id: str, *, now: float | None = None) -> bool:
        if not endpoint_id:
            return False
        expiry = self._gateway_cooldowns.get(endpoint_id)
        if expiry is None:
            return False
        current = time.monotonic() if now is None else now
        if current >= expiry:
            self._gateway_cooldowns.pop(endpoint_id, None)
            return False
        return True

    def _record_gateway_cooldown(self, endpoint_id: str, retry_after: str = "") -> float | None:
        key = str(endpoint_id or "").strip()
        if not key:
            return None
        duration = _gateway_cooldown_seconds(retry_after)
        self._gateway_cooldowns[key] = time.monotonic() + duration
        logger.warning(
            "[CompanionV2][image] endpoint gateway cooldown active endpoint_id=%s seconds=%d",
            key,
            int(duration),
        )
        return duration

    def _is_account_cooled_down(self, account: tuple[str, ...], *, now: float | None = None) -> bool:
        if not account:
            return False
        expiry = self._account_cooldowns.get(account)
        if expiry is None:
            return False
        current = time.monotonic() if now is None else now
        if current >= expiry:
            self._account_cooldowns.pop(account, None)
            return False
        return True

    def _record_account_cooldown(
        self,
        endpoint_id: str,
        retry_after: str = "",
        *,
        reason: str = "insufficient_balance",
        account: tuple[str, ...] | None = None,
    ) -> float | None:
        key = str(endpoint_id or "").strip()
        if not key and not account:
            return None
        duration = _account_cooldown_seconds(retry_after)
        expiry = time.monotonic() + duration
        if key:
            self._gateway_cooldowns[key] = expiry
        if account:
            self._account_cooldowns[account] = expiry
        logger.warning(
            "[CompanionV2][image] endpoint billing/quota cooldown active endpoint_id=%s scope=%s reason=%s seconds=%d",
            key,
            SCOPE_ACCOUNT if account else SCOPE_ENDPOINT,
            reason or "insufficient_balance",
            int(duration),
        )
        return duration

    def _clear_gateway_cooldown(self, endpoint_id: str) -> None:
        key = str(endpoint_id or "").strip()
        if key:
            self._gateway_cooldowns.pop(key, None)

    def _clear_account_cooldown(self, account: tuple[str, ...]) -> None:
        if account:
            self._account_cooldowns.pop(account, None)

    def _comfyui_object_info_cache(self, comfy_config: dict) -> ObjectInfoCache | None:
        if not isinstance(comfy_config, dict):
            return None
        base_url = str(comfy_config.get("base_url") or "").strip().rstrip("/")
        if not base_url:
            return None
        cache = self._comfyui_object_info_caches.get(base_url)
        if cache is None:
            cache = ObjectInfoCache()
            self._comfyui_object_info_caches[base_url] = cache
        return cache

    def _comfyui_idle_unloader(self, comfy_config: dict) -> ComfyUIIdleUnloader | None:
        if self._closed or not isinstance(comfy_config, dict):
            return None
        base_url = str(comfy_config.get("base_url") or "").strip().rstrip("/")
        if not base_url:
            return None
        unloader = self._comfyui_unloaders.get(base_url)
        if unloader is None:
            unloader = ComfyUIIdleUnloader(
                base_url,
                normalize_comfyui_idle_unload_seconds(comfy_config.get("idle_unload_seconds"), strict=False),
                api_key=str(comfy_config.get("api_key") or ""),
            )
            self._comfyui_unloaders[base_url] = unloader
        return unloader

    def cancel_idle_unload(self) -> None:
        for unloader in self._comfyui_unloaders.values():
            unloader.close_sync()

    @property
    def operations(self):
        if self.config.get("enabled") is not True:
            return ()
        available = {operation for operation in ("generate", "edit", "mask_edit")
                     for backend in self._routes(operation)
                     if operation in getattr(backend, "operations", ())}
        return tuple(operation for operation in ("generate", "edit", "mask_edit") if operation in available)

    def _route_entries(self, operation=None, *, selected_route=None):
        route_operation = "generate" if operation == "generate" else "edit"
        operation_routes = self.config.get("operation_routes")
        if operation is not None and isinstance(operation_routes, dict):
            endpoints = {item.get("id"): item for item in self.config.get("endpoints", [])
                         if isinstance(item, dict) and isinstance(item.get("id"), str)}
            routes = operation_routes.get(route_operation, ())
            if not isinstance(routes, (list, tuple)):
                return
            if selected_route is not None:
                if not isinstance(selected_route, str) or selected_route not in routes:
                    return
                routes = (selected_route,)
            for route in routes:
                if not isinstance(route, str):
                    continue
                if route.startswith("online:"):
                    endpoint = endpoints.get(route[7:])
                    if endpoint and endpoint.get("enabled"):
                        yield route, OnlineImageBackend(endpoint, self.config.get("network", {}))
                    continue
                if route == "nai":
                    yield route, NAIImageBackend(self.context, self.directory / "nai")
                    continue
                if route in {"comfyui", "sd_webui"}:
                    try:
                        cfg = self.config.get(route, {})
                        yield route, NativeTransportBackend(
                            route,
                            cfg,
                            self.directory / route,
                            idle_unloader=(self._comfyui_idle_unloader(cfg) if route == "comfyui" else None),
                            object_info_cache=(self._comfyui_object_info_cache(cfg) if route == "comfyui" else None),
                            ws_results=(self._comfyui_ws_results if route == "comfyui" else None),
                        )
                    except NativeImageError:
                        continue
            return

        if selected_route is not None:
            return

        selected = self.backend
        if selected == "nai":
            yield "nai", NAIImageBackend(self.context, self.directory / "nai")
        if selected in {"auto", "online_api"}:
            for endpoint in self.config.get("endpoints", []):
                if endpoint.get("enabled"):
                    yield "online:" + str(endpoint.get("id", "")), OnlineImageBackend(endpoint, self.config.get("network", {}))
        for name in ("comfyui", "sd_webui"):
            if selected in {"auto", name}:
                try:
                    cfg = self.config.get(name, {})
                    yield name, NativeTransportBackend(
                        name,
                        cfg,
                        self.directory / name,
                        idle_unloader=(self._comfyui_idle_unloader(cfg) if name == "comfyui" else None),
                        object_info_cache=(self._comfyui_object_info_cache(cfg) if name == "comfyui" else None),
                        ws_results=(self._comfyui_ws_results if name == "comfyui" else None),
                    )
                except NativeImageError:
                    continue

    def _ordered_route_entries(self, operation=None, *, selected_route=None, preferred_route=None):
        entries = list(self._route_entries(operation, selected_route=selected_route))
        if selected_route is not None:
            return entries, None
        if (self._gateway_cooldowns or self._account_cooldowns) and len(entries) > 1:
            now = time.monotonic()
            healthy = []
            demoted = []
            for entry in entries:
                ep_id = self._endpoint_cooldown_key(entry[0], entry[1])
                acct = account_fingerprint(entry[1]) if self._account_cooldowns else ()
                if (self._is_gateway_cooled_down(ep_id, now=now)
                        or self._is_account_cooled_down(acct, now=now)):
                    demoted.append(entry)
                else:
                    healthy.append(entry)
            entries = healthy + demoted
        if not preferred_route:
            return entries, None
        candidate_ids = [route_id for route_id, _ in entries]
        matched = resolve_preferred_route(preferred_route, candidate_ids)
        if matched is None:
            logger.warning(
                "[CompanionV2][image] preferred_route unmatched, falling back to default op=%s requested=%s available=%s",
                operation or "", preferred_route, candidate_ids,
            )
            return entries, None
        promoted = [entry for entry in entries if entry[0] == matched] + [
            entry for entry in entries if entry[0] != matched
        ]
        logger.info(
            "[CompanionV2][image] preferred_route promoted op=%s requested=%s matched=%s",
            operation or "", preferred_route, matched,
        )
        return promoted, matched

    def _routes(self, operation=None, *, selected_route=None, preferred_route=None):
        entries, _ = self._ordered_route_entries(
            operation, selected_route=selected_route, preferred_route=preferred_route,
        )
        for _, backend in entries:
            yield backend

    def available_routes(self, operation):
        """Return configured routes that can serve the requested image operation."""
        route_operation = "generate" if operation == "generate" else "edit"
        configured = self.config.get("operation_routes", {}).get(route_operation, ())
        if not isinstance(configured, (list, tuple)):
            return []
        result = []
        for route_id in configured:
            backend = next((candidate for candidate in self._routes(
                operation, selected_route=route_id) if operation in candidate.operations), None)
            if backend is not None:
                result.append((route_id, backend))
        return result

    async def execute(self, invocation, references, before_dispatch):
        if self._closed or not self.config["enabled"]:
            raise NativeImageError("image_provider_stopped", unconfirmed=False)
        prompt = invocation.envelope.get("image_prompt", {})
        if prompt:
            invocation = replace(invocation, prompt=prompt["positive"], negative_prompt=prompt["negative"])
        routed = rejected = request_invalid = rate_limited = unsupported_characters = False
        account_rejected = False
        extension_request = bool(invocation.envelope.get("extension_request"))
        content_policy_fallback = self.config.get("content_policy_fallback") is True
        timeout_failover = self.config.get("timeout_failover") is True
        blocked_accounts: set[tuple[str, ...]] = set()
        blocked_content_families: set[str] = set()
        attempted_accounts: set[tuple[str, ...]] = set()
        timed_out_routes: set[str] = set()
        timed_out_endpoints: set[str] = set()
        had_timeout_failover = False
        diagnostics: list[dict] = []
        pre_fence_local_codes: list[str] = []
        rate_budget = RATE_LIMIT_ATTEMPTS
        arguments = invocation.envelope.get("arguments", {})
        selected_route = invocation.envelope.get("animation_studio_route_id")
        if selected_route is not None and (
                not isinstance(selected_route, str) or len(selected_route) > 160):
            raise NativeImageError("invalid_image_route", unconfirmed=False)
        raw_preferred = invocation.parameters.get("preferred_route")
        preferred_route = normalize_preferred_route(raw_preferred) if raw_preferred is not None else ""
        base_invocation = (
            replace(invocation, parameters={k: v for k, v in invocation.parameters.items() if k != "preferred_route"})
            if "preferred_route" in invocation.parameters
            else invocation
        )
        fallback_characters = ()
        if invocation.operation == "generate":
            fallback_characters = base_invocation.parameters.get("characters", ())
            if not fallback_characters and isinstance(arguments, dict) and "characters" in arguments:
                fallback_characters = normalize_characters(arguments["characters"])
        route_entries, matched_route = self._ordered_route_entries(
            invocation.operation,
            selected_route=selected_route,
            preferred_route=(preferred_route or None),
        )
        for route_id, backend in route_entries:
            ep_key = self._endpoint_cooldown_key(route_id, backend)
            if route_id in timed_out_routes or (ep_key and ep_key in timed_out_endpoints):
                continue
            routed = True
            operations = backend.operations
            if invocation.operation not in operations:
                # A route that cannot serve this operation is a configuration gap
                # for this endpoint only; it must not be reported as "no route".
                if isinstance(backend, NAIImageBackend) and not operations:
                    diag = _diagnostic({"id": "nai"}, 0, "nai_plugin_unavailable",
                                       "", scope=SCOPE_ENDPOINT)
                    if extension_request:
                        diag.update(submitted=False, may_be_billed=False,
                                    failure_stage="prepare", retryable=False)
                    diagnostics.append(diag)
                    rejected = True
                continue
            route_account = account_fingerprint(backend)
            if route_account in blocked_accounts:
                continue
            route_family = content_route_family(backend) if blocked_content_families else ""
            if route_family and route_family in blocked_content_families:
                diag = _diagnostic(_backend_config(backend), 0, "skipped_same_content_family",
                                   f"family={route_family}", scope=SCOPE_CONTENT)
                if extension_request:
                    diag.update(submitted=False, may_be_billed=False,
                                failure_stage="prepare", retryable=False)
                diagnostics.append(diag)
                continue
            attempted_accounts.add(route_account)
            dispatched = False

            async def dispatch():
                nonlocal dispatched
                await checked(before_dispatch)
                dispatched = True

            dispatch.read = getattr(before_dispatch, "read", before_dispatch)
            effective_invocation = base_invocation
            if not isinstance(backend, NAIImageBackend) and fallback_characters:
                flattened_prompt = _flatten_characters_for_fallback(
                    base_invocation.prompt, fallback_characters,
                )
                stripped_parameters = {
                    key: value for key, value in base_invocation.parameters.items() if key != "characters"
                }
                effective_invocation = replace(
                    base_invocation,
                    prompt=flattened_prompt,
                    parameters=stripped_parameters,
                )
            attempt_started = time.monotonic()
            try:
                result = await backend.execute(effective_invocation, references, dispatch)
                self._clear_gateway_cooldown(self._endpoint_cooldown_key(route_id, backend))
                self._clear_account_cooldown(route_account)
                if isinstance(result, BackendResult):
                    enriched_receipt = dict(result.receipt)
                    enriched_receipt.setdefault("route_id", route_id)
                    preferred_hit = bool(preferred_route and matched_route and route_id == matched_route)
                    if preferred_route:
                        enriched_receipt["preferred_route_requested"] = preferred_route
                        enriched_receipt["preferred_route_matched"] = matched_route or ""
                        enriched_receipt["preferred_route_hit"] = preferred_hit
                    failover_trace = [
                        f"{d.get('endpoint_id')}:{d.get('status')}:{d.get('reason')}"
                        for d in diagnostics
                    ]
                    logger.info(
                        "[CompanionV2][image] routed op=%s route=%s backend=%s model=%s preferred_route=%s preferred_hit=%s failover_from=%s",
                        invocation.operation,
                        route_id,
                        enriched_receipt.get("backend", ""),
                        enriched_receipt.get("model", ""),
                        preferred_route,
                        preferred_hit,
                        ",".join(failover_trace) if failover_trace else "none",
                    )
                    return replace(result, receipt=enriched_receipt)
                return result
            except Rejected as failure:
                # Every ``Rejected`` is definitive: the provider's own answer or a
                # local check proves this attempt was not billed.
                diagnostic = dict(failure.diagnostics[0])
                if extension_request:
                    if (failure.unconfirmed
                            or diagnostic.get("submitted") is True
                            or diagnostic.get("may_be_billed") is True):
                        raise NativeImageError(failure.code, diagnostics=failure.diagnostics) from None
                    diagnostic.setdefault("submitted", False)
                    diagnostic.setdefault("may_be_billed", False)
                if effective_invocation is not base_invocation:
                    diagnostic["detail"] = _redact(
                        diagnostic.get("detail", ""), tuple(item["prompt"] for item in fallback_characters),
                    )
                diagnostics.append(diagnostic)
                reason = str(diagnostic.get("reason") or getattr(failure, "reason", "") or "")
                scope = diagnostic.get("scope") or getattr(failure, "scope", "")
                status_code = diagnostic.get("status", 0)
                ep_id = str(diagnostic.get("endpoint_id") or self._endpoint_cooldown_key(route_id, backend) or "")
                safe_detail = _sanitize_log_detail(
                    diagnostic.get("detail", ""),
                    _secrets(_backend_config(backend), effective_invocation),
                )
                logger.warning(
                    "[CompanionV2][image] endpoint rejected op=%s route=%s endpoint_id=%s "
                    "status=%s reason=%s scope=%s elapsed_ms=%d detail=%s",
                    invocation.operation,
                    route_id,
                    ep_id,
                    status_code,
                    reason,
                    scope,
                    int((time.monotonic() - attempt_started) * 1000),
                    safe_detail or "-",
                )
                if reason in GATEWAY_COOLDOWN_REASONS:
                    self._record_gateway_cooldown(
                        ep_id,
                        str(diagnostic.get("retry_after") or getattr(failure, "retry_after", "") or ""),
                    )
                elif reason in ACCOUNT_COOLDOWN_REASONS:
                    self._record_account_cooldown(
                        ep_id,
                        str(diagnostic.get("retry_after") or getattr(failure, "retry_after", "") or ""),
                        reason=reason,
                        account=(route_account if scope == SCOPE_ACCOUNT else None),
                    )
                if failure.kind == REJECTED_STOP:
                    if scope == SCOPE_CONTENT:
                        if content_policy_fallback:
                            blocked_content_families.add(content_route_family(backend))
                            rejected = True
                            continue
                        raise NativeImageError("native_endpoint_rejected", diagnostics=diagnostics,
                                               unconfirmed=had_timeout_failover)
                    if scope == SCOPE_ACCOUNT:
                        account_rejected = True
                        blocked_accounts.add(route_account)
                        rejected = True
                        continue
                    raise NativeImageError("native_endpoint_rejected", diagnostics=diagnostics,
                                           unconfirmed=had_timeout_failover)
                if not failure.switchable:
                    raise NativeImageError(failure.code, diagnostics=diagnostics,
                                           unconfirmed=had_timeout_failover)
                if failure.kind == REJECTED_REQUEST:
                    request_invalid = True
                    continue
                if failure.kind == REJECTED_RATE:
                    rate_limited = True
                    rate_budget -= 1
                    if rate_budget <= 0:
                        break
                    continue
                rejected = True
                continue
            except Exception as exc:
                if (isinstance(exc, NativeImageError) and not dispatched and not exc.unconfirmed
                        and exc.code == "unsupported_image_characters"):
                    diag = _diagnostic(_backend_config(backend), 0, exc.code, "", scope=SCOPE_ENDPOINT)
                    if extension_request:
                        diag.update(submitted=False, may_be_billed=False,
                                    failure_stage="prepare", retryable=False)
                    diagnostics.append(diag)
                    unsupported_characters = True
                    rejected = True
                    continue
                if getattr(exc, "code", "") in ABORTING_CODES:
                    raise NativeImageError(exc.code, unconfirmed=dispatched, diagnostics=(
                        _diagnostic(_backend_config(backend), 0, exc.code, "", scope=SCOPE_ENDPOINT),)) from None
                if (isinstance(exc, NativeImageError) and not exc.unconfirmed
                        and exc.code == "nai_plugin_unavailable"):
                    if extension_request and not dispatched:
                        for item in exc.diagnostics:
                            diag = dict(item)
                            diag.setdefault("submitted", False)
                            diag.setdefault("may_be_billed", False)
                            diagnostics.append(diag)
                    else:
                        diagnostics.extend(exc.diagnostics)
                    rejected = True
                    continue
                if dispatched:
                    if _is_timeout_failure(exc):
                        timeout_detail = _sanitize_log_detail(
                            exc.diagnostics[0].get("detail", "")
                            if isinstance(exc, NativeImageError) and exc.diagnostics and isinstance(exc.diagnostics[0], dict)
                            else type(exc).__name__,
                            _secrets(_backend_config(backend), effective_invocation),
                        )
                        logger.warning(
                            "[CompanionV2][image] endpoint timed out op=%s route=%s endpoint_id=%s "
                            "elapsed_ms=%d detail=%s",
                            invocation.operation,
                            route_id,
                            ep_key or route_id,
                            int((time.monotonic() - attempt_started) * 1000),
                            timeout_detail or "-",
                        )
                        if ep_key:
                            self._record_gateway_cooldown(ep_key)
                        if timeout_failover:
                            timed_out_routes.add(route_id)
                            if ep_key:
                                timed_out_endpoints.add(ep_key)
                            if isinstance(exc, NativeImageError) and exc.diagnostics:
                                diagnostics.extend(
                                    dict(item) for item in exc.diagnostics if isinstance(item, dict)
                                )
                            else:
                                diagnostics.append(_diagnostic(
                                    _backend_config(backend), 0, "transport_error", type(exc).__name__,
                                    scope=SCOPE_UNCONFIRMED,
                                ))
                            had_timeout_failover = True
                            continue
                    # A transport failure after the fence is never retried: the
                    # provider may already have executed and billed the request.
                    if diagnostics and isinstance(exc, NativeImageError):
                        raise NativeImageError(
                            exc.code,
                            diagnostics=tuple(diagnostics) + tuple(exc.diagnostics),
                            unconfirmed=exc.unconfirmed or had_timeout_failover,
                        ) from None
                    raise
                if isinstance(exc, NativeImageError) and exc.code in ABORTING_CODES:
                    raise
                # A pre-fence, endpoint-local failure never reached the provider;
                # it may fall through, but it is still recorded so that the final
                # code cannot claim "no backend is configured".
                config = _backend_config(backend)
                detail = exc.code if isinstance(exc, NativeImageError) else type(exc).__name__
                reason = "endpoint_unavailable"
                if isinstance(exc, NativeImageError) and isinstance(backend, NativeTransportBackend) and exc.code:
                    pre_fence_local_codes.append(exc.code)
                    if exc.diagnostics:
                        if extension_request:
                            for item in exc.diagnostics:
                                diag = dict(item)
                                diag.setdefault("submitted", False)
                                diag.setdefault("may_be_billed", False)
                                diagnostics.append(diag)
                        else:
                            diagnostics.extend(exc.diagnostics)
                        rejected = True
                        continue
                    if exc.code == "native_workflow_mapping_invalid" and exc.__cause__ is not None:
                        reason = exc.code
                        detail = _redact(str(exc.__cause__), _secrets(config, effective_invocation))
                diag = _diagnostic(config, 0, reason, _flatten(detail)[:280])
                if extension_request:
                    diag.update(submitted=False, may_be_billed=False,
                                failure_stage="prepare", retryable=False)
                diagnostics.append(diag)
                rejected = True
        if had_timeout_failover:
            raise NativeImageError("backend_result_unconfirmed", diagnostics=diagnostics,
                                   unconfirmed=True)
        if request_invalid:
            raise NativeImageError("backend_request_invalid", diagnostics=diagnostics,
                                   unconfirmed=False)
        if rate_limited:
            raise NativeImageError("backend_rate_limited", diagnostics=diagnostics,
                                   unconfirmed=False)
        if rejected or diagnostics:
            if unsupported_characters and len(diagnostics) == 1:
                raise NativeImageError("unsupported_image_characters", diagnostics=diagnostics,
                                       unconfirmed=False)
            if len(diagnostics) == 1 and len(pre_fence_local_codes) == 1:
                raise NativeImageError(pre_fence_local_codes[0], diagnostics=diagnostics,
                                       unconfirmed=False)
            if (account_rejected and len(attempted_accounts) == 1
                    and diagnostics and diagnostics[-1].get("scope") == SCOPE_ACCOUNT):
                raise NativeImageError("native_endpoint_rejected", diagnostics=diagnostics,
                                       unconfirmed=False)
            if (len(diagnostics) == 1 and diagnostics[0].get("scope") == SCOPE_CONTENT):
                raise NativeImageError("native_endpoint_rejected", diagnostics=diagnostics,
                                       unconfirmed=False)
            raise NativeImageError("native_endpoints_rejected", diagnostics=diagnostics,
                                   unconfirmed=False)
        if not routed:
            raise NativeImageError("native_backend_unconfigured", unconfirmed=False)
        raise NativeImageError("unsupported_image_operation", unconfirmed=False)

    async def wait_for_locator(self, locator, authorize, *, timeout_seconds: float) -> bool:
        name = locator.get("backend")
        if name != "comfyui":
            return False
        cfg = self.config.get(name, {})
        backend = NativeTransportBackend(
            name,
            cfg,
            self.directory / name,
            idle_unloader=self._comfyui_idle_unloader(cfg),
            object_info_cache=self._comfyui_object_info_cache(cfg),
            ws_results=self._comfyui_ws_results,
        )
        return await backend.wait_for_locator(locator, authorize, timeout_seconds=timeout_seconds)

    async def recover(self, locator, authorize):
        name = locator.get("backend")
        if name not in {"comfyui", "sd_webui"}:
            raise NativeImageError("native_backend_changed")
        cfg = self.config.get(name, {})
        backend = NativeTransportBackend(
            name,
            cfg,
            self.directory / name,
            idle_unloader=(self._comfyui_idle_unloader(cfg) if name == "comfyui" else None),
            object_info_cache=(self._comfyui_object_info_cache(cfg) if name == "comfyui" else None),
            ws_results=(self._comfyui_ws_results if name == "comfyui" else None),
        )
        return await backend.recover(locator, authorize)

    async def close(self):
        self._closed = True
        self._gateway_cooldowns.clear()
        self._account_cooldowns.clear()
        unloaders = tuple(self._comfyui_unloaders.values())
        self._comfyui_unloaders.clear()
        for unloader in unloaders:
            await unloader.close()
