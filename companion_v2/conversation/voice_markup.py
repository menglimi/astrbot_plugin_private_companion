"""Keep speech performance controls out of display and intact across chunks."""

import re


VOICE_TAG_NAME_PATTERN = r"(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|tts)"
VOICE_PROTOCOL_LT = r"(?:<|＜|&lt;|&#0*60;|&#x0*3c;)"
VOICE_PROTOCOL_GT = r"(?:>|＞|&gt;|&#0*62;|&#x0*3e;)"
VOICE_LANGUAGES = frozenset(("zh", "ja", "en"))
_VOICE_LANGUAGE_ALIASES = {
    "zh": "zh", "zh-cn": "zh", "zh-tw": "zh", "zh-hans": "zh", "zh-hant": "zh", "cn": "zh", "chinese": "zh",
    "ja": "ja", "ja-jp": "ja", "jp": "ja", "japanese": "ja",
    "en": "en", "en-us": "en", "en-gb": "en", "english": "en",
}
_VOICE_LANG_ATTR = re.compile(r"""(?:^|\s)lang\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z_-]+))""", re.I)
SINGING_PROVIDER_CUE = "[singsing]"
_SINGING_PROVIDER_CUE = re.compile(re.escape(SINGING_PROVIDER_CUE), re.I)
_SINGING_BODY_CUE = re.compile(r"(?<!\[)\[singsing\](?!\]|\s*\()", re.I)


def strip_singing_provider_cue(text):
    return _SINGING_PROVIDER_CUE.sub("", text)


def canonical_voice_tag(name):
    """Normalize common separator and doubled-letter slips in voice tags."""
    normalized = re.sub(r"[\s._-]+", "", str(name).casefold())
    return "pc_tts" if normalized in {"pctts", "pcctts", "pcvoice", "pccvoice"} else normalized


def extract_voice_language(attrs):
    """Parse an optional lang='ja|en|zh' attribute from a voice tag, or '' if absent/invalid."""
    if not isinstance(attrs, str) or not attrs.strip():
        return ""
    match = _VOICE_LANG_ATTR.search(attrs)
    if match is None:
        return ""
    raw = (match.group(1) or match.group(2) or match.group(3) or "").strip().lower()
    return _VOICE_LANGUAGE_ALIASES.get(raw, "")


_TAG_NAMES = ("whisper", "emphasis", "soft", "fast", "slow", "stress", "forceful",
              "french", "spanish", "german", "japanese", "chinese", "korean", "italian")
# Pause-family controls carry no spoken span: <pause> and [pause] both mark the
# delivery instead of the words, so they are dropped rather than balanced.
_PAUSE_NAMES = ("pause", "breath", "inhale", "exhale", "sigh", "silence")
_LT = VOICE_PROTOCOL_LT
_GT = VOICE_PROTOCOL_GT
_SELF_CLOSING = re.compile(rf"/\s*{_GT}\Z", re.I)
# A control is "a known name, then up to the last closing angle on its line". The
# attribute tail is deliberately not parsed as XML, so a value holding either
# quote -- or an angle -- cannot defeat it. Three constraints keep that from
# eating prose: the name must end on a real boundary, so <pausex> stays text; the
# tail may span neither a newline nor another opening angle; and it stops before
# a further known control, so an unterminated control cannot swallow the next one.
_CONTROL_BOUNDARY = r"(?=[\s/>\uff1e&]|\Z)"
_KNOWN = "|".join(sorted(_TAG_NAMES + _PAUSE_NAMES, key=len, reverse=True))
_CONTROL_TAIL = rf"(?:(?!{_LT}\s*/?\s*(?:{_KNOWN}){_CONTROL_BOUNDARY})[^<\r\n])*"
_CONTROLS = re.compile(
    rf"{_LT}\s*(?P<close>/?)\s*(?P<tag>{'|'.join(_TAG_NAMES)}){_CONTROL_BOUNDARY}{_CONTROL_TAIL}{_GT}"
    rf"|{_LT}\s*(?P<pause>/?)\s*(?P<pause_name>{'|'.join(_PAUSE_NAMES)}){_CONTROL_BOUNDARY}{_CONTROL_TAIL}{_GT}"
    r"|(?P<cue>(?<!\[)\[[^\[\]\r\n]+\](?!\]|\s*\()|［[^［］\r\n]+］)", re.I)
# FishAudio / TTS parenthetical performance cues stripped only when comparing
# whether spoken speech covers visible text (never removed from ordinary prose).
_COVERAGE_PAREN_CUES = re.compile(
    r"\(\s*(?:"
    r"laugh(?:s|ing)?|chuckle(?:s|ing)?|giggle(?:s|ing)?|snicker(?:s|ing)?|"
    r"sigh(?:s|ing)?|whisper(?:s|ing)?|soft(?:ly)?|gentle|gently|quiet(?:ly)?|"
    r"pause(?:s|d)?|breath(?:e|ing)?|inhale(?:s|ing)?|exhale(?:s|ing)?|gasp(?:s|ing)?|"
    r"yawn(?:s|ing)?|pant(?:s|ing)?|cry(?:ing)?|sob(?:s|bing)?|sing(?:s|ing)?|hum(?:s|ming)?|"
    r"happy|sad|angry|excited|calm|nervous|shy|serious|sarcastic|surprised|"
    r"slow(?:ly)?|fast|loud(?:ly)?|low\s+voice|soft\s+voice|break|long-break"
    r")(?:\s+[^()\r\n]{1,32})?\s*\)",
    re.I,
)
# Body text outside a speech span may only lose controls that carry no wording:
# the pause family and a fixed set of brackets that mark delivery. A paired
# performance mark such as <soft>…</soft> stays verbatim there, because prose may
# legitimately mention it and only a speech span decides whether it is a mark.
# The list is deliberately finite: a bracketed word is ordinary prose unless it
# names a delivery, so ``[笑]``, ``第[一]章``, ``选项[A]`` and ``价格[￥100]``
# stay exactly as written.
_BODY_CUES = ("pause", "breath", "sigh", "silence", "inhale", "exhale",
              "停顿", "停顿一下", "稍作停顿", "换气", "吸气", "呼气", "叹息", "沉默",
              "轻声", "轻笑", "低语", "嘟囔", "小声", "温柔地", "轻柔地", "小声地",
              # Drama 3 的 [singing] 不在官方标签表里，但既然允许模型尝试，就不能让
              # 它作为普通正文泄漏到聊天里；和停顿、轻笑一样按表演指令剥除。
              "singing", "哼唱", "唱歌")
# Longest first, so ``[小声地]`` cannot be cut short to a shorter cue that merely
# prefixes it. Alternation is first-match, so the order is load-bearing even
# though the closing bracket already forces a retry today.
_BODY_CUE_ALTERNATION = "|".join(sorted(_BODY_CUES, key=len, reverse=True))
_BODY_CONTROL = re.compile(
    rf"{_LT}\s*/?\s*(?:{'|'.join(_PAUSE_NAMES)}){_CONTROL_BOUNDARY}{_CONTROL_TAIL}{_GT}"
    rf"|(?<!\[)\[(?:{_BODY_CUE_ALTERNATION})\](?!\]|\s*\()", re.I)


def visible_speech(text):
    """Unwrap known delivery tags and directions in an authored speech span."""
    return _CONTROLS.sub("", text)


def strip_coverage_cues(text):
    """Strip delivery controls including TTS parenthetical cues for coverage checks."""
    return _COVERAGE_PAREN_CUES.sub("", visible_speech(text))


def strip_performance_controls(text, *, singsing=False):
    """Drop delivery-only marks from body text that no speech span claims.

    Narrower than ``visible_speech``: only the pause family in angle brackets and
    the fixed cue list in square brackets disappear. Paired performance marks
    such as ``<soft>``/``<whisper>``, plain prose brackets such as ``<3`` or
    ``[1](url)``, and citations such as ``数组[0]`` are left exactly as written.
    """
    if singsing:
        text = _SINGING_BODY_CUE.sub("", text)
    return _BODY_CONTROL.sub("", text)


def slice_speech(text, start, end):
    """Slice by visible character offsets, balancing active delivery tags."""
    if end <= start:
        return ""
    output, active, pending = [], [], []
    visible_length = len(visible_speech(text))
    position = cursor = 0
    begun = False

    def begin():
        nonlocal begun
        if not begun:
            output.extend(pending)
            output.extend(f"<{name}>" for name in active)
            begun = True

    def plain(run):
        nonlocal position
        left, right = max(start - position, 0), min(end - position, len(run))
        if left and run[:left].strip():
            pending.clear()
        if right > left:
            begin()
            output.append(run[left:right])
        position += len(run)

    for match in _CONTROLS.finditer(text):
        plain(text[cursor:match.start()])
        # An interior cut leaves the next cue for the next slice. Keep a
        # final cue, such as a laugh after the last word, with the last slice.
        if position > end or position == end < visible_length:
            break
        tag = match.group("tag")
        closing = bool(match.group("close") or match.group("pause"))
        if tag and not closing and _SELF_CLOSING.search(match[0]):
            cursor = match.end()
            continue
        if start <= position and not closing:
            begin()
        if pause := match.group("pause_name"):
            # Pauses and breaths are zero-width controls, even across chunks.
            pause = pause.lower()
            emitted = "" if match.group("pause") else f"<{pause}></{pause}>"
            if begun:
                output.append(emitted)
            else:
                pending.append(emitted)
        elif tag:
            tag = tag.lower()
            if closing:
                if tag in active:
                    # Well-formed input is nested; finish inner tags if a
                    # generated closing tag omitted them.
                    while active:
                        popped = active.pop()
                        if begun:
                            output.append(f"</{popped}>")
                        if popped == tag:
                            break
            else:
                active.append(tag)
                if begun:
                    output.append(f"<{tag}>")
        elif begun:
            output.append(match.group("cue"))
        else:
            pending.append(match.group("cue"))
        cursor = match.end()
    else:
        plain(text[cursor:])
    if begun:
        output.extend(f"</{tag}>" for tag in reversed(active))
    return "".join(output)


def prepare_s3_pro_speech(text):
    """Normalize common control spelling and balance scoped tags for Fish Audio."""
    def normalize(match):
        if cue := match.group("cue"):
            if cue.startswith("［"):
                return "[" + cue[1:-1] + "]"
        if pause := match.group("pause_name"):
            return "" if match.group("pause") else f"[{pause.lower()}]"
        return match[0]

    speech = _CONTROLS.sub(normalize, text)
    visible = visible_speech(speech)
    return slice_speech(speech, 0, len(visible)).strip() if visible.strip() else ""
