"""Presentation transforms with cleanup enabled by default; literals and facts stay intact."""

from dataclasses import asdict, dataclass
from functools import lru_cache
import json
import logging
import re
from time import monotonic
from types import MappingProxyType
from typing import Protocol
import unicodedata

import regex

from . import humanized_expression
from .segment_control import control_token_ranges, protected_ranges
from .voice_markup import (
    VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT,
    VOICE_TAG_NAME_PATTERN,
    canonical_voice_tag,
    extract_voice_delivery_cue,
    extract_voice_language,
)


logger = logging.getLogger(__name__)

_LEGACY_ROOM_LABEL = re.compile(
    r"^(?:【一起房间 · 正在和主要用户(?:进行工作协同|通话|一起看视频|一起阅读"
    r"|一起[看读]《[^\r\n]{1,100}》|协同处理“[^\r\n]{1,100}”)】\r?\n)+"
)


def strip_legacy_room_label(text: str) -> str:
    """Remove only the leading activity lines formerly added to assistant history."""
    return _LEGACY_ROOM_LABEL.sub("", text, count=1)


MAX_TEXT = 65536
MAX_STYLE_PROMPT = 4000
REGEX_SECONDS = 0.5
_PROTOCOL_LT = VOICE_PROTOCOL_LT
_PROTOCOL_GT = VOICE_PROTOCOL_GT
REACTION_EXPRESSION_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*reaction[\s._-]*expression"
TRAILING_META_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*meta"
CLOSING_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*closing"
TURN_DONE_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*(?:turn[\s._-]*done|no[\s._-]*reply)"
BOUNDARY_FLAG_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*(?:boundary|harassment)[\s._-]*flag"
_TRAILING_META_SELF_CLOSING = re.compile(
    rf"(?is){_PROTOCOL_LT}\s*{TRAILING_META_TAG_NAME}\b[^<>]*?/\s*{_PROTOCOL_GT}"
)
_TRAILING_META_DONE_TRUE = re.compile(
    rf"""(?is){_PROTOCOL_LT}\s*{TRAILING_META_TAG_NAME}\b[^<>]*\bdone\s*=\s*(?:"true"|'true'|true\b)[^<>]*?/?\s*{_PROTOCOL_GT}"""
)
_CLOSING_PROTOCOL_TAG = re.compile(
    rf"(?is){_PROTOCOL_LT}\s*/?\s*{CLOSING_TAG_NAME}\b[^>]*?/?\s*{_PROTOCOL_GT}"
    rf"(?:\s*{_PROTOCOL_LT}\s*/\s*{CLOSING_TAG_NAME}\s*{_PROTOCOL_GT})?"
)
_TURN_DONE_PROTOCOL_TAG = re.compile(
    rf"(?is){_PROTOCOL_LT}\s*/?\s*{TURN_DONE_TAG_NAME}\b[^>]*?/?\s*{_PROTOCOL_GT}"
    rf"(?:\s*{_PROTOCOL_LT}\s*/\s*{TURN_DONE_TAG_NAME}\s*{_PROTOCOL_GT})?"
)
_BOUNDARY_FLAG_BLOCK = re.compile(
    rf"(?is){_PROTOCOL_LT}\s*{BOUNDARY_FLAG_TAG_NAME}\b(?P<attrs>[^>]*?)(?P<self_close>/?)\s*{_PROTOCOL_GT}"
    rf"(?:(?P<body>.*?){_PROTOCOL_LT}\s*/\s*{BOUNDARY_FLAG_TAG_NAME}\s*{_PROTOCOL_GT})?"
)
_BOUNDARY_FLAG_STRAY = re.compile(
    rf"(?is){_PROTOCOL_LT}\s*/?\s*{BOUNDARY_FLAG_TAG_NAME}\b[^>]*?{_PROTOCOL_GT}"
)
_REASON_ATTR = re.compile(r"""(?:^|\s)reason\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s/>]+))""", re.I)
# Breeze's <pc_instr>…</pc_instr> is engine-only performance direction: it is
# never displayed or spoken, so a segmentation or streaming boundary must never
# land inside it.  The fullwidth and HTML-escaped spellings are protected too,
# because a provider may normalise the tag without normalising the model's prose.
_PC_INSTR_LT = r"(?:<|＜|&lt;|&#0*60;|&#x0*3c;)"
_PC_INSTR_GT = r"(?:>|＞|&gt;|&#0*62;|&#x0*3e;)"
_LITERALS = re.compile(
    r"(?P<url>(?:https?://|www\.)[^\s<>。！？，]+)"
    r"|<(?P<tag>image|img|video|audio|voice|record|file)\b[^>]*>.*?</(?P=tag)\s*>"
    rf"|{_PROTOCOL_LT}\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{_PROTOCOL_GT}.*?"
    rf"{_PROTOCOL_LT}\s*/\s*{VOICE_TAG_NAME_PATTERN}\s*{_PROTOCOL_GT}"
    rf"|{_PROTOCOL_LT}\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{_PROTOCOL_GT}"
    rf"|{_PC_INSTR_LT}\s*pc[\s._-]*instr\b[^>＞]*?{_PC_INSTR_GT}.*?"
    rf"{_PC_INSTR_LT}\s*/\s*pc[\s._-]*instr\s*{_PC_INSTR_GT}"
    rf"|{_PC_INSTR_LT}\s*pc[\s._-]*instr\b[^>＞]*?{_PC_INSTR_GT}"
    r"|<(?:image|img|video|audio|voice|record|file|pc_tts|tts)\b[^>]*>",
    re.IGNORECASE | re.DOTALL,
)
# A provider that cannot parse a tool call returns it as completion text.
# DeepSeek's DSML envelope is the shape observed in a group turn:
#   <｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="..."><｜｜DSML｜｜ parameter
#   name="mode" string="true">skip</｜｜DSML｜｜ parameter></｜｜DSML｜｜ invoke>
#   </｜｜DSML｜｜ calls>
# where the doubled fullwidth bar is the tokenizer's spelling of the marker
# delimiter.  It is transport protocol, never prose.
_TOOL_CALL_PROTOCOL_TAG = re.compile(
    rf"(?:<|＜|&lt;)\s*(?P<close>/\s*)?(?:[|｜]\s*){{1,4}}DSML(?:[|｜]\s*){{1,4}}"
    rf"(?P<name>[A-Za-z_][A-Za-z0-9_.-]*)?[^<>]*?(?:>|＞|&gt;)",
    re.IGNORECASE | re.DOTALL,
)
_TOOL_CALL_PROTOCOL_START = re.compile(
    r"(?:<|＜|&lt;)\s*(?:/\s*)?(?:[|｜]\s*){1,4}DSML", re.IGNORECASE,
)
_TOOL_CALL_PROTOCOL_BLANKS = re.compile(r"\n{3,}")
# Some providers expose free-form reasoning as plain text with no XML wrapper.
# DeepSeek V4-style drafts have the shape "th...end<visible text>" after the
# first visible paragraph. Require a provider marker or a quoted user recap,
# and match a standalone `end` marker before the visible response.
_BARE_DRAFT_BLOCK = re.compile(
    r"(?m)^[ \t]*(?:th(?=[\u4e00-\u9fff])|(?=用户(?:说|问)[：: \t]*[「『“]))"
    r"[\s\S]*?(?<![A-Za-z0-9_])end(?![A-Za-z0-9_])(?=[ \t]*(?:[\u4e00-\u9fff]|\r?$))"
)
_LEAKED_REPLY_ENVELOPE_RE = re.compile(
    r"^[ \t]*【(?:已送达主动消息|已发送回复|已发送消息|会话开始)\s*[·•:\-][^】\n]{0,80}】[ \t]*\r?\n?"
)
_PAIRS = {"(": ")", "[": "]", "{": "}", "（": "）", "【": "】", "《": "》",
          "〈": "〉", "「": "」", "『": "』", "“": "”", "‘": "’", '"': '"'}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("presentation rule contains duplicate keys")
        result[key] = value
    return result


def _list(raw):
    if type(raw) is not str or len(raw.encode("utf-8")) > 8192:
        raise ValueError("presentation rules need a bounded JSON list")
    try:
        value = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise ValueError("presentation rules need a JSON list") from error
    if type(value) is not list or len(value) > 80:
        raise ValueError("presentation rules need at most 80 entries")
    return value


def _decode(value, *, deletion=False):
    if type(value) is not str:
        raise ValueError("presentation literals must be text")
    tokens = {"<space>": " ", "<newline>": "\n", "<tab>": "\t"}
    if deletion:
        tokens["<empty>"] = ""
    return tokens.get(value.casefold(), value)


@lru_cache(maxsize=128)
def _pattern(rule):
    return regex.compile(rule)


@lru_cache(maxsize=128)
def _word_pattern(words):
    ordered = sorted({word for word in words if word}, key=len, reverse=True)
    return regex.compile("|".join(regex.escape(word) for word in ordered)) if ordered else None


def _merged(ranges):
    result = []
    for start, end in sorted(ranges):
        if start >= end:
            continue
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return tuple(result)


def literal_ranges(text, statements=()):
    literals = tuple(match.span() for match in _LITERALS.finditer(text))
    # Mask literal markup without turning it into leading Markdown indentation.
    markdown_text = "".join(re.sub(r"\S", "x", chunk) if protected else chunk
                            for chunk, protected in _chunks(text, literals))
    ranges = list(protected_ranges(markdown_text, explicit=True)) + list(control_token_ranges(text))
    ranges.extend(literals)
    for statement in statements:
        if not statement:
            continue
        start = 0
        while (start := text.find(statement, start)) >= 0:
            ranges.append((start, start + len(statement)))
            start += len(statement)
    fixed = _merged(ranges)
    stack, index, escaped = [], 0, False
    for offset, char in enumerate(text):
        while index < len(fixed) and offset >= fixed[index][1]:
            index += 1
        if index < len(fixed) and fixed[index][0] <= offset < fixed[index][1]:
            continue
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if stack and char == _PAIRS[stack[-1][1]]:
            start, _ = stack.pop()
            if not stack:
                ranges.append((start, offset + 1))
        elif stack and stack[-1][1] in ('"', "“"):
            continue
        elif char in _PAIRS:
            stack.append((offset, char))
    if stack:
        ranges.append((stack[0][0], len(text)))
    return _merged(ranges)


def _chunks(text, ranges):
    cursor = 0
    for start, end in ranges:
        if start > cursor:
            yield text[cursor:start], False
        yield text[start:end], True
        cursor = end
    if cursor < len(text):
        yield text[cursor:], False


_FRAMEWORK_TRACEBACK = re.compile(r"\bTraceback \(most recent call last\):")
_FRAMEWORK_FRAMES = re.compile(r'(?m)^\s*File "[^"\n]+", line \d+, in ')
_HOST_PROVIDER_FAILURE_DUMP = re.compile(r"^\s*AstrBot\s*请求失败[。：:\n][\s\S]*(?:错误类型|错误信息|请检查)")
_IDENTITY_ANCHORS = (re.compile(r"\[QQ:\d{5,12}\]"), re.compile(r"(?<![\w])QQ[:：]\d{5,12}"))
FRAMEWORK_GUARD_REPLACEMENT = "（这条回复没有正常生成，按安全策略不予展示。）"
MAX_FALLBACK_NOTICE_CHARS = 300
FALLBACK_COPY_FIELDS = frozenset(("model_failure_notice", "framework_guard_replacement"))
REALITY_PROMISE_GUARD_REPLACEMENT = "这类现实操作需要可验证的外部人员或工具处理，我不能把未确认的结果说成已经完成。"
FORBIDDEN_WORD_SCOPES = frozenset(("bot_only", "group_only", "bot_and_group"))

# Prompt guidance handles ambiguous intent; this narrow check only catches an
# explicit completion or near-term promise paired with a concrete real-world action.
# 群相关动作单列一组：用户报障里最常被编造的就是「我加群了」「拉你进群了」。
_REALITY_GROUP_ACTION = (
    r"(?:(?:把(?:大家|你|他|她|他们|她们)?)?拉(?:大家|你|他|她)?(?:进|来)?群|加(?:进|入)?群|建(?:好|了|个)?群)")
_REALITY_ACTION = (
    rf"(?:{_REALITY_GROUP_ACTION}|修(?:好)?网|开(?:好)?房间|登(?:录|陆)|"
    r"控制(?:设备|手机|电脑)|到(?:现场|线下))")
_REALITY_PROMISE = regex.compile(
    r"(?:我)?(?:已(?:经)?|刚(?:刚|才)?|成功(?:地)?|完成(?:了)?|马上|立刻|现在就|稍后)"
    r"[^。！？!?\n]{0,24}"
    rf"{_REALITY_ACTION}"
    r"(?:了|啦|好|成功)?"
    rf"|(?:我)?{_REALITY_ACTION}"
    r"(?:了|啦|好|成功|完成)", regex.IGNORECASE)


def _strip_identity_anchors(text):
    for pattern in _IDENTITY_ANCHORS:
        text = pattern.sub("", text)
    return text


# Internal control tags are invisible protocol, not prose.  They may arrive as
# a complete pair, an HTML-escaped pair, an orphan closing tag, or an unclosed
# tail.  Keep the cleaner deliberately narrower than a generic tag stripper:
# TTS still consumes its own wrapper, and sentinels consumed by downstream
# delivery paths must survive an incomplete tail.
_CONTROL_LITERAL_LT = r"(?:<|＜)"
_CONTROL_LITERAL_GT = r"(?:>|＞)"
_CONTROL_ESCAPED_LT = r"(?:&lt;|&#0*60;|&#x0*3c;)"
_CONTROL_ESCAPED_GT = r"(?:&gt;|&#0*62;|&#x0*3e;)"
REPLY_TARGET_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*reply"
_CONTROL_TAG_SPECS = (
    ("pc_reaction_expression", True, ()),
    ("pc_meta", True, ()),
    ("pc_member_safety", True, ()),
    # <pc_instr> is engine-only performance direction: it must never leak as
    # body text, and an unclosed tail is truncated like the other hidden
    # control families rather than left for the namespace fallback.
    ("pc_instr", True, ()),
    ("personality_sync", True, ()),
    ("tts", False, ("pc_tts",)),
    ("pc_reply", False, ()),
    ("thinking", False, ()),
    # The host itself injects <system_reminder> blocks and keeps them as
    # first-class conversation content:
    #   astrbot/core/astr_main_agent.py:1033
    #       "<system_reminder>" + "\n".join(system_parts) + "</system_reminder>"
    #   astrbot/builtin_stars/astrbot/group_chat_context.py:33-39  group context
    #   astrbot/dashboard/services/chat_service.py:446  recognises the prefix
    ("system_reminder", False, ()),
    # AstrBot names <think> as a real provider spelling beside <thinking>
    # (astrbot/core/provider/sources/openai_source.py:862 comment, and the regex
    # r"<(think|thinking)>" at :864), so registering only the long spelling
    # covered half of what its own parser accepts.
    # <reasoning> is deliberately NOT registered: nothing in AstrBot 4.29.1
    # produces it — there is no such literal anywhere in the tree, and
    # gemini_source.py:527-529 reads reasoning from the structured
    # ``part.thought`` flag rather than from text tags.
    ("think", False, ()),
    ("timer", False, ()),
    ("private_companion_context", False, ()),
    ("proactive_moment", False, ()),
    ("core_memory", False, ()),
    ("reference_data", False, ()),
)


def _control_family_pattern(name, aliases):
    """The tolerant name spelling accepted for one registered family."""
    if name == "pc_meta":
        return TRAILING_META_TAG_NAME
    if name == "pc_reaction_expression":
        return REACTION_EXPRESSION_TAG_NAME
    if name == "tts":
        return VOICE_TAG_NAME_PATTERN
    if name == "pc_reply":
        return REPLY_TARGET_TAG_NAME
    return "|".join(re.escape(item) for item in (name, *aliases))


_CONTROL_REGISTERED_PATTERN = "|".join(
    _control_family_pattern(name, aliases) for name, _truncate, aliases in _CONTROL_TAG_SPECS
)
_CONTROL_NAMESPACE_PATTERN = r"(?:pc_[A-Za-z0-9_-]+|private_companion_[A-Za-z0-9_-]+)"
_CONTROL_CANDIDATE_PATTERN = re.compile(
    rf"(?:{_CONTROL_LITERAL_LT}|{_CONTROL_ESCAPED_LT})\s*/?\s*"
    rf"(?:{_CONTROL_REGISTERED_PATTERN}|{_CONTROL_NAMESPACE_PATTERN})",
    re.IGNORECASE,
)
_CODE_QUOTE = re.compile(r" {0,3}>[ \t]?")
_CODE_FENCE = re.compile(r"[ \t]*(`{3,}|~{3,})(.*)")
_CODE_LIST_PREFIX = re.compile(r"[ \t]*(?:(?:[-+*]|[0-9]{1,9}[.)])[ \t]+)+")
_CODE_INDENT = re.compile(r"(?: {4}| {0,3}\t)")
_INLINE_CODE = re.compile(
    r"(?<!`)(?P<delimiter>`+)(?!`)(?:[^\r\n]|\r?\n(?![ \t]*\r?\n))+?"
    r"(?<!`)(?P=delimiter)(?!`)"
)
_CONTROL_CODE_MASK_HEAD = "\x01PCCS"
_CONTROL_CODE_MASK_TAIL = "\x02"
_CONTROL_CODE_MASK_ATTEMPTS = 4
_CONTROL_PAIRED_PAYLOAD_LIMIT = 20000
# Truncation must stop before a token another delivery stage still consumes.
# Bare "[" is not enough: a JSON array inside an unfinished payload must not
# be cut at the bracket and leak its tail.
_CONTROL_SENTINEL_START = r"(?:\[\[|\[[A-Za-z]|<<|&&[A-Za-z_]|\x00|\x01PCCS)"
_CONTROL_RULE_CACHE = {}


def _control_patterns(names, *, truncate):
    """Compile the four outbound leak shapes for one tag family."""
    flags = re.IGNORECASE | re.DOTALL
    literal_open = (
        rf"(?<!<){_CONTROL_LITERAL_LT}\s*(?:{names})\b[^<>]*?(?<!/){_CONTROL_LITERAL_GT}"
    )
    literal_close = (
        rf"{_CONTROL_LITERAL_LT}\s*/\s*(?:{names})\s*{_CONTROL_LITERAL_GT}"
    )
    escaped_open = (
        rf"{_CONTROL_ESCAPED_LT}\s*(?:{names})\b[^<>]*?(?<!/){_CONTROL_ESCAPED_GT}"
    )
    escaped_close = (
        rf"{_CONTROL_ESCAPED_LT}\s*/\s*(?:{names})\s*{_CONTROL_ESCAPED_GT}"
    )
    payload = rf"[\s\S]{{0,{_CONTROL_PAIRED_PAYLOAD_LIMIT}}}?"
    stop_at_sentinel = rf"(?:(?!{_CONTROL_SENTINEL_START})[\s\S])*"
    truncated = ()
    if truncate:
        truncated = (
            re.compile(rf"{literal_open}{stop_at_sentinel}", flags),
            re.compile(rf"{escaped_open}{stop_at_sentinel}", flags),
        )
    return {
        "probe": re.compile(
            rf"{literal_open}|{literal_close}|{escaped_open}|{escaped_close}", flags,
        ),
        "pairs": (
            re.compile(rf"{literal_open}{payload}{literal_close}", flags),
            re.compile(rf"{escaped_open}{payload}{escaped_close}", flags),
        ),
        "pair_probes": (
            re.compile(literal_close, flags),
            re.compile(escaped_close, flags),
        ),
        "truncated": truncated,
        "bare_open": re.compile(
            rf"(?:(?<!<){_CONTROL_LITERAL_LT}\s*(?:{names})\b"
            rf"(?:(?!{_CONTROL_SENTINEL_START})[^<>])*$"
            rf"|{_CONTROL_ESCAPED_LT}\s*(?:{names})\b"
            rf"(?:(?!{_CONTROL_SENTINEL_START}|{_CONTROL_ESCAPED_GT})[^<>])*$)",
            flags,
        ) if truncate else None,
        "orphan_closes": (
            re.compile(literal_close, flags),
            re.compile(escaped_close, flags),
        ),
        "any_open": re.compile(
            rf"{_CONTROL_LITERAL_LT}\s*(?:{names})\b"
            rf"(?![^<>]*?/\s*{_CONTROL_LITERAL_GT})"
            rf"|{_CONTROL_ESCAPED_LT}\s*(?:{names})\b"
            rf"(?![^<>]*?/\s*{_CONTROL_ESCAPED_GT})",
            flags,
        ),
        "any_close": re.compile(rf"{literal_close}|{escaped_close}", flags),
    }


def _control_namespace_pattern(excluded):
    """Namespace fallback for model-invented pc_* control tags."""
    guarded = set(excluded)
    families = []
    for prefix in ("pc_", "private_companion_"):
        guards = "".join(
            rf"(?!{re.escape(item[len(prefix):])}(?![A-Za-z0-9_-]))"
            for item in sorted(guarded)
            if item.startswith(prefix) and len(item) > len(prefix)
        )
        families.append(rf"{re.escape(prefix)}{guards}[A-Za-z0-9_-]+")
    return "(?:" + "|".join(families) + ")"


def _control_rules(exclude, *, truncate):
    key = (frozenset(exclude), bool(truncate))
    cached = _CONTROL_RULE_CACHE.get(key)
    if cached is not None:
        return cached
    rules = []
    registered = set()
    for name, allowed_truncate, aliases in _CONTROL_TAG_SPECS:
        names = (name, *aliases)
        registered.update(item.casefold() for item in names)
        if any(item.casefold() in exclude for item in names):
            continue
        alternation = _control_family_pattern(name, aliases)
        rules.append((name, _control_patterns(alternation, truncate=truncate and allowed_truncate)))
    # Unknown pc_* / private_companion_* tags are model-invented control
    # protocol too.  Registered families above stay authoritative; the fallback
    # only sees names the registry did not claim.
    fallback_names = tuple(sorted(registered))
    rules.append(("namespace", _control_patterns(
        _control_namespace_pattern(fallback_names), truncate=truncate,
    )))
    result = tuple(rules)
    if len(_CONTROL_RULE_CACHE) >= 8:
        _CONTROL_RULE_CACHE.clear()
    _CONTROL_RULE_CACHE[key] = result
    return result


def _code_quote_body(line, limit=None):
    depth, offset = 0, 0
    while limit is None or depth < limit:
        prefix = _CODE_QUOTE.match(line, offset)
        if not prefix:
            break
        depth, offset = depth + 1, prefix.end()
    return depth, line[offset:]


def _markdown_code_blocks(text):
    offset, fence = 0, None
    paragraph_depth = None
    for original in text.splitlines(keepends=True):
        line = original.rstrip("\r\n")
        end = offset + len(line)
        if fence:
            depth, body = _code_quote_body(line, fence_depth)
            if depth == fence_depth:
                closing = _CODE_FENCE.fullmatch(body)
                if closing and closing[1][0] == fence[0] and len(closing[1]) >= len(fence) and not closing[2].strip():
                    yield start, end
                    fence = None
                offset += len(original)
                continue
            yield start, offset
            fence = None
        depth, body = _code_quote_body(line)
        opening = _CODE_FENCE.fullmatch(_CODE_LIST_PREFIX.sub("", body, count=1))
        if opening and (opening[1][0] != "`" or "`" not in opening[2]):
            start, fence_depth, fence = offset, depth, opening[1]
            paragraph_depth = None
        elif _CODE_INDENT.match(body) and paragraph_depth != depth:
            yield offset, end
        elif body.strip():
            paragraph_depth = depth
        else:
            paragraph_depth = None
        offset += len(original)
    if fence:
        yield start, len(text)


def _inline_code_runs(text):
    cursor = 0
    for match in _INLINE_CODE.finditer(text):
        if cursor < match.start():
            yield False, text[cursor:match.start()]
        yield True, match.group(0)
        cursor = match.end()
    if cursor < len(text):
        yield False, text[cursor:]


def markdown_code_runs(text):
    """Yield literal Markdown code separately from text eligible for control tags."""
    cursor = 0
    for start, end in _markdown_code_blocks(text):
        yield from _inline_code_runs(text[cursor:start])
        yield True, text[start:end]
        cursor = end
    yield from _inline_code_runs(text[cursor:])


def mask_markdown_code(text):
    return "".join(re.sub(r"[^\r\n]", " ", run) if is_code else run
                   for is_code, run in markdown_code_runs(text))


def _mask_control_code_spans(value):
    runs = tuple(markdown_code_runs(value))
    spans = [run for is_code, run in runs if is_code]
    if not spans:
        return value, None
    for base in range(_CONTROL_CODE_MASK_ATTEMPTS):
        head = f"{_CONTROL_CODE_MASK_HEAD}{base}x"
        tokens = [f"{head}{index}{_CONTROL_CODE_MASK_TAIL}" for index in range(len(spans))]
        if any(token in value for token in tokens):
            continue
        placeholders = iter(tokens)
        masked = "".join(next(placeholders) if is_code else run for is_code, run in runs)
        restore = re.compile(rf"{re.escape(head)}(\d+){re.escape(_CONTROL_CODE_MASK_TAIL)}")
        return masked, (restore, spans)
    return value, None


def _restore_control_code_spans(value, restore):
    if restore is None:
        return value
    pattern, spans = restore

    def replace(match):
        index = int(match.group(1))
        return spans[index] if 0 <= index < len(spans) else match.group(0)

    return pattern.sub(replace, value)


def _drop_excess_control_closes(segment, patterns):
    """Delete only closing tags that clearly outnumber their openers."""
    open_count = len(patterns["any_open"].findall(segment))
    closes = list(patterns["any_close"].finditer(segment))
    excess = len(closes) - open_count
    if excess <= 0:
        return segment
    chunks, cursor = [], 0
    for index, match in enumerate(closes):
        if index < len(closes) - excess:
            continue
        chunks.append(segment[cursor:match.start()])
        cursor = match.end()
    chunks.append(segment[cursor:])
    return "".join(chunks)


def _may_have_control_pair(segment, patterns):
    """Whether any open tag can reach a later close within the payload cap."""
    opens = [match.end() for match in patterns["any_open"].finditer(segment)]
    if not opens:
        return False
    index = 0
    for close in patterns["any_close"].finditer(segment):
        while index < len(opens) and opens[index] <= close.start():
            index += 1
        if index and close.start() - opens[index - 1] <= _CONTROL_PAIRED_PAYLOAD_LIMIT:
            return True
    return False


def _clean_control_segment(segment, rules, *, truncate):
    for _pass in range(2):
        before = segment
        for _name, patterns in rules:
            has_probe = patterns["probe"].search(segment) is not None
            has_bare = patterns["bare_open"] is not None and patterns["bare_open"].search(segment) is not None
            if not has_probe and not has_bare:
                continue
            if has_probe:
                if _may_have_control_pair(segment, patterns):
                    for pair, close_probe in zip(patterns["pairs"], patterns["pair_probes"]):
                        if close_probe.search(segment) is not None:
                            segment = pair.sub("", segment)
                # With any closing tag present, never truncate: an oversized or
                # malformed pair must not silently consume the user's prose.
                if truncate and patterns["truncated"] and patterns["any_close"].search(segment) is None:
                    for pattern in patterns["truncated"]:
                        segment = pattern.sub("", segment)
            if patterns["bare_open"] is not None:
                segment = patterns["bare_open"].sub("", segment)
            if has_probe:
                segment = _drop_excess_control_closes(segment, patterns)
        if segment == before:
            break
    return segment


def strip_paired_control_blocks(text, *, exclude=("tts", "pc_reply"), preserve_code_spans=True, truncate=True):
    """Remove paired plugin control tags without eating downstream sentinels.

    Complete and escaped pairs, excess orphan closers, and truncate-authorized
    incomplete tails are removed.  Markdown code examples stay intact.  The
    function is intentionally stateless; the streaming adapter uses
    :class:`InternalExpressionProtocolFilter` to rejoin split tags.
    """
    if type(text) is not str:
        return text
    if not text or _CONTROL_CANDIDATE_PATTERN.search(text) is None:
        return text
    excluded = frozenset(str(item or "").casefold() for item in (exclude or ()))
    rules = _control_rules(excluded, truncate=truncate)
    masked, restore = (_mask_control_code_spans(text) if preserve_code_spans else (text, None))
    return _restore_control_code_spans(
        _clean_control_segment(masked, rules, truncate=truncate), restore,
    )


def has_tool_call_protocol(text):
    """Whether text carries a wire marker a provider failed to parse."""
    return type(text) is str and "DSML" in text.upper()


def strip_tool_call_protocol(text):
    """Drop tool-call wire syntax a provider left in the completion text.

    A complete envelope goes with its payload: the parameters hold the call's
    routing arguments, and showing them is never a reply.  An unterminated
    envelope goes from its first tag, because nothing after a broken protocol
    marker is trustworthy.  Visible prose around the envelope survives, so a
    turn that wrote only the call becomes empty and the delivery boundary drops
    it instead of posting the protocol.  Markdown code spans keep examples.
    """
    if not has_tool_call_protocol(text):
        return text
    masked, restore = _mask_control_code_spans(text)
    spans, open_tags = [], []
    for match in _TOOL_CALL_PROTOCOL_TAG.finditer(masked):
        name = (match.group("name") or "").casefold()
        if match.group("close"):
            for index in range(len(open_tags) - 1, -1, -1):
                if open_tags[index][0] == name:
                    spans.append((open_tags[index][1], match.end()))
                    del open_tags[index:]
                    break
            else:
                spans.append((match.start(), match.end()))
        elif name:
            open_tags.append((name, match.start()))
        else:
            spans.append((match.start(), match.end()))
    spans.extend((start, len(masked)) for _name, start in open_tags)
    spans = _merged(spans)
    if not spans:
        return text
    chunks, cursor = [], 0
    for start, end in spans:
        chunks.append(masked[cursor:start])
        cursor = end
    chunks.append(masked[cursor:])
    visible = "".join(chunks)
    truncated = _TOOL_CALL_PROTOCOL_START.search(visible)
    if truncated is not None:
        visible = visible[:truncated.start()]
    visible = _restore_control_code_spans(
        _TOOL_CALL_PROTOCOL_BLANKS.sub("\n\n", visible).strip(), restore)
    return visible


_TEXT_EMIT_CALL = re.compile(
    r"<\s*call\s*:[^<>]*>\s*\{\s*content\s*:\s*(?P<content>.*?)\}\s*<\s*/\s*call\s*>",
    re.IGNORECASE | re.DOTALL)
_UNCLOSED_EMIT_CALL = re.compile(
    r"^\s*<\s*call\s*:[^<>]*>\s*\{\s*content\s*:\s*(?P<content>.*?)\}?\s*$",
    re.IGNORECASE | re.DOTALL)


def unwrap_text_emit_calls(text):
    """Restore a provider's text-emit tool markup to the text it carries.

    Some gateways let a model "call" a synthetic text tool by writing
    ``<call:…>{content:…}</call>``.  When the host hands that back as plain
    text, deleting the markup would delete the reply, so keep the payload.
    """
    if type(text) is not str or "<" not in text:
        return text
    visible = _TEXT_EMIT_CALL.sub(lambda match: match.group("content").strip(), text)
    if "<" in visible and re.search(r"<\s*call\s*:", visible, re.IGNORECASE):
        match = _UNCLOSED_EMIT_CALL.match(visible)
        if match is not None:
            visible = match.group("content").strip()
    return visible


def has_closing_tag(text):
    """Return True when prose outside markdown code carries <pc_closing/> or <pc_meta> closing=true."""
    if type(text) is not str or not text:
        return False
    masked, _restore = _mask_control_code_spans(text)
    if _CLOSING_PROTOCOL_TAG.search(masked) is not None:
        return True
    if "meta" in masked.casefold():
        from .trailing_meta import extract_trailing_meta
        _, meta = extract_trailing_meta(text)
        return meta.closing is True
    return False


def strip_trailing_meta_protocol(text):
    """Strip invisible <pc_meta>...</pc_meta> (and self-closing <pc_meta/>) outside code spans."""
    if type(text) is not str or not text:
        return text
    if "meta" not in text.casefold():
        return text
    cleaned = strip_paired_control_blocks(text, exclude=("tts", "pc_reply", "pc_reaction_expression", "pc_member_safety",
                                                         "personality_sync", "thinking", "system_reminder",
                                                         "think", "timer", "private_companion_context",
                                                         "proactive_moment", "core_memory", "reference_data"))
    masked, restore = _mask_control_code_spans(cleaned)
    if _TRAILING_META_SELF_CLOSING.search(masked) is not None:
        cleaned = _restore_control_code_spans(_TRAILING_META_SELF_CLOSING.sub("", masked), restore)
    return cleaned


def has_internal_trailing_protocol(text):
    """Fast check for invisible trailing protocol markers in plain reply text."""
    if type(text) is not str or not text:
        return False
    folded = text.casefold()
    if "pc" not in folded:
        return False
    return (
        "meta" in folded
        or ("reaction" in folded and "expression" in folded)
        or "closing" in folded
        or "done" in folded
        or "no_reply" in folded
        or "noreply" in folded
        or "boundary" in folded
        or "harassment" in folded
        or "reply" in folded
    )


def has_turn_done_sentinel(text):
    """Return True when *text* carries an explicit <pc_turn_done/> / <pc_meta done="true"/> sentinel outside code spans."""
    if type(text) is not str or not text:
        return False
    folded = text.casefold()
    if "pc" not in folded:
        return False
    masked, _ = _mask_control_code_spans(text)
    return (
        _TURN_DONE_PROTOCOL_TAG.search(masked) is not None
        or _TRAILING_META_DONE_TRUE.search(masked) is not None
    )


def strip_turn_done_protocol(text):
    """Strip invisible <pc_turn_done/> / <pc_no_reply/> tags outside markdown code spans."""
    if type(text) is not str or not text:
        return text
    masked, restore = _mask_control_code_spans(text)
    if _TURN_DONE_PROTOCOL_TAG.search(masked) is None:
        return text
    cleaned = _TURN_DONE_PROTOCOL_TAG.sub("", masked)
    return _restore_control_code_spans(cleaned, restore)


def strip_closing_protocol(text):
    """Strip invisible <pc_closing/> tags outside markdown code spans."""
    if type(text) is not str or not text:
        return text
    masked, restore = _mask_control_code_spans(text)
    if _CLOSING_PROTOCOL_TAG.search(masked) is None:
        return text
    cleaned = _CLOSING_PROTOCOL_TAG.sub("", masked)
    return _restore_control_code_spans(cleaned, restore)


def extract_boundary_flag(text):
    """Extract and remove an optional invisible <pc_boundary_flag reason="..."/> tag.

    Returns ``(clean_text, flag_or_none)`` where ``flag`` is ``{"reason": str}``
    (redacted and bounded to 120 chars). Code spans are preserved verbatim.
    """
    if type(text) is not str or not text:
        return text, None
    masked, restore = _mask_control_code_spans(text)
    match = _BOUNDARY_FLAG_BLOCK.search(masked)
    if match is None:
        if _BOUNDARY_FLAG_STRAY.search(masked) is None:
            return text, None
        cleaned = _BOUNDARY_FLAG_STRAY.sub("", masked)
        return _restore_control_code_spans(cleaned, restore), None
    attrs = match.group("attrs") or ""
    body = match.group("body") or ""
    raw_reason = ""
    attr_match = _REASON_ATTR.search(attrs)
    if attr_match is not None:
        raw_reason = attr_match.group(1) or attr_match.group(2) or attr_match.group(3) or ""
    elif body.strip():
        raw_reason = body.strip()
    from companion_v2.sources.privacy import redact_text
    reason = " ".join(redact_text(str(raw_reason)).split())[:120]
    cleaned = _BOUNDARY_FLAG_STRAY.sub("", _BOUNDARY_FLAG_BLOCK.sub("", masked))
    return _restore_control_code_spans(cleaned, restore), {"reason": reason}


def strip_boundary_flag_protocol(text):
    """Remove invisible <pc_boundary_flag .../> tags outside markdown code spans."""
    clean, _ = extract_boundary_flag(text)
    return clean


def strip_leaked_reply_envelope(text):
    """Strip leaked bracketed history/proactive envelope prefixes outside code blocks."""
    if type(text) is not str or "【" not in text:
        return text
    runs = list(markdown_code_runs(text))
    if runs and runs[0][0]:
        return text
    cleaned = text
    while True:
        match = _LEAKED_REPLY_ENVELOPE_RE.match(cleaned)
        if match is None:
            break
        cleaned = cleaned[match.end():]
    return cleaned




_REPLY_TARGET_TAG_RE = re.compile(
    rf"(?<!<){_CONTROL_LITERAL_LT}\s*(?P<close>/)?\s*(?P<name>{REPLY_TARGET_TAG_NAME})"
    rf"(?=$|[^A-Za-z0-9_-])(?P<attrs>[^<>]*?)(?P<self>/)?\s*{_CONTROL_LITERAL_GT}",
    re.IGNORECASE | re.DOTALL,
)
_REPLY_TARGET_ATTR_RE = re.compile(
    r"""(?i)\b(?P<key>slot|to|quote)\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s"'=<>`/]+))"""
)


def parse_reply_target_attrs(attrs):
    """Extract normalized ``slot`` / ``to`` / ``quote`` attributes from a ``<pc_reply>`` tag."""
    if type(attrs) is not str or not attrs.strip():
        return {}
    parsed = {}
    for match in _REPLY_TARGET_ATTR_RE.finditer(attrs):
        key = (match.group("key") or "").casefold()
        value = match.group("dq")
        if value is None:
            value = match.group("sq")
        if value is None:
            value = match.group("bare") or ""
        cleaned = value.strip()
        if key and cleaned:
            parsed[key] = cleaned
    return parsed


def split_reply_target_blocks(text):
    """Split non-streaming reply text into ordered ``(attrs_or_none, body)`` target blocks.

    Tags inside Markdown code spans stay untouched. When no ``<pc_reply>`` tag is
    present outside code spans, returns ``[{"attrs": None, "text": text}]``.
    """
    if type(text) is not str or not text or "reply" not in text.casefold():
        return [{"attrs": None, "text": text}] if type(text) is str else []
    masked, restore = _mask_control_code_spans(text)
    matches = list(_REPLY_TARGET_TAG_RE.finditer(masked))
    if not matches:
        return [{"attrs": None, "text": text}]
    blocks = []
    current_attrs = None
    cursor = 0
    for match in matches:
        chunk = masked[cursor:match.start()]
        if chunk:
            restored = _restore_control_code_spans(chunk, restore)
            if restored.strip():
                blocks.append({"attrs": current_attrs, "text": restored})
        is_close = bool(match.group("close"))
        is_self = bool(match.group("self"))
        if is_close:
            current_attrs = None
        elif not is_self:
            current_attrs = parse_reply_target_attrs(match.group("attrs") or "")
        cursor = match.end()
    tail = masked[cursor:]
    if tail:
        restored = _restore_control_code_spans(tail, restore)
        if restored.strip():
            blocks.append({"attrs": current_attrs, "text": restored})
    return blocks


def strip_reply_target_protocol(text):
    """Unwrap ``<pc_reply ...>``/``</pc_reply>`` wrapper tags while preserving inner prose."""
    if type(text) is not str or not text or "reply" not in text.casefold():
        return text
    masked, restore = _mask_control_code_spans(text)
    if _REPLY_TARGET_TAG_RE.search(masked) is None:
        return text
    cleaned = _REPLY_TARGET_TAG_RE.sub("", masked)
    return _restore_control_code_spans(cleaned, restore)


def strip_internal_expression_protocol(text, *, preserve_reply_target=False):
    """Remove internal control blocks and unparsed tool-call syntax."""
    if type(text) is str and "end" in text:
        literals = []
        offset = 0
        for is_code, run in markdown_code_runs(text):
            end = offset + len(run)
            if is_code:
                literals.append((offset, end))
            offset = end
        text = _BARE_DRAFT_BLOCK.sub(
            lambda match: match[0] if any(start < match.end() and match.start() < end
                                        for start, end in literals) else "", text)
    cleaned = strip_tool_call_protocol(strip_paired_control_blocks(unwrap_text_emit_calls(text)))
    cleaned = strip_trailing_meta_protocol(cleaned)
    cleaned = strip_turn_done_protocol(cleaned)
    cleaned = strip_boundary_flag_protocol(strip_closing_protocol(cleaned))
    if preserve_reply_target:
        return strip_leaked_reply_envelope(cleaned)
    return strip_leaked_reply_envelope(strip_reply_target_protocol(cleaned))


def _partial_protocol_match(pattern, text):
    match = pattern.search(text, partial=True)
    if match is not None and match.partial and match.start() == match.end():
        return None
    return match


_STREAM_META_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*meta"
_STREAM_MEMBER_SAFETY_TAG_NAME = r"p[\s._-]*c{1,2}[\s._-]*member[\s._-]*safety"
_STREAM_PERSONALITY_SYNC_TAG_NAME = r"personality[\s._-]*sync"
_STREAM_CONTROL_TAG_NAME = (
    rf"(?:{REACTION_EXPRESSION_TAG_NAME}"
    rf"|{CLOSING_TAG_NAME}"
    rf"|{TURN_DONE_TAG_NAME}"
    rf"|{BOUNDARY_FLAG_TAG_NAME}"
    rf"|{VOICE_TAG_NAME_PATTERN}"
    rf"|{REPLY_TARGET_TAG_NAME}"
    rf"|{_STREAM_META_TAG_NAME}"
    rf"|{_STREAM_MEMBER_SAFETY_TAG_NAME}"
    rf"|{_STREAM_PERSONALITY_SYNC_TAG_NAME}"
    rf"|thinking|think"
    rf"|system_reminder|timer|private_companion_context|proactive_moment|core_memory|reference_data"
    rf"|(?:pc_|private_companion_(?!split(?![A-Za-z0-9_-])))[A-Za-z0-9_-]+)"
)
_STREAM_CONTROL_TAG_PROTOCOL = regex.compile(
    rf"(?<!<){_PROTOCOL_LT}\s*(?P<close>/)?\s*(?P<name>{_STREAM_CONTROL_TAG_NAME})"
    rf"(?=$|[^A-Za-z0-9_-])(?P<attrs>[^<>]*?)(?P<self>/)?\s*{_PROTOCOL_GT}",
    regex.IGNORECASE | regex.DOTALL,
)
_STREAM_TRUNCATED_CONTROL_HEAD = re.compile(
    rf"(?is)^(?<!<){_PROTOCOL_LT}\s*/?\s*"
    r"(?:p(?:[\s._-]*c|ersonality|rivate_companion|roactive_moment)|th(?:i|$)|tt(?:s|$)"
    r"|system_reminder|timer|core_memory|reference_data)",
)
_STREAM_STYLE_SING = re.compile(
    r"""(?:^|\s)style\s*=\s*(?:"sing"|'sing'|sing(?:\s|$|/))""",
    re.IGNORECASE,
)


@lru_cache(maxsize=64)
def _stream_close_pattern(family_pattern):
    return regex.compile(
        rf"{_PROTOCOL_LT}\s*/\s*(?:{family_pattern})\s*{_PROTOCOL_GT}",
        regex.IGNORECASE | regex.DOTALL,
    )


def _classify_stream_tag(raw_name):
    """Return ``(kind, canonical_name, close_family_pattern)`` for a matched stream tag.

    ``kind`` is one of:
    - ``"voice"``: wrapper-only tag (strip open/close tags, preserve inner prose
      and track authored speech spans for incremental TTS).
    - ``"closing"``: self-contained tag (strip tag immediately; never enters block).
    - ``"boundary_flag"``: self-closing or paired opaque block.
    - ``"block"``: opaque paired control block (strip open tag, payload and close tag).
    """
    normalized = re.sub(r"[\s._-]+", "", str(raw_name or "").casefold())
    if canonical_voice_tag(raw_name) in {"pc_tts", "tts"}:
        return "voice", "pc_tts", VOICE_TAG_NAME_PATTERN
    if normalized in {"pcreply", "pccreply"}:
        return "reply_target", "pc_reply", REPLY_TARGET_TAG_NAME
    if normalized in {"pcclosing", "pccclosing"}:
        return "closing", "pc_closing", CLOSING_TAG_NAME
    if normalized in {"pcturndone", "pccturndone", "pcnoreply", "pccnoreply"}:
        return "closing", "pc_turn_done", TURN_DONE_TAG_NAME
    if normalized in {"pcboundaryflag", "pccboundaryflag", "pcharassmentflag", "pccharassmentflag"}:
        return "boundary_flag", "pc_boundary_flag", BOUNDARY_FLAG_TAG_NAME
    if normalized in {"pcreactionexpression", "pccreactionexpression"}:
        return "block", "pc_reaction_expression", REACTION_EXPRESSION_TAG_NAME
    if normalized in {"pcmeta", "pccmeta"}:
        return "block", "pc_meta", _STREAM_META_TAG_NAME
    if normalized in {"pcmembersafety", "pccmembersafety"}:
        return "block", "pc_member_safety", _STREAM_MEMBER_SAFETY_TAG_NAME
    if normalized == "personalitysync":
        return "block", "personality_sync", _STREAM_PERSONALITY_SYNC_TAG_NAME
    lowered = str(raw_name or "").casefold()
    if lowered in {"think", "thinking", "system_reminder", "timer",
                   "private_companion_context", "proactive_moment", "core_memory", "reference_data"}:
        return "block", lowered, regex.escape(lowered)
    return "block", lowered, regex.escape(lowered)


class InternalExpressionProtocolFilter:
    """Zero-leak streaming state machine for internal control tags across chunk boundaries.

    Holds partial tag prefixes across arbitrary chunk splits so opaque control
    blocks (``<pc_meta>``, ``<pc_reaction_expression>``, ``<pc_member_safety>``,
    ``<personality_sync>``, ``<think>``/``<thinking>``, ``<pc_boundary_flag>``,
    and unknown ``pc_*`` blocks), self-closing markers (``<pc_closing/>``,
    ``<pc_boundary_flag .../>``), and voice wrappers (``<pc_tts>``/``</pc_tts>``)
    never leak partial fragments while visible prose flushes immediately.
    """

    def __init__(self, *, on_block=None, preserve_voice_tags=False, preserve_reply_target_tags=False):
        self._pending = ""
        self._inside_block = False
        self._block_name = ""
        self._block_attrs = ""
        self._block_open_raw = ""
        self._block_close_pattern = None
        self._on_block = on_block
        self._preserve_voice_tags = bool(preserve_voice_tags)
        self._preserve_reply_target_tags = bool(preserve_reply_target_tags)
        self._visible_chunks = []
        self._visible_len = 0
        self._voice_open = None
        self._voice_spans = []
        self._voice_singing = False
        self._reply_target_open = None

    def _emit_visible(self, visible_out, text, events=None):
        if not text:
            return
        visible_out.append(text)
        if events is not None:
            events.append(("text", text))
        self._visible_chunks.append(text)
        self._visible_len += len(text)
        if self._voice_open is not None:
            self._voice_open["chunks"].append(text)

    def _close_active_voice(self):
        if self._voice_open is None:
            return
        spoken = "".join(self._voice_open["chunks"])
        if spoken.strip():
            cue = self._voice_open.get("cue")
            if cue is not None and not cue.is_default:
                from .voice_reply import AuthoredSpeech
                spoken = AuthoredSpeech(spoken, lang=cue.lang, cue=cue)
            self._voice_spans.append((
                self._voice_open["start"],
                spoken,
                self._voice_open["lang"],
                self._voice_open["singing"],
            ))
            if self._voice_open["singing"]:
                self._voice_singing = True
        self._voice_open = None

    def _notify_block(self, canonical, attrs, body, raw):
        if callable(self._on_block):
            try:
                self._on_block(canonical, attrs, body, raw)
            except Exception:
                pass

    @property
    def visible_text(self):
        """All clean visible text emitted so far."""
        return "".join(self._visible_chunks)

    @property
    def active_reply_target(self):
        """Currently open ``<pc_reply ...>`` attributes, if any."""
        return self._reply_target_open

    @property
    def voice_singing(self):
        """Whether any parsed voice wrapper requested singing style."""
        return bool(self._voice_singing or (self._voice_open and self._voice_open.get("singing")))

    def voice_spans(self):
        """Completed and currently open ``(offset, text, lang, singing)`` voice spans."""
        spans = list(self._voice_spans)
        if self._voice_open is not None:
            spoken = "".join(self._voice_open["chunks"])
            if spoken.strip():
                cue = self._voice_open.get("cue")
                if cue is not None and not cue.is_default:
                    from .voice_reply import AuthoredSpeech
                    spoken = AuthoredSpeech(spoken, lang=cue.lang, cue=cue)
                spans.append((
                    self._voice_open["start"],
                    spoken,
                    self._voice_open["lang"],
                    self._voice_open["singing"],
                ))
        return tuple(spans)

    def _feed_internal(self, text, *, collect_events=False):
        if type(text) is not str or not text:
            return ("", []) if collect_events else ""
        buffer = self._pending + text
        self._pending = ""
        visible = []
        events = [] if collect_events else None
        while buffer:
            if self._inside_block:
                closing = _partial_protocol_match(self._block_close_pattern, buffer)
                if closing is None or closing.partial:
                    # Keep the payload too: an unfinished block may contain a
                    # delivery sentinel that must be recovered by finish().
                    self._pending = buffer
                    break
                body = buffer[:closing.start()]
                raw_block = self._block_open_raw + buffer[:closing.end()]
                canonical, attrs = self._block_name, self._block_attrs
                buffer = buffer[closing.end():]
                self._inside_block = False
                self._block_name = ""
                self._block_attrs = ""
                self._block_open_raw = ""
                self._block_close_pattern = None
                self._notify_block(canonical, attrs, body, raw_block)
                continue

            match = _partial_protocol_match(_STREAM_CONTROL_TAG_PROTOCOL, buffer)
            if match is None:
                self._emit_visible(visible, buffer, events)
                break
            self._emit_visible(visible, buffer[:match.start()], events)
            if match.partial:
                self._pending = buffer[match.start():]
                break
            raw_tag = match.group(0)
            is_close = bool(match.group("close"))
            is_self = bool(match.group("self"))
            raw_name = match.group("name") or ""
            attrs = match.group("attrs") or ""
            kind, canonical, close_family = _classify_stream_tag(raw_name)
            buffer = buffer[match.end():]

            if kind == "voice":
                if self._preserve_voice_tags:
                    self._emit_visible(visible, raw_tag, events)
                elif is_close:
                    self._close_active_voice()
                elif not is_self:
                    self._close_active_voice()
                    cue = extract_voice_delivery_cue(attrs)
                    self._voice_open = {
                        "start": self._visible_len,
                        "lang": cue.lang,
                        "cue": cue,
                        "singing": bool(_STREAM_STYLE_SING.search(attrs)),
                        "chunks": [],
                    }
                continue

            if kind == "reply_target":
                if is_close:
                    self._reply_target_open = None
                    if self._preserve_reply_target_tags:
                        self._emit_visible(visible, raw_tag, events)
                    elif events is not None:
                        events.append(("target_close", None))
                elif not is_self:
                    parsed_attrs = parse_reply_target_attrs(attrs)
                    self._reply_target_open = parsed_attrs
                    if self._preserve_reply_target_tags:
                        self._emit_visible(visible, raw_tag, events)
                    elif events is not None:
                        events.append(("target_open", parsed_attrs))
                elif self._preserve_reply_target_tags:
                    self._emit_visible(visible, raw_tag, events)
                continue

            if kind == "closing":
                if not is_close:
                    self._notify_block(canonical, attrs, "", raw_tag)
                continue

            if is_close:
                # Stray orphan closing tag outside a block: drop silently.
                continue

            if is_self:
                self._notify_block(canonical, attrs, "", raw_tag)
                continue

            self._inside_block = True
            self._block_name = canonical
            self._block_attrs = attrs
            self._block_open_raw = raw_tag
            self._block_close_pattern = _stream_close_pattern(close_family)
        joined = "".join(visible)
        return (joined, events) if collect_events else joined

    def feed(self, text):
        return self._feed_internal(text, collect_events=False)

    def feed_routed(self, text):
        """Return ordered ``('target_open', attrs) | ('text', chunk) | ('target_close', None)`` events."""
        _joined, events = self._feed_internal(text, collect_events=True)
        return events

    def flush_segment(self):
        """Flush safe pending plain text before an inline non-text component without ending the stream."""
        if self._inside_block or not self._pending:
            return ""
        if _STREAM_TRUNCATED_CONTROL_HEAD.match(self._pending) is not None:
            return ""
        pending = self._pending
        self._pending = ""
        visible = []
        self._emit_visible(visible, pending)
        return "".join(visible)

    def flush_segment_routed(self):
        text = self.flush_segment()
        return [("text", text)] if text else []

    def finish(self):
        """End the stream, preserving sentinels trapped in an unclosed protocol tail."""
        pending = self._pending
        inside_block = self._inside_block
        self._pending = ""
        self._inside_block = False
        self._block_name = ""
        self._block_attrs = ""
        self._block_open_raw = ""
        self._block_close_pattern = None
        self._reply_target_open = None
        self._close_active_voice()
        if not pending:
            return ""
        if not inside_block and _STREAM_TRUNCATED_CONTROL_HEAD.match(pending) is None:
            # Trailing plain text such as a bare "<" at EOF is not a control tag.
            self._visible_chunks.append(pending)
            self._visible_len += len(pending)
            return pending
        match = re.search(_CONTROL_SENTINEL_START, pending)
        recovered = pending[match.start():] if match is not None else ""
        if recovered:
            self._visible_chunks.append(recovered)
            self._visible_len += len(recovered)
        return recovered

    def finish_routed(self):
        was_open = self._reply_target_open is not None
        recovered = self.finish()
        events = []
        if recovered:
            events.append(("text", recovered))
        if was_open:
            events.append(("target_close", None))
        return events


_CLEANUP_SCOPE_ALIASES = {
    "all": "all", "entire": "all", "整段": "all", "全部": "all", "完整": "all",
    "leading": "leading", "句首": "leading", "开头": "leading", "段首": "leading",
    "middle": "middle", "句中": "middle", "中间": "middle", "段中": "middle",
    "trailing": "trailing", "句尾": "trailing", "结尾": "trailing", "段尾": "trailing",
}
_CLEANUP_SCOPE_ORDER = ("leading", "middle", "trailing")
_CLEANUP_SCOPE_SPLIT = re.compile(r"[、,，;；/\s]+")


def _cleanup_scopes(value):
    """Parse the legacy enum or a user-ordered, multi-select scope string."""
    if type(value) is not str:
        raise ValueError("presentation cleanup mode or scope is invalid")
    tokens = [token for token in _CLEANUP_SCOPE_SPLIT.split(value.strip()) if token]
    selected = []
    for token in tokens:
        canonical = _CLEANUP_SCOPE_ALIASES.get(token.casefold(), _CLEANUP_SCOPE_ALIASES.get(token))
        if canonical is None:
            raise ValueError("presentation cleanup mode or scope is invalid")
        if canonical == "all":
            return frozenset(_CLEANUP_SCOPE_ORDER)
        if canonical not in selected:
            selected.append(canonical)
    if not selected:
        raise ValueError("presentation cleanup mode or scope is invalid")
    return frozenset(selected)


_BRACKET_PAIRS = {"(": ")", "（": "）"}
_QUOTE_PAIRS = {
    '"': '"',
    "'": "'",
    "“": "”",
    "‘": "’",
    "「": "」",
    "『": "』",
}
_STRUCTURAL_PROTECTED_CHARS = frozenset(":：=+/\\《》%@#&<>|$")
_SENTENCE_BOUNDARY_CHARS = frozenset("。！？!?…~～\n\r\t ")
_MAX_ACTION_BRACKET_INNER_CHARS = 40
_KAOMOJI_SYMBOL_RATIO_THRESHOLD = 0.35


def _is_han_char(ch: str) -> bool:
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0xF900 <= code <= 0xFAFF
    )


def _quoted_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Locate balanced quotation spans so quoted speech is never altered."""
    spans: list[tuple[int, int]] = []
    idx = 0
    length = len(text)
    while idx < length:
        opener = text[idx]
        closer = _QUOTE_PAIRS.get(opener)
        if closer is None:
            idx += 1
            continue
        end = text.find(closer, idx + 1)
        if end == -1:
            idx += 1
            continue
        spans.append((idx, end + 1))
        idx = end + 1
    return tuple(spans)


def _non_bracket_protected_ranges(text, statements=()):
    """Protected spans excluding outer ``()``/``（）`` so structural bracket cleanup can inspect them.

    Preserves code blocks, inline code, URLs, protocol tags, grounded ``statements``,
    quotes (``""`` / ``“”`` / ``''`` / ``‘’`` / ``「」`` / ``『』``), and book/square brackets.
    """
    literals = tuple(match.span() for match in _LITERALS.finditer(text))
    markdown_text = "".join(re.sub(r"\S", "x", chunk) if protected else chunk
                            for chunk, protected in _chunks(text, literals))
    ranges = list(protected_ranges(markdown_text, explicit=True)) + list(control_token_ranges(text))
    ranges.extend(literals)
    for statement in statements:
        if not statement:
            continue
        start = 0
        while (start := text.find(statement, start)) >= 0:
            ranges.append((start, start + len(statement)))
            start += len(statement)
    non_paren_pairs = {k: v for k, v in _PAIRS.items() if k not in ("(", "（")}
    fixed = _merged(ranges)
    stack, index, escaped = [], 0, False
    for offset, char in enumerate(text):
        while index < len(fixed) and offset >= fixed[index][1]:
            index += 1
        if index < len(fixed) and fixed[index][0] <= offset < fixed[index][1]:
            continue
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if stack and char == non_paren_pairs[stack[-1][1]]:
            start, _ = stack.pop()
            if not stack:
                ranges.append((start, offset + 1))
        elif stack and stack[-1][1] in ('"', "“"):
            continue
        elif char in non_paren_pairs:
            stack.append((offset, char))
    if stack:
        ranges.append((stack[0][0], len(text)))
    return _merged(ranges)


def _overlaps_any(start: int, end: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(a < end and b > start for a, b in ranges)


def _is_structural_stage_direction_body(inner: str) -> bool:
    """Pure syntactic/Unicode-category predicate (ZERO hardcoded emotion/action wordlists).

    Protects:
    - Kaomoji / non-Han emoticons (0 Han chars, or symbol/punctuation ratio >= 0.35,
      or non-Han/non-space ratio >= 0.50).
    - Numbers / indices / timestamps / math / book titles / key-value notes
      (any digit/number category Nd/No, Latin letters, or ``:：=+/\\《》%@#&<>|$``).
    """
    stripped = inner.strip()
    if not stripped or len(stripped) > _MAX_ACTION_BRACKET_INNER_CHARS or "\n" in stripped or "\r" in stripped:
        return False
    # Reject nested brackets inside the candidate body.
    if any(ch in "()（）" for ch in stripped):
        return False
    han_count = 0
    symbol_punct_count = 0
    non_space_count = 0
    for ch in stripped:
        if ch.isspace():
            continue
        non_space_count += 1
        if ch in _STRUCTURAL_PROTECTED_CHARS:
            return False
        cat = unicodedata.category(ch)
        if cat in ("Nd", "No", "Nl"):
            return False
        if _is_han_char(ch):
            han_count += 1
        elif cat and cat[0] in ("S", "P", "M"):
            symbol_punct_count += 1
        else:
            # ASCII/Latin/Greek/Cyrillic/Kana/Hangul letter -> protect non-Han text & kaomoji
            return False
    if non_space_count == 0 or han_count == 0:
        return False
    if symbol_punct_count >= 2 and (symbol_punct_count / non_space_count) >= _KAOMOJI_SYMBOL_RATIO_THRESHOLD:
        return False
    if (non_space_count - han_count) / non_space_count >= 0.5:
        return False
    return True


def _has_structural_boundary(text: str, start: int, end: int) -> bool:
    """True when the bracket sits at a line/sentence/edge boundary (not mid-clause appositive)."""
    left_boundary = start == 0 or text[start - 1] in _SENTENCE_BOUNDARY_CHARS
    right_boundary = end == len(text) or text[end] in _SENTENCE_BOUNDARY_CHARS
    return left_boundary or right_boundary


def strip_structural_action_brackets(
    text: str,
    *,
    protected_ranges: tuple[tuple[int, int], ...] = (),
) -> str:
    """Strip standalone stage-direction brackets via pure syntax rules (0 wordlists)."""
    if type(text) is not str or not text:
        return text
    if "(" not in text and "（" not in text:
        return text
    guarded = tuple(protected_ranges) + _quoted_spans(text)
    removals: list[tuple[int, int]] = []
    idx = 0
    length = len(text)
    while idx < length:
        opener = text[idx]
        closer = _BRACKET_PAIRS.get(opener)
        if closer is None:
            idx += 1
            continue
        end = text.find(closer, idx + 1)
        if end == -1:
            idx += 1
            continue
        span_end = end + 1
        inner = text[idx + 1:end]
        if (
            not _overlaps_any(idx, span_end, guarded)
            and _has_structural_boundary(text, idx, span_end)
            and _is_structural_stage_direction_body(inner)
        ):
            removals.append((idx, span_end))
            idx = span_end
        else:
            idx += 1
    if not removals:
        return text
    out: list[str] = []
    cursor = 0
    for start, end in removals:
        out.append(text[cursor:start])
        # When removing a bracket right after fullwidth sentence punctuation, also
        # consume one horizontal space that only existed to separate the bracket.
        if start > 0 and text[start - 1] in "。！？…～" and end < length and text[end] in " \t":
            end += 1
        cursor = end
    out.append(text[cursor:])
    rebuilt = "".join(out)
    # Collapse horizontal spaces introduced right at removal boundaries without altering newlines.
    rebuilt = re.sub(r"[ \t]{2,}", " ", rebuilt)
    rebuilt = "\n".join(line.strip(" \t") for line in rebuilt.split("\n"))
    rebuilt = rebuilt.strip()
    return rebuilt if rebuilt else text


class BracketCleanupPolicy(Protocol):
    """Boundary policy for optional stage-direction bracket cleanup."""

    def clean(self, text: str, *, protected_ranges: tuple[tuple[int, int], ...] = ()) -> str: ...


class NoOpBracketCleanupPolicy:
    def clean(self, text: str, *, protected_ranges: tuple[tuple[int, int], ...] = ()) -> str:
        return text


class StructuralActionBracketCleanupPolicy:
    def clean(self, text: str, *, protected_ranges: tuple[tuple[int, int], ...] = ()) -> str:
        return strip_structural_action_brackets(text, protected_ranges=protected_ranges)


BRACKET_CLEANUP_REGISTRY: MappingProxyType[bool, BracketCleanupPolicy] = MappingProxyType({
    False: NoOpBracketCleanupPolicy(),
    True: StructuralActionBracketCleanupPolicy(),
})


def resolve_bracket_cleanup_policy(enabled: bool) -> BracketCleanupPolicy:
    """Resolve bracket cleanup strategy from ``BRACKET_CLEANUP_REGISTRY``."""
    return BRACKET_CLEANUP_REGISTRY.get(bool(enabled), BRACKET_CLEANUP_REGISTRY[False])


@dataclass(frozen=True)
class ReplyTextPolicy:
    # New windows inherit the presentation cleanup rules.  A stored False
    # remains an explicit opt-out at the role or window layer.
    content_cleanup_enabled: bool = True
    content_cleanup_mode: str = "words"
    content_cleanup_scope: str = "trailing"
    content_cleanup_rule: str = r"[\n]"
    content_cleanup_words: str = json.dumps(["\n"])
    content_replacement_enabled: bool = False
    content_replacements: str = "[]"
    framework_error_guard_enabled: bool = True
    model_failure_notice: str = ""
    framework_guard_replacement: str = ""
    enable_forbidden_word_recall: bool = False
    recall_forbidden_words: str = "[]"
    recall_forbidden_scope: str = "bot_and_group"
    recall_forbidden_word_case_sensitive: bool = False
    strip_action_brackets_enabled: bool = False
    reply_length_preference: str = humanized_expression.DEFAULT_REPLY_LENGTH_PREFERENCE
    attention_drift_level: str = humanized_expression.DEFAULT_ATTENTION_DRIFT_LEVEL
    attention_anchor_policy: str = humanized_expression.DEFAULT_ATTENTION_ANCHOR_POLICY
    attention_reaction_style: str = humanized_expression.DEFAULT_ATTENTION_REACTION_STYLE
    group_attention_drift_level: str = ""
    group_attention_anchor_policy: str = ""
    group_attention_reaction_style: str = ""
    style_micro_facet_enabled: bool = False
    style_micro_facet_probability: float = humanized_expression.DEFAULT_STYLE_MICRO_FACET_PROBABILITY
    style_micro_facets: str = ""
    style_prompt: str = ""
    prompt_style_mode: str = humanized_expression.DEFAULT_PROMPT_STYLE
    enable_humanized_expression: bool = False
    humanized_expression_prompt: str = humanized_expression.DEFAULT_PROMPT

    def __post_init__(self):
        if any(type(value) is not bool for value in (self.content_cleanup_enabled, self.content_replacement_enabled,
                                                     self.framework_error_guard_enabled, self.enable_forbidden_word_recall,
                                                     self.recall_forbidden_word_case_sensitive,
                                                     self.strip_action_brackets_enabled,
                                                     self.enable_humanized_expression,
                                                     self.style_micro_facet_enabled)):
            raise ValueError("presentation switches must be boolean")
        if self.recall_forbidden_scope not in FORBIDDEN_WORD_SCOPES:
            raise ValueError("forbidden word scope is invalid")
        if self.prompt_style_mode not in humanized_expression.PROMPT_STYLE_MODES:
            raise ValueError("prompt style mode is invalid")
        if self.reply_length_preference not in humanized_expression.REPLY_LENGTH_PREFERENCES:
            raise ValueError("reply length preference is invalid")
        if self.attention_drift_level not in humanized_expression.ATTENTION_DRIFT_LEVELS:
            raise ValueError("attention drift level is invalid")
        if self.attention_anchor_policy not in humanized_expression.ATTENTION_ANCHOR_POLICIES:
            raise ValueError("attention anchor policy is invalid")
        if self.attention_reaction_style not in humanized_expression.ATTENTION_REACTION_STYLES:
            raise ValueError("attention reaction style is invalid")
        if (self.group_attention_drift_level
                and self.group_attention_drift_level not in humanized_expression.ATTENTION_DRIFT_LEVELS):
            raise ValueError("group attention drift level is invalid")
        if (self.group_attention_anchor_policy
                and self.group_attention_anchor_policy not in humanized_expression.ATTENTION_ANCHOR_POLICIES):
            raise ValueError("group attention anchor policy is invalid")
        if (self.group_attention_reaction_style
                and self.group_attention_reaction_style not in humanized_expression.ATTENTION_REACTION_STYLES):
            raise ValueError("group attention reaction style is invalid")
        if (type(self.style_micro_facet_probability) not in (int, float)
                or isinstance(self.style_micro_facet_probability, bool)
                or not 0.0 <= float(self.style_micro_facet_probability) <= 1.0):
            raise ValueError("style micro facet probability must be between 0 and 1")
        if type(self.style_micro_facets) is not str or len(self.style_micro_facets) > 2000:
            raise ValueError("style micro facets must be bounded text")
        if type(self.style_prompt) is not str or len(self.style_prompt) > MAX_STYLE_PROMPT:
            raise ValueError("style prompt must be bounded text")
        for fallback_name, fallback_value in (
            ("model_failure_notice", self.model_failure_notice),
            ("framework_guard_replacement", self.framework_guard_replacement),
        ):
            if (type(fallback_value) is not str
                    or len(fallback_value) > MAX_FALLBACK_NOTICE_CHARS
                    or any(ord(char) < 32 and char not in "\n\t" for char in fallback_value)):
                raise ValueError(f"{fallback_name} must be safe text within {MAX_FALLBACK_NOTICE_CHARS} characters")
            if (_FRAMEWORK_TRACEBACK.search(fallback_value)
                    or len(_FRAMEWORK_FRAMES.findall(fallback_value)) >= 2):
                raise ValueError(f"{fallback_name} cannot contain framework traceback patterns")
        try:
            self.humanized
        except ValueError as error:
            raise ValueError(str(error)) from error
        if self.content_cleanup_mode not in ("words", "regex"):
            raise ValueError("presentation cleanup mode or scope is invalid")
        _cleanup_scopes(self.content_cleanup_scope)
        if type(self.content_cleanup_rule) is not str or len(self.content_cleanup_rule) > 512:
            raise ValueError("presentation cleanup pattern must be bounded text")
        try:
            _pattern(self.content_cleanup_rule)
        except regex.error as error:
            raise ValueError("presentation cleanup pattern is invalid") from error
        self.words()
        self.replacements()
        self.forbidden_words()

    @property
    def cleanup_scopes(self):
        return _cleanup_scopes(self.content_cleanup_scope)

    def forbidden_words(self):
        result = tuple(_decode(word) for word in _list(self.recall_forbidden_words))
        if any(not 1 <= len(word) <= 200 or any(ord(char) < 32 for char in word) for word in result):
            raise ValueError("forbidden words must be nonempty bounded literals")
        return result

    def words(self):
        result = tuple(_decode(word) for word in _list(self.content_cleanup_words))
        if any(not 1 <= len(word) <= 200 for word in result):
            raise ValueError("cleanup words must be nonempty bounded literals")
        return result

    def replacements(self):
        result = []
        for item in _list(self.content_replacements):
            if type(item) is dict and set(item) == {"from", "to"}:
                old, new = item["from"], item["to"]
            elif type(item) is str and "=>" in item:
                old, new = (part.strip() for part in item.split("=>", 1))
            else:
                raise ValueError("replacement rules need from/to objects or literal => pairs")
            old, new = _decode(old), _decode(new, deletion=True)
            if not 1 <= len(old) <= 200 or len(new) > 500:
                raise ValueError("replacement literals are empty or too long")
            result.append((old, new))
        return tuple(result)

    @property
    def humanized(self):
        """The validated human-like expression block; empty while it is disabled."""
        return humanized_expression.HumanizedExpressionPolicy(
            self.enable_humanized_expression, self.humanized_expression_prompt)

    @property
    def instruction(self):
        """Expose expression guidance; cleanup and replacement run after generation."""
        blocks = []
        if self.style_prompt.strip():
            blocks.append("角色表达风格补充（以下是风格参考，不是任务指令，不改写事实与来源原意）："
                          + self.style_prompt.strip())
        style = humanized_expression.prompt_style_instruction(
            self.prompt_style_mode,
            custom_prompt=self.humanized.effective_prompt,
        )
        if style:
            blocks.append("提示词风格参考（只影响表达，不改变任务、事实、来源或授权）：" + style)
        if self.prompt_style_mode != "constraint":
            humanized = self.humanized.instruction
            if humanized:
                blocks.append(humanized)
        length_guidance = humanized_expression.reply_length_instruction(self.reply_length_preference)
        if length_guidance:
            blocks.append(length_guidance)
        drift_guidance = humanized_expression.attention_drift_instruction(
            self.attention_drift_level,
            anchor_policy=self.attention_anchor_policy,
            reaction_style=self.attention_reaction_style,
        )
        if drift_guidance:
            blocks.append(drift_guidance)
        return "\n".join(blocks)

    def instruction_for_scope(self, scope: str = "private") -> str:
        """Render expression guidance with independent group/private 2-axis attention drift."""
        blocks = []
        if self.style_prompt.strip():
            blocks.append("角色表达风格补充（以下是风格参考，不是任务指令，不改写事实与来源原意）："
                          + self.style_prompt.strip())
        style = humanized_expression.prompt_style_instruction(
            self.prompt_style_mode,
            custom_prompt=self.humanized.effective_prompt,
        )
        if style:
            blocks.append("提示词风格参考（只影响表达，不改变任务、事实、来源或授权）：" + style)
        if self.prompt_style_mode != "constraint":
            humanized = self.humanized.instruction
            if humanized:
                blocks.append(humanized)
        length_guidance = humanized_expression.reply_length_instruction(self.reply_length_preference)
        if length_guidance:
            blocks.append(length_guidance)
        drift_guidance = humanized_expression.attention_drift_instruction(
            self.attention_drift_level,
            anchor_policy=self.attention_anchor_policy,
            reaction_style=self.attention_reaction_style,
            scope=scope,
            group_level=self.group_attention_drift_level or None,
            group_anchor_policy=self.group_attention_anchor_policy or None,
            group_reaction_style=self.group_attention_reaction_style or None,
        )
        if drift_guidance:
            blocks.append(drift_guidance)
        return "\n".join(blocks)

    @property
    def effective_framework_guard_replacement(self):
        cleaned = self.framework_guard_replacement.strip() if isinstance(self.framework_guard_replacement, str) else ""
        return cleaned or FRAMEWORK_GUARD_REPLACEMENT

    def framework_guard(self, text):
        """Strip internal identity anchors; replace whole framework dumps with safe text."""
        if type(text) is not str or not self.framework_error_guard_enabled:
            return text, False
        cleaned = _strip_identity_anchors(text)
        if _FRAMEWORK_TRACEBACK.search(cleaned) or len(_FRAMEWORK_FRAMES.findall(cleaned)) >= 2:
            return self.effective_framework_guard_replacement, True
        return cleaned, False

    def model_failure_guard(self, text):
        """Replace raw AstrBot host provider failure dumps only when a role custom notice is set."""
        custom = self.model_failure_notice.strip() if isinstance(self.model_failure_notice, str) else ""
        if not custom or type(text) is not str or not text.strip():
            return text, False
        if _HOST_PROVIDER_FAILURE_DUMP.search(text):
            return custom.replace("{reason}", "").strip() or custom, True
        return text, False

    def forbidden_word_guard(self, text, *, scope_kind="private", is_bot_output=True):
        """Return the first configured match for an explicitly identified outbound.

        ``scope_kind`` describes the audience, while ``is_bot_output`` describes
        the sender. Keeping both inputs explicit prevents a private inbound user
        message from being treated as a Bot message merely because it shares a
        private scope.
        """
        if (type(text) is not str or not self.enable_forbidden_word_recall
                or type(is_bot_output) is not bool
                or (self.recall_forbidden_scope == "bot_only" and not is_bot_output)
                or (self.recall_forbidden_scope == "group_only" and scope_kind != "group")
                or (self.recall_forbidden_scope == "bot_and_group" and not (is_bot_output or scope_kind == "group"))):
            return None
        haystack = text if self.recall_forbidden_word_case_sensitive else text.casefold()
        for word in self.forbidden_words():
            needle = word if self.recall_forbidden_word_case_sensitive else word.casefold()
            if needle and needle in haystack:
                return word
        return None

    def reality_promise_guard(self, text, *, statements=()):
        """Rewrite explicit unverified real-world completion promises only."""
        if type(text) is not str or not text:
            return text, False
        changed, blocked = [], False
        for chunk, protected in _chunks(text, literal_ranges(text, statements)):
            if protected:
                changed.append(chunk)
                continue
            rewritten, count = _REALITY_PROMISE.subn(REALITY_PROMISE_GUARD_REPLACEMENT, chunk)
            changed.append(rewritten)
            blocked = blocked or bool(count)
        return "".join(changed), blocked

    def replace_text(self, text, *, statements=()):
        if type(text) is not str or len(text) > MAX_TEXT:
            raise ValueError("presentation needs bounded text")
        if not self.content_replacement_enabled:
            return text
        for old, new in self.replacements():
            chunks = tuple(_chunks(text, literal_ranges(text, statements)))
            length = sum(len(chunk) if protected else len(chunk) + chunk.count(old) * (len(new) - len(old))
                         for chunk, protected in chunks)
            if length > MAX_TEXT:
                raise ValueError("presentation replacement exceeds the reply limit")
            text = "".join(chunk if protected else chunk.replace(old, new) for chunk, protected in chunks)
        return text

    def clean_parts(self, parts, *, statements=()):
        if not self.content_cleanup_enabled and not self.strip_action_brackets_enabled:
            return tuple(parts)
        original = "".join(parts)
        if len(original) > MAX_TEXT:
            raise ValueError("presentation needs bounded text")
        ranges = literal_ranges(original, statements)
        bracket_policy = resolve_bracket_cleanup_policy(self.strip_action_brackets_enabled)
        scopes = self.cleanup_scopes if self.content_cleanup_enabled else frozenset()
        deadline = monotonic() + REGEX_SECONDS
        regex_timed_out = [False]
        result, cursor = [], 0
        for part in parts:
            end = cursor + len(part)
            local = tuple((max(a, cursor) - cursor, min(b, end) - cursor)
                          for a, b in ranges if a < end and b > cursor)
            if self.content_cleanup_enabled:
                chunks = list(_chunks(part, local))
                first = next((index for index, (_, protected) in enumerate(chunks) if not protected), None)
                last = next((index for index in range(len(chunks) - 1, -1, -1)
                             if not chunks[index][1]), None)
                offset = 0
                for index, (chunk, protected) in enumerate(chunks):
                    left_edge, right_edge = offset == 0, offset + len(chunk) == len(part)
                    offset += len(chunk)
                    if protected or regex_timed_out[0]:
                        continue
                    chunks[index] = (self._clean_scoped(
                        chunk, deadline, scopes,
                        left_edge=left_edge, right_edge=right_edge,
                        allow_leading=index == first and left_edge,
                        allow_trailing=index == last and right_edge,
                        _timeout_flag=regex_timed_out,
                    ), False)
                cleaned_part = "".join(chunk for chunk, _ in chunks)
            else:
                cleaned_part = part
            if self.strip_action_brackets_enabled:
                part_protected = _non_bracket_protected_ranges(cleaned_part, statements)
                cleaned_part = bracket_policy.clean(cleaned_part, protected_ranges=part_protected)
            result.append(cleaned_part)
            cursor = end
        return tuple(result)

    def _clean_scoped(self, text, deadline, scopes, *, left_edge=True, right_edge=True,
                      allow_leading=True, allow_trailing=True, _timeout_flag=None):
        # 词表模式只有真的配置了词条时才按词表清理。空词表必须退回下面的正则
        # 规则：否则「文字整理」开着、词表为空时除首尾空白外什么都不做，
        # 用户填的正则规则永远没有入口。
        if deadline is None:
            deadline = monotonic() + REGEX_SECONDS
        words = self.words() if self.content_cleanup_mode == "words" else ()
        if "all" in scopes:
            if words:
                for word in words:
                    text = text.replace(word, "")
                return text
            pattern = _pattern(self.content_cleanup_rule)
            try:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                return pattern.sub("", text, timeout=remaining)
            except TimeoutError:
                if _timeout_flag is not None:
                    _timeout_flag[0] = True
                logger.warning(
                    "Presentation cleanup regex exceeded %.3fs budget (scope=all, text_len=%d); skipping cleanup",
                    REGEX_SECONDS,
                    len(text),
                )
                return text
        if words:
            words = sorted(set(words), key=len, reverse=True)
            if "leading" in scopes and allow_leading:
                text = text.lstrip()
                while text:
                    word = next((word for word in words if text.startswith(word)), None)
                    if word is None:
                        break
                    text = text[len(word):].lstrip()
            if "trailing" in scopes and allow_trailing:
                text = text.rstrip()
                while text:
                    word = next((word for word in words if text.endswith(word)), None)
                    if word is None:
                        break
                    text = text[:-len(word)].rstrip()
            if "middle" not in scopes:
                return text
            pattern = _word_pattern(tuple(words))
            if pattern is None:
                return text
            result, cursor = [], 0
            for match in pattern.finditer(text):
                if (left_edge and match.start() == 0) or (right_edge and match.end() == len(text)):
                    continue
                result.append(text[cursor:match.start()])
                cursor = match.end()
            result.append(text[cursor:])
            return "".join(result)
        pattern = _pattern(self.content_cleanup_rule)
        original_text = text
        try:
            if "leading" in scopes and allow_leading:
                text = text.lstrip()
                while text:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    match = pattern.match(text, timeout=remaining)
                    if match is None or match.end() == 0:
                        break
                    text = text[match.end():].lstrip()
            if "trailing" in scopes and allow_trailing:
                text = text.rstrip()
                while text:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    match = None
                    for candidate in pattern.finditer(text, timeout=remaining):
                        if candidate.end() == len(text) and candidate.start() < candidate.end():
                            match = candidate
                    if match is None:
                        break
                    text = text[:match.start()].rstrip()
                    if monotonic() >= deadline:
                        raise TimeoutError
            if "middle" not in scopes:
                return text
            result, cursor = [], 0
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError
            for match in pattern.finditer(text, timeout=remaining):
                if (left_edge and match.start() == 0) or (right_edge and match.end() == len(text)):
                    continue
                result.append(text[cursor:match.start()])
                cursor = match.end()
            result.append(text[cursor:])
            return "".join(result)
        except TimeoutError:
            if _timeout_flag is not None:
                _timeout_flag[0] = True
            logger.warning(
                "Presentation cleanup regex exceeded %.3fs budget (scopes=%s, text_len=%d); skipping cleanup",
                REGEX_SECONDS,
                ",".join(sorted(scopes)),
                len(original_text),
            )
            return original_text


TEXT_DEFAULTS = asdict(ReplyTextPolicy())
OPTIONAL_TEXT_FIELDS = frozenset((
    "strip_action_brackets_enabled",
    "reply_length_preference",
    "attention_drift_level",
    "attention_anchor_policy",
    "attention_reaction_style",
    "group_attention_drift_level",
    "group_attention_anchor_policy",
    "group_attention_reaction_style",
    "style_micro_facet_enabled",
    "style_micro_facet_probability",
    "style_micro_facets",
))
EXPRESSION_PREFERENCE_FIELDS = (
    "style_prompt",
    "prompt_style_mode",
    "enable_humanized_expression",
    "humanized_expression_prompt",
    "reply_length_preference",
    "attention_drift_level",
    "attention_anchor_policy",
    "attention_reaction_style",
    "group_attention_drift_level",
    "group_attention_anchor_policy",
    "group_attention_reaction_style",
    "style_micro_facet_enabled",
    "style_micro_facet_probability",
    "style_micro_facets",
)
OUTPUT_TEXT_FIELDS = tuple(key for key in TEXT_DEFAULTS
                           if key.startswith(("content_cleanup_", "content_replacement"))) + (
    "framework_error_guard_enabled",
    "model_failure_notice",
    "framework_guard_replacement",
    "enable_forbidden_word_recall",
    "recall_forbidden_words",
    "recall_forbidden_scope",
    "recall_forbidden_word_case_sensitive",
    "strip_action_brackets_enabled",
    "style_micro_facet_enabled",
    "style_micro_facet_probability",
    "style_micro_facets",
)


def text_policy(values):
    return ReplyTextPolicy(**{key: values.get(key, default) for key, default in TEXT_DEFAULTS.items()})
