"""Pure-domain synthetic ``begin_dialogs`` isolation utilities.

Ensures AstrBot persona ``begin_dialogs`` (few-shot style examples) are tagged
as synthetic from the source and stripped cleanly before any real-history
consumer (proactive planning/composition, state maintenance, cadence, or
long-term memory) reads conversation history.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from companion_v2.proactive.cache_sharing import (
    BEGIN_DIALOGS_BOUNDARY_USER_CONTENT,
    is_begin_dialogs_boundary_message,
    sanitize_begin_dialog_content,
)


SYNTHETIC_BEGIN_DIALOG_ATTR = "_is_begin_dialog"
SYNTHETIC_SOURCE_ATTR = "_synthetic_source"
SYNTHETIC_SOURCE_BEGIN_DIALOGS = "begin_dialogs"


def _field(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _message_role(message: Any) -> str:
    return str(_field(message, "role") or "").strip().lower()


def _message_plain_text(message: Any) -> str:
    content = _field(message, "content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                if part.strip():
                    parts.append(part.strip())
            elif isinstance(part, Mapping):
                if part.get("type") in ("text", "input_text", "output_text", None):
                    txt = part.get("text")
                    if isinstance(txt, str) and txt.strip():
                        parts.append(txt.strip())
            else:
                txt = getattr(part, "text", None)
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt.strip())
        return "\n".join(parts).strip()
    return ""


def _normalized_pair(role: str, text: str) -> tuple[str, str]:
    cleaned = sanitize_begin_dialog_content(text, preserve_split_marker=True).strip()
    return role.strip().lower(), " ".join(cleaned.split())


def is_synthetic_begin_dialog_message(
    message: Any,
    *,
    prev_message: Any = None,
) -> bool:
    """Return True when *message* carries synthetic ``begin_dialogs`` or boundary marks."""
    role = _message_role(message)
    if role not in ("user", "assistant"):
        return False
    if _field(message, "tool_calls") or _field(message, "function_call"):
        return False
    if _field(message, "_pc_compaction_summary", False):
        return False
    if _field(message, SYNTHETIC_BEGIN_DIALOG_ATTR, False):
        return True
    if _field(message, SYNTHETIC_SOURCE_ATTR) == SYNTHETIC_SOURCE_BEGIN_DIALOGS:
        return True
    if is_begin_dialogs_boundary_message(message, prev_message=prev_message):
        return True
    if _field(message, "_no_save", False):
        content = _field(message, "content")
        if not isinstance(content, str):
            return False
        if _field(message, "_turn_continuation", False):
            return content == BEGIN_DIALOGS_BOUNDARY_USER_CONTENT
        return True
    return False


def _matches_known_examples_prefix(
    messages: Sequence[Any],
    start: int,
    known_examples: Sequence[tuple[str, str]],
) -> int:
    """Return length of untagged leading messages matching *known_examples*, or 0."""
    if not known_examples:
        return 0
    normalized_examples = [
        _normalized_pair(role, text)
        for role, text in known_examples
        if isinstance(role, str) and isinstance(text, str) and text.strip()
    ]
    if not normalized_examples or start + len(normalized_examples) > len(messages):
        return 0
    for offset, expected in enumerate(normalized_examples):
        msg = messages[start + offset]
        if _field(msg, "tool_calls") or _field(msg, "function_call"):
            return 0
        actual = _normalized_pair(_message_role(msg), _message_plain_text(msg))
        if actual != expected:
            return 0
    end = start + len(normalized_examples)
    prev_msg = messages[end - 1] if end > start else None
    while end < len(messages) and is_begin_dialogs_boundary_message(messages[end], prev_message=prev_msg):
        prev_msg = messages[end]
        end += 1
    return end - start


def leading_begin_dialogs_end(
    messages: Sequence[Any],
    *,
    start: int = 0,
    known_examples: Sequence[tuple[str, str]] = (),
) -> int:
    """Return exclusive index after all leading synthetic ``begin_dialogs`` and boundaries."""
    total = len(messages)
    idx = max(0, int(start))
    prev_msg: Any = messages[idx - 1] if idx > 0 else None
    while idx < total:
        msg = messages[idx]
        if is_synthetic_begin_dialog_message(msg, prev_message=prev_msg):
            prev_msg = msg
            idx += 1
            continue
        break
    if idx == max(0, int(start)) and known_examples:
        matched = _matches_known_examples_prefix(messages, idx, known_examples)
        if matched > 0:
            idx += matched
    return idx


def _mark_copy(message: Any) -> Any:
    if isinstance(message, Mapping):
        # Plain dict wire payloads are stripped only for ``_no_save`` /
        # ``_turn_continuation`` by stock AstrBot providers; avoid introducing
        # non-standard private keys onto dict payloads.
        if message.get("_no_save") is True:
            return message
        copied = dict(message)
        copied["_no_save"] = True
        return copied
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        try:
            cloned = model_copy()
        except Exception:
            cloned = message
    else:
        cloned = message
    try:
        setattr(cloned, "_no_save", True)
        setattr(cloned, SYNTHETIC_BEGIN_DIALOG_ATTR, True)
        setattr(cloned, SYNTHETIC_SOURCE_ATTR, SYNTHETIC_SOURCE_BEGIN_DIALOGS)
    except Exception:
        pass
    return cloned


def tag_synthetic_begin_dialogs(
    messages: Sequence[Any],
    *,
    start: int = 0,
    known_examples: Sequence[tuple[str, str]] = (),
) -> tuple[list[Any], int]:
    """Copy-on-write tag leading ``begin_dialogs`` messages with synthetic markers.

    Returns ``(projected_messages, tagged_count)``. Never mutates the caller's list
    or dict elements in place.
    """
    end = leading_begin_dialogs_end(messages, start=start, known_examples=known_examples)
    if end <= start:
        return list(messages), 0
    out = list(messages)
    tagged = 0
    for idx in range(start, end):
        marked = _mark_copy(out[idx])
        if marked is not out[idx]:
            tagged += 1
            out[idx] = marked
    return out, tagged


def strip_synthetic_begin_dialogs(
    messages: Sequence[Any],
    *,
    known_examples: Sequence[tuple[str, str]] = (),
) -> list[Any]:
    """Filter out all synthetic ``begin_dialogs`` and boundary messages from *messages*."""
    if not messages:
        return []
    leading_end = leading_begin_dialogs_end(messages, start=0, known_examples=known_examples)
    out: list[Any] = []
    prev_msg: Any = messages[leading_end - 1] if leading_end > 0 else None
    for idx in range(leading_end, len(messages)):
        msg = messages[idx]
        if is_synthetic_begin_dialog_message(msg, prev_message=prev_msg):
            prev_msg = msg
            continue
        out.append(msg)
        prev_msg = msg
    return out


__all__ = [
    "SYNTHETIC_BEGIN_DIALOG_ATTR",
    "SYNTHETIC_SOURCE_ATTR",
    "SYNTHETIC_SOURCE_BEGIN_DIALOGS",
    "is_synthetic_begin_dialog_message",
    "leading_begin_dialogs_end",
    "strip_synthetic_begin_dialogs",
    "tag_synthetic_begin_dialogs",
]
