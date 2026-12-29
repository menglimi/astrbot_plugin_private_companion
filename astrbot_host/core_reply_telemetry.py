"""Passive, asynchronous measurements of AstrBot's own reply runner."""

from collections import OrderedDict
from collections.abc import Mapping
from datetime import datetime, timezone
from dataclasses import dataclass, replace
from functools import wraps
import hashlib
from math import isfinite
import copy
import asyncio
import json
import logging
import re
import threading
import time

from companion_v2.execution.models import TaskContext, digest, stamp
from companion_v2.model_gateway.cache_diagnostics import estimated_text_tokens, signature_for_payload
from companion_v2.model_gateway.core_observations import record_observation
from companion_v2.model_gateway.models import CacheSignature
from .core_reply import CORE_REPLY_CONTEXT_EXTRA


CORE_REPLY_TELEMETRY_EXTRA = "_companion_v2_core_reply_telemetry"
logger = logging.getLogger(__name__)


def _passive(function):
    @wraps(function)
    def observed(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception as error:
            logger.warning("[CompanionV2] 核心回复统计暂不可用 error_type=%s", type(error).__name__)
            return None
    return observed


def _value(value, name, default=None):
    return value.get(name, default) if isinstance(value, Mapping) else getattr(value, name, default)


def _number(value):
    return value if type(value) is int and value >= 0 else None


def _seconds_ms(value):
    return round(value * 1000) if type(value) in (int, float) and isfinite(value) and value >= 0 else None


def _usage(response):
    """SDK default cache zero is not proof of an explicit provider cache report."""
    usage = _value(response, "usage")
    raw = _value(response, "raw_completion")
    raw_usage = _value(raw, "usage") or _value(raw, "usage_metadata")
    other = _number(_value(usage, "input_other"))
    sdk_cached = _number(_value(usage, "input_cached"))
    output = _number(_value(usage, "output"))
    inputs = other + sdk_cached if other is not None and sdk_cached is not None else None
    cached = creation = None
    for detail in ("prompt_tokens_details", "input_tokens_details"):
        candidate = _number(_value(_value(raw_usage, detail), "cached_tokens"))
        if candidate is not None:
            cached = candidate
            break
    if cached is None:
        cached = _number(_value(raw_usage, "cache_read_input_tokens"))
    if cached is None:
        cached = _number(_value(raw_usage, "prompt_cache_hit_tokens"))
    if cached is None:
        cached = _number(_value(raw_usage, "cached_content_token_count"))
    creation = _number(_value(raw_usage, "cache_creation_input_tokens"))
    if creation is None:
        creation = _number(_value(raw_usage, "cache_creation_tokens"))
    if creation is None:
        breakdown = _value(raw_usage, "cache_creation")
        parts = [_number(_value(breakdown, key)) for key in
                 ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")]
        if any(part is not None for part in parts):
            creation = sum(part or 0 for part in parts)
    raw_input = _number(_value(raw_usage, "prompt_tokens"))
    if raw_input is None:
        raw_input = _number(_value(raw_usage, "prompt_token_count"))
    if raw_input is None:
        raw_input = _number(_value(raw_usage, "input_tokens"))
        if raw_input is not None and (_value(raw_usage, "cache_read_input_tokens") is not None or creation is not None):
            raw_input += (cached or 0) + (creation or 0)
    raw_output = _number(_value(raw_usage, "completion_tokens"))
    if raw_output is None:
        raw_output = _number(_value(raw_usage, "output_tokens"))
    if raw_output is None:
        raw_output = _number(_value(raw_usage, "candidates_token_count"))
        reasoning = _number(_value(raw_usage, "thoughts_token_count"))
        if raw_output is not None:
            raw_output += reasoning or 0
    if raw_input is not None:
        inputs = raw_input
    if raw_output is not None:
        output = raw_output
    explicit = raw_input is not None or raw_output is not None
    reported = explicit or (inputs is not None and output is not None and inputs + output > 0)
    if not reported:
        inputs = output = None
    cache_basis = "provider_report" if cached is not None or creation is not None else "unavailable"
    if cached is None and sdk_cached is not None and sdk_cached > 0:
        cached, cache_basis = sdk_cached, "sdk_positive_report"
    if inputs is not None and (cached is not None and cached > inputs
            or creation is not None and (cached or 0) + creation > inputs):
        cached = creation = None
        cache_basis = "unavailable"
    return {"input_tokens": inputs, "output_tokens": output,
            "tokens": inputs + output if inputs is not None and output is not None else None,
            "cached_input_tokens": cached, "cache_creation_tokens": creation,
            "availability": "reported" if reported else "unavailable",
            "cache_availability": cache_basis, "cost_availability": "unavailable"}


def _tools(toolset):
    return [{"type": "function", "function": {
        "name": _value(tool, "name", ""), "description": _value(tool, "description", ""),
        "parameters": _value(tool, "parameters", {})}}
        for tool in (_value(toolset, "tools", []) or []) if _value(tool, "active", True)]


_INCREMENTAL_HISTORY_THRESHOLD = 32
_INCREMENTAL_CACHE_MAX_SESSIONS = 128
_MULTISETS_MOD = (1 << 128) - 1
_EMPTY_AVAILABILITY_HASH = digest({"deferred": [], "unavailable": []})


@dataclass(frozen=True)
class _MessageMetric:
    msg_digest: str
    chars: int
    byte_count: int
    est_tokens: int
    image_count: int
    audio_count: int
    video_count: int


@dataclass
class _RollingHistoryEntry:
    length: int
    rolling_seq_hash: str
    multiset_acc: int
    chars: int
    byte_count: int
    est_tokens: int
    image_count: int
    audio_count: int
    video_count: int
    anchors: tuple[tuple[int, str], ...]
    last_obj_id: int
    head_hash: str = ""


_ROLLING_PREFIX_CACHE: OrderedDict[str, _RollingHistoryEntry] = OrderedDict()
_ROLLING_CACHE_LOCK = threading.Lock()


def _raw_message_text_and_media(message) -> tuple[str, int, int, int]:
    content = _value(message, "content")
    image_count = audio_count = video_count = 0
    if type(content) is str:
        text = content
    elif isinstance(content, (list, tuple)):
        parts = []
        for part in content:
            part_type = _value(part, "type", "")
            if part_type == "text":
                t = _value(part, "text", "")
                if isinstance(t, str) and t:
                    parts.append(t)
            elif part_type == "think":
                t = _value(part, "think", "")
                if isinstance(t, str) and t:
                    parts.append(t)
            elif part_type in ("image", "image_url", "input_image"):
                image_count += 1
            elif part_type in ("audio", "input_audio", "input_audio_buffer"):
                audio_count += 1
            elif part_type in ("video", "video_data", "input_video"):
                video_count += 1
        text = "".join(parts)
    else:
        text = ""
    tool_calls = _value(message, "tool_calls")
    if tool_calls:
        try:
            text += json.dumps(tool_calls, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            pass
    return text, image_count, audio_count, video_count


def _measure_single_message(message) -> _MessageMetric:
    role = str(_value(message, "role", "") or "")
    text, imgs, auds, vids = _raw_message_text_and_media(message)
    tool_call_id = str(_value(message, "tool_call_id", "") or "")
    hasher = hashlib.sha256()
    hasher.update(role.encode("utf-8"))
    hasher.update(b"\x00")
    hasher.update(tool_call_id.encode("utf-8"))
    hasher.update(b"\x00")
    raw_bytes = text.encode("utf-8", errors="replace")
    hasher.update(raw_bytes)
    if imgs or auds or vids:
        hasher.update(f"\x00{imgs}:{auds}:{vids}".encode("ascii"))
    msg_digest = hasher.hexdigest()
    chars = len(text)
    byte_count = len(raw_bytes)
    est_tokens = estimated_text_tokens(text) if text else 0
    return _MessageMetric(
        msg_digest=msg_digest,
        chars=chars,
        byte_count=byte_count,
        est_tokens=est_tokens,
        image_count=imgs,
        audio_count=auds,
        video_count=vids,
    )


def _advance_rolling(seq_hash: str, multiset_acc: int, metric: _MessageMetric) -> tuple[str, int]:
    next_seq = hashlib.sha256(f"{seq_hash}|{metric.msg_digest}".encode("ascii")).hexdigest()
    next_multi = (multiset_acc + int(metric.msg_digest[:32], 16)) & _MULTISETS_MOD
    return next_seq, next_multi


def _anchor_indices(length: int) -> tuple[int, ...]:
    if length <= 0:
        return ()
    if length == 1:
        return (0,)
    if length == 2:
        return (0, 1)
    return (0, length // 2, length - 1)


def _compute_history_head_hash(history: list) -> str:
    """Compute a stable 16-hex SHA-256 fingerprint of the opening Zone B history head (first 2 turns).

    Remains 100% invariant across normal append-only chat turns (len 2 -> 4 -> ... -> 737),
    and immediately changes if sliding-window head truncation, compaction replacement, or
    old-message rewriting modifies the start of history.
    """
    if not history:
        return ""
    head_digests = [_measure_single_message(msg).msg_digest for msg in history[:2]]
    return hashlib.sha256("|".join(head_digests).encode("ascii")).hexdigest()[:16]


def _history_prefix_metrics_incremental(history: list, *, cache_key: str) -> _RollingHistoryEntry:
    """Compute rolling prefix hash & token metrics in O(1) steady-state when history grows by append."""
    total = len(history)
    if total == 0:
        return _RollingHistoryEntry(
            length=0, rolling_seq_hash=digest([]), multiset_acc=0,
            chars=0, byte_count=0, est_tokens=0, image_count=0, audio_count=0, video_count=0,
            anchors=(), last_obj_id=0, head_hash="",
        )

    cached: _RollingHistoryEntry | None = None
    with _ROLLING_CACHE_LOCK:
        candidate = _ROLLING_PREFIX_CACHE.get(cache_key)
        if candidate is not None:
            _ROLLING_PREFIX_CACHE.move_to_end(cache_key)
            cached = candidate

    start_index = 0
    seq_hash = "rolling-v1"
    multiset_acc = 0
    chars = byte_count = est_tokens = imgs = auds = vids = 0

    if cached is not None and total >= cached.length and cached.length > 0:
        # O(1) prefix verification: fast object identity + 3-point anchor digest check.
        tail_idx = cached.length - 1
        fast_tail_ok = id(history[tail_idx]) == cached.last_obj_id
        anchors_ok = True
        if fast_tail_ok and cached.length > 1:
            # Verify first anchor too in case head was truncated/replaced.
            first_idx, first_digest = cached.anchors[0]
            anchors_ok = _measure_single_message(history[first_idx]).msg_digest == first_digest
        else:
            for idx, expected_digest in cached.anchors:
                if _measure_single_message(history[idx]).msg_digest != expected_digest:
                    anchors_ok = False
                    break
        if anchors_ok:
            start_index = cached.length
            seq_hash = cached.rolling_seq_hash
            multiset_acc = cached.multiset_acc
            chars = cached.chars
            byte_count = cached.byte_count
            est_tokens = cached.est_tokens
            imgs = cached.image_count
            auds = cached.audio_count
            vids = cached.video_count

    if start_index < total:
        for idx in range(start_index, total):
            metric = _measure_single_message(history[idx])
            seq_hash, multiset_acc = _advance_rolling(seq_hash, multiset_acc, metric)
            chars += metric.chars
            byte_count += metric.byte_count
            est_tokens += metric.est_tokens
            imgs += metric.image_count
            auds += metric.audio_count
            vids += metric.video_count

    anchors = tuple((idx, _measure_single_message(history[idx]).msg_digest) for idx in _anchor_indices(total))
    head_hash = (
        cached.head_hash
        if (cached is not None and start_index >= 2 and cached.head_hash)
        else _compute_history_head_hash(history)
    )
    entry = _RollingHistoryEntry(
        length=total,
        rolling_seq_hash=seq_hash,
        multiset_acc=multiset_acc,
        chars=chars,
        byte_count=byte_count,
        est_tokens=est_tokens,
        image_count=imgs,
        audio_count=auds,
        video_count=vids,
        anchors=anchors,
        last_obj_id=id(history[-1]),
        head_hash=head_hash,
    )
    with _ROLLING_CACHE_LOCK:
        _ROLLING_PREFIX_CACHE[cache_key] = entry
        _ROLLING_PREFIX_CACHE.move_to_end(cache_key)
        while len(_ROLLING_PREFIX_CACHE) > _INCREMENTAL_CACHE_MAX_SESSIONS:
            _ROLLING_PREFIX_CACHE.popitem(last=False)
    return entry


def _history_head_hash_for_messages(messages) -> str:
    """Compute immutable Zone B opening history-head hash from a message list without mutating CacheSignature."""
    ordinary = [
        message for message in (messages or ())
        if _value(message, "role") != "system"
    ]
    last_user_idx = next(
        (idx for idx in range(len(ordinary) - 1, -1, -1) if _value(ordinary[idx], "role") == "user"),
        None,
    )
    history = (
        [msg for idx, msg in enumerate(ordinary) if idx != last_user_idx]
        if last_user_idx is not None
        else ordinary
    )
    return _compute_history_head_hash(history)


def _request_history_head_hash(req) -> str:
    raw_contexts = _value(req, "contexts", []) or []
    history = [msg for msg in raw_contexts if _value(msg, "role") != "system"]
    return _compute_history_head_hash(history)


def _runner_history_head_hash(runner) -> str:
    raw_messages = getattr(getattr(runner, "run_context", None), "messages", None)
    if not raw_messages:
        return ""
    return _history_head_hash_for_messages(raw_messages)


def incremental_history_signature(model, system_texts: list[str], history: list, current_user_msg, toolset, *, cache_key: str) -> dict:
    """Build a full CacheSignature record using O(1) incremental rolling hashing on *history*."""
    tools = _tools(toolset)
    systems = [digest(text) for text in system_texts]
    system_chars = sum(len(text) for text in system_texts)
    system_bytes = sum(len(text.encode("utf-8", errors="replace")) for text in system_texts)
    system_est_tokens = sum(estimated_text_tokens(text) for text in system_texts)

    tool_parts = [digest(tool) for tool in tools]
    tool_json = json.dumps(tools, ensure_ascii=False) if tools else ""
    tool_bytes = len(tool_json.encode("utf-8", errors="replace")) if tools else 0
    tool_est_tokens = estimated_text_tokens(tool_json) if tools else 0

    prefix = _history_prefix_metrics_incremental(history, cache_key=cache_key)
    cur_metric = _measure_single_message(current_user_msg) if current_user_msg is not None else _MessageMetric("", 0, 0, 0, 0, 0, 0)

    context_seq_hash = prefix.rolling_seq_hash
    context_multi_hash = hashlib.sha256(f"{prefix.length}:{prefix.multiset_acc:032x}".encode("ascii")).hexdigest()
    total_message_chars = prefix.chars + cur_metric.chars
    total_message_bytes = prefix.byte_count + cur_metric.byte_count
    cur_est_tokens = cur_metric.est_tokens
    request_est_tokens = system_est_tokens + cur_est_tokens + prefix.est_tokens + tool_est_tokens
    total_messages = len(system_texts) + prefix.length + (1 if current_user_msg is not None else 0)

    sig = CacheSignature(
        model_hash=digest(model if type(model) is str else ""),
        system_hash=digest(systems), system_parts=tuple(systems[:32]),
        tools_hash=digest(tool_parts), tool_parts=tuple(tool_parts[:64]),
        context_sequence_hash=context_seq_hash,
        context_multiset_hash=context_multi_hash,
        context_hashes=(),
        context_material_count=prefix.length,
        context_chars=prefix.chars,
        context_bytes=prefix.byte_count,
        context_observed=True,
        estimates_observed=True,
        context_est_tokens=prefix.est_tokens,
        system_est_tokens=system_est_tokens,
        tool_est_tokens=tool_est_tokens,
        message_estimates_observed=True,
        message_est_tokens=cur_est_tokens,
        message_chars=total_message_chars,
        message_bytes=total_message_bytes,
        request_estimate_observed=True,
        request_est_tokens=request_est_tokens,
        context_availability_observed=False,
        context_availability_hash=_EMPTY_AVAILABILITY_HASH,
        deferred_material_count=0,
        unavailable_material_count=0,
        request_stats_observed=True,
        message_count=total_messages,
        system_message_count=len(system_texts),
        system_chars=system_chars,
        system_bytes=system_bytes,
        tool_count=len(tools),
        tool_bytes=tool_bytes,
        image_count=prefix.image_count + cur_metric.image_count,
        audio_count=prefix.audio_count + cur_metric.audio_count,
        video_count=prefix.video_count + cur_metric.video_count,
    )
    return sig.to_record()


def _signature(model, messages, toolset, *, cache_key: str = ""):
    if cache_key and isinstance(messages, (list, tuple)) and len(messages) > _INCREMENTAL_HISTORY_THRESHOLD:
        system_texts = []
        ordinary = []
        for msg in messages:
            role = _value(msg, "role")
            if role == "system":
                content = _value(msg, "content", "")
                if isinstance(content, str):
                    system_texts.append(content)
                else:
                    text, _, _, _ = _raw_message_text_and_media(msg)
                    system_texts.append(text)
            else:
                ordinary.append(msg)
        current_user_idx = next((idx for idx in range(len(ordinary) - 1, -1, -1) if _value(ordinary[idx], "role") == "user"), None)
        if current_user_idx is not None:
            history = ordinary[:current_user_idx] + ordinary[current_user_idx + 1:]
            current_user_msg = ordinary[current_user_idx]
        else:
            history = ordinary
            current_user_msg = None
        return incremental_history_signature(
            model, system_texts, history, current_user_msg, toolset, cache_key=cache_key,
        )

    signature = signature_for_payload(model, messages, _tools(toolset))
    if not signature.context_observed:
        ordinary = [message for message in messages if isinstance(message, Mapping) and message.get("role") != "system"]
        current_user = next((index for index in range(len(ordinary) - 1, -1, -1) if ordinary[index].get("role") == "user"), None)
        history = [message for index, message in enumerate(ordinary) if index != current_user]
        texts = []
        for message in history:
            content = message.get("content")
            if type(content) is str:
                text = content
            else:
                text = "".join(_value(part, "text", "") or _value(part, "think", "") or "" for part in (content or []))
            if message.get("tool_calls"):
                text += json.dumps(message["tool_calls"], ensure_ascii=False)
            texts.append(text)
        hashes = [digest(message) for message in history]
        chars, byte_count = sum(len(text) for text in texts), sum(len(text.encode("utf-8", errors="replace")) for text in texts)
        estimate = sum(max(1, int(sum("一" <= character <= "鿿" for character in text) * 0.35 + len(text) * 0.25)) for text in texts if text)
        signature = replace(signature, context_observed=True, context_hashes=(),
            context_sequence_hash=digest(hashes), context_multiset_hash=digest(sorted(hashes)),
            context_material_count=len(hashes), context_chars=chars, context_bytes=byte_count,
            context_est_tokens=estimate, message_est_tokens=max(0, signature.message_est_tokens - estimate))
    elif signature.context_hashes:
        # Persist compact sequence/multiset digests and counts only; omit the
        # per-material SHA-256 array (up to 256 hashes / ~17 KB per signature).
        signature = replace(signature, context_hashes=())
    return signature.to_record()


def _request_cache_key(req) -> str:
    conv = _value(req, "conversation")
    cid = _value(conv, "cid", "") if conv is not None else ""
    sid = _value(req, "session_id", "")
    if cid or sid:
        return f"req:{cid or sid}"
    return f"req-id:{id(_value(req, 'contexts', req))}"


def _request_signature(req):
    raw_contexts = _value(req, "contexts", []) or []
    system = _value(req, "system_prompt", "")
    content = [{"type": "text", "text": _value(req, "prompt", "") or ""}]
    content += [{"type": "image_url"} for _ in (_value(req, "image_urls", []) or [])]
    content += [{"type": "input_audio"} for _ in (_value(req, "audio_urls", []) or [])]
    for part in (_value(req, "extra_user_content_parts", []) or []):
        part_type = _value(part, "type", "")
        content.append({"type": part_type, "text": _value(part, "text", "")} if part_type == "text" else {"type": part_type})
    current_user_msg = {"role": "user", "content": content}
    if isinstance(raw_contexts, list) and len(raw_contexts) > _INCREMENTAL_HISTORY_THRESHOLD:
        system_texts = [system] if system else []
        history = [msg for msg in raw_contexts if _value(msg, "role") != "system"]
        for msg in raw_contexts:
            if _value(msg, "role") == "system":
                text, _, _, _ = _raw_message_text_and_media(msg)
                system_texts.append(text)
        return incremental_history_signature(
            _value(req, "model"),
            system_texts,
            history,
            current_user_msg,
            _value(req, "func_tool"),
            cache_key=_request_cache_key(req),
        )
    messages = list(raw_contexts)
    if system:
        messages.insert(0, {"role": "system", "content": system})
    messages.append(current_user_msg)
    return _signature(_value(req, "model"), messages, _value(req, "func_tool"))


_UNSET_TOOLSET = object()


def _wire_toolset_for_runner(runner, *, provider=None):
    """Return the actual wire toolset sent to the provider (e.g., 6 pinned/meta tools)
    rather than the full candidate catalog on ``runner.req.func_tool``.
    """
    resolver = getattr(runner, "_func_tool_for_provider", None)
    if callable(resolver):
        resolved = _UNSET_TOOLSET
        try:
            resolved = resolver(provider=provider)
        except TypeError:
            try:
                resolved = resolver()
            except Exception:
                resolved = _UNSET_TOOLSET
        except Exception:
            resolved = _UNSET_TOOLSET
        if resolved is not _UNSET_TOOLSET:
            return resolved
    deferred_session = getattr(runner, "_deferred_tool_session", None)
    if deferred_session is not None:
        wire_ts = getattr(deferred_session, "wire_tool_set", None)
        if wire_ts is not None:
            return wire_ts
    if getattr(runner, "tool_schema_mode", None) == "skills_like":
        light_ts = getattr(runner, "_light_tool_set", None)
        if light_ts is not None:
            return light_ts
    return _value(getattr(runner, "req", None), "func_tool")


def _runner_signature(runner, include_model, provider=None):
    # Read the post-compaction runner messages without full-history model_dump()
    # on long conversations; steady-state prefix hashing is O(1).
    raw_messages = runner.run_context.messages
    active_provider = provider or _current_provider(runner)
    model = _value(runner.req, "model") if include_model else None
    if not model:
        getter = getattr(active_provider, "get_model", None)
        model = getter() if callable(getter) else None
    wire_toolset = _wire_toolset_for_runner(runner, provider=active_provider)
    if isinstance(raw_messages, (list, tuple)) and len(raw_messages) > _INCREMENTAL_HISTORY_THRESHOLD:
        return _signature(
            model,
            raw_messages,
            wire_toolset,
            cache_key="runner:" + _request_cache_key(runner.req),
        )
    messages = []
    for message in raw_messages:
        dump = getattr(message, "model_dump", None)
        messages.append(dump() if callable(dump) else message)
    return _signature(model, messages, wire_toolset)


def _current_provider(runner):
    return _value(runner, "active_provider") or _value(runner, "provider")


def _provider(runner, candidate=None):
    identifier = _value(_value(candidate or _current_provider(runner), "provider_config"), "id")
    return identifier if type(identifier) is str else ""


def _reconcile_signature_sent_tools(signature: dict, sent_tools: int) -> dict:
    """Reconcile a candidate-catalog signature down to observed ``sent_tools`` when needed."""
    sig_tool_count = _number(signature.get("tool_count"))
    if sig_tool_count is None or sig_tool_count <= sent_tools:
        return signature
    old_tool_est = _number(signature.get("tool_est_tokens")) or 0
    old_tool_bytes = _number(signature.get("tool_bytes")) or 0
    old_req_est = _number(signature.get("request_est_tokens"))
    if sent_tools == 0:
        new_tool_est = 0
        new_tool_bytes = 0
        updated = {
            **signature,
            "tools_hash": digest([]),
            "tool_parts": [],
            "tool_count": 0,
            "tool_bytes": 0,
            "tool_est_tokens": 0,
        }
    else:
        ratio = sent_tools / sig_tool_count
        new_tool_est = max(1, round(old_tool_est * ratio)) if old_tool_est > 0 else 0
        new_tool_bytes = max(1, round(old_tool_bytes * ratio)) if old_tool_bytes > 0 else 0
        updated = {
            **signature,
            "tool_count": sent_tools,
            "tool_bytes": new_tool_bytes,
            "tool_est_tokens": new_tool_est,
        }
    if old_req_est is not None:
        updated["request_est_tokens"] = max(0, old_req_est - old_tool_est + new_tool_est)
    return updated


def _attribute_request(request, response):
    """Reconcile request signature tool count against observed ``sent_tools`` on the response."""
    sent_tools = _number(_value(response, "sent_tools"))
    if sent_tools is not None and isinstance(request.get("signature"), dict):
        request["signature"] = _reconcile_signature_sent_tools(request["signature"], sent_tools)
    return request
def _state(event):
    state = event.get_extra(CORE_REPLY_TELEMETRY_EXTRA)
    return state if isinstance(state, dict) else None


def _at(state):
    return stamp(state["now"]())


def _emit_token_cache_observation(state, request_entry, *, response=None, runner=None):
    """Passively forward each completed core reply request once to TokenCacheTelemetryStore."""
    try:
        emitted = state.setdefault("_token_cache_emitted", set())
        pos = request_entry.get("position")
        if pos in emitted:
            return
        emitted.add(pos)
        from .token_cache_api import observe_core_reply_request
        observe_core_reply_request(state, request_entry, response=response, runner=runner)
    except Exception:
        pass


def _snapshot(state):
    submit = state.get("submit")
    if not callable(submit):
        return
    slot = None
    lock = state.get("_flush_lock")
    if lock is None:
        lock = threading.Lock()
        state["_flush_lock"] = lock
    try:
        record = state["record"]
        record["revision"] += 1
        record["observed_at"] = _at(state)
        frozen = copy.deepcopy(record)
        with lock:
            pending = state.get("_pending_flush")
            if pending is not None and not pending["started"]:
                pending["record"] = frozen
                return
            slot = {"record": frozen, "started": False}
            state["_pending_flush"] = slot

        def _persist():
            with lock:
                slot["started"] = True
                payload = slot["record"]
                if state.get("_pending_flush") is slot:
                    state["_pending_flush"] = None
            record_observation(state["runtime"], state["context"], payload)

        submit(_persist)
    except Exception as error:
        if slot is not None:
            with lock:
                if state.get("_pending_flush") is slot:
                    state["_pending_flush"] = None
        logger.warning("[CompanionV2] 核心回复统计暂不可用 error_type=%s", type(error).__name__)


@_passive
def observe_core_waiting_llm_request(event, *, now=None):
    """Mark AstrBot's wait-for-LLM hook without storing request content."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict) or not isinstance(core.get("prepared"), Mapping):
        return None
    existing = core.get("_waiting_llm_at")
    if isinstance(existing, str) and existing:
        return existing
    clock = now or (lambda: datetime.now(timezone.utc))
    observed = stamp(clock())
    core["_waiting_llm_at"] = observed
    return observed


def prepare_core_reply_telemetry(event, req, *, application, submit=None, now=None):
    """Called after V2 prompt/tool injection. Persistence never runs inline."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = core.get("prepared") if isinstance(core, dict) else None
    context = prepared.get("context") if isinstance(prepared, Mapping) else None
    if not isinstance(context, TaskContext):
        return None
    existing = _state(event)
    if existing is not None:
        return existing
    clock = now or (lambda: datetime.now(timezone.utc))
    moment = clock()
    native = prepared.get("native_input")
    received = getattr(native, "at", None) or moment
    record = {"version": 1, "revision": 0, "turn_id": prepared.get("turn_id") or "core-reply:" + digest([context.key, prepared.get("event_id")]),
        "event_id": prepared.get("event_id", ""), "execution_path": "astrbot_core",
        "received_at": stamp(received), "waiting_llm_at": core.get("_waiting_llm_at"),
        "request_hook_at": stamp(moment), "observed_at": stamp(moment),
        "generation_state": "prepared", "generation_finished_at": None, "agent_started_at": None,
        "request_observation_available": False, "requests": [], "tools": [],
        "request_observation_complete": None, "tool_requery_observed": False,
        "ttft_ms": None, "runner_duration_ms": None, "usage_scope": "unavailable",
        "delivery": {"state": "not_started", "attempts": 0, "returned": 0, "unknown": 0, "failed": 0,
                     "first_started_at": None, "first_returned_at": None, "last_returned_at": None,
                     "platform_confirmed": False, "measurement_basis": "native_send_return"}}
    record["preparation_steps"] = copy.deepcopy(list(prepared.get("preparation_steps", ()))
        + list(core.get("_preparation_steps", ())))
    materials = list(prepared.get("context_materials", ()))
    system_prompt = _value(req, "system_prompt", "") or ""
    instruction = prepared.get("prompt_instruction", "")
    stable_instruction = prepared.get("stable_prompt_instruction", "")
    background_injected = bool(instruction and instruction in system_prompt) or (
        core.get("_perception_background_injected") is True)
    stable_injected = bool(stable_instruction and stable_instruction in system_prompt)
    injected_purposes = set()
    stable_purposes = {"expression_preferences", "task_prompt"}
    if stable_injected:
        injected_purposes.update(stable_purposes)
    if background_injected:
        injected_purposes.update(item["purpose"] for item in materials
            if item["purpose"] not in stable_purposes | {"perception"})
    if core.get("_perception_material_injected") is True:
        injected_purposes.add("perception")
    record["materials"] = [{**item, "state": "not_injected" if item["state"] == "ready"
        and item["purpose"] not in injected_purposes else item["state"]} for item in materials]
    record["offered_tools"] = [name for tool in (_value(_value(req, "func_tool"), "tools", ()) or ())
        if _value(tool, "active", True) and isinstance(name := _value(tool, "name"), str)
        and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.:-]{0,127}", name)][:256]
    try:
        record["request_hook_signature"] = _request_signature(req)
    except Exception:
        record["request_hook_signature"] = None
    try:
        hook_zb_head = _request_history_head_hash(req)
    except Exception:
        hook_zb_head = ""
    record["signature_scope"] = "provider_request_hook"
    conv_obj = _value(req, "conversation")
    conv_cid = _value(conv_obj, "cid", "") if conv_obj is not None else ""
    req_sid = _value(req, "session_id", "") or _value(req, "conversation_id", "")
    scope_obj = getattr(context, "scope", None)
    raw_scope_key = getattr(scope_obj, "key", None)
    scope_key = raw_scope_key() if callable(raw_scope_key) else raw_scope_key
    cache_session_key = (
        str(conv_cid).strip()
        or str(req_sid).strip()
        or (str(scope_key).strip() if scope_key else "")
        or str(getattr(context, "key", "") or "core-reply")
    )
    state = {"record": record, "context": context, "runtime": application.runtime,
             "submit": submit, "now": clock, "runner": None, "response_ids": set(),
             "_flush_lock": threading.Lock(), "_pending_flush": None,
             "_token_cache_emitted": set(),
             "_token_cache_request_meta": {},
             "_hook_zone_b_prefix_hash": hook_zb_head,
             "_cache_session_key": cache_session_key,
             "_has_conversation_id": bool(conv_cid or req_sid),
             "_prompt_cache_key_present": bool(
                 _value(req, "prompt_cache_key")
                 or (isinstance(_value(req, "extra_body"), Mapping) and _value(req, "extra_body").get("prompt_cache_key"))
             )}
    def preparation_observer(step):
        record["preparation_steps"].append(copy.deepcopy(step))
    core["_preparation_observer"] = preparation_observer
    event.set_extra(CORE_REPLY_TELEMETRY_EXTRA, state)
    return state


@_passive
def observe_core_reply_suppressed(event, prepared, *, application, submit=None, now=None):
    """Record an actual pre-model silence without inventing a request or send."""
    context = prepared.get("context")
    if not isinstance(context, TaskContext) or application is None:
        return None
    clock = now or (lambda: datetime.now(timezone.utc))
    moment = clock()
    received = getattr(prepared.get("native_input"), "at", None) or moment
    record = {"version": 1, "revision": 0, "turn_id": prepared["turn_id"],
        "event_id": prepared.get("event_id", ""), "execution_path": "astrbot_core",
        "received_at": stamp(received), "request_hook_at": None, "observed_at": stamp(moment),
        "generation_state": "suppressed", "generation_finished_at": stamp(moment),
        "request_observation_available": True, "request_observation_complete": True,
        "tool_requery_observed": False, "requests": [], "tools": [],
        "ttft_ms": None, "runner_duration_ms": None, "usage_scope": "not_requested",
        "request_hook_signature": None, "signature_scope": "not_requested",
        "delivery": {"state": "not_started", "attempts": 0, "returned": 0, "unknown": 0, "failed": 0,
            "first_started_at": None, "first_returned_at": None, "last_returned_at": None,
            "platform_confirmed": False, "measurement_basis": "native_send_return"}}
    record["preparation_steps"] = copy.deepcopy(list(prepared.get("preparation_steps", ())))
    record["materials"] = [{**item, "state": "not_injected" if item["state"] == "ready" else item["state"]}
                           for item in prepared.get("context_materials", ())]
    record["offered_tools"] = []
    state = {"record": record, "context": context, "runtime": application.runtime, "submit": submit, "now": clock}
    _snapshot(state)
    return record


def _active_runner(event, run_context):
    from .core_reply_tool_dispatch import active_core_runner
    return active_core_runner(event, run_context)


def _restore_runner(state):
    runner = state.get("runner")
    if runner is None:
        return
    for name, (had_local, old_local, original, wrapper) in state.get("runner_methods", {}).items():
        try:
            if getattr(runner, name, None) is wrapper:
                if had_local:
                    setattr(runner, name, old_local)
                else:
                    delattr(runner, name)
        except Exception:
            pass
    state["runner"] = None


@_passive
def observe_core_agent_begin(event, run_context):
    state = _state(event)
    if state is None or state.get("runner") is not None:
        return
    runner = _active_runner(event, run_context)
    if runner is None:
        return
    state["record"]["agent_started_at"] = state["record"].get("agent_started_at") or _at(state)
    state["record"]["generation_state"] = "running"
    if not callable(getattr(runner, "_iter_llm_responses", None)) or not callable(getattr(runner, "step", None)):
        return
    methods = {}
    state["runner"], state["runner_methods"] = runner, methods
    original_iter, original_step = runner._iter_llm_responses, runner.step
    original_resolve = getattr(runner, "_resolve_tool_exec", None)
    from .core_reply_tool_dispatch import observe_core_tool_dispatch_begin
    dispatch = observe_core_tool_dispatch_begin(event, run_context)

    async def observed_iter(*args, **kwargs):
        request = None
        started = time.monotonic()
        try:
            try:
                from .core_reply_media_prompt import core_media_request_diagnostics
                media = core_media_request_diagnostics(event, runner.run_context)
            except Exception:
                media = None
            request = {"position": len(state["record"]["requests"]) + 1, "state": "started",
                       "started_at": _at(state), "finished_at": None, "latency_ms": None,
                       "ttft_ms": None, "provider": _provider(runner, kwargs.get("provider")), "usage": _usage(None),
                       "signature": None, "signature_scope": "runner_pre_provider", "measurement_basis": "provider_response"}
            if media is not None:
                request["media"] = media
            try:
                request["signature"] = _runner_signature(runner, kwargs.get("include_model", True), kwargs.get("provider"))
            except Exception:
                request["signature_scope"] = "unavailable"
            try:
                zb_head = _runner_history_head_hash(runner)
                if zb_head:
                    state.setdefault("_token_cache_request_meta", {})[request["position"]] = {
                        "zone_b_prefix_hash": zb_head,
                    }
            except Exception:
                pass
            state["record"]["requests"].append(request)
            state["record"]["request_observation_available"] = True
            state["record"]["generation_state"] = "running"
        except Exception:
            request = None
        try:
            async for response in original_iter(*args, **kwargs):
                try:
                    if request is not None:
                        _attribute_request(request, response)
                        if getattr(response, "is_chunk", False):
                            if request["ttft_ms"] is None:
                                request["ttft_ms"] = _seconds_ms(time.monotonic() - started)
                        else:
                            request.update(state="failed" if getattr(response, "role", None) == "err" else "returned",
                                           finished_at=_at(state), latency_ms=_seconds_ms(time.monotonic() - started), usage=_usage(response))
                            state["response_ids"].add(id(response))
                            _emit_token_cache_observation(state, request, response=response, runner=runner)
                except Exception:
                    pass
                yield response
        except BaseException as error:
            closing_finished_response = isinstance(error, GeneratorExit) and request is not None and request["state"] in ("returned", "failed")
            try:
                if request is not None and not closing_finished_response:
                    request.update(state="unknown", failure_code=type(error).__name__, finished_at=_at(state),
                                   latency_ms=_seconds_ms(time.monotonic() - started))
            except Exception:
                pass
            if isinstance(error, (asyncio.CancelledError, GeneratorExit)) and not closing_finished_response:
                try:
                    _observe_done(state, runner, None, failed=True)
                except Exception:
                    pass
                finally:
                    _restore_runner(state)
            raise
        finally:
            try:
                if request is not None and request["state"] == "started":
                    request.update(state="unknown", finished_at=_at(state), latency_ms=_seconds_ms(time.monotonic() - started))
            except Exception:
                pass

    async def observed_resolve(*args, **kwargs):
        before = args[0] if args else kwargs.get("llm_resp")
        started = time.monotonic()
        try:
            at = _at(state)
        except Exception:
            at = state["record"]["request_hook_at"]
        state["record"]["tool_requery_observed"] = True
        try:
            result = await original_resolve(*args, **kwargs)
            try:
                response = result[0]
                if response is not before:
                    state["record"]["requests"].append({"position": len(state["record"]["requests"]) + 1,
                        "state": "failed" if getattr(response, "role", None) == "err" else "returned",
                        "started_at": at, "finished_at": _at(state), "latency_ms": _seconds_ms(time.monotonic() - started),
                        "provider": _provider(runner), "usage": _usage(response), "signature": None,
                        "signature_scope": "unavailable", "measurement_basis": "last_tool_requery_only"})
                    _attribute_request(state["record"]["requests"][-1], response)
            except Exception:
                pass
            return result
        except asyncio.CancelledError:
            try:
                _observe_done(state, runner, None, failed=True)
            except Exception:
                pass
            finally:
                _restore_runner(state)
            raise

    async def observed_step(*args, **kwargs):
        failed = False
        try:
            async for item in original_step(*args, **kwargs):
                yield item
        except BaseException:
            failed = True
            raise
        finally:
            try:
                done = runner.done()
            except Exception:
                done = False
            if failed or done:
                try:
                    if state["record"]["generation_finished_at"] is None:
                        _observe_done(state, runner, getattr(runner, "final_llm_resp", None), failed=failed)
                except Exception:
                    pass
                finally:
                    _restore_runner(state)

    def dispatch_finished(current, failed):
        try:
            if state["record"]["generation_finished_at"] is None:
                _observe_done(state, current, getattr(current, "final_llm_resp", None), failed=failed)
        finally:
            _restore_runner(state)

    try:
        wrappers = [("_iter_llm_responses", original_iter, observed_iter)]
        if dispatch is not None:
            dispatch["finished"].append(dispatch_finished)
        else:
            wrappers.append(("step", original_step, observed_step))
        if callable(original_resolve):
            wrappers.append(("_resolve_tool_exec", original_resolve, observed_resolve))
        for name, original, wrapper in wrappers:
            local = getattr(runner, "__dict__", {})
            methods[name] = (name in local, local.get(name), original, wrapper)
            setattr(runner, name, wrapper)
    except Exception:
        _restore_runner(state)


def _observe_done(state, runner, response, *, failed=False):
    record = state["record"]
    record["generation_finished_at"] = _at(state)
    record["generation_state"] = "failed" if failed or getattr(response, "role", None) == "err" else "completed"
    stats = getattr(runner, "stats", None)
    if stats is not None:
        duration = getattr(stats, "duration", None)
        record["runner_duration_ms"] = _seconds_ms(duration)
        ttft = getattr(stats, "time_to_first_token", None)
        record["ttft_ms"] = _seconds_ms(ttft) if ttft else None
    if not record["requests"]:
        usage = _usage(response)
        basis = "last_response_only"
        aggregate = getattr(stats, "token_usage", None)
        if aggregate is not None and any((_value(aggregate, field, 0) or 0) > 0 for field in ("input_other", "input_cached", "output")):
            usage = _usage({"usage": aggregate})
            basis = "runner_aggregate"
        record["requests"].append({"position": 1, "state": "failed" if record["generation_state"] == "failed" else "returned",
            "provider": _provider(runner), "started_at": record["request_hook_at"], "finished_at": record["generation_finished_at"],
            "latency_ms": record["runner_duration_ms"], "usage": usage,
            "signature": record["request_hook_signature"], "signature_scope": "provider_request_hook", "measurement_basis": basis})
        _attribute_request(record["requests"][-1], response)
    elif not record["request_observation_available"]:
        aggregate = getattr(stats, "token_usage", None)
        if aggregate is not None and any((_value(aggregate, field, 0) or 0) > 0 for field in ("input_other", "input_cached", "output")):
            record["requests"][0].update(usage=_usage({"usage": aggregate}), measurement_basis="runner_aggregate",
                provider=_provider(runner), finished_at=record["generation_finished_at"], latency_ms=record["runner_duration_ms"])
    record["request_observation_complete"] = bool(record["request_observation_available"] and not record["tool_requery_observed"])
    record["usage_scope"] = ("provider_responses_partial" if record["tool_requery_observed"] else "provider_responses"
                             if record["request_observation_available"] else record["requests"][0]["measurement_basis"])
    for req_entry in record.get("requests") or ():
        _emit_token_cache_observation(state, req_entry, response=response if req_entry is record["requests"][-1] else None, runner=runner)
    _snapshot(state)


@_passive
def observe_core_agent_done(event, run_context, response):
    state = _state(event)
    if state is None:
        return
    runner = _active_runner(event, run_context) or state.get("runner")
    try:
        _observe_done(state, runner, response)
    except Exception as error:
        logger.warning("[CompanionV2] 核心回复用量暂不可用 error_type=%s", type(error).__name__)
    finally:
        _restore_runner(state)


@_passive
def observe_core_llm_response(event, response):
    """Fallback only: a response hook alone cannot claim multi-round usage."""
    state = _state(event)
    if state is None or state.get("runner") is not None or state["record"]["requests"]:
        return
    try:
        _observe_done(state, None, response)
    except Exception:
        pass


@_passive
def observe_core_stateless_request(
    event,
    provider,
    *,
    messages=(),
    response=None,
    started_at=None,
    latency_ms=None,
    ttft_ms=None,
    error=None,
    media=None,
    task_kind: str = "background",
):
    """Record a stateless side-call (such as voice authoring repair) on the active turn."""
    state = _state(event)
    if state is None:
        return
    record = state["record"]
    config = _value(provider, "provider_config", {})
    provider_id = _value(config, "id", "")
    provider_id = provider_id if type(provider_id) is str else ""
    model = ""
    get_model = getattr(provider, "get_model", None)
    if callable(get_model):
        try:
            candidate = get_model()
            if isinstance(candidate, str):
                model = candidate.strip()
        except Exception:
            model = ""
    if not model:
        cfg_model = _value(config, "model", "")
        if isinstance(cfg_model, str) and cfg_model.strip():
            model = cfg_model.strip()
    if not model and "/" in provider_id:
        model = provider_id.rsplit("/", 1)[1].strip()
    raw_messages = []
    for message in messages or ():
        dump = getattr(message, "model_dump", None)
        raw_messages.append(dump() if callable(dump) else message)
    try:
        signature = _signature(model, raw_messages, None)
        signature_scope = "runner_pre_provider"
    except Exception:
        signature = None
        signature_scope = "unavailable"
    finished_at = _at(state)
    if error is not None:
        req_state = "unknown"
    elif response is None or getattr(response, "role", None) == "err":
        req_state = "failed"
    else:
        req_state = "returned"
    entry = {
        "position": len(record["requests"]) + 1,
        "state": req_state,
        "started_at": started_at or finished_at,
        "finished_at": finished_at,
        "latency_ms": latency_ms,
        "ttft_ms": ttft_ms,
        "provider": provider_id,
        "usage": _usage(response),
        "signature": signature,
        "signature_scope": signature_scope,
        "measurement_basis": "provider_response",
    }
    if model and re.fullmatch(r"[\w .:/@+_-]{1,160}", model) and "://" not in model:
        meta_model = model
    else:
        meta_model = ""
    state.setdefault("_token_cache_request_meta", {})[entry["position"]] = {
        "stateless": True,
        "task_kind": task_kind or "background",
        "zone_b_prefix_hash": _history_head_hash_for_messages(raw_messages),
        **({"provider_model": meta_model} if meta_model else {}),
    }
    if error is not None:
        entry["failure_code"] = type(error).__name__
    if media is not None:
        entry["media"] = media
    record["requests"].append(_attribute_request(entry, response))
    record["request_observation_available"] = True
    if response is not None:
        state["response_ids"].add(id(response))
    _emit_token_cache_observation(state, entry, response=response)
    if record.get("generation_finished_at") is not None:
        _snapshot(state)


@_passive
def observe_core_tool_started(event, tool):
    state = _state(event)
    if state is None:
        return
    name = re.sub(r"[^a-zA-Z0-9_.:-]", "", _value(tool, "name", ""))[:120]
    state["record"]["tools"].append({"sequence": len(state["record"]["tools"]) + 1,
        "action": name, "state": "started", "started_at": _at(state), "finished_at": None})


@_passive
def observe_core_tool_finished(event, tool):
    state = _state(event)
    if state is None:
        return
    name = re.sub(r"[^a-zA-Z0-9_.:-]", "", _value(tool, "name", ""))[:120]
    item = next((item for item in state["record"]["tools"] if item["action"] == name and item["finished_at"] is None), None)
    if item is not None:
        item.update(state="returned", finished_at=_at(state))


_DELIVERY_STATE_RANK = {
    "not_started": 0,
    "started": 1,
    "failed": 2,
    "ambiguous_ack": 3,
    "returned": 4,
    "unknown": 5,
    "denied": 6,
}


def _promote_delivery_state(current: str, candidate: str) -> str:
    if _DELIVERY_STATE_RANK.get(candidate, -1) > _DELIVERY_STATE_RANK.get(current, -1):
        return candidate
    if candidate not in _DELIVERY_STATE_RANK and current not in ("unknown", "denied"):
        return candidate
    return current


@_passive
def observe_core_reply_delivery(event, stage="returned"):
    state = _state(event)
    if state is None:
        return
    delivery = state["record"]["delivery"]
    if stage == "stream_started":
        # A native stream may buffer before calling event.send. Preserve any
        # earlier real send and replace this provisional time on that call.
        state["_stream_first_started_at"] = delivery["first_started_at"]
        delivery["attempts"] += 1
        delivery["first_started_at"] = delivery["first_started_at"] or _at(state)
        stage = "started"
    elif stage == "started":
        delivery["attempts"] += 1
        if "_stream_first_started_at" in state:
            delivery["first_started_at"] = state.pop("_stream_first_started_at") or _at(state)
        else:
            delivery["first_started_at"] = delivery["first_started_at"] or _at(state)
    elif stage == "returned":
        delivery["returned"] += 1
        delivery["first_returned_at"] = delivery["first_returned_at"] or _at(state)
        delivery["last_returned_at"] = _at(state)
    elif stage == "ambiguous_ack":
        delivery["ambiguous_ack"] = delivery.get("ambiguous_ack", 0) + 1
    elif stage == "unknown":
        delivery["unknown"] += 1
    elif stage == "failed":
        delivery["failed"] += 1
    delivery["state"] = _promote_delivery_state(delivery["state"], stage)


@_passive
def finish_core_reply_telemetry(event, delivery=None):
    """Snapshot a delivery phase. It does not end or replay the native runner."""
    state = _state(event)
    if state is None:
        return
    state.pop("_stream_first_started_at", None)
    source = delivery if isinstance(delivery, Mapping) else event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if isinstance(source, Mapping):
        observed = state["record"]["delivery"]
        observed["attempts"] = source.get("send_attempts", observed["attempts"])
        observed["returned"] = source.get("send_returns", observed["returned"])
        observed["unknown"] = source.get("unknown_sends", source.get("send_unknown", observed["unknown"]))
        observed["failed"] = source.get("send_failed", observed["failed"])
        ambiguous_count = source.get(
            "send_ambiguous_ack",
            source.get("ambiguous_sends", observed.get("ambiguous_ack", 0)),
        )
        if ambiguous_count or "ambiguous_ack" in observed:
            observed["ambiguous_ack"] = ambiguous_count
        if not observed["returned"]:
            observed["first_returned_at"] = observed["last_returned_at"] = None
        if source.get("denial_notified") or source.get("send_state") == "denied":
            observed["state"] = "denied"
        elif observed["unknown"]:
            observed["state"] = "unknown"
        elif observed["returned"]:
            observed["state"] = "returned"
            observed["first_returned_at"] = observed["first_returned_at"] or _at(state)
            observed["last_returned_at"] = observed["last_returned_at"] or _at(state)
        elif ambiguous_count:
            observed["state"] = "ambiguous_ack"
        elif observed["failed"]:
            observed["state"] = "failed"
    _snapshot(state)
