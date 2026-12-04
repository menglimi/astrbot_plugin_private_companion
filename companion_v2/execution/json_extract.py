"""Shared bounded JSON object extraction using ``json.JSONDecoder.raw_decode``.

Provides a strict-first parser with a guarded salvage fallback for LLM relays
that wrap JSON objects in leading/trailing prose or Markdown fences.

Security and correctness invariants:
- Priority 1 is strict parsing (exact JSON or a single whole-string fence) with
  zero duplicate keys and zero non-finite constants (``NaN``/``Infinity``).
- Priority 2 (salvage) only runs after strict parsing fails with
  ``json.JSONDecodeError`` — never on duplicate keys or non-finite numbers.
- Salvage requires **exactly one** balanced top-level JSON object across the
  entire response (anti-injection and anti-partial-retry guard).
- Surrounding non-JSON prose is bounded by ``max_prose_chars`` (default 2048).
- The salvaged JSON substring is re-verified with ``strict_json()``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any


MAX_SALVAGE_PROSE_CHARS = 2048
MAX_SALVAGE_DECODE_ATTEMPTS = 256

_WHOLE_CODE_FENCE = re.compile(
    r"\A```[A-Za-z0-9_+.-]*[ \t]*\r?\n?(.*?)\r?\n?```[ \t]*\Z",
    re.S,
)
_INLINE_CODE_FENCE = re.compile(
    r"```([A-Za-z0-9_+.-]*)[ \t]*\r?\n(.*?)\r?\n?```",
    re.S,
)


@dataclass(frozen=True)
class JsonExtractResult:
    """Result of strict or salvaged JSON extraction."""

    value: Any
    json_text: str
    parse_state: str  # "strict" | "salvaged"
    prose_chars: int = 0


def _unique_object_pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _reject_nonfinite(_token: str) -> Any:
    raise ValueError("nonfinite JSON number")


def strict_json(text: str) -> Any:
    """Parse JSON strictly, rejecting duplicate keys and non-finite numbers."""
    return json.loads(
        text,
        object_pairs_hook=_unique_object_pairs,
        parse_constant=_reject_nonfinite,
    )


def unwrap_code_fence(text: str) -> str:
    """Strip exactly one Markdown fence that wraps the entire response."""
    if not isinstance(text, str):
        return text
    match = _WHOLE_CODE_FENCE.match(text.strip())
    return match.group(1).strip() if match is not None else text


def _scan_top_level_objects(
    text: str,
    decoder: json.JSONDecoder,
    *,
    budget: list[int],
) -> list[tuple[int, int, str, dict[str, Any]]]:
    """Find balanced top-level JSON objects in ``text`` without descending into nested objects."""
    found: list[tuple[int, int, str, dict[str, Any]]] = []
    pos = 0
    length = len(text)
    while pos < length:
        start = text.find("{", pos)
        if start < 0:
            break
        if budget[0] <= 0:
            raise ValueError("JSON extraction exceeded attempt budget")
        budget[0] -= 1
        try:
            parsed, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        # Non-JSONDecodeError ValueError (duplicate key, non-finite constant)
        # intentionally propagates immediately rather than descending inward.
        if type(parsed) is dict:
            found.append((start, end, text[start:end], parsed))
            pos = end
        else:
            pos = max(end, start + 1)
    return found


def extract_unique_json_object(
    raw_text: str,
    *,
    max_prose_chars: int = MAX_SALVAGE_PROSE_CHARS,
    max_attempts: int = MAX_SALVAGE_DECODE_ATTEMPTS,
) -> JsonExtractResult:
    """Parse strict JSON first; on syntax mismatch salvage one unique JSON object.

    Raises ``json.JSONDecodeError`` or ``ValueError`` when the text does not
    contain a valid, unique, strictly-valid JSON object within the prose budget.
    """
    if not isinstance(raw_text, str):
        raise ValueError("JSON input must be a string")
    if type(max_prose_chars) is not int or max_prose_chars < 0:
        raise ValueError("max_prose_chars must be a non-negative integer")
    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")

    # Priority 1: strict whole-text or whole-fence JSON (zero extra overhead).
    unwrapped = unwrap_code_fence(raw_text)
    try:
        value = strict_json(unwrapped)
    except json.JSONDecodeError as strict_error:
        original_error = strict_error
    else:
        return JsonExtractResult(
            value=value,
            json_text=unwrapped,
            parse_state="strict",
            prose_chars=0,
        )

    # Priority 2: bounded unique-object salvage.
    decoder = json.JSONDecoder(
        object_pairs_hook=_unique_object_pairs,
        parse_constant=_reject_nonfinite,
    )
    budget = [max_attempts]
    fence_matches = list(_INLINE_CODE_FENCE.finditer(raw_text))

    candidates: list[tuple[str, int]] = []
    if fence_matches:
        outside_parts: list[str] = []
        cursor = 0
        for match in fence_matches:
            outside_parts.append(raw_text[cursor:match.start()])
            cursor = match.end()
        outside_parts.append(raw_text[cursor:])
        outside_text = "\n".join(outside_parts)
        outside_prose_len = sum(len(part.strip()) for part in outside_parts if part.strip())

        for match in fence_matches:
            inner = match.group(2)
            for start, end, snippet, _parsed in _scan_top_level_objects(inner, decoder, budget=budget):
                inner_extra = len(inner[:start].strip()) + len(inner[end:].strip())
                candidates.append((snippet, outside_prose_len + inner_extra))

        # Anti-injection guard: also scan outside fences so a second JSON
        # object outside the fence is never silently ignored.
        for start, end, snippet, _parsed in _scan_top_level_objects(outside_text, decoder, budget=budget):
            fenced_prose_len = sum(len(m.group(2).strip()) for m in fence_matches if m.group(2).strip())
            outside_extra = len(outside_text[:start].strip()) + len(outside_text[end:].strip())
            candidates.append((snippet, fenced_prose_len + outside_extra))
    else:
        for start, end, snippet, _parsed in _scan_top_level_objects(raw_text, decoder, budget=budget):
            prose_len = len(raw_text[:start].strip()) + len(raw_text[end:].strip())
            candidates.append((snippet, prose_len))

    if not candidates:
        raise original_error
    if len(candidates) != 1:
        raise ValueError("multiple top-level JSON objects found in response")

    json_text, prose_chars = candidates[0]
    if prose_chars > max_prose_chars:
        raise ValueError("surrounding prose exceeds salvage limit")

    # Re-validate extracted substring with strict_json for defense in depth.
    validated = strict_json(json_text)
    if type(validated) is not dict:
        raise ValueError("salvaged JSON value must be an object")

    return JsonExtractResult(
        value=validated,
        json_text=json_text,
        parse_state="salvaged",
        prose_chars=prose_chars,
    )


__all__ = [
    "JsonExtractResult",
    "MAX_SALVAGE_DECODE_ATTEMPTS",
    "MAX_SALVAGE_PROSE_CHARS",
    "extract_unique_json_object",
    "strict_json",
    "unwrap_code_fence",
]
