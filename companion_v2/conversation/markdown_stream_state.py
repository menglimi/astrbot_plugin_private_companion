"""Self-contained O(N) streaming Markdown state scanner for append-only IM bubbles.

Unlike DOM-rewriting Markdown repairers, IM platforms cannot retract an already
sent bubble once flushed.  This linear cursor scanner tracks unclosed CommonMark
fences (including nested variable-width backtick/tilde fences inside quotes or
lists), inline code spans, balanced-parenthesis link/image destinations,
emphasis/GFM strikethrough (``~~``), and GFM pipe tables in a single pass with
zero regex backtracking and bounded holdback ceilings so malformed model output
never deadlocks incremental streaming.
"""

from __future__ import annotations

from dataclasses import dataclass


DEFAULT_MAX_INLINE_HOLDBACK_CHARS = 256
DEFAULT_MAX_TABLE_HOLDBACK_CHARS = 1024
DEFAULT_MAX_FENCE_HOLDBACK_CHARS = 4096
MAX_DESTINATION_SCAN_CHARS = 2048
MAX_LINK_PAREN_DEPTH = 32

LINK_OPEN = -1
LINK_INVALID = -2

_ASCII_PUNCT = frozenset("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")


@dataclass(frozen=True)
class OpenFence:
    char: str
    length: int
    quote_depth: int
    list_indent: int
    start: int


@dataclass(frozen=True)
class OpenCodeSpan:
    run_length: int
    start: int


@dataclass(frozen=True)
class MarkdownStreamState:
    open_fence: OpenFence | None = None
    open_code_span: OpenCodeSpan | None = None
    open_link: int | None = None
    open_inline: tuple[tuple[str, int], ...] = ()
    in_table: int | None = None

    @property
    def has_unclosed_inline(self) -> bool:
        return (
            self.open_code_span is not None
            or self.open_link is not None
            or bool(self.open_inline)
        )


def _skip_container_prefix(text: str, pos: int, line_end: int) -> tuple[int, int, int, int]:
    """Skip leading blockquote ``>`` and optional list marker in linear time.

    Returns ``(content_pos, quote_depth, leading_indent, list_content_indent)``.
    ``list_content_indent`` is ``-1`` when the line does not start a list item.
    """
    quote_depth = 0
    cursor = pos
    # Blockquote markers: up to 3 spaces followed by '>' and optional single space.
    while cursor < line_end:
        probe = cursor
        spaces = 0
        while probe < line_end and text[probe] == " " and spaces < 3:
            probe += 1
            spaces += 1
        if probe < line_end and text[probe] == ">":
            quote_depth += 1
            cursor = probe + 1
            if cursor < line_end and text[cursor] in (" ", "\t"):
                cursor += 1
            continue
        break

    indent_start = cursor
    indent = 0
    while cursor < line_end and text[cursor] in (" ", "\t"):
        indent += 4 if text[cursor] == "\t" else 1
        cursor += 1

    # Optional CommonMark list marker (-, +, *, or 1..9 digits + '.'/')') followed by space/tab.
    list_content_indent = -1
    if indent <= 3 and cursor < line_end:
        ch = text[cursor]
        if ch in ("-", "+", "*") and cursor + 1 < line_end and text[cursor + 1] in (" ", "\t"):
            marker_end = cursor + 2
            while marker_end < line_end and text[marker_end] in (" ", "\t"):
                marker_end += 1
            list_content_indent = indent + (marker_end - cursor)
            cursor = marker_end
        elif ch.isdigit():
            digits = cursor
            while digits < line_end and digits - cursor < 9 and text[digits].isdigit():
                digits += 1
            if (digits < line_end and text[digits] in (".", ")")
                    and digits + 1 < line_end and text[digits + 1] in (" ", "\t")):
                marker_end = digits + 2
                while marker_end < line_end and text[marker_end] in (" ", "\t"):
                    marker_end += 1
                list_content_indent = indent + (marker_end - cursor)
                cursor = marker_end

    # When no list marker matched, keep cursor right after blockquote prefix + spaces
    # so fence indentation (<= 3 spaces) can still be verified accurately.
    if list_content_indent < 0:
        return indent_start, quote_depth, indent, -1
    return cursor, quote_depth, indent, list_content_indent


def _match_opening_fence(text: str, start: int, line_end: int) -> tuple[str, int] | None:
    cursor = start
    spaces = 0
    while cursor < line_end and text[cursor] == " " and spaces < 3:
        cursor += 1
        spaces += 1
    if cursor >= line_end or text[cursor] not in ("`", "~"):
        return None
    fence_char = text[cursor]
    run_end = cursor
    while run_end < line_end and text[run_end] == fence_char:
        run_end += 1
    run_len = run_end - cursor
    if run_len < 3:
        return None
    if fence_char == "`" and "`" in text[run_end:line_end]:
        return None
    return fence_char, run_len


def _matches_closing_fence(text: str, start: int, line_end: int, fence: OpenFence) -> bool:
    cursor = start
    spaces = 0
    while cursor < line_end and text[cursor] == " " and spaces < 3:
        cursor += 1
        spaces += 1
    if cursor >= line_end or text[cursor] != fence.char:
        return False
    run_end = cursor
    while run_end < line_end and text[run_end] == fence.char:
        run_end += 1
    if run_end - cursor < fence.length:
        return False
    while run_end < line_end:
        if text[run_end] not in (" ", "\t"):
            return False
        run_end += 1
    return True


def _is_pipe_table_line(text: str, start: int, line_end: int) -> bool:
    """Return True when ``text[start:line_end]`` looks like a GFM pipe table row/header."""
    cursor = start
    while cursor < line_end and text[cursor] in (" ", "\t"):
        cursor += 1
    if cursor >= line_end:
        return False
    if text[cursor] == "|":
        return True
    # Check for unescaped inner pipe outside inline code spans.
    in_code = 0
    escaped = False
    has_left = False
    i = cursor
    while i < line_end:
        ch = text[i]
        if in_code:
            if ch == "`":
                run = 1
                while i + run < line_end and text[i + run] == "`":
                    run += 1
                if run == in_code:
                    in_code = 0
                i += run
                continue
            i += 1
            continue
        if escaped:
            escaped = False
            has_left = True
            i += 1
            continue
        if ch == "\\":
            escaped = True
            i += 1
            continue
        if ch == "`":
            run = 1
            while i + run < line_end and text[i + run] == "`":
                run += 1
            in_code = run
            has_left = True
            i += run
            continue
        if ch == "|" and has_left:
            return True
        if not ch.isspace():
            has_left = True
        i += 1
    return False


def find_link_close(text: str, open_paren: int, limit: int | None = None) -> int:
    """Scan a CommonMark link/image destination starting at ``text[open_paren] == '('``.

    Returns:
      - ``>= 0``: index of the matching closing ``')'``;
      - ``LINK_OPEN (-1)``: reached ``limit`` with syntactically valid open destination;
      - ``LINK_INVALID (-2)``: invalid syntax or scan cap exceeded (release immediately).
    """
    end = len(text) if limit is None else min(limit, len(text))
    cap = min(end, open_paren + MAX_DESTINATION_SCAN_CHARS)
    if open_paren >= end or text[open_paren] != "(":
        return LINK_INVALID

    i = open_paren + 1
    newlines = 0
    while i < cap and text[i] in (" ", "\t", "\r", "\n"):
        if text[i] == "\n":
            newlines += 1
            if newlines > 1:
                return LINK_INVALID
        i += 1
    if i >= end:
        return LINK_OPEN
    if i >= cap:
        return LINK_INVALID
    if text[i] == ")":
        return i

    # Destination part
    if text[i] == "<":
        i += 1
        while i < cap:
            ch = text[i]
            if ch == "\\" and i + 1 < cap:
                i += 2
                continue
            if ch in ("\n", "\r", "<"):
                return LINK_INVALID
            if ch == ">":
                i += 1
                break
            i += 1
        else:
            return LINK_OPEN if i >= end else LINK_INVALID
    else:
        paren_depth = 0
        while i < cap:
            ch = text[i]
            if ch == "\\" and i + 1 < cap and text[i + 1] in _ASCII_PUNCT:
                i += 2
                continue
            if ch in (" ", "\t", "\r", "\n"):
                break
            if ord(ch) < 32:
                return LINK_INVALID
            if ch == "(":
                paren_depth += 1
                if paren_depth > MAX_LINK_PAREN_DEPTH:
                    return LINK_INVALID
            elif ch == ")":
                if paren_depth == 0:
                    return i
                paren_depth -= 1
            i += 1
        else:
            return LINK_OPEN if i >= end else LINK_INVALID

    # Optional whitespace + optional title before closing ')'
    ws_start = i
    while i < cap and text[i] in (" ", "\t", "\r", "\n"):
        if text[i] == "\n":
            newlines += 1
            if newlines > 1:
                return LINK_INVALID
        i += 1
    if i >= end:
        return LINK_OPEN
    if i >= cap:
        return LINK_INVALID
    if text[i] == ")":
        return i

    # Optional title must be preceded by whitespace and quoted with ", ', or (...)
    if i == ws_start or text[i] not in ('"', "'", "("):
        return LINK_INVALID
    quote = text[i]
    close_quote = ")" if quote == "(" else quote
    i += 1
    while i < cap:
        ch = text[i]
        if ch == "\\" and i + 1 < cap:
            i += 2
            continue
        if ch == "\n" and i + 1 < cap and text[i + 1] == "\n":
            return LINK_INVALID
        if quote == "(" and ch == "(":
            return LINK_INVALID
        if ch == close_quote:
            i += 1
            break
        i += 1
    else:
        return LINK_OPEN if i >= end else LINK_INVALID

    while i < cap and text[i] in (" ", "\t", "\r", "\n"):
        if text[i] == "\n":
            newlines += 1
            if newlines > 1:
                return LINK_INVALID
        i += 1
    if i >= end:
        return LINK_OPEN
    if i >= cap:
        return LINK_INVALID
    return i if text[i] == ")" else LINK_INVALID


def _toggle_marker(stack: list[tuple[str, int]], marker: str, pos: int, *, can_open: bool, can_close: bool) -> None:
    if can_close:
        for idx in range(len(stack) - 1, -1, -1):
            if stack[idx][0] == marker:
                del stack[idx]
                return
    if can_open:
        stack.append((marker, pos))


def scan_markdown_state(text: str, *, end: int | None = None) -> MarkdownStreamState:
    """Linear O(N) scan of ``text[:end]`` returning open Markdown constructs."""
    limit = len(text) if end is None else max(0, min(end, len(text)))
    open_fence: OpenFence | None = None
    open_code_span: OpenCodeSpan | None = None
    open_bracket: int | None = None
    bracket_depth = 0
    open_link: int | None = None
    open_inline: list[tuple[str, int]] = []
    in_table: int | None = None

    def _reset_inline() -> None:
        nonlocal open_code_span, open_bracket, bracket_depth, open_link
        open_code_span = None
        open_bracket = None
        bracket_depth = 0
        open_link = None
        open_inline.clear()

    line_start = 0
    while line_start < limit:
        nl = text.find("\n", line_start, limit)
        has_nl = nl >= 0
        raw_end = nl if has_nl else limit
        line_end = raw_end - 1 if raw_end > line_start and text[raw_end - 1] == "\r" else raw_end
        next_line = nl + 1 if has_nl else limit

        content_pos, quote_depth, indent, list_indent = _skip_container_prefix(text, line_start, line_end)
        is_blank = True
        for k in range(content_pos, line_end):
            if text[k] not in (" ", "\t"):
                is_blank = False
                break

        # 1. Active code fence check (fences never lazy-continue across fewer '>' or shallower list indent).
        if open_fence is not None:
            if quote_depth < open_fence.quote_depth:
                open_fence = None
            elif open_fence.list_indent >= 0 and not is_blank and indent < open_fence.list_indent:
                open_fence = None
            else:
                if not is_blank and _matches_closing_fence(text, content_pos, line_end, open_fence):
                    open_fence = None
                line_start = next_line
                continue

        # 2. Blank line terminates paragraph-scoped inline constructs and pipe tables.
        if is_blank:
            _reset_inline()
            in_table = None
            line_start = next_line
            continue

        # 3. Check opening fence.
        opened = _match_opening_fence(text, content_pos, line_end)
        if opened is not None:
            fence_char, fence_len = opened
            open_fence = OpenFence(
                char=fence_char,
                length=fence_len,
                quote_depth=quote_depth,
                list_indent=list_indent,
                start=line_start,
            )
            _reset_inline()
            in_table = None
            line_start = next_line
            continue

        # 4. Track GFM pipe table continuity.
        if _is_pipe_table_line(text, content_pos, line_end):
            if in_table is None:
                in_table = line_start
        else:
            in_table = None

        # 5. Linear inline scan over the line body.
        # Skip leading spaces on the line body so `* ` list bullets were already skipped above.
        i = content_pos
        while i < line_end and text[i] in (" ", "\t"):
            i += 1
        while i < line_end:
            ch = text[i]
            if open_code_span is not None:
                if ch == "`":
                    run = 1
                    while i + run < line_end and text[i + run] == "`":
                        run += 1
                    if run == open_code_span.run_length:
                        open_code_span = None
                    i += run
                    continue
                i += 1
                continue

            # Backslash escape for ASCII punctuation.
            if ch == "\\" and i + 1 < line_end and text[i + 1] in _ASCII_PUNCT:
                i += 2
                continue

            # Inline code span opener.
            if ch == "`":
                run = 1
                while i + run < line_end and text[i + run] == "`":
                    run += 1
                open_code_span = OpenCodeSpan(run_length=run, start=i)
                i += run
                continue

            # Link / image label opener.
            if ch == "!" and i + 1 < line_end and text[i + 1] == "[":
                if open_bracket is None:
                    open_bracket = i
                    bracket_depth = 1
                else:
                    bracket_depth += 1
                i += 2
                continue
            if ch == "[":
                if open_bracket is None:
                    open_bracket = i
                    bracket_depth = 1
                else:
                    bracket_depth += 1
                i += 1
                continue
            if ch == "]" and open_bracket is not None:
                bracket_depth -= 1
                if bracket_depth == 0:
                    start_idx = open_bracket
                    open_bracket = None
                    if i + 1 < limit and text[i + 1] == "(":
                        close_idx = find_link_close(text, i + 1, limit)
                        if close_idx >= 0:
                            i = close_idx + 1
                            continue
                        if close_idx == LINK_OPEN:
                            open_link = start_idx
                            return MarkdownStreamState(
                                open_fence=open_fence,
                                open_code_span=open_code_span,
                                open_link=open_link,
                                open_inline=tuple(open_inline),
                                in_table=in_table,
                            )
                        # LINK_INVALID -> treat '['..']' as plain brackets and continue.
                i += 1
                continue

            # GFM strikethrough ~~ (strictly >=2 tildes; single '~' is normal punctuation).
            if ch == "~":
                run = 1
                while i + run < line_end and text[i + run] == "~":
                    run += 1
                if run >= 2:
                    prev_ch = text[i - 1] if i > content_pos else ""
                    next_ch = text[i + run] if i + run < line_end else (text[i + run] if i + run < len(text) else "")
                    can_close = bool(prev_ch) and not prev_ch.isspace()
                    can_open = (not next_ch) or (not next_ch.isspace())
                    _toggle_marker(open_inline, "~~", i, can_open=can_open, can_close=can_close)
                i += run
                continue

            # Emphasis '*' / '**' / '***'
            if ch == "*":
                run = 1
                while i + run < line_end and text[i + run] == "*":
                    run += 1
                prev_ch = text[i - 1] if i > content_pos else ""
                next_ch = text[i + run] if i + run < line_end else (text[i + run] if i + run < len(text) else "")
                can_close = bool(prev_ch) and not prev_ch.isspace()
                can_open = (not next_ch) or (not next_ch.isspace())
                if can_open or can_close:
                    rem = run
                    cursor_pos = i
                    while rem >= 2:
                        _toggle_marker(open_inline, "**", cursor_pos, can_open=can_open, can_close=can_close)
                        rem -= 2
                        cursor_pos += 2
                    if rem == 1:
                        _toggle_marker(open_inline, "*", cursor_pos, can_open=can_open, can_close=can_close)
                i += run
                continue

            # Emphasis '_' / '__' (ignore intraword underscores like snake_case_id).
            if ch == "_":
                run = 1
                while i + run < line_end and text[i + run] == "_":
                    run += 1
                prev_ch = text[i - 1] if i > content_pos else ""
                next_ch = text[i + run] if i + run < line_end else (text[i + run] if i + run < len(text) else "")
                if not (prev_ch.isalnum() and next_ch.isalnum()):
                    can_close = bool(prev_ch) and not prev_ch.isspace() and not next_ch.isalnum()
                    can_open = ((not next_ch) or (not next_ch.isspace())) and not prev_ch.isalnum()
                    if can_open or can_close:
                        rem = run
                        cursor_pos = i
                        while rem >= 2:
                            _toggle_marker(open_inline, "__", cursor_pos, can_open=can_open, can_close=can_close)
                            rem -= 2
                            cursor_pos += 2
                        if rem == 1:
                            _toggle_marker(open_inline, "_", cursor_pos, can_open=can_open, can_close=can_close)
                i += run
                continue

            i += 1

        line_start = next_line

    if open_link is None and open_bracket is not None:
        open_link = open_bracket

    return MarkdownStreamState(
        open_fence=open_fence,
        open_code_span=open_code_span,
        open_link=open_link,
        open_inline=tuple(open_inline),
        in_table=in_table,
    )


def _table_continues_past(text: str, end: int) -> bool:
    """Return True if a pipe table active at ``end`` has not yet terminated cleanly."""
    if end >= len(text):
        return True
    rest = text[end:]
    # Splitting inside the current line (not yet at newline) -> still inside table row/header.
    if not text[:end].endswith("\n") and not rest.startswith(("\n", "\r\n")):
        return True
    # Advance past the single line break at end, if present.
    pos = end
    if pos < len(text) and text[pos] == "\r":
        pos += 1
    if pos < len(text) and text[pos] == "\n":
        pos += 1
    if pos >= len(text):
        # Just finished a table line with no following line yet: next chunk may be |---| or next row.
        return True
    nl = text.find("\n", pos)
    raw_end = nl if nl >= 0 else len(text)
    line_end = raw_end - 1 if raw_end > pos and text[raw_end - 1] == "\r" else raw_end
    if pos == line_end or not text[pos:line_end].strip():
        # Blank line follows -> table ended cleanly before this boundary.
        return False
    # If the following line starts with a pipe or looks like a separator/table row, keep atomic.
    content_pos, _q, _ind, _li = _skip_container_prefix(text, pos, line_end)
    if _is_pipe_table_line(text, content_pos, line_end):
        return True
    # Also hold back if the following line is still a partial separator prefix like "---" / ":--".
    stripped_next = text[content_pos:line_end].strip()
    if nl < 0 and stripped_next and all(ch in "-:| \t" for ch in stripped_next):
        return True
    return False


def has_unclosed_inline_or_table(
    text: str,
    end: int,
    *,
    max_inline_holdback: int = DEFAULT_MAX_INLINE_HOLDBACK_CHARS,
    max_table_holdback: int = DEFAULT_MAX_TABLE_HOLDBACK_CHARS,
    max_fence_holdback: int = DEFAULT_MAX_FENCE_HOLDBACK_CHARS,
) -> bool:
    """Return True if splitting ``text`` at ``end`` would tear an open Markdown construct.

    Enforces bounded holdback limits so malformed unclosed Markdown degrades
    gracefully instead of deadlocking streaming output.
    """
    state = scan_markdown_state(text, end=end)
    if state.open_fence is not None:
        if max_fence_holdback <= 0 or (end - state.open_fence.start) <= max_fence_holdback:
            return True
    if state.open_code_span is not None:
        if max_inline_holdback <= 0 or (end - state.open_code_span.start) <= max_inline_holdback:
            return True
    if state.open_link is not None:
        if max_inline_holdback <= 0 or (end - state.open_link) <= max_inline_holdback:
            return True
    if state.open_inline:
        earliest = min(offset for _marker, offset in state.open_inline)
        if max_inline_holdback <= 0 or (end - earliest) <= max_inline_holdback:
            return True
    if state.in_table is not None and _table_continues_past(text, end):
        if max_table_holdback <= 0 or (end - state.in_table) <= max_table_holdback:
            return True
    return False


def holdback_exceeded(
    text: str,
    *,
    max_inline_holdback: int = DEFAULT_MAX_INLINE_HOLDBACK_CHARS,
    max_table_holdback: int = DEFAULT_MAX_TABLE_HOLDBACK_CHARS,
    max_fence_holdback: int = DEFAULT_MAX_FENCE_HOLDBACK_CHARS,
) -> bool:
    """Return True when an unclosed Markdown construct in ``text`` exceeded its holdback cap."""
    limit = len(text)
    state = scan_markdown_state(text, end=limit)
    if state.open_fence is not None and max_fence_holdback > 0:
        if (limit - state.open_fence.start) > max_fence_holdback:
            return True
    if state.open_code_span is not None and max_inline_holdback > 0:
        if (limit - state.open_code_span.start) > max_inline_holdback:
            return True
    if state.open_link is not None and max_inline_holdback > 0:
        if (limit - state.open_link) > max_inline_holdback:
            return True
    if state.open_inline and max_inline_holdback > 0:
        earliest = min(offset for _marker, offset in state.open_inline)
        if (limit - earliest) > max_inline_holdback:
            return True
    if state.in_table is not None and max_table_holdback > 0:
        if (limit - state.in_table) > max_table_holdback:
            return True
    return False


__all__ = [
    "DEFAULT_MAX_FENCE_HOLDBACK_CHARS",
    "DEFAULT_MAX_INLINE_HOLDBACK_CHARS",
    "DEFAULT_MAX_TABLE_HOLDBACK_CHARS",
    "LINK_INVALID",
    "LINK_OPEN",
    "MAX_DESTINATION_SCAN_CHARS",
    "MarkdownStreamState",
    "OpenCodeSpan",
    "OpenFence",
    "find_link_close",
    "has_unclosed_inline_or_table",
    "holdback_exceeded",
    "scan_markdown_state",
]
