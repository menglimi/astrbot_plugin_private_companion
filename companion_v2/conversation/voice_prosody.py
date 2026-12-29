# -*- coding: utf-8 -*-
"""语音口语节奏与声学微调的纯策略层。

不依赖 AstrBot、网络或子进程。所有函数对非法输入保守回退到中性值。
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping, Sequence

PITCH_MIN, PITCH_MAX = 0.96, 1.04
TEMPO_MIN, TEMPO_MAX = 0.95, 1.05
EQ_CHOICES = frozenset(("off", "warm"))
LANGUAGES = ("zh", "ja", "en")


_COMMON_HINT = (
    "仅在生成普通朗读台词时使用自然口语节奏。保持原意、称呼、事实、否定、数字和专名，"
    "保留已有迟疑、打断和情绪转折。不为表演新增动作旁白、注音或口头禅。"
    "表演控制仅按本轮引擎规则使用，不写进译文。混语和特殊表演沿用原要求。"
)
_LANGUAGE_HINTS = {
    "zh": (
        "中文：按语意换气，短停用逗号，明显停顿自然断句。犹豫才用省略号，"
        "慌乱时可保留原本的重复。语气词随人物和语境，不强加拖音、结巴或固定句尾。"
        "平静陈述直接说清楚。"
    ),
    "ja": (
        "日语：仅限于日语台词，保留原有敬语、称呼和语尾。按语意使用読点与句点；"
        "促音、长音和重复只在语境支持时使用，不强制添加，不加读音注释。"
    ),
    "en": (
        "英语：保留语域和自然停顿，不额外添加填充词、音标或夸张拼写。"
    ),
}


@dataclass(frozen=True)
class Shape:
    pitch: float = 1.0
    tempo: float = 1.0
    eq: str = "off"

    @property
    def is_neutral(self) -> bool:
        return self.pitch == 1.0 and self.tempo == 1.0 and self.eq == "off"


NEUTRAL_SHAPE = Shape()


@dataclass(frozen=True)
class ProsodySettings:
    enabled: bool = False
    rhythm: bool = True
    tidy: bool = True
    shape_enabled: bool = False
    emotion_shape: bool = True
    shapes: tuple[tuple[str, Shape], ...] = ()

    def shape_for(self, language: str) -> Shape:
        for code, shape in self.shapes:
            if code == language:
                return shape
        return NEUTRAL_SHAPE


def _as_bool(value: Any, default: bool) -> bool:
    if type(value) is bool:
        return value
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in ("true", "1", "on", "yes"):
            return True
        if folded in ("false", "0", "off", "no", ""):
            return False
    return default


def _finite_number(value: Any) -> float | None:
    if type(value) is bool or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _coerce_pitch(value: Any) -> float:
    number = _finite_number(value)
    if number is None or not PITCH_MIN <= number <= PITCH_MAX:
        return 1.0
    return round(number, 4)


def _coerce_tempo(value: Any) -> float:
    number = _finite_number(value)
    if number is None or not TEMPO_MIN <= number <= TEMPO_MAX:
        return 1.0
    return round(number, 4)


def _coerce_eq(value: Any) -> str:
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in EQ_CHOICES:
            return folded
    return "off"


def coerce_shape(pitch: Any = 1.0, tempo: Any = 1.0, eq: Any = "off") -> Shape:
    return Shape(_coerce_pitch(pitch), _coerce_tempo(tempo), _coerce_eq(eq))


def parse_prosody(values: Mapping[str, Any] | None) -> ProsodySettings:
    """从扁平配置读取 voice_prosody_*；非法字段单独回中性，不影响其他字段。"""
    if not isinstance(values, Mapping):
        return ProsodySettings()
    return ProsodySettings(
        enabled=_as_bool(values.get("voice_prosody_enabled", False), False),
        rhythm=_as_bool(values.get("voice_prosody_rhythm", True), True),
        tidy=_as_bool(values.get("voice_prosody_tidy", True), True),
        shape_enabled=_as_bool(values.get("voice_prosody_shape_enabled", False), False),
        emotion_shape=_as_bool(values.get("voice_prosody_emotion_shape", True), True),
        shapes=tuple(
            (code, coerce_shape(
                values.get(f"voice_prosody_{code}_pitch", 1.0),
                values.get(f"voice_prosody_{code}_tempo", 1.0),
                values.get(f"voice_prosody_{code}_eq", "off"),
            ))
            for code in LANGUAGES
        ),
    )


def rhythm_hint(settings: ProsodySettings | None, language: str) -> str:
    """生成给本次语音创作任务的短提示；未启用或语言未识别时返回空串。"""
    if settings is None or not settings.enabled or not settings.rhythm:
        return ""
    language = str(language or "").strip().casefold()
    if language not in _LANGUAGE_HINTS:
        return ""
    return "语音口语节奏（仅本轮朗读）：" + _COMMON_HINT + _LANGUAGE_HINTS[language]


def policy_rhythm_hint(policy) -> str:
    if not policy.prosody_enabled or not policy.prosody_rhythm:
        return ""
    if policy.asmr_enabled and policy.asmr_mode == "always":
        return ""
    return rhythm_hint(ProsodySettings(enabled=True), policy.language)


# Protect markup before normalizing punctuation so offsets never drift.
LITERAL = re.compile(r'```.*?```|`[^`\n]*`|(?:https?://|www\.)\S+|~~[^~\n]+~~|\[[^\]\n]*\]\([^\n)]*\)', re.S)
_NODE = re.compile(LITERAL.pattern + r'|<[^>\n]*>|\[[^\]\n]*\]|［[^］\n]*］|\([^()\n]*\)|(?P<ellipsis>…{3,})|(?P<drag>~{2,})', re.S)


def tidy_speech_node(value: str) -> str:
    if not isinstance(value, str) or not value:
        return value

    def replace(match):
        if match.lastgroup == 'ellipsis':
            return '……'
        if match.lastgroup == 'drag' and match.start() and value[match.start()-1].isalpha():
            return '~'
        return match[0]
    return _NODE.sub(replace, value)


# Absolute deltas, not multipliers. Always enforce the configured bounds last.
_DELTAS = {
    'excited': (.015, .020), 'calm': (0., -.015), 'gentle': (-.004, -.012),
    'shy': (.008, -.008), 'hurt': (.005, -.015), 'sad': (-.012, -.020),
    'nervous': (.010, .012), 'playful': (.012, -.006),
}
_LABELS = {
    'excited': '兴奋|激动|雀跃|轻快雀跃|兴高采烈|开心|欢快',
    'calm': '平静|冷静|沉稳|平和', 'gentle': '温柔|轻柔|温柔安慰|轻声安慰',
    'shy': '害羞|羞涩|害羞和别扭|不好意思', 'hurt': '委屈|委屈巴巴',
    'sad': '悲伤|难过|伤心|低落', 'nervous': '紧张|慌张|焦急',
    'playful': '撒娇|撒娇卖萌|俏皮|撒娇似的',
}
_ALIASES = {word: key for key, words in _LABELS.items() for word in words.split('|')}
_TONE_PREFIX = r'(?:语气|声音|带着|带点|有点|略显|略带|轻声|十分|非常|很)*'
_TONE_SUFFIX = r'(?:地|的语气|的声音|一点)?'
_ALIAS_PATTERN = '|'.join(re.escape(word) for word in sorted(_ALIASES, key=len, reverse=True))
_TONE = re.compile(rf'{_TONE_PREFIX}(?P<alias>{_ALIAS_PATTERN}){_TONE_SUFFIX}\Z')
_CUE = re.compile(r'(?<!\[)(?:\[([^\[\]\n]{1,64})\]|［([^［］\n]{1,64})］|\(([a-zA-Z -]{1,24})\))(?!\]|\s*\()')


def direction_emotion(raw: str) -> str:
    if not isinstance(raw, str):
        return ''
    raw = raw.strip().casefold()
    if raw in _DELTAS:
        return raw
    labels = set()
    for part in re.split('[，,、]', raw):
        part = part.strip()
        if part in ('轻声', '小声', '低声', '像贴近对方说话'):
            continue
        key = _ALIASES.get(part)
        if not key:
            match = _TONE.fullmatch(part)
            if not match:
                return ''
            key = _ALIASES.get(match[1])
        if not key:
            return ''
        labels.add(key)
    return next(iter(labels)) if len(labels) == 1 else ''


def extract_emotion_cues(text: str) -> tuple[str, ...]:
    if not isinstance(text, str):
        return ()
    text = text.strip()
    first = _CUE.match(text)
    if not first or _CUE.search(text, first.end()) or not text[first.end():].strip():
        return ()
    key = direction_emotion(next(x for x in first.groups() if x))
    return (key,) if key else ()


def local_rate_for(text: str) -> bool:
    return bool(text and re.search(r'<\s*/?\s*(?:fast|slow)\b', text, re.I))


def choose_shape(settings: ProsodySettings | None, language: str, *,
                 scene: str = 'normal', cues: Sequence[str] = (), local_rate: bool = False) -> Shape:
    if not settings or not settings.enabled or not settings.shape_enabled or scene != 'normal' or language not in LANGUAGES:
        return NEUTRAL_SHAPE
    base = settings.shape_for(language)
    key = cues[0] if language == 'zh' and settings.emotion_shape and len(cues) == 1 else ''
    dp, dt = _DELTAS.get(key, (0., 0.))
    pitch = min(PITCH_MAX, max(PITCH_MIN, base.pitch + dp))
    tempo = 1.0 if local_rate else min(TEMPO_MAX, max(TEMPO_MIN, base.tempo + dt))
    return coerce_shape(pitch, tempo, base.eq)


def shape_from_policy(policy: Any) -> ProsodySettings:
    if policy is None:
        return ProsodySettings()
    names = ('enabled', 'rhythm', 'tidy', 'shape_enabled', 'emotion_shape') + tuple(
        f'{lang}_{field}' for lang in LANGUAGES for field in ('pitch', 'tempo', 'eq'))
    return parse_prosody({'voice_prosody_' + k: getattr(policy, 'prosody_' + k)
                          for k in names if hasattr(policy, 'prosody_' + k)})
