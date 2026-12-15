"""V1-compatible message boundaries; reserved tokens never become chat text."""

import html
import re

try:
    from markdown_it import MarkdownIt as _MarkdownIt
except ImportError:  # pragma: no cover - exercised explicitly via use_ast=False / mock
    _MarkdownIt = None


_MD_PARSER = None
_AST_ATOMIC_BLOCK_TYPES = frozenset({
    "fence",
    "code_block",
    "table_open",
    "bullet_list_open",
    "ordered_list_open",
    "blockquote_open",
    "heading_open",
    "hr",
    "html_block",
})
_AST_PROTECTED_INLINE_TYPES = frozenset({
    "code_inline",
    "link_open",
    "image",
    "strong_open",
    "em_open",
    "s_open",
    "html_inline",
})


LLM_SEGMENT_MARKER = "<<PRIVATE_COMPANION_SPLIT>>"
_FUZZY_MARKER_MAX_DISTANCE = 2
_TOKENS = re.compile(
    r"(?:&lt;|&#0*60;|&#x0*3c;){2}\s*PRIVATE_COMPANION_SPLIT\s*(?:&gt;|&#0*62;|&#x0*3e;){2}"
    r"|\\<\\<\s*PRIVATE\s*_\s*COMPANION\s*_\s*SPLIT\s*\\>\\>"
    r"|\{\{\s*split_marker\s*\}\}|<<\s*PRIVATE\s*_\s*COMPANION\s*_\s*SPLIT\s*>>",
    re.IGNORECASE,
)
# Models occasionally insert a line break/space inside the marker, omit one
# angle bracket, or make a one-character typo.  Keep the candidate deliberately
# narrow: it must still be an angle-bracket token and the normalized value must
# be within a very small edit distance of the reserved marker.
_FUZZY_CANDIDATE = re.compile(
    r"(?:<\s*){0,2}<(?P<body>[^<>]{1,96}?)(?:>(?:\s*>)?(?:\s*>)?)", re.DOTALL)
_PAIRED_STRIKETHROUGH_PATTERN = r"~~(?:[^\s~](?:[^~]|~[^~])*?[^\s~]|[^\s~])~~"
_PAIRED_STRONG_PATTERN = r"\*\*(?:[^\s*](?:[^*]|\*[^*])*?[^\s*]|[^\s*])\*\*"
# Telegram MarkdownV2 spoiler (AstrBot sends Telegram text through
# telegramify_markdown, where `||…||` is live). CommonMark has no spoiler token,
# so a paired non-empty `||…||` keeps its paragraph whole; a stray `|` does not.
_PAIRED_SPOILER_PATTERN = r"\|\|(?:[^\s|](?:[^|]|\|[^|])*?[^\s|]|[^\s|])\|\|"
# CommonMark flanking rules do not close `~~`/`**` when CJK punctuation sits
# right before the closing delimiter followed by a CJK character (e.g. `！~~下`).
# Supplement AST inline tokens with paired non-empty `~~…~~` / `**…**` checks.
_PAIRED_INLINE_MARKUP_RE = re.compile(
    rf"{_PAIRED_STRIKETHROUGH_PATTERN}|{_PAIRED_STRONG_PATTERN}|{_PAIRED_SPOILER_PATTERN}"
)
_MARKDOWN = re.compile(
    r"(?m)^ {0,3}(?:>|[-+*] |\d+[.)] |#{1,6} |\||<[a-zA-Z!/])|^(?: {4}|\t)\S"
    rf"|`|[*_|]|{_PAIRED_STRIKETHROUGH_PATTERN}"
    r"|!?\[[^\n]*\]\(|<[a-zA-Z!/][^>\n]*>|(?m:^ {0,3}(?:[-*_] *){3,}$)"
)
_QUOTED = re.compile(r" {0,3}>")


def _marker_distance(left, right, limit=_FUZZY_MARKER_MAX_DISTANCE):
    """Return a bounded Levenshtein distance for one short protocol token."""
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    previous = list(range(len(right) + 1))
    for row, left_char in enumerate(left, 1):
        current = [row]
        for column, right_char in enumerate(right, 1):
            current.append(min(
                current[-1] + 1,
                previous[column] + 1,
                previous[column - 1] + (left_char != right_char),
            ))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def _normalize_fuzzy_candidate(match):
    value = html.unescape(match.group(0)).replace("\\", "")
    return "".join(value.split()).casefold()


def _repair_fuzzy_tokens(text):
    """Canonicalize only near-miss angle-bracket split markers.

    Placeholder/escaped forms retain their existing cleanup-only behavior.  A
    canonical replacement also removes accidental newlines inside a marker so
    the normal line-oriented boundary handling can process it.
    """
    if not text or LLM_SEGMENT_MARKER.casefold() in text.casefold():
        # The fast path still needs to remove an accidental newline between the
        # marker's two halves, so only skip the scan when there is no whitespace
        # in the candidate at all.
        if "\n" not in text and "\r" not in text and "\t" not in text:
            return text

    canonical = LLM_SEGMENT_MARKER.casefold()
    exact = tuple(_TOKENS.finditer(text))

    def replace(match):
        # An exact token may contain an angle-bracket substring that also looks
        # like a fuzzy candidate (notably the escaped ``\\<\\<...`` form).  Do
        # not let the fuzzy pass consume part of that already-supported token.
        if any(match.start() < known.end() and known.start() < match.end()
               and match.span() != known.span() for known in exact):
            return match.group(0)
        normalized = _normalize_fuzzy_candidate(match)
        if _marker_distance(normalized, canonical) <= _FUZZY_MARKER_MAX_DISTANCE:
            return LLM_SEGMENT_MARKER
        return match.group(0)

    return _FUZZY_CANDIDATE.sub(replace, text)


def _standalone_marker(line):
    """Whether a line contains exactly one boundary-capable marker."""
    stripped = line.strip()
    if not stripped:
        return False
    matches = tuple(_FUZZY_CANDIDATE.finditer(stripped))
    if len(matches) == 1 and matches[0].span() == (0, len(stripped)):
        return _marker_distance(_normalize_fuzzy_candidate(matches[0]),
                                LLM_SEGMENT_MARKER.casefold()) <= _FUZZY_MARKER_MAX_DISTANCE
    return stripped == LLM_SEGMENT_MARKER


def _token_matches(text):
    """Yield exact and accepted fuzzy tokens in source-text coordinates."""
    exact = tuple(_TOKENS.finditer(text))
    fuzzy = []
    canonical = LLM_SEGMENT_MARKER.casefold()
    for match in _FUZZY_CANDIDATE.finditer(text):
        if _marker_distance(_normalize_fuzzy_candidate(match), canonical) > _FUZZY_MARKER_MAX_DISTANCE:
            continue
        if any(match.start() < known.end() and known.start() < match.end() for known in exact):
            continue
        fuzzy.append(match)
    return tuple(sorted((*exact, *fuzzy), key=lambda match: (match.start(), match.end())))


def _has_markdown(text):
    # Underscores inside the reserved protocol are not italic/emphasis syntax.
    return _MARKDOWN.search(clean_tokens(text)) is not None


def markdown_ast_available() -> bool:
    """Return whether ``markdown_it`` CommonMark + table + strikethrough AST parsing is available."""
    return _MarkdownIt is not None


def _markdown_parser():
    global _MD_PARSER
    if not markdown_ast_available():
        return None
    if _MD_PARSER is None:
        _MD_PARSER = _MarkdownIt("commonmark").enable(["table", "strikethrough"])
    return _MD_PARSER


def _mask_tokens_preserving_lines(text: str) -> str:
    """Replace reserved split-marker spans with same-length non-markdown placeholders.

    Preserves exact line indices and character offsets so CommonMark AST line
    maps align 1-to-1 with ``text`` while underscores inside
    ``<<PRIVATE_COMPANION_SPLIT>>`` never trigger false emphasis tokens.
    """
    matches = _token_matches(text)
    if not matches:
        return text
    chars = list(text)
    for match in matches:
        for idx in range(match.start(), match.end()):
            if chars[idx] not in ("\r", "\n"):
                chars[idx] = "X"
    return "".join(chars)


def _merge_spans(spans):
    merged = []
    for start, end in sorted(spans):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _regex_protected_ranges(text, *, explicit=False):
    """Fallback regex/fence atomic guard used when ``markdown_it`` is unavailable."""
    ranges = []
    fence = None
    start = offset = paragraph = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        marker_line = False
        if (explicit and fence is None and not _QUOTED.match(body)
                and _standalone_marker(body)):
            marker_line = True
            if _has_markdown(text[paragraph:offset]):
                ranges.append((paragraph, offset))
            paragraph = offset + len(line)
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(fence[1]) + r",}[ \t]*", body):
                ranges.append((start, offset + len(line)))
                fence = None
        else:
            opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", body)
            if opening and not (opening[1][0] == "`" and "`" in opening[2]):
                fence = (opening[1][0], len(opening[1]))
                start = offset
        if marker_line:
            offset += len(line)
            continue
        if not body.strip():
            if _has_markdown(text[paragraph:offset]):
                ranges.append((paragraph, offset))
            paragraph = offset + len(line)
        offset += len(line)
    if fence:
        ranges.append((start, len(text)))
    if _has_markdown(text[paragraph:]):
        ranges.append((paragraph, len(text)))
    return tuple(ranges)


def _split_range_around_explicit_markers(ranges, marker_spans):
    """Carve standalone non-fenced/non-quoted explicit marker lines out of ranges without gaps."""
    if not marker_spans or not ranges:
        return tuple(ranges)
    current = list(ranges)
    for m_start, m_end in marker_spans:
        next_ranges = []
        for start, end in current:
            if m_end <= start or m_start >= end:
                next_ranges.append((start, end))
            else:
                if start < m_start:
                    next_ranges.append((start, m_start))
                if m_end < end:
                    next_ranges.append((m_end, end))
        current = next_ranges
    return tuple(current)


def _ast_protected_ranges(text, *, explicit=False):
    """Use MarkdownIt CommonMark + table + strikethrough AST tokens to keep Markdown atomic."""
    parser = _markdown_parser()
    if parser is None or not text:
        return None
    lines = text.splitlines(keepends=True)
    if not lines:
        return ()
    line_starts = []
    pos = 0
    for line in lines:
        line_starts.append(pos)
        pos += len(line)
    line_starts.append(len(text))

    # Identify standalone explicit boundary lines outside code fences and quotes
    # (V1's exact rule: fences and `>`-quoted lines keep markers literal; bare
    # standalone marker lines outside fences/quotes act as explicit boundaries).
    marker_line_indices = set()
    marker_spans = []
    if explicit:
        fence = None
        offset = 0
        for line_idx, line in enumerate(lines):
            body = line.rstrip("\r\n")
            if fence:
                if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(fence[1]) + r",}[ \t]*", body):
                    fence = None
            else:
                opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", body)
                if opening and not (opening[1][0] == "`" and "`" in opening[2]):
                    fence = (opening[1][0], len(opening[1]))
                elif not _QUOTED.match(body) and _standalone_marker(body):
                    marker_line_indices.add(line_idx)
                    marker_spans.append((offset, offset + len(line)))
            offset += len(line)

    # Mask reserved split-marker tokens so underscores never trigger false
    # emphasis, and replace non-fenced/non-quoted explicit boundary lines with
    # blank lines so CommonMark lazy continuation does not absorb the boundary
    # or following prose into a preceding blockquote/list.
    masked_lines = []
    for line_idx, line in enumerate(lines):
        if line_idx in marker_line_indices:
            body = line.rstrip("\r\n")
            ending = line[len(body):]
            masked_lines.append((" " * len(body)) + ending)
        else:
            masked_lines.append(_mask_tokens_preserving_lines(line))
    masked = "".join(masked_lines)
    tokens = parser.parse(masked)

    atomic_spans = []
    idx = 0
    total = len(tokens)
    while idx < total:
        token = tokens[idx]
        t_type = token.type
        t_map = token.map
        if token.level == 0 and t_map and len(t_map) == 2:
            l0 = max(0, min(t_map[0], len(lines)))
            l1 = max(l0, min(t_map[1], len(lines)))
            c_start, c_end = line_starts[l0], line_starts[l1]
            if t_type in _AST_ATOMIC_BLOCK_TYPES:
                atomic_spans.append((c_start, c_end))
            elif t_type == "paragraph_open":
                inline = tokens[idx + 1] if idx + 1 < total else None
                children = getattr(inline, "children", None) or ()
                if (any(child.type in _AST_PROTECTED_INLINE_TYPES for child in children)
                        or _PAIRED_INLINE_MARKUP_RE.search(masked[c_start:c_end]) is not None):
                    atomic_spans.append((c_start, c_end))
        idx += 1

    merged = _merge_spans(atomic_spans)
    if explicit and marker_spans:
        return _split_range_around_explicit_markers(merged, marker_spans)
    return merged


def protected_ranges(text, *, explicit=False, use_ast=True):
    """Keep Markdown tables, lists, code blocks, blockquotes, and structured inline spans atomic.

    Prefers ``MarkdownIt("commonmark").enable(["table", "strikethrough"])`` AST
    tokenization when installed, falling back cleanly to the conservative
    regex/fence scanner when ``markdown_it`` is unavailable or ``use_ast=False``.

    A bare explicit boundary line outside fences and blockquotes stays out of
    the returned ranges so V1's explicit boundary rule stays intact without
    leaving unprotected gaps.
    """
    if use_ast:
        try:
            ast_ranges = _ast_protected_ranges(text, explicit=explicit)
            if ast_ranges is not None:
                return ast_ranges
        except Exception:
            pass
    return _regex_protected_ranges(text, explicit=explicit)


def clean_tokens(text):
    # As in V1, an inline reserved token separates words instead of joining them.
    matches = _token_matches(text)
    if not matches:
        return text
    chunks, offset = [], 0
    for match in matches:
        chunks.append(text[offset:match.start()])
        chunks.append(" " if (match.start() and match.end() < len(text)
                               and not text[match.start() - 1].isspace()
                               and not text[match.end()].isspace()) else "")
        offset = match.end()
    chunks.append(text[offset:])
    return "".join(chunks)


def control_token_ranges(text):
    return tuple(match.span() for match in _token_matches(text))


def _shrink_after_marker(ranges, marker_start, marker_end):
    """Rebase protected ranges on text whose marker was just removed.

    ``protected_ranges`` measures the text it was given, marker included. Once the
    marker is deleted every later offset moves left, so a range that started after
    it must shift and a range that spanned it must stop where the marker began.
    Leaving the measured offsets in place would compare positions against the
    wrong characters and silently unprotect a block.
    """
    removed = marker_end - marker_start
    adjusted = []
    for start, end in ranges:
        if start >= marker_end:
            adjusted.append((start - removed, end - removed))
        elif end > marker_start:
            adjusted.append((start, marker_start))
        else:
            adjusted.append((start, end))
    return tuple(adjusted)


def controlled_parts(text, *, split_inline=False):
    """Return cleaned parts and whether V1's explicit boundary was present.

    Recover a marker attached to one side of its line, as V1 does. When
    ``split_inline`` is enabled for model-controlled replies, a recognized
    marker attached to both sides is treated as the same boundary with omitted
    line breaks. Quoted, fenced, escaped and placeholder forms remain
    cleanup-only. Retain all ordinary text, including whitespace, and never
    emit an empty part.
    """
    text = _repair_fuzzy_tokens(text)
    protected = protected_ranges(text, explicit=True)
    parts, current = [], []
    offset = 0
    for line in text.splitlines(keepends=True):
        is_protected = any(start <= offset < end for start, end in protected)
        if not is_protected and line.count(LLM_SEGMENT_MARKER) == 1:
            left, right = line.split(LLM_SEGMENT_MARKER)
            if split_inline or not (left.strip() and right.strip()):
                start = offset + len(left)
                protected = _shrink_after_marker(protected, start, start + len(LLM_SEGMENT_MARKER))
                # V1 trims the marker line's own indentation off both sides, so the
                # removed marker never leaves trailing spaces in the sent message.
                current.append(left.rstrip() if left.strip() else "")
                if left.strip() and not right.strip():
                    current.append(right)
                body = "".join(current)
                if body.strip():
                    parts.append(body)
                    current = []
                # The marker-only line is protocol, including its newline.
                if right.strip():
                    current.append(right.lstrip() if left.strip() else clean_tokens(right))
                offset += len(line)
                continue
        current.append(clean_tokens(line))
        offset += len(line)
    tail = "".join(current)
    if tail.strip():
        parts.append(tail)
    elif parts:
        parts[-1] += tail
    return tuple(parts), len(parts) > 1
