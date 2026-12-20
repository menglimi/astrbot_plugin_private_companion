"""In-place KV-cache-preserving continuation for reasoning-only empty replies.

Modern reasoning models (Gemini Thinking, DeepSeek-R1, Claude Thinking) can
occasionally exhaust thinking tokens or terminate right after reasoning with
non-empty ``reasoning_content`` (or ``ThinkPart``) while leaving visible reply
content and ``tool_calls`` completely empty.

This module provides a clean-room, provider-agnostic recovery guard that:
1. Detects pure-thinking empty completions with zero visible prose, zero tool
   calls, zero bubbles already sent, and no safety/content-filter refusal.
2. Preserves the exact outbound KV-cache prefix (and existing thinking prefix /
   signature) and performs strictly at most ONE neutral in-place continuation.
3. Hands control cleanly back to the host's original fallback if the single
   continuation still yields empty output or raises—never looping and never
   duplicating already-delivered bubbles.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass
import inspect
import logging
import re
from typing import Any

from .core_reply import CORE_REPLY_CONTEXT_EXTRA, is_core_reply_turn_discarded, is_core_sendable_message

logger = logging.getLogger(__name__)

THINKING_RECOVERY_STATE_KEY = "_thinking_recovery"
THINKING_RECOVERY_FALLBACK_EXTRA = "_companion_v2_thinking_recovery"
THINKING_CONTINUATION_INVOKER_KEY = "_thinking_continuation_invoker"
THINKING_TOOL_INVOKED_KEY = "_thinking_recovery_tool_invoked"
MAX_THINKING_CONTINUATIONS = 1
DEFAULT_THINKING_CONTINUATION_PROMPT = "思考已完成，请直接输出回复正文。"

_CLOSED_THINK_BLOCK_RE = re.compile(
    r"<\s*(think|thinking)\b[^>]*>(.*?)</\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_REFUSAL_FINISH_REASONS = frozenset({
    "content_filter",
    "refusal",
    "safety",
    "recitation",
    "blocklist",
    "prohibited_content",
    "spii",
    "image_safety",
})


@dataclass(frozen=True)
class ThinkingRecoveryPolicy:
    """Configuration for reasoning-only empty-reply in-place continuation."""

    enabled: bool = True
    max_continuations: int = MAX_THINKING_CONTINUATIONS
    continuation_prompt: str = DEFAULT_THINKING_CONTINUATION_PROMPT

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("thinking_empty_reply_continuation_enabled must be a boolean")
        if (
            type(self.max_continuations) is not int
            or not 0 <= self.max_continuations <= MAX_THINKING_CONTINUATIONS
        ):
            raise ValueError(f"max_continuations must be an integer in 0..{MAX_THINKING_CONTINUATIONS}")
        if not isinstance(self.continuation_prompt, str) or not self.continuation_prompt.strip():
            raise ValueError("continuation_prompt must be a non-empty string")


def parse_thinking_recovery_policy(
    config: Any = None,
    *,
    strict: bool = False,
) -> ThinkingRecoveryPolicy:
    """Parse ``model.thinking_empty_reply_continuation_enabled`` from plugin config."""
    if isinstance(config, ThinkingRecoveryPolicy):
        return config
    if type(config) is bool:
        return ThinkingRecoveryPolicy(enabled=config)
    if not isinstance(config, Mapping):
        return ThinkingRecoveryPolicy()
    model = config.get("model")
    if model is None:
        return ThinkingRecoveryPolicy()
    if not isinstance(model, Mapping):
        if strict:
            raise ValueError("model config section must be a mapping")
        return ThinkingRecoveryPolicy()
    raw_enabled = model.get("thinking_empty_reply_continuation_enabled", True)
    if strict and type(raw_enabled) is not bool:
        raise ValueError("model.thinking_empty_reply_continuation_enabled must be a boolean")
    enabled = raw_enabled if type(raw_enabled) is bool else True
    return ThinkingRecoveryPolicy(enabled=enabled)


@dataclass
class ThinkingRecoveryTracker:
    """Per-turn mutable state strictly enforcing at most 1 continuation per turn."""

    attempts: int = 0
    recovered: bool = False
    exhausted: bool = False
    last_reason: str = ""
    reasoning_chars: int = 0
    prefix_preserved: bool = False


def get_thinking_recovery_tracker(
    event: Any,
    state: dict[str, Any] | None = None,
) -> ThinkingRecoveryTracker:
    """Return the shared per-turn :class:`ThinkingRecoveryTracker` for ``event``."""
    target_state = state
    if target_state is None and event is not None:
        getter = getattr(event, "get_extra", None)
        raw = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        if isinstance(raw, dict):
            target_state = raw
    if isinstance(target_state, dict):
        tracker = target_state.get(THINKING_RECOVERY_STATE_KEY)
        if isinstance(tracker, ThinkingRecoveryTracker):
            return tracker
        tracker = ThinkingRecoveryTracker()
        target_state[THINKING_RECOVERY_STATE_KEY] = tracker
        return tracker
    if event is not None:
        getter = getattr(event, "get_extra", None)
        setter = getattr(event, "set_extra", None)
        existing = getter(THINKING_RECOVERY_FALLBACK_EXTRA) if callable(getter) else None
        if isinstance(existing, ThinkingRecoveryTracker):
            return existing
        tracker = ThinkingRecoveryTracker()
        if callable(setter):
            try:
                setter(THINKING_RECOVERY_FALLBACK_EXTRA, tracker)
            except Exception:
                pass
        return tracker
    return ThinkingRecoveryTracker()


def mark_thinking_recovery_tool_invoked(event: Any) -> None:
    """Record that the active turn executed a tool so thinking recovery never misfires."""
    if event is None:
        return
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if isinstance(state, dict):
        state[THINKING_TOOL_INVOKED_KEY] = True


def _attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _normalize_finish_token(value: Any) -> str:
    if value is None:
        return ""
    enum_name = getattr(value, "name", None)
    if isinstance(enum_name, str) and enum_name.strip():
        return enum_name.strip().lower()
    if isinstance(value, str):
        return value.rsplit(".", 1)[-1].strip().lower()
    return ""


def is_safety_refusal_response(response: Any) -> bool:
    """Return True when structured provider metadata indicates safety/content-filter refusal."""
    if response is None:
        return False
    if _attr(response, "is_refusal", False) is True:
        return True
    direct_reason = _normalize_finish_token(
        _attr(response, "finish_reason") or _attr(response, "stop_reason")
    )
    if direct_reason in _REFUSAL_FINISH_REASONS:
        return True

    try:
        from companion_v2.adapters.astrbot.response_diagnostics import observe_completion

        diag = observe_completion(response)
        if diag.finish_reason == "content_filter":
            return True
    except Exception:
        pass

    raw = _attr(response, "raw_completion")
    for container in (response, raw):
        if container is None:
            continue
        stop_reason = _normalize_finish_token(
            _attr(container, "stop_reason") or _attr(container, "finish_reason")
        )
        if stop_reason in _REFUSAL_FINISH_REASONS:
            return True
        if _attr(container, "refusal"):
            return True
        # OpenAI / DeepSeek choices
        choices = _attr(container, "choices")
        if isinstance(choices, (list, tuple)) and choices:
            first = choices[0]
            if _normalize_finish_token(_attr(first, "finish_reason")) in _REFUSAL_FINISH_REASONS:
                return True
            msg = _attr(first, "message")
            if msg is not None and isinstance(_attr(msg, "refusal"), str) and _attr(msg, "refusal").strip():
                return True
        # Gemini prompt_feedback / candidates
        feedback = _attr(container, "prompt_feedback")
        if feedback is not None and _normalize_finish_token(_attr(feedback, "block_reason")):
            return True
        candidates = _attr(container, "candidates")
        if isinstance(candidates, (list, tuple)) and candidates:
            cand_reason = _normalize_finish_token(_attr(candidates[0], "finish_reason"))
            if cand_reason in _REFUSAL_FINISH_REASONS:
                return True
    return False


def _split_closed_think_tags(text: str) -> tuple[str, str]:
    """Return ``(visible_outside_think, extracted_think)`` when text wraps closed ``<think>`` blocks."""
    if not isinstance(text, str) or "<" not in text:
        return (text if isinstance(text, str) else ""), ""
    extracted: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        inner = match.group(2).strip()
        if inner:
            extracted.append(inner)
        return ""

    outside = _CLOSED_THINK_BLOCK_RE.sub(_collect, text)
    if not extracted:
        return text, ""
    return outside, "\n".join(extracted)


def _extract_raw_reasoning_text(item: Any) -> str:
    """Extract raw reasoning text (preserving chunk whitespace) from a response or chunk."""
    if item is None:
        return ""
    direct = _attr(item, "reasoning_content")
    if isinstance(direct, str) and direct:
        return direct

    item_type = _attr(item, "type")
    if item_type == "reasoning":
        getter = getattr(item, "get_plain_text", None)
        if callable(getter):
            plain = getter()
            if isinstance(plain, str) and plain:
                return plain
        text_val = _attr(item, "text")
        if isinstance(text_val, str) and text_val:
            return text_val

    # Check ThinkPart items on result_chain / chain / content
    for attr_name in ("result_chain", "chain", "content"):
        holder = _attr(item, attr_name)
        parts = _attr(holder, "chain") if attr_name == "result_chain" else holder
        if isinstance(parts, (list, tuple)):
            thinks: list[str] = []
            for part in parts:
                if _attr(part, "type") in {"think", "thinking"}:
                    think_val = _attr(part, "think") or _attr(part, "thinking") or _attr(part, "text")
                    if isinstance(think_val, str) and think_val:
                        thinks.append(think_val)
            if thinks:
                return "\n".join(thinks)

    # Check raw_completion for native reasoning blocks (OpenAI / DeepSeek / Anthropic / Gemini)
    raw = _attr(item, "raw_completion")
    if raw is not None:
        choices = _attr(raw, "choices")
        if isinstance(choices, (list, tuple)) and choices:
            for carrier in (_attr(choices[0], "message"), _attr(choices[0], "delta")):
                rc = _attr(carrier, "reasoning_content") if carrier is not None else None
                if isinstance(rc, str) and rc:
                    return rc
        raw_content = _attr(raw, "content")
        if isinstance(raw_content, (list, tuple)):
            blocks = [
                str(_attr(b, "thinking") or _attr(b, "think") or "")
                for b in raw_content
                if _attr(b, "type") in {"thinking", "think"}
            ]
            blocks = [b for b in blocks if b]
            if blocks:
                return "\n".join(blocks)
        candidates = _attr(raw, "candidates")
        if isinstance(candidates, (list, tuple)) and candidates:
            cand_parts = _attr(_attr(candidates[0], "content"), "parts")
            if isinstance(cand_parts, (list, tuple)):
                thoughts = [
                    str(_attr(p, "text") or "")
                    for p in cand_parts
                    if _attr(p, "thought", False) is True and isinstance(_attr(p, "text"), str)
                ]
                thoughts = [t for t in thoughts if t]
                if thoughts:
                    return "\n".join(thoughts)

    # Fallback: OpenAI-compatible DeepSeek-R1 relays returning pure `<think>...</think>` with empty body
    completion = _attr(item, "completion_text")
    if isinstance(completion, str) and completion.strip():
        outside, inline_think = _split_closed_think_tags(completion)
        if inline_think and not outside.strip():
            return inline_think

    # Fallback for MessageChain / stream chunks carrying pure `<think>...</think>` in Plain parts
    chain_holder = _attr(item, "result_chain")
    if chain_holder is None and hasattr(item, "chain"):
        chain_holder = item
    parts = _attr(chain_holder, "chain") if chain_holder is not None else None
    if isinstance(parts, (list, tuple)) and parts:
        inline_thinks: list[str] = []
        has_visible_part = False
        for part in parts:
            if _attr(part, "type") in {"think", "thinking"}:
                continue
            part_text = _attr(part, "text")
            if isinstance(part_text, str):
                outside, inline_think = _split_closed_think_tags(part_text)
                if outside.strip():
                    has_visible_part = True
                    break
                if inline_think:
                    inline_thinks.append(inline_think)
            else:
                has_visible_part = True
                break
        if inline_thinks and not has_visible_part:
            return "\n".join(inline_thinks)

    return ""


def extract_reasoning_text(item: Any) -> str:
    """Extract non-empty trimmed reasoning text from an LLM response, chunk, or message chain."""
    return _extract_raw_reasoning_text(item).strip()


def _normalize_reasoning_signature(sig: Any) -> str | None:
    if isinstance(sig, str):
        cleaned = sig.strip()
        return cleaned or None
    if isinstance(sig, (bytes, bytearray)) and len(sig) > 0:
        try:
            decoded = bytes(sig).decode("utf-8").strip()
            if decoded and all(ch.isprintable() for ch in decoded):
                return decoded
        except UnicodeDecodeError:
            pass
        import base64
        return base64.b64encode(bytes(sig)).decode("ascii")
    return None


def extract_reasoning_signature(item: Any) -> str | None:
    """Extract optional encrypted thinking signature (Claude Thinking / Gemini Thinking)."""
    if item is None:
        return None
    for direct_attr in ("reasoning_signature", "thought_signature"):
        direct = _normalize_reasoning_signature(_attr(item, direct_attr))
        if direct:
            return direct
    for attr_name in ("result_chain", "chain", "content"):
        holder = _attr(item, attr_name)
        parts = _attr(holder, "chain") if attr_name == "result_chain" else holder
        if isinstance(parts, (list, tuple)):
            for part in parts:
                if _attr(part, "type") in {"think", "thinking"}:
                    for key in ("encrypted", "signature", "thought_signature"):
                        sig = _normalize_reasoning_signature(_attr(part, key))
                        if sig:
                            return sig
                else:
                    sig = _normalize_reasoning_signature(_attr(part, "thought_signature"))
                    if sig:
                        return sig
    raw = _attr(item, "raw_completion")
    if raw is not None:
        raw_content = _attr(raw, "content")
        if isinstance(raw_content, (list, tuple)):
            for block in raw_content:
                if _attr(block, "type") in {"thinking", "think"}:
                    for key in ("signature", "encrypted", "thought_signature"):
                        sig = _normalize_reasoning_signature(_attr(block, key))
                        if sig:
                            return sig
        candidates = _attr(raw, "candidates")
        if isinstance(candidates, (list, tuple)) and candidates:
            cand_parts = _attr(_attr(candidates[0], "content"), "parts")
            if isinstance(cand_parts, (list, tuple)):
                for part in cand_parts:
                    sig = _normalize_reasoning_signature(_attr(part, "thought_signature"))
                    if sig:
                        return sig
    return None


def response_has_visible_content(item: Any) -> bool:
    """Return True when ``item`` carries any user-visible prose or media component."""
    if item is None:
        return False
    if isinstance(item, str):
        outside, _ = _split_closed_think_tags(item)
        return bool(outside.strip())
    if _attr(item, "type") in {"tool_call", "tool_result", "agent_stats", "reasoning", "break"}:
        return False

    completion = _attr(item, "completion_text")
    if isinstance(completion, str) and completion.strip():
        outside, _ = _split_closed_think_tags(completion)
        if outside.strip():
            return True

    chain_holder = _attr(item, "result_chain")
    if chain_holder is None and hasattr(item, "chain"):
        chain_holder = item
    parts = _attr(chain_holder, "chain") if chain_holder is not None else None
    if isinstance(parts, (list, tuple)):
        for comp in parts:
            if _attr(comp, "type") in {"think", "thinking"}:
                continue
            comp_text = _attr(comp, "text")
            if isinstance(comp_text, str):
                outside, _ = _split_closed_think_tags(comp_text)
                if outside.strip():
                    return True
            else:
                # Non-text sendable component (Image, Record, Video, At, Reply, etc.)
                return True
    return False


def response_has_tool_calls(item: Any) -> bool:
    """Return True when ``item`` declares or represents any tool call or tool result."""
    if item is None:
        return False
    if _attr(item, "type") in {"tool_call", "tool_result"}:
        return True
    if _attr(item, "role") == "tool":
        return True
    for attr_name in ("tools_call_name", "tools_call_ids", "tools_call_args", "tool_calls", "function_call"):
        val = _attr(item, attr_name)
        if val:
            return True
    return False


def turn_already_sent_bubble(event: Any, state: Mapping[str, Any] | None = None) -> bool:
    """Return True if any outbound bubble or send attempt has already occurred for this turn."""
    if state is None and event is not None:
        getter = getattr(event, "get_extra", None)
        raw = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        state = raw if isinstance(raw, Mapping) else None
    if isinstance(state, Mapping):
        if (
            int(state.get("send_attempts") or 0) > 0
            or int(state.get("send_returns") or 0) > 0
            or int(state.get("send_unknown") or 0) > 0
            or bool(state.get("_confirmed_reply_texts"))
        ):
            return True
    if event is not None:
        if getattr(event, "_has_send_oper", False) is True:
            return True
        attempts = getattr(event, "delivery_attempts", None) or ()
        if any(getattr(a, "state", None) in {"started", "unknown", "cancelled", "returned"} for a in attempts):
            return True
    return False


def turn_had_tool_activity(
    event: Any,
    state: Mapping[str, Any] | None = None,
    *,
    contexts: Sequence[Any] | None = None,
    current_prompt: Any = None,
) -> bool:
    """Return True when the active turn has already invoked or dispatched any tool."""
    if state is None and event is not None:
        getter = getattr(event, "get_extra", None)
        raw = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        state = raw if isinstance(raw, Mapping) else None
    if isinstance(state, Mapping) and state.get(THINKING_TOOL_INVOKED_KEY):
        return True
    if event is not None:
        try:
            from .core_reply_tool_dispatch import is_core_tool_batch_active

            if is_core_tool_batch_active(event):
                return True
        except Exception:
            pass
        try:
            from .core_reply_turn_gate import turn_gate

            gate = turn_gate(event)
            if isinstance(gate, Mapping) and int(gate.get("rounds_with_tools") or 0) > 0:
                return True
        except Exception:
            pass
    if contexts:
        try:
            from .core_reply_history_guard import _current_turn_start

            start = _current_turn_start(list(contexts), current_prompt)
            for msg in contexts[start:]:
                role = _attr(msg, "role")
                if role == "tool" or _attr(msg, "tool_calls") or _attr(msg, "function_call"):
                    return True
        except Exception:
            pass
    return False


def should_trigger_thinking_continuation(
    *,
    policy: ThinkingRecoveryPolicy,
    tracker: ThinkingRecoveryTracker,
    reasoning_text: str,
    saw_visible: bool,
    saw_tool: bool,
    final_response: Any = None,
    event: Any = None,
    state: Mapping[str, Any] | None = None,
    contexts: Sequence[Any] | None = None,
    current_prompt: Any = None,
) -> tuple[bool, str]:
    """Evaluate all safety and idempotency gates before triggering a 1-shot continuation."""
    if not policy.enabled or policy.max_continuations <= 0:
        return False, "disabled"
    if tracker.attempts >= policy.max_continuations:
        return False, "max_attempts_reached"
    if event is not None:
        if is_core_reply_turn_discarded(event):
            return False, "turn_discarded"
        is_stopped = getattr(event, "is_stopped", None)
        if callable(is_stopped):
            try:
                if is_stopped():
                    return False, "event_stopped"
            except Exception:
                pass
    if final_response is not None:
        role = _attr(final_response, "role")
        if role == "err":
            return False, "error_response"
        if role is not None and role not in {"assistant", ""}:
            return False, "non_assistant_role"
    if saw_visible or response_has_visible_content(final_response):
        return False, "has_visible_content"
    if saw_tool or response_has_tool_calls(final_response):
        return False, "has_tool_calls"
    if is_safety_refusal_response(final_response):
        return False, "safety_refusal"
    if turn_already_sent_bubble(event, state):
        return False, "bubble_already_sent"
    if turn_had_tool_activity(event, state, contexts=contexts, current_prompt=current_prompt):
        return False, "already_had_tool_round"
    if not isinstance(reasoning_text, str) or not reasoning_text.strip():
        return False, "no_reasoning"
    return True, "thinking_only_empty"


def build_thinking_continuation_contexts(
    contexts: Sequence[Any],
    *,
    reasoning_text: str,
    reasoning_signature: str | None = None,
    continuation_prompt: str = DEFAULT_THINKING_CONTINUATION_PROMPT,
) -> list[Any]:
    """Append the preserved thinking prefix + neutral cue copy-on-write without mutating ``contexts``.

    Every message in ``contexts[0..N-1]`` stays byte-identical so the upstream
    provider can reuse the warm KV-Cache prefix in place.
    """
    preserved_prefix = list(contexts)
    uses_objects = any(not isinstance(msg, Mapping) for msg in preserved_prefix)
    cleaned_reasoning = str(reasoning_text or "").strip()
    cleaned_cue = str(continuation_prompt or DEFAULT_THINKING_CONTINUATION_PROMPT).strip()

    if uses_objects:
        from astrbot.core.agent.message import Message, ThinkPart

        think_part = ThinkPart(
            think=cleaned_reasoning,
            encrypted=reasoning_signature or None,
        )
        think_msg = Message(role="assistant", content=[think_part])
        think_msg._no_save = True
        cue_msg = Message(role="user", content=cleaned_cue)
        cue_msg._no_save = True
        cue_msg._turn_continuation = True
    else:
        think_msg = {
            "role": "assistant",
            "content": "",
            "reasoning_content": cleaned_reasoning,
            "_no_save": True,
        }
        if reasoning_signature:
            think_msg["reasoning_signature"] = reasoning_signature
        cue_msg = {
            "role": "user",
            "content": cleaned_cue,
            "_no_save": True,
            "_turn_continuation": True,
        }

    return [*preserved_prefix, think_msg, cue_msg]


async def recover_thinking_only_responses(
    recorded_fn: Callable[..., AsyncIterator[Any]],
    payload: Any,
    *,
    contexts: list[Any],
    streaming: bool,
    event: Any = None,
    req: Any = None,
    policy: ThinkingRecoveryPolicy | Mapping[str, Any] | bool | None = None,
    **kwargs: Any,
) -> AsyncIterator[Any]:
    """Wrap ``runner._recorded_responses`` with strictly-once in-place thinking continuation."""
    resolved_policy = parse_thinking_recovery_policy(policy, strict=False)
    getter = getattr(event, "get_extra", None) if event is not None else None
    raw_state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    state = raw_state if isinstance(raw_state, dict) else None
    tracker = get_thinking_recovery_tracker(event, state)

    reasoning_parts: list[str] = []
    reasoning_signature: str | None = None
    saw_visible = False
    saw_tool = False
    saw_refusal = False
    final_response: Any = None
    empty_output_exc: Exception | None = None

    try:
        async with aclosing(
            recorded_fn(payload, contexts=contexts, streaming=streaming, **kwargs)
        ) as responses:
            async for response in responses:
                if _attr(response, "is_chunk", False):
                    piece_reasoning = _extract_raw_reasoning_text(response)
                    if piece_reasoning:
                        reasoning_parts.append(piece_reasoning)
                    piece_sig = extract_reasoning_signature(response)
                    if piece_sig and not reasoning_signature:
                        reasoning_signature = piece_sig
                    if response_has_visible_content(response):
                        saw_visible = True
                    if response_has_tool_calls(response):
                        saw_tool = True
                    if is_safety_refusal_response(response):
                        saw_refusal = True
                    yield response
                    continue
                final_response = response
    except Exception as exc:
        if type(exc).__name__ == "EmptyModelOutputError" and "".join(reasoning_parts).strip():
            empty_output_exc = exc
        else:
            raise

    if final_response is not None:
        final_reasoning = extract_reasoning_text(final_response)
        if final_reasoning:
            reasoning_text = final_reasoning
        else:
            reasoning_text = "".join(reasoning_parts).strip()
        final_sig = extract_reasoning_signature(final_response)
        if final_sig:
            reasoning_signature = final_sig
        if is_safety_refusal_response(final_response):
            saw_refusal = True
    else:
        reasoning_text = "".join(reasoning_parts).strip()

    if saw_refusal:
        tracker.last_reason = "safety_refusal"
        if empty_output_exc is not None:
            raise empty_output_exc
        if final_response is not None:
            yield final_response
        return

    trigger, reason = should_trigger_thinking_continuation(
        policy=resolved_policy,
        tracker=tracker,
        reasoning_text=reasoning_text,
        saw_visible=saw_visible,
        saw_tool=saw_tool,
        final_response=final_response,
        event=event,
        state=state,
        contexts=contexts,
        current_prompt=getattr(req, "prompt", None),
    )
    tracker.last_reason = reason
    if not trigger:
        if empty_output_exc is not None:
            raise empty_output_exc
        if final_response is not None:
            yield final_response
        return

    # Atomic 1-shot lock before invoking continuation: strictly impossible to loop.
    tracker.attempts += 1
    tracker.reasoning_chars = len(reasoning_text)
    tracker.prefix_preserved = True
    continuation_contexts = build_thinking_continuation_contexts(
        contexts,
        reasoning_text=reasoning_text,
        reasoning_signature=reasoning_signature,
        continuation_prompt=resolved_policy.continuation_prompt,
    )
    logger.info(
        "[CompanionV2] 检测到推理模型纯思考空回复，触发原地 KV-Cache 保留续写 "
        "attempt=%d/%d reasoning_chars=%d",
        tracker.attempts,
        resolved_policy.max_continuations,
        tracker.reasoning_chars,
    )

    cont_visible = False
    cont_tool = False
    cont_final: Any = None
    # The synthetic continuation cue has no corresponding saved user turn.
    if isinstance(payload, Mapping) and "agy_persisted_user" in payload:
        payload = {key: value for key, value in payload.items() if key != "agy_persisted_user"}
    try:
        async with aclosing(
            recorded_fn(payload, contexts=continuation_contexts, streaming=streaming, **kwargs)
        ) as cont_responses:
            async for cont_resp in cont_responses:
                if _attr(cont_resp, "is_chunk", False):
                    if response_has_visible_content(cont_resp):
                        cont_visible = True
                    if response_has_tool_calls(cont_resp):
                        cont_tool = True
                    yield cont_resp
                    continue
                cont_final = cont_resp
    except Exception as error:
        tracker.exhausted = True
        tracker.last_reason = f"continuation_error:{type(error).__name__}"
        logger.warning(
            "[CompanionV2] 纯思考空回复原地续写异常，交回原有兜底 error_type=%s",
            type(error).__name__,
        )
        if empty_output_exc is not None:
            raise empty_output_exc
        if final_response is not None:
            yield final_response
        return

    if cont_visible or (cont_final is not None and response_has_visible_content(cont_final)):
        tracker.recovered = True
        tracker.last_reason = "recovered"
        logger.info("[CompanionV2] 推理模型纯思考空回复原地续写自愈成功")
        if cont_final is not None:
            yield cont_final
        return

    if cont_tool or (cont_final is not None and response_has_tool_calls(cont_final)):
        tracker.recovered = True
        tracker.last_reason = "recovered_tool_call"
        logger.info("[CompanionV2] 推理模型纯思考空回复原地续写自愈成功（转为工具调用）")
        if cont_final is not None:
            yield cont_final
        return

    tracker.exhausted = True
    tracker.last_reason = "continuation_still_empty"
    logger.warning("[CompanionV2] 纯思考空回复原地续写后仍为空，干净交回原有兜底")
    if cont_final is not None:
        yield cont_final
    elif empty_output_exc is not None:
        raise empty_output_exc
    elif final_response is not None:
        yield final_response


async def wrap_managed_stream_with_thinking_recovery(
    event: Any,
    state: dict[str, Any] | None,
    stream: AsyncIterator[Any],
    *,
    continuation_invoker: Callable[..., Any] | None = None,
    policy: ThinkingRecoveryPolicy | Mapping[str, Any] | bool | None = None,
) -> AsyncIterator[Any]:
    """Minimal exit wrapper for managed core reply streams in ``core_reply.py``.

    Observes streamed chunks at zero overhead. Only when the stream ends with
    pure thinking, zero visible chunks, zero tool chunks, zero bubbles sent,
    non-refusal, and ``tracker.attempts < 1``, invokes ``continuation_invoker``
    strictly once to emit the recovered body.
    """
    prepared = state.get("prepared") if isinstance(state, Mapping) else None
    cfg_policy = policy
    if cfg_policy is None and isinstance(state, Mapping):
        cfg_policy = state.get("_thinking_recovery_policy")
    if cfg_policy is None and isinstance(prepared, Mapping):
        cfg_policy = prepared.get("thinking_recovery_policy")
    resolved_policy = parse_thinking_recovery_policy(cfg_policy, strict=False)
    tracker = get_thinking_recovery_tracker(event, state)

    invoker = continuation_invoker
    if invoker is None and isinstance(state, Mapping):
        invoker = state.get(THINKING_CONTINUATION_INVOKER_KEY)
    if invoker is None and isinstance(prepared, Mapping):
        invoker = prepared.get("thinking_continuation_invoker")

    reasoning_parts: list[str] = []
    reasoning_signature: str | None = None
    saw_visible = False
    saw_tool = False
    saw_refusal = False

    async for chunk in stream:
        piece_reasoning = _extract_raw_reasoning_text(chunk)
        if piece_reasoning:
            reasoning_parts.append(piece_reasoning)
        piece_sig = extract_reasoning_signature(chunk)
        if piece_sig and not reasoning_signature:
            reasoning_signature = piece_sig
        if response_has_tool_calls(chunk):
            saw_tool = True
        if is_safety_refusal_response(chunk):
            saw_refusal = True
        if is_core_sendable_message(chunk) and response_has_visible_content(chunk):
            saw_visible = True
        yield chunk

    if not callable(invoker) or saw_refusal:
        if saw_refusal:
            tracker.last_reason = "safety_refusal"
        return

    reasoning_text = "".join(reasoning_parts).strip()
    trigger, reason = should_trigger_thinking_continuation(
        policy=resolved_policy,
        tracker=tracker,
        reasoning_text=reasoning_text,
        saw_visible=saw_visible,
        saw_tool=saw_tool,
        final_response=None,
        event=event,
        state=state,
    )
    tracker.last_reason = reason
    if not trigger:
        return

    tracker.attempts += 1
    tracker.reasoning_chars = len(reasoning_text)
    tracker.prefix_preserved = True
    logger.info(
        "[CompanionV2] 受管流出口检测到纯思考空回复，执行 1 次原地续写 reasoning_chars=%d",
        tracker.reasoning_chars,
    )

    produced_visible = False
    try:
        result = invoker(
            reasoning_text=reasoning_text,
            reasoning_signature=reasoning_signature,
            continuation_prompt=resolved_policy.continuation_prompt,
        )
        if inspect.isawaitable(result):
            result = await result
        if hasattr(result, "__aiter__"):
            async for item in result:
                if is_core_reply_turn_discarded(event):
                    break
                if is_core_sendable_message(item) and response_has_visible_content(item):
                    produced_visible = True
                yield item
        elif result is not None:
            if is_core_sendable_message(result) and response_has_visible_content(result):
                produced_visible = True
            yield result
    except Exception as error:
        tracker.exhausted = True
        tracker.last_reason = f"continuation_error:{type(error).__name__}"
        logger.warning(
            "[CompanionV2] 受管流纯思考原地续写异常，交回原有兜底 error_type=%s",
            type(error).__name__,
        )
        return

    if produced_visible:
        tracker.recovered = True
        tracker.last_reason = "recovered"
        logger.info("[CompanionV2] 受管流纯思考空回复原地自愈成功")
    else:
        tracker.exhausted = True
        tracker.last_reason = "continuation_still_empty"
        logger.warning("[CompanionV2] 受管流纯思考原地续写后仍为空，干净交回原有兜底")
