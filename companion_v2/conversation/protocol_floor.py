"""Pure-domain outbound protocol hard floor (streaming and non-streaming).

Guarantees that internal Companion transport markup (split markers, voice
wrappers/instructions/cues, expression/control tags, structural skip sentinels,
and provider DSML leakage) never leaks to end users or contaminates unmanaged
conversation history, while strictly preserving Markdown fenced and inline code
spans.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

import re

import regex

from .segment_control import (
    LLM_SEGMENT_MARKER,
    _token_matches,
    clean_tokens,
)
from .text_processing import (
    BOUNDARY_FLAG_TAG_NAME,
    CLOSING_TAG_NAME,
    REACTION_EXPRESSION_TAG_NAME,
    REPLY_TARGET_TAG_NAME,
    TURN_DONE_TAG_NAME,
    _CONTROL_SENTINEL_START,
    _PROTOCOL_GT,
    _PROTOCOL_LT,
    _STREAM_META_TAG_NAME,
    _STREAM_MEMBER_SAFETY_TAG_NAME,
    _STREAM_PERSONALITY_SYNC_TAG_NAME,
    _classify_stream_tag,
    _partial_protocol_match,
    _stream_close_pattern,
    markdown_code_runs,
    strip_internal_expression_protocol,
)
from .voice_markup import (
    VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT,
    VOICE_TAG_NAME_PATTERN,
    _BODY_CUES,
    _PAUSE_NAMES,
    strip_performance_controls,
    strip_turn_instructions,
)
from .voice_reply import strip_voice_markup

_BARE_KANA_STAGE_DIRECTION_RE = re.compile(
    r"(?<!\[)[\[［](?=[^\[\]［］\r\n]{1,28}[\u3040-\u30ff\u31f0-\u31ff])"
    r"[^\[\]［］\r\n]{2,28}[\]］](?!\]|\s*\()[ \t]?"
)


def _strip_bare_stage_directions(text: str) -> str:
    if type(text) is not str or not text:
        return text
    if ("[" not in text and "［" not in text) or not re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", text):
        return text
    return _BARE_KANA_STAGE_DIRECTION_RE.sub("", text)


# ---------------------------------------------------------------------------
# Protocol regex families (non-streaming + streaming)
# ---------------------------------------------------------------------------

_SPLIT_LT2 = r"(?:<<|＜＜|《《|\\<\\<|(?:&lt;|&#0*60;|&#x0*3c;){2})"
_SPLIT_GT2 = r"(?:>>|＞＞|》》|\\>\\>|(?:&gt;|&#0*62;|&#x0*3e;){2})"

_SPLIT_EXACT_OR_FAMILY_RE = re.compile(
    rf"{_SPLIT_LT2}\s*PRIVATE\s*_\s*COMPANION\s*_[A-Z0-9_:\s-]{{1,48}}?{_SPLIT_GT2}"
    r"|\{\{\s*split_marker\s*\}\}",
    re.IGNORECASE,
)

_SKIP_SENTINEL_RE = re.compile(
    rf"(?:"
    rf"{_PROTOCOL_LT}\s*p[\s._-]*c{{1,2}}[\s._-]*skip\b[^<>]*?(?:/\s*{_PROTOCOL_GT}|{_PROTOCOL_GT}\s*{_PROTOCOL_LT}\s*/\s*p[\s._-]*c{{1,2}}[\s._-]*skip\s*{_PROTOCOL_GT})"
    rf"|(?:\[\[|［［)\s*PC[\s._-]*SKIP\s*(?:\]\]|］］)"
    rf"|{_PROTOCOL_LT}\s*/?\s*p[\s._-]*c{{1,2}}[\s._-]*seg\b[^<>]*?/?\s*{_PROTOCOL_GT}"
    rf")",
    re.IGNORECASE,
)

_STRAY_VOICE_OR_INSTR_TAG_RE = re.compile(
    rf"(?:"
    rf"{VOICE_PROTOCOL_LT}\s*/?\s*{VOICE_TAG_NAME_PATTERN}(?=$|[^A-Za-z0-9_-])[^<>＞]*?/?\s*{VOICE_PROTOCOL_GT}"
    rf"|{VOICE_PROTOCOL_LT}\s*/?\s*p[\s._-]*c{{1,2}}[\s._-]*instr(?=$|[^A-Za-z0-9_-])[^<>＞]*?/?\s*{VOICE_PROTOCOL_GT}"
    rf")",
    re.IGNORECASE | re.DOTALL,
)

_EMPTY_LINES_AROUND_SPLIT_RE = re.compile(r"[ \t]*\r?\n[ \t]*")


def _all_split_spans(run: str) -> tuple[tuple[int, int], ...]:
    """Locate exact, escaped, fullwidth, generic family, and fuzzy split markers in *run*."""
    spans: list[tuple[int, int]] = [m.span() for m in _SPLIT_EXACT_OR_FAMILY_RE.finditer(run)]
    for m in _token_matches(run):
        spans.append(m.span())
    if not spans:
        return ()
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _strip_split_markers_from_run(run: str) -> str:
    """Strip all split-marker variants from a non-code prose run cleanly."""
    spans = _all_split_spans(run)
    if not spans:
        return run

    out: list[str] = []
    cursor = 0
    length = len(run)
    for start, end in spans:
        left = run[cursor:start]
        right_peek = run[end:]

        # Trim spaces/tabs directly adjacent to the removed marker on its line.
        left_trimmed = left.rstrip(" \t")
        # Consume trailing horizontal spaces after the marker.
        after_end = end
        while after_end < length and run[after_end] in " \t":
            after_end += 1

        # Determine whether there is visible text before and after this marker.
        has_before = bool("".join(out).strip() or left_trimmed.strip())
        # Check if any non-marker content remains after this marker.
        has_after = bool(right_peek.strip())

        # Consume at most one surrounding line break on each side of a standalone marker line.
        if left_trimmed.endswith("\r\n"):
            left_trimmed = left_trimmed[:-2]
        elif left_trimmed.endswith("\n"):
            left_trimmed = left_trimmed[:-1]

        if after_end < length:
            if run.startswith("\r\n", after_end):
                after_end += 2
            elif run[after_end] == "\n":
                after_end += 1

        out.append(left_trimmed)
        if has_before and has_after:
            # Ensure a clean single blank-line paragraph break between merged bubbles.
            joined_so_far = "".join(out)
            if not joined_so_far.endswith("\n\n"):
                if joined_so_far.endswith("\n"):
                    out.append("\n")
                else:
                    out.append("\n\n")
        cursor = after_end

    tail = run[cursor:]
    # If the marker was at the very start of this run and we emitted nothing yet,
    # drop only blank lines left directly after the removed leading marker.
    if not "".join(out).strip() and cursor > 0:
        tail = tail.lstrip("\r\n")
    out.append(tail)
    result = "".join(out)
    # Collapse excessive blank lines introduced by consecutive removed markers.
    result = re.sub(r"\n{3,}", "\n\n", result)
    if not result.strip():
        return ""
    return result


def _strip_skip_sentinels_from_run(run: str) -> str:
    if not run:
        return run
    cleaned = _SKIP_SENTINEL_RE.sub("", run)
    if cleaned != run and not cleaned.strip():
        return ""
    return cleaned


def _strip_stray_voice_tags_from_run(run: str) -> str:
    if not run:
        return run
    return _STRAY_VOICE_OR_INSTR_TAG_RE.sub("", run)


def _map_non_code_runs(text: str, transform) -> str:
    runs = list(markdown_code_runs(text))
    if not runs:
        return text
    changed = False
    out: list[str] = []
    for is_code, run in runs:
        if is_code:
            out.append(run)
        else:
            updated = transform(run)
            if updated != run:
                changed = True
            out.append(updated)
    return "".join(out) if changed else text


def strip_unhandled_companion_protocols(
    text: str,
    *,
    allow_split: bool = False,
    allow_voice: bool = False,
    allow_reply_target: bool = False,
) -> str:
    """Strip all unhandled Companion protocol families while preserving Markdown code spans.

    - Always strips expression/control/meta/closing/turn_done/boundary_flag/DSML
      tags (via :func:`strip_internal_expression_protocol`) and structural skip
      sentinels (``<pc_skip/>``, ``[[PC_SKIP]]``, ``<pc_seg/>``).
    - When ``allow_reply_target=False``, unwraps ``<pc_reply ...>`` tags.
    - When ``allow_split=False``, strips ``<<PRIVATE_COMPANION_SPLIT>>`` and all
      HTML-escaped, fullwidth, backslash-escaped, placeholder, and fuzzy variants.
    - When ``allow_voice=False``, strips ``<pc_tts>``/``</pc_tts>``,
      ``<pc_instr>...</pc_instr>``, stray voice tags, ``[pause]``/``<pause>``/
      body cues, ``[singsing]``, and bare kana stage directions while keeping
      authored visible speech text intact.
    - Fenced code blocks and inline code spans are preserved verbatim.
    """
    if type(text) is not str or not text:
        return text

    cleaned = text

    if not allow_split:
        # Strip split markers BEFORE generic control-block stripping so
        # HTML-escaped ``&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;`` cannot have
        # its second ``&lt;`` misparsed as an unclosed ``<private_companion_*>`` block.
        cleaned = _map_non_code_runs(cleaned, _strip_split_markers_from_run)

    cleaned = strip_internal_expression_protocol(
        cleaned,
        preserve_reply_target=bool(allow_reply_target),
    )

    cleaned = _map_non_code_runs(cleaned, _strip_skip_sentinels_from_run)

    if not allow_voice:
        cleaned = _map_non_code_runs(
            cleaned,
            lambda run: _strip_bare_stage_directions(
                _strip_stray_voice_tags_from_run(strip_voice_markup(run, singsing=True))
            ),
        )

    if not allow_split:
        # Second pass catches any split marker revealed after unwrapping emit calls.
        cleaned = _map_non_code_runs(cleaned, _strip_split_markers_from_run)

    if cleaned != text:
        if not cleaned.strip():
            return ""
        # Clean stray outer blank lines introduced when markers at the very top/bottom vanished.
        if text.startswith(cleaned[:1]) is False or text.endswith(cleaned[-1:]) is False:
            cleaned = cleaned.strip("\r\n")
    return cleaned


# ---------------------------------------------------------------------------
# Chunk-boundary-safe StreamingProtocolFloorFilter
# ---------------------------------------------------------------------------

_STREAM_FLOOR_TAG_NAME = (
    rf"(?:{REACTION_EXPRESSION_TAG_NAME}"
    rf"|{CLOSING_TAG_NAME}"
    rf"|{TURN_DONE_TAG_NAME}"
    rf"|{BOUNDARY_FLAG_TAG_NAME}"
    rf"|{VOICE_TAG_NAME_PATTERN}"
    rf"|{REPLY_TARGET_TAG_NAME}"
    rf"|{_STREAM_META_TAG_NAME}"
    rf"|{_STREAM_MEMBER_SAFETY_TAG_NAME}"
    rf"|{_STREAM_PERSONALITY_SYNC_TAG_NAME}"
    rf"|p[\s._-]*c{{1,2}}[\s._-]*(?:instr|skip|seg)"
    rf"|thinking|think"
    rf"|system_reminder|timer|private_companion_context|core_memory|reference_data"
    rf"|(?:pc_|private_companion_(?!split(?![A-Za-z0-9_-])))[A-Za-z0-9_-]+)"
)

_STREAM_FLOOR_TAG_RE = regex.compile(
    rf"(?<!<){_PROTOCOL_LT}\s*(?P<close>/)?\s*(?P<name>{_STREAM_FLOOR_TAG_NAME})"
    rf"(?=$|[^A-Za-z0-9_-])(?P<attrs>[^<>]*?)(?P<self>/)?\s*{_PROTOCOL_GT}",
    regex.IGNORECASE | regex.DOTALL,
)

_STREAM_DSML_OPEN_RE = regex.compile(
    r"(?:<|＜|&lt;)\s*(?P<close>/\s*)?(?:[|｜]\s*){1,4}DSML(?:[|｜]\s*){1,4}"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_.-]*)?[^<>]*?(?:>|＞|&gt;)",
    regex.IGNORECASE | regex.DOTALL,
)

_STREAM_SPLIT_RE = regex.compile(
    rf"(?:{_SPLIT_LT2}\s*PRIVATE\s*_\s*COMPANION\s*_[A-Z0-9_:\s-]{{1,48}}?{_SPLIT_GT2}"
    r"|\{\{\s*split_marker\s*\}\})",
    regex.IGNORECASE,
)

_STREAM_BRACKET_SKIP_RE = regex.compile(
    r"(?:\[\[|［［)\s*PC[\s._-]*SKIP\s*(?:\]\]|］］)",
    regex.IGNORECASE,
)

_STREAM_VOICE_CUE_RE = regex.compile(
    rf"(?:{VOICE_PROTOCOL_LT}\s*/?\s*(?:{'|'.join(_PAUSE_NAMES)})(?=[\s/>\uff1e&]|\Z)[^<\r\n]*?{VOICE_PROTOCOL_GT}"
    rf"|(?<!\[)\[(?:{'|'.join(sorted(set(_BODY_CUES) | {'singsing'}, key=len, reverse=True))})\](?!\]|\s*\()"
    rf"|(?<!\[)[\[［](?=[^\[\]［］\r\n]{{1,28}}[\u3040-\u30ff\u31f0-\u31ff])[^\[\]［］\r\n]{{2,28}}[\]］](?!\]|\s*\()[ \t]?)",
    regex.IGNORECASE,
)

# Unified single-pass partial-capable scanner for non-code streaming segments.
_MAX_PENDING_TAIL = 140


def _build_stream_scanner(*, allow_split: bool, allow_voice: bool):
    branches: list[str] = []
    if not allow_split:
        # Match split markers first so HTML-escaped ``&lt;&lt;PRIVATE_COMPANION_SPLIT&gt;&gt;``
        # is never partially matched as an opening ``<private_companion_*>`` block.
        branches.append(rf"(?P<split>{_STREAM_SPLIT_RE.pattern})")
    branches.extend((
        rf"(?P<dsml>{_STREAM_DSML_OPEN_RE.pattern})",
        rf"(?P<tag>{_STREAM_FLOOR_TAG_RE.pattern})",
        rf"(?P<bskip>{_STREAM_BRACKET_SKIP_RE.pattern})",
    ))
    if not allow_voice:
        branches.append(rf"(?P<vcue>{_STREAM_VOICE_CUE_RE.pattern})")
    return regex.compile("|".join(branches), regex.IGNORECASE | regex.DOTALL)


_SCANNER_CACHE: dict[tuple[bool, bool], object] = {}


def _stream_scanner(*, allow_split: bool, allow_voice: bool):
    key = (bool(allow_split), bool(allow_voice))
    compiled = _SCANNER_CACHE.get(key)
    if compiled is None:
        compiled = _build_stream_scanner(allow_split=key[0], allow_voice=key[1])
        _SCANNER_CACHE[key] = compiled
    return compiled


# Conservative check for a dangling partial token prefix at the very end of a chunk
# when regex partial matching needs an extra safety net (e.g. a bare `<`, `&`, `\`, `{`, `[`).
_PARTIAL_HEAD_TOKENS = (
    "<", "＜", "《", "&lt;", "&#", "\\<", "{{", "[[", "［",
)


def _trailing_partial_start(text: str, *, allow_split: bool, allow_voice: bool) -> int | None:
    """Return index of the earliest possible incomplete protocol prefix at end of *text*, or None."""
    if not text:
        return None
    tail_window = max(0, len(text) - _MAX_PENDING_TAIL)
    segment = text[tail_window:]

    # Check explicit multi-char partial heads from right to left.
    # 1. Incomplete split / HTML entity / backslash / placeholder / skip / XML tag.
    for idx in range(len(segment)):
        sub = segment[idx:]
        ch = sub[0]
        if ch in ("<", "＜", "《"):
            # Wait if no closing angle bracket yet and looks like a protocol head.
            if ">" not in sub and "＞" not in sub and "》" not in sub:
                if _looks_like_protocol_angle_head(sub, allow_split=allow_split, allow_voice=allow_voice):
                    return tail_window + idx
        elif ch == "&" and ";" not in sub and len(sub) <= 10:
            if any(ent.startswith(sub.lower()) for ent in ("&lt;", "&#60;", "&#060;", "&#x3c;", "&#x03c;")):
                return tail_window + idx
        elif ch == "\\" and not allow_split and len(sub) <= 64:
            if sub == "\\" or sub.startswith("\\<"):
                if "\\>" not in sub:
                    return tail_window + idx
        elif ch == "{" and not allow_split and len(sub) <= 24:
            if sub == "{" or sub.startswith("{{"):
                if "}}" not in sub and "{{split_marker}}".startswith(re.sub(r"\s+", "", sub.lower())):
                    return tail_window + idx
        elif ch in ("[", "［"):
            if "]" not in sub and "］" not in sub and "\n" not in sub and "\r" not in sub and len(sub) <= 36:
                norm = sub.replace("［", "[").upper()
                if norm == "[" or norm.startswith("[[") and "[[PC_SKIP]]".startswith(re.sub(r"\s+", "", norm)):
                    return tail_window + idx
                if not allow_voice and _looks_like_voice_cue_head(sub):
                    return tail_window + idx
    return None


def _looks_like_protocol_angle_head(sub: str, *, allow_split: bool, allow_voice: bool) -> bool:
    norm = sub.replace("＜", "<").replace("《", "<").lstrip()
    if not norm:
        return False
    if norm in ("<", "<<", "</", "< "):
        return True
    if not allow_split and norm.startswith("<<"):
        body = re.sub(r"\s+", "", norm[2:]).upper()
        return (not body) or "PRIVATE_COMPANION_SPLIT".startswith(body) or body.startswith("PRIVATE_COMPANION_")
    inner = norm[1:].lstrip()
    if inner.startswith("/"):
        inner = inner[1:].lstrip()
    if not inner:
        return True
    low = inner.lower()
    if low[0] in ("|", "｜"):
        return True
    prefixes = (
        "pc_", "pc", "pcc", "private_companion", "personality", "think", "thinking",
        "system_reminder", "timer", "core_memory", "reference_data", "tts",
    )
    if not allow_voice:
        prefixes = prefixes + _PAUSE_NAMES
    return any(p.startswith(low) or low.startswith(p) for p in prefixes)


def _looks_like_voice_cue_head(sub: str) -> bool:
    inner = sub[1:]
    if not inner:
        return True
    low = inner.lower()
    # Known ASCII/Chinese body cues prefix check
    for cue in (*_BODY_CUES, "singsing"):
        if cue.startswith(low):
            return True
    # Bare Japanese kana stage direction prefix (contains kana or starts with kanji/kana up to 28 chars)
    if re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", inner):
        return True
    # Short CJK bracket could turn into a kana stage direction like `[気だるげに]` after `[気`
    if len(inner) <= 8 and all(
        ("\u4e00" <= c <= "\u9fff") or ("\u3040" <= c <= "\u30ff") or c in "、，・ "
        for c in inner
    ):
        return True
    return False


class StreamingProtocolFloorFilter:
    """Chunk-boundary-safe streaming filter stripping unhandled Companion protocols.

    - Buffers ONLY short partial protocol prefixes (e.g. ``<<PRIVATE_``, ``<pc_``,
      ``[[PC_``) across chunks so visible prose streams with zero turn-buffering.
    - Tracks Markdown fenced code blocks (```` ``` ```` / ``~~~``) and inline code
      spans (`` `...` ``) across chunk boundaries so code examples stay verbatim.
    - Strips split markers, voice tags/instructions/cues, expression/control tags,
      structural skip sentinels, and DSML blocks outside code spans.
    """

    def __init__(
        self,
        *,
        allow_split: bool = False,
        allow_voice: bool = False,
        allow_reply_target: bool = False,
    ) -> None:
        self.allow_split = bool(allow_split)
        self.allow_voice = bool(allow_voice)
        self.allow_reply_target = bool(allow_reply_target)
        self._scanner = _stream_scanner(
            allow_split=self.allow_split,
            allow_voice=self.allow_voice,
        )
        self._pending = ""
        self._inside_block = False
        self._block_close_pattern = None
        self._dsml_depth = 0

        # Markdown code span / fence tracking across chunk boundaries
        self._at_line_start = True
        self._fence: tuple[str, int] | None = None
        self._fence_line_buf = ""
        self._inline_ticks = 0
        self._pending_open_ticks = ""
        self._pending_close_ticks = ""

        # Split-marker paragraph smoothing state
        self._emitted_any_visible = False
        self._trailing_newlines = 0
        self._pending_split_sep = False
        self._swallow_leading_nl_after_split = False

    def _emit_visible(self, out: list[str], text: str, *, literal_code: bool = False) -> None:
        if not text:
            return
        if not literal_code:
            if self._swallow_leading_nl_after_split:
                if text.startswith("\r\n"):
                    text = text[2:]
                    self._swallow_leading_nl_after_split = False
                elif text.startswith("\n"):
                    text = text[1:]
                    self._swallow_leading_nl_after_split = False
                elif text.strip(" \t"):
                    self._swallow_leading_nl_after_split = False
                else:
                    # Pure horizontal spaces right after split marker: drop while awaiting newline.
                    return
            if not text:
                return
            if self._pending_split_sep and text.strip():
                self._pending_split_sep = False
                if self._emitted_any_visible:
                    if self._trailing_newlines == 0:
                        out.append("\n\n")
                    elif self._trailing_newlines == 1:
                        out.append("\n")
                    self._trailing_newlines = 2
                text = text.lstrip("\r\n")
                if not text:
                    return
        out.append(text)
        if text.strip():
            self._emitted_any_visible = True
        if text.endswith("\n\n"):
            self._trailing_newlines = 2
        elif text.endswith("\n"):
            self._trailing_newlines = min(2, self._trailing_newlines + 1) if not text[:-1].strip() else 1
        elif text.strip():
            self._trailing_newlines = 0

    def _process_prose(self, text: str, out: list[str], *, final: bool = False) -> None:
        buf = self._pending + text
        self._pending = ""

        while buf:
            if self._inside_block:
                closing = _partial_protocol_match(self._block_close_pattern, buf)
                if closing is None or closing.partial:
                    self._pending = buf
                    return
                buf = buf[closing.end():]
                self._inside_block = False
                self._block_close_pattern = None
                continue

            if self._dsml_depth > 0:
                dsml_m = _partial_protocol_match(_STREAM_DSML_OPEN_RE, buf)
                if dsml_m is None or dsml_m.partial:
                    self._pending = buf
                    return
                if dsml_m.group("close"):
                    self._dsml_depth = max(0, self._dsml_depth - 1)
                else:
                    self._dsml_depth += 1
                buf = buf[dsml_m.end():]
                continue

            match = _partial_protocol_match(self._scanner, buf)
            if match is None:
                if not final:
                    hold_idx = _trailing_partial_start(
                        buf,
                        allow_split=self.allow_split,
                        allow_voice=self.allow_voice,
                    )
                    if hold_idx is not None:
                        self._emit_visible(out, buf[:hold_idx])
                        self._pending = buf[hold_idx:]
                        return
                self._emit_visible(out, buf)
                return

            if match.partial:
                self._emit_visible(out, buf[:match.start()])
                self._pending = buf[match.start():]
                return

            before = buf[:match.start()]
            # If this is a split marker, avoid emitting trailing spaces/tabs before it.
            if match.group("split") is not None:
                before = before.rstrip(" \t")
            self._emit_visible(out, before)
            raw = match.group(0)
            buf = buf[match.end():]

            if match.group("split") is not None:
                if self._emitted_any_visible:
                    self._pending_split_sep = True
                self._swallow_leading_nl_after_split = True
                continue

            if match.group("bskip") is not None:
                continue

            if match.group("vcue") is not None:
                continue

            if match.group("dsml") is not None:
                if not re.search(r"<\s*/|＜\s*/|&lt;\s*/", raw, re.I):
                    self._dsml_depth += 1
                continue

            # Matched a <pc_*> / <tts> / <think> / ... control tag.
            is_close = bool(match.group("close"))
            is_self = bool(match.group("self"))
            raw_name = match.group("name") or ""
            norm_name = re.sub(r"[\s._-]+", "", raw_name.casefold())

            if norm_name in {"pcskip", "pccskip", "pcseg", "pccseg"}:
                if not is_close and not is_self and norm_name in {"pcskip", "pccskip"}:
                    self._inside_block = True
                    self._block_close_pattern = _stream_close_pattern(r"p[\s._-]*c{1,2}[\s._-]*skip")
                continue

            if norm_name in {"pcinstr", "pccinstr"}:
                if not is_close and not is_self:
                    self._inside_block = True
                    self._block_close_pattern = _stream_close_pattern(r"p[\s._-]*c{1,2}[\s._-]*instr")
                continue

            kind, _canonical, close_family = _classify_stream_tag(raw_name)
            if kind == "voice":
                if self.allow_voice:
                    self._emit_visible(out, raw)
                # Otherwise drop wrapper tag and keep inner prose streaming!
                continue

            if kind == "reply_target":
                if self.allow_reply_target:
                    self._emit_visible(out, raw)
                continue

            if kind == "closing":
                continue

            if is_close or is_self:
                continue

            self._inside_block = True
            self._block_close_pattern = _stream_close_pattern(close_family)

    def feed(self, text: str) -> str:
        """Process one streaming chunk and return clean visible text ready to emit."""
        if type(text) is not str or not text:
            return ""
        out: list[str] = []
        prose_buf: list[str] = []

        def flush_prose():
            if prose_buf:
                chunk_prose = "".join(prose_buf)
                prose_buf.clear()
                self._process_prose(chunk_prose, out, final=False)

        idx = 0
        n = len(text)
        while idx < n:
            ch = text[idx]

            # Case 0: Finish a backtick delimiter run split across chunk boundaries.
            if self._pending_open_ticks:
                if ch == "`":
                    run_end = idx
                    while run_end < n and text[run_end] == "`":
                        run_end += 1
                    self._pending_open_ticks += text[idx:run_end]
                    idx = run_end
                    continue
                ticks = self._pending_open_ticks
                self._pending_open_ticks = ""
                self._inline_ticks = len(ticks)
                self._emit_visible(out, ticks, literal_code=True)
                self._at_line_start = False

            if self._pending_close_ticks:
                if ch == "`":
                    run_end = idx
                    while run_end < n and text[run_end] == "`":
                        run_end += 1
                    self._pending_close_ticks += text[idx:run_end]
                    idx = run_end
                    continue
                ticks = self._pending_close_ticks
                self._pending_close_ticks = ""
                self._emit_visible(out, ticks, literal_code=True)
                if len(ticks) == self._inline_ticks:
                    self._inline_ticks = 0
                self._at_line_start = False

            # Case 1: Inside a Markdown fenced code block.
            if self._fence is not None:
                if self._at_line_start:
                    self._fence_line_buf += ch
                    if ch == "\n":
                        body = self._fence_line_buf.rstrip("\r\n")
                        self._emit_visible(out, self._fence_line_buf, literal_code=True)
                        fence_ch, fence_len = self._fence
                        if re.fullmatch(
                            r" {0,3}" + re.escape(fence_ch) + "{" + str(fence_len) + r",}[ \t]*",
                            body,
                        ):
                            self._fence = None
                        self._fence_line_buf = ""
                        self._at_line_start = True
                    else:
                        # Still reading a potential closing line; emit immediately if it can't close.
                        fence_ch, _ = self._fence
                        if not re.fullmatch(r" {0,3}" + re.escape(fence_ch) + r"*[ \t]*\r?", self._fence_line_buf):
                            self._emit_visible(out, self._fence_line_buf, literal_code=True)
                            self._fence_line_buf = ""
                            self._at_line_start = False
                else:
                    self._emit_visible(out, ch, literal_code=True)
                    if ch == "\n":
                        self._at_line_start = True
                idx += 1
                continue

            # Case 2: Inside an inline backtick code span.
            if self._inline_ticks > 0:
                if ch == "`":
                    run_end = idx
                    while run_end < n and text[run_end] == "`":
                        run_end += 1
                    ticks = text[idx:run_end]
                    if run_end == n:
                        self._pending_close_ticks = ticks
                    else:
                        self._emit_visible(out, ticks, literal_code=True)
                        if len(ticks) == self._inline_ticks:
                            self._inline_ticks = 0
                        self._at_line_start = False
                    idx = run_end
                    continue
                self._emit_visible(out, ch, literal_code=True)
                self._at_line_start = (ch == "\n")
                idx += 1
                continue

            # Case 3: Normal prose (outside code spans) — detect fence opening or inline backticks.
            if not self._inside_block and self._dsml_depth == 0:
                if self._at_line_start and (ch in (" ", "`", "~") or self._fence_line_buf):
                    self._fence_line_buf += ch
                    if ch == "\n":
                        body = self._fence_line_buf.rstrip("\r\n")
                        opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", body)
                        if opening and not (opening[1][0] == "`" and "`" in opening[2]):
                            flush_prose()
                            if self._pending:
                                self._process_prose("", out, final=True)
                            self._fence = (opening[1][0], len(opening[1]))
                            self._emit_visible(out, self._fence_line_buf, literal_code=True)
                        else:
                            prose_buf.append(self._fence_line_buf)
                        self._fence_line_buf = ""
                        self._at_line_start = True
                        idx += 1
                        continue
                    # Keep buffering ONLY while it could still become a valid opening fence line.
                    if re.fullmatch(r" {0,3}(?:`{0,}|~{0,})", self._fence_line_buf) or re.match(
                        r" {0,3}(?:`{3,}|~{3,})[^\n]*", self._fence_line_buf
                    ):
                        # Wait for newline once >=3 fence chars seen, or keep short indent prefix (<=3 spaces).
                        if len(self._fence_line_buf) <= 3 and set(self._fence_line_buf) <= {" "}:
                            idx += 1
                            continue
                        if re.match(r" {0,3}(?:`+|~+)", self._fence_line_buf):
                            idx += 1
                            continue
                    # Not a fence line — release buffered chars to prose!
                    released = self._fence_line_buf
                    self._fence_line_buf = ""
                    # Re-check if released starts with 1-2 inline backticks!
                    if "`" in released:
                        # Process released through inline backtick logic below by splicing.
                        text = released + text[idx + 1:]
                        n = len(text)
                        idx = 0
                        self._at_line_start = False
                        continue
                    prose_buf.append(released)
                    self._at_line_start = False
                    idx += 1
                    continue

                if ch == "`":
                    flush_prose()
                    # Flush any non-protocol pending text before entering inline code.
                    if self._pending:
                        self._process_prose("", out, final=True)
                    run_end = idx
                    while run_end < n and text[run_end] == "`":
                        run_end += 1
                    ticks = text[idx:run_end]
                    if run_end == n:
                        self._pending_open_ticks = ticks
                    else:
                        self._inline_ticks = len(ticks)
                        self._emit_visible(out, ticks, literal_code=True)
                        self._at_line_start = False
                    idx = run_end
                    continue

            prose_buf.append(ch)
            self._at_line_start = (ch == "\n")
            idx += 1

        flush_prose()
        return "".join(out)

    def flush_segment(self) -> str:
        """Flush safe buffered text before a non-text component without closing the stream."""
        out: list[str] = []
        if self._pending_open_ticks:
            ticks = self._pending_open_ticks
            self._pending_open_ticks = ""
            self._inline_ticks = len(ticks)
            self._emit_visible(out, ticks, literal_code=True)
            self._at_line_start = False
        if self._pending_close_ticks:
            ticks = self._pending_close_ticks
            self._pending_close_ticks = ""
            self._emit_visible(out, ticks, literal_code=True)
            if len(ticks) == self._inline_ticks:
                self._inline_ticks = 0
            self._at_line_start = False
        if self._fence_line_buf:
            if self._fence is not None:
                self._emit_visible(out, self._fence_line_buf, literal_code=True)
            else:
                self._process_prose(self._fence_line_buf, out, final=False)
            self._fence_line_buf = ""
        if not self._inside_block and self._dsml_depth == 0 and self._pending:
            # Flush only if pending is NOT a recognizable truncated protocol head.
            if _trailing_partial_start(
                self._pending,
                allow_split=self.allow_split,
                allow_voice=self.allow_voice,
            ) is None:
                pending = self._pending
                self._pending = ""
                self._emit_visible(out, pending)
        return "".join(out)

    def finish(self) -> str:
        """Finalize stream and emit any safe residual plain text (dropping incomplete protocol tails)."""
        out: list[str] = []
        if self._pending_open_ticks:
            ticks = self._pending_open_ticks
            self._pending_open_ticks = ""
            self._emit_visible(out, ticks, literal_code=True)
        if self._pending_close_ticks:
            ticks = self._pending_close_ticks
            self._pending_close_ticks = ""
            self._emit_visible(out, ticks, literal_code=True)
            if len(ticks) == self._inline_ticks:
                self._inline_ticks = 0
        if self._fence_line_buf:
            buf = self._fence_line_buf
            self._fence_line_buf = ""
            if self._fence is not None:
                self._emit_visible(out, buf, literal_code=True)
            else:
                self._process_prose(buf, out, final=True)
        pending = self._pending
        inside_block = self._inside_block
        inside_dsml = self._dsml_depth > 0
        self._pending = ""
        self._inside_block = False
        self._block_close_pattern = None
        self._dsml_depth = 0
        self._pending_split_sep = False
        self._swallow_leading_nl_after_split = False

        if pending:
            if inside_block or inside_dsml:
                match = re.search(_CONTROL_SENTINEL_START, pending)
                if match is not None:
                    recovered = strip_unhandled_companion_protocols(
                        pending[match.start():],
                        allow_split=self.allow_split,
                        allow_voice=self.allow_voice,
                        allow_reply_target=self.allow_reply_target,
                    )
                    if recovered:
                        self._emit_visible(out, recovered)
            else:
                cleaned = strip_unhandled_companion_protocols(
                    pending,
                    allow_split=self.allow_split,
                    allow_voice=self.allow_voice,
                    allow_reply_target=self.allow_reply_target,
                )
                # Drop dangling incomplete protocol heads at EOF (e.g. truncated `<<PRIVATE_COMPANION_`).
                if cleaned and _looks_like_truncated_protocol_eof(
                    cleaned,
                    allow_split=self.allow_split,
                    allow_voice=self.allow_voice,
                ):
                    cleaned = ""
                if cleaned:
                    self._emit_visible(out, cleaned)
        return "".join(out)


def _looks_like_truncated_protocol_eof(text: str, *, allow_split: bool, allow_voice: bool) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    norm = stripped.replace("＜", "<").replace("《", "<")
    if not allow_split and norm.startswith("<<") and ">" not in norm:
        body = re.sub(r"\s+", "", norm[2:]).upper()
        if body and ("PRIVATE_COMPANION_SPLIT".startswith(body) or body.startswith("PRIVATE_COMPANION_")):
            return True
    if norm.startswith("<") and ">" not in norm:
        inner = norm[1:].lstrip("/").strip().lower()
        if any(inner.startswith(p) for p in ("pc_", "pcc_", "private_companion_", "personality_sync")):
            return True
        if not allow_voice and inner in ("pc_tts", "pc_instr", "pc_voice"):
            return True
    if stripped.replace("［", "[").upper().startswith("[[PC_SKIP") and "]" not in stripped:
        return True
    return False


__all__ = [
    "StreamingProtocolFloorFilter",
    "strip_unhandled_companion_protocols",
]
