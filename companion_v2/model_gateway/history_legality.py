"""Pure-domain cross-provider conversation history legality sanitizer.

Protects outbound wire projections against HTTP 400 ``BadRequestError`` loops
caused when a conversation falls back across heterogeneous providers (for
example Gemini native multi-image tool turns persisted and replayed back into
an OpenAI-compatible Chat Completions endpoint):

1. Relocates synthetic ``_turn_continuation`` ``user`` messages (such as
   tool-image follow-up messages appended mid-tool-loop) strictly *after* all
   ``tool`` messages belonging to the preceding ``assistant(tool_calls)`` turn.
2. Strips malformed/empty ``tool_calls`` entries and delegates pairing repair
   to :func:`companion_v2.conversation.history_legality.repair_tool_call_pairing`
   so every ``assistant(tool_calls)`` is immediately answered by exact matching
   ``tool`` messages and zero orphaned ``tool`` messages remain.
3. Normalizes illegal empty ``content`` values on non-tool messages and folds
   consecutive pure-text ``assistant`` messages (never touching messages that
   carry ``tool_calls``) so cross-provider alternation remains strictly valid.

This module has zero AstrBot or host dependencies and never mutates caller
messages in place.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import copy as shallow_copy
from dataclasses import dataclass
from typing import Any

from companion_v2.conversation.history_legality import (
    MISSING_TOOL_RESULT_TEXT,
    repair_tool_call_pairing,
)


EMPTY_CONTENT_PLACEHOLDER = "..."


@dataclass(frozen=True)
class CrossProviderHistoryReport:
    """Structured summary of cross-provider wire-history normalizations."""

    reordered_continuations: int = 0
    filled_tool_results: int = 0
    dropped_isolated_tools: int = 0
    merged_consecutive_assistants: int = 0
    sanitized_empty_contents: int = 0
    stripped_malformed_tool_calls: int = 0
    stripped_empty_tool_calls: int = 0

    @property
    def changed(self) -> bool:
        return bool(
            self.reordered_continuations
            or self.filled_tool_results
            or self.dropped_isolated_tools
            or self.merged_consecutive_assistants
            or self.sanitized_empty_contents
            or self.stripped_malformed_tool_calls
            or self.stripped_empty_tool_calls
        )


def _field(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _role(item: Any) -> str:
    return str(_field(item, "role", "") or "")


def _is_continuation(item: Any) -> bool:
    return bool(_field(item, "_turn_continuation", False))


def _valid_call_id(call: Any) -> str:
    identifier = _field(call, "id")
    if not isinstance(identifier, str) or not identifier.strip():
        return ""
    fn = _field(call, "function")
    if fn is not None:
        fn_name = _field(fn, "name")
        if not isinstance(fn_name, str) or not fn_name.strip():
            return ""
    return identifier


def _valid_tool_calls(item: Any) -> tuple[list[Any], int]:
    raw = _field(item, "tool_calls")
    if not raw:
        return [], 0
    kept = []
    dropped = 0
    seen: set[str] = set()
    for call in raw:
        cid = _valid_call_id(call)
        if not cid or cid in seen:
            dropped += 1
            continue
        seen.add(cid)
        kept.append(call)
    return kept, dropped


def _copy_message(item: Any, **updates: Any) -> Any:
    if isinstance(item, Mapping):
        copied = dict(item)
        for key, value in updates.items():
            if key == "tool_calls" and value is None:
                copied.pop(key, None)
            else:
                copied[key] = value
        return copied
    model_copy = getattr(item, "model_copy", None)
    if callable(model_copy):
        try:
            copied = model_copy(update=updates)
            src_priv = getattr(item, "__pydantic_private__", None)
            dst_priv = getattr(copied, "__pydantic_private__", None)
            if isinstance(src_priv, dict) and isinstance(dst_priv, dict):
                dst_priv.update(src_priv)
            return copied
        except Exception:
            pass
    copied = shallow_copy(item)
    for key, value in updates.items():
        try:
            setattr(copied, key, value)
        except Exception:
            pass
    return copied


def _extract_plain_text(content: Any) -> str | None:
    """Return plain string text iff *content* is pure text (no multimodal parts)."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for part in content:
            ptype = _field(part, "type", "")
            if ptype == "text":
                text = _field(part, "text")
                if isinstance(text, str):
                    pieces.append(text)
            else:
                return None
        return "".join(pieces)
    return None


def _is_content_empty(content: Any) -> bool:
    if content is None:
        return True
    if isinstance(content, str):
        return not content.strip()
    if isinstance(content, list):
        if not content:
            return True
        for part in content:
            ptype = _field(part, "type", "")
            if ptype == "text":
                text = _field(part, "text")
                if isinstance(text, str) and text.strip():
                    return False
            else:
                # Non-text multimodal part (image/audio/video/etc.) counts as non-empty.
                return False
        return True
    return False


def _relocate_interleaved_continuations(messages: list[Any]) -> tuple[list[Any], int]:
    """Move synthetic ``_turn_continuation`` user messages out of ``assistant -> tool*`` groups."""
    out: list[Any] = []
    reordered = 0
    index = 0
    total = len(messages)
    while index < total:
        msg = messages[index]
        if _role(msg) == "assistant":
            calls, _ = _valid_tool_calls(msg)
            call_ids = {_valid_call_id(c) for c in calls if _valid_call_id(c)}
            if call_ids:
                out.append(msg)
                index += 1
                deferred_continuations: list[Any] = []
                tool_msgs: list[Any] = []
                seen_ids: set[str] = set()
                saw_tool_after_deferred = False
                scan = index
                while scan < total:
                    nxt = messages[scan]
                    nxt_role = _role(nxt)
                    if nxt_role == "tool":
                        tid = _field(nxt, "tool_call_id")
                        if tid in call_ids and tid not in seen_ids:
                            tool_msgs.append(nxt)
                            seen_ids.add(tid)
                            if deferred_continuations:
                                saw_tool_after_deferred = True
                            scan += 1
                            continue
                        # Duplicate/stray tool message inside the same group: let pairing repair drop it.
                        if not deferred_continuations:
                            tool_msgs.append(nxt)
                            scan += 1
                            continue
                        break
                    if nxt_role == "user" and _is_continuation(nxt) and len(seen_ids) < len(call_ids):
                        deferred_continuations.append(nxt)
                        scan += 1
                        continue
                    break
                if deferred_continuations and saw_tool_after_deferred:
                    # Only count as reordered when at least one tool message actually followed a deferred continuation.
                    out.extend(tool_msgs)
                    out.extend(deferred_continuations)
                    reordered += len(deferred_continuations)
                    index = scan
                    continue
                # Nothing actually interleaved with later tool responses; preserve exact original order.
                out.extend(messages[index:scan])
                index = scan
                continue
        out.append(msg)
        index += 1
    return out, reordered


def _merge_secondary_fields(target: Any, source: Any) -> dict[str, Any]:
    """Preserve non-conflicting secondary fields (e.g. reasoning_content) from an absorbed message."""
    extras: dict[str, Any] = {}
    if isinstance(source, Mapping):
        for key, value in source.items():
            if key in ("role", "content", "tool_calls") or value is None:
                continue
            existing = _field(target, key)
            if existing is None or existing == "":
                extras[key] = value
    else:
        src_dict = getattr(source, "__dict__", None)
        if isinstance(src_dict, Mapping):
            for key, value in src_dict.items():
                if key.startswith("_") or key in ("role", "content", "tool_calls") or value is None:
                    continue
                existing = _field(target, key)
                if existing is None or existing == "":
                    extras[key] = value
    return extras


def sanitize_cross_provider_history(
    messages: list[Any],
    *,
    placeholder: str = MISSING_TOOL_RESULT_TEXT,
    factory: Callable[[str, str], Any] | None = None,
) -> tuple[list[Any], CrossProviderHistoryReport]:
    """Return a copy-on-write sanitized message list safe across OpenAI/Gemini/Anthropic."""
    if not messages:
        return [], CrossProviderHistoryReport()

    stripped_calls = 0
    stripped_empty_calls = 0
    cleaned: list[Any] = []
    for msg in messages:
        if _role(msg) == "assistant":
            raw_calls = _field(msg, "tool_calls")
            if raw_calls is not None:
                valid_calls, dropped = _valid_tool_calls(msg)
                is_empty_list = isinstance(raw_calls, list) and not raw_calls
                if dropped or is_empty_list:
                    stripped_calls += dropped
                    if is_empty_list:
                        stripped_empty_calls += 1
                    msg = _copy_message(msg, tool_calls=valid_calls if valid_calls else None)
        cleaned.append(msg)

    relocated, reordered_continuations = _relocate_interleaved_continuations(cleaned)

    pairing_copy = list(relocated)
    pairing_report = repair_tool_call_pairing(
        pairing_copy,
        placeholder=placeholder,
        factory=factory,
    )

    merged: list[Any] = []
    merged_placeholder_flags: list[bool] = []
    merged_assistants = 0
    sanitized_empty = 0
    for msg in pairing_copy:
        role = _role(msg)
        has_tool_calls = bool(_field(msg, "tool_calls"))
        if role == "assistant" and not has_tool_calls:
            content = _field(msg, "content")
            is_empty = _is_content_empty(content)
            if merged and _role(merged[-1]) == "assistant" and not _field(merged[-1], "tool_calls"):
                prev_text = _extract_plain_text(_field(merged[-1], "content"))
                curr_text = "" if is_empty else _extract_plain_text(content)
                if prev_text is not None and curr_text is not None:
                    if is_empty:
                        joined = EMPTY_CONTENT_PLACEHOLDER if merged_placeholder_flags[-1] else (prev_text.strip() or EMPTY_CONTENT_PLACEHOLDER)
                    elif merged_placeholder_flags[-1]:
                        joined = curr_text.strip() or EMPTY_CONTENT_PLACEHOLDER
                        if joined != EMPTY_CONTENT_PLACEHOLDER:
                            merged_placeholder_flags[-1] = False
                            sanitized_empty = max(0, sanitized_empty - 1)
                    else:
                        joined = (
                            "\n\n".join(part for part in (prev_text.strip(), curr_text.strip()) if part)
                            or EMPTY_CONTENT_PLACEHOLDER
                        )
                    updates = _merge_secondary_fields(merged[-1], msg)
                    updates["content"] = joined
                    merged[-1] = _copy_message(merged[-1], **updates)
                    merged_assistants += 1
                    continue
            if is_empty:
                sanitized_empty += 1
                msg = _copy_message(msg, content=EMPTY_CONTENT_PLACEHOLDER)
                merged.append(msg)
                merged_placeholder_flags.append(True)
                continue
        elif role == "user" and _is_content_empty(_field(msg, "content")):
            sanitized_empty += 1
            msg = _copy_message(msg, content=EMPTY_CONTENT_PLACEHOLDER)
            merged.append(msg)
            merged_placeholder_flags.append(True)
            continue
        merged.append(msg)
        merged_placeholder_flags.append(False)

    report = CrossProviderHistoryReport(
        reordered_continuations=reordered_continuations,
        filled_tool_results=pairing_report.filled,
        dropped_isolated_tools=pairing_report.dropped_isolated_tool_messages,
        merged_consecutive_assistants=merged_assistants,
        sanitized_empty_contents=sanitized_empty,
        stripped_malformed_tool_calls=stripped_calls,
        stripped_empty_tool_calls=stripped_empty_calls,
    )
    return merged, report


__all__ = [
    "CrossProviderHistoryReport",
    "EMPTY_CONTENT_PLACEHOLDER",
    "MISSING_TOOL_RESULT_TEXT",
    "sanitize_cross_provider_history",
]
