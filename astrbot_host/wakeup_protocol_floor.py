"""Thin AstrBot host adapter enforcing the outbound protocol floor on host wakeup turns.

Protects ``AgentWakeupEvent`` (cron / background_task / plugin wakeups) against
leaking internal Companion markers such as ``<<PRIVATE_COMPANION_SPLIT>>``,
``<pc_seg/>``, ``<pc_tts>``, ``<pc_instr>``, or ``<pc_reply>`` across both
non-streaming and streaming delivery without claiming or altering wakeup turns.
"""

from __future__ import annotations

import logging
from typing import Any

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.wakeup_protocol_floor import (
    StreamingWakeupProtocolFloorFilter,
    strip_wakeup_companion_protocols,
)

logger = logging.getLogger(__name__)

WAKEUP_PROTOCOL_FLOOR_EXTRA = "_companion_v2_wakeup_protocol_floor"
_CONTROL_TYPES = frozenset(("tool_call", "tool_result", "agent_stats", "reasoning", "break"))


def _is_plain_mergeable(part: Any) -> bool:
    if isinstance(part, Plain):
        return type(getattr(part, "text", None)) is str
    return not hasattr(part, "type") and type(getattr(part, "text", None)) is str


def sanitize_wakeup_message(message: Any) -> tuple[Any, int]:
    """Sanitize a ``MessageChain`` or ``str`` and return ``(cleaned, stripped_chars)``."""
    if isinstance(message, str):
        cleaned = strip_wakeup_companion_protocols(message)
        return cleaned, max(0, len(message) - len(cleaned))

    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return message, 0

    output: list[Any] = []
    changed = False
    stripped = 0
    index = 0
    length = len(chain)
    while index < length:
        component = chain[index]
        if not isinstance(component, Plain):
            output.append(component)
            index += 1
            continue
        start = index
        pieces: list[str] = []
        while index < length and isinstance(chain[index], Plain):
            text = getattr(chain[index], "text", None)
            if isinstance(text, str):
                pieces.append(text)
            index += 1
        source = "".join(pieces)
        cleaned = strip_wakeup_companion_protocols(source)
        if cleaned != source:
            changed = True
            stripped += max(0, len(source) - len(cleaned))
            if cleaned:
                output.append(Plain(cleaned))
        else:
            output.extend(chain[start:index])

    if not changed:
        return message, 0
    derive = getattr(message, "derive", None)
    derived = derive(output) if callable(derive) else MessageChain(chain=output)
    return derived, stripped


def sanitize_wakeup_result_chain(owner: Any) -> int:
    """Sanitize plain-text runs on ``owner.chain`` in place, including adjacent plain parts."""
    chain = getattr(owner, "chain", None)
    if not isinstance(chain, (list, tuple)) or not chain:
        return 0

    stripped = 0
    drop_indices: set[int] = set()
    index = 0
    length = len(chain)
    while index < length:
        part = chain[index]
        if _is_plain_mergeable(part):
            start = index
            pieces: list[str] = []
            while index < length and _is_plain_mergeable(chain[index]):
                pieces.append(chain[index].text)
                index += 1
            source = "".join(pieces)
            try:
                cleaned = strip_wakeup_companion_protocols(source)
            except Exception:  # noqa: BLE001 - one odd part must not skip the rest
                continue
            if cleaned != source:
                stripped += max(0, len(source) - len(cleaned))
                chain[start].text = cleaned
                for extra_idx in range(start + 1, index):
                    chain[extra_idx].text = ""
                    drop_indices.add(extra_idx)
            continue

        text = getattr(part, "text", None)
        if type(text) is str:
            try:
                cleaned = strip_wakeup_companion_protocols(text)
            except Exception:  # noqa: BLE001 - one odd part must not skip the rest
                index += 1
                continue
            if cleaned != text:
                part.text = cleaned
                stripped += max(0, len(text) - len(cleaned))
        index += 1

    if drop_indices and isinstance(chain, list):
        chain[:] = [part for i, part in enumerate(chain) if i not in drop_indices]
    return stripped


def sanitize_wakeup_llm_response(response: Any) -> int:
    """Sanitize a complete assistant ``LLMResponse`` before host history persistence."""
    if (
        response is None
        or getattr(response, "role", None) != "assistant"
        or getattr(response, "is_chunk", False)
    ):
        return 0
    stripped = 0
    orig_completion = getattr(response, "completion_text", None)
    if type(orig_completion) is str and orig_completion:
        cleaned = strip_wakeup_companion_protocols(orig_completion)
        if cleaned != orig_completion:
            response.completion_text = cleaned
            stripped += max(0, len(orig_completion) - len(cleaned))
    stripped += sanitize_wakeup_result_chain(getattr(response, "result_chain", None))
    return stripped


async def wrap_wakeup_stream(generator: Any):
    """Wrap an async stream of ``MessageChain`` / ``str`` chunks with chunk-safe protocol stripping."""
    floor = StreamingWakeupProtocolFloorFilter()
    async for chunk in generator:
        if getattr(chunk, "type", None) in _CONTROL_TYPES:
            flushed = floor.flush_segment()
            if flushed:
                yield MessageChain(chain=[Plain(flushed)])
            yield chunk
            continue
        if isinstance(chunk, str):
            visible = floor.feed(chunk)
            if visible:
                yield visible
            continue
        chain = getattr(chunk, "chain", None)
        if not isinstance(chain, (list, tuple)):
            flushed = floor.flush_segment()
            if flushed:
                yield MessageChain(chain=[Plain(flushed)])
            yield chunk
            continue
        output: list[Any] = []
        changed = False
        for component in chain:
            if not isinstance(component, Plain):
                flushed = floor.flush_segment()
                if flushed:
                    output.append(Plain(flushed))
                    changed = True
                output.append(component)
                continue
            text = getattr(component, "text", None)
            if not isinstance(text, str):
                output.append(component)
                continue
            visible = floor.feed(text)
            if visible:
                output.append(component if visible == text else Plain(visible))
            if visible != text:
                changed = True
        if output:
            if changed:
                derive = getattr(chunk, "derive", None)
                chunk = derive(output) if callable(derive) else MessageChain(chain=output)
            yield chunk

    trailing = floor.finish()
    if trailing:
        yield MessageChain(chain=[Plain(trailing)])


def install_wakeup_protocol_floor(event: Any) -> bool:
    """Install an idempotent outbound protocol-floor wrapper on wakeup ``event.send*``."""
    if event is None:
        return False
    get_extra = getattr(event, "get_extra", None)
    set_extra = getattr(event, "set_extra", None)
    if not (callable(get_extra) and callable(set_extra)):
        return False
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    if isinstance(get_extra(CORE_REPLY_CONTEXT_EXTRA), dict):
        return False
    existing = get_extra(WAKEUP_PROTOCOL_FLOOR_EXTRA)
    if isinstance(existing, dict) and existing.get("installed"):
        return True

    orig_send_streaming = getattr(event, "send_streaming", None)
    orig_send = getattr(event, "send", None)
    if not callable(orig_send_streaming) and not callable(orig_send):
        return False

    state: dict[str, Any] = {
        "installed": True,
        "original_send_streaming": orig_send_streaming,
        "original_send": orig_send,
        "streaming_wrapper": None,
        "send_wrapper": None,
    }

    if callable(orig_send_streaming):
        async def _guarded_send_streaming(*args: Any, **kwargs: Any) -> Any:
            call_args = list(args)
            call_kwargs = dict(kwargs)
            stream = call_args[0] if call_args else call_kwargs.get("generator")
            if stream is not None and hasattr(stream, "__aiter__"):
                wrapped = wrap_wakeup_stream(stream)
                if call_args:
                    call_args[0] = wrapped
                else:
                    call_kwargs["generator"] = wrapped
            return await orig_send_streaming(*call_args, **call_kwargs)

        state["streaming_wrapper"] = _guarded_send_streaming
        event.send_streaming = _guarded_send_streaming

    if callable(orig_send):
        async def _guarded_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            cleaned, stripped = sanitize_wakeup_message(message)
            if stripped:
                logger.info("[CompanionV2] 唤醒外发底线清理内部标签 chars=%d", stripped)
                if isinstance(cleaned, str) and not cleaned:
                    return None
                orig_chain = getattr(message, "chain", None)
                cleaned_chain = getattr(cleaned, "chain", None)
                if orig_chain and isinstance(cleaned_chain, list) and not cleaned_chain:
                    return None
            return await orig_send(cleaned, *args, **kwargs)

        state["send_wrapper"] = _guarded_send
        event.send = _guarded_send

    set_extra(WAKEUP_PROTOCOL_FLOOR_EXTRA, state)
    return True


__all__ = [
    "WAKEUP_PROTOCOL_FLOOR_EXTRA",
    "install_wakeup_protocol_floor",
    "sanitize_wakeup_llm_response",
    "sanitize_wakeup_message",
    "sanitize_wakeup_result_chain",
    "wrap_wakeup_stream",
]
