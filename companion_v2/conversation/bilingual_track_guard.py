"""Pure-domain bilingual visible-text / voice-track separation guard.

Prevents untagged foreign-language speech (e.g. raw Japanese kana utterances
such as ``ふーん、その件ね``) from leaking into visible Chinese chat bubbles when
``voice_reply.foreign_text_mode == "translation"`` and the model omits
``<pc_tts>...</pc_tts>`` wrappers.

Relies solely on Unicode script ratios while preserving Markdown fenced/inline
code spans, URLs, kaomoji (e.g. ``(・ω・)ノ``, ``¯\\_(ツ)_/¯``), and turns where
the user themselves used the target script. Never drops an entire reply to
silence when no visible Chinese sibling exists.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

import re

from .text_processing import markdown_code_runs


# Hiragana (3040-309F), Katakana (30A0-30FF), Katakana Phonetic Extensions
# (31F0-31FF), Halfwidth Katakana (FF66-FF9F), excluding the prolonged-sound
# / iteration punctuation alone when counting lexical kana.
_JA_KANA_RE = re.compile(r"[\u3041-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D]")
_CJK_HAN_RE = re.compile(r"[\u4E00-\u9FFF\u3400-\u4DBF]")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_FENCE_LINE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_QUOTED_FOREIGN_SPAN_RE = re.compile(
    r"「[^」]{1,24}」|『[^』]{1,24}』|“[^”]{1,24}”|\"[^\"]{1,24}\"|（[^）]{1,24}）|\([^)]{1,24}\)"
)
_PAIRED_DELIMS: dict[str, str] = {
    "「": "」",
    "『": "』",
    "“": "”",
    '"': '"',
    "（": "）",
    "(": ")",
}
_CLAUSE_TERMINATORS = frozenset("。！？!?")
_MAX_PROTECTED_QUOTE_SCAN = 48


def _non_code_prose(text: str) -> str:
    if not isinstance(text, str) or not text:
        return ""
    runs = markdown_code_runs(text)
    prose = "".join(run for is_code, run in runs if not is_code)
    return _URL_RE.sub("", prose)


def _is_quoted_foreign_protected(prose: str) -> bool:
    """Return True when Japanese kana in *prose* lives strictly inside short quoted spans."""
    if not _QUOTED_FOREIGN_SPAN_RE.search(prose):
        return False
    unquoted = _QUOTED_FOREIGN_SPAN_RE.sub("", prose).strip()
    return bool(unquoted and not _JA_KANA_RE.search(unquoted) and len(_CJK_HAN_RE.findall(unquoted)) >= 2)


def _split_quote_aware_clauses(text: str) -> list[str]:
    """Split *text* on sentence terminators without cutting inside paired quotes, brackets, inline code, or URLs."""
    clauses: list[str] = []
    n = len(text)
    skip_spans: list[tuple[int, int]] = [(m.start(), m.end()) for m in _URL_RE.finditer(text)]
    if "`" in text:
        pos = 0
        for is_code, run in markdown_code_runs(text):
            end_pos = pos + len(run)
            if is_code and end_pos > pos:
                skip_spans.append((pos, end_pos))
            pos = end_pos
    skip_spans.sort(key=lambda sp: sp[0])
    skip_idx = 0
    start = 0
    idx = 0
    close_stack: list[str] = []
    while idx < n:
        while skip_idx < len(skip_spans) and skip_spans[skip_idx][1] <= idx:
            skip_idx += 1
        if skip_idx < len(skip_spans) and skip_spans[skip_idx][0] <= idx < skip_spans[skip_idx][1]:
            idx = skip_spans[skip_idx][1]
            continue
        ch = text[idx]
        if close_stack and ch == close_stack[-1]:
            close_stack.pop()
            idx += 1
            continue
        closer = _PAIRED_DELIMS.get(ch)
        if closer is not None:
            # Only protect spans that actually close within a bounded window so an
            # unclosed stray quote cannot disable splitting for the rest of the line.
            close_pos = text.find(closer, idx + 1, min(n, idx + 1 + _MAX_PROTECTED_QUOTE_SCAN))
            if close_pos != -1:
                close_stack.append(closer)
                idx += 1
                continue
        if not close_stack and ch in _CLAUSE_TERMINATORS:
            while idx < n and text[idx] in _CLAUSE_TERMINATORS:
                idx += 1
            piece = text[start:idx].strip()
            if piece:
                clauses.append(piece)
            start = idx
            continue
        idx += 1
    tail = text[start:].strip()
    if tail:
        clauses.append(tail)
    return clauses


def contains_japanese_kana(text: str | None) -> bool:
    """Return True when non-code prose in *text* contains Japanese Hiragana/Katakana."""
    prose = _non_code_prose(text or "")
    return bool(prose and _JA_KANA_RE.search(prose))


def is_untagged_foreign_voice_line(text: str | None, *, target_lang: str = "ja") -> bool:
    """Return True when a prose line is predominantly untagged foreign speech.

    For Japanese (``target_lang == "ja"``):
    - Code spans and URLs are ignored.
    - Guards kaomoji containing a single ornamental katakana/hiragana character
      such as ``(・ω・)ノ`` or ``¯\\_(ツ)_/¯`` by checking kana density against
      all non-whitespace characters.
    - Requires either >= 2 kana characters with >= 25% share of both
      ``(kana + han)`` and all non-whitespace characters, or a bare 1-2 char
      pure-kana interjection (e.g. ``ね``, ``あ！``).
    """
    if target_lang != "ja":
        return False
    prose = _non_code_prose(text or "").strip()
    if not prose:
        return False
    # Protect Chinese sentences that merely quote short Japanese terms/memes
    # such as ``你说的「それな」和「なるほど！」很地道``: if removing quoted spans
    # leaves pure Han prose with zero kana, keep the line intact.
    if _is_quoted_foreign_protected(prose):
        return False
    kana_count = len(_JA_KANA_RE.findall(prose))
    if kana_count == 0:
        return False
    han_count = len(_CJK_HAN_RE.findall(prose))
    non_ws_len = sum(1 for ch in prose if not ch.isspace())
    if non_ws_len <= 0:
        return False
    if kana_count == 1:
        if han_count > 0:
            return False
        # Only bare 1-2 visible-char interjections (e.g. "ね", "あ！"); never kaomoji like "(・ω・)ノ"
        return non_ws_len <= 2
    total_cjk = kana_count + han_count
    if total_cjk <= 0:
        return False
    return (kana_count / total_cjk) >= 0.25 and (kana_count / non_ws_len) >= 0.25


def separate_untagged_bilingual_segment(
    text: str,
    *,
    target_lang: str = "ja",
    user_has_target_script: bool = False,
    has_visible_sibling: bool = False,
) -> tuple[str, str]:
    """Separate untagged foreign voice lines from visible Chinese prose.

    Returns ``(visible_text, rescued_voice_text)``.
    - Preserves fenced code blocks verbatim.
    - When *user_has_target_script* is True (e.g. user wrote Japanese or asked
      with kana), leaves *text* completely untouched.
    - When a segment mixes untagged Japanese lines with Chinese lines, moves
      the Japanese lines into ``rescued_voice_text`` and keeps Chinese lines in
      ``visible_text``.
    - When the entire segment is untagged Japanese:
      * If *has_visible_sibling* is True, suppresses it from ``visible_text``
        and rescues it into ``rescued_voice_text`` so it never leaks as a raw
        Japanese bubble in QQ.
      * If *has_visible_sibling* is False, returns ``(text, text.strip())`` so
        we never silence a turn completely when no Chinese fallback exists.
    """
    if (
        not isinstance(text, str)
        or not text.strip()
        or target_lang != "ja"
        or user_has_target_script
        or not contains_japanese_kana(text)
    ):
        return text, ""

    lines = text.splitlines(keepends=True)
    visible_lines: list[str] = []
    voice_lines: list[str] = []
    in_fence: tuple[str, int] | None = None

    for line in lines:
        stripped = line.rstrip("\r\n")
        fence_match = _FENCE_LINE_RE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)
            if in_fence is None:
                in_fence = (marker[0], len(marker))
            elif marker[0] == in_fence[0] and len(marker) >= in_fence[1] and stripped[fence_match.end():].strip() == "":
                in_fence = None
            visible_lines.append(line)
            continue
        if in_fence is not None or not stripped.strip():
            visible_lines.append(line)
            continue
        # Clause-level check runs whenever the line contains Japanese kana (even if
        # a short foreign opener precedes a long Chinese explanation whose overall
        # line ratio drops below 25%), while leaving quoted Japanese spans and
        # inline code spans untouched.
        if contains_japanese_kana(stripped):
            if _is_quoted_foreign_protected(_non_code_prose(stripped).strip()):
                visible_lines.append(line)
                continue
            clauses = _split_quote_aware_clauses(stripped)
            if len(clauses) >= 2:
                clause_voice = [c for c in clauses if is_untagged_foreign_voice_line(c, target_lang=target_lang)]
                clause_vis = [c for c in clauses if not is_untagged_foreign_voice_line(c, target_lang=target_lang)]
                if clause_voice and clause_vis:
                    voice_lines.append("".join(clause_voice))
                    nl = line[len(stripped):]
                    visible_lines.append("".join(clause_vis) + nl)
                    continue
        if is_untagged_foreign_voice_line(stripped, target_lang=target_lang):
            voice_lines.append(stripped.strip())
        else:
            visible_lines.append(line)

    if not voice_lines:
        return text, ""

    rescued_voice = "\n".join(voice_lines).strip()
    visible_candidate = "".join(visible_lines).strip()
    if visible_candidate:
        return visible_candidate, rescued_voice
    if has_visible_sibling:
        return "", rescued_voice
    return text, rescued_voice


__all__ = [
    "contains_japanese_kana",
    "is_untagged_foreign_voice_line",
    "separate_untagged_bilingual_segment",
]
