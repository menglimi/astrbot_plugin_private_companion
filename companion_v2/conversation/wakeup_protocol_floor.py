"""Pure-domain outbound protocol hard floor for host wakeup turns.

Strips unhandled Companion transport markers (split sentinels, voice wrappers
and instructions, skip/segment sentinels, reply-target tags, expression/control
tags, and DSML blocks) from host ``AgentWakeupEvent`` responses in both
non-streaming and streaming delivery, while strictly preserving Markdown fenced
and inline code spans.

Pure-domain module with zero host adapter dependencies.
"""

from __future__ import annotations

import re

import regex

from .segment_control import _token_matches
from .text_processing import (
    BOUNDARY_FLAG_TAG_NAME,
    CLOSING_TAG_NAME,
    REACTION_EXPRESSION_TAG_NAME,
    REPLY_TARGET_TAG_NAME,
    TURN_DONE_TAG_NAME,
    _CONTROL_SENTINEL_START,
    _PROTOCOL_GT,
    _PROTOCOL_LT,
    _STREAM_MEMBER_SAFETY_TAG_NAME,
    _STREAM_META_TAG_NAME,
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
)
from .voice_reply import strip_voice_markup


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

_BARE_KANA_STAGE_DIRECTION_RE = re.compile(
    r"(?<!\[)[\[［](?=[^\[\]［］\r\n]{1,28}[\u3040-\u30ff\u31f0-\u31ff])"
    r"[^\[\]［］\r\n]{2,28}[\]］](?!\]|\s*\()[ \t]?"
)


def _all_split_spans(run: str) -> tuple[tuple[int, int], ...]:
    spans: list[tuple[int, int]] = [m.span() for m in _SPLIT_EXACT_OR_FAMILY_RE.finditer(run)]
    for match in _token_matches(run):
        spans.append(match.span())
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
    spans = _all_split_spans(run)
    if not spans:
        return run

    out: list[str] = []
    cursor = 0
    length = len(run)
    for start, end in spans:
        left = run[cursor:start]
        right_peek = run[end:]
        left_trimmed = left.rstrip(" \t")
        after_end = end
        while after_end < length and run[after_end] in " \t":
            after_end += 1

        has_before = bool("".join(out).strip() or left_trimmed.strip())
        has_after = bool(right_peek.strip())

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
            joined_so_far = "".join(out)
            if not joined_so_far.endswith("\n\n"):
                out.append("\n" if joined_so_far.endswith("\n") else "\n\n")
        cursor = after_end

    tail = run[cursor:]
    if not "".join(out).strip() and cursor > 0:
        tail = tail.lstrip("\r\n")
    out.append(tail)
    result = re.sub(r"\n{3,}", "\n\n", "".join(out))
    return result if result.strip() else ""


def _strip_skip_sentinels_from_run(run: str) -> str:
    if not run:
        return run
    cleaned = _SKIP_SENTINEL_RE.sub("", run)
    if cleaned != run and not cleaned.strip():
        return ""
    return cleaned


def _strip_bare_stage_directions(run: str) -> str:
    if not run or ("[" not in run and "［" not in run):
        return run
    if not re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", run):
        return run
    return _BARE_KANA_STAGE_DIRECTION_RE.sub("", run)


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


def strip_wakeup_companion_protocols(text: str) -> str:
    """Strip unhandled Companion protocol tags from a host wakeup reply while keeping Markdown code."""
    if type(text) is not str or not text:
        return text

    cleaned = _map_non_code_runs(text, _strip_split_markers_from_run)
    cleaned = strip_internal_expression_protocol(cleaned, preserve_reply_target=False)
    cleaned = _map_non_code_runs(cleaned, _strip_skip_sentinels_from_run)

    text_cf = text.casefold()
    has_leaked_voice_tags = (
        "<pc_tts" in text_cf or "</pc_tts" in text_cf or "<pc_instr" in text_cf
    )

    def _clean_voice(run: str) -> str:
        out = _STRAY_VOICE_OR_INSTR_TAG_RE.sub("", strip_voice_markup(run, singsing=True))
        if has_leaked_voice_tags:
            out = _strip_bare_stage_directions(out)
        return out

    cleaned = _map_non_code_runs(cleaned, _clean_voice)
    cleaned = _map_non_code_runs(cleaned, _strip_split_markers_from_run)

    if cleaned != text:
        if not cleaned.strip():
            return ""
        if not text.startswith(cleaned[:1]) or not text.endswith(cleaned[-1:]):
            cleaned = cleaned.strip("\r\n")
    return cleaned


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
    rf"|system_reminder|timer|private_companion_context|proactive_moment|core_memory|reference_data"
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

_STREAM_SCANNER = regex.compile(
    "|".join((
        rf"(?P<split>{_STREAM_SPLIT_RE.pattern})",
        rf"(?P<dsml>{_STREAM_DSML_OPEN_RE.pattern})",
        rf"(?P<tag>{_STREAM_FLOOR_TAG_RE.pattern})",
        rf"(?P<bskip>{_STREAM_BRACKET_SKIP_RE.pattern})",
        rf"(?P<vcue>{_STREAM_VOICE_CUE_RE.pattern})",
    )),
    regex.IGNORECASE | regex.DOTALL,
)

_MAX_PENDING_TAIL = 140


def _looks_like_protocol_angle_head(sub: str) -> bool:
    norm = sub.replace("＜", "<").replace("《", "<").lstrip()
    if not norm:
        return False
    if norm in ("<", "<<", "</", "< "):
        return True
    if norm.startswith("<<"):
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
        *_PAUSE_NAMES,
    )
    return any(p.startswith(low) or low.startswith(p) for p in prefixes)


def _looks_like_voice_cue_head(sub: str) -> bool:
    inner = sub[1:]
    if not inner:
        return True
    low = inner.lower()
    for cue in (*_BODY_CUES, "singsing"):
        if cue.startswith(low):
            return True
    if re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", inner):
        return True
    if len(inner) <= 8 and all(
        ("\u4e00" <= c <= "\u9fff") or ("\u3040" <= c <= "\u30ff") or c in "、，・ "
        for c in inner
    ):
        return True
    return False


def _trailing_partial_start(text: str) -> int | None:
    if not text:
        return None
    tail_window = max(0, len(text) - _MAX_PENDING_TAIL)
    segment = text[tail_window:]
    for idx in range(len(segment)):
        sub = segment[idx:]
        ch = sub[0]
        if ch in ("<", "＜", "《"):
            if ">" not in sub and "＞" not in sub and "》" not in sub:
                if _looks_like_protocol_angle_head(sub):
                    return tail_window + idx
        elif ch == "&" and ";" not in sub and len(sub) <= 10:
            if any(ent.startswith(sub.lower()) for ent in ("&lt;", "&#60;", "&#060;", "&#x3c;", "&#x03c;")):
                return tail_window + idx
        elif ch == "\\" and len(sub) <= 64:
            if (sub == "\\" or sub.startswith("\\<")) and "\\>" not in sub:
                return tail_window + idx
        elif ch == "{" and len(sub) <= 24:
            if (sub == "{" or sub.startswith("{{")) and "}}" not in sub:
                if "{{split_marker}}".startswith(re.sub(r"\s+", "", sub.lower())):
                    return tail_window + idx
        elif ch in ("[", "［"):
            if "]" not in sub and "］" not in sub and "\n" not in sub and "\r" not in sub and len(sub) <= 36:
                norm = sub.replace("［", "[").upper()
                if norm == "[" or (norm.startswith("[[") and "[[PC_SKIP]]".startswith(re.sub(r"\s+", "", norm))):
                    return tail_window + idx
                if _looks_like_voice_cue_head(sub):
                    return tail_window + idx
    return None


def _looks_like_truncated_protocol_eof(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    norm = stripped.replace("＜", "<").replace("《", "<")
    if norm.startswith("<<") and ">" not in norm:
        body = re.sub(r"\s+", "", norm[2:]).upper()
        if body and ("PRIVATE_COMPANION_SPLIT".startswith(body) or body.startswith("PRIVATE_COMPANION_")):
            return True
    if norm.startswith("<") and ">" not in norm:
        inner = norm[1:].lstrip("/").strip().lower()
        if any(inner.startswith(p) for p in ("pc_", "pcc_", "private_companion_", "personality_sync")):
            return True
        if inner in ("pc_tts", "pc_instr", "pc_voice"):
            return True
    if stripped.replace("［", "[").upper().startswith("[[PC_SKIP") and "]" not in stripped:
        return True
    return False


class StreamingWakeupProtocolFloorFilter:
    """Chunk-boundary-safe streaming filter stripping unhandled Companion protocols on wakeups."""

    def __init__(self) -> None:
        self._pending = ""
        self._inside_block = False
        self._block_close_pattern = None
        self._dsml_depth = 0

        self._at_line_start = True
        self._fence: tuple[str, int] | None = None
        self._fence_line_buf = ""
        self._inline_ticks = 0
        self._pending_open_ticks = ""
        self._pending_close_ticks = ""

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

            match = _partial_protocol_match(_STREAM_SCANNER, buf)
            if match is None:
                if not final:
                    hold_idx = _trailing_partial_start(buf)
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

            if match.group("bskip") is not None or match.group("vcue") is not None:
                continue

            if match.group("dsml") is not None:
                if not re.search(r"<\s*/|＜\s*/|&lt;\s*/", raw, re.I):
                    self._dsml_depth += 1
                continue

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
            if kind in ("voice", "reply_target", "closing") or is_close or is_self:
                continue

            self._inside_block = True
            self._block_close_pattern = _stream_close_pattern(close_family)

    def feed(self, text: str) -> str:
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
                    if re.fullmatch(r" {0,3}(?:`{0,}|~{0,})", self._fence_line_buf) or re.match(
                        r" {0,3}(?:`{3,}|~{3,})[^\n]*", self._fence_line_buf
                    ):
                        if len(self._fence_line_buf) <= 3 and set(self._fence_line_buf) <= {" "}:
                            idx += 1
                            continue
                        if re.match(r" {0,3}(?:`+|~+)", self._fence_line_buf):
                            idx += 1
                            continue
                    released = self._fence_line_buf
                    self._fence_line_buf = ""
                    if "`" in released:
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
            if _trailing_partial_start(self._pending) is None:
                pending = self._pending
                self._pending = ""
                self._emit_visible(out, pending)
        return "".join(out)

    def finish(self) -> str:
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
                    recovered = strip_wakeup_companion_protocols(pending[match.start():])
                    if recovered:
                        self._emit_visible(out, recovered)
            else:
                cleaned = strip_wakeup_companion_protocols(pending)
                if cleaned and _looks_like_truncated_protocol_eof(cleaned):
                    cleaned = ""
                if cleaned:
                    self._emit_visible(out, cleaned)
        return "".join(out)


__all__ = [
    "StreamingWakeupProtocolFloorFilter",
    "strip_wakeup_companion_protocols",
]
