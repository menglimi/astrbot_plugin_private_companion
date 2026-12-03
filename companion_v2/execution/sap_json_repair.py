"""Pure-Python BAML-inspired Schema-Aligned Parsing (SAP) tolerant JSON repair.

Recovers structured JSON payloads from imperfect LLM outputs with zero
third-party dependencies and zero host imports:
- Strips ``<think>...</think>`` reasoning blocks, Markdown code fences (including
  unclosed fences cut off by ``max_tokens``), and surrounding prose/chatter.
- Extracts all candidate JSON object/array spans cleanly while respecting string
  literals and escapes, including truncated spans missing closing quotes/brackets.
- Repairs common LLM JSON flaws via a deterministic character-level state machine:
  trailing commas, single-quoted keys/strings (preserving apostrophes inside
  double-quoted strings such as ``"don't"``), unquoted identifier keys,
  unambiguous unescaped inner double quotes, raw control characters inside
  strings, Python/JS literals (``True``/``False``/``None``/``undefined``),
  JS comments outside strings, and truncated tails (open strings, dangling
  keys/colons/commas, unclosed ``}`` / ``]``).
- Provides light schema-aligned coercion (e.g. ``"true"``/``"false"`` -> ``bool``,
  numeric strings -> ``int``/``float`` when a schema hint requests those types),
  candidate scoring to pick the best schema-conforming dict when multiple JSON
  objects appear in prose, and concise bounded validation feedback formatting.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import math
import re
from typing import Any


MAX_SAP_INPUT_CHARS = 262_144
MAX_SAP_CANDIDATES = 64
MAX_SAP_NESTING_DEPTH = 64
MAX_VALIDATION_FEEDBACK_CHARS = 400

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CLOSED_FENCE_RE = re.compile(r"```(?:json|json5|jsonc|javascript|js)?[ \t]*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)
_OPEN_FENCE_RE = re.compile(r"```(?:json|json5|jsonc|javascript|js)?[ \t]*\r?\n(.*)$", re.DOTALL | re.IGNORECASE)
_INT_STR_RE = re.compile(r"\A[+-]?\d+\Z")
_NUM_STR_RE = re.compile(r"\A[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z")
_IDENT_START_RE = re.compile(r"[A-Za-z_$]")
_IDENT_CHAR_RE = re.compile(r"[A-Za-z0-9_$-]")
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_VALID_ESCAPES = frozenset('"\\/bfnrtu')
_WHITESPACE = frozenset(" \t\r\n")
_VALUE_START_CHARS = frozenset('"{[-0123456789\'tfnTFNu')
_LITERAL_MAP = {
    "True": "true",
    "False": "false",
    "None": "null",
    "undefined": "null",
}
_NONFINITE_TOKENS = frozenset(("NaN", "Infinity", "-Infinity", "+Infinity"))


@dataclass(frozen=True)
class SapParseResult:
    """Outcome of a tolerant schema-aligned JSON parse attempt."""

    ok: bool
    value: Any = None
    repaired: bool = False
    repairs: tuple[str, ...] = ()
    validation_errors: tuple[str, ...] = ()
    error: str = ""
    raw_span: str = ""
    schema_score: float = 0.0
    truncated: bool = False


def _unique_object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, val in pairs:
        if key in result:
            raise ValueError("duplicate result key")
        result[key] = val
    return result


def _reject_nonfinite(_token: str) -> Any:
    raise ValueError("invalid number")


def _strict_loads(text: str, *, reject_duplicate_keys: bool, reject_nonfinite: bool) -> Any:
    kwargs: dict[str, Any] = {}
    if reject_duplicate_keys:
        kwargs["object_pairs_hook"] = _unique_object_pairs
    if reject_nonfinite:
        kwargs["parse_constant"] = _reject_nonfinite
    return json.loads(text, **kwargs)


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in _WHITESPACE:
        pos += 1
    return pos


def _skip_ws_and_comments(text: str, pos: int) -> int:
    n = len(text)
    while pos < n:
        ch = text[pos]
        if ch in _WHITESPACE:
            pos += 1
            continue
        if ch == "/" and pos + 1 < n:
            nxt = text[pos + 1]
            if nxt == "/":
                nl = text.find("\n", pos + 2)
                pos = n if nl < 0 else nl + 1
                continue
            if nxt == "*":
                end = text.find("*/", pos + 2)
                pos = n if end < 0 else end + 2
                continue
        break
    return pos


def _looks_like_object_key_start(text: str, pos: int) -> bool:
    """Return True if ``text[pos:]`` plausibly begins a JSON object key + colon (or closing ``}``)."""
    pos = _skip_ws_and_comments(text, pos)
    n = len(text)
    if pos >= n:
        return True
    ch = text[pos]
    if ch == "}":
        return True
    if ch in ('"', "'"):
        quote = ch
        i = pos + 1
        while i < n:
            c = text[i]
            if c == "\\":
                i += 2
                continue
            if c == quote:
                after = _skip_ws_and_comments(text, i + 1)
                if after >= n:
                    # Truncated right after closing key quote (missing ':')
                    return True
                return text[after] == ":"
            if c in "\r\n":
                return False
            i += 1
        # Reached EOF before closing quote -> truncated object key at EOF
        return True
    if _IDENT_START_RE.match(ch):
        i = pos + 1
        while i < n and _IDENT_CHAR_RE.match(text[i]):
            i += 1
        after = _skip_ws_and_comments(text, i)
        if after >= n:
            return True
        return text[after] == ":"
    return False


def _is_closing_double_quote(text: str, quote_pos: int, *, in_key: bool, container_kind: str | None) -> bool:
    """Heuristically decide whether ``text[quote_pos] == '"'`` closes the current string.

    Only invoked during fallback repair (never on valid strict JSON).
    """
    n = len(text)
    after = _skip_ws_and_comments(text, quote_pos + 1)
    if after >= n:
        return True
    nxt = text[after]
    if in_key:
        return nxt == ":"
    if nxt in ("}", "]"):
        return True
    if nxt == ",":
        if container_kind == "{":
            return _looks_like_object_key_start(text, after + 1)
        if container_kind == "[":
            elem_pos = _skip_ws_and_comments(text, after + 1)
            if elem_pos >= n:
                return True
            elem_ch = text[elem_pos]
            if elem_ch == "]":
                return True
            if elem_ch in ('"', "'", "{", "[", "-"):
                return True
            if elem_ch.isdigit():
                return True
            for kw in ("true", "false", "null", "True", "False", "None", "undefined"):
                if text.startswith(kw, elem_pos):
                    end_kw = elem_pos + len(kw)
                    if end_kw >= n or not (text[end_kw].isalnum() or text[end_kw] == "_"):
                        return True
            return False
        return True
    return False


def _is_closing_single_quote(text: str, quote_pos: int, *, in_key: bool, container_kind: str | None) -> bool:
    """Decide whether ``text[quote_pos] == "'"`` closes a single-quoted JSON string."""
    n = len(text)
    after = _skip_ws_and_comments(text, quote_pos + 1)
    if after >= n:
        return True
    nxt = text[after]
    if in_key:
        return nxt == ":"
    if nxt in ("}", "]"):
        return True
    if nxt == ",":
        if container_kind == "{":
            return _looks_like_object_key_start(text, after + 1)
        return True
    return False


def _escape_char_for_json_string(ch: str) -> str:
    if ch == "\n":
        return "\\n"
    if ch == "\r":
        return "\\r"
    if ch == "\t":
        return "\\t"
    if ord(ch) < 0x20:
        return f"\\u{ord(ch):04x}"
    return ch


def repair_json_text(
    raw: str,
    *,
    allow_truncation_repair: bool = True,
) -> tuple[str, tuple[str, ...], bool]:
    """Repair common LLM JSON flaws deterministically without third-party dependencies.

    Returns ``(repaired_text, repair_tags, was_truncated)``.
    """
    text = raw.strip()
    if not text:
        return "", (), False

    out: list[str] = []
    repairs: list[str] = []
    seen_repairs: set[str] = set()

    def mark(tag: str) -> None:
        if tag not in seen_repairs:
            seen_repairs.add(tag)
            repairs.append(tag)

    # Stack entries: [kind ('{' or '['), expect_state]
    # Object expect_state: 'key_or_end', 'colon', 'value', 'comma_or_end'
    # Array expect_state:  'value_or_end', 'comma_or_end'
    stack: list[list[str]] = []
    # For truncation rollback inside objects: track checkpoints of len(out) at
    # the start of the current incomplete object entry (before ',' or key).
    obj_entry_checkpoints: list[int | None] = []

    n = len(text)
    i = 0
    truncated = False

    def current_container() -> str | None:
        return stack[-1][0] if stack else None

    def current_expect() -> str | None:
        return stack[-1][1] if stack else None

    def set_expect(state: str) -> None:
        if stack:
            stack[-1][1] = state

    def finish_value() -> None:
        if not stack:
            return
        if stack[-1][0] == "{":
            stack[-1][1] = "comma_or_end"
            obj_entry_checkpoints[-1] = None
        else:
            stack[-1][1] = "comma_or_end"

    while i < n:
        ch = text[i]

        # Skip whitespace
        if ch in _WHITESPACE:
            out.append(ch)
            i += 1
            continue

        # Strip JS comments outside strings
        if ch == "/" and i + 1 < n and text[i + 1] in ("/", "*"):
            if text[i + 1] == "/":
                nl = text.find("\n", i + 2)
                i = n if nl < 0 else nl
            else:
                end = text.find("*/", i + 2)
                i = n if end < 0 else end + 2
            mark("stripped_comments")
            continue

        # Structural openers
        if ch == "{":
            if len(stack) >= MAX_SAP_NESTING_DEPTH:
                break
            out.append("{")
            stack.append(["{", "key_or_end"])
            obj_entry_checkpoints.append(len(out))
            i += 1
            continue

        if ch == "[":
            if len(stack) >= MAX_SAP_NESTING_DEPTH:
                break
            out.append("[")
            stack.append(["[", "value_or_end"])
            obj_entry_checkpoints.append(None)
            i += 1
            continue

        # Structural closers
        if ch in ("}", "]"):
            # Drop any trailing comma already emitted immediately before closer
            j = len(out) - 1
            while j >= 0 and out[j] in _WHITESPACE:
                j -= 1
            if j >= 0 and out[j] == ",":
                del out[j]
                mark("removed_trailing_comma")
            if stack and ((ch == "}" and stack[-1][0] == "{") or (ch == "]" and stack[-1][0] == "[")):
                stack.pop()
                obj_entry_checkpoints.pop()
                out.append(ch)
                finish_value()
                i += 1
                continue
            out.append(ch)
            i += 1
            continue

        if ch == ":":
            out.append(":")
            if stack and stack[-1][0] == "{":
                stack[-1][1] = "value"
            i += 1
            continue

        if ch == ",":
            # Look ahead to see if comma is trailing before '}' / ']' / EOF
            nxt_idx = _skip_ws_and_comments(text, i + 1)
            if nxt_idx >= n:
                if allow_truncation_repair:
                    mark("removed_trailing_comma")
                    truncated = True
                    i = n
                    break
                out.append(",")
                i += 1
                continue
            if text[nxt_idx] in ("}", "]"):
                mark("removed_trailing_comma")
                i += 1
                continue
            if stack and stack[-1][0] == "{":
                obj_entry_checkpoints[-1] = len(out)
                stack[-1][1] = "key_or_end"
            elif stack and stack[-1][0] == "[":
                stack[-1][1] = "value_or_end"
            out.append(",")
            i += 1
            continue

        # Double-quoted string
        if ch == '"':
            in_key = bool(stack and stack[-1][0] == "{" and stack[-1][1] == "key_or_end")
            if in_key and obj_entry_checkpoints[-1] is None:
                obj_entry_checkpoints[-1] = len(out)
            container_kind = current_container()
            out.append('"')
            i += 1
            closed = False
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 >= n:
                        if allow_truncation_repair:
                            mark("dropped_trailing_escape")
                            truncated = True
                            i = n
                            break
                        out.append("\\")
                        i += 1
                        break
                    nxt = text[i + 1]
                    if nxt == "'":
                        out.append("'")
                        mark("fixed_invalid_escape")
                        i += 2
                        continue
                    if nxt == "u":
                        hex_part = text[i + 2 : i + 6]
                        if len(hex_part) == 4 and all(h in _HEX_DIGITS for h in hex_part):
                            out.append(text[i : i + 6])
                            i += 6
                            continue
                        out.append("\\\\u")
                        mark("fixed_invalid_escape")
                        i += 2
                        continue
                    if nxt in _VALID_ESCAPES:
                        out.append("\\" + nxt)
                        i += 2
                        continue
                    out.append("\\\\" + _escape_char_for_json_string(nxt))
                    mark("fixed_invalid_escape")
                    i += 2
                    continue
                if c == '"':
                    if _is_closing_double_quote(text, i, in_key=in_key, container_kind=container_kind):
                        out.append('"')
                        i += 1
                        closed = True
                        break
                    out.append('\\"')
                    mark("escaped_inner_quotes")
                    i += 1
                    continue
                if ord(c) < 0x20:
                    out.append(_escape_char_for_json_string(c))
                    mark("escaped_control_char")
                    i += 1
                    continue
                out.append(c)
                i += 1
            if not closed:
                if allow_truncation_repair:
                    if in_key and stack and stack[-1][0] == "{":
                        # Truncated mid-key: drop the incomplete entry cleanly
                        cp = obj_entry_checkpoints[-1]
                        if cp is not None:
                            del out[cp:]
                            obj_entry_checkpoints[-1] = None
                        mark("dropped_truncated_key")
                        truncated = True
                        break
                    out.append('"')
                    mark("closed_truncated_string")
                    truncated = True
                    finish_value()
                else:
                    return "".join(out), tuple(repairs), False
            else:
                if in_key:
                    set_expect("colon")
                else:
                    finish_value()
            continue

        # Single-quoted string (key or value)
        if ch == "'":
            in_key = bool(stack and stack[-1][0] == "{" and stack[-1][1] == "key_or_end")
            if in_key and obj_entry_checkpoints[-1] is None:
                obj_entry_checkpoints[-1] = len(out)
            container_kind = current_container()
            mark("converted_single_quotes")
            out.append('"')
            i += 1
            closed = False
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 >= n:
                        if allow_truncation_repair:
                            mark("dropped_trailing_escape")
                            truncated = True
                            i = n
                            break
                        out.append("\\\\")
                        i += 1
                        break
                    nxt = text[i + 1]
                    if nxt == "'":
                        out.append("'")
                        i += 2
                        continue
                    if nxt == '"':
                        out.append('\\"')
                        i += 2
                        continue
                    if nxt == "u":
                        hex_part = text[i + 2 : i + 6]
                        if len(hex_part) == 4 and all(h in _HEX_DIGITS for h in hex_part):
                            out.append(text[i : i + 6])
                            i += 6
                            continue
                        out.append("\\\\u")
                        mark("fixed_invalid_escape")
                        i += 2
                        continue
                    if nxt in _VALID_ESCAPES:
                        out.append("\\" + nxt)
                        i += 2
                        continue
                    out.append("\\\\" + _escape_char_for_json_string(nxt))
                    mark("fixed_invalid_escape")
                    i += 2
                    continue
                if c == "'":
                    if _is_closing_single_quote(text, i, in_key=in_key, container_kind=container_kind):
                        out.append('"')
                        i += 1
                        closed = True
                        break
                    out.append("'")
                    i += 1
                    continue
                if c == '"':
                    out.append('\\"')
                    i += 1
                    continue
                if ord(c) < 0x20:
                    out.append(_escape_char_for_json_string(c))
                    mark("escaped_control_char")
                    i += 1
                    continue
                out.append(c)
                i += 1
            if not closed:
                if allow_truncation_repair:
                    if in_key and stack and stack[-1][0] == "{":
                        cp = obj_entry_checkpoints[-1]
                        if cp is not None:
                            del out[cp:]
                            obj_entry_checkpoints[-1] = None
                        mark("dropped_truncated_key")
                        truncated = True
                        break
                    out.append('"')
                    mark("closed_truncated_string")
                    truncated = True
                    finish_value()
                else:
                    return "".join(out), tuple(repairs), False
            else:
                if in_key:
                    set_expect("colon")
                else:
                    finish_value()
            continue

        # Unquoted identifier key in object key position
        if stack and stack[-1][0] == "{" and stack[-1][1] == "key_or_end" and _IDENT_START_RE.match(ch):
            if obj_entry_checkpoints[-1] is None:
                obj_entry_checkpoints[-1] = len(out)
            start_ident = i
            i += 1
            while i < n and _IDENT_CHAR_RE.match(text[i]):
                i += 1
            ident = text[start_ident:i]
            after_ident = _skip_ws_and_comments(text, i)
            if after_ident < n and text[after_ident] == ":":
                out.append('"' + ident + '"')
                mark("quoted_unquoted_keys")
                set_expect("colon")
                continue
            if after_ident >= n and allow_truncation_repair:
                # Truncated unquoted key with no colon at EOF
                cp = obj_entry_checkpoints[-1]
                if cp is not None:
                    del out[cp:]
                    obj_entry_checkpoints[-1] = None
                mark("dropped_truncated_key")
                truncated = True
                break
            # Not a valid object key (e.g. prose placeholder like `{hello}`): preserve verbatim so json.loads fails
            out.append(ident)
            continue

        # Numbers
        if ch == "-" or ch.isdigit():
            start_num = i
            if ch == "-":
                i += 1
            while i < n and text[i].isdigit():
                i += 1
            if i < n and text[i] == ".":
                i += 1
                while i < n and text[i].isdigit():
                    i += 1
            if i < n and text[i] in ("e", "E"):
                i += 1
                if i < n and text[i] in ("+", "-"):
                    i += 1
                while i < n and text[i].isdigit():
                    i += 1
            token = text[start_num:i]
            # Handle truncated number like "12." or "1e+" at EOF
            if i >= n and allow_truncation_repair and (token in ("-",) or token.endswith((".", "e", "E", "+", "-"))):
                if stack and stack[-1][0] == "{" and obj_entry_checkpoints[-1] is not None:
                    del out[obj_entry_checkpoints[-1]:]
                    obj_entry_checkpoints[-1] = None
                    mark("dropped_truncated_value")
                    truncated = True
                    break
                if stack and stack[-1][0] == "[":
                    j = len(out) - 1
                    while j >= 0 and out[j] in _WHITESPACE:
                        j -= 1
                    if j >= 0 and out[j] == ",":
                        del out[j]
                    mark("dropped_truncated_value")
                    truncated = True
                    break
            out.append(token)
            finish_value()
            continue

        # Bare keywords / Python or JS literals in value position
        if ch.isalpha() or ch in ("_", "$"):
            start_kw = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] in ("_", "$")):
                i += 1
            word = text[start_kw:i]
            if word in ("true", "false", "null"):
                out.append(word)
                finish_value()
                continue
            if word in _LITERAL_MAP:
                out.append(_LITERAL_MAP[word])
                mark("normalized_literals")
                finish_value()
                continue
            if word in _NONFINITE_TOKENS:
                # Preserve non-finite tokens verbatim so strict parse_constant rejects them
                out.append(word)
                finish_value()
                continue
            # Truncated partial boolean/null literal at EOF (e.g., `tr`, `fal`, `nul`)
            if i >= n and allow_truncation_repair and stack and stack[-1][0] == "{" and stack[-1][1] == "value":
                if any(lit.startswith(word) for lit in ("true", "false", "null", "True", "False", "None", "undefined")):
                    cp = obj_entry_checkpoints[-1]
                    if cp is not None:
                        del out[cp:]
                        obj_entry_checkpoints[-1] = None
                        mark("dropped_truncated_value")
                        truncated = True
                        break
            out.append(word)
            continue

        # Fallback: emit character verbatim
        out.append(ch)
        i += 1

    # End-of-input truncation repair for unclosed containers / dangling entries
    if stack:
        if not allow_truncation_repair:
            return "".join(out), tuple(repairs), False
        # Clean up incomplete trailing object entry (e.g. `{"a": 1, "b":` or `{"a": 1, "b"`)
        while stack:
            kind, expect = stack[-1]
            if kind == "{" and expect in ("colon", "value"):
                cp = obj_entry_checkpoints[-1]
                if cp is not None:
                    del out[cp:]
                    obj_entry_checkpoints[-1] = None
                    mark("dropped_truncated_entry")
            # Strip trailing comma before closing bracket/brace
            j = len(out) - 1
            while j >= 0 and out[j] in _WHITESPACE:
                j -= 1
            if j >= 0 and out[j] == ",":
                del out[j]
                mark("removed_trailing_comma")
            out.append("}" if kind == "{" else "]")
            stack.pop()
            obj_entry_checkpoints.pop()
            finish_value()
            mark("closed_truncated_brackets")
            truncated = True

    return "".join(out), tuple(repairs), truncated


def _scan_balanced_or_truncated_span(
    text: str,
    start: int,
    *,
    allow_truncated: bool,
) -> tuple[str, bool] | None:
    """Starting at ``text[start]`` in ``{'{', '['}``, return ``(span, is_truncated)``."""
    n = len(text)
    if start < 0 or start >= n or text[start] not in ("{", "["):
        return None
    stack: list[str] = [text[start]]
    i = start + 1
    in_quote: str | None = None
    while i < n:
        ch = text[i]
        if in_quote is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_quote:
                if in_quote == '"':
                    # Only close if it does not look like an obvious inner unescaped quote
                    if _is_closing_double_quote(text, i, in_key=False, container_kind=stack[-1]) or (
                        stack[-1] == "{" and _is_closing_double_quote(text, i, in_key=True, container_kind="{")
                    ):
                        in_quote = None
                else:
                    if _is_closing_single_quote(text, i, in_key=False, container_kind=stack[-1]) or (
                        stack[-1] == "{" and _is_closing_single_quote(text, i, in_key=True, container_kind="{")
                    ):
                        in_quote = None
            i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] in ("/", "*"):
            if text[i + 1] == "/":
                nl = text.find("\n", i + 2)
                i = n if nl < 0 else nl + 1
            else:
                end = text.find("*/", i + 2)
                i = n if end < 0 else end + 2
            continue

        if ch in ('"', "'"):
            in_quote = ch
            i += 1
            continue

        if ch in ("{", "["):
            if len(stack) >= MAX_SAP_NESTING_DEPTH:
                return None
            stack.append(ch)
            i += 1
            continue

        if ch in ("}", "]"):
            expected = "}" if stack[-1] == "{" else "]"
            if ch == expected:
                stack.pop()
                if not stack:
                    return text[start : i + 1], False
            else:
                # Mismatched closer: stop if outer doesn't match
                return None
            i += 1
            continue

        i += 1

    if allow_truncated and stack:
        return text[start:], True
    return None


def _collect_search_spaces(raw: str) -> list[str]:
    text = raw.strip()
    if not text:
        return []
    stripped_think = _THINK_BLOCK_RE.sub("\n", text).strip()

    spaces: list[str] = []
    seen: set[str] = set()

    def add(candidate: str) -> None:
        cleaned = candidate.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            spaces.append(cleaned)

    # 1. Closed fenced blocks outside <think>
    if stripped_think and stripped_think != text:
        for match in _CLOSED_FENCE_RE.finditer(stripped_think):
            add(match.group(1))
        # Unclosed fenced block at EOF outside <think> (e.g. truncated by max_tokens)
        if "```" in stripped_think and not _CLOSED_FENCE_RE.search(stripped_think):
            open_m = _OPEN_FENCE_RE.search(stripped_think)
            if open_m is not None:
                add(open_m.group(1))

    # 2. Closed/unclosed fenced blocks in full text
    for match in _CLOSED_FENCE_RE.finditer(text):
        add(match.group(1))
    if "```" in text and not _CLOSED_FENCE_RE.search(text):
        open_m = _OPEN_FENCE_RE.search(text)
        if open_m is not None:
            add(open_m.group(1))

    # 3. Full text outside <think>
    if stripped_think and stripped_think != text:
        add(stripped_think)

    # 4. Raw text
    add(text)
    return spaces


def extract_json_candidates(
    raw: str,
    *,
    objects_only: bool = False,
    allow_truncated: bool = True,
    max_candidates: int = MAX_SAP_CANDIDATES,
) -> list[tuple[str, bool]]:
    """Extract ordered candidate JSON spans ``(span, is_truncated)`` from model text."""
    if type(raw) is not str or not raw.strip():
        return []
    if len(raw) > MAX_SAP_INPUT_CHARS:
        return []
    if type(max_candidates) is not int or max_candidates < 1:
        raise ValueError("max_candidates must be a positive integer")

    openers = ("{",) if objects_only else ("{", "[")
    results: list[tuple[str, bool]] = []
    seen: set[str] = set()

    for space in _collect_search_spaces(raw):
        if len(results) >= max_candidates:
            break
        # Include whole space if it starts directly with an opener
        if space[0] in openers:
            scanned = _scan_balanced_or_truncated_span(space, 0, allow_truncated=allow_truncated)
            if scanned is not None:
                span, is_trunc = scanned
                if span not in seen:
                    seen.add(span)
                    results.append((span, is_trunc))
                    if len(results) >= max_candidates:
                        break
        # Scan all opener positions left-to-right (skipping positions inside balanced double-quoted strings
        # of the outer text is avoided when outer prose has unbalanced quotes, so we scan linearly
        # up to max_candidates).
        pos = 0
        n = len(space)
        while pos < n and len(results) < max_candidates:
            ch = space[pos]
            if ch in openers:
                scanned = _scan_balanced_or_truncated_span(space, pos, allow_truncated=allow_truncated)
                if scanned is not None:
                    span, is_trunc = scanned
                    if span not in seen:
                        seen.add(span)
                        results.append((span, is_trunc))
            pos += 1

    return results


def _allowed_types(schema_hint: Mapping[str, Any]) -> tuple[str, ...]:
    raw_type = schema_hint.get("type")
    if isinstance(raw_type, str):
        return (raw_type,)
    if isinstance(raw_type, (list, tuple)):
        return tuple(item for item in raw_type if isinstance(item, str))
    return ()


def _matches_json_type(value: Any, expected_type: str) -> bool:
    if expected_type == "null":
        return value is None
    if expected_type == "boolean":
        return type(value) is bool
    if expected_type == "integer":
        return type(value) is int
    if expected_type == "number":
        return (type(value) is int or type(value) is float) and math.isfinite(value)
    if expected_type == "string":
        return type(value) is str
    if expected_type == "array":
        return type(value) is list
    if expected_type == "object":
        return type(value) is dict
    return True


def coerce_to_schema_hint(
    value: Any,
    schema_hint: Mapping[str, Any] | None,
) -> tuple[Any, tuple[str, ...]]:
    """Apply optional light schema-aligned coercion without mutating the input."""
    if not isinstance(schema_hint, Mapping):
        return value, ()

    repairs: list[str] = []
    allowed = _allowed_types(schema_hint)

    if allowed and not any(_matches_json_type(value, t) for t in allowed):
        if "boolean" in allowed and "string" not in allowed and type(value) is str:
            lowered = value.strip().lower()
            if lowered == "true":
                return True, ("schema_coerced_bool",)
            if lowered == "false":
                return False, ("schema_coerced_bool",)
        if "integer" in allowed and "string" not in allowed:
            if type(value) is str:
                stripped = value.strip()
                if _INT_STR_RE.match(stripped):
                    return int(stripped), ("schema_coerced_int",)
            elif type(value) is float and math.isfinite(value) and value.is_integer():
                return int(value), ("schema_coerced_int",)
        if "number" in allowed and "string" not in allowed and type(value) is str:
            stripped = value.strip()
            if _NUM_STR_RE.match(stripped):
                parsed_num: int | float = int(stripped) if _INT_STR_RE.match(stripped) else float(stripped)
                if math.isfinite(parsed_num):
                    return parsed_num, ("schema_coerced_number",)

    if type(value) is dict:
        props = schema_hint.get("properties")
        if isinstance(props, Mapping):
            new_dict: dict[str, Any] = {}
            for k, v in value.items():
                prop_schema = props.get(k)
                if isinstance(prop_schema, Mapping):
                    coerced_v, sub_repairs = coerce_to_schema_hint(v, prop_schema)
                    new_dict[k] = coerced_v
                    for tag in sub_repairs:
                        if tag not in repairs:
                            repairs.append(tag)
                else:
                    new_dict[k] = v
            return new_dict, tuple(repairs)
        return dict(value), tuple(repairs)

    if type(value) is list:
        item_schema = schema_hint.get("items")
        if isinstance(item_schema, Mapping):
            new_list: list[Any] = []
            for item in value:
                coerced_item, sub_repairs = coerce_to_schema_hint(item, item_schema)
                new_list.append(coerced_item)
                for tag in sub_repairs:
                    if tag not in repairs:
                        repairs.append(tag)
            return new_list, tuple(repairs)
        return list(value), tuple(repairs)

    return value, tuple(repairs)


def validate_against_schema_hint(
    value: Any,
    schema_hint: Mapping[str, Any] | None,
    *,
    path: str = "$",
) -> tuple[str, ...]:
    """Validate ``value`` against a lightweight JSON Schema hint, returning concise errors."""
    if not isinstance(schema_hint, Mapping):
        return ()

    errors: list[str] = []
    allowed = _allowed_types(schema_hint)
    if allowed and not any(_matches_json_type(value, t) for t in allowed):
        expected = "|".join(allowed)
        actual = "null" if value is None else type(value).__name__
        errors.append(f"{path}: expected {expected}, got {actual}")
        return tuple(errors)

    if "enum" in schema_hint and isinstance(schema_hint["enum"], (list, tuple, set, frozenset)):
        enum_vals = schema_hint["enum"]
        # Use strict type equality so True != 1 and False != 0
        if not any(type(value) is type(opt) and value == opt for opt in enum_vals):
            errors.append(f"{path}: value not in allowed enum")

    if type(value) is str:
        min_len = schema_hint.get("minLength")
        max_len = schema_hint.get("maxLength")
        if type(min_len) is int and len(value) < min_len:
            errors.append(f"{path}: string shorter than minLength {min_len}")
        if type(max_len) is int and len(value) > max_len:
            errors.append(f"{path}: string exceeds maxLength {max_len}")

    if (type(value) is int or type(value) is float) and math.isfinite(value):
        minimum = schema_hint.get("minimum")
        maximum = schema_hint.get("maximum")
        if isinstance(minimum, (int, float)) and type(minimum) is not bool and value < minimum:
            errors.append(f"{path}: value {value} below minimum {minimum}")
        if isinstance(maximum, (int, float)) and type(maximum) is not bool and value > maximum:
            errors.append(f"{path}: value {value} above maximum {maximum}")

    if type(value) is dict:
        required = schema_hint.get("required")
        if isinstance(required, (list, tuple, set, frozenset)):
            missing = [k for k in required if k not in value]
            if missing:
                errors.append(f"{path}: missing required keys: {', '.join(str(k) for k in missing[:6])}")

        props = schema_hint.get("properties")
        additional = schema_hint.get("additionalProperties", True)
        if additional is False and isinstance(props, Mapping):
            extra = [k for k in value if k not in props]
            if extra:
                errors.append(f"{path}: unexpected keys: {', '.join(str(k) for k in extra[:6])}")

        if isinstance(props, Mapping):
            for key, prop_schema in props.items():
                if key in value and isinstance(prop_schema, Mapping):
                    errors.extend(validate_against_schema_hint(value[key], prop_schema, path=f"{path}.{key}"))

    elif type(value) is list:
        max_items = schema_hint.get("maxItems")
        if type(max_items) is int and len(value) > max_items:
            errors.append(f"{path}: array length {len(value)} exceeds maxItems {max_items}")
        item_schema = schema_hint.get("items")
        if isinstance(item_schema, Mapping):
            for idx, item in enumerate(value):
                errors.extend(validate_against_schema_hint(item, item_schema, path=f"{path}[{idx}]"))

    return tuple(errors)


def _score_candidate(
    value: Any,
    schema_hint: Mapping[str, Any] | None,
    *,
    validation_errors: tuple[str, ...],
    repaired: bool,
    truncated: bool,
    order_index: int,
) -> float:
    score = 0.0
    if isinstance(schema_hint, Mapping):
        if not validation_errors:
            score += 1000.0
        else:
            score -= 50.0 * len(validation_errors)

        if type(value) is dict:
            required = schema_hint.get("required")
            if isinstance(required, (list, tuple, set, frozenset)) and required:
                present_req = sum(1 for k in required if k in value)
                score += 200.0 * (present_req / len(required))
            props = schema_hint.get("properties")
            if isinstance(props, Mapping) and props:
                matched_props = sum(1 for k in value if k in props)
                score += 100.0 * (matched_props / max(len(props), 1))
                score += 15.0 * matched_props
                if schema_hint.get("additionalProperties") is False:
                    extra = sum(1 for k in value if k not in props)
                    score -= 40.0 * extra
    else:
        if type(value) is dict:
            score += 50.0

    if not repaired:
        score += 25.0
    if not truncated:
        score += 15.0
    # Deterministic slight preference for earlier candidates on exact ties
    score -= order_index * 0.01
    return score


def parse_json_value_tolerant(
    raw: str,
    *,
    schema_hint: Mapping[str, Any] | None = None,
    objects_only: bool = False,
    allow_truncation_repair: bool = True,
    reject_duplicate_keys: bool = False,
    reject_nonfinite: bool = True,
    max_candidates: int = MAX_SAP_CANDIDATES,
) -> SapParseResult:
    """Parse a JSON value (object/array) with BAML-style SAP tolerant recovery."""
    if type(raw) is not str or not raw.strip():
        return SapParseResult(ok=False, error="input text is empty")
    if len(raw) > MAX_SAP_INPUT_CHARS:
        return SapParseResult(ok=False, error="input text exceeds maximum SAP length")

    # Fast path: strict parse of the trimmed whole input when no schema selection among multiple objects is needed
    trimmed = raw.strip()
    if schema_hint is None and trimmed and trimmed[0] in ("{" if objects_only else "{["):
        try:
            direct = _strict_loads(
                trimmed,
                reject_duplicate_keys=reject_duplicate_keys,
                reject_nonfinite=reject_nonfinite,
            )
        except ValueError as err:
            if not isinstance(err, json.JSONDecodeError):
                return SapParseResult(ok=False, error=str(err))
        else:
            if not objects_only or type(direct) is dict:
                return SapParseResult(ok=True, value=direct, repaired=False, raw_span=trimmed, schema_score=100.0)

    candidates = extract_json_candidates(
        raw,
        objects_only=objects_only,
        allow_truncated=allow_truncation_repair,
        max_candidates=max_candidates,
    )
    if not candidates:
        return SapParseResult(ok=False, error="no JSON object found" if objects_only else "no JSON value found")

    parsed_results: list[SapParseResult] = []
    last_error = "no valid JSON candidate found"
    hard_rejection: str | None = None

    for idx, (span, span_truncated) in enumerate(candidates):
        if span_truncated and not allow_truncation_repair:
            continue

        # Attempt 1: strict json.loads on candidate span
        value: Any = None
        parsed_ok = False
        repaired = False
        repairs: tuple[str, ...] = ()
        was_truncated = False

        if not span_truncated:
            try:
                value = _strict_loads(
                    span,
                    reject_duplicate_keys=reject_duplicate_keys,
                    reject_nonfinite=reject_nonfinite,
                )
                parsed_ok = True
            except ValueError as err:
                if not isinstance(err, json.JSONDecodeError):
                    hard_rejection = str(err)
                    last_error = str(err)
                    continue
                last_error = str(err)

        # Attempt 2: deterministic SAP repair on candidate span
        if not parsed_ok:
            repaired_text, repair_tags, repair_truncated = repair_json_text(
                span,
                allow_truncation_repair=allow_truncation_repair,
            )
            if not repaired_text:
                continue
            try:
                value = _strict_loads(
                    repaired_text,
                    reject_duplicate_keys=reject_duplicate_keys,
                    reject_nonfinite=reject_nonfinite,
                )
                parsed_ok = True
                repaired = bool(repair_tags) or repaired_text != span
                repairs = repair_tags
                was_truncated = span_truncated or repair_truncated
            except ValueError as err:
                if not isinstance(err, json.JSONDecodeError):
                    hard_rejection = str(err)
                last_error = str(err)
                continue

        if objects_only and type(value) is not dict:
            last_error = "parsed JSON value is not an object"
            continue

        coercion_tags: tuple[str, ...] = ()
        if schema_hint is not None:
            value, coercion_tags = coerce_to_schema_hint(value, schema_hint)
            if coercion_tags:
                repaired = True
                repairs = tuple(dict.fromkeys((*repairs, *coercion_tags)))

        validation_errors = validate_against_schema_hint(value, schema_hint) if schema_hint is not None else ()
        score = _score_candidate(
            value,
            schema_hint,
            validation_errors=validation_errors,
            repaired=repaired,
            truncated=was_truncated,
            order_index=idx,
        )
        candidate_result = SapParseResult(
            ok=True,
            value=value,
            repaired=repaired,
            repairs=repairs,
            validation_errors=validation_errors,
            raw_span=span,
            schema_score=score,
            truncated=was_truncated,
        )
        # Without schema_hint, preserve outermost left-to-right semantics so a
        # nested inner object never hijacks a valid or SAP-repaired outer object.
        if schema_hint is None:
            return candidate_result
        parsed_results.append(candidate_result)

    if parsed_results:
        if schema_hint is None:
            return parsed_results[0]
        return max(parsed_results, key=lambda item: item.schema_score)

    return SapParseResult(ok=False, error=hard_rejection or last_error)


def parse_json_dict_tolerant(
    raw: str,
    *,
    schema_hint: Mapping[str, Any] | None = None,
    allow_truncation_repair: bool = True,
    reject_duplicate_keys: bool = False,
    reject_nonfinite: bool = True,
    max_candidates: int = MAX_SAP_CANDIDATES,
) -> SapParseResult:
    """Parse a JSON object (``dict``) with BAML-style SAP tolerant recovery."""
    return parse_json_value_tolerant(
        raw,
        schema_hint=schema_hint,
        objects_only=True,
        allow_truncation_repair=allow_truncation_repair,
        reject_duplicate_keys=reject_duplicate_keys,
        reject_nonfinite=reject_nonfinite,
        max_candidates=max_candidates,
    )


def extract_best_json_object(
    raw: str,
    *,
    schema_hint: Mapping[str, Any] | None = None,
    allow_truncation_repair: bool = True,
    reject_duplicate_keys: bool = False,
    reject_nonfinite: bool = True,
    max_candidates: int = MAX_SAP_CANDIDATES,
) -> dict[str, Any] | None:
    """Return the best recovered JSON ``dict`` from ``raw``, or ``None`` if none parses."""
    result = parse_json_dict_tolerant(
        raw,
        schema_hint=schema_hint,
        allow_truncation_repair=allow_truncation_repair,
        reject_duplicate_keys=reject_duplicate_keys,
        reject_nonfinite=reject_nonfinite,
        max_candidates=max_candidates,
    )
    return result.value if result.ok and type(result.value) is dict else None


def format_validation_feedback(
    errors: Sequence[str] | str,
    *,
    max_errors: int = 4,
    max_chars: int = MAX_VALIDATION_FEEDBACK_CHARS,
) -> str:
    """Build a concise, bounded validation-error correction message for background retries."""
    if isinstance(errors, str):
        items = [errors]
    else:
        items = [str(item) for item in errors if item]
    cleaned: list[str] = []
    for item in items[:max_errors]:
        compact = " ".join(item.split()).strip()
        if compact:
            cleaned.append(compact[:140])
    detail = "; ".join(cleaned) if cleaned else "output did not satisfy the required JSON contract"
    message = (
        "上一次后台结构化输出未通过校验，请修正后重新只输出一个合法 JSON 对象（不要添加 Markdown 围栏或多余解释）。"
        f"校验错误：{detail}"
    )
    if len(message) > max_chars:
        message = message[: max_chars - 3].rstrip() + "..."
    return message


__all__ = [
    "MAX_SAP_CANDIDATES",
    "MAX_SAP_INPUT_CHARS",
    "MAX_SAP_NESTING_DEPTH",
    "MAX_VALIDATION_FEEDBACK_CHARS",
    "SapParseResult",
    "coerce_to_schema_hint",
    "extract_best_json_object",
    "extract_json_candidates",
    "format_validation_feedback",
    "parse_json_dict_tolerant",
    "parse_json_value_tolerant",
    "repair_json_text",
    "validate_against_schema_hint",
]
