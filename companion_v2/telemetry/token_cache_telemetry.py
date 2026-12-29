"""Pure-domain zero-config Token & KV-Cache Telemetry and Diagnosis Engine.

Hexagonal boundary: strictly standard-library Python with ZERO ``astrbot`` or
``astrbot_host`` imports. Designed to capture real KV-cache usage across the
four major model protocols (OpenAI / OpenAI-compatible, Anthropic, DeepSeek,
and Gemini), fold >64KB binary/base64 payloads safely without leaking secrets,
persist compact rolling JSONL records with zero SQLite lock contention, and
diagnose exact Chinese cache-miss root causes across consecutive session turns.
"""

from __future__ import annotations

from collections import Counter, OrderedDict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import atexit
import hashlib
import json
import math
from pathlib import Path
import re
import threading
import time
from typing import Any
from uuid import uuid4
from weakref import WeakSet


BINARY_FOLD_THRESHOLD_BYTES = 64 * 1024  # 64 KiB
DEFAULT_RETENTION_DAYS = 30
DEFAULT_MAX_IN_MEMORY_EVENTS = 12000
DEFAULT_MAX_DAILY_FILE_BYTES = 16 * 1024 * 1024  # 16 MiB safety cap per day shard
DEFAULT_MAX_PENDING_WRITES = 4096
DEFAULT_WRITER_IDLE_SECONDS = 15.0
MAX_CACHED_STORES = 32
DEFAULT_CACHE_TTL_SECONDS = 300  # 5 min common KV-cache warm TTL

VALID_RANGES: dict[str, timedelta] = {
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}

TASK_KIND_LABELS: dict[str, str] = {
    "main_chat": "主对话聊天",
    "decision_laya": "Laya 判断决策",
    "vision": "视觉看图理解",
    "proactive": "主动联系与生活",
    "memory": "记忆整理与检索",
    "background": "后台任务",
}

PROTOCOL_LABELS: dict[str, str] = {
    "openai": "OpenAI 协议",
    "anthropic": "Anthropic 协议",
    "deepseek": "DeepSeek 协议",
    "gemini": "Gemini 协议",
    "normalized": "标准回执",
    "unknown": "未知协议",
}

CACHE_CAUSE_META: dict[str, dict[str, str]] = {
    "zone_a_changed": {
        "label": "系统提示词（Zone A）前缀变动",
        "severity": "high",
        "hint": "检测到系统提示词前缀哈希发生变化，通常由每轮变化的时钟、实时状态或动态文本混入 Zone A 导致；建议将动态片段移至消息末尾，保持系统前缀字节级稳定。",
    },
    "tools_changed": {
        "label": "工具声明列表发生抖动",
        "severity": "high",
        "hint": "发送给模型的工具声明集合或顺序发生了增删重排，触发了服务端 KV 缓存前缀重建；建议保持固定工具表与稳定排序。",
    },
    "zone_b_prefix_diverged": {
        "label": "历史对话头部发生截断或重排",
        "severity": "high",
        "hint": "历史上下文头部发生了滑窗裁剪或旧消息改写，破坏了连续热前缀；建议启用「热缓存异步对话压缩」按锚点整段归档，避免每轮删头。",
    },
    "provider_or_model_switched": {
        "label": "渠道或模型发生切换",
        "severity": "high",
        "hint": "连续轮次切换了渠道或模型标识，KV 缓存无法跨节点共享；非故障回退场景下建议保持同一会话绑定稳定线路。",
    },
    "missing_prompt_cache_key": {
        "label": "未传递或未启用 prompt_cache_key",
        "severity": "medium",
        "hint": "请求未携带粘性缓存路由键（prompt_cache_key），多副本推理节点容易路由漂移；建议确认渠道支持并透传稳定的会话缓存键。",
    },
    "ttl_expired": {
        "label": "间隔超过缓存 TTL 自然冷却过期",
        "severity": "info",
        "hint": "距离上一轮调用已超过服务端 KV 缓存保活窗口，属于正常的自然冷却；连续对话的下一轮将自动恢复命中。",
    },
    "missing_cache_telemetry": {
        "label": "中转或接口未返回 cached_tokens 统计字段",
        "severity": "medium",
        "hint": "上游响应未包含缓存命中计数字段（如 cached_tokens / cache_read_input_tokens），不代表实际未命中缓存；可核对中转站是否透传完整 usage 明细。",
    },
    "upstream_replica_or_eviction": {
        "label": "上游节点路由漂移或缓存被提前驱逐",
        "severity": "info",
        "hint": "本轮 Zone A 系统前缀、工具表与历史头部指纹均保持完全一致，且未超过常规缓存保活窗口；缓存归零通常由上游中转多节点或多账号池轮询未命中同一缓存副本，或服务端高峰期提前驱逐导致。",
    },
}

_DATA_URI_BASE64_RE = re.compile(
    r"data:[a-zA-Z0-9.+_-]+/[a-zA-Z0-9.+_-]+(?:;[a-zA-Z0-9=._-]+)*;base64,[A-Za-z0-9+/=\s]{64,}",
    re.ASCII,
)
_RAW_BASE64_BLOB_RE = re.compile(r"^[A-Za-z0-9+/=\r\n]{2048,}$")
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{12,}\b", re.IGNORECASE),
    re.compile(r"\bsk-(?:proj-|ant-|or-|live-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"(?i)(?:api[_-]?key|authorization|x-api-key)\s*[:=]\s*['\"]?[A-Za-z0-9._~+/-]{12,}['\"]?"),
)
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.:/@+\-]")
_DATE_SHARD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.jsonl$")


def _attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _nonneg_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and math.isfinite(value) and value >= 0 and value.is_integer():
        return int(value)
    return None


def _nonneg_ms(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0:
        return int(round(value))
    return None


def _short_sha256_bytes(data: bytes, length: int = 16) -> str:
    return hashlib.sha256(data).hexdigest()[:length]


def _short_sha256_text(text: str, length: int = 16) -> str:
    return _short_sha256_bytes(text.encode("utf-8", errors="replace"), length=length)


def _format_folded_binary(byte_len: int, raw_bytes: bytes) -> str:
    return f"<folded-binary size={byte_len} sha256={_short_sha256_bytes(raw_bytes, 16)}>"


def sanitize_identifier(value: Any, *, max_len: int = 128) -> str:
    """Keep identifiers safe for telemetry storage (zero secrets or control chars)."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text:
        return ""
    for pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            return f"redacted:{_short_sha256_text(text, 8)}"
    cleaned = _SAFE_ID_RE.sub("", text)[:max_len]
    return cleaned


def scrub_secrets(text: str) -> str:
    """Redact API keys and bearer tokens from any diagnostic string."""
    if not text:
        return ""
    result = text
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result


def fold_large_payload(
    value: Any,
    *,
    threshold_bytes: int = BINARY_FOLD_THRESHOLD_BYTES,
    _depth: int = 0,
) -> Any:
    """Fold >64KB strings/bytes and base64 data URIs into compact deterministic tokens.

    Guarantees zero memory bloat and zero raw binary/secret retention.
    """
    if _depth > 16:
        return "<folded-depth-limit>"
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return _format_folded_binary(len(raw), raw)
    if isinstance(value, str):
        if _DATA_URI_BASE64_RE.search(value):
            def _replace_uri(match: re.Match[str]) -> str:
                seg = match.group(0).encode("utf-8", errors="replace")
                return _format_folded_binary(len(seg), seg)

            folded = _DATA_URI_BASE64_RE.sub(_replace_uri, value)
            raw_folded = folded.encode("utf-8", errors="replace")
            if len(raw_folded) > threshold_bytes:
                return _format_folded_binary(len(raw_folded), raw_folded)
            return scrub_secrets(folded)
        raw_bytes = value.encode("utf-8", errors="replace")
        if len(raw_bytes) > threshold_bytes:
            return _format_folded_binary(len(raw_bytes), raw_bytes)
        if len(value) >= 2048 and _RAW_BASE64_BLOB_RE.fullmatch(value.strip()):
            return _format_folded_binary(len(raw_bytes), raw_bytes)
        return scrub_secrets(value)
    if isinstance(value, Mapping):
        return {
            str(k): fold_large_payload(v, threshold_bytes=threshold_bytes, _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [
            fold_large_payload(item, threshold_bytes=threshold_bytes, _depth=_depth + 1)
            for item in value
        ]
    return value


def resolve_known_task_kind(raw_kind: Any) -> str | None:
    """Resolve a canonical task kind or known internal task prefix, returning None for unknown garbage."""
    if not isinstance(raw_kind, str):
        return None
    key = raw_kind.strip().lower()
    if not key:
        return None
    if key in TASK_KIND_LABELS:
        return key
    if key.startswith(("laya", "decision.", "decision_", "semantic_decision")):
        return "decision_laya"
    if any(
        token in key
        for token in (
            "vision",
            "image_narration",
            "image_caption",
            "image_review",
            "video_narration",
            "screen.",
            "camera",
            "draw_guess",
            "ocr",
        )
    ):
        return "vision"
    if key.startswith(("conversation.reply", "conversation.astrbot_core", "conversation.poke", "main_chat", "chat.")):
        return "main_chat"
    if key.startswith(("memory.", "memory_")):
        return "memory"
    if key.startswith(
        (
            "proactive.",
            "calendar.",
            "role.calendar",
            "role.journal",
            "role.state",
            "role.growth",
            "role.reading",
            "role.self_review",
            "reality_touch",
            "reality.text",
            "wakeup_",
        )
    ):
        return "proactive"
    if key.startswith(
        (
            "background.",
            "background_",
            "role.expression",
            "content.",
            "image.prompt",
            "conversation.",
            "aux.",
            "stateless.",
        )
    ):
        return "background"
    return None


def normalize_task_kind(raw_kind: Any) -> str:
    """Map internal plugin task kinds into the 6 user-facing telemetry categories."""
    return resolve_known_task_kind(raw_kind) or "background"


def task_kind_label(task_kind: str) -> str:
    normalized = normalize_task_kind(task_kind)
    return TASK_KIND_LABELS.get(normalized, TASK_KIND_LABELS["background"])


@dataclass(frozen=True)
class ExtractedTokenUsage:
    """Normalized KV-cache and token usage extracted from any supported LLM protocol."""

    protocol: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_creation_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None
    cache_field_present: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_input_tokens": self.cached_input_tokens,
            "cache_creation_tokens": self.cache_creation_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "total_tokens": self.total_tokens,
            "cache_field_present": self.cache_field_present,
        }


def _extract_from_usage_obj(usage_obj: Any, *, is_gemini_meta: bool = False) -> ExtractedTokenUsage | None:
    if usage_obj is None:
        return None

    # 1. Gemini (snake_case & camelCase usage_metadata)
    gem_prompt = _nonneg_int(_attr_or_key(usage_obj, "prompt_token_count"))
    if gem_prompt is None:
        gem_prompt = _nonneg_int(_attr_or_key(usage_obj, "promptTokenCount"))
    gem_cached = _nonneg_int(_attr_or_key(usage_obj, "cached_content_token_count"))
    if gem_cached is None:
        gem_cached = _nonneg_int(_attr_or_key(usage_obj, "cachedContentTokenCount"))
    gem_cand = _nonneg_int(_attr_or_key(usage_obj, "candidates_token_count"))
    if gem_cand is None:
        gem_cand = _nonneg_int(_attr_or_key(usage_obj, "candidatesTokenCount"))
    gem_thoughts = _nonneg_int(_attr_or_key(usage_obj, "thoughts_token_count"))
    if gem_thoughts is None:
        gem_thoughts = _nonneg_int(_attr_or_key(usage_obj, "thoughtsTokenCount"))
    gem_tool_prompt = _nonneg_int(_attr_or_key(usage_obj, "tool_use_prompt_token_count"))
    if gem_tool_prompt is None:
        gem_tool_prompt = _nonneg_int(_attr_or_key(usage_obj, "toolUsePromptTokenCount"))
    gem_total = _nonneg_int(_attr_or_key(usage_obj, "total_token_count"))
    if gem_total is None:
        gem_total = _nonneg_int(_attr_or_key(usage_obj, "totalTokenCount"))

    if is_gemini_meta or any(v is not None for v in (gem_prompt, gem_cached, gem_cand, gem_thoughts, gem_total)):
        inputs = (gem_prompt + (gem_tool_prompt or 0)) if gem_prompt is not None else None
        outputs = (gem_cand + (gem_thoughts or 0)) if gem_cand is not None else (gem_thoughts if gem_thoughts is not None else None)
        cache_present = gem_cached is not None
        cached = gem_cached
        if inputs is not None and cached is not None and cached > inputs:
            cached = None
            cache_present = False
        total = gem_total if gem_total is not None else (
            inputs + outputs if inputs is not None and outputs is not None else None
        )
        return ExtractedTokenUsage(
            protocol="gemini",
            input_tokens=inputs,
            output_tokens=outputs,
            cached_input_tokens=cached,
            cache_creation_tokens=None,
            reasoning_tokens=gem_thoughts,
            total_tokens=total,
            cache_field_present=cache_present,
        )

    # 2. DeepSeek (prompt_cache_hit_tokens / prompt_cache_miss_tokens)
    ds_hit = _nonneg_int(_attr_or_key(usage_obj, "prompt_cache_hit_tokens"))
    ds_miss = _nonneg_int(_attr_or_key(usage_obj, "prompt_cache_miss_tokens"))
    if ds_hit is not None or ds_miss is not None:
        prompt_tokens = _nonneg_int(_attr_or_key(usage_obj, "prompt_tokens"))
        if prompt_tokens is None and ds_hit is not None and ds_miss is not None:
            prompt_tokens = ds_hit + ds_miss
        elif prompt_tokens is None and ds_hit is not None:
            prompt_tokens = ds_hit
        elif prompt_tokens is not None and ds_hit is not None and ds_miss is not None:
            prompt_tokens = max(prompt_tokens, ds_hit + ds_miss)
        completion_tokens = _nonneg_int(_attr_or_key(usage_obj, "completion_tokens"))
        comp_details = _attr_or_key(usage_obj, "completion_tokens_details")
        reasoning = _nonneg_int(_attr_or_key(comp_details, "reasoning_tokens"))
        if reasoning is None:
            reasoning = _nonneg_int(_attr_or_key(usage_obj, "reasoning_tokens"))
        total = _nonneg_int(_attr_or_key(usage_obj, "total_tokens"))
        if total is None and prompt_tokens is not None and completion_tokens is not None:
            total = prompt_tokens + completion_tokens
        cached = ds_hit if ds_hit is not None else 0
        if prompt_tokens is not None and cached > prompt_tokens:
            cached = None
            cache_present = False
        else:
            cache_present = ds_hit is not None or ds_miss is not None
        return ExtractedTokenUsage(
            protocol="deepseek",
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            cached_input_tokens=cached,
            cache_creation_tokens=None,
            reasoning_tokens=reasoning,
            total_tokens=total,
            cache_field_present=cache_present,
        )

    # 3. Anthropic (cache_read_input_tokens / cache_creation_input_tokens / input_tokens)
    ant_read = _nonneg_int(_attr_or_key(usage_obj, "cache_read_input_tokens"))
    ant_create = _nonneg_int(_attr_or_key(usage_obj, "cache_creation_input_tokens"))
    if ant_create is None:
        breakdown = _attr_or_key(usage_obj, "cache_creation")
        if breakdown is not None:
            parts = [
                _nonneg_int(_attr_or_key(breakdown, "ephemeral_5m_input_tokens")),
                _nonneg_int(_attr_or_key(breakdown, "ephemeral_1h_input_tokens")),
            ]
            if any(p is not None for p in parts):
                ant_create = sum(p or 0 for p in parts)
    raw_in = _nonneg_int(_attr_or_key(usage_obj, "input_tokens"))
    raw_out = _nonneg_int(_attr_or_key(usage_obj, "output_tokens"))
    in_details = _attr_or_key(usage_obj, "input_tokens_details")
    prompt_details = _attr_or_key(usage_obj, "prompt_tokens_details")

    if ant_read is not None or ant_create is not None:
        # Anthropic `input_tokens` excludes cache_read and cache_creation tokens!
        total_input = (raw_in or 0) + (ant_read or 0) + (ant_create or 0) if raw_in is not None else (
            (ant_read or 0) + (ant_create or 0)
        )
        reasoning = _nonneg_int(_attr_or_key(usage_obj, "thinking_tokens"))
        if reasoning is None:
            reasoning = _nonneg_int(_attr_or_key(usage_obj, "reasoning_tokens"))
        total = (total_input + raw_out) if (total_input is not None and raw_out is not None) else None
        return ExtractedTokenUsage(
            protocol="anthropic",
            input_tokens=total_input,
            output_tokens=raw_out,
            cached_input_tokens=ant_read if ant_read is not None else 0,
            cache_creation_tokens=ant_create,
            reasoning_tokens=reasoning,
            total_tokens=total,
            cache_field_present=True,
        )

    # 4. OpenAI / OpenAI-compatible (Chat Completions + Responses API)
    oai_prompt = _nonneg_int(_attr_or_key(usage_obj, "prompt_tokens"))
    oai_completion = _nonneg_int(_attr_or_key(usage_obj, "completion_tokens"))
    oai_cached = None
    for det in (prompt_details, in_details):
        cand = _nonneg_int(_attr_or_key(det, "cached_tokens"))
        if cand is not None:
            oai_cached = cand
            break
    oai_reasoning = None
    for det_name in ("completion_tokens_details", "output_tokens_details"):
        cand = _nonneg_int(_attr_or_key(_attr_or_key(usage_obj, det_name), "reasoning_tokens"))
        if cand is not None:
            oai_reasoning = cand
            break
    if oai_reasoning is None:
        oai_reasoning = _nonneg_int(_attr_or_key(usage_obj, "reasoning_tokens"))

    # Distinguish OpenAI (prompt_tokens / completion_tokens / *_tokens_details) from already-normalized dicts
    if oai_prompt is not None or oai_completion is not None or prompt_details is not None or in_details is not None:
        inputs = oai_prompt if oai_prompt is not None else raw_in
        outputs = oai_completion if oai_completion is not None else raw_out
        oai_creation = _nonneg_int(_attr_or_key(usage_obj, "cache_creation_tokens"))
        total = _nonneg_int(_attr_or_key(usage_obj, "total_tokens"))
        if total is None and inputs is not None and outputs is not None:
            total = inputs + outputs
        cache_present = oai_cached is not None
        if inputs is not None and oai_cached is not None and oai_cached > inputs:
            oai_cached = None
            cache_present = False
        return ExtractedTokenUsage(
            protocol="openai",
            input_tokens=inputs,
            output_tokens=outputs,
            cached_input_tokens=oai_cached,
            cache_creation_tokens=oai_creation,
            reasoning_tokens=oai_reasoning,
            total_tokens=total,
            cache_field_present=cache_present,
        )

    # 5. Pre-normalized usage dicts (e.g. companion internal telemetry / SDK normalized receipts)
    norm_cached = _nonneg_int(_attr_or_key(usage_obj, "cached_input_tokens"))
    norm_create = _nonneg_int(_attr_or_key(usage_obj, "cache_creation_tokens"))
    norm_total = _nonneg_int(_attr_or_key(usage_obj, "tokens"))
    if norm_total is None:
        norm_total = _nonneg_int(_attr_or_key(usage_obj, "total_tokens"))
    cache_avail = _attr_or_key(usage_obj, "cache_availability")
    # Also support AstrBot SDK TokenUsage (input_other, input_cached, output)
    sdk_other = _nonneg_int(_attr_or_key(usage_obj, "input_other"))
    sdk_cached = _nonneg_int(_attr_or_key(usage_obj, "input_cached"))
    sdk_out = _nonneg_int(_attr_or_key(usage_obj, "output"))

    if sdk_other is not None or sdk_cached is not None or sdk_out is not None:
        inputs = (sdk_other or 0) + (sdk_cached or 0) if (sdk_other is not None or sdk_cached is not None) else None
        # SDK defaults input_cached=0 even when provider omitted cache telemetry; treat >0 as positive evidence
        cache_present = bool(sdk_cached and sdk_cached > 0)
        cached_val = sdk_cached if cache_present else None
        total = (inputs + sdk_out) if (inputs is not None and sdk_out is not None) else norm_total
        return ExtractedTokenUsage(
            protocol="normalized",
            input_tokens=inputs,
            output_tokens=sdk_out,
            cached_input_tokens=cached_val,
            cache_creation_tokens=None,
            reasoning_tokens=oai_reasoning,
            total_tokens=total,
            cache_field_present=cache_present,
        )

    if (
        raw_in is not None
        or raw_out is not None
        or norm_cached is not None
        or norm_create is not None
        or norm_total is not None
    ):
        cache_present = (
            norm_cached is not None
            and cache_avail not in ("unavailable", "unknown")
        )
        if raw_in is not None and norm_cached is not None and norm_cached > raw_in:
            norm_cached = None
            cache_present = False
        total = norm_total if norm_total is not None else (
            raw_in + raw_out if raw_in is not None and raw_out is not None else None
        )
        return ExtractedTokenUsage(
            protocol="normalized",
            input_tokens=raw_in,
            output_tokens=raw_out,
            cached_input_tokens=norm_cached if cache_present else None,
            cache_creation_tokens=norm_create,
            reasoning_tokens=oai_reasoning,
            total_tokens=total,
            cache_field_present=cache_present,
        )

    return None


def extract_protocol_usage(payload: Any) -> ExtractedTokenUsage:
    """Extract real KV-cache and token usage across OpenAI, Anthropic, DeepSeek, and Gemini.

    Accepts either a full LLM response object/dict (with ``raw_completion``,
    ``usage``, ``usage_metadata``, ``usageMetadata``) or a direct usage dict.
    Prefers raw provider payloads over lossy SDK wrappers so explicit ``0`` vs
    missing cache fields are distinguished accurately.
    """
    if payload is None:
        return ExtractedTokenUsage(protocol="unknown")

    # Prioritize raw provider completion payloads first (preserves exact protocol & cache_field_present)
    raw_completion = _attr_or_key(payload, "raw_completion")
    if raw_completion is not None:
        for meta_key in ("usage_metadata", "usageMetadata"):
            meta = _attr_or_key(raw_completion, meta_key)
            if meta is not None:
                extracted = _extract_from_usage_obj(meta, is_gemini_meta=True)
                if extracted is not None:
                    return extracted
        raw_usage = _attr_or_key(raw_completion, "usage")
        if raw_usage is not None:
            extracted = _extract_from_usage_obj(raw_usage)
            if extracted is not None:
                return extracted

    # Direct usage_metadata / usageMetadata on top-level response
    for meta_key in ("usage_metadata", "usageMetadata"):
        meta = _attr_or_key(payload, meta_key)
        if meta is not None:
            extracted = _extract_from_usage_obj(meta, is_gemini_meta=True)
            if extracted is not None:
                return extracted

    # Nested usage field on response object
    nested_usage = _attr_or_key(payload, "usage")
    if nested_usage is not None:
        extracted = _extract_from_usage_obj(nested_usage)
        if extracted is not None:
            return extracted

    # Direct usage dictionary itself
    direct = _extract_from_usage_obj(payload)
    if direct is not None:
        return direct

    return ExtractedTokenUsage(protocol="unknown")


@dataclass(frozen=True)
class PromptFingerprints:
    """Compact SHA-256 prefix fingerprints for Zone A, Tools, and Zone B."""

    zone_a_hash: str = ""
    tools_hash: str = ""
    zone_b_prefix_hash: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "zone_a_hash": self.zone_a_hash,
            "tools_hash": self.tools_hash,
            "zone_b_prefix_hash": self.zone_b_prefix_hash,
        }


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _normalize_hash_str(value: Any, length: int = 16) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"[^a-fA-F0-9]", "", value.strip().lower())
    return cleaned[:length] if len(cleaned) >= 8 else ""


def _infer_model_from_provider(provider_id: str) -> str:
    """Extract model tail from AstrBot's ``<source>/<model>`` provider IDs when model_id is blank."""
    if not provider_id or "/" not in provider_id:
        return ""
    tail = provider_id.rsplit("/", 1)[1].strip()
    return sanitize_identifier(tail, max_len=128) if tail else ""


def compute_prompt_fingerprints(
    *,
    system_prompt: Any = None,
    tools: Any = None,
    history_head: Sequence[Any] | None = None,
    existing_signature: Mapping[str, Any] | None = None,
    history_head_limit: int = 2,
) -> PromptFingerprints:
    """Compute lightweight SHA-256 prefix fingerprints without storing raw prompt text.

    Automatically folds >64KB payloads and base64 blobs before hashing so giant
    images/audio never spike CPU or memory. Uses ONLY immutable history-head
    fingerprints for ``zone_b_prefix_hash`` (never full-history rolling hashes
    that change on every append-only chat turn).
    """
    zone_a = ""
    tools_h = ""
    zone_b = ""

    if isinstance(existing_signature, Mapping):
        zone_a = _normalize_hash_str(existing_signature.get("zone_a_hash") or existing_signature.get("system_hash"))
        tools_h = _normalize_hash_str(existing_signature.get("tools_hash"))
        zone_b = _normalize_hash_str(
            existing_signature.get("zone_b_prefix_hash")
            or existing_signature.get("history_head_hash")
        )
        if not zone_b:
            ctx_hashes = existing_signature.get("context_hashes")
            if isinstance(ctx_hashes, Sequence) and not isinstance(ctx_hashes, (str, bytes)) and len(ctx_hashes) > 0:
                head_hashes = [str(item) for item in ctx_hashes[: max(1, int(history_head_limit))]]
                zone_b = _short_sha256_text(_canonical_json(head_hashes), 16)

    if not zone_a and system_prompt is not None and system_prompt != "":
        folded_sys = fold_large_payload(system_prompt)
        zone_a = _short_sha256_text(
            folded_sys if isinstance(folded_sys, str) else _canonical_json(folded_sys),
            16,
        )

    if not tools_h and tools is not None:
        if isinstance(tools, Sequence) and not isinstance(tools, (str, bytes)):
            if len(tools) > 0:
                folded_tools = fold_large_payload(list(tools))
                tools_h = _short_sha256_text(_canonical_json(folded_tools), 16)
        elif tools:
            folded_tools = fold_large_payload(tools)
            tools_h = _short_sha256_text(_canonical_json(folded_tools), 16)

    if not zone_b and history_head is not None:
        if isinstance(history_head, Sequence) and not isinstance(history_head, (str, bytes)):
            head_slice = list(history_head[: max(1, int(history_head_limit))])
            if head_slice:
                folded_head = fold_large_payload(head_slice)
                zone_b = _short_sha256_text(_canonical_json(folded_head), 16)

    return PromptFingerprints(
        zone_a_hash=zone_a,
        tools_hash=tools_h,
        zone_b_prefix_hash=zone_b,
    )


def _parse_iso_utc(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _format_iso_utc(dt: datetime) -> str:
    utc = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc.isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class TokenCacheEvent:
    """One compact, secret-free LLM call telemetry record."""

    event_id: str
    ts: str
    ts_epoch: float
    session_key: str
    provider_id: str
    model_id: str
    protocol: str
    task_kind: str
    raw_task_kind: str
    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    cache_creation_tokens: int | None
    reasoning_tokens: int | None
    cache_field_present: bool
    zone_a_hash: str
    tools_hash: str
    zone_b_prefix_hash: str
    prompt_cache_key_present: bool
    ttft_ms: int | None
    latency_ms: int | None
    status: str = "ok"
    total_tokens: int | None = None

    @property
    def effective_total_tokens(self) -> int:
        if self.input_tokens is not None or self.output_tokens is not None:
            return (self.input_tokens or 0) + (self.output_tokens or 0)
        return self.total_tokens or 0

    @property
    def cache_hit_rate(self) -> float | None:
        if not self.cache_field_present:
            return None
        if self.input_tokens is None or self.input_tokens <= 0:
            return None
        cached = self.cached_input_tokens or 0
        return round(min(100.0, max(0.0, cached * 100.0 / self.input_tokens)), 1)

    @classmethod
    def build(
        cls,
        *,
        usage: ExtractedTokenUsage | Mapping[str, Any] | Any = None,
        fingerprints: PromptFingerprints | Mapping[str, Any] | None = None,
        session_key: str = "default",
        provider_id: str = "",
        model_id: str = "",
        task_kind: str = "main_chat",
        prompt_cache_key_present: bool = False,
        ttft_ms: int | None = None,
        latency_ms: int | None = None,
        status: str = "ok",
        timestamp: datetime | str | None = None,
        event_id: str | None = None,
    ) -> TokenCacheEvent:
        extracted = usage if isinstance(usage, ExtractedTokenUsage) else extract_protocol_usage(usage)
        if isinstance(fingerprints, PromptFingerprints):
            fp = fingerprints
        elif isinstance(fingerprints, Mapping):
            fp = compute_prompt_fingerprints(existing_signature=fingerprints)
        else:
            fp = PromptFingerprints()

        dt = _parse_iso_utc(timestamp) if timestamp is not None else datetime.now(timezone.utc)
        raw_kind = sanitize_identifier(str(task_kind or ""), max_len=80)
        norm_kind = normalize_task_kind(raw_kind)
        safe_session = sanitize_identifier(str(session_key or "default"), max_len=64) or "default"
        safe_provider = sanitize_identifier(str(provider_id or ""), max_len=100)
        safe_model = sanitize_identifier(str(model_id or ""), max_len=128)
        if not safe_model and safe_provider:
            safe_model = _infer_model_from_provider(safe_provider)
        norm_status = "error" if str(status or "").strip().lower() in ("error", "failed", "err") else "ok"
        total_tok = extracted.total_tokens
        if total_tok is None and extracted.input_tokens is not None and extracted.output_tokens is not None:
            total_tok = extracted.input_tokens + extracted.output_tokens

        return cls(
            event_id=sanitize_identifier(event_id, max_len=48) or uuid4().hex[:16],
            ts=_format_iso_utc(dt),
            ts_epoch=round(dt.timestamp(), 3),
            session_key=safe_session,
            provider_id=safe_provider,
            model_id=safe_model,
            protocol=extracted.protocol if extracted.protocol in PROTOCOL_LABELS else "unknown",
            task_kind=norm_kind,
            raw_task_kind=raw_kind or norm_kind,
            input_tokens=extracted.input_tokens,
            output_tokens=extracted.output_tokens,
            cached_input_tokens=extracted.cached_input_tokens,
            cache_creation_tokens=extracted.cache_creation_tokens,
            reasoning_tokens=extracted.reasoning_tokens,
            cache_field_present=bool(extracted.cache_field_present),
            zone_a_hash=fp.zone_a_hash,
            tools_hash=fp.tools_hash,
            zone_b_prefix_hash=fp.zone_b_prefix_hash,
            prompt_cache_key_present=bool(prompt_cache_key_present),
            ttft_ms=_nonneg_ms(ttft_ms),
            latency_ms=_nonneg_ms(latency_ms),
            status=norm_status,
            total_tokens=total_tok,
        )

    def to_storage_dict(self) -> dict[str, Any]:
        doc: dict[str, Any] = {
            "v": 1,
            "id": self.event_id,
            "ts": self.ts,
            "ep": self.ts_epoch,
            "sk": self.session_key,
            "pid": self.provider_id,
            "mid": self.model_id,
            "proto": self.protocol,
            "tk": self.task_kind,
            "rtk": self.raw_task_kind,
            "in": self.input_tokens,
            "out": self.output_tokens,
            "cin": self.cached_input_tokens,
            "ccr": self.cache_creation_tokens,
            "rsn": self.reasoning_tokens,
            "cfp": self.cache_field_present,
            "za": self.zone_a_hash,
            "th": self.tools_hash,
            "zb": self.zone_b_prefix_hash,
            "pck": self.prompt_cache_key_present,
            "ttft": self.ttft_ms,
            "lat": self.latency_ms,
            "st": self.status,
        }
        if self.total_tokens is not None and self.input_tokens is None and self.output_tokens is None:
            doc["tot"] = self.total_tokens
        return doc

    def to_api_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "ts": self.ts,
            "session_key": self.session_key,
            "provider_id": self.provider_id,
            "model_id": self.model_id,
            "protocol": self.protocol,
            "protocol_label": PROTOCOL_LABELS.get(self.protocol, "未知协议"),
            "task_kind": self.task_kind,
            "task_label": task_kind_label(self.task_kind),
            "raw_task_kind": self.raw_task_kind,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": (
                self.total_tokens
                if self.total_tokens is not None
                else (
                    (self.input_tokens or 0) + (self.output_tokens or 0)
                    if (self.input_tokens is not None or self.output_tokens is not None)
                    else None
                )
            ),
            "cached_input_tokens": self.cached_input_tokens,
            "cache_creation_tokens": self.cache_creation_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "cache_field_present": self.cache_field_present,
            "cache_hit_rate": self.cache_hit_rate,
            "zone_a_hash": self.zone_a_hash,
            "tools_hash": self.tools_hash,
            "zone_b_prefix_hash": self.zone_b_prefix_hash,
            "prompt_cache_key_present": self.prompt_cache_key_present,
            "ttft_ms": self.ttft_ms,
            "latency_ms": self.latency_ms,
            "status": self.status,
        }

    @classmethod
    def from_storage_dict(cls, doc: Mapping[str, Any]) -> TokenCacheEvent | None:
        if not isinstance(doc, Mapping):
            return None
        ts_str = doc.get("ts")
        dt = _parse_iso_utc(ts_str)
        ep = doc.get("ep")
        ts_epoch = float(ep) if isinstance(ep, (int, float)) and math.isfinite(ep) else round(dt.timestamp(), 3)
        tk = normalize_task_kind(doc.get("tk") or doc.get("task_kind") or "background")
        rtk = sanitize_identifier(str(doc.get("rtk") or doc.get("raw_task_kind") or tk), max_len=80) or tk
        proto = str(doc.get("proto") or doc.get("protocol") or "unknown")
        if proto not in PROTOCOL_LABELS:
            proto = "unknown"
        safe_provider = sanitize_identifier(str(doc.get("pid") or doc.get("provider_id") or ""), max_len=100)
        safe_model = sanitize_identifier(str(doc.get("mid") or doc.get("model_id") or ""), max_len=128)
        if not safe_model and safe_provider:
            safe_model = _infer_model_from_provider(safe_provider)
        in_tok = _nonneg_int(doc.get("in") if "in" in doc else doc.get("input_tokens"))
        out_tok = _nonneg_int(doc.get("out") if "out" in doc else doc.get("output_tokens"))
        tot_tok = _nonneg_int(doc.get("tot") if "tot" in doc else doc.get("total_tokens"))
        if tot_tok is None and in_tok is not None and out_tok is not None:
            tot_tok = in_tok + out_tok
        return cls(
            event_id=sanitize_identifier(str(doc.get("id") or doc.get("event_id") or ""), max_len=48) or uuid4().hex[:16],
            ts=_format_iso_utc(dt),
            ts_epoch=ts_epoch,
            session_key=sanitize_identifier(str(doc.get("sk") or doc.get("session_key") or "default"), max_len=64) or "default",
            provider_id=safe_provider,
            model_id=safe_model,
            protocol=proto,
            task_kind=tk,
            raw_task_kind=rtk,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cached_input_tokens=_nonneg_int(doc.get("cin") if "cin" in doc else doc.get("cached_input_tokens")),
            cache_creation_tokens=_nonneg_int(doc.get("ccr") if "ccr" in doc else doc.get("cache_creation_tokens")),
            reasoning_tokens=_nonneg_int(doc.get("rsn") if "rsn" in doc else doc.get("reasoning_tokens")),
            cache_field_present=bool(doc.get("cfp") if "cfp" in doc else doc.get("cache_field_present", False)),
            zone_a_hash=_normalize_hash_str(doc.get("za") or doc.get("zone_a_hash")),
            tools_hash=_normalize_hash_str(doc.get("th") or doc.get("tools_hash")),
            zone_b_prefix_hash=_normalize_hash_str(doc.get("zb") or doc.get("zone_b_prefix_hash")),
            prompt_cache_key_present=bool(doc.get("pck") if "pck" in doc else doc.get("prompt_cache_key_present", False)),
            ttft_ms=_nonneg_ms(doc.get("ttft") if "ttft" in doc else doc.get("ttft_ms")),
            latency_ms=_nonneg_ms(doc.get("lat") if "lat" in doc else doc.get("latency_ms")),
            status="error" if str(doc.get("st") or doc.get("status") or "ok") == "error" else "ok",
            total_tokens=tot_tok,
        )


def _percentile(values: Sequence[int], pct: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def _mean_int(values: Sequence[int]) -> int | None:
    if not values:
        return None
    return int(round(sum(values) / len(values)))


def diagnose_cache_health(
    events: Sequence[TokenCacheEvent],
    *,
    limit: int = 30,
    ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    low_hit_threshold: float = 50.0,
    drop_delta_threshold: float = 20.0,
) -> dict[str, Any]:
    """Pinpoint exact Chinese root causes for cache misses and hit-rate drops.

    Compares consecutive calls within the same ``session_key`` so independent
    conversations never pollute each other's diagnosis.
    """
    bounded_limit = max(1, min(int(limit), 200))
    ordered = sorted(events, key=lambda e: (e.ts_epoch, e.event_id))
    # Evaluate a slightly larger lookback window so the earliest event in the
    # returned slice still has its predecessor for comparison.
    window_events = ordered[-(bounded_limit + 20) :] if len(ordered) > bounded_limit + 20 else ordered
    target_ids = {ev.event_id for ev in ordered[-bounded_limit:]}

    prev_by_session: dict[tuple[str, str], TokenCacheEvent] = {}
    diagnosed_events: list[dict[str, Any]] = []
    cause_counter: Counter[str] = Counter()

    inspected_count = 0
    reported_count = 0
    healthy_hit_count = 0
    total_input = 0
    total_cached = 0

    for ev in window_events:
        # Isolate comparison streams by (session_key, task_kind) so auxiliary /
        # stateless / decision side-calls never cross-contaminate main_chat.
        stream_key = (ev.session_key, ev.task_kind)
        prev = prev_by_session.get(stream_key)
        prev_by_session[stream_key] = ev

        if ev.event_id not in target_ids:
            continue

        in_tok = ev.input_tokens or 0
        cached_tok = ev.cached_input_tokens or 0
        # Count-only non-token decision/classification calls (e.g. Laya decision endpoints
        # that return answers without any token usage payload) are not KV-cache turns.
        if ev.input_tokens is None and not ev.cache_field_present:
            continue

        inspected_count += 1
        curr_rate = ev.cache_hit_rate
        prev_rate = prev.cache_hit_rate if prev is not None else None
        delta = round(curr_rate - prev_rate, 1) if (curr_rate is not None and prev_rate is not None) else None

        if ev.cache_field_present and in_tok > 0:
            reported_count += 1
            total_input += in_tok
            total_cached += cached_tok
            if curr_rate is not None and curr_rate >= 70.0:
                healthy_hit_count += 1

        gap_seconds = round(max(0.0, ev.ts_epoch - prev.ts_epoch), 1) if prev is not None else None

        is_missing_telemetry = (not ev.cache_field_present) and (in_tok > 0)
        is_low_hit = (
            ev.cache_field_present
            and in_tok > 0
            and curr_rate is not None
            and curr_rate < low_hit_threshold
        )
        is_sharp_drop = (
            delta is not None
            and delta <= -abs(drop_delta_threshold)
        )
        is_warm_zero_hit = (
            prev is not None
            and ev.cache_field_present
            and in_tok > 0
            and cached_tok == 0
        )

        # Skip cold-start first turn if it has cache telemetry and healthy/small prompt unless missing telemetry
        if not (is_missing_telemetry or is_low_hit or is_sharp_drop or is_warm_zero_hit):
            continue

        cause_codes: list[str] = []
        changed_fields: list[str] = []

        if is_missing_telemetry:
            cause_codes.append("missing_cache_telemetry")

        if prev is not None:
            if (prev.provider_id and ev.provider_id and prev.provider_id != ev.provider_id) or (
                prev.model_id and ev.model_id and prev.model_id != ev.model_id
            ):
                cause_codes.append("provider_or_model_switched")
                if prev.provider_id != ev.provider_id:
                    changed_fields.append("provider_id")
                if prev.model_id != ev.model_id:
                    changed_fields.append("model_id")

            if prev.zone_a_hash and ev.zone_a_hash and prev.zone_a_hash != ev.zone_a_hash:
                cause_codes.append("zone_a_changed")
                changed_fields.append("zone_a_hash")

            if prev.tools_hash and ev.tools_hash and prev.tools_hash != ev.tools_hash:
                cause_codes.append("tools_changed")
                changed_fields.append("tools_hash")

            if (
                prev.zone_b_prefix_hash
                and ev.zone_b_prefix_hash
                and prev.zone_b_prefix_hash != ev.zone_b_prefix_hash
            ):
                cause_codes.append("zone_b_prefix_diverged")
                changed_fields.append("zone_b_prefix_hash")

            if gap_seconds is not None and gap_seconds > float(ttl_seconds):
                cause_codes.append("ttl_expired")

        # `prompt_cache_key` is an OpenAI-protocol routing parameter and only affects
        # warm turns (`prev is not None`) — never flag cold turn 1 or non-OpenAI protocols.
        supports_prompt_cache_key = ev.protocol == "openai"
        if (
            supports_prompt_cache_key
            and prev is not None
            and not ev.prompt_cache_key_present
            and not is_missing_telemetry
        ):
            cause_codes.append("missing_prompt_cache_key")
            changed_fields.append("prompt_cache_key_present")

        # If a cold first turn had 0 cached tokens with no missing-telemetry fault,
        # avoid false-alarming when prev is None (it is simply the initial warm-up write).
        if prev is None and not cause_codes:
            continue

        # When all local prefix fingerprints matched and the turn happened within TTL,
        # honestly attribute the miss to upstream replica routing / eviction instead of
        # misreporting TTL expiration or non-OpenAI prompt_cache_key absence.
        if not cause_codes:
            if supports_prompt_cache_key and not ev.prompt_cache_key_present:
                cause_codes.append("missing_prompt_cache_key")
            elif gap_seconds is not None and gap_seconds <= float(ttl_seconds):
                cause_codes.append("upstream_replica_or_eviction")
            else:
                cause_codes.append("ttl_expired")

        for code in cause_codes:
            cause_counter[code] += 1

        causes_payload = [
            {
                "code": code,
                "label": CACHE_CAUSE_META[code]["label"],
                "severity": CACHE_CAUSE_META[code]["severity"],
                "hint": CACHE_CAUSE_META[code]["hint"],
            }
            for code in cause_codes
            if code in CACHE_CAUSE_META
        ]

        diagnosed_events.append(
            {
                "event_id": ev.event_id,
                "ts": ev.ts,
                "session_key": ev.session_key,
                "task_kind": ev.task_kind,
                "task_label": task_kind_label(ev.task_kind),
                "provider_id": ev.provider_id,
                "model_id": ev.model_id,
                "protocol": ev.protocol,
                "protocol_label": PROTOCOL_LABELS.get(ev.protocol, "未知协议"),
                "input_tokens": ev.input_tokens,
                "cached_input_tokens": ev.cached_input_tokens,
                "cache_creation_tokens": ev.cache_creation_tokens,
                "cache_hit_rate": curr_rate,
                "prev_cache_hit_rate": prev_rate,
                "hit_rate_delta": delta,
                "gap_seconds": gap_seconds,
                "causes": causes_payload,
                "primary_cause": causes_payload[0] if causes_payload else None,
                "fingerprints": {
                    "has_prev": prev is not None,
                    "changed_fields": changed_fields,
                    "prev": {
                        "zone_a_hash": prev.zone_a_hash if prev else "",
                        "tools_hash": prev.tools_hash if prev else "",
                        "zone_b_prefix_hash": prev.zone_b_prefix_hash if prev else "",
                        "provider_id": prev.provider_id if prev else "",
                        "model_id": prev.model_id if prev else "",
                        "prompt_cache_key_present": prev.prompt_cache_key_present if prev else False,
                    },
                    "curr": {
                        "zone_a_hash": ev.zone_a_hash,
                        "tools_hash": ev.tools_hash,
                        "zone_b_prefix_hash": ev.zone_b_prefix_hash,
                        "provider_id": ev.provider_id,
                        "model_id": ev.model_id,
                        "prompt_cache_key_present": ev.prompt_cache_key_present,
                    },
                },
            }
        )

    diagnosed_events.reverse()  # Newest first for UI display

    overall_rate = round(total_cached * 100.0 / total_input, 1) if total_input > 0 else None
    structural_causes = sum(
        cause_counter[k]
        for k in ("zone_a_changed", "tools_changed", "zone_b_prefix_diverged", "provider_or_model_switched")
    )

    if inspected_count == 0:
        health = {
            "status": "idle",
            "score": None,
            "verdict": "尚未采集到可体检的调用样本",
            "summary_hint": "发一条消息触发模型调用后，再次点击即可生成缓存命中体检报告。",
        }
    elif reported_count == 0:
        health = {
            "status": "watch",
            "score": 50,
            "verdict": "上游暂未返回缓存命中统计字段",
            "summary_hint": "最近调用均未包含 cached_tokens / cache_read_input_tokens 回执，建议核对中转或接口是否透传完整 usage 字段。",
        }
    elif overall_rate is not None and overall_rate >= 70.0 and structural_causes == 0:
        health = {
            "status": "healthy",
            "score": min(100, int(round(overall_rate))),
            "verdict": f"前缀缓存状态非常健康（近 {inspected_count} 轮真实命中率 {overall_rate}%）",
            "summary_hint": "Zone A 系统前缀、工具表与历史对话头部均保持稳定，KV 缓存正在高效复用。",
        }
    elif overall_rate is not None and overall_rate >= 40.0:
        top_code = cause_counter.most_common(1)[0][0] if cause_counter else None
        top_label = CACHE_CAUSE_META[top_code]["label"] if top_code in CACHE_CAUSE_META else "偶发冷却"
        health = {
            "status": "watch",
            "score": max(40, int(round(overall_rate))),
            "verdict": f"缓存命中率居中（{overall_rate}%），主要波动来自「{top_label}」",
            "summary_hint": CACHE_CAUSE_META[top_code]["hint"] if top_code in CACHE_CAUSE_META else "可展开下方明细核对前缀指纹变化。",
        }
    else:
        top_code = cause_counter.most_common(1)[0][0] if cause_counter else None
        top_label = CACHE_CAUSE_META[top_code]["label"] if top_code in CACHE_CAUSE_META else "前缀频繁变动"
        health = {
            "status": "degraded",
            "score": int(round(overall_rate or 0)),
            "verdict": f"缓存命中率偏低（{overall_rate if overall_rate is not None else 0}%），首要根因：{top_label}",
            "summary_hint": CACHE_CAUSE_META[top_code]["hint"] if top_code in CACHE_CAUSE_META else "请展开下方指纹对比排查 Zone A / 工具表 / 历史头部变动。",
        }

    cause_summary = [
        {
            "code": code,
            "label": CACHE_CAUSE_META[code]["label"],
            "severity": CACHE_CAUSE_META[code]["severity"],
            "hint": CACHE_CAUSE_META[code]["hint"],
            "count": count,
        }
        for code, count in cause_counter.most_common()
        if code in CACHE_CAUSE_META
    ]

    return {
        "inspected_calls": inspected_count,
        "cache_reported_calls": reported_count,
        "healthy_hit_calls": healthy_hit_count,
        "miss_count": len(diagnosed_events),
        "overall_cache_hit_rate": overall_rate,
        "ttl_seconds": int(ttl_seconds),
        "health": health,
        "cause_counts": cause_summary,
        "events": diagnosed_events,
    }


class TokenCacheTelemetryStore:
    """Thread-safe non-blocking rolling JSONL persistence + instant in-memory aggregator.

    ``record()`` never blocks the caller (or an ``asyncio`` event loop) on disk I/O:
    it performs an O(1) in-memory append and hands serialization/rotation/pruning to
    a bounded background daemon writer thread. Historical shards are loaded lazily on
    read paths (which run under ``asyncio.to_thread`` from Web API handlers) without
    holding the hot record lock during disk reads.
    """

    def __init__(
        self,
        storage_dir: Path | str,
        *,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        max_in_memory: int = DEFAULT_MAX_IN_MEMORY_EVENTS,
        max_daily_bytes: int = DEFAULT_MAX_DAILY_FILE_BYTES,
        max_pending_writes: int = DEFAULT_MAX_PENDING_WRITES,
        writer_idle_seconds: float = DEFAULT_WRITER_IDLE_SECONDS,
    ) -> None:
        self._dir = Path(storage_dir) / "token_cache_telemetry"
        self._dir_key = str(self._dir.resolve())
        self._retention_days = max(1, int(retention_days))
        self._max_in_memory = max(100, int(max_in_memory))
        self._max_daily_bytes = max(4096, int(max_daily_bytes))
        self._max_pending_writes = max(64, int(max_pending_writes))
        self._writer_idle_seconds = max(0.2, float(writer_idle_seconds))
        self._lock = threading.RLock()
        self._load_lock = threading.Lock()
        self._events: deque[TokenCacheEvent] = deque(maxlen=self._max_in_memory)
        self._loaded = False
        self._last_prune_day: str = ""
        self._write_cond = threading.Condition()
        self._pending_writes: deque[tuple[int, str, str, datetime]] = deque(maxlen=self._max_pending_writes)
        self._enqueued_seq = 0
        self._flushed_seq = 0
        self._dropped_writes = 0
        self._writer_stop = False
        self._writer_thread: threading.Thread | None = None
        _register_active_store(self)

    @property
    def directory(self) -> Path:
        return self._dir

    @property
    def dropped_writes(self) -> int:
        with self._write_cond:
            return self._dropped_writes

    def _start_writer_locked(self) -> None:
        thread = self._writer_thread
        if thread is not None and thread.is_alive():
            return
        self._writer_stop = False
        thread = threading.Thread(
            target=self._writer_loop,
            name="token-cache-telemetry-writer",
            daemon=True,
        )
        self._writer_thread = thread
        try:
            thread.start()
        except RuntimeError:
            # Interpreter shutdown: avoid raising in passive telemetry hooks.
            self._writer_thread = None

    def _rotate_shard_if_oversized(self, shard_path: Path) -> None:
        try:
            size = shard_path.stat().st_size
        except OSError:
            return
        if size < self._max_daily_bytes:
            return
        # Keep the newest half of lines so the daily shard never grows unbounded.
        try:
            lines = shard_path.read_text(encoding="utf-8", errors="replace").splitlines()
            keep = lines[len(lines) // 2 :]
            tmp = shard_path.with_suffix(".jsonl.tmp")
            tmp.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
            tmp.replace(shard_path)
        except OSError:
            pass

    def _prune_disk_shards(self, *, ref_dt: datetime) -> int:
        cutoff_date = (ref_dt - timedelta(days=self._retention_days)).date()
        removed_files = 0
        if not self._dir.is_dir():
            return 0
        try:
            entries = list(self._dir.iterdir())
        except OSError:
            return 0
        for path in entries:
            if not path.is_file() or not _DATE_SHARD_RE.fullmatch(path.name):
                continue
            try:
                shard_day = datetime.strptime(path.stem, "%Y-%m-%d").date()
            except ValueError:
                continue
            if shard_day < cutoff_date:
                try:
                    path.unlink(missing_ok=True)
                    removed_files += 1
                except OSError:
                    pass
        return removed_files

    def _persist_batch(self, batch: list[tuple[int, str, str, datetime]]) -> None:
        if not batch:
            return
        grouped: list[tuple[str, list[str]]] = []
        max_day = ""
        max_dt: datetime | None = None
        for _, day_str, serialized, dt in batch:
            if grouped and grouped[-1][0] == day_str:
                grouped[-1][1].append(serialized)
            else:
                grouped.append((day_str, [serialized]))
            if day_str > max_day:
                max_day = day_str
                max_dt = dt
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            for day_str, lines in grouped:
                shard_path = self._dir / f"{day_str}.jsonl"
                self._rotate_shard_if_oversized(shard_path)
                with shard_path.open("a", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
            if max_day and max_dt is not None:
                should_prune = False
                with self._lock:
                    if max_day > self._last_prune_day:
                        self._last_prune_day = max_day
                        should_prune = True
                if should_prune:
                    self._prune_disk_shards(ref_dt=max_dt)
        except OSError:
            # Never interrupt user chat if disk is temporarily read-only or full.
            pass

    def _writer_loop(self) -> None:
        while True:
            batch: list[tuple[int, str, str, datetime]] = []
            max_seq = 0
            with self._write_cond:
                if not self._pending_writes and not self._writer_stop:
                    self._write_cond.wait(timeout=self._writer_idle_seconds)
                if not self._pending_writes:
                    self._writer_thread = None
                    self._write_cond.notify_all()
                    return
                while self._pending_writes and len(batch) < 128:
                    item = self._pending_writes.popleft()
                    batch.append(item)
                    if item[0] > max_seq:
                        max_seq = item[0]
            try:
                self._persist_batch(batch)
            finally:
                with self._write_cond:
                    if max_seq > self._flushed_seq:
                        self._flushed_seq = max_seq
                    self._write_cond.notify_all()

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until all previously enqueued disk writes have persisted (for tests/shutdown)."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._write_cond:
            target = self._enqueued_seq
            if target <= self._flushed_seq:
                return True
            if self._pending_writes and (self._writer_thread is None or not self._writer_thread.is_alive()):
                self._start_writer_locked()
            while self._flushed_seq < target:
                if not self._pending_writes and (self._writer_thread is None or not self._writer_thread.is_alive()):
                    # All items were dropped or writer exited cleanly
                    return self._flushed_seq >= target
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return False
                self._write_cond.wait(timeout=remaining)
            return True

    def close(self, timeout: float = 5.0) -> None:
        """Flush pending writes and stop the background writer thread cleanly."""
        self.flush(timeout=timeout)
        thread: threading.Thread | None = None
        with self._write_cond:
            self._writer_stop = True
            self._write_cond.notify_all()
            thread = self._writer_thread
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(timeout=max(0.1, min(float(timeout), 2.0)))

    def _ensure_loaded(self, now: datetime | None = None) -> None:
        if self._loaded:
            return
        with self._load_lock:
            if self._loaded:
                return
            # Flush any other live store writing to the same directory so freshly
            # constructed readers see all recently persisted events deterministically.
            _flush_peer_stores_for_dir(self._dir_key, exclude=self)
            ref = _parse_iso_utc(now) if now is not None else datetime.now(timezone.utc)
            cutoff = (ref - timedelta(days=self._retention_days)).date()
            loaded: list[TokenCacheEvent] = []
            if self._dir.is_dir():
                try:
                    paths = sorted(self._dir.iterdir())
                except OSError:
                    paths = []
                for path in paths:
                    if not path.is_file() or not _DATE_SHARD_RE.fullmatch(path.name):
                        continue
                    try:
                        shard_day = datetime.strptime(path.stem, "%Y-%m-%d").date()
                    except ValueError:
                        continue
                    if shard_day < cutoff:
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        continue
                    try:
                        with path.open("r", encoding="utf-8", errors="replace") as fh:
                            for line in fh:
                                line = line.strip()
                                if not line:
                                    continue
                                try:
                                    raw = json.loads(line)
                                except ValueError:
                                    continue
                                ev = TokenCacheEvent.from_storage_dict(raw)
                                if ev is not None:
                                    loaded.append(ev)
                    except OSError:
                        continue
            ref_day = ref.date().isoformat()
            with self._lock:
                live = list(self._events)
                merged_by_id: dict[str, tuple[int, TokenCacheEvent]] = {}
                order_idx = 0
                for ev in loaded:
                    merged_by_id[ev.event_id] = (order_idx, ev)
                    order_idx += 1
                for ev in live:
                    if ev.event_id not in merged_by_id:
                        merged_by_id[ev.event_id] = (order_idx, ev)
                        order_idx += 1
                merged = [
                    item[1]
                    for item in sorted(
                        merged_by_id.values(),
                        key=lambda pair: (pair[1].ts_epoch, pair[0]),
                    )
                ]
                if len(merged) > self._max_in_memory:
                    merged = merged[-self._max_in_memory :]
                self._events.clear()
                self._events.extend(merged)
                if ref_day > self._last_prune_day:
                    self._last_prune_day = ref_day
                self._loaded = True

    def prune_expired(self, *, now: datetime | None = None) -> int:
        """Delete daily JSONL shards older than ``retention_days`` and trim memory."""
        ref = _parse_iso_utc(now) if now is not None else datetime.now(timezone.utc)
        self.flush(timeout=5.0)
        self._ensure_loaded(ref)
        cutoff_dt = ref - timedelta(days=self._retention_days)
        cutoff_epoch = cutoff_dt.timestamp()
        removed_files = self._prune_disk_shards(ref_dt=ref)
        ref_day = ref.date().isoformat()
        with self._lock:
            kept = [ev for ev in self._events if ev.ts_epoch >= cutoff_epoch]
            self._events.clear()
            self._events.extend(kept[-self._max_in_memory :])
            if ref_day > self._last_prune_day:
                self._last_prune_day = ref_day
        return removed_files

    def record(self, event: TokenCacheEvent) -> TokenCacheEvent:
        """Record one event in memory immediately and enqueue non-blocking JSONL persistence."""
        dt = _parse_iso_utc(event.ts)
        day_str = dt.date().isoformat()
        serialized = json.dumps(event.to_storage_dict(), ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._events.append(event)
        with self._write_cond:
            if len(self._pending_writes) >= self._max_pending_writes:
                self._dropped_writes += 1
            self._enqueued_seq += 1
            self._pending_writes.append((self._enqueued_seq, day_str, serialized, dt))
            self._start_writer_locked()
            self._write_cond.notify()
        return event

    def record_call(
        self,
        *,
        usage: ExtractedTokenUsage | Mapping[str, Any] | Any = None,
        fingerprints: PromptFingerprints | Mapping[str, Any] | None = None,
        session_key: str = "default",
        provider_id: str = "",
        model_id: str = "",
        task_kind: str = "main_chat",
        prompt_cache_key_present: bool = False,
        ttft_ms: int | None = None,
        latency_ms: int | None = None,
        status: str = "ok",
        timestamp: datetime | str | None = None,
        event_id: str | None = None,
    ) -> TokenCacheEvent:
        ev = TokenCacheEvent.build(
            usage=usage,
            fingerprints=fingerprints,
            session_key=session_key,
            provider_id=provider_id,
            model_id=model_id,
            task_kind=task_kind,
            prompt_cache_key_present=prompt_cache_key_present,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            status=status,
            timestamp=timestamp,
            event_id=event_id,
        )
        return self.record(ev)

    def _snapshot_events(self, *, now: datetime | None = None) -> list[TokenCacheEvent]:
        self._ensure_loaded(now)
        with self._lock:
            return list(self._events)

    def summary(self, *, range_key: str = "24h", now: datetime | None = None) -> dict[str, Any]:
        """Aggregate 24h / 7d / 30d KPIs, task breakdown, provider/model table, and trend."""
        if range_key not in VALID_RANGES:
            raise ValueError(f"unsupported range: {range_key!r}")
        ref = _parse_iso_utc(now) if now is not None else datetime.now(timezone.utc)
        delta = VALID_RANGES[range_key]
        window_start = ref - delta
        start_epoch = window_start.timestamp()
        end_epoch = ref.timestamp()

        events = [
            ev
            for ev in self._snapshot_events(now=ref)
            if start_epoch <= ev.ts_epoch <= end_epoch + 1.0
        ]

        total_calls = len(events)
        token_reported_calls = 0
        cache_reported_calls = 0
        total_in = 0
        total_out = 0
        total_tokens_all = 0
        total_cached = 0
        total_creation = 0
        total_reasoning = 0
        reported_in_for_cache = 0
        reported_cached_for_cache = 0
        ttft_samples: list[int] = []
        lat_samples: list[int] = []
        protocols_seen: Counter[str] = Counter()

        task_buckets: dict[str, dict[str, Any]] = {}
        model_buckets: dict[tuple[str, str, str], dict[str, Any]] = {}
        trend_buckets: dict[str, dict[str, Any]] = {}

        for ev in events:
            in_tok = ev.input_tokens or 0
            out_tok = ev.output_tokens or 0
            ev_total = ev.effective_total_tokens
            cached_tok = ev.cached_input_tokens or 0
            create_tok = ev.cache_creation_tokens or 0
            reason_tok = ev.reasoning_tokens or 0

            total_in += in_tok
            total_out += out_tok
            total_tokens_all += ev_total
            total_cached += cached_tok
            total_creation += create_tok
            total_reasoning += reason_tok
            if ev.protocol != "unknown":
                protocols_seen[ev.protocol] += 1

            has_input_tokens = ev.input_tokens is not None and ev.input_tokens > 0
            has_cache_report = ev.cache_field_present and has_input_tokens
            if has_input_tokens:
                token_reported_calls += 1
            if has_cache_report:
                cache_reported_calls += 1
                reported_in_for_cache += in_tok
                reported_cached_for_cache += cached_tok

            if ev.ttft_ms is not None:
                ttft_samples.append(ev.ttft_ms)
            if ev.latency_ms is not None:
                lat_samples.append(ev.latency_ms)

            # By task
            tb = task_buckets.setdefault(
                ev.task_kind,
                {
                    "task_kind": ev.task_kind,
                    "label": task_kind_label(ev.task_kind),
                    "calls": 0,
                    "token_reported_calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "cached_input_tokens": 0,
                    "cache_creation_tokens": 0,
                    "cache_reported_calls": 0,
                    "reported_input_tokens": 0,
                    "reported_cached_tokens": 0,
                    "ttft_samples": [],
                    "latency_samples": [],
                },
            )
            tb["calls"] += 1
            tb["input_tokens"] += in_tok
            tb["output_tokens"] += out_tok
            tb["total_tokens"] += ev_total
            tb["cached_input_tokens"] += cached_tok
            tb["cache_creation_tokens"] += create_tok
            if has_input_tokens:
                tb["token_reported_calls"] += 1
            if has_cache_report:
                tb["cache_reported_calls"] += 1
                tb["reported_input_tokens"] += in_tok
                tb["reported_cached_tokens"] += cached_tok
            if ev.ttft_ms is not None:
                tb["ttft_samples"].append(ev.ttft_ms)
            if ev.latency_ms is not None:
                tb["latency_samples"].append(ev.latency_ms)

            # By provider/model
            mkey = (ev.provider_id or "未命名渠道", ev.model_id or "未标注模型", ev.protocol)
            mb = model_buckets.setdefault(
                mkey,
                {
                    "provider_id": mkey[0],
                    "model_id": mkey[1],
                    "protocol": mkey[2],
                    "protocol_label": PROTOCOL_LABELS.get(mkey[2], "未知协议"),
                    "calls": 0,
                    "token_reported_calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "cached_input_tokens": 0,
                    "cache_creation_tokens": 0,
                    "cache_reported_calls": 0,
                    "reported_input_tokens": 0,
                    "reported_cached_tokens": 0,
                    "ttft_samples": [],
                    "latency_samples": [],
                },
            )
            mb["calls"] += 1
            mb["input_tokens"] += in_tok
            mb["output_tokens"] += out_tok
            mb["total_tokens"] += ev_total
            mb["cached_input_tokens"] += cached_tok
            mb["cache_creation_tokens"] += create_tok
            if has_input_tokens:
                mb["token_reported_calls"] += 1
            if has_cache_report:
                mb["cache_reported_calls"] += 1
                mb["reported_input_tokens"] += in_tok
                mb["reported_cached_tokens"] += cached_tok
            if ev.ttft_ms is not None:
                mb["ttft_samples"].append(ev.ttft_ms)
            if ev.latency_ms is not None:
                mb["latency_samples"].append(ev.latency_ms)

            # Trend bucket (hour for 24h, day for 7d/30d)
            ev_dt = _parse_iso_utc(ev.ts)
            bkey = ev_dt.strftime("%Y-%m-%dT%H:00Z") if range_key == "24h" else ev_dt.strftime("%Y-%m-%d")
            tr = trend_buckets.setdefault(
                bkey,
                {
                    "bucket": bkey,
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cached_input_tokens": 0,
                    "cache_reported_calls": 0,
                    "reported_input_tokens": 0,
                    "reported_cached_tokens": 0,
                },
            )
            tr["calls"] += 1
            tr["input_tokens"] += in_tok
            tr["output_tokens"] += out_tok
            tr["cached_input_tokens"] += cached_tok
            if has_cache_report:
                tr["cache_reported_calls"] += 1
                tr["reported_input_tokens"] += in_tok
                tr["reported_cached_tokens"] += cached_tok

        # Consistent denominator across totals, by_task, by_model, trend, and diagnose():
        # only calls with explicit cache telemetry (`cache_field_present=True` and
        # `input_tokens > 0`) contribute to `cache_hit_rate`, so calls that omit cache
        # fields never dilute real hit rate as false 0% misses.
        reported_hit_rate = (
            round(min(100.0, reported_cached_for_cache * 100.0 / reported_in_for_cache), 1)
            if (reported_in_for_cache > 0 and cache_reported_calls > 0)
            else None
        )
        coverage_denom = token_reported_calls if token_reported_calls > 0 else total_calls
        cache_coverage = (
            round(cache_reported_calls * 100.0 / coverage_denom, 1) if coverage_denom > 0 else 0.0
        )
        unreported_cache_calls = max(0, token_reported_calls - cache_reported_calls)
        unreported_input_tokens = max(0, total_in - reported_in_for_cache)

        by_task_out = []
        for tb in sorted(
            task_buckets.values(),
            key=lambda item: (item["total_tokens"], item["calls"]),
            reverse=True,
        ):
            t_in = tb["input_tokens"]
            t_rep_in = tb["reported_input_tokens"]
            t_tot = tb["total_tokens"]
            t_rate = (
                round(min(100.0, tb["reported_cached_tokens"] * 100.0 / t_rep_in), 1)
                if (t_rep_in > 0 and tb["cache_reported_calls"] > 0)
                else None
            )
            t_cov_denom = tb["token_reported_calls"] if tb["token_reported_calls"] > 0 else tb["calls"]
            t_cov = round(tb["cache_reported_calls"] * 100.0 / t_cov_denom, 1) if t_cov_denom > 0 else 0.0
            by_task_out.append(
                {
                    "task_kind": tb["task_kind"],
                    "label": tb["label"],
                    "calls": tb["calls"],
                    "cache_reported_calls": tb["cache_reported_calls"],
                    "cache_telemetry_coverage": t_cov,
                    "input_tokens": t_in,
                    "reported_input_tokens": t_rep_in,
                    "output_tokens": tb["output_tokens"],
                    "cached_input_tokens": tb["cached_input_tokens"],
                    "cache_creation_tokens": tb["cache_creation_tokens"],
                    "total_tokens": t_tot,
                    "share_pct": round(t_tot * 100.0 / total_tokens_all, 1) if total_tokens_all > 0 else 0.0,
                    "cache_hit_rate": t_rate,
                    "reported_cache_hit_rate": t_rate,
                    "avg_ttft_ms": _mean_int(tb["ttft_samples"]),
                    "p50_latency_ms": _percentile(tb["latency_samples"], 50),
                }
            )

        by_model_out = []
        for mb in sorted(
            model_buckets.values(),
            key=lambda item: (item["total_tokens"], item["calls"]),
            reverse=True,
        ):
            m_in = mb["input_tokens"]
            m_rep_in = mb["reported_input_tokens"]
            m_rate = (
                round(min(100.0, mb["reported_cached_tokens"] * 100.0 / m_rep_in), 1)
                if (m_rep_in > 0 and mb["cache_reported_calls"] > 0)
                else None
            )
            m_cov_denom = mb["token_reported_calls"] if mb["token_reported_calls"] > 0 else mb["calls"]
            m_cov = round(mb["cache_reported_calls"] * 100.0 / m_cov_denom, 1) if m_cov_denom > 0 else 0.0
            by_model_out.append(
                {
                    "provider_id": mb["provider_id"],
                    "model_id": mb["model_id"],
                    "protocol": mb["protocol"],
                    "protocol_label": mb["protocol_label"],
                    "calls": mb["calls"],
                    "cache_reported_calls": mb["cache_reported_calls"],
                    "cache_telemetry_coverage": m_cov,
                    "input_tokens": m_in,
                    "reported_input_tokens": m_rep_in,
                    "output_tokens": mb["output_tokens"],
                    "total_tokens": mb["total_tokens"],
                    "cached_input_tokens": mb["cached_input_tokens"],
                    "cache_creation_tokens": mb["cache_creation_tokens"],
                    "cache_hit_rate": m_rate,
                    "reported_cache_hit_rate": m_rate,
                    "avg_ttft_ms": _mean_int(mb["ttft_samples"]),
                    "p50_latency_ms": _percentile(mb["latency_samples"], 50),
                    "p95_latency_ms": _percentile(mb["latency_samples"], 95),
                }
            )

        trend_out = []
        for bkey in sorted(trend_buckets):
            tr = trend_buckets[bkey]
            b_rep_in = tr["reported_input_tokens"]
            b_rate = (
                round(min(100.0, tr["reported_cached_tokens"] * 100.0 / b_rep_in), 1)
                if (b_rep_in > 0 and tr["cache_reported_calls"] > 0)
                else None
            )
            trend_out.append(
                {
                    "bucket": tr["bucket"],
                    "calls": tr["calls"],
                    "input_tokens": tr["input_tokens"],
                    "reported_input_tokens": b_rep_in,
                    "output_tokens": tr["output_tokens"],
                    "cached_input_tokens": tr["cached_input_tokens"],
                    "cache_hit_rate": b_rate,
                }
            )

        return {
            "range": range_key,
            "window_start": _format_iso_utc(window_start),
            "window_end": _format_iso_utc(ref),
            "generated_at": _format_iso_utc(ref),
            "totals": {
                "calls": total_calls,
                "token_reported_calls": token_reported_calls,
                "cache_reported_calls": cache_reported_calls,
                "unreported_cache_calls": unreported_cache_calls,
                "cache_telemetry_coverage": cache_coverage,
                "input_tokens": total_in,
                "reported_input_tokens": reported_in_for_cache,
                "unreported_input_tokens": unreported_input_tokens,
                "output_tokens": total_out,
                "cached_input_tokens": total_cached,
                "cache_creation_tokens": total_creation,
                "reasoning_tokens": total_reasoning,
                "total_tokens": total_tokens_all,
                "cache_hit_rate": reported_hit_rate,
                "reported_cache_hit_rate": reported_hit_rate,
                "estimated_saved_input_tokens": total_cached,
                "avg_ttft_ms": _mean_int(ttft_samples),
                "p50_ttft_ms": _percentile(ttft_samples, 50),
                "p95_ttft_ms": _percentile(ttft_samples, 95),
                "avg_latency_ms": _mean_int(lat_samples),
                "p50_latency_ms": _percentile(lat_samples, 50),
                "p95_latency_ms": _percentile(lat_samples, 95),
            },
            "protocols": [
                {"protocol": proto, "label": PROTOCOL_LABELS.get(proto, proto), "calls": count}
                for proto, count in protocols_seen.most_common()
            ],
            "by_task": by_task_out,
            "by_model": by_model_out,
            "trend": trend_out,
        }

    def recent(
        self,
        *,
        limit: int = 40,
        task: str | None = None,
        range_key: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Return newest telemetry events, optionally filtered by time range and canonical task kind."""
        bounded_limit = max(1, min(int(limit), 200))
        if range_key is not None and str(range_key).strip() != "":
            norm_range = str(range_key).strip().lower()
            if norm_range not in VALID_RANGES:
                raise ValueError(f"unsupported range: {range_key!r}")
        else:
            norm_range = None

        task_filter = str(task or "").strip().lower()
        if task_filter in ("", "all"):
            normalized_filter = ""
        else:
            resolved = resolve_known_task_kind(task_filter)
            if resolved is None:
                raise ValueError(f"unsupported task: {task!r}")
            normalized_filter = resolved

        ref = _parse_iso_utc(now) if now is not None else datetime.now(timezone.utc)
        events = self._snapshot_events(now=ref)
        if norm_range is not None:
            start_epoch = (ref - VALID_RANGES[norm_range]).timestamp()
            end_epoch = ref.timestamp()
            events = [ev for ev in events if start_epoch <= ev.ts_epoch <= end_epoch + 1.0]
        if normalized_filter:
            filtered = [ev for ev in events if ev.task_kind == normalized_filter]
        else:
            filtered = events
        newest = list(reversed(filtered[-bounded_limit:]))
        result: dict[str, Any] = {
            "task": normalized_filter or "all",
            "limit": bounded_limit,
            "total": len(filtered),
            "items": [ev.to_api_dict() for ev in newest],
        }
        if norm_range is not None:
            result["range"] = norm_range
        return result

    def diagnose(
        self,
        *,
        limit: int = 30,
        ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        events = self._snapshot_events(now=now)
        return diagnose_cache_health(events, limit=limit, ttl_seconds=ttl_seconds)


# Pure-domain directory-keyed store registry (zero framework imports) so any
# pure-domain service (e.g. ModelGateway) and any host adapter share the exact
# same rolling JSONL store instance per storage root. Bounded via LRU eviction.
_STORES_LOCK = threading.RLock()
_STORES_BY_DIR: OrderedDict[str, TokenCacheTelemetryStore] = OrderedDict()
_ACTIVE_STORES_BY_DIR: dict[str, WeakSet[TokenCacheTelemetryStore]] = {}


def _register_active_store(store: TokenCacheTelemetryStore) -> None:
    with _STORES_LOCK:
        bucket = _ACTIVE_STORES_BY_DIR.get(store._dir_key)
        if bucket is None:
            bucket = WeakSet()
            _ACTIVE_STORES_BY_DIR[store._dir_key] = bucket
        bucket.add(store)


def _flush_peer_stores_for_dir(dir_key: str, *, exclude: TokenCacheTelemetryStore | None = None) -> None:
    with _STORES_LOCK:
        bucket = _ACTIVE_STORES_BY_DIR.get(dir_key)
        peers = [s for s in list(bucket) if s is not exclude] if bucket is not None else []
        if bucket is not None and not bucket:
            _ACTIVE_STORES_BY_DIR.pop(dir_key, None)
    for peer in peers:
        peer.flush(timeout=2.0)


def get_store_for_directory(storage_dir: Path | str) -> TokenCacheTelemetryStore:
    key = str(Path(storage_dir).resolve())
    evicted: list[TokenCacheTelemetryStore] = []
    with _STORES_LOCK:
        store = _STORES_BY_DIR.get(key)
        if store is not None:
            _STORES_BY_DIR.move_to_end(key)
            return store
        store = TokenCacheTelemetryStore(Path(key))
        _STORES_BY_DIR[key] = store
        while len(_STORES_BY_DIR) > MAX_CACHED_STORES:
            _, old_store = _STORES_BY_DIR.popitem(last=False)
            evicted.append(old_store)
    for old_store in evicted:
        try:
            old_store.close(timeout=2.0)
        except Exception:
            pass
    return store


def close_store_for_directory(storage_dir: Path | str, *, timeout: float = 5.0) -> None:
    """Flush, close, and remove one directory store from the process registry."""
    key = str(Path(storage_dir).resolve())
    with _STORES_LOCK:
        store = _STORES_BY_DIR.pop(key, None)
    if store is not None:
        store.close(timeout=timeout)


def flush_all_stores(*, timeout: float = 5.0) -> None:
    """Flush pending disk writes for every live store instance."""
    with _STORES_LOCK:
        stores = list(_STORES_BY_DIR.values())
        for bucket in list(_ACTIVE_STORES_BY_DIR.values()):
            for item in list(bucket):
                if item not in stores:
                    stores.append(item)
    for store in stores:
        try:
            store.flush(timeout=timeout)
        except Exception:
            pass


def close_all_stores(*, timeout: float = 5.0) -> None:
    """Flush, close, and clear all cached directory stores (for shutdown/test cleanup)."""
    with _STORES_LOCK:
        stores = list(_STORES_BY_DIR.values())
        _STORES_BY_DIR.clear()
        for bucket in list(_ACTIVE_STORES_BY_DIR.values()):
            for item in list(bucket):
                if item not in stores:
                    stores.append(item)
        _ACTIVE_STORES_BY_DIR.clear()
    for store in stores:
        try:
            store.close(timeout=timeout)
        except Exception:
            pass


atexit.register(close_all_stores)


def record_directory_event(storage_dir: Path | str, **kwargs: Any) -> TokenCacheEvent | None:
    """Passive convenience helper for pure-domain callers; never raises."""
    try:
        store = get_store_for_directory(storage_dir)
        return store.record_call(**kwargs)
    except Exception:
        return None
