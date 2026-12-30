"""Atomic global Laya configuration with read-only legacy settings adoption."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import re
import shlex
import sys
import threading
from time import monotonic
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from ..secret_mask import mask_secret
from .contract import CONFIGURABLE_DECISION_FIELDS


DECISION_TIER_GEMINI = "gemini_decision"
DECISION_TIER_OFFICIAL_JEV = "official_jev"
DECISION_TIER_COMPACT_4B = "compact_4b"

AUTO_DEFAULT_MAX_QUESTIONS = 16
OFFICIAL_JEV_AUTO_MAX_QUESTIONS = 64
GEMINI_DECISION_AUTO_MAX_QUESTIONS = 128

AUTO_DEFAULT_MAX_BATCH_TOKENS = 24_000
AUTO_OFFICIAL_JEV_MAX_BATCH_TOKENS = 32_000
AUTO_GD2_MAX_BATCH_TOKENS = 64_000

SINGLE_QUESTION_SAFE_STATE_TOKENS = 6_500
OFFICIAL_JEV_SAFE_STATE_TOKENS = 24_000
GEMINI_DECISION_SAFE_STATE_TOKENS = 120_000

DECISION_PRIVATE_CONTEXT_MIN = 4
DECISION_PRIVATE_CONTEXT_MAX = 40
DECISION_GROUP_CONTEXT_MIN = 8
DECISION_GROUP_CONTEXT_MAX = 60
DECISION_DEBOUNCE_CONTEXT_MIN = 2
DECISION_DEBOUNCE_CONTEXT_MAX = 12
DECISION_PROACTIVE_CONTEXT_MIN = 4
DECISION_PROACTIVE_CONTEXT_MAX = 24
DECISION_BACKGROUND_CONTEXT_MIN = 6
DECISION_BACKGROUND_CONTEXT_MAX = 40

DECISION_CONTEXT_KNOB_LIMITS: dict[str, tuple[int, int]] = {
    "decision_private_context_messages": (DECISION_PRIVATE_CONTEXT_MIN, DECISION_PRIVATE_CONTEXT_MAX),
    "decision_group_context_messages": (DECISION_GROUP_CONTEXT_MIN, DECISION_GROUP_CONTEXT_MAX),
    "decision_debounce_context_messages": (DECISION_DEBOUNCE_CONTEXT_MIN, DECISION_DEBOUNCE_CONTEXT_MAX),
    "decision_proactive_context_messages": (DECISION_PROACTIVE_CONTEXT_MIN, DECISION_PROACTIVE_CONTEXT_MAX),
    "decision_background_context_messages": (DECISION_BACKGROUND_CONTEXT_MIN, DECISION_BACKGROUND_CONTEXT_MAX),
}

DECISION_TIER_PROFILES: dict[str, dict[str, Any]] = {
    DECISION_TIER_GEMINI: {
        "label": "Gemini Decision",
        "auto_max_questions": GEMINI_DECISION_AUTO_MAX_QUESTIONS,
        "auto_max_batch_tokens": AUTO_GD2_MAX_BATCH_TOKENS,
        "shared_prefix": True,
        "safe_state_tokens": GEMINI_DECISION_SAFE_STATE_TOKENS,
        "private_messages": 16,
        "group_messages": 28,
        "private_msg_chars": 480,
        "group_msg_chars": 380,
        "debounce_messages": 4,
        "debounce_msg_chars": 220,
        "proactive_messages": 12,
        "proactive_msg_chars": 360,
        "background_messages": 20,
        "background_msg_chars": 480,
    },
    DECISION_TIER_OFFICIAL_JEV: {
        "label": "官方原研 Jev",
        "auto_max_questions": OFFICIAL_JEV_AUTO_MAX_QUESTIONS,
        "auto_max_batch_tokens": AUTO_OFFICIAL_JEV_MAX_BATCH_TOKENS,
        "shared_prefix": True,
        "safe_state_tokens": OFFICIAL_JEV_SAFE_STATE_TOKENS,
        "private_messages": 12,
        "group_messages": 24,
        "private_msg_chars": 400,
        "group_msg_chars": 320,
        "debounce_messages": 4,
        "debounce_msg_chars": 180,
        "proactive_messages": 10,
        "proactive_msg_chars": 300,
        "background_messages": 16,
        "background_msg_chars": 400,
    },
    DECISION_TIER_COMPACT_4B: {
        "label": "本地 / 4B 轻量",
        "auto_max_questions": AUTO_DEFAULT_MAX_QUESTIONS,
        "auto_max_batch_tokens": AUTO_DEFAULT_MAX_BATCH_TOKENS,
        "shared_prefix": False,
        "safe_state_tokens": SINGLE_QUESTION_SAFE_STATE_TOKENS,
        "private_messages": 6,
        "group_messages": 18,
        "private_msg_chars": 360,
        "group_msg_chars": 280,
        "debounce_messages": 2,
        "debounce_msg_chars": 150,
        "proactive_messages": 6,
        "proactive_msg_chars": 240,
        "background_messages": 12,
        "background_msg_chars": 400,
    },
}


DEFAULT_DECISION_FIELDS = {name: True for name in CONFIGURABLE_DECISION_FIELDS}
_BEARER_PREFIX_RE = re.compile(r"^(?:bearer\s+)+", re.IGNORECASE)


def _normalize_api_key(value: str) -> str:
    cleaned = value.lstrip()
    if cleaned:
        cleaned = _BEARER_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


# The model each backend pins when the operator leaves `remote_model` empty.
# Local and SystemOne use Laya's own checkpoints; a Jev gateway serves `jev-latest`.
MODE_MODELS = {"local": "multilingual", "remote": "multilingual", "jev": "jev-latest",
               # Cloudflare's own decision model draws on the daily Workers AI
               # neuron allowance; third-party models such as typesafe/jev are
               # billed separately and need an override here.
               "workers_ai": "@cf/cloudflare/clef",
               # AstrBot 4.29.4+ native Decision Provider (model managed by AstrBot).
               "astrbot": "",
               # Google Gemini Decision API (/v1beta/decisions), supporting text
               # and optional inline multimodal content blocks with zero output tokens.
               "gemini_decision": "gemini-decision-2"}

# The settings layer and the HTTP client give the same correction for an
# address that belongs to another protocol, so operators see one instruction
# no matter which gate refuses the configuration.
SYSTEMONE_ENDPOINT_REQUIRED = (
    "远程 HTTP 服务使用 SystemOne 协议：填写基础地址会自动补全 /v1/systemone，"
    "填写完整路径（如 /v1/decisions/，以 / 结尾）则按原路径直连请求；"
    "OpenAI 兼容网关请把接入方式改为「OpenAI 兼容网关」"
)
CHAT_COMPLETIONS_ENDPOINT_REQUIRED = ("OpenAI 兼容网关使用 /v1/chat/completions 协议；"
                                      "TypeSafe 官方 Jev 请把接入方式改为「远程 HTTP 服务」")
WORKERS_AI_ENDPOINT_REQUIRED = ("Workers AI 地址不需要 /v1 后缀；请填 "
                                "https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/run")
GEMINI_DECISION_ENDPOINT_REQUIRED = ("Google Gemini Decision 使用 /v1beta/decisions 协议；"
                                     "请填 https://generativelanguage.googleapis.com/v1beta/decisions 或兼容中转根地址")
PROXY_INVALID = "代理地址必须是 http:// 或 https:// 地址，例如 http://127.0.0.1:7890"


DEFAULTS = {
    "enabled": False,
    "mode": "local",
    # native: Laya SystemOne flat body. cloudflare: Workers AI envelope with
    # the state/questions nested under input.
    "request_format": "native",
    "local_model_path": "",
    "endpoint": "",
    "api_key": "",
    # Named apart from the historical `model` key, which older settings files
    # carried without any effect; adopting it would silently retarget a server.
    "remote_model": "",
    # Optional AstrBot 4.29.4+ native Decision Provider ID when mode == "astrbot"
    # (empty string = follow AstrBot's default enabled Decision Provider).
    "astrbot_provider_id": "",
    # Optional per-request proxy for Laya's remote transports. It stays separate
    # from AstrBot's process-wide proxy settings, which other plugins also use.
    "proxy": "",
    "timeout_seconds": 20,
    # 0 disables the host-side gate. Values are percentages because the model
    # page exposes a familiar 0-100 control; Laya reports a 0-1 probability.
    "followup_confidence_threshold": 0,
    # Single-pass multi-head turn intent router when Laya is enabled
    # (ON by default; exposed cleanly in Laya Control Center & settings API).
    "turn_intent_bundle_enabled": True,
    # Three-lane concurrency & circuit-breaker isolation so background/cross-plugin
    # timeouts never trip or queue-block foreground real-time chat.
    "lane_isolation_enabled": True,
    "foreground_max_concurrency": 8,
    # Adaptive parallel question chunking limits (0 = auto; allows raising caps
    # up to 256 heads / 1,000,000 batch tokens for high-capacity decision models
    # such as Google decision-2 or self-hosted Jev servers).
    "max_questions_per_request": 0,
    "max_batch_tokens": 0,
    # Decision context message window knobs (0 = auto by 3-tier capability profile;
    # top-level private/group knobs + collapsible sub-scene overrides with zero hidden coupling).
    "decision_private_context_messages": 0,
    "decision_group_context_messages": 0,
    "decision_debounce_context_messages": 0,
    "decision_proactive_context_messages": 0,
    "decision_background_context_messages": 0,
    # Native inline multimodal image decision toggle (allows disabling or
    # inspecting/resetting the 30-min negative capability cache).
    "multimodal_image_enabled": True,
    # Configurable per-lane circuit breaker thresholds.
    "breaker_failure_threshold": 3,
    "breaker_cooldown_seconds": 15,
    # Optional fallback Laya provider or remote endpoint when primary fails or trips breaker.
    "fallback_astrbot_provider_id": "",
    "fallback_mode": "",
    "fallback_endpoint": "",
    "fallback_api_key": "",
    "fallback_remote_model": "",
    # Optional transient transport retry count (0..2), background lane concurrency (1..8),
    # and custom HTTP headers for third-party relays.
    "max_retries": 0,
    "background_max_concurrency": 2,
    "custom_headers": {},
    "decision_fields": DEFAULT_DECISION_FIELDS,
}
ALLOWED_CHANGES = frozenset(DEFAULTS)
ALLOWED_CLEAR_KEYS = frozenset({"clear_api_key", "clear_fallback_api_key"})
ALLOWED_UPDATE_KEYS = ALLOWED_CHANGES | ALLOWED_CLEAR_KEYS
_CUSTOM_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MAX_CUSTOM_HEADERS = 16
_MAX_CUSTOM_HEADER_VALUE_CHARS = 1024
MODEL_REPOSITORY = "models--convaiinnovations--laya"
_SETTINGS_LOCK = threading.RLock()
_RAW_CACHE: dict[Path, tuple[Path | None, int, int, dict, float]] = {}
_RAW_FAST_DEFAULT_MAX_AGE_SECONDS = 0.5


def clear_laya_settings_cache() -> None:
    """Clear the process-wide mtime-validated Laya settings cache."""
    with _SETTINGS_LOCK:
        _RAW_CACHE.clear()


def _copy_settings_values(values: dict) -> dict:
    return {
        **values,
        "decision_fields": dict(values["decision_fields"]),
        "custom_headers": dict(values.get("custom_headers") or {}),
    }


def _read_attr_or_key(source: Any, key: str, default: Any = None) -> Any:
    if source is None:
        return default
    if isinstance(source, Mapping):
        return source.get(key, default)
    return getattr(source, key, default)


def _lookup_catalog_provider(settings: Any, provider_id: str) -> Mapping[str, Any] | None:
    catalog = _read_attr_or_key(settings, "astrbot_decision")
    if not isinstance(catalog, Mapping):
        return None
    providers = catalog.get("providers")
    if not isinstance(providers, list) or not providers:
        return None
    target_id = str(provider_id or catalog.get("default_provider_id") or "").strip()
    if target_id:
        for entry in providers:
            if isinstance(entry, Mapping) and str(entry.get("id") or "").strip() == target_id:
                return entry
    for entry in providers:
        if isinstance(entry, Mapping) and entry.get("is_default") is True:
            return entry
    return providers[0] if isinstance(providers[0], Mapping) else None


def _is_official_jev_model_name(model_name: str) -> bool:
    raw = str(model_name or "").strip().lower()
    if not raw:
        return False
    if "4b" in raw or "neohorse" in raw or "local" in raw or "onnx" in raw:
        return False
    tail = raw.rsplit("/", 1)[-1]
    if not tail or tail == "multilingual":
        return False
    return (
        tail == "jev"
        or tail.startswith("jev-")
        or tail == "decider"
        or tail.startswith("decider-")
    )


def _resolve_astrbot_provider_duck(astrbot_context: Any, provider_id: str | None = None) -> Any:
    """Resolve an AstrBot decision provider via pure duck-typing (zero host/astrbot imports)."""
    if astrbot_context is None:
        return None
    target_id = str(provider_id or "").strip()
    decision_svc = getattr(astrbot_context, "decision", None)
    pm = getattr(astrbot_context, "provider_manager", None) or getattr(
        decision_svc, "provider_manager", None
    )
    candidates: list[Any] = []
    if pm is not None:
        curr = getattr(pm, "curr_decision_provider_inst", None)
        if curr is not None:
            candidates.append(curr)
        insts = getattr(pm, "decision_provider_insts", None)
        if isinstance(insts, (list, tuple)):
            for inst in insts:
                if inst is not None and inst not in candidates:
                    candidates.append(inst)
    if target_id:
        for inst in candidates:
            cfg = getattr(inst, "provider_config", None)
            cfg_id = str(cfg.get("id") or "").strip() if isinstance(cfg, Mapping) else ""
            meta_id = ""
            meta_fn = getattr(inst, "meta", None)
            if callable(meta_fn):
                try:
                    meta_id = str(getattr(meta_fn(), "id", "") or "").strip()
                except Exception:
                    meta_id = ""
            inst_id = str(getattr(inst, "id", "") or getattr(inst, "provider_id", "") or "").strip()
            if target_id in {cfg_id, meta_id, inst_id}:
                return inst
        return None
    return candidates[0] if candidates else None


def resolve_decision_capability_tier(
    settings: Any = None,
    provider: Any = None,
    *,
    astrbot_context: Any = None,
) -> str:
    """Classify the active decision backend into one of 3 exact capability tiers.

    Returns one of:
    - ``"gemini_decision"``: Google Gemini Decision (GD1/GD2) or multimodal / >=64-head provider
    - ``"official_jev"``: Official remote/SystemOne/Jev ``jev-*`` or ``decider-*`` (excl. 4B/tokenrhythm/local)
    - ``"compact_4b"``: Local ONNX/4B, ``NeoHorse-Jev-4B``, ``tokenrhythm`` relays, unknown endpoints
    """
    mode = str(_read_attr_or_key(settings, "mode") or "").strip().lower()
    request_format = str(_read_attr_or_key(settings, "request_format") or "native").strip().lower()
    endpoint = str(_read_attr_or_key(settings, "endpoint") or "").strip()
    astrbot_pid = str(_read_attr_or_key(settings, "astrbot_provider_id") or "").strip()

    if isinstance(settings, Mapping):
        explicit_model = str(settings.get("remote_model") or settings.get("model") or "").strip()
    elif settings is not None:
        if hasattr(settings, "_explicit_model"):
            explicit_model = str(getattr(settings, "_explicit_model", "") or "").strip()
        else:
            explicit_model = str(
                getattr(settings, "remote_model", "") or getattr(settings, "model", "") or ""
            ).strip()
    else:
        explicit_model = ""

    resolved_provider = provider
    if resolved_provider is None and mode == "astrbot":
        ctx = astrbot_context if astrbot_context is not None else _read_attr_or_key(settings, "astrbot_context")
        if ctx is not None:
            resolved_provider = _resolve_astrbot_provider_duck(ctx, astrbot_pid or None)
        if resolved_provider is None:
            resolved_provider = _lookup_catalog_provider(settings, astrbot_pid)

    p_type = ""
    p_model = ""
    p_id = ""
    p_endpoint = ""
    p_max_q: int | None = None
    p_supports_mm = False

    if resolved_provider is not None:
        if isinstance(resolved_provider, Mapping):
            p_cfg = resolved_provider.get("provider_config")
            p_cfg = p_cfg if isinstance(p_cfg, Mapping) else resolved_provider
            p_id = str(resolved_provider.get("id") or p_cfg.get("id") or "").strip()
            p_type = str(
                resolved_provider.get("type")
                or resolved_provider.get("provider_type")
                or p_cfg.get("type")
                or ""
            ).strip()
            p_model = str(
                resolved_provider.get("model")
                or resolved_provider.get("model_name")
                or p_cfg.get("model")
                or ""
            ).strip()
            p_endpoint = str(
                resolved_provider.get("api_base")
                or resolved_provider.get("endpoint")
                or p_cfg.get("api_base")
                or p_cfg.get("endpoint")
                or p_cfg.get("url")
                or ""
            ).strip()
            raw_mq = resolved_provider.get("max_questions")
            if raw_mq is None:
                raw_mq = p_cfg.get("max_questions")
            if isinstance(raw_mq, int) and not isinstance(raw_mq, bool) and raw_mq > 0:
                p_max_q = raw_mq
            p_supports_mm = bool(
                resolved_provider.get("supports_multimodal") is True
                or resolved_provider.get("supports_image_decisions") is True
            )
        else:
            p_cfg = getattr(resolved_provider, "provider_config", None)
            p_cfg = p_cfg if isinstance(p_cfg, Mapping) else {}
            meta_obj = None
            meta_fn = getattr(resolved_provider, "meta", None)
            if callable(meta_fn):
                try:
                    meta_obj = meta_fn()
                except Exception:
                    meta_obj = None
            p_id = str(
                p_cfg.get("id")
                or getattr(meta_obj, "id", "")
                or getattr(resolved_provider, "id", "")
                or getattr(resolved_provider, "provider_id", "")
                or ""
            ).strip()
            p_type = " ".join(
                str(part).strip()
                for part in (
                    p_cfg.get("type"),
                    getattr(meta_obj, "type", ""),
                    getattr(resolved_provider, "provider_type", ""),
                    type(resolved_provider).__name__,
                )
                if part and str(part).strip()
            )
            p_model = str(
                p_cfg.get("model")
                or getattr(resolved_provider, "model", "")
                or getattr(resolved_provider, "model_name", "")
                or ""
            ).strip()
            p_endpoint = str(
                p_cfg.get("api_base")
                or p_cfg.get("endpoint")
                or p_cfg.get("url")
                or getattr(resolved_provider, "api_base", "")
                or getattr(resolved_provider, "endpoint", "")
                or ""
            ).strip()
            raw_mq = getattr(resolved_provider, "max_questions", None)
            if raw_mq is None:
                raw_mq = p_cfg.get("max_questions")
            if isinstance(raw_mq, int) and not isinstance(raw_mq, bool) and raw_mq > 0:
                p_max_q = raw_mq
            p_supports_mm = bool(
                getattr(resolved_provider, "supports_multimodal", False) is True
                or getattr(resolved_provider, "supports_image_decisions", False) is True
            )

    effective_model = (p_model or explicit_model) if mode == "astrbot" else (explicit_model or p_model)
    model_lower = effective_model.strip().lower()
    p_type_lower = p_type.lower()
    origin_tokens = " ".join(
        token for token in (endpoint, p_endpoint, astrbot_pid, p_id) if token
    ).lower()

    # Strict compact_4b guards: local/Workers AI/Cloudflare, tokenrhythm endpoints/providers,
    # NeoHorse-Jev-4B, and any model containing "4b" NEVER escalate to official_jev or GD2.
    if mode in {"local", "workers_ai"} or request_format == "cloudflare":
        return DECISION_TIER_COMPACT_4B
    if "tokenrhythm" in origin_tokens or "tokenrhythm" in model_lower:
        return DECISION_TIER_COMPACT_4B
    if "neohorse" in model_lower or "4b" in model_lower:
        return DECISION_TIER_COMPACT_4B

    # Tier 1: Gemini Decision (GD1/GD2 or multimodal / >=64q high-capacity AstrBot provider).
    if mode == "gemini_decision":
        return DECISION_TIER_GEMINI
    if "gemini-decision" in model_lower or "gemini_decision" in model_lower:
        return DECISION_TIER_GEMINI
    if "gemini_decision" in p_type_lower or "geminidecision" in p_type_lower:
        return DECISION_TIER_GEMINI

    official_jev_model = _is_official_jev_model_name(effective_model)
    if p_supports_mm:
        return DECISION_TIER_GEMINI
    if p_max_q is not None and p_max_q >= 64:
        if official_jev_model and "system_one" in p_type_lower and p_max_q <= OFFICIAL_JEV_AUTO_MAX_QUESTIONS:
            return DECISION_TIER_OFFICIAL_JEV
        return DECISION_TIER_GEMINI

    if resolved_provider is None and mode in {"", "astrbot"} and isinstance(settings, Mapping):
        mm_caps = settings.get("multimodal_capabilities")
        mm_kind = str(mm_caps.get("kind") or "").lower() if isinstance(mm_caps, Mapping) else ""
        if settings.get("supports_multimodal") is True and mm_kind not in {"system_one", "astrbot_system_one"}:
            return DECISION_TIER_GEMINI
        raw_s_mq = settings.get("max_questions")
        if isinstance(raw_s_mq, int) and not isinstance(raw_s_mq, bool) and raw_s_mq >= 64:
            return DECISION_TIER_GEMINI

    # Tier 2: Official remote/SystemOne/Jev (jev-latest, jev-1.14.0, decider-* — excl. 4B/local/tokenrhythm).
    if mode in {"", "remote", "jev", "astrbot", "system_one"} and official_jev_model:
        return DECISION_TIER_OFFICIAL_JEV

    return DECISION_TIER_COMPACT_4B


def resolve_effective_timeout_mode(
    settings: Any = None,
    *,
    mode: str = "",
    provider: Any = None,
    astrbot_context: Any = None,
    capability_tier: str = "",
) -> str:
    """Resolve the canonical timeout-floor mode, promoting Gemini Decision backends.

    Preserves ``local`` and explicit non-Gemini remote modes unchanged while
    promoting ``mode="astrbot"`` (and direct ``GeminiDecisionProvider`` objects)
    whose resolved capability tier is ``gemini_decision`` to ``"gemini_decision"``
    so inner HTTP calls and outer ``asyncio.wait_for`` envelopes share the 6.5s floor.
    """
    raw_mode = str(mode or _read_attr_or_key(settings, "mode") or "").strip().lower()
    if raw_mode == "local":
        return "local"
    if raw_mode == "gemini_decision":
        return "gemini_decision"
    tier = str(capability_tier or "").strip().lower()
    if not tier and (settings is not None or provider is not None):
        effective_settings = settings
        if effective_settings is None and raw_mode:
            effective_settings = {"mode": raw_mode}
        elif isinstance(effective_settings, Mapping) and raw_mode and not effective_settings.get("mode"):
            effective_settings = {**effective_settings, "mode": raw_mode}
        tier = resolve_decision_capability_tier(
            effective_settings,
            provider=provider,
            astrbot_context=astrbot_context,
        )
    if tier == DECISION_TIER_GEMINI:
        return "gemini_decision"
    if raw_mode:
        return raw_mode
    return "remote" if provider is not None else ""


def resolve_decision_wait_budget(
    cfg: Mapping[str, Any] | None,
    child_timeout: float,
    *,
    astrbot_context: Any = None,
    margin: float = 0.5,
    include_fallback: bool = True,
) -> float:
    """Compute outer ``asyncio.wait_for`` budget for a Laya service call (including fallback)."""
    from .client import coerce_positive_timeout, resolve_effective_timeout

    base = max(0.2, float(child_timeout))
    pad = max(0.0, float(margin))
    if not isinstance(cfg, Mapping):
        return base + pad
    parent = coerce_positive_timeout(cfg.get("timeout_seconds")) or base
    raw_mode = str(cfg.get("mode") or "").strip()
    primary_mode = resolve_effective_timeout_mode(
        cfg,
        mode=raw_mode,
        astrbot_context=astrbot_context,
        capability_tier=str(cfg.get("capability_tier") or ""),
    )
    primary_eff = resolve_effective_timeout(parent, base, mode=primary_mode)
    total_eff = primary_eff
    if include_fallback:
        fb_mode = str(cfg.get("fallback_mode") or "").strip()
        fb_pid = str(cfg.get("fallback_astrbot_provider_id") or "").strip()
        fb_endpoint = str(cfg.get("fallback_endpoint") or "").strip()
        if fb_mode or fb_pid or fb_endpoint:
            resolved_fb_mode = fb_mode or ("astrbot" if fb_pid else raw_mode)
            fb_parent = coerce_positive_timeout(cfg.get("fallback_timeout_seconds")) or parent
            fb_cfg = {
                "mode": resolved_fb_mode,
                "remote_model": str(cfg.get("fallback_remote_model") or "").strip(),
                "endpoint": fb_endpoint,
                "astrbot_provider_id": fb_pid,
            }
            fb_timeout_mode = resolve_effective_timeout_mode(
                fb_cfg,
                mode=resolved_fb_mode,
                astrbot_context=astrbot_context,
            )
            total_eff = primary_eff + resolve_effective_timeout(fb_parent, base, mode=fb_timeout_mode)
    return max(base, total_eff) + pad


def _coerce_context_knob(settings: Any, key: str) -> int:
    raw = _read_attr_or_key(settings, key, 0)
    if type(raw) is not int or isinstance(raw, bool) or raw <= 0:
        return 0
    low, high = DECISION_CONTEXT_KNOB_LIMITS[key]
    return max(low, min(high, raw))


def resolve_decision_context_limits(
    settings: Any = None,
    provider: Any = None,
    *,
    astrbot_context: Any = None,
) -> dict[str, Any]:
    """Resolve effective decision context limits from 3-tier defaults + independent manual knobs.

    Zero hidden coupling: each of the 5 knobs (2 main + 3 sub-scene overrides) resolves
    independently from its own ``0 = auto`` tier default or explicit manual integer.
    """
    tier = resolve_decision_capability_tier(settings, provider=provider, astrbot_context=astrbot_context)
    profile = DECISION_TIER_PROFILES[tier]

    cfg_private = _coerce_context_knob(settings, "decision_private_context_messages")
    cfg_group = _coerce_context_knob(settings, "decision_group_context_messages")
    cfg_debounce = _coerce_context_knob(settings, "decision_debounce_context_messages")
    cfg_proactive = _coerce_context_knob(settings, "decision_proactive_context_messages")
    cfg_background = _coerce_context_knob(settings, "decision_background_context_messages")

    eff_private = cfg_private if cfg_private > 0 else int(profile["private_messages"])
    eff_group = cfg_group if cfg_group > 0 else int(profile["group_messages"])
    eff_debounce = cfg_debounce if cfg_debounce > 0 else int(profile["debounce_messages"])
    eff_proactive = cfg_proactive if cfg_proactive > 0 else int(profile["proactive_messages"])
    eff_background = cfg_background if cfg_background > 0 else int(profile["background_messages"])

    group_bot_msgs = max(4, min(24, round(eff_group * 0.44)))
    post_gen_group_msgs = max(8, min(20, round(eff_group * 0.45)))

    return {
        "tier": tier,
        "tier_label": str(profile["label"]),
        "auto_private_messages": int(profile["private_messages"]),
        "auto_group_messages": int(profile["group_messages"]),
        "auto_debounce_messages": int(profile["debounce_messages"]),
        "auto_proactive_messages": int(profile["proactive_messages"]),
        "auto_background_messages": int(profile["background_messages"]),
        "configured_private_messages": cfg_private,
        "configured_group_messages": cfg_group,
        "configured_debounce_messages": cfg_debounce,
        "configured_proactive_messages": cfg_proactive,
        "configured_background_messages": cfg_background,
        "private_messages": eff_private,
        "group_messages": eff_group,
        "group_member_messages": eff_group,
        "group_bot_messages": group_bot_msgs,
        "post_gen_group_messages": post_gen_group_msgs,
        "debounce_messages": eff_debounce,
        "proactive_messages": eff_proactive,
        "background_messages": eff_background,
        "private_msg_chars": int(profile["private_msg_chars"]),
        "group_msg_chars": int(profile["group_msg_chars"]),
        "debounce_msg_chars": int(profile["debounce_msg_chars"]),
        "proactive_msg_chars": int(profile["proactive_msg_chars"]),
        "background_msg_chars": int(profile["background_msg_chars"]),
        "auto_max_questions": int(profile["auto_max_questions"]),
        "auto_max_batch_tokens": int(profile["auto_max_batch_tokens"]),
        "shared_prefix": bool(profile["shared_prefix"]),
        "safe_state_tokens": int(profile["safe_state_tokens"]),
    }


class LayaSettingsError(ValueError):
    def __init__(self, code: str, reason: str):
        super().__init__(reason)
        self.code = code
        self.reason = reason


def _endpoint_path(value: str) -> str | None:
    """Return the URL path, or None when the address is unusable.

    Scheme and host validation stays in the HTTP client; a malformed address
    must not become a settings error that blocks saving unrelated fields.
    """
    try:
        return urlsplit(value).path.rstrip("/")
    except ValueError:
        return None


def role_storage_key(target_id: object, role_id: object) -> str:
    raw = f"{target_id or 'installation'}\0{role_id or 'default'}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _model_cache_dir() -> Path:
    configured = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if configured:
        return Path(configured).expanduser()
    home = Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface")).expanduser()
    return home / "hub"


def _has_multilingual_model(snapshot: Path) -> bool:
    return checkpoint_ready(snapshot / "multilingual")


def checkpoint_ready(model: Path) -> bool:
    required_files = (
        model / "rl_agent_config.json",
        model / "model.safetensors",
        model / "tokenizer" / "tokenizer.json",
        model / "encoder" / "config.json",
    )
    return all(path.is_file() for path in required_files)


def cached_multilingual_model() -> Path | None:
    """Find complete installed weights without contacting the model repository."""
    repository = _model_cache_dir() / MODEL_REPOSITORY
    snapshots = repository / "snapshots"
    try:
        reference = repository / "refs" / "main"
        if reference.is_file():
            revision = reference.read_text(encoding="utf-8").strip()
            if revision and Path(revision).name == revision:
                preferred = snapshots / revision
                if _has_multilingual_model(preferred):
                    return preferred / "multilingual"
        complete = [snapshot for snapshot in snapshots.iterdir()
                    if snapshot.is_dir() and _has_multilingual_model(snapshot)]
        if complete:
            return max(complete, key=lambda path: (path.stat().st_mtime_ns, path.name)) / "multilingual"
    except (OSError, UnicodeError):
        pass
    return None


def _clean_windows_path(value: str) -> str:
    """Strip Windows extended-length path prefixes (\\?\\ and \\?\\UNC\\)."""
    text = str(value)
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[8:]
    if text.startswith("\\\\?\\"):
        return text[4:]
    return text


def _pip_command(arguments) -> str:
    executable = _clean_windows_path(str(Path(sys.executable).resolve()))
    if os.name == "nt":
        quote = lambda value: "'" + value.replace("'", "''") + "'"
        parts = [str(item) if str(item) in {"install", "--no-deps"} else quote(str(item))
                 for item in arguments]
        return f"& {quote(executable)} -m pip " + " ".join(parts)
    return shlex.quote(executable) + " -m pip " + " ".join(shlex.quote(str(item)) for item in arguments)


def _install_command() -> str:
    # Installing the package normally lets pip replace an existing CUDA torch
    # wheel with the CPU wheel from PyPI. Keep the package install dependency
    # free and install only its non-torch runtime dependencies afterwards.
    return (_pip_command(["install", "--no-deps", "laya==0.4.0"]) + "; "
            + _pip_command(["install", "transformers>=4.48.0", "safetensors>=0.4.0",
                            "huggingface_hub>=0.20.0", "numpy>=1.20.0"]))


def _remote_commands() -> tuple[str, str]:
    executable = _clean_windows_path(str(Path(sys.executable).resolve()))
    install = (_pip_command(["install", "--no-deps", "laya==0.4.0"]) + "; "
               + _pip_command(["install", "transformers>=4.48.0", "safetensors>=0.4.0",
                               "huggingface_hub>=0.20.0", "numpy>=1.20.0",
                               "fastapi>=0.110.0", "uvicorn>=0.27.0",
                               "python-multipart>=0.0.9"]))
    if os.name == "nt":
        quote = lambda value: "'" + value.replace("'", "''") + "'"
        start = f"$env:LAYA_DEFAULT_MODEL='multilingual'; & {quote(executable)} -m laya.serve"
    else:
        start = f"LAYA_DEFAULT_MODEL=multilingual {shlex.quote(executable)} -m laya.serve"
    return install, start


def _package_status() -> tuple[bool, str]:
    try:
        installed = importlib.util.find_spec("laya") is not None
    except (ImportError, ValueError):
        installed = False
    try:
        version = importlib.metadata.version("laya")
    except importlib.metadata.PackageNotFoundError:
        version = ""
    return installed, version


class LayaSettingsStore:
    def __init__(self, root: Path, target_id: object = "installation", role_id: object = "default"):
        self.root = Path(root).resolve()
        # Historical arguments remain accepted; every target and persona uses
        # one installation-wide configuration.
        self.directory = self.root / "decision"
        self.path = self.directory / "settings.json"

    def _source_path(self):
        if self.path.exists():
            return self.path
        roles_dir = self.directory / "roles"
        if not roles_dir.is_dir():
            return None
        legacy = tuple(roles_dir.glob("*.json"))
        # Select the last saved user choice consistently for every caller.
        # Legacy originals are kept intact, including any older overrides.
        return max(legacy, key=lambda path: (path.stat().st_mtime_ns, path.name)) if legacy else None

    def _read_uncached(self, source: Path | None) -> dict:
        if source is None:
            return {**DEFAULTS, "decision_fields": dict(DEFAULT_DECISION_FIELDS), "revision": "initial"}
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as error:
            raise LayaSettingsError("laya_config_unreadable", "Laya 配置不可读取") from error
        if type(data) is not dict:
            raise LayaSettingsError("laya_config_invalid", "Laya 配置格式无效")
        raw_fields = data.get("decision_fields", {})
        if type(raw_fields) is not dict or set(raw_fields) - set(DEFAULT_DECISION_FIELDS):
            raise LayaSettingsError("laya_config_invalid", "decision_fields 配置无效")
        values = {**DEFAULTS, **{key: data.get(key, default) for key, default in DEFAULTS.items()
                                 if key not in ("decision_fields", "custom_headers")}}
        raw_headers = data.get("custom_headers", {})
        values["custom_headers"] = dict(raw_headers) if type(raw_headers) is dict else raw_headers
        values["decision_fields"] = {**DEFAULT_DECISION_FIELDS, **raw_fields}
        # Read the first integration's mode-less settings as a remote endpoint setup.
        if "mode" not in data and values["endpoint"]:
            values["mode"] = "remote"
        revision = data.get("revision")
        values["revision"] = revision if type(revision) is str and revision else hashlib.sha256(
            json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        self._validate(values)
        return values

    def _stat_signature(self, source: Path | None) -> tuple[Path | None, int, int]:
        if source is None:
            return (None, -1, -1)
        try:
            st = source.stat()
            return (source, int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            return (source, -2, -2)

    def _read(self) -> dict:
        cache_key = self.path
        try:
            st = self.path.stat()
            source: Path | None = self.path
            sig_source: Path | None = self.path
            sig_mtime = int(st.st_mtime_ns)
            sig_size = int(st.st_size)
        except OSError:
            source = self._source_path()
            sig_source, sig_mtime, sig_size = self._stat_signature(source)
        now = monotonic()
        with _SETTINGS_LOCK:
            cached = _RAW_CACHE.get(cache_key)
            if (cached is not None
                    and cached[0] == sig_source
                    and cached[1] == sig_mtime
                    and cached[2] == sig_size
                    and sig_mtime >= -1):
                _RAW_CACHE[cache_key] = (cached[0], cached[1], cached[2], cached[3], now)
                return _copy_settings_values(cached[3])
        values = self._read_uncached(source)
        if sig_mtime >= -1:
            with _SETTINGS_LOCK:
                _RAW_CACHE[cache_key] = (sig_source, sig_mtime, sig_size, _copy_settings_values(values), now)
        return values

    def raw_fast(self, *, max_age_seconds: float = _RAW_FAST_DEFAULT_MAX_AGE_SECONDS) -> dict:
        """Pure-memory cached read for hot-path readiness checks (0 syscalls on cache hit)."""
        if max_age_seconds > 0:
            now = monotonic()
            with _SETTINGS_LOCK:
                cached = _RAW_CACHE.get(self.path)
                if cached is not None and (now - cached[4]) <= max_age_seconds:
                    return _copy_settings_values(cached[3])
        return self._read()

    @staticmethod
    def _validate(values: dict) -> None:
        if type(values["enabled"]) is not bool:
            raise LayaSettingsError("laya_config_invalid", "enabled 必须是布尔值")
        # MODE_MODELS is the one enumeration of selectable backends; validating
        # against a hand-written subset here silently rejects every backend it
        # forgot. Keep this reference instead of listing values again.
        if values["mode"] not in MODE_MODELS:
            raise LayaSettingsError("laya_config_invalid",
                                    "mode 必须是 " + "、".join(MODE_MODELS))
        if values.get("request_format", "native") not in {"native", "cloudflare"}:
            raise LayaSettingsError("laya_config_invalid", "request_format 必须是 native 或 cloudflare")
        for key in (
            "endpoint", "api_key", "local_model_path", "remote_model", "astrbot_provider_id",
            "fallback_astrbot_provider_id", "fallback_endpoint", "fallback_api_key", "fallback_remote_model",
        ):
            limit = 256 if key in {
                "remote_model", "astrbot_provider_id",
                "fallback_astrbot_provider_id", "fallback_remote_model",
            } else 4096
            if type(values[key]) is not str or len(values[key]) > limit:
                raise LayaSettingsError("laya_config_invalid", f"{key} 配置无效")
        values["endpoint"] = values["endpoint"].strip()
        values["fallback_endpoint"] = values["fallback_endpoint"].strip()
        values["remote_model"] = values["remote_model"].strip()
        values["api_key"] = _normalize_api_key(values["api_key"])
        values["fallback_api_key"] = _normalize_api_key(values["fallback_api_key"])
        values["astrbot_provider_id"] = values["astrbot_provider_id"].strip()
        values["fallback_astrbot_provider_id"] = values["fallback_astrbot_provider_id"].strip()
        values["fallback_remote_model"] = values["fallback_remote_model"].strip()
        fb_mode = values.get("fallback_mode", "")
        if type(fb_mode) is not str or (fb_mode and fb_mode not in MODE_MODELS):
            raise LayaSettingsError("laya_config_invalid", "fallback_mode 必须是空或有效接入方式")
        values["fallback_mode"] = fb_mode.strip()
        # An empty address is valid and means "no proxy": the Laya client then
        # falls back to a direct connection, exactly like leaving it unset.
        proxy = values["proxy"]
        if type(proxy) is not str or len(proxy) > 2048:
            raise LayaSettingsError("laya_config_invalid", PROXY_INVALID)
        proxy = proxy.strip().rstrip("/")
        if proxy:
            try:
                parsed = urlsplit(proxy)
                hostname = parsed.hostname
                parsed.port
            except ValueError as error:
                raise LayaSettingsError("laya_config_invalid", PROXY_INVALID) from error
            if (parsed.scheme not in {"http", "https"} or not hostname
                    or parsed.username is not None or parsed.password is not None
                    or parsed.fragment or "#" in proxy):
                raise LayaSettingsError("laya_config_invalid", PROXY_INVALID)
        values["proxy"] = proxy
        # An empty endpoint keeps the historical contract: the missing address
        # is reported when a request is attempted, not while saving the mode.
        if values["endpoint"].strip():
            path = _endpoint_path(values["endpoint"].strip())
            if path is not None:
                if values["mode"] == "remote" and path.endswith("/v1/chat/completions"):
                    raise LayaSettingsError("laya_config_invalid", SYSTEMONE_ENDPOINT_REQUIRED)
                if values["mode"] == "jev" and path.endswith("/v1/systemone"):
                    raise LayaSettingsError("laya_config_invalid", CHAT_COMPLETIONS_ENDPOINT_REQUIRED)
                if values["mode"] == "workers_ai" and ("/v1/" in path or path.endswith("/v1")):
                    raise LayaSettingsError("laya_config_invalid", WORKERS_AI_ENDPOINT_REQUIRED)
                if values["mode"] == "gemini_decision" and (
                        path.endswith("/v1/systemone") or path.endswith("/v1/chat/completions")):
                    raise LayaSettingsError("laya_config_invalid", GEMINI_DECISION_ENDPOINT_REQUIRED)
        if values["fallback_endpoint"].strip():
            fb_path = _endpoint_path(values["fallback_endpoint"].strip())
            eff_fb_mode = values["fallback_mode"] or values["mode"]
            if fb_path is not None:
                if eff_fb_mode == "remote" and fb_path.endswith("/v1/chat/completions"):
                    raise LayaSettingsError("laya_config_invalid", SYSTEMONE_ENDPOINT_REQUIRED)
                if eff_fb_mode == "jev" and fb_path.endswith("/v1/systemone"):
                    raise LayaSettingsError("laya_config_invalid", CHAT_COMPLETIONS_ENDPOINT_REQUIRED)
                if eff_fb_mode == "workers_ai" and ("/v1/" in fb_path or fb_path.endswith("/v1")):
                    raise LayaSettingsError("laya_config_invalid", WORKERS_AI_ENDPOINT_REQUIRED)
                if eff_fb_mode == "gemini_decision" and (
                        fb_path.endswith("/v1/systemone") or fb_path.endswith("/v1/chat/completions")):
                    raise LayaSettingsError("laya_config_invalid", GEMINI_DECISION_ENDPOINT_REQUIRED)
        raw_timeout = values["timeout_seconds"]
        if (isinstance(raw_timeout, bool)
                or not isinstance(raw_timeout, (int, float))
                or not math.isfinite(float(raw_timeout))
                or not 1.0 <= float(raw_timeout) <= 300.0):
            raise LayaSettingsError("laya_config_invalid", "timeout_seconds 超出范围")
        rounded_timeout = round(float(raw_timeout), 2)
        values["timeout_seconds"] = int(rounded_timeout) if rounded_timeout.is_integer() else rounded_timeout
        threshold = values["followup_confidence_threshold"]
        if type(threshold) is not int or not 0 <= threshold <= 100:
            raise LayaSettingsError("laya_config_invalid", "followup_confidence_threshold 超出范围")
        if type(values.get("turn_intent_bundle_enabled", False)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "turn_intent_bundle_enabled 必须是布尔值")
        if type(values.get("lane_isolation_enabled", True)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "lane_isolation_enabled 必须是布尔值")
        if type(values.get("multimodal_image_enabled", True)) is not bool:
            raise LayaSettingsError("laya_config_invalid", "multimodal_image_enabled 必须是布尔值")
        fg_conc = values.get("foreground_max_concurrency", 8)
        if type(fg_conc) is not int or isinstance(fg_conc, bool) or not 1 <= fg_conc <= 32:
            raise LayaSettingsError("laya_config_invalid", "foreground_max_concurrency 超出范围")
        bg_conc = values.get("background_max_concurrency", 2)
        if type(bg_conc) is not int or isinstance(bg_conc, bool) or not 1 <= bg_conc <= 8:
            raise LayaSettingsError("laya_config_invalid", "background_max_concurrency 超出范围")
        breaker_thr = values.get("breaker_failure_threshold", 3)
        if type(breaker_thr) is not int or isinstance(breaker_thr, bool) or not 2 <= breaker_thr <= 10:
            raise LayaSettingsError("laya_config_invalid", "breaker_failure_threshold 超出范围")
        breaker_cd = values.get("breaker_cooldown_seconds", 15)
        if type(breaker_cd) is not int or isinstance(breaker_cd, bool) or not 5 <= breaker_cd <= 120:
            raise LayaSettingsError("laya_config_invalid", "breaker_cooldown_seconds 超出范围")
        max_retries = values.get("max_retries", 0)
        if type(max_retries) is not int or isinstance(max_retries, bool) or not 0 <= max_retries <= 2:
            raise LayaSettingsError("laya_config_invalid", "max_retries 超出范围")
        raw_headers = values.get("custom_headers", {})
        if type(raw_headers) is not dict or len(raw_headers) > _MAX_CUSTOM_HEADERS:
            raise LayaSettingsError("laya_config_invalid", "custom_headers 配置无效")
        cleaned_headers: dict[str, str] = {}
        for h_key, h_val in raw_headers.items():
            if (type(h_key) is not str or not _CUSTOM_HEADER_NAME_RE.fullmatch(h_key.strip())
                    or type(h_val) is not str or len(h_val) > _MAX_CUSTOM_HEADER_VALUE_CHARS
                    or "\r" in h_val or "\n" in h_val):
                raise LayaSettingsError("laya_config_invalid", "custom_headers 键值格式无效")
            cleaned_headers[h_key.strip()] = h_val.strip()
        values["custom_headers"] = cleaned_headers
        max_q = values.get("max_questions_per_request", 0)
        if type(max_q) is not int or isinstance(max_q, bool) or not 0 <= max_q <= 256:
            raise LayaSettingsError("laya_config_invalid", "max_questions_per_request 超出范围")
        max_bt = values.get("max_batch_tokens", 0)
        if type(max_bt) is not int or isinstance(max_bt, bool) or not 0 <= max_bt <= 1_000_000:
            raise LayaSettingsError("laya_config_invalid", "max_batch_tokens 超出范围")
        for knob_key, (low, high) in DECISION_CONTEXT_KNOB_LIMITS.items():
            knob_val = values.get(knob_key, 0)
            if (
                type(knob_val) is not int
                or isinstance(knob_val, bool)
                or (knob_val != 0 and not low <= knob_val <= high)
            ):
                raise LayaSettingsError(
                    "laya_config_invalid",
                    f"{knob_key} 必须为 0（自动）或 {low}–{high} 之间的整数",
                )
        fields = values["decision_fields"]
        if type(fields) is not dict or set(fields) != set(DEFAULT_DECISION_FIELDS) or any(
                type(value) is not bool for value in fields.values()):
            raise LayaSettingsError("laya_config_invalid", "decision_fields 必须为每项决策提供布尔值")

    def read(self) -> dict:
        values = self._read()
        installed, version = _package_status()
        cache_dir = _model_cache_dir()
        model_cache_ready = checkpoint_ready(Path(values["local_model_path"]).expanduser()) if values["local_model_path"].strip() else cached_multilingual_model() is not None
        remote_install_command, remote_start_command = _remote_commands()
        return {
            "configuration_scope": "global",
            "enabled": values["enabled"],
            "mode": values["mode"],
            "request_format": values.get("request_format", "native"),
            "local_model_path": values["local_model_path"],
            "endpoint": values["endpoint"],
            "remote_model": values["remote_model"],
            "astrbot_provider_id": values.get("astrbot_provider_id", ""),
            "default_model": values["remote_model"] or MODE_MODELS[values["mode"]],
            "api_key_set": bool(values["api_key"]),
            "api_key_hint": mask_secret(values["api_key"]),
            # The page prefills the saved address so the operator can see whether
            # Laya's requests are tunnelled. A proxy route is not a credential, so
            # it is reported verbatim; `proxy_set` stays for callers that only
            # need the boolean.
            "proxy": values["proxy"],
            "proxy_set": bool(values["proxy"]),
            "timeout_seconds": values["timeout_seconds"],
            "followup_confidence_threshold": values["followup_confidence_threshold"],
            "turn_intent_bundle_enabled": values["turn_intent_bundle_enabled"],
            "lane_isolation_enabled": values["lane_isolation_enabled"],
            "foreground_max_concurrency": values["foreground_max_concurrency"],
            "background_max_concurrency": values["background_max_concurrency"],
            "max_questions_per_request": values["max_questions_per_request"],
            "max_batch_tokens": values["max_batch_tokens"],
            "decision_private_context_messages": values["decision_private_context_messages"],
            "decision_group_context_messages": values["decision_group_context_messages"],
            "decision_debounce_context_messages": values["decision_debounce_context_messages"],
            "decision_proactive_context_messages": values["decision_proactive_context_messages"],
            "decision_background_context_messages": values["decision_background_context_messages"],
            "multimodal_image_enabled": values["multimodal_image_enabled"],
            "breaker_failure_threshold": values["breaker_failure_threshold"],
            "breaker_cooldown_seconds": values["breaker_cooldown_seconds"],
            "fallback_astrbot_provider_id": values["fallback_astrbot_provider_id"],
            "fallback_mode": values["fallback_mode"],
            "fallback_endpoint": values["fallback_endpoint"],
            "fallback_api_key_set": bool(values["fallback_api_key"]),
            "fallback_api_key_hint": mask_secret(values["fallback_api_key"]),
            "fallback_remote_model": values["fallback_remote_model"],
            "max_retries": values["max_retries"],
            "custom_headers": dict(values["custom_headers"]),
            "decision_fields": dict(values["decision_fields"]),
            "package_installed": installed,
            "package_version": version,
            "model_cache_ready": model_cache_ready,
            "model_cache_path": _clean_windows_path(str(cache_dir)),
            "python_executable": _clean_windows_path(str(Path(sys.executable).resolve())),
            "install_command": _install_command(),
            "remote_install_command": remote_install_command,
            "remote_start_command": remote_start_command,
            "revision": values["revision"],
        }

    def raw(self) -> dict:
        return self._read()

    def update(self, revision: object, changes: object) -> dict:
        with _SETTINGS_LOCK:
            return self._update(revision, changes)

    def _update(self, revision: object, changes: object) -> dict:
        current = self._read()
        if type(revision) is not str or revision != current["revision"]:
            raise LayaSettingsError("laya_config_conflict", "Laya 配置已变化，请刷新后再保存")
        if type(changes) is not dict or not changes or set(changes) - ALLOWED_UPDATE_KEYS:
            raise LayaSettingsError("laya_config_invalid", "Laya 配置字段无效")
        next_values = {**current, **{k: v for k, v in changes.items() if k not in ALLOWED_CLEAR_KEYS}}
        if "decision_fields" in changes:
            if type(changes["decision_fields"]) is not dict:
                raise LayaSettingsError("laya_config_invalid", "decision_fields 配置无效")
            next_values["decision_fields"] = {**current["decision_fields"], **changes["decision_fields"]}
        for secret_key in ("api_key", "fallback_api_key"):
            clear_key = f"clear_{secret_key}"
            clear_flag = changes.get(clear_key, False)
            if clear_key in changes and type(clear_flag) is not bool:
                raise LayaSettingsError("laya_config_invalid", f"{clear_key} 配置无效")
            normalized_secret = ""
            if secret_key in changes:
                if type(changes[secret_key]) is not str or len(changes[secret_key]) > 4096:
                    raise LayaSettingsError("laya_config_invalid", f"{secret_key} 配置无效")
                normalized_secret = _normalize_api_key(changes[secret_key])
            if clear_flag and normalized_secret:
                raise LayaSettingsError("laya_config_invalid", f"不能同时填写新的 {secret_key} 并请求清除")
            if clear_flag:
                next_values[secret_key] = ""
            elif secret_key in changes:
                next_values[secret_key] = current[secret_key] if normalized_secret == "" else normalized_secret
        # `proxy` follows the opposite rule. The page echoes the saved address, so
        # a key that is present but empty is the operator's "direct connection"
        # choice and must be stored as such; only a missing key keeps the current
        # value, which the merge above already handled.
        self._validate(next_values)
        next_values["revision"] = uuid4().hex
        self._write(next_values)
        return self.read()

    def _write(self, values: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name("." + self.path.name + "." + uuid4().hex + ".tmp")
        payload = json.dumps(values, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)
        sig_source, sig_mtime, sig_size = self._stat_signature(self.path)
        now = monotonic()
        with _SETTINGS_LOCK:
            if sig_mtime >= 0:
                _RAW_CACHE[self.path] = (sig_source, sig_mtime, sig_size, _copy_settings_values(values), now)
            else:
                _RAW_CACHE.pop(self.path, None)
