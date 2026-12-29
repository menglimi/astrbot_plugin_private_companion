"""Keep speech performance controls out of display and intact across chunks."""

from dataclasses import dataclass
import re


VOICE_TAG_NAME_PATTERN = r"(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|tts)"
VOICE_PROTOCOL_LT = r"(?:<|＜|&lt;|&#0*60;|&#x0*3c;)"
VOICE_PROTOCOL_GT = r"(?:>|＞|&gt;|&#0*62;|&#x0*3e;)"
VOICE_LANGUAGES = frozenset(("zh", "ja", "en"))
VOICE_MODES = frozenset(("normal", "asmr"))
VOICE_EARS = frozenset(("center", "left", "right", "pan_lr", "pan_rl"))
VOICE_CLOSENESS_LEVELS = frozenset(("normal", "close", "whisper"))
VOICE_PACES = frozenset(("normal", "slow"))
_VOICE_LANGUAGE_ALIASES = {
    "zh": "zh", "zh-cn": "zh", "zh-tw": "zh", "zh-hans": "zh", "zh-hant": "zh", "cn": "zh", "chinese": "zh",
    "ja": "ja", "ja-jp": "ja", "jp": "ja", "japanese": "ja",
    "en": "en", "en-us": "en", "en-gb": "en", "english": "en",
}
_VOICE_LANG_ATTR = re.compile(r"""(?:^|\s)lang\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z_-]+))""", re.I)
_VOICE_MODE_ATTR = re.compile(r"""(?:^|\s)mode\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z0-9_-]+))""", re.I)
_VOICE_EAR_ATTR = re.compile(r"""(?:^|\s)ear\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z0-9_-]+))""", re.I)
_VOICE_CLOSENESS_ATTR = re.compile(r"""(?:^|\s)closeness\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z0-9_-]+))""", re.I)
_VOICE_PACE_ATTR = re.compile(r"""(?:^|\s)pace\s*=\s*(?:"([^"]*)"|'([^']*)'|([A-Za-z0-9_-]+))""", re.I)
SINGING_PROVIDER_CUE = "[singsing]"
_SINGING_PROVIDER_CUE = re.compile(re.escape(SINGING_PROVIDER_CUE), re.I)
_SINGING_BODY_CUE = re.compile(r"(?<!\[)\[singsing\](?!\]|\s*\()", re.I)


@dataclass(frozen=True)
class VoiceDeliveryCue:
    """Immutable delivery metadata piggybacking on ``<pc_tts ...>`` attributes.

    All fields are strictly normalized to finite protocol tokens and are never
    emitted to user-visible chat text.
    """

    lang: str = ""
    mode: str = "normal"
    ear: str = "center"
    closeness: str = "normal"
    pace: str = "normal"

    def __post_init__(self):
        lang = self.lang.strip().lower() if isinstance(self.lang, str) else ""
        lang = _VOICE_LANGUAGE_ALIASES.get(lang, "")
        mode = self.mode.strip().lower() if isinstance(self.mode, str) else "normal"
        mode = mode if mode in VOICE_MODES else "normal"
        ear = self.ear.strip().lower() if isinstance(self.ear, str) else "center"
        ear = ear if ear in VOICE_EARS else "center"
        closeness = self.closeness.strip().lower() if isinstance(self.closeness, str) else "normal"
        closeness = closeness if closeness in VOICE_CLOSENESS_LEVELS else "normal"
        pace = self.pace.strip().lower() if isinstance(self.pace, str) else "normal"
        pace = pace if pace in VOICE_PACES else "normal"
        object.__setattr__(self, "lang", lang)
        object.__setattr__(self, "mode", mode)
        object.__setattr__(self, "ear", ear)
        object.__setattr__(self, "closeness", closeness)
        object.__setattr__(self, "pace", pace)

    @property
    def is_asmr(self) -> bool:
        return self.mode == "asmr"

    @property
    def is_default(self) -> bool:
        return (
            not self.lang
            and self.mode == "normal"
            and self.ear == "center"
            and self.closeness == "normal"
            and self.pace == "normal"
        )


DEFAULT_VOICE_DELIVERY_CUE = VoiceDeliveryCue()
_CLOSENESS_PRIORITY = {"normal": 0, "close": 1, "whisper": 2}


def _extract_attr_token(pattern, attrs):
    if not isinstance(attrs, str) or not attrs.strip():
        return ""
    match = pattern.search(attrs)
    if match is None:
        return ""
    return (match.group(1) or match.group(2) or match.group(3) or "").strip().lower()


def extract_voice_delivery_cue(attrs) -> VoiceDeliveryCue:
    """Parse optional delivery attributes from a ``<pc_tts ...>`` opening tag.

    Supports ``lang="zh|ja|en"``, ``mode="normal|asmr"``,
    ``ear="center|left|right|pan_lr|pan_rl"``,
    ``closeness="normal|close|whisper"``, and ``pace="normal|slow"``.
    Unknown or omitted values fall back to safe defaults so legacy tags such as
    ``<pc_tts>``, ``<pc_tts lang="ja">``, and ``<pc_tts style="sing">`` keep
    100% backward compatibility.
    """
    if not isinstance(attrs, str) or not attrs.strip():
        return DEFAULT_VOICE_DELIVERY_CUE
    lang = extract_voice_language(attrs)
    raw_mode = _extract_attr_token(_VOICE_MODE_ATTR, attrs)
    raw_ear = _extract_attr_token(_VOICE_EAR_ATTR, attrs)
    raw_closeness = _extract_attr_token(_VOICE_CLOSENESS_ATTR, attrs)
    raw_pace = _extract_attr_token(_VOICE_PACE_ATTR, attrs)
    mode = raw_mode if raw_mode in VOICE_MODES else "normal"
    ear = raw_ear if raw_ear in VOICE_EARS else "center"
    closeness = raw_closeness if raw_closeness in VOICE_CLOSENESS_LEVELS else "normal"
    pace = raw_pace if raw_pace in VOICE_PACES else "normal"
    if not lang and mode == "normal" and ear == "center" and closeness == "normal" and pace == "normal":
        return DEFAULT_VOICE_DELIVERY_CUE
    return VoiceDeliveryCue(lang=lang, mode=mode, ear=ear, closeness=closeness, pace=pace)


def merge_voice_delivery_cues(items) -> VoiceDeliveryCue:
    """Merge delivery cues across joined speech fragments deterministically."""
    langs = set()
    cues = []
    for item in items or ():
        if isinstance(item, VoiceDeliveryCue):
            cue = item
        else:
            cue = getattr(item, "cue", None)
            if not isinstance(cue, VoiceDeliveryCue):
                explicit_lang = getattr(item, "lang", "")
                cue = VoiceDeliveryCue(lang=explicit_lang) if explicit_lang else None
        if cue is None:
            continue
        cues.append(cue)
        if cue.lang:
            langs.add(cue.lang)
    merged_lang = next(iter(langs)) if len(langs) == 1 else ""
    asmr_cues = [cue for cue in cues if cue.is_asmr]
    if not asmr_cues:
        return VoiceDeliveryCue(lang=merged_lang) if merged_lang else DEFAULT_VOICE_DELIVERY_CUE
    ear = next((cue.ear for cue in asmr_cues if cue.ear != "center"), "center")
    closeness = max((cue.closeness for cue in asmr_cues), key=lambda value: _CLOSENESS_PRIORITY.get(value, 0))
    pace = "slow" if any(cue.pace == "slow" for cue in asmr_cues) else "normal"
    return VoiceDeliveryCue(
        lang=merged_lang,
        mode="asmr",
        ear=ear,
        closeness=closeness,
        pace=pace,
    )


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

# Breeze 逐轮表演说明：``<pc_instr>…</pc_instr>`` 写在所有 <pc_tts> 之外、整轮最前，
# 单独占一行，只给引擎看、绝不朗读也绝不显示；朗读/显示/分段之前一律剥掉。引擎
# instructions 字段上限 1000 字符，超出截断。真实模型也会把它写成块内第一项
# （``<pc_tts><pc_instr>…``）：紧跟开标签、中间只隔空白的写法同样当整轮说明。
MAX_PC_INSTRUCTION_CHARS = 1000
_PC_INSTR_OPEN = rf"{_LT}\s*pc[\s._-]*instr\s*{_CONTROL_BOUNDARY}{_GT}"
_PC_INSTR_CLOSE = rf"{_LT}\s*/\s*pc[\s._-]*instr\s*{_CONTROL_BOUNDARY}{_GT}"
_PC_INSTR_BODY = rf"{_PC_INSTR_OPEN}(?P<instr_body>[^<]*?){_PC_INSTR_CLOSE}"
_PC_INSTR_GROUP = rf"(?P<instr>{_PC_INSTR_BODY})"
_PC_INSTR_RE = re.compile(_PC_INSTR_BODY, re.I)
_PC_INSTR_TAG_RE = re.compile(rf"(?:{_PC_INSTR_OPEN}|{_PC_INSTR_CLOSE})", re.I)
# 未闭合的 <pc_instr>：从开标签吞到文本末尾（没有配套闭标签时整段都是引擎指令）。
_PC_INSTR_DANGLING_RE = re.compile(rf"{_PC_INSTR_OPEN}(?:(?!{_PC_INSTR_CLOSE}).)*\Z", re.I | re.S)
# 所有 <pc_tts>…</pc_tts> 跨度：只有落在任何跨度之外的 <pc_instr> 才算整轮
# 说明；落在块内的写法不当说明来源（只剥离，防泄漏）。唯一例外是紧跟块开标签、
# 中间只隔空白的第一项（真实模型常这么写，见 extract_pc_instructions）。
_VOICE_SPAN_RE = re.compile(
    rf"{_LT}\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{_GT}.*?"
    rf"{_LT}\s*/\s*{VOICE_TAG_NAME_PATTERN}\s*{_GT}",
    re.I | re.S,
)
_VOICE_OPEN_RE = re.compile(rf"{_LT}\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{_GT}", re.I)


def _voice_span_ranges(text):
    """所有 <pc_tts>…</pc_tts> 块在 text 里的半开区间。"""
    return tuple((match.start(), match.end()) for match in _VOICE_SPAN_RE.finditer(text))


def _voice_span_heads(text):
    """每个 <pc_tts> 开标签之后、跳过空白后的首个字符位置。"""
    heads = set()
    for match in _VOICE_OPEN_RE.finditer(text):
        tail = text[match.end():]
        heads.add(match.end() + len(tail) - len(tail.lstrip()))
    return heads


def _inside_voice_span(match, spans):
    return any(start <= match.start() and match.end() <= end for start, end in spans)


def contains_pc_instruction(text):
    """是否含 <pc_instr> 标签（ASCII / 全角 / HTML 实体三种写法用同一套正则）。"""
    return type(text) is str and _PC_INSTR_TAG_RE.search(text) is not None


def extract_pc_instructions(text):
    """按出现顺序返回文本里写的 Breeze 整轮表演说明。

    只认落在所有 ``<pc_tts>…</pc_tts>`` 跨度之外的标签：说明是给引擎的，
    写在朗读块内不算说明来源，只由 :func:`strip_pc_instructions` 剥除防泄漏。
    唯一例外是块内第一项：``<pc_tts><pc_instr>…``（中间只隔空白）按块外写法
    收集，多个块都这样开头时按出现顺序收。块内中段/尾部的写法仍只剥不取。
    空体跳过、空白折叠、整组累计上限 1000 字符（与 Provider 字段上限一致），
    超长说明截断，避免一条失控的说明塞满请求。
    """
    if not contains_pc_instruction(text):
        return ()
    spans = _voice_span_ranges(text)
    heads = _voice_span_heads(text)
    instructions, budget = [], MAX_PC_INSTRUCTION_CHARS
    for match in _PC_INSTR_RE.finditer(text):
        if _inside_voice_span(match, spans) and match.start() not in heads:
            continue
        body = " ".join(match.group("instr_body").split())
        if not body:
            continue
        if len(body) > budget:
            body = body[:budget]
        instructions.append(body)
        budget -= len(body)
        if budget <= 0:
            break
    return tuple(instructions)


def strip_pc_instructions(text):
    """Remove paired ``<pc_instr>…</pc_instr>`` and an unfinished trailing one.

    未闭合的开标签整段吞掉（它是引擎说明，绝不能被当正文念出来）；空体 <pc_instr>
    </pc_instr> 同样剥掉，但不产生说明。
    """
    if not contains_pc_instruction(text):
        return text
    return _PC_INSTR_DANGLING_RE.sub("", _PC_INSTR_RE.sub("", text))


def strip_turn_instructions(text):
    """剥掉 <pc_instr> 标签，并让说明独占的那一行一起消失。

    模板要求说明写在 <pc_tts> 之前的单独一行：那一行随说明一起消失，分段/切块
    看到的文本与「没写说明」逐字节一致。行内写法与块内写法只掉标签，语义与
    :func:`strip_pc_instructions` 相同；未闭合的说明沿用吞到文本末尾的语义。
    """
    if not contains_pc_instruction(text):
        return text
    if _PC_INSTR_DANGLING_RE.search(text):
        return strip_pc_instructions(text)
    lines = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        cleaned = strip_pc_instructions(body)
        if cleaned == body:
            lines.append(line)
        elif cleaned.strip():
            lines.append(cleaned + ending)
        # 整行只有说明：这一行随说明一起丢掉，不留空行。
    return "".join(lines)

_CONTROLS = re.compile(
    rf"{_PC_INSTR_GROUP}"
    rf"|{_LT}\s*(?P<close>/?)\s*(?P<tag>{'|'.join(_TAG_NAMES)}){_CONTROL_BOUNDARY}{_CONTROL_TAIL}{_GT}"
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
# names a delivery, so ``第[一]章``, ``选项[A]``, ``价格[￥100]`` and --- for every
# engine but Breeze --- ``[笑]`` stay exactly as written.  The Breeze-only Chinese
# tags live in ``_BREEZE_CUE_WORDS`` and are never applied by this default set:
# FishAudio / IndexTTS2 / the visible body keep their old behaviour.
_BODY_CUES = ("pause", "breath", "sigh", "silence", "inhale", "exhale",
              "停顿", "停顿一下", "稍作停顿", "换气", "吸气", "呼气", "叹息", "沉默",
              "轻声", "轻笑", "低语", "嘟囔", "小声", "温柔地", "轻柔地", "小声地",
              # Drama 3 的 [singing] 不在官方标签表里，但既然允许模型尝试，就不能让
              # 它作为普通正文泄漏到聊天里；和停顿、轻笑一样按表演指令剥除。
              "singing", "哼唱", "唱歌")
# Breeze 官方 34 个简体中文方括号标签的全集，与系统提示词 ``BREEZE_DIRECTION`` 授权的
# 词表严格一致（测试按此防漂移）。它们只在 Breeze 的朗读侧剥除：同样的 ``[笑]`` 对
# FishAudio/IndexTTS2 与可见正文是正文，旧注释明确要求原样保留。
_BREEZE_CUE_WORDS = (
    # 笑
    "笑", "轻笑", "咯咯笑",
    # 哭与痛
    "哭声", "抽泣", "呜咽", "呻吟", "哀号",
    # 呼吸
    "叹气", "惊呼", "吸气", "呼气", "喘息",
    # 发声方式
    "耳语", "喊叫", "惨叫", "唱歌", "哼歌", "结巴", "停顿",
    # 喉音与鼻音
    "清嗓", "咳嗽", "吸鼻子",
    # 口部声
    "咂嘴", "啧嘴",
    # 身体反射
    "打哈欠", "打喷嚏", "打嗝", "打饱嗝", "吞咽", "干呕",
    # 反应声
    "闷哼", "冷笑", "哼鼻子",
)
# Breeze 朗读侧使用的完整方括号表演词集合（旧共享集合 + Breeze 中文标签全集）。
BREEZE_BODY_CUES = _BODY_CUES + _BREEZE_CUE_WORDS


def _cue_alternation(cues) -> str:
    # Longest first, so ``[小声地]`` cannot be cut short to a shorter cue that merely
    # prefixes it. Alternation is first-match, so the order is load-bearing even
    # though the closing bracket already forces a retry today.
    return "|".join(sorted(set(cues), key=len, reverse=True))


def _cue_pattern(cues):
    """编译「暂停类尖括号 + 指定方括号表演词」的剥除正则（带缓存）。"""
    key = tuple(cues)
    compiled = _BODY_CONTROL_CACHE.get(key)
    if compiled is None:
        compiled = re.compile(
            rf"{_BODY_CONTROL_PREFIX}|(?<!\[)\[(?:{_cue_alternation(key)})\](?!\]|\s*\()",
            re.I,
        )
        _BODY_CONTROL_CACHE[key] = compiled
    return compiled


_BODY_CONTROL_PREFIX = (
    rf"{_LT}\s*/?\s*(?:{'|'.join(_PAUSE_NAMES)}){_CONTROL_BOUNDARY}{_CONTROL_TAIL}{_GT}"
)
_BODY_CONTROL_CACHE = {}
_BODY_CONTROL = _cue_pattern(_BODY_CUES)
# Bare Fish Audio / Japanese TTS stage directions leaked outside <pc_tts> tags
# (e.g. ``[気だるげに]``, ``[气だるげに]``, ``[軽く鼻で笑って]``, ``[照れを隠して小声で]``).
# Structural check (requires at least one Hiragana/Katakana character inside a
# short single-bracket span, excluding ``[[...]]`` and Markdown ``[text](url)``)
# avoids any brittle wordlist while leaving ordinary Chinese/numeric brackets
# such as ``第[一]章``, ``选项[A]``, ``[笑]``, ``[图片]`` completely untouched.
_BARE_KANA_STAGE_DIRECTION_RE = re.compile(
    r"(?<!\[)[\[［](?=[^\[\]［］\r\n]{0,27}[\u3040-\u30ff\u31f0-\u31ff])"
    r"[^\[\]［］\r\n]{2,28}[\]］](?!\]|\s*\()[ \t]?"
)


def strip_bare_stage_directions(text):
    """Strip bare Japanese-kana TTS stage directions leaked into visible prose."""
    if type(text) is not str or not text:
        return text
    if ("[" not in text and "［" not in text) or not re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", text):
        return text
    return _BARE_KANA_STAGE_DIRECTION_RE.sub("", text)



def visible_speech(text):
    """Unwrap known delivery tags and directions in an authored speech span."""
    return strip_pc_instructions(_CONTROLS.sub("", text))


def strip_delivery_tags(text):
    """Remove recognized angle controls while keeping bracketed text for the provider."""
    return _CONTROLS.sub(lambda match: match[0] if match.group("cue") else "", text)


def strip_coverage_cues(text):
    """Strip delivery controls including TTS parenthetical cues for coverage checks."""
    return _COVERAGE_PAREN_CUES.sub("", visible_speech(text))


def strip_performance_controls(text, *, singsing=False, cues=None):
    """Drop delivery-only marks from body text that no speech span claims.

    Narrower than ``visible_speech``: only the pause family in angle brackets and
    the fixed cue list in square brackets disappear. Paired performance marks
    such as ``<soft>``/``<whisper>``, plain prose brackets such as ``<3`` or
    ``[1](url)``, and citations such as ``数组[0]`` are left exactly as written.

    ``cues`` 默认 ``None`` = 旧共享集合（FishAudio/IndexTTS2/可见正文沿用）；
    传 ``BREEZE_BODY_CUES`` 时把 Breeze 中文表演词也剥掉，只用于 Breeze 朗读侧。
    """
    # <pc_instr> 是引擎说明，任何对外路径都先整体剥掉。
    text = strip_pc_instructions(text)
    pattern = _BODY_CONTROL if cues is None else _cue_pattern(cues)
    text = pattern.sub("", text)
    if singsing:
        text = _SINGING_BODY_CUE.sub("", text)
    return text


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
        # <pc_instr> is engine-only performance direction: it is zero-width for
        # visible offsets and must never be emitted inside a spoken slice. Without
        # this branch the match falls through to the cue branch and appends None.
        if match.group("instr") is not None:
            cursor = match.end()
            continue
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
