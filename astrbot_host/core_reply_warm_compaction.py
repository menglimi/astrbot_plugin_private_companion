"""Warm-prefix async companion history compaction coordinator.

Design highlights:
- True KV-Cache Warm-Prefix Piggyback: captures a lightweight, bounded,
  immutable snapshot of the outbound wire request after a successful main
  chat reply; deep serialization and delta assembly run strictly off-loop in
  ``asyncio.to_thread`` so the event loop never blocks.
- Non-Blocking Background Execution: deduplicated per session (at most one
  in-flight compaction task per session), bounded concurrency, per-job timeout,
  zero milliseconds added to active chat replies.
- Atomic Double-Buffering: completed ``RollingContextSummary`` objects are
  staged in a per-session pending slot and promoted atomically on the NEXT
  turn only after SHA-256 ``history_prefix_digest`` verification, ensuring
  zero stale overwrites across ``/reset`` or host ``llm_compress``.
- Dynamic Model-Limit Triggering: defaults to following the active model's
  real ``max_context_tokens * trigger_ratio`` (e.g. 75% of 1M / 200K / 128K)
  without artificial low throttling, while supporting optional private/group
  manual caps and an optional dedicated ``provider_id`` override.
- Contract-Only Single Retry & Zero-Loss Fallback: rejects forbidden tool
  calls and malformed/empty JSON with strictly at most ONE clean retry (never
  retrying timeouts/network errors); keeps live history intact on transient
  failure and safely degrades to deterministic extractive compaction only under
  repeated failure or critical context pressure.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import inspect
import json
import logging
import re
import threading
import time
from typing import Any

from companion_v2.conversation.history_compaction import (
    CompactionConfig,
    CompactionOutputContractError,
    RollingContextSummary,
    _deterministic_rolling_summary,
    build_compaction_prompt,
    build_warm_compaction_instruction,
    build_warm_compaction_retry_instruction,
    encode_message_for_compaction,
    history_prefix_digest,
    is_compaction_summary_message,
    parse_companion_summary_json,
)
from companion_v2.conversation.tool_result_condenser import matches_conversation_scope

logger = logging.getLogger(__name__)

DEFAULT_FALLBACK_MAX_CONTEXT_TOKENS = 128_000
CRITICAL_CONTEXT_PRESSURE_RATIO = 0.90
MAX_CONCURRENT_COMPACTION_JOBS = 4
DEFAULT_SNAPSHOT_TTL_SECONDS = 1800.0
_BASE_FAILURE_COOLDOWN_SECONDS = 30.0
_MAX_FAILURE_COOLDOWN_SECONDS = 300.0
_CONSECUTIVE_FAILURES_FOR_FALLBACK = 2
_IMAGE_TOKEN_ESTIMATE = 765
_AUDIO_TOKEN_ESTIMATE = 500
_UNDERREPORT_RATIO = 0.5
_UNDERREPORT_MIN_LOCAL_TOKENS = 2048
_EMOJI_RE = re.compile("[\u200d\u2600-\u27bf\ufe00-\ufe0f\U0001f000-\U0001faff]")
_PRIVATE_WIRE_KEYS = frozenset({
    "_turn_continuation",
    "_no_save",
    "_is_begin_dialog",
    "_synthetic_source",
    "_pc_compaction_summary",
})


def _attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _positive_int(value: Any) -> int:
    if type(value) is int and value > 0:
        return value
    return 0


def _estimate_text_tokens(text: str) -> int:
    if not text:
        return 0
    if text.isascii():
        return max(1, int(len(text) * 0.30))
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    emojis = len(_EMOJI_RE.findall(text))
    other = max(0, len(text) - cjk - emojis)
    return max(1, int(cjk * 1.15 + emojis * 2.0 + other * 0.35))


def estimate_messages_tokens(
    messages: Sequence[Any],
    *,
    reported_input_tokens: int = 0,
    extra_overhead_tokens: int = 0,
) -> int:
    """Estimate prompt token usage with an under-reporting guard matching AstrBot core."""
    text_and_tool_tokens = max(0, int(extra_overhead_tokens))
    media_tokens = 0
    for msg in messages:
        content = _attr(msg, "content")
        if isinstance(content, str):
            text_and_tool_tokens += _estimate_text_tokens(content)
        elif isinstance(content, Sequence) and not isinstance(content, (bytes, bytearray)):
            for part in content:
                if isinstance(part, str):
                    text_and_tool_tokens += _estimate_text_tokens(part)
                    continue
                ptype = str(_attr(part, "type") or "").strip().lower()
                if ptype in {"image_url", "image"}:
                    media_tokens += _IMAGE_TOKEN_ESTIMATE
                elif ptype in {"audio_url", "input_audio", "audio"}:
                    media_tokens += _AUDIO_TOKEN_ESTIMATE
                elif ptype in {"think", "thinking", "reasoning"}:
                    think = _attr(part, "think") or _attr(part, "text") or ""
                    if isinstance(think, str):
                        text_and_tool_tokens += _estimate_text_tokens(think)
                else:
                    text = _attr(part, "text")
                    if isinstance(text, str):
                        text_and_tool_tokens += _estimate_text_tokens(text)
        tool_calls = _attr(msg, "tool_calls")
        if isinstance(tool_calls, Sequence) and not isinstance(tool_calls, (str, bytes)):
            for call in tool_calls:
                try:
                    raw = (
                        call.model_dump()
                        if hasattr(call, "model_dump") and callable(call.model_dump)
                        else call
                    )
                    serialized = json.dumps(raw, ensure_ascii=False, default=str)
                except Exception:
                    serialized = str(call)
                text_and_tool_tokens += _estimate_text_tokens(serialized)

    local_est = text_and_tool_tokens + media_tokens
    reported = _positive_int(reported_input_tokens)
    if reported > 0:
        if (
            local_est >= _UNDERREPORT_MIN_LOCAL_TOKENS
            and reported < local_est * _UNDERREPORT_RATIO
        ):
            return max(reported, local_est)
        return reported
    return local_est


def _lookup_llm_metadata_context(model_name: str) -> int:
    if not model_name or not isinstance(model_name, str):
        return 0
    try:
        from astrbot.core.utils.llm_metadata import LLM_METADATAS
    except Exception:
        return 0
    if not isinstance(LLM_METADATAS, Mapping):
        return 0
    raw = model_name.strip()
    candidates = [raw]
    if "/" in raw:
        candidates.append(raw.rsplit("/", 1)[-1])
    expanded: list[str] = []
    for cand in candidates:
        if cand and cand not in expanded:
            expanded.append(cand)
        if ":" in cand:
            base = cand.split(":", 1)[0]
            if base and base not in expanded:
                expanded.append(base)
    for cand in expanded:
        info = LLM_METADATAS.get(cand)
        if isinstance(info, Mapping):
            limit = info.get("limit")
            if isinstance(limit, Mapping):
                ctx = _positive_int(limit.get("context"))
                if ctx > 0:
                    return ctx
            ctx = _positive_int(info.get("context_window") or info.get("max_context_tokens"))
            if ctx > 0:
                return ctx
    return 0


def resolve_model_max_context_tokens(
    *,
    runner: Any = None,
    provider: Any = None,
    model: str | None = None,
    fallback: int = DEFAULT_FALLBACK_MAX_CONTEXT_TOKENS,
) -> int:
    """Resolve the active model's real context token window without artificial low caps."""
    if runner is not None:
        mgr_cfg = getattr(runner, "request_context_manager_config", None)
        ctx_tokens = _positive_int(getattr(mgr_cfg, "max_context_tokens", None))
        if ctx_tokens > 0:
            return ctx_tokens
        mgr = getattr(runner, "request_context_manager", None)
        mgr_inner_cfg = getattr(mgr, "config", None)
        ctx_tokens = _positive_int(getattr(mgr_inner_cfg, "max_context_tokens", None))
        if ctx_tokens > 0:
            return ctx_tokens

    if provider is not None:
        prov_cfg = getattr(provider, "provider_config", None)
        if isinstance(prov_cfg, Mapping):
            ctx_tokens = _positive_int(
                prov_cfg.get("max_context_tokens") or prov_cfg.get("context_window")
            )
            if ctx_tokens > 0:
                return ctx_tokens

    model_candidates: list[str] = []
    if isinstance(model, str) and model.strip():
        model_candidates.append(model.strip())
    if provider is not None:
        getter = getattr(provider, "get_model", None)
        if callable(getter):
            try:
                prov_model = getter()
                if isinstance(prov_model, str) and prov_model.strip() and prov_model.strip() not in model_candidates:
                    model_candidates.append(prov_model.strip())
            except Exception:
                pass
        prov_model_attr = getattr(provider, "model_name", None)
        if isinstance(prov_model_attr, str) and prov_model_attr.strip() and prov_model_attr.strip() not in model_candidates:
            model_candidates.append(prov_model_attr.strip())

    for cand in model_candidates:
        found = _lookup_llm_metadata_context(cand)
        if found > 0:
            return found

    return max(4096, int(fallback))


def evaluate_warm_compaction_trigger(
    working_canonical: Sequence[Mapping[str, Any]],
    *,
    config: CompactionConfig,
    is_group: bool,
    effective_context_tokens: int,
    max_context_tokens: int,
) -> tuple[bool, str, dict[str, Any]]:
    """Decide whether warm async compaction should run, defaulting to real model context window."""
    if not config.is_enabled_for_scope(is_group=is_group):
        return False, "scope_disabled", {}

    body = [msg for msg in working_canonical if not is_compaction_summary_message(msg)]
    msg_count = len(body)
    total_chars = sum(
        len(str(msg.get("content") or ""))
        if isinstance(msg.get("content"), str)
        else len(json.dumps(msg.get("content"), ensure_ascii=False, default=str))
        for msg in body
    )
    token_threshold = max(1, int(max(4096, int(max_context_tokens)) * float(config.trigger_ratio)))
    manual_msgs = config.manual_max_messages_for_scope(is_group=is_group)
    manual_chars = config.manual_max_chars_for_scope(is_group=is_group)

    details = {
        "effective_context_tokens": int(effective_context_tokens),
        "max_context_tokens": int(max_context_tokens),
        "token_threshold": token_threshold,
        "working_messages": msg_count,
        "working_chars": total_chars,
        "manual_max_messages": manual_msgs,
        "manual_max_chars": manual_chars,
    }

    if msg_count <= 1:
        return False, "insufficient_turns", details

    if effective_context_tokens >= token_threshold:
        return True, "model_context_ratio", details
    if manual_msgs > 0 and msg_count >= manual_msgs:
        return True, "manual_max_messages", details
    if manual_chars > 0 and total_chars >= manual_chars:
        return True, "manual_max_chars", details
    return False, "below_threshold", details


@dataclass(frozen=True)
class WarmPrefixSnapshot:
    """Bounded, immutable warm-prefix snapshot captured after a successful main chat reply."""

    session_key: str
    is_group: bool
    group_key: str
    wire_messages: tuple[Any, ...]
    system_prompt: str | None
    func_tool: Any
    model: str | None
    provider: Any
    host_context: Any
    assistant_reply_text: str
    prompt_tokens: int
    max_context_tokens: int
    captured_at: float
    session_id: str | None = None
    conversation_id: str | None = None
    persona_id: str | None = None


@dataclass(frozen=True)
class PendingCompactionCommit:
    """Double-buffered compaction result waiting for atomic promotion on the next turn."""

    session_key: str
    summary: RollingContextSummary
    compacted_through: int
    compacted_prefix_hash: str
    config_signature: tuple[Any, ...]
    is_group: bool
    group_key: str
    evicted_canonical: tuple[dict[str, Any], ...]
    source_mode: str
    created_at: float


class WarmCompactionTelemetry:
    """Thread-safe telemetry aggregator for 陪伴小屋 Token/Cache diagnostics & 「灵动升级」."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.scheduled_count: int = 0
        self.completed_count: int = 0
        self.applied_count: int = 0
        self.retry_count: int = 0
        self.fallback_count: int = 0
        self.failed_count: int = 0
        self.timeout_count: int = 0
        self.stale_discarded_count: int = 0
        self.deduped_count: int = 0
        self.tool_call_rejected_count: int = 0
        self.media_text_only_retry_count: int = 0
        self.total_prompt_tokens: int = 0
        self.total_cached_input_tokens: int = 0
        self.total_output_tokens: int = 0
        self.last_prompt_tokens: int = 0
        self.last_cached_input_tokens: int = 0
        self.last_cache_hit_rate: float | None = None
        self.total_latency_ms: float = 0.0
        self.latency_samples: int = 0
        self.last_latency_ms: float = 0.0
        self.last_mode: str = ""
        self.last_trigger_reason: str = ""
        self.last_model: str = ""
        self.last_error_code: str = ""
        self.last_completed_at: float = 0.0

    def record_scheduled(self, *, trigger_reason: str) -> None:
        with self._lock:
            self.scheduled_count += 1
            self.last_trigger_reason = trigger_reason

    def record_deduped(self) -> None:
        with self._lock:
            self.deduped_count += 1

    def record_retry(self) -> None:
        with self._lock:
            self.retry_count += 1

    def record_tool_call_rejected(self) -> None:
        with self._lock:
            self.tool_call_rejected_count += 1

    def record_media_text_only_retry(self) -> None:
        with self._lock:
            self.media_text_only_retry_count += 1

    def record_completed(
        self,
        *,
        mode: str,
        model: str,
        latency_ms: float,
        prompt_tokens: int,
        cached_input_tokens: int,
        output_tokens: int,
        now: float,
    ) -> None:
        with self._lock:
            self.completed_count += 1
            self.last_mode = mode
            self.last_model = model
            self.last_latency_ms = round(max(0.0, float(latency_ms)), 2)
            self.total_latency_ms += max(0.0, float(latency_ms))
            self.latency_samples += 1
            self.last_error_code = ""
            self.last_completed_at = now
            p_tok = max(0, int(prompt_tokens))
            c_tok = max(0, min(p_tok, int(cached_input_tokens))) if p_tok > 0 else max(0, int(cached_input_tokens))
            o_tok = max(0, int(output_tokens))
            self.last_prompt_tokens = p_tok
            self.last_cached_input_tokens = c_tok
            self.total_prompt_tokens += p_tok
            self.total_cached_input_tokens += c_tok
            self.total_output_tokens += o_tok
            self.last_cache_hit_rate = round(c_tok / p_tok, 4) if p_tok > 0 else None

    def record_applied(self) -> None:
        with self._lock:
            self.applied_count += 1

    def record_fallback(self, *, error_code: str) -> None:
        with self._lock:
            self.fallback_count += 1
            self.last_mode = "extractive_fallback"
            self.last_error_code = error_code

    def record_failure(self, *, error_code: str, is_timeout: bool = False) -> None:
        with self._lock:
            self.failed_count += 1
            if is_timeout:
                self.timeout_count += 1
            self.last_error_code = error_code

    def record_stale_discarded(self) -> None:
        with self._lock:
            self.stale_discarded_count += 1

    def snapshot(
        self,
        *,
        in_flight_sessions: int = 0,
        snapshot_sessions: int = 0,
        pending_commits: int = 0,
    ) -> dict[str, Any]:
        with self._lock:
            avg_cache_hit = (
                round(self.total_cached_input_tokens / self.total_prompt_tokens, 4)
                if self.total_prompt_tokens > 0
                else None
            )
            avg_latency = (
                round(self.total_latency_ms / self.latency_samples, 2)
                if self.latency_samples > 0
                else 0.0
            )
            return {
                "scheduled_count": self.scheduled_count,
                "completed_count": self.completed_count,
                "applied_count": self.applied_count,
                "retry_count": self.retry_count,
                "fallback_count": self.fallback_count,
                "failed_count": self.failed_count,
                "timeout_count": self.timeout_count,
                "stale_discarded_count": self.stale_discarded_count,
                "deduped_count": self.deduped_count,
                "tool_call_rejected_count": self.tool_call_rejected_count,
                "media_text_only_retry_count": self.media_text_only_retry_count,
                "total_prompt_tokens": self.total_prompt_tokens,
                "total_cached_input_tokens": self.total_cached_input_tokens,
                "total_output_tokens": self.total_output_tokens,
                "last_prompt_tokens": self.last_prompt_tokens,
                "last_cached_input_tokens": self.last_cached_input_tokens,
                "last_cache_hit_rate": self.last_cache_hit_rate,
                "avg_cache_hit_rate": avg_cache_hit,
                "last_latency_ms": self.last_latency_ms,
                "avg_latency_ms": avg_latency,
                "last_mode": self.last_mode,
                "last_trigger_reason": self.last_trigger_reason,
                "last_model": self.last_model,
                "last_error_code": self.last_error_code,
                "last_completed_at": self.last_completed_at,
                "in_flight_sessions": int(in_flight_sessions),
                "snapshot_sessions": int(snapshot_sessions),
                "pending_commits": int(pending_commits),
            }


class _CompactionProviderError(RuntimeError):
    """Non-contract provider/transport error (must NOT trigger JSON contract retry)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _serialize_wire_message_for_provider(message: Any) -> dict[str, Any]:
    """Detach and serialize a dict or AstrBot ``Message`` off-loop into a clean provider dict."""
    if isinstance(message, Mapping):
        raw: dict[str, Any] = {}
        for key, value in message.items():
            if key in _PRIVATE_WIRE_KEYS:
                continue
            raw[key] = _detach_json_value(value)
        return raw

    dumper = getattr(message, "model_dump", None)
    if callable(dumper):
        try:
            dumped = dumper(exclude_none=True)
            if isinstance(dumped, Mapping):
                return {
                    k: _detach_json_value(v)
                    for k, v in dumped.items()
                    if k not in _PRIVATE_WIRE_KEYS
                }
        except Exception:
            pass

    role = str(_attr(message, "role") or "user")
    content = _detach_json_value(_attr(message, "content"))
    out: dict[str, Any] = {"role": role, "content": content}
    for key in ("name", "tool_call_id", "call_id", "tool_calls"):
        val = _attr(message, key)
        if val is not None:
            out[key] = _detach_json_value(val)
    return out


def _detach_json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {
            str(k): _detach_json_value(v)
            for k, v in value.items()
            if str(k) not in _PRIVATE_WIRE_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_detach_json_value(item) for item in value]
    dumper = getattr(value, "model_dump", None)
    if callable(dumper):
        try:
            return _detach_json_value(dumper(exclude_none=True))
        except Exception:
            pass
    if hasattr(value, "__dict__"):
        return {
            k: _detach_json_value(v)
            for k, v in vars(value).items()
            if not k.startswith("_")
        }
    return str(value)


def _message_fingerprint(msg: Mapping[str, Any]) -> str:
    return history_prefix_digest([msg])


def _strip_media_blocks_from_contexts(
    contexts: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    """Replace multimodal image/audio parts with compact text placeholders for text-only retry."""
    changed = False
    rebuilt: list[dict[str, Any]] = []
    for msg in contexts:
        content = msg.get("content")
        if not isinstance(content, list):
            rebuilt.append(dict(msg))
            continue
        new_parts: list[Any] = []
        msg_changed = False
        for part in content:
            if isinstance(part, Mapping):
                ptype = str(part.get("type") or "").strip().lower()
                if ptype in {"image_url", "image"}:
                    new_parts.append({"type": "text", "text": "[图片]"})
                    msg_changed = True
                    continue
                if ptype in {"input_audio", "audio_url", "audio"}:
                    new_parts.append({"type": "text", "text": "[音频]"})
                    msg_changed = True
                    continue
            new_parts.append(part)
        if msg_changed:
            changed = True
            updated = dict(msg)
            updated["content"] = new_parts
            rebuilt.append(updated)
        else:
            rebuilt.append(dict(msg))
    return rebuilt, changed


def _build_compaction_call_sync(
    *,
    snapshot: WarmPrefixSnapshot,
    previous_summary: RollingContextSummary | None,
    evicted_canonical: Sequence[Mapping[str, Any]],
    retained_canonical: Sequence[Mapping[str, Any]],
    reuse_warm_prefix: bool,
    max_summary_chars: int,
) -> dict[str, Any]:
    """Assemble detached compaction payload strictly in a worker thread (zero event-loop stall)."""
    if not reuse_warm_prefix:
        prompt = build_compaction_prompt(
            previous_summary,
            evicted_canonical,
            is_group=snapshot.is_group,
            max_summary_chars=max_summary_chars,
        )
        return {
            "contexts": [{"role": "user", "content": prompt}],
            "system_prompt": None,
            "func_tool": None,
            "model": None,
            "session_id": None,
            "conversation_id": None,
            "persona_id": None,
            "reuse_warm_prefix": False,
        }

    # Exact warm-prefix clone: preserve byte-identical system/tools/history prefix!
    wire_dicts = [_serialize_wire_message_for_provider(msg) for msg in snapshot.wire_messages]
    covered_fingerprints = {_message_fingerprint(msg) for msg in wire_dicts}

    # Preserve valid user/assistant alternation when main reply completed cleanly.
    reply_text = snapshot.assistant_reply_text.strip()
    if reply_text and (
        not wire_dicts
        or str(wire_dicts[-1].get("role") or "").strip().lower() != "assistant"
        or wire_dicts[-1].get("tool_calls")
    ):
        wire_dicts.append({"role": "assistant", "content": reply_text})

    # Compute delta material not already present in the warm prefix snapshot.
    delta_lines: list[str] = []
    seen_delta = set(covered_fingerprints)
    seen_encoded = {
        encoded
        for msg in wire_dicts
        if (encoded := encode_message_for_compaction(msg))
    }
    candidates: list[Mapping[str, Any]] = []
    if previous_summary is not None and previous_summary.has_content:
        prev_msg = previous_summary.to_message(max_chars=max_summary_chars)
        candidates.append(prev_msg)
    candidates.extend(evicted_canonical)
    candidates.extend(retained_canonical)
    for msg in candidates:
        fp = _message_fingerprint(msg)
        if fp in seen_delta:
            continue
        seen_delta.add(fp)
        encoded = encode_message_for_compaction(msg)
        if encoded and encoded not in seen_encoded:
            seen_encoded.add(encoded)
            delta_lines.append(encoded)

    instruction = build_warm_compaction_instruction(
        is_group=snapshot.is_group,
        max_summary_chars=max_summary_chars,
    )
    tail_sections: list[str] = []
    if delta_lines:
        tail_sections.append("<delta_conversation_material>")
        tail_sections.extend(delta_lines)
        tail_sections.append("</delta_conversation_material>")
    if retained_canonical:
        anchor_raw = encode_message_for_compaction(retained_canonical[0], max_text_chars=96, max_tool_chars=96)
        if anchor_raw:
            tail_sections.append(
                f"【收拢边界提示】本次收拢较早 {len(evicted_canonical)} 条消息；"
                f"近期原文将从 {anchor_raw} 起完整保留，请重点收拢该节点之前的脉络并融合旧摘要，避免复述该节点之后已保留的近期原文。"
            )
    tail_sections.append(instruction)
    wire_dicts.append({"role": "user", "content": "\n".join(tail_sections)})

    # Only forward system_prompt separately if contexts[0] isn't already a system message.
    has_leading_system = bool(wire_dicts and str(wire_dicts[0].get("role") or "").lower() == "system")
    return {
        "contexts": wire_dicts,
        "system_prompt": None if has_leading_system else snapshot.system_prompt,
        "func_tool": snapshot.func_tool,
        "model": snapshot.model,
        "session_id": snapshot.session_id,
        "conversation_id": snapshot.conversation_id,
        "persona_id": snapshot.persona_id,
        "reuse_warm_prefix": True,
    }


def _provider_id_of(provider: Any) -> str:
    if provider is None:
        return ""
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        pid = cfg.get("id")
        if isinstance(pid, str) and pid.strip():
            return pid.strip()
    meta_fn = getattr(provider, "meta", None)
    if callable(meta_fn):
        try:
            meta = meta_fn()
            pid = getattr(meta, "id", None)
            if isinstance(pid, str) and pid.strip():
                return pid.strip()
        except Exception:
            pass
    return ""


def _resolve_target_provider(
    snapshot: WarmPrefixSnapshot,
    config: CompactionConfig,
) -> tuple[Any, bool]:
    """Return ``(provider, reuse_warm_prefix)`` honoring optional ``provider_id`` override."""
    override_id = config.provider_id.strip()
    main_provider = snapshot.provider
    if not override_id:
        return main_provider, True

    if main_provider is not None and _provider_id_of(main_provider) == override_id:
        return main_provider, True

    from .live_provider_catalog import get_live_provider

    override = get_live_provider(snapshot.host_context, override_id, kind="text")
    if override is not None:
        return override, override is main_provider
    logger.warning("[CompanionV2] 指定的历史压缩 Provider(%s) 不可用，回退复用主回复模型", override_id)
    return main_provider, True


def _extract_response_text(response: Any) -> str:
    text = getattr(response, "completion_text", None)
    if isinstance(text, str) and text.strip():
        return text
    chain = getattr(response, "result_chain", None)
    getter = getattr(chain, "get_plain_text", None) if chain is not None else None
    if callable(getter):
        try:
            plain = getter()
            if isinstance(plain, str):
                return plain
        except Exception:
            pass
    return text if isinstance(text, str) else ""


def _response_has_tool_calls(response: Any) -> bool:
    for attr in ("tools_call_name", "tools_call_ids", "tools_call_args", "tool_calls"):
        val = getattr(response, attr, None)
        if val:
            return True
    return False


def _extract_response_usage(response: Any) -> tuple[int, int, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0, 0
    if isinstance(usage, Mapping):
        input_toks = int(usage.get("input") or usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        cached_toks = int(
            usage.get("input_cached")
            or usage.get("cached_input_tokens")
            or usage.get("prompt_cache_hit_tokens")
            or 0
        )
        output_toks = int(usage.get("output") or usage.get("output_tokens") or usage.get("completion_tokens") or 0)
        return max(0, input_toks), max(0, cached_toks), max(0, output_toks)
    input_toks = int(getattr(usage, "input", None) or getattr(usage, "reported_input", None) or 0)
    cached_toks = int(getattr(usage, "input_cached", None) or getattr(usage, "reported_cached", None) or 0)
    output_toks = int(getattr(usage, "output", None) or getattr(usage, "reported_output", None) or 0)
    return max(0, input_toks), max(0, cached_toks), max(0, output_toks)


def _build_text_chat_kwargs(
    provider: Any,
    *,
    system_prompt: str | None,
    func_tool: Any,
    model: str | None,
    reuse_warm_prefix: bool,
    session_id: str | None = None,
    conversation_id: str | None = None,
    persona_id: str | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    try:
        sig = inspect.signature(provider.text_chat)
        params = sig.parameters
        has_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    except (TypeError, ValueError):
        params = {}
        has_var_kw = False

    def _accepts(name: str) -> bool:
        return name in params or has_var_kw

    if system_prompt and _accepts("system_prompt"):
        kwargs["system_prompt"] = system_prompt
    if model and reuse_warm_prefix and _accepts("model"):
        kwargs["model"] = model
    if reuse_warm_prefix:
        # Forward sticky KV-cache routing identifiers (conversation headers & prompt_cache_key).
        if isinstance(session_id, str) and session_id.strip() and _accepts("session_id"):
            kwargs["session_id"] = session_id.strip()
        if isinstance(conversation_id, str) and conversation_id.strip() and _accepts("conversation_id"):
            kwargs["conversation_id"] = conversation_id.strip()
        if isinstance(persona_id, str) and persona_id.strip() and (
            "persona_id" in params
            or (has_var_kw and bool(getattr(provider, "_accepts_prompt_cache_persona_id", False)))
        ):
            kwargs["persona_id"] = persona_id.strip()
    if _accepts("request_max_retries"):
        kwargs["request_max_retries"] = 1

    # Forward static wire tools in warm-prefix mode so tools-first KV-cache stays hot,
    # while explicitly disabling tool invocation via tool_choice="none".
    has_tools = False
    if reuse_warm_prefix and func_tool is not None:
        empty_fn = getattr(func_tool, "empty", None)
        if callable(empty_fn):
            has_tools = not bool(empty_fn())
        else:
            tools_list = getattr(func_tool, "tools", None)
            has_tools = bool(tools_list)
    if has_tools:
        prov_cfg = getattr(provider, "provider_config", None)
        modalities = prov_cfg.get("modalities") if isinstance(prov_cfg, Mapping) else None
        if not (isinstance(modalities, list) and modalities and "tool_use" not in modalities):
            if _accepts("func_tool"):
                kwargs["func_tool"] = func_tool
            if _accepts("tool_choice"):
                kwargs["tool_choice"] = "none"
    return kwargs


class WarmCompactionCoordinator:
    """Manages bounded warm snapshots, deduped background tasks, double-buffer commits & telemetry."""

    def __init__(
        self,
        *,
        max_sessions: int = 256,
        max_concurrent_jobs: int = MAX_CONCURRENT_COMPACTION_JOBS,
        snapshot_ttl_seconds: float = DEFAULT_SNAPSHOT_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_sessions = max(1, int(max_sessions))
        self._max_concurrent_jobs = max(1, int(max_concurrent_jobs))
        self._snapshot_ttl_seconds = max(30.0, float(snapshot_ttl_seconds))
        self._clock = clock
        self._lock = threading.RLock()
        self._snapshots: OrderedDict[str, WarmPrefixSnapshot] = OrderedDict()
        self._pending_commits: OrderedDict[str, PendingCompactionCommit] = OrderedDict()
        self._in_flight: dict[str, asyncio.Task[Any]] = {}
        self._closed = False
        self._session_generations: dict[str, int] = {}
        self._failure_state: dict[str, tuple[int, float]] = {}
        self._loop_semaphores: dict[int, asyncio.Semaphore] = {}
        self.telemetry = WarmCompactionTelemetry()

    def _evict_expired_snapshots_locked(self, now: float) -> None:
        cutoff = now - self._snapshot_ttl_seconds
        expired = [k for k, snap in self._snapshots.items() if snap.captured_at < cutoff]
        for key in expired:
            self._snapshots.pop(key, None)

    def _semaphore_for_current_loop(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        sem = self._loop_semaphores.get(loop_id)
        if sem is None:
            sem = asyncio.Semaphore(self._max_concurrent_jobs)
            self._loop_semaphores[loop_id] = sem
            if len(self._loop_semaphores) > 8:
                oldest = next(iter(self._loop_semaphores))
                if oldest != loop_id:
                    self._loop_semaphores.pop(oldest, None)
        return sem

    def record_snapshot(self, snapshot: WarmPrefixSnapshot) -> None:
        """Store an immutable warm-prefix snapshot in bounded TTL/LRU memory (zero deepcopy)."""
        now = self._clock()
        with self._lock:
            if self._closed:
                return
            self._evict_expired_snapshots_locked(now)
            self._snapshots[snapshot.session_key] = snapshot
            self._snapshots.move_to_end(snapshot.session_key)
            while len(self._snapshots) > self._max_sessions:
                self._snapshots.popitem(last=False)

    def get_snapshot(self, session_key: str) -> WarmPrefixSnapshot | None:
        now = self._clock()
        with self._lock:
            self._evict_expired_snapshots_locked(now)
            snap = self._snapshots.get(session_key)
            if snap is not None:
                self._snapshots.move_to_end(session_key)
            return snap

    def peek_pending_commit(self, session_key: str) -> PendingCompactionCommit | None:
        with self._lock:
            return self._pending_commits.get(session_key)

    def pop_pending_commit(self, session_key: str) -> PendingCompactionCommit | None:
        with self._lock:
            return self._pending_commits.pop(session_key, None)

    def _store_pending_commit(self, commit: PendingCompactionCommit, *, expected_generation: int | None = None) -> bool:
        with self._lock:
            if self._closed:
                return False
            if expected_generation is not None and self._session_generations.get(commit.session_key, 0) != expected_generation:
                self.telemetry.record_stale_discarded()
                return False
            self._pending_commits[commit.session_key] = commit
            self._pending_commits.move_to_end(commit.session_key)
            while len(self._pending_commits) > self._max_sessions:
                self._pending_commits.popitem(last=False)
            # Release consumed warm snapshot immediately to keep RAM footprint minimal.
            self._snapshots.pop(commit.session_key, None)
            return True

    def discard_scope(self, scope: str) -> None:
        """Cancel jobs on the event loop, including those whose cursor was evicted."""
        with self._lock:
            keys = (
                self._snapshots.keys() | self._pending_commits.keys()
                | self._in_flight.keys() | self._failure_state.keys()
            )
            for key in keys:
                if matches_conversation_scope(key, scope):
                    self.discard_session(key, count_stale=True)

    def discard_session(self, session_key: str, *, count_stale: bool = False) -> None:
        """Fence generation, cancel obsolete in-flight job, and clear snapshot/pending commit."""
        with self._lock:
            self._session_generations[session_key] = self._session_generations.get(session_key, 0) + 1
            self._snapshots.pop(session_key, None)
            removed = self._pending_commits.pop(session_key, None)
            self._failure_state.pop(session_key, None)
            task = self._in_flight.pop(session_key, None)
        if task is not None and not task.done():
            task.cancel()
        if count_stale and (removed is not None or task is not None):
            self.telemetry.record_stale_discarded()

    def is_in_flight(self, session_key: str) -> bool:
        with self._lock:
            task = self._in_flight.get(session_key)
            return task is not None and not task.done()

    def telemetry_snapshot(self) -> dict[str, Any]:
        with self._lock:
            in_flight = sum(1 for task in self._in_flight.values() if not task.done())
            snaps = len(self._snapshots)
            pending = len(self._pending_commits)
        return self.telemetry.snapshot(
            in_flight_sessions=in_flight,
            snapshot_sessions=snaps,
            pending_commits=pending,
        )

    def schedule_compaction(
        self,
        *,
        snapshot: WarmPrefixSnapshot,
        config: CompactionConfig,
        config_signature: tuple[Any, ...],
        previous_summary: RollingContextSummary | None,
        evicted_canonical: Sequence[Mapping[str, Any]],
        retained_canonical: Sequence[Mapping[str, Any]],
        new_compacted_through: int,
        new_compacted_prefix_hash: str,
        trigger_reason: str,
        critical_pressure: bool = False,
    ) -> bool:
        """Launch a non-blocking, per-session deduplicated background warm compaction task."""
        session_key = snapshot.session_key
        if not evicted_canonical or new_compacted_through <= 0:
            return False
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False

        now = self._clock()
        with self._lock:
            if self._closed:
                return False
            existing = self._in_flight.get(session_key)
            if existing is not None and not existing.done():
                self.telemetry.record_deduped()
                return False
            # Do not re-run the exact same boundary if already double-buffered and waiting!
            pending = self._pending_commits.get(session_key)
            if (
                pending is not None
                and pending.compacted_through == new_compacted_through
                and pending.compacted_prefix_hash == new_compacted_prefix_hash
                and pending.config_signature == config_signature
            ):
                self.telemetry.record_deduped()
                return False
            failures, cooldown_until = self._failure_state.get(session_key, (0, 0.0))
            if not critical_pressure and now < cooldown_until:
                return False

            evicted_frozen = tuple(dict(msg) for msg in evicted_canonical)
            retained_frozen = tuple(dict(msg) for msg in retained_canonical)
            job_generation = self._session_generations.get(session_key, 0)
            task = loop.create_task(
                self._run_job(
                    snapshot=snapshot,
                    config=config,
                    config_signature=config_signature,
                    previous_summary=previous_summary,
                    evicted_canonical=evicted_frozen,
                    retained_canonical=retained_frozen,
                    new_compacted_through=new_compacted_through,
                    new_compacted_prefix_hash=new_compacted_prefix_hash,
                    trigger_reason=trigger_reason,
                    critical_pressure=critical_pressure,
                    expected_generation=job_generation,
                ),
                name=f"warm-compaction:{session_key[:48]}",
            )
            self._in_flight[session_key] = task

        self.telemetry.record_scheduled(trigger_reason=trigger_reason)

        def _cleanup(done_task: asyncio.Task[Any]) -> None:
            with self._lock:
                if self._in_flight.get(session_key) is done_task:
                    self._in_flight.pop(session_key, None)
            if not done_task.cancelled():
                exc = done_task.exception()
                if exc is not None:
                    logger.debug(
                        "[CompanionV2] 后台热前缀压缩任务异常结束 session=%s error_type=%s",
                        session_key,
                        type(exc).__name__,
                    )

        task.add_done_callback(_cleanup)
        return True

    async def _invoke_provider_once(
        self,
        provider: Any,
        *,
        contexts: list[dict[str, Any]],
        chat_kwargs: dict[str, Any],
        timeout_seconds: float,
    ) -> Any:
        try:
            response = await asyncio.wait_for(
                provider.text_chat(contexts=contexts, **chat_kwargs),
                timeout=max(0.5, timeout_seconds),
            )
        except asyncio.TimeoutError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Multimodal fallback: retry once text-only if payload contained images/audio.
            text_only, stripped = _strip_media_blocks_from_contexts(contexts)
            if stripped:
                self.telemetry.record_media_text_only_retry()
                try:
                    response = await asyncio.wait_for(
                        provider.text_chat(contexts=text_only, **chat_kwargs),
                        timeout=max(0.5, timeout_seconds),
                    )
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    raise
                except Exception as retry_exc:
                    raise _CompactionProviderError(
                        type(retry_exc).__name__,
                        f"warm compaction text-only retry failed: {retry_exc}",
                    ) from retry_exc
            else:
                raise _CompactionProviderError(
                    type(exc).__name__,
                    f"warm compaction provider error: {exc}",
                ) from exc

        if response is None or getattr(response, "role", None) == "err":
            text_only, stripped = _strip_media_blocks_from_contexts(contexts)
            if stripped:
                self.telemetry.record_media_text_only_retry()
                response = await asyncio.wait_for(
                    provider.text_chat(contexts=text_only, **chat_kwargs),
                    timeout=max(0.5, timeout_seconds),
                )
            if response is None or getattr(response, "role", None) == "err":
                raise _CompactionProviderError(
                    "provider_error_role",
                    str(_extract_response_text(response) or "provider returned err role"),
                )
        return response

    async def _generate_and_validate_summary(
        self,
        *,
        provider: Any,
        payload: dict[str, Any],
        previous_summary: RollingContextSummary | None,
        evicted_count: int,
        timeout_seconds: float,
    ) -> tuple[RollingContextSummary, Any]:
        contexts: list[dict[str, Any]] = payload["contexts"]
        chat_kwargs = _build_text_chat_kwargs(
            provider,
            system_prompt=payload.get("system_prompt"),
            func_tool=payload.get("func_tool"),
            model=payload.get("model"),
            reuse_warm_prefix=bool(payload.get("reuse_warm_prefix")),
            session_id=payload.get("session_id"),
            conversation_id=payload.get("conversation_id"),
            persona_id=payload.get("persona_id"),
        )
        prev_count = previous_summary.compacted_message_count if previous_summary else 0
        prev_version = previous_summary.version if previous_summary else 0
        deadline = self._clock() + float(timeout_seconds)

        async def _attempt(attempt_contexts: list[dict[str, Any]]) -> tuple[RollingContextSummary, Any]:
            remaining = deadline - self._clock()
            if remaining <= 0.1:
                raise asyncio.TimeoutError()
            response = await self._invoke_provider_once(
                provider,
                contexts=attempt_contexts,
                chat_kwargs=chat_kwargs,
                timeout_seconds=remaining,
            )
            if _response_has_tool_calls(response):
                self.telemetry.record_tool_call_rejected()
                raise CompactionOutputContractError(
                    "forbidden_tool_call",
                    "compaction response contained forbidden tool calls",
                )
            summary = parse_companion_summary_json(
                _extract_response_text(response),
                prev_count=prev_count,
                evicted_count=evicted_count,
                prev_version=prev_version,
            )
            return summary, response

        try:
            return await _attempt(contexts)
        except CompactionOutputContractError as first_err:
            # Exactly ONE structured retry on output-contract violations (never on timeout/network errors).
            # Never replay the failed assistant output or any forbidden tool calls!
            self.telemetry.record_retry()
            logger.info(
                "[CompanionV2] 热前缀摘要首次输出未满足契约(code=%s)，追加纠偏指令重试一次",
                first_err.code,
            )
            retry_contexts = [
                *contexts,
                {"role": "user", "content": build_warm_compaction_retry_instruction()},
            ]
            return await _attempt(retry_contexts)

    async def _run_job(
        self,
        *,
        snapshot: WarmPrefixSnapshot,
        config: CompactionConfig,
        config_signature: tuple[Any, ...],
        previous_summary: RollingContextSummary | None,
        evicted_canonical: tuple[dict[str, Any], ...],
        retained_canonical: tuple[dict[str, Any], ...],
        new_compacted_through: int,
        new_compacted_prefix_hash: str,
        trigger_reason: str,
        critical_pressure: bool,
        expected_generation: int = 0,
    ) -> None:
        session_key = snapshot.session_key
        started_at = self._clock()
        target_provider, reuse_warm_prefix = _resolve_target_provider(snapshot, config)
        if target_provider is None or not callable(getattr(target_provider, "text_chat", None)):
            self._handle_failure(
                session_key=session_key,
                error_code="no_provider",
                is_timeout=False,
                config=config,
                config_signature=config_signature,
                previous_summary=previous_summary,
                evicted_canonical=evicted_canonical,
                new_compacted_through=new_compacted_through,
                new_compacted_prefix_hash=new_compacted_prefix_hash,
                is_group=snapshot.is_group,
                group_key=snapshot.group_key,
                critical_pressure=True,
                expected_generation=expected_generation,
            )
            return

        sem = self._semaphore_for_current_loop()
        async with sem:
            try:
                payload = await asyncio.to_thread(
                    _build_compaction_call_sync,
                    snapshot=snapshot,
                    previous_summary=previous_summary,
                    evicted_canonical=evicted_canonical,
                    retained_canonical=retained_canonical,
                    reuse_warm_prefix=reuse_warm_prefix,
                    max_summary_chars=config.max_summary_chars,
                )
                summary, response = await self._generate_and_validate_summary(
                    provider=target_provider,
                    payload=payload,
                    previous_summary=previous_summary,
                    evicted_count=len(evicted_canonical),
                    timeout_seconds=config.timeout_seconds,
                )
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                logger.warning(
                    "[CompanionV2] 后台热前缀压缩超时(%.1fs)，保留当前会话不受影响 session=%s",
                    config.timeout_seconds,
                    session_key,
                )
                self._handle_failure(
                    session_key=session_key,
                    error_code="timeout",
                    is_timeout=True,
                    config=config,
                    config_signature=config_signature,
                    previous_summary=previous_summary,
                    evicted_canonical=evicted_canonical,
                    new_compacted_through=new_compacted_through,
                    new_compacted_prefix_hash=new_compacted_prefix_hash,
                    is_group=snapshot.is_group,
                    group_key=snapshot.group_key,
                    critical_pressure=critical_pressure,
                    expected_generation=expected_generation,
                )
                return
            except (CompactionOutputContractError, _CompactionProviderError) as err:
                logger.warning(
                    "[CompanionV2] 后台热前缀压缩未成功(code=%s)，保留当前会话不受影响 session=%s",
                    err.code,
                    session_key,
                )
                self._handle_failure(
                    session_key=session_key,
                    error_code=err.code,
                    is_timeout=False,
                    config=config,
                    config_signature=config_signature,
                    previous_summary=previous_summary,
                    evicted_canonical=evicted_canonical,
                    new_compacted_through=new_compacted_through,
                    new_compacted_prefix_hash=new_compacted_prefix_hash,
                    is_group=snapshot.is_group,
                    group_key=snapshot.group_key,
                    critical_pressure=critical_pressure,
                    expected_generation=expected_generation,
                )
                return
            except Exception as err:
                logger.warning(
                    "[CompanionV2] 后台热前缀压缩异常(error_type=%s)，保留当前会话不受影响 session=%s",
                    type(err).__name__,
                    session_key,
                )
                self._handle_failure(
                    session_key=session_key,
                    error_code=type(err).__name__,
                    is_timeout=False,
                    config=config,
                    config_signature=config_signature,
                    previous_summary=previous_summary,
                    evicted_canonical=evicted_canonical,
                    new_compacted_through=new_compacted_through,
                    new_compacted_prefix_hash=new_compacted_prefix_hash,
                    is_group=snapshot.is_group,
                    group_key=snapshot.group_key,
                    critical_pressure=critical_pressure,
                    expected_generation=expected_generation,
                )
                return

        now = self._clock()
        latency_ms = (now - started_at) * 1000.0
        prompt_toks, cached_toks, output_toks = _extract_response_usage(response)
        resolved_model = str(
            getattr(response, "provider_model", None)
            or payload.get("model")
            or (target_provider.get_model() if callable(getattr(target_provider, "get_model", None)) else "")
            or ""
        )
        mode_tag = "warm_llm" if reuse_warm_prefix else "warm_llm_override"

        commit = PendingCompactionCommit(
            session_key=session_key,
            summary=summary,
            compacted_through=new_compacted_through,
            compacted_prefix_hash=new_compacted_prefix_hash,
            config_signature=config_signature,
            is_group=snapshot.is_group,
            group_key=snapshot.group_key,
            evicted_canonical=evicted_canonical,
            source_mode=mode_tag,
            created_at=now,
        )
        with self._lock:
            self._failure_state.pop(session_key, None)
        stored = self._store_pending_commit(commit, expected_generation=expected_generation)
        if not stored:
            return
        self.telemetry.record_completed(
            mode=mode_tag,
            model=resolved_model,
            latency_ms=latency_ms,
            prompt_tokens=prompt_toks,
            cached_input_tokens=cached_toks,
            output_tokens=output_toks,
            now=now,
        )
        hit_pct = f"{(cached_toks / prompt_toks) * 100:.1f}%" if prompt_toks > 0 else "n/a"
        logger.info(
            "[CompanionV2] 后台热前缀陪伴摘要已就绪(下轮生效) session=%s mode=%s trigger=%s "
            "evicted=%s through=%s latency_ms=%.1f prompt_tokens=%s cached=%s hit=%s",
            session_key,
            mode_tag,
            trigger_reason,
            len(evicted_canonical),
            new_compacted_through,
            latency_ms,
            prompt_toks,
            cached_toks,
            hit_pct,
        )

    def _handle_failure(
        self,
        *,
        session_key: str,
        error_code: str,
        is_timeout: bool,
        config: CompactionConfig,
        config_signature: tuple[Any, ...],
        previous_summary: RollingContextSummary | None,
        evicted_canonical: tuple[dict[str, Any], ...],
        new_compacted_through: int,
        new_compacted_prefix_hash: str,
        is_group: bool,
        group_key: str,
        critical_pressure: bool,
        expected_generation: int = 0,
    ) -> None:
        now = self._clock()
        self.telemetry.record_failure(error_code=error_code, is_timeout=is_timeout)
        with self._lock:
            if self._closed or self._session_generations.get(session_key, 0) != expected_generation:
                return
            prev_failures, _ = self._failure_state.get(session_key, (0, 0.0))
            failures = prev_failures + 1
            cooldown = min(
                _MAX_FAILURE_COOLDOWN_SECONDS,
                _BASE_FAILURE_COOLDOWN_SECONDS * (2 ** min(4, failures - 1)),
            )
            self._failure_state[session_key] = (failures, now + cooldown)

        # On first transient error below critical pressure, keep current conversation intact.
        # Under critical pressure (>=90% context window) or repeated failures, stage a safe
        # deterministic extractive fallback so context never overflows!
        if critical_pressure or failures >= _CONSECUTIVE_FAILURES_FOR_FALLBACK:
            fallback_summary = _deterministic_rolling_summary(
                previous_summary,
                evicted_canonical,
                max_summary_chars=config.max_summary_chars,
            )
            commit = PendingCompactionCommit(
                session_key=session_key,
                summary=fallback_summary,
                compacted_through=new_compacted_through,
                compacted_prefix_hash=new_compacted_prefix_hash,
                config_signature=config_signature,
                is_group=is_group,
                group_key=group_key,
                evicted_canonical=evicted_canonical,
                source_mode="extractive_fallback",
                created_at=now,
            )
            if self._store_pending_commit(commit, expected_generation=expected_generation):
                self.telemetry.record_fallback(error_code=error_code)

    async def wait_for_session(self, session_key: str, *, timeout: float = 5.0) -> bool:
        """Await any in-flight background compaction task for ``session_key`` (for tests/shutdown)."""
        with self._lock:
            task = self._in_flight.get(session_key)
        if task is None:
            return False
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
        return True

    async def shutdown(self) -> None:
        """Cancel and drain all in-flight background compaction tasks cleanly."""
        with self._lock:
            self._closed = True
            tasks = list(self._in_flight.values())
            self._in_flight.clear()
            self._snapshots.clear()
            self._pending_commits.clear()
            self._failure_state.clear()
            self._session_generations.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


__all__ = [
    "CRITICAL_CONTEXT_PRESSURE_RATIO",
    "DEFAULT_FALLBACK_MAX_CONTEXT_TOKENS",
    "DEFAULT_SNAPSHOT_TTL_SECONDS",
    "MAX_CONCURRENT_COMPACTION_JOBS",
    "PendingCompactionCommit",
    "WarmCompactionCoordinator",
    "WarmCompactionTelemetry",
    "WarmPrefixSnapshot",
    "estimate_messages_tokens",
    "evaluate_warm_compaction_trigger",
    "resolve_model_max_context_tokens",
]
