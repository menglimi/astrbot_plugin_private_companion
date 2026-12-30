"""Deterministic reply segmentation shared by streamed and complete replies."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
import hashlib
import json
import math
import re

import regex

from .segment_control import LLM_SEGMENT_MARKER, controlled_parts, protected_ranges
from .text_processing import literal_ranges


DEFAULT_SPLIT_WORDS = ("。", "？", "！", "~", "～", "?", "!", ";", "；", "……", "…")
# The 7.0/7.1 default also split on an English period and a closing full-width
# parenthesis.  Those two made English sentences and parentheticals become
# their own bubbles; profiles that never customised the list are migrated in
# SegmentationPolicy.__post_init__ instead of requiring a manual edit.
LEGACY_DEFAULT_SPLIT_WORDS = ("。", "？", "！", "~", "～", "?", ".", "!", ";", "；", "……", "）", "…")
# Older UI builds saved the same default with a comma, newline and space added.
# Recognise that pool as an untouched legacy list too; a genuinely custom word
# outside the pool keeps the old list exactly as configured.
LEGACY_SPLIT_WORD_POOL = frozenset(LEGACY_DEFAULT_SPLIT_WORDS) | {"，", "\n", " "}
# A literal space in the old list split every English word at its spaces; the
# period and full-width closing parenthesis made whole English sentences or
# parentheticals their own bubble.  Remove all three from untouched legacy lists.
LEGACY_REMOVED_SPLIT_WORDS = (".", "）", " ")
DEFAULT_RULE_REGEX = r"(?<=[。！？!?…~～])\s*|\n+"
PART_GAP_MODES = frozenset(("fixed", "random", "log"))
# 开引号与开括号只属于后一句。把边界落在它们之后等于把引文从中间切开：
# 上一段留下一个孤零零的「“」，下一段从被引用的半句开始。
OPENING_PUNCTUATION = "“‘「『（(【[《〈"
# 口语聊天气泡末尾可自然剥离的弱停顿分隔符（保留 ?/!/~/… 等情绪标点）。
TRAILING_BUBBLE_COMMA_CHARS = frozenset((",", "，", "、", ";", "；"))
TRAILING_BUBBLE_PERIOD_CHAR = "。"
TRAILING_BUBBLE_PERIOD_MAX_VISIBLE_CHARS = 35
SHORT_LEAD_MIN_VISIBLE_CHARS = 2
SHORT_LEAD_MAX_VISIBLE_CHARS = 4
_SHORT_LEAD_PAUSE_CHARS = frozenset(("！", "？", "!", "?", "~", "～"))
_STRUCTURED_LIST_LINE_RE = re.compile(r"^[ \t]*(?:[-*+•]|\d+[.)、])\s+\S")
_STRUCTURED_BLOCK_LEAD_MIN_CHARS = 2
_STRUCTURED_BLOCK_LEAD_MAX_LINES = 2
_BALANCED_PAIRS = (
    ("“", "”"),
    ("‘", "’"),
    ("「", "」"),
    ("『", "』"),
    ("（", "）"),
    ("(", ")"),
    ("【", "】"),
    ("[", "]"),
    ("《", "》"),
    ("〈", "〉"),
    ("{", "}"),
)
_OPEN_TO_CLOSE = dict(_BALANCED_PAIRS)
_CLOSE_TO_OPEN = {close_ch: open_ch for open_ch, close_ch in _BALANCED_PAIRS}
_TRAILING_HTML_ENTITY_RE = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]{1,15});\Z")
_TRAILING_URL_TOKEN_RE = re.compile(r"(?:https?://|www\.)\S+\Z", re.IGNORECASE)
_NUMERIC_LIST_ENUM_RE = re.compile(
    r"(?:^\s*\d+(?:\.\d+)?\Z"
    r"|(?:\d+(?:\.\d+)?\s*[,，、;；]\s*)+\d+(?:\.\d+)?\Z)"
)
_NUMERIC_LIST_PREFIX_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)、])\s+\S")
_CODE_LINE_HINT_RE = re.compile(
    r"(?:^\s*(?:def|class|import|from|return|const|let|var|function|public|private|static)\s+"
    r"|[A-Za-z_][A-Za-z0-9_]*\s*\([^()]*\)\s*\Z"
    r"|[A-Za-z_][A-Za-z0-9_]*\s*=\s*[^=\s].*\Z"
    r"|^\s*\"[^\"]+\"\s*:\s*.+\Z"
    r"|(?:=>|::|!=|==|<=|>=))",
    re.MULTILINE,
)
_STANDALONE_SINGLE_QUOTE_RE = re.compile(r"(?<![A-Za-z])'(?![A-Za-z])")


def _visible_length(text):
    return sum(not char.isspace() for char in text)


def _balanced_groups(parts, limit):
    """Merge adjacent natural units evenly while preserving their exact text."""
    if len(parts) <= limit:
        return tuple(parts)
    sizes = tuple(_visible_length(part) for part in parts)
    remaining_chars = sum(sizes)
    start, remaining_groups, grouped = 0, limit, []
    while remaining_groups > 1:
        target = remaining_chars / remaining_groups
        latest_end = len(parts) - remaining_groups + 1
        accumulated, best_end, best_distance = 0, start + 1, None
        for end in range(start + 1, latest_end + 1):
            accumulated += sizes[end - 1]
            distance = abs(accumulated - target)
            if best_distance is None or distance < best_distance:
                best_end, best_distance = end, distance
        grouped.append("".join(parts[start:best_end]))
        remaining_chars -= sum(sizes[start:best_end])
        start = best_end
        remaining_groups -= 1
    grouped.append("".join(parts[start:]))
    return tuple(grouped)


def _pacing_factor(settings):
    """Gently stretch inter-part spacing when the role is low on energy or sleepy."""
    factor = settings.get("state_pacing_factor")
    if type(factor) in (int, float) and not math.isnan(factor) and not math.isinf(factor):
        return min(1.5, max(0.75, float(factor)))
    energy = settings.get("role_energy")
    factor = 1.0
    if type(energy) is int:
        if energy <= 25:
            factor *= 1.25
        elif energy <= 45:
            factor *= 1.12
        elif energy >= 85:
            factor *= 0.92
    if settings.get("role_sleepy") is True:
        factor = max(factor, 1.25)
    return min(1.5, max(0.75, factor))


def _visible_characters(text):
    """Count visible characters for pacing, not words or alphanumerics.

    Punctuation-only and emoji-only bubbles are common human messages; counting
    only alphanumerics made them look like zero-length text and produced a
    0.1-second "machine burst".  Non-whitespace keeps Chinese, English, emoji and
    punctuation on the same scale, with one as the floor.
    """
    return max(1, sum(1 for char in str(text or "") if not char.isspace()))


def part_gap_seconds(settings, text, seed):
    """Resolve one stable inter-part delay from the sealed reply settings."""
    mode = settings.get("part_gap_mode", "fixed")
    if mode == "fixed":
        return settings.get("part_gap_ms", 0) / 1000
    lower = settings.get("part_gap_min_ms", 1500) / 1000
    upper = settings.get("part_gap_max_ms", 3500) / 1000
    entropy = hashlib.sha256(str(seed).encode("utf-8")).digest()
    fraction = int.from_bytes(entropy[:8], "big") / ((1 << 64) - 1)
    factor = _pacing_factor(settings)
    if mode == "random":
        return min(60.0, (lower + (upper - lower) * fraction) * factor)
    if mode == "log":
        # The operator-visible lower/upper bounds used to be dead in log mode.
        # Clamp the length-derived base first, then apply the role pacing factor
        # and a small stable jitter.  This keeps short reactions from arriving
        # almost instantly and long replies from turning into a metronome.
        base = settings.get("part_gap_log_base", 2.1)
        nominal = math.log(_visible_characters(text) + 1, base)
        bounded = min(max(upper, lower), max(lower, nominal))
        return min(60.0, max(0.1, (bounded + fraction * 0.5) * factor))
    raise ValueError("part spacing mode is invalid")


def minimum_part_gap_seconds(settings, text):
    """The lower bound shown by offline previews for one inter-part delay."""
    mode = settings.get("part_gap_mode", "fixed")
    if mode == "fixed":
        return settings.get("part_gap_ms", 0) / 1000
    lower = settings.get("part_gap_min_ms", 1500) / 1000
    upper = settings.get("part_gap_max_ms", 3500) / 1000
    factor = _pacing_factor(settings)
    if mode == "random":
        return min(60.0, lower * factor)
    if mode == "log":
        base = settings.get("part_gap_log_base", 2.1)
        nominal = math.log(_visible_characters(text) + 1, base)
        bounded = min(max(upper, lower), max(lower, nominal))
        return min(60.0, max(0.1, bounded * factor))
    raise ValueError("part spacing mode is invalid")
_WIDTH_VARIANTS = (
    (",", "，"), (".", "．", "。"), ("?", "？"), ("!", "！"), (";", "；"),
    (":", "："), ("~", "～"), ("(", "（"), (")", "）"), ("[", "［"),
    ("]", "］"), ("{", "｛"), ("}", "｝"), ("<", "＜"), (">", "＞"),
    ('"', "＂"), ("'", "＇"), ("/", "／"), ("\\", "＼"), ("|", "｜"),
    ("+", "＋"), ("-", "－", "—"), ("=", "＝"), ("*", "＊"), ("&", "＆"),
    ("%", "％"), ("#", "＃"), ("@", "＠"), ("$", "＄"), ("^", "＾"),
    ("_", "＿"),
)
_FILE_SUFFIX = re.compile(
    r"(?i)(?<=[\w\u3400-\u9fff\u3040-\u30ff])\."
    r"(?:7z|aac|apk|avif|avi|bmp|bz2|com|css|csv|docx?|dmg|epub|exe|flac|"
    r"gif|gz|heic|heif|html?|ico|ini|ipa|jar|jpe?g|js|jsonl?|log|m4a|"
    r"m4v|md|mkv|mobi|mov|mp3|mp4|mpeg|mpg|msi|odt|ogg|opus|pdf|png|"
    r"pptx?|psd|py|rar|raw|rmvb|rtf|svg|tar|tgz|tiff?|toml|ts|txt|"
    r"wav|webm|webp|wmv|wma|xlsx?|xml|xz|ya?ml|zip)(?![\w])"
)
_STRUCTURED_CARD_MAX_LINE_CHARS = 96
_STRUCTURED_CARD_MAX_HEADER_CHARS = 60
_STRUCTURED_CARD_MIN_LINES = 3
_STRUCTURED_CARD_SENTENCE_END = frozenset("。！？!?")
_STRUCTURED_CARD_KV_LINE = regex.compile(
    r"^[ \t]*"
    r"(?:[\p{Extended_Pictographic}\p{So}\p{Sk}\u200d\ufe0e\ufe0f\u20e3•·▪▸►◆◇★☆\-*+\[\]【】()（）]+[ \t]*)*"
    r"(?P<key>[\p{L}\p{N}][\p{L}\p{N}_\-\/\. \t]{0,15}?)"
    r"[ \t]*[\]】)）]?[ \t]*"
    r"(?P<sep>[:：])"
    r"(?P<value>.+)$"
)
_STRUCTURED_CARD_EMOJI_META_LINE = regex.compile(
    r"^[ \t]*[\p{Extended_Pictographic}][\ufe0e\ufe0f\u200d\p{Extended_Pictographic}\p{Emoji_Modifier}]*[ \t]*\S"
)


def _merge_ranges(ranges):
    merged = []
    for start, end in sorted(ranges):
        if start >= end:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


def _is_structured_card_kv_line(body):
    stripped = body.strip()
    if not stripped or len(stripped) > _STRUCTURED_CARD_MAX_LINE_CHARS:
        return False
    match = _STRUCTURED_CARD_KV_LINE.match(stripped)
    if match is None:
        return False
    raw_key = match.group("key")
    key = raw_key.strip()
    sep = match.group("sep")
    raw_value = match.group("value")
    value = raw_value.strip()
    if not key or not value:
        return False
    if not regex.search(r"\p{L}", key):
        return False
    cjk_count = sum("\u3400" <= char <= "\u9fff" for char in key)
    if len(key) + cjk_count > 18:
        return False
    if sep == ":":
        # Reject URLs ("https://...") and inline clock/ratio numbers ("12:30").
        if raw_value.startswith("//"):
            return False
        if raw_key and raw_key[-1].isdigit() and raw_value[:1].isdigit():
            return False
    return True


def _is_structured_card_emoji_meta_line(body):
    stripped = body.strip()
    if (not stripped or len(stripped) > _STRUCTURED_CARD_MAX_HEADER_CHARS
            or stripped[-1] in _STRUCTURED_CARD_SENTENCE_END):
        return False
    return _STRUCTURED_CARD_EMOJI_META_LINE.match(stripped) is not None


def _is_structured_card_header_line(body):
    stripped = body.strip()
    if not stripped or len(stripped) > _STRUCTURED_CARD_MAX_HEADER_CHARS:
        return False
    return stripped[-1] not in _STRUCTURED_CARD_SENTENCE_END


def _structured_card_ranges(text):
    """Detect structured key-value / metadata cards so rules keep them atomic."""
    if "\n" not in text and "\r" not in text:
        return ()
    lines = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        body = raw_line.rstrip("\r\n")
        lines.append((offset, offset + len(body), body))
        offset += len(raw_line)
    if len(lines) < _STRUCTURED_CARD_MIN_LINES:
        return ()

    kinds = []
    for _start, _body_end, body in lines:
        if not body.strip():
            kinds.append("blank")
        elif _is_structured_card_kv_line(body):
            kinds.append("kv")
        elif _is_structured_card_emoji_meta_line(body):
            kinds.append("emoji")
        else:
            kinds.append("other")

    ranges = []
    index = 0
    total = len(lines)
    while index < total:
        if kinds[index] not in ("kv", "emoji"):
            index += 1
            continue
        end = index
        kv_count = 0
        emoji_count = 0
        while end < total and kinds[end] in ("kv", "emoji"):
            if kinds[end] == "kv":
                kv_count += 1
            else:
                emoji_count += 1
            end += 1
        run_len = end - index
        is_card = (
            run_len >= _STRUCTURED_CARD_MIN_LINES
            and (kv_count >= _STRUCTURED_CARD_MIN_LINES
                 or (kv_count >= 2 and run_len >= _STRUCTURED_CARD_MIN_LINES)
                 or emoji_count >= _STRUCTURED_CARD_MIN_LINES)
        )
        if is_card:
            card_start_idx = index
            if (card_start_idx > 0
                    and kinds[card_start_idx - 1] == "other"
                    and _is_structured_card_header_line(lines[card_start_idx - 1][2])):
                card_start_idx -= 1
            card_start = lines[card_start_idx][0]
            card_end = lines[end - 1][1]
            if card_end > card_start:
                ranges.append((card_start, card_end))
        index = end
    return tuple(ranges)


def _width_words(words):
    expanded = list(words)
    for variants in _WIDTH_VARIANTS:
        widths = {len(word) for word in words if word and word == word[0] * len(word)
                  and word[0] in variants}
        for width in sorted(widths):
            expanded.extend(char * width for char in variants)
    return tuple(sorted(set(expanded), key=lambda word: (-len(word), word)))


def _match_word(text, position, words):
    return next((word for word in words if text.startswith(word, position)), None)


def _is_punctuation_word(word):
    """Return whether a configured boundary token contains punctuation only."""
    return bool(word) and all(not char.isalnum() and not char.isspace() for char in word)


def _coalesce_punctuation_boundaries(text, boundaries):
    """Keep a run such as ``...？`` in one message boundary."""
    result = []
    for end in boundaries:
        if (result and end > result[-1]
                and text[result[-1]:end]
                and all(not char.isalnum() and not char.isspace()
                        for char in text[result[-1]:end])):
            result[-1] = end
        else:
            result.append(end)
    return tuple(result)


def _word_boundaries(text, words, protected):
    boundaries = []
    position = interval = 0
    while position < len(text):
        # A protected interval keeps every position inside it atomic, including
        # the position at its end: a paragraph the reader already retained must
        # not be split by a delimiter that happens to sit exactly on that edge.
        while interval < len(protected) and position > protected[interval][1]:
            interval += 1
        if interval < len(protected) and protected[interval][0] <= position:
            # 引文整体受保护，本身不是停顿：开引号处不再落任何边界。
            # 旧实现在开引号之后补了一个断点，结果上一段以「“」结尾、
            # 引文被切到下一段（2026-10-25 现场：…那句“ / 生日结束…）。
            position = protected[interval][1] + 1
            continue
        word = _match_word(text, position, words)
        if word is None:
            position += 1
            continue
        end = position + len(word)
        if all(char in OPENING_PUNCTUATION for char in word):
            # 配置里残留的开引号（旧预设默认带「“」）不能当断句符：
            # 在它之后断开会留下「…那句“」这样的半截气泡。
            position = end
            continue
        if word in (".", ",", "，") and position > 0 and text[position - 1].isdigit() \
                and end < len(text) and text[end].isdigit():
            position = end
            continue
        if word == "." and position > 0 and end < len(text) \
                and text[position - 1].isalpha() and text[end].isalnum():
            # A dot inside an English word is not a sentence boundary:
            # ``example.com``, ``U.S.`` and ``e.g.`` must stay one token.
            position = end
            continue
        if word == "." and position > 0:
            start = position - 1
            while start >= 0 and (text[start].isalnum() or text[start] in "._-"):
                start -= 1
            token = text[start + 1:end]
            if token.count(".") >= 2 and len(token) <= 24:
                # The trailing dot of an abbreviation (``e.g.`` / ``U.S.``)
                # follows a dotted token; splitting it would leave the
                # abbreviation alone as its own bubble.
                position = end
                continue
        if word in ("~", "～", "-", "－", "—") and position > 0 and text[position - 1].isdigit() \
                and next((char for char in text[end:] if not char.isspace()), "").isdigit():
            position = end
            continue
        if word in (".", "…", "~", "～"):
            while text.startswith(word, end):
                end += len(word)
        # Different punctuation marks in one run express one pause. Consume
        # all adjacent configured punctuation before publishing the boundary,
        # so ``...？`` cannot leave a message beginning with ``？``.
        while True:
            following = _match_word(text, end, words)
            if following is None or not _is_punctuation_word(following):
                break
            end += len(following)
        boundaries.append(end)
        position = end
    return boundaries


def _has_unclosed_quote_or_bracket(text: str) -> bool:
    """Return True when ``text`` leaves a quote or bracket pair unclosed."""
    stack: list[str] = []
    double_quotes = 0
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == '"':
            double_quotes += 1
            continue
        if ch in _OPEN_TO_CLOSE:
            stack.append(ch)
        elif ch in _CLOSE_TO_OPEN:
            expected_open = _CLOSE_TO_OPEN[ch]
            if stack and stack[-1] == expected_open:
                stack.pop()
    if stack or (double_quotes % 2 == 1):
        return True
    if len(_STANDALONE_SINGLE_QUOTE_RE.findall(text)) % 2 == 1:
        return True
    if text.count("`") % 2 == 1:
        return True
    return False


def _looks_like_code_url_or_numeric_list(part: str, core: str, sep: str) -> bool:
    """Guard code, URLs, numeric lists, HTML entities, and structured cards from comma stripping."""
    stripped_core = core.strip()
    if not stripped_core:
        return True
    if "```" in part or "~~~" in part:
        return True
    if stripped_core.endswith("`"):
        return True
    if sep in (",", "，", "、", ";", "；") and stripped_core[-1] in TRAILING_BUBBLE_COMMA_CHARS:
        return True
    if sep == ";" and _TRAILING_HTML_ENTITY_RE.search(core + sep):
        return True
    if _TRAILING_URL_TOKEN_RE.search(stripped_core):
        return True
    if _NUMERIC_LIST_ENUM_RE.search(stripped_core):
        return True
    if "\n" in part:
        lines = [line for line in core.splitlines() if line.strip()]
        if lines and all(_NUMERIC_LIST_PREFIX_LINE_RE.match(line) for line in lines):
            return True
    elif _NUMERIC_LIST_PREFIX_LINE_RE.match(core):
        return True
    if _has_unclosed_quote_or_bracket(core):
        return True
    if sep in (",", ";") and _CODE_LINE_HINT_RE.search(stripped_core):
        return True
    protected = _merge_ranges((
        *literal_ranges(part),
        *_structured_card_ranges(part),
    ))
    sep_index = len(core)
    if any(start <= sep_index < end for start, end in protected):
        return True
    return False


def _structured_list_block_ranges(text):
    """Detect consecutive multi-item list blocks (>=2 items) so rules keep them atomic."""
    if "\n" not in text and "\r" not in text:
        return ()
    lines = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        body = raw_line.rstrip("\r\n")
        lines.append((offset, offset + len(body), body))
        offset += len(raw_line)
    if len(lines) < 2:
        return ()
    ranges = []
    idx = 0
    total = len(lines)
    while idx < total:
        if not _STRUCTURED_LIST_LINE_RE.match(lines[idx][2]):
            idx += 1
            continue
        end = idx + 1
        while end < total and _STRUCTURED_LIST_LINE_RE.match(lines[end][2]):
            end += 1
        if end - idx >= 2:
            ranges.append((lines[idx][0], lines[end - 1][1]))
        idx = end
    return tuple(ranges)


def _dual_mode_structured_block_lead_boundary(text, protected):
    """Split a short 1-2 line conversational lead-in cleanly before an intact list/code/card block.

    Zero tampering & zero ', ' seams: returns the exact newline offset right before
    the intact structured block, or None when no clean lead-in + block pair exists.
    """
    if not protected or ("\n" not in text and "\r" not in text):
        return None
    for start, end in protected:
        if start <= 0:
            continue
        block_text = text[start:end]
        if "\n" not in block_text and "\r" not in block_text:
            continue
        lead = text[:start]
        lead_stripped = lead.strip()
        if not lead_stripped:
            continue
        # Lead must end at a newline boundary right before the structured block.
        if not (lead.endswith("\n") or lead.endswith("\r")):
            continue
        lead_lines = [ln for ln in lead_stripped.splitlines() if ln.strip()]
        if not (1 <= len(lead_lines) <= _STRUCTURED_BLOCK_LEAD_MAX_LINES):
            continue
        if _visible_length(lead_stripped) < _STRUCTURED_BLOCK_LEAD_MIN_CHARS:
            continue
        if _NUMERIC_LIST_PREFIX_LINE_RE.match(lead_lines[0]):
            continue
        return start
    return None


def _is_structured_block_lead_pair(lead_text: str, tail_text: str) -> bool:
    """True when ``lead_text`` is a 1-2 line lead-in right before an intact structured block."""
    if not lead_text or not tail_text:
        return False
    if not (lead_text.endswith("\n") or lead_text.endswith("\r")):
        return False
    combined = lead_text + tail_text
    protected = _merge_ranges((
        *literal_ranges(combined),
        *_structured_card_ranges(combined),
        *_structured_list_block_ranges(combined),
    ))
    return _dual_mode_structured_block_lead_boundary(combined, protected) == len(lead_text)


def _is_short_reaction_lead_candidate(lead_text: str, tail_text: str, *, min_segment_chars: int) -> bool:
    """True when bubble 1 is a clean 2-4 char reaction opener before substantial prose (zero wordlists)."""
    stripped = lead_text.strip()
    if not stripped or "\n" in stripped or "\r" in stripped:
        return False
    if stripped[-1] not in _SHORT_LEAD_PAUSE_CHARS:
        return False
    if _visible_length(tail_text) < min_segment_chars:
        return False
    if "```" in stripped or "`" in stripped or _NUMERIC_LIST_PREFIX_LINE_RE.match(stripped):
        return False
    if tail_text.lstrip().startswith("```"):
        return False
    if _has_unclosed_quote_or_bracket(stripped):
        return False
    # Require 2-4 visible content characters (excluding trailing punctuation) so
    # 1-char interjections like "哼，" / "嗯。" still merge naturally while genuine
    # 2-4 char reaction openers ("哈哈！" / "真的假的？") stand as crisp lead bubbles.
    core = stripped[:-1].strip()
    core_vis = _visible_length(core)
    if not (SHORT_LEAD_MIN_VISIBLE_CHARS <= core_vis <= SHORT_LEAD_MAX_VISIBLE_CHARS):
        return False
    if not any(ch.isalpha() for ch in core):
        return False
    return True


def _strip_single_bubble_trailing_separator(part: str, *, strip_period: bool = False) -> tuple[str, str]:
    """Strip one safe colloquial trailing comma/semicolon (or opt-in single '。') from ``part``.

    Preserves trailing whitespace/newlines and returns ``(cleaned_part, stripped_char)``.
    """
    if not isinstance(part, str) or not part:
        return part, ""
    rstripped = part.rstrip()
    if not rstripped:
        return part, ""
    sep = rstripped[-1]
    if sep in TRAILING_BUBBLE_COMMA_CHARS:
        core = rstripped[:-1]
        if not core.strip():
            return part, ""
        if _looks_like_code_url_or_numeric_list(part, core, sep):
            return part, ""
        trailing_ws = part[len(rstripped):]
        return core + trailing_ws, sep
    if strip_period and sep == TRAILING_BUBBLE_PERIOD_CHAR:
        # Strictly single-line short colloquial bubble (<= 35 visible chars),
        # never stripping double periods, structured cards, code, URLs, or lists.
        if "\n" in rstripped or "\r" in rstripped:
            return part, ""
        core = rstripped[:-1]
        if not core.strip() or core.endswith("。"):
            return part, ""
        if _visible_length(rstripped) > TRAILING_BUBBLE_PERIOD_MAX_VISIBLE_CHARS:
            return part, ""
        if _looks_like_code_url_or_numeric_list(part, core, sep):
            return part, ""
        trailing_ws = part[len(rstripped):]
        return core + trailing_ws, sep
    return part, ""


def verify_segmentation_zero_tampering(
    source: str,
    parts: Sequence[str],
    stripped_separators: Sequence[str] | None = None,
    *,
    allow_trailing_period: bool = False,
) -> bool:
    """Verify in O(N) time that ``parts`` match ``source`` char-for-char up to stripped bubble-edge separators."""
    if not isinstance(source, str):
        return False
    if stripped_separators is not None and len(stripped_separators) != len(parts):
        return False
    allowed_seps = (
        TRAILING_BUBBLE_COMMA_CHARS | {TRAILING_BUBBLE_PERIOD_CHAR}
        if allow_trailing_period
        else TRAILING_BUBBLE_COMMA_CHARS
    )
    si = 0
    total = len(source)
    for idx, part in enumerate(parts):
        if not isinstance(part, str):
            return False
        rstripped = part.rstrip()
        trailing_ws = part[len(rstripped):]
        body_len = len(rstripped)
        if si + body_len > total or source[si:si + body_len] != rstripped:
            return False
        si += body_len
        if stripped_separators is not None:
            expected_sep = stripped_separators[idx]
            if expected_sep:
                if (len(expected_sep) != 1 or expected_sep not in allowed_seps
                        or si >= total or source[si] != expected_sep):
                    return False
                si += 1
        elif si < total and source[si] in allowed_seps:
            # When caller omits explicit separator trace, skip one stripped
            # separator only when trailing_ws/next part align after it.
            ws_len = len(trailing_ws)
            after_ws_matches = (si + 1 + ws_len <= total and source[si + 1:si + 1 + ws_len] == trailing_ws)
            before_ws_matches = (ws_len > 0 and si + ws_len <= total and source[si:si + ws_len] == trailing_ws)
            next_takes_sep = False
            if ws_len == 0 and idx + 1 < len(parts):
                next_part = parts[idx + 1]
                if next_part and source.startswith(next_part, si) and not source.startswith(next_part, si + 1):
                    next_takes_sep = True
            if after_ws_matches and not before_ws_matches and not next_takes_sep:
                si += 1
        ws_len = len(trailing_ws)
        if ws_len:
            if si + ws_len > total or source[si:si + ws_len] != trailing_ws:
                return False
            si += ws_len
    return si == total


def strip_trailing_bubble_commas(
    parts: Sequence[str],
    *,
    source: str | None = None,
    enabled: bool = True,
    strip_period: bool = False,
) -> tuple[str, ...]:
    """Strip colloquial trailing commas/semicolons (and opt-in '。') on bubble edges with zero-tampering fallback."""
    raw_tuple = tuple(parts)
    if (not enabled and not strip_period) or not raw_tuple:
        return raw_tuple
    cleaned_list: list[str] = []
    stripped_seps: list[str] = []
    changed = False
    for part in raw_tuple:
        if enabled:
            cleaned, sep = _strip_single_bubble_trailing_separator(part, strip_period=strip_period)
        else:
            # Period-only stripping when comma stripping is explicitly disabled.
            rstripped = part.rstrip() if isinstance(part, str) else ""
            if rstripped.endswith(TRAILING_BUBBLE_PERIOD_CHAR):
                cleaned, sep = _strip_single_bubble_trailing_separator(part, strip_period=True)
            else:
                cleaned, sep = part, ""
        if sep:
            changed = True
        cleaned_list.append(cleaned)
        stripped_seps.append(sep)
    if not changed:
        return raw_tuple
    expected_source = "".join(raw_tuple) if source is None else source
    if not verify_segmentation_zero_tampering(
        expected_source,
        cleaned_list,
        stripped_seps,
        allow_trailing_period=strip_period,
    ):
        return raw_tuple
    return tuple(cleaned_list)


DEFAULT_PROMPT = (
    "按内容自然决定是否拆成多条消息。日常聊天通常先把一次完整回应放在一个气泡里；若几句是在补充同一反应、心情、解释或因果，优先合在一起，不按每个句号逐条发送。"
    "只有出现自然停顿、确实另起一个独立问题或转到另一件事时再分段，让每条气泡都独立读得通。不要拆开一句话、称呼与回应或紧密相连的步骤。长文、教程、代码、引用、列表、表格、链接和格式化内容保持完整，主题确实转折时再分段。"
    "提前看完整条回复再安排边界；避免前几条很短、把大量剩余内容堆到最后一条。不为凑条数而拆，也不为达到规则字数而牺牲意思完整；完整回应后的自然追问可另发一条。连续标点（如 ...？、？！）留在同一条，避免气泡以孤立标点开头。每条正文首尾不填空行。"
    "每个模型指定的边界使用完整标记 {{split_marker}}，在 text 字符串内单独占一行。它只表示消息边界，不属于正文；不要借此删改、概括或重排原文，也不要放进引文、代码、列表或链接。"
    "普通换行和空行不代表模型指定边界；确有需要时才用标记。JSON 字符串中的换行正确转义。claims 使用各段正文原句，不含标记。"
)

@dataclass(frozen=True)
class SegmentationPolicy:
    enabled: bool = True
    llm_controlled: bool = False
    # Kept only so profiles written before the rules became unconditional can
    # still be parsed.  The value is intentionally ignored by ``parts``.
    rules_enabled: bool = True
    rule_mode: str = "words"
    split_words: str = json.dumps(DEFAULT_SPLIT_WORDS, ensure_ascii=False)
    match_width_variants: bool = True
    rule_regex: str = DEFAULT_RULE_REGEX
    threshold: int = 500
    min_segment_chars: int = 5
    max_segments: int = 5
    prompt: str = ""
    streaming_mode: str = "incremental"
    strip_trailing_bubble_comma: bool = True
    allow_short_lead_bubble: bool = True
    strip_trailing_bubble_period: bool = False

    def __post_init__(self):
        if any(type(value) is not bool for value in (self.enabled, self.llm_controlled,
                                                     self.rules_enabled, self.match_width_variants,
                                                     self.strip_trailing_bubble_comma,
                                                     self.allow_short_lead_bubble,
                                                     self.strip_trailing_bubble_period)):
            raise ValueError("segmentation switches must be booleans")
        if self.rule_mode not in ("words", "regex", "sentences", "paragraphs"):
            raise ValueError("segmentation rule mode is invalid")
        if self.streaming_mode not in ("buffered", "incremental"):
            raise ValueError("streaming segmentation mode is invalid")
        if type(self.split_words) is not str or len(self.split_words.encode("utf-8")) > 4096:
            raise ValueError("segmentation words need a bounded JSON list")
        try:
            words = json.loads(self.split_words)
        except ValueError as error:
            raise ValueError("segmentation words need a JSON list") from error
        if (type(words) is list and all(type(word) is str for word in words)
                and set(LEGACY_DEFAULT_SPLIT_WORDS) <= set(words)
                and set(words) <= LEGACY_SPLIT_WORD_POOL):
            # Migrate the old untouched defaults (and the older UI variant with
            # comma/newline/space) in place.  A customised list that contains
            # words outside that pool is left exactly as configured.
            words = [word for word in words if word not in LEGACY_REMOVED_SPLIT_WORDS]
            object.__setattr__(self, "split_words", json.dumps(words, ensure_ascii=False))
        if (type(words) is not list or len(words) > 80
                or any(type(word) is not str or not 1 <= len(word) <= 40
                       or any(ord(char) < 32 and char != "\n" for char in word) for word in words)
                or len(words) != len(set(words))):
            raise ValueError("segmentation words need unique bounded text")
        if type(self.rule_regex) is not str or not 1 <= len(self.rule_regex) <= 512:
            raise ValueError("segmentation regex must be bounded text")
        try:
            regex.compile(self.rule_regex)
        except regex.error as error:
            raise ValueError("segmentation regex is invalid") from error
        for value, low, high in ((self.threshold, 1, 65536), (self.min_segment_chars, 1, 65536),
                                 (self.max_segments, 1, 64)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("segmentation limits must be bounded integers")
        if not isinstance(self.prompt, str) or len(self.prompt) > 4000:
            raise ValueError("segmentation prompt must be bounded text")

    @property
    def instruction(self):
        """Only model-controlled boundaries need a generation protocol."""
        if not self.enabled:
            return ""
        if not self.llm_controlled:
            return ""
        prompt = re.sub(r"\{\{\s*split_marker\s*\}\}", lambda _: LLM_SEGMENT_MARKER,
                        self.prompt or DEFAULT_PROMPT, flags=re.IGNORECASE)
        return prompt

    def parts(self, text):
        if not isinstance(text, str) or not text.strip() or len(text) > 65536:
            raise ValueError("segmentation needs a bounded complete reply")
        parts, _ = controlled_parts(text, split_inline=self.enabled and self.llm_controlled)
        if not parts:
            raise ValueError("reply contains only control tokens")
        if not self.enabled:
            return ("".join(parts),)
        if not self.llm_controlled:
            parts = ("".join(parts),)
        # Excess boundaries are merged, never dropped or rejected. Balanced
        # groups avoid a short opening followed by one oversized tail.
        parts = list(parts)
        if len(parts) > self.max_segments:
            parts = list(_balanced_groups(parts, self.max_segments))
        within_rule_limit = sum(map(len, parts)) <= self.threshold
        # Rule completion is part of the segmentation pipeline whenever the
        # overall segmentation switch is on.  ``rules_enabled`` remains a
        # compatibility field for old profiles, but it is no longer a user
        # choice and must never disable the deterministic fallback.
        apply_rules = within_rule_limit
        if apply_rules:
            # Split natural units first, then merge adjacent units into balanced
            # groups within the remaining budget.
            while True:
                count = sum(len(p) if isinstance(p, tuple) else 1 for p in parts)
                candidates = [i for i, p in enumerate(parts) if isinstance(p, str)]
                if count >= self.max_segments or not candidates:
                    break
                index = max(candidates, key=lambda i: (len(parts[i]), -i))
                is_reply_lead = (index == 0)
                rule_parts = self._rule_parts(
                    parts[index],
                    self.max_segments - count + 1,
                    allow_short_lead=is_reply_lead,
                )
                parts[index] = tuple(self._merge_short_parts(rule_parts, allow_short_lead=is_reply_lead))
            parts = [item for p in parts for item in (p if isinstance(p, tuple) else (p,))]
        raw_parts = tuple(parts)
        if self.strip_trailing_bubble_comma or self.strip_trailing_bubble_period:
            return strip_trailing_bubble_commas(
                raw_parts,
                source="".join(raw_parts),
                enabled=self.strip_trailing_bubble_comma,
                strip_period=self.strip_trailing_bubble_period,
            )
        return raw_parts

    def _merge_short_parts(self, parts, *, allow_short_lead: bool = True):
        if len(parts) <= 1:
            return parts

        def visible_length(value):
            return sum(not char.isspace() for char in value)

        def atomic_excerpt(value):
            stripped = value.strip()
            return (stripped.startswith("「") and stripped.endswith("」")
                    and visible_length(stripped[1:-1]) >= self.min_segment_chars)

        merged, index = [], 0
        while index < len(parts):
            current = parts[index]
            if atomic_excerpt(current):
                merged.append(current)
                index += 1
                continue
            if (
                index == 0
                and index + 1 < len(parts)
                and (
                    (
                        allow_short_lead
                        and self.allow_short_lead_bubble
                        and _is_short_reaction_lead_candidate(
                            current,
                            "".join(parts[index + 1:]),
                            min_segment_chars=self.min_segment_chars,
                        )
                    )
                    or (not self.llm_controlled and _is_structured_block_lead_pair(current, "".join(parts[index + 1:])))
                )
            ):
                merged.append(current)
                index += 1
                continue
            while (index + 1 < len(parts)
                   and visible_length(current) < self.min_segment_chars
                   and not atomic_excerpt(parts[index + 1])):
                current += parts[index + 1]
                index += 1
            if (merged and not atomic_excerpt(merged[-1]) and not atomic_excerpt(current)
                    and visible_length(current) < self.min_segment_chars):
                merged[-1] += current
            else:
                merged.append(current)
            index += 1
        return merged

    def rule_boundaries(self, text):
        protected = _merge_ranges((
            *literal_ranges(text),
            *_structured_card_ranges(text),
            *_structured_list_block_ranges(text),
            *(match.span() for match in _FILE_SUFFIX.finditer(text)),
        ))
        if self.rule_mode == "words":
            words = tuple(json.loads(self.split_words))
            if self.match_width_variants:
                words = _width_words(words)
            boundaries = _word_boundaries(text, words, protected)
        else:
            pattern = (self.rule_regex if self.rule_mode == "regex" else
                       r"(?:\r?\n[ \t]*){2,}" if self.rule_mode == "paragraphs" else
                       r"[。！？!?；;]+[”’）】]*|(?:\r?\n[ \t]*){2,}")
            try:
                boundaries = [(match.start(), match.end()) for match in regex.finditer(
                    pattern, text, timeout=0.05) if match.end() > 0]
            except TimeoutError as error:
                raise ValueError("segmentation regex exceeded its execution budget") from error
        boundaries = [end for boundary in boundaries
                      if (end := boundary if isinstance(boundary, int) else boundary[1]) > 0
                      and (isinstance(boundary, int) or not any(a < end <= b for a, b in protected))]
        # Dual-mode lead + intact block split: cleanly separate a 1-2 line
        # conversational lead-in from an intact fenced code / list / card block
        # in deterministic rule mode (respecting explicit model boundaries when
        # ``llm_controlled=True``).
        if not self.llm_controlled:
            lead_block_end = _dual_mode_structured_block_lead_boundary(text, protected)
            if lead_block_end is not None and lead_block_end not in boundaries:
                boundaries.append(lead_block_end)
                boundaries.sort()
        return _coalesce_punctuation_boundaries(text, tuple(boundaries))

    def _rule_parts(self, text, limit, *, allow_short_lead: bool = True):
        if limit <= 1:
            return (text,)
        start, parts = 0, []
        for end in self.rule_boundaries(text):
            if end <= start:
                continue
            segment = text[start:end]
            tail_after = text[end:]
            short_lead_ok = (
                start == 0
                and not parts
                and (
                    (
                        allow_short_lead
                        and self.allow_short_lead_bubble
                        and _is_short_reaction_lead_candidate(
                            segment,
                            tail_after,
                            min_segment_chars=self.min_segment_chars,
                        )
                    )
                    or (not self.llm_controlled and _is_structured_block_lead_pair(segment, tail_after))
                )
            )
            if not short_lead_ok and (
                _visible_length(segment) < self.min_segment_chars
                or _visible_length(tail_after) < self.min_segment_chars
            ):
                continue
            parts.append(segment)
            start = end
        tail = text[start:]
        if tail:
            if parts and _visible_length(tail) < self.min_segment_chars:
                parts[-1] += tail
            else:
                parts.append(tail)
        if not parts:
            return (text,)
        return _balanced_groups(parts, limit)
