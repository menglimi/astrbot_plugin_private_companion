"""Thin AstrBot host adapter applying the universal outbound protocol hard floor.

Closes the AstrBot ``ResultDecorateStage`` streaming bypass where unmanaged and
passthrough events under ``streaming_response=True`` call
``event.send_streaming(...)`` directly before ``@filter.on_decorating_result``
runs, without buffering whole turns or adding streaming latency.
"""

from __future__ import annotations

import logging
from typing import Any

from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.protocol_floor import (
    StreamingProtocolFloorFilter,
    strip_unhandled_companion_protocols,
)

logger = logging.getLogger(__name__)

UNMANAGED_PROTOCOL_FLOOR_EXTRA = "_companion_v2_unmanaged_protocol_floor"
_CONTROL_TYPES = frozenset(("tool_call", "tool_result", "agent_stats", "reasoning", "break"))


def sanitize_message_with_protocol_floor(
    message: Any,
    *,
    allow_split: bool = False,
    allow_voice: bool = False,
    allow_reply_target: bool = False,
) -> tuple[Any, int]:
    """Sanitize a ``MessageChain`` or ``str`` in-place/derived and return ``(cleaned, stripped_chars)``."""
    if isinstance(message, str):
        cleaned = strip_unhandled_companion_protocols(
            message,
            allow_split=allow_split,
            allow_voice=allow_voice,
            allow_reply_target=allow_reply_target,
        )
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
        cleaned = strip_unhandled_companion_protocols(
            source,
            allow_split=allow_split,
            allow_voice=allow_voice,
            allow_reply_target=allow_reply_target,
        )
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


async def wrap_stream_with_protocol_floor(
    generator: Any,
    *,
    allow_split: bool = False,
    allow_voice: bool = False,
    allow_reply_target: bool = False,
):
    """Wrap an async stream of ``MessageChain`` / ``str`` chunks with chunk-safe protocol stripping."""
    floor = StreamingProtocolFloorFilter(
        allow_split=allow_split,
        allow_voice=allow_voice,
        allow_reply_target=allow_reply_target,
    )
    string_stream = False
    async for chunk in generator:
        if getattr(chunk, "type", None) in _CONTROL_TYPES:
            flushed = floor.flush_segment()
            if flushed:
                yield flushed if string_stream else MessageChain(chain=[Plain(flushed)])
            yield chunk
            continue
        if isinstance(chunk, str):
            string_stream = True
            visible = floor.feed(chunk)
            if visible:
                yield visible
            continue
        chain = getattr(chunk, "chain", None)
        if not isinstance(chain, (list, tuple)):
            flushed = floor.flush_segment()
            if flushed:
                yield flushed if string_stream else MessageChain(chain=[Plain(flushed)])
            yield chunk
            continue
        string_stream = False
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
        yield trailing if string_stream else MessageChain(chain=[Plain(trailing)])


def install_unmanaged_protocol_floor(
    event: Any,
    *,
    allow_split: bool = False,
    allow_voice: bool = False,
    allow_reply_target: bool = False,
) -> bool:
    """Install an idempotent lightweight protocol-floor wrapper on unmanaged ``event.send*``.

    Safe to call from ``receive_companion_message``, ``on_waiting_llm_request``,
    and ``on_llm_request``. Does nothing when ``CORE_REPLY_CONTEXT_EXTRA`` is
    already active (managed turns own their own streaming/delivery wrappers).
    """
    if event is None:
        return False
    get_extra = getattr(event, "get_extra", None)
    set_extra = getattr(event, "set_extra", None)
    if not (callable(get_extra) and callable(set_extra)):
        return False
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    if isinstance(get_extra(CORE_REPLY_CONTEXT_EXTRA), dict):
        return False
    existing = get_extra(UNMANAGED_PROTOCOL_FLOOR_EXTRA)
    if isinstance(existing, dict) and existing.get("installed"):
        return True

    orig_send_streaming = getattr(event, "send_streaming", None)
    orig_send = getattr(event, "send", None)
    if not callable(orig_send_streaming) and not callable(orig_send):
        return False

    state: dict[str, Any] = {
        "installed": True,
        "allow_split": bool(allow_split),
        "allow_voice": bool(allow_voice),
        "allow_reply_target": bool(allow_reply_target),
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
                wrapped = wrap_stream_with_protocol_floor(
                    stream,
                    allow_split=state["allow_split"],
                    allow_voice=state["allow_voice"],
                    allow_reply_target=state["allow_reply_target"],
                )
                if call_args:
                    call_args[0] = wrapped
                else:
                    call_kwargs["generator"] = wrapped
            return await orig_send_streaming(*call_args, **call_kwargs)

        state["streaming_wrapper"] = _guarded_send_streaming
        event.send_streaming = _guarded_send_streaming

    if callable(orig_send):
        async def _guarded_send(message: Any, *args: Any, **kwargs: Any) -> Any:
            cleaned, stripped = sanitize_message_with_protocol_floor(
                message,
                allow_split=state["allow_split"],
                allow_voice=state["allow_voice"],
                allow_reply_target=state["allow_reply_target"],
            )
            if stripped:
                logger.info("[CompanionV2] 非接管外发底线清理内部标签 chars=%d", stripped)
            return await orig_send(cleaned, *args, **kwargs)

        state["send_wrapper"] = _guarded_send
        event.send = _guarded_send

    set_extra(UNMANAGED_PROTOCOL_FLOOR_EXTRA, state)
    return True


def restore_unmanaged_protocol_floor(event: Any) -> None:
    """Restore original ``event.send*`` if an unmanaged protocol floor was previously installed.

    Called before ``prepare_core_reply_event`` captures original methods so a
    turn promoted to managed delivery never double-wraps ``event.send*``.
    """
    if event is None:
        return
    get_extra = getattr(event, "get_extra", None)
    set_extra = getattr(event, "set_extra", None)
    if not callable(get_extra):
        return
    state = get_extra(UNMANAGED_PROTOCOL_FLOOR_EXTRA)
    if not isinstance(state, dict) or not state.get("installed"):
        return
    if (state.get("streaming_wrapper") is not None
            and getattr(event, "send_streaming", None) is state["streaming_wrapper"]
            and callable(state.get("original_send_streaming"))):
        event.send_streaming = state["original_send_streaming"]
    if (state.get("send_wrapper") is not None
            and getattr(event, "send", None) is state["send_wrapper"]
            and callable(state.get("original_send"))):
        event.send = state["original_send"]
    state["installed"] = False
    if callable(set_extra):
        set_extra(UNMANAGED_PROTOCOL_FLOOR_EXTRA, None)


__all__ = [
    "UNMANAGED_PROTOCOL_FLOOR_EXTRA",
    "install_unmanaged_protocol_floor",
    "restore_unmanaged_protocol_floor",
    "sanitize_message_with_protocol_floor",
    "wrap_stream_with_protocol_floor",
]
