"""Proposed language-style observations with explicit evidence references."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import math
import re
import unicodedata
from typing import Mapping

from .rule_details import FORM_SCHEMA, LIMITS as FORM_LIMITS, normalize as normalize_form

logger = logging.getLogger(__name__)

_PLACEHOLDER_TOKEN_RE = re.compile(
    r"\[[^\[\]\n]{1,32}\]"
    r"|\{[^{}\n]{1,32}\}"
    r"|<[^<>\n]{1,32}>"
    r"|【[^【】\n]{1,24}】"
    r"|_+|\.{2,}|…+|—+"
)
_DUPLICATE_SLOT = "\u25a1"
_SLOT_RUN_RE = re.compile(r"\u25a1+")
_NON_WORD_CHARS_RE = re.compile(r"[^\w\u25a1]+", re.UNICODE)
_NON_LITERAL_CHARS_RE = re.compile(r"[^\w]+", re.UNICODE)
_UNDERSCORE_RE = re.compile(r"_+")
PATTERN_SIMILARITY_CROSS_BATCH = 0.82
PATTERN_SIMILARITY_SHARED_EVIDENCE = 0.55
EVIDENCE_OVERLAP_THRESHOLD = 0.50


DIMENSIONS = frozenset({
    "sentence_rhythm",
    "emoji",
    "punctuation",
    "directness",
    "diction",
    "formatting",
    "other",
})
CHANNELS = ("private", "group", "proactive", "qzone", "tts")
RELATIONSHIP_STAGES = ("stranger", "familiar", "close", "any")
EMOTION_GATES = ("normal", "positive", "low", "guarded", "any")
INTENTS = frozenset({
    "acknowledgement", "question", "request", "help", "comfort", "play", "tease",
    "intimacy", "boundary", "emotion", "casual", "proactive", "any",
})
_INTENT_SPLIT_RE = re.compile(r"[,，/|、;；]+")
_INTENT_SPACE_RE = re.compile(r"[\s\-]+")
_DIMENSION_ALIASES: Mapping[str, str] = {
    "sentence_rhythm": "sentence_rhythm", "rhythm": "sentence_rhythm", "cadence": "sentence_rhythm",
    "pacing": "sentence_rhythm", "sentence_length": "sentence_rhythm", "syntax": "sentence_rhythm",
    "grammar": "sentence_rhythm", "句长": "sentence_rhythm", "节奏": "sentence_rhythm", "句式": "sentence_rhythm",
    "emoji": "emoji", "emoticon": "emoji", "kaomoji": "emoji", "sticker": "emoji", "表情": "emoji", "颜文字": "emoji",
    "punctuation": "punctuation", "punct": "punctuation", "symbol": "punctuation", "标点": "punctuation",
    "directness": "directness", "tone": "directness", "bluntness": "directness", "politeness": "directness",
    "indirectness": "directness", "直接程度": "directness", "语气": "directness",
    "diction": "diction", "wording": "diction", "vocabulary": "diction", "phrasing": "diction",
    "slang": "diction", "particle": "diction", "modal_particle": "diction",
    "措辞": "diction", "用词": "diction", "口癖": "diction", "语气词": "diction",
    "formatting": "formatting", "format": "formatting", "layout": "formatting",
    "line_break": "formatting", "typography": "formatting", "排版": "formatting", "分段": "formatting",
    "other": "other", "general": "other", "misc": "other", "mixed": "other", "style": "other", "其他": "other",
}
_RELATIONSHIP_STAGE_ALIASES: Mapping[str, str] = {
    "stranger": "stranger", "new": "stranger", "unfamiliar": "stranger", "initial": "stranger",
    "陌生": "stranger", "初识": "stranger",
    "familiar": "familiar", "acquaintance": "familiar", "friend": "familiar", "friends": "familiar",
    "friendly": "familiar", "casual": "familiar", "熟悉": "familiar", "熟人": "familiar", "朋友": "familiar",
    "close": "close", "intimate": "close", "trusted": "close", "best_friend": "close", "partner": "close",
    "亲密": "close", "亲近": "close", "挚友": "close",
    "any": "any", "all": "any", "general": "any", "不限": "any", "任意": "any",
}
_EMOTION_GATE_ALIASES: Mapping[str, str] = {
    "normal": "normal", "neutral": "normal", "calm": "normal", "casual": "normal",
    "everyday": "normal", "stable": "normal", "平静": "normal", "日常": "normal", "普通": "normal", "常态": "normal",
    "positive": "positive", "happy": "positive", "playful": "positive", "warm": "positive",
    "cheerful": "positive", "excited": "positive", "amused": "positive", "joyful": "positive",
    "积极": "positive", "开心": "positive", "轻松": "positive", "愉快": "positive",
    "low": "low", "sad": "low", "down": "low", "tired": "low", "stressed": "low",
    "anxious": "low", "upset": "low", "vulnerable": "low", "低落": "low", "难过": "low", "疲惫": "low",
    "guarded": "guarded", "cautious": "guarded", "defensive": "guarded", "tense": "guarded",
    "awkward": "guarded", "sensitive": "guarded", "serious": "guarded",
    "戒备": "guarded", "谨慎": "guarded", "敏感": "guarded", "严肃": "guarded",
    "any": "any", "all": "any", "general": "any", "不限": "any", "任意": "any",
}
_CHANNEL_ALIASES: Mapping[str, str] = {
    "private": "private", "dm": "private", "私聊": "private",
    "group": "group", "群聊": "group",
    "proactive": "proactive", "主动": "proactive",
    "qzone": "qzone", "空间": "qzone",
    "tts": "tts", "voice": "tts", "语音": "tts",
}
APPLICABILITY_FIELDS = frozenset({
    "channels", "relationship_stages", "emotion_gates", "intent", "keywords",
})
MAX_KEYWORDS = 8
MAX_KEYWORD_CHARS = 32
MAX_SIGNALS_PER_RUN = 7
MAX_SUMMARY_CHARS = 500
MAX_OBSERVATION_CHARS = 800
MAX_PROPOSAL_CHARS = 1200

# One run asks for a whole candidate set at once, and every candidate carries an
# observation, a proposal, an applicability map and a concrete expression form.
# Measured answers (2026-10-30): summary plus three short candidates and their
# JSON envelope occupied 1098-1318 output tokens, i.e. 300-370 tokens per
# candidate. The ceiling such a request executes under is the one its resolved
# route carries — the value the window saved for
# ``model.role.expression.learn.max_output_tokens``, which routing refuses when a
# selected provider cannot emit it. The registered profile default is only what an
# installation that never saved one inherits, so it is not that ceiling and must
# not be substituted for it. A thinking model spends part of the ceiling on its
# own reasoning before it writes one visible character (Gemini 3 counts thinking
# inside max_output_tokens). Asking for the product maximum regardless of that
# ceiling is how one run ended with a 123-character body while ~1968 tokens of its
# ceiling never became visible text, so the count is derived here instead of fixed.
LEARNING_SIGNAL_TOKENS = 400
LEARNING_SUMMARY_TOKENS = 150
LEARNING_ANSWER_SHARE = (2, 3)
CHARS_PER_TOKEN = (9, 5)
MODE_SIGNAL_CAPS = {"light": 3, "balanced": 6, "aggressive": MAX_SIGNALS_PER_RUN}


def signal_limit(mode, max_output_tokens):
    """How many complete candidates fit in the ceiling this run can use.

    Keeps the answer inside ``LEARNING_ANSWER_SHARE`` of the ceiling so the
    model's own reasoning keeps the remainder, and never exceeds the product cap
    of the mode. A ceiling too small for even one candidate still asks for one:
    the mode's own evidence rules decide whether it is worth persisting.
    """
    cap = MODE_SIGNAL_CAPS[mode]
    if type(max_output_tokens) is not int or max_output_tokens < 1:
        return 1
    share, total = LEARNING_ANSWER_SHARE
    usable = max_output_tokens * share // total - LEARNING_SUMMARY_TOKENS
    return max(1, min(cap, usable // LEARNING_SIGNAL_TOKENS))


def text_budget(limit):
    """The total character budget the same estimate pays for.

    Measured answers run 1.88-1.96 characters per output token; 1.8 keeps the
    written bound in the same place as the token estimate it comes from.
    """
    characters, tokens = CHARS_PER_TOKEN
    estimated = limit * LEARNING_SIGNAL_TOKENS + LEARNING_SUMMARY_TOKENS
    return estimated * characters // tokens


def candidate_signature(dimension, observation, proposal, applicability=None, expression=None):
    """Normalize formatting differences without collapsing distinct rule meaning."""
    normalize = lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    checked = normalize_applicability(applicability)
    return (normalize(dimension), normalize(observation), normalize(proposal),
            json.dumps(checked, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            tuple((name, normalize(value)) for name, value in sorted(normalize_form(expression).items()))
            if expression is not None else None)


def form_identity(expression):
    """Identify the same concrete form without equating different situations.

    Observation, wording advice and confidence may improve with new evidence;
    they do not make the same situation/pattern a new expression rule.
    """
    if expression is None:
        return None
    form = normalize_form(expression)
    compact = lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    return form["kind"], compact(form["situation"]), compact(form["pattern"])


def pattern_core(pattern):
    """Return ``(normalized_literal_text, stripped_placeholder)`` for deduplication."""
    if not isinstance(pattern, str):
        return "", False
    normalized = unicodedata.normalize("NFKC", pattern).casefold()
    without_placeholders, replaced = _PLACEHOLDER_TOKEN_RE.subn(" ", normalized)
    cleaned = _NON_LITERAL_CHARS_RE.sub("", _UNDERSCORE_RE.sub("", without_placeholders))
    return cleaned, replaced > 0


def normalized_pattern_key(pattern):
    """Placeholder-stripped, punctuation-free normalized pattern text."""
    return pattern_core(pattern)[0]


def template_pattern_key(pattern):
    """Canonical slot-preserving template key for placeholder-heavy patterns."""
    if not isinstance(pattern, str):
        return ""
    normalized = unicodedata.normalize("NFKC", pattern).casefold()
    slotted, replaced = _PLACEHOLDER_TOKEN_RE.subn(_DUPLICATE_SLOT, normalized)
    if replaced == 0:
        return ""
    cleaned = _NON_WORD_CHARS_RE.sub("", _UNDERSCORE_RE.sub("", slotted))
    cleaned = _SLOT_RUN_RE.sub(_DUPLICATE_SLOT, cleaned)
    literal_chars = cleaned.replace(_DUPLICATE_SLOT, "")
    return cleaned if len(literal_chars) >= 2 and _DUPLICATE_SLOT in cleaned else ""


def pattern_bigrams(pattern):
    """Character bigrams over the normalized pattern core."""
    core = normalized_pattern_key(pattern)
    if len(core) < 2:
        return frozenset()
    return frozenset(core[index:index + 2] for index in range(len(core) - 1))


def pattern_similarity(left, right):
    """Jaccard similarity over character bigrams of two normalized patterns."""
    left_core = normalized_pattern_key(left)
    right_core = normalized_pattern_key(right)
    if not left_core or not right_core:
        return 0.0
    if left_core == right_core:
        return 1.0
    left_grams = pattern_bigrams(left_core)
    right_grams = pattern_bigrams(right_core)
    if not left_grams or not right_grams:
        return 0.0
    union = len(left_grams | right_grams)
    return (len(left_grams & right_grams) / union) if union else 0.0


def evidence_overlap_ratio(left_handles, right_handles):
    """Overlap ratio ``|A ∩ B| / min(|A|, |B|)`` between two evidence handle sets."""
    left = {value for value in (left_handles or ()) if isinstance(value, str) and value}
    right = {value for value in (right_handles or ()) if isinstance(value, str) and value}
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))


def _dedupe_form_fields(expression):
    if not isinstance(expression, Mapping):
        return None
    kind = expression.get("kind")
    pattern = expression.get("pattern")
    situation = expression.get("situation")
    if kind not in ("style", "grammar") or not isinstance(pattern, str) or not pattern.strip():
        return None
    return kind, (situation if isinstance(situation, str) else ""), pattern


def forms_match_duplicate(left_form, right_form, *, left_handles=(), right_handles=(), same_scope=True):
    """Decide whether two concrete expression forms represent the same rule."""
    left = _dedupe_form_fields(left_form)
    right = _dedupe_form_fields(right_form)
    if left is None or right is None:
        return False
    left_kind, left_situation, left_pattern = left
    right_kind, right_situation, right_pattern = right
    if left_kind != right_kind:
        return False
    compact = lambda value: " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    if compact(left_situation) == compact(right_situation) and compact(left_pattern) == compact(right_pattern):
        return True
    left_core, left_stripped = pattern_core(left_pattern)
    right_core, right_stripped = pattern_core(right_pattern)
    if left_core and left_core == right_core:
        if len(left_core) >= 3:
            return True
        if len(left_core) >= 2 and not left_stripped and not right_stripped:
            return True
    left_template = template_pattern_key(left_pattern)
    if left_template and left_template == template_pattern_key(right_pattern):
        return True
    similarity = pattern_similarity(left_pattern, right_pattern)
    if len(left_core) >= 6 and len(right_core) >= 6 and similarity >= PATTERN_SIMILARITY_CROSS_BATCH:
        return True
    if (same_scope
            and evidence_overlap_ratio(left_handles, right_handles) >= EVIDENCE_OVERLAP_THRESHOLD
            and similarity >= PATTERN_SIMILARITY_SHARED_EVIDENCE):
        return True
    return False


def _normalize_enum_token(raw_token: str, canonical, aliases: Mapping[str, str]) -> str | None:
    """Match a trimmed token against canonical enum values and compact structural aliases."""
    cleaned = unicodedata.normalize("NFKC", raw_token).strip().casefold()
    if not cleaned:
        return None
    if cleaned in canonical:
        return cleaned
    if cleaned in aliases:
        return aliases[cleaned]
    underscored = _INTENT_SPACE_RE.sub("_", cleaned).strip("_")
    if underscored in canonical:
        return underscored
    return aliases.get(underscored)


def _normalize_dimension(raw_dimension: object, *, tolerate_minor: bool = False) -> str:
    if not tolerate_minor:
        if raw_dimension in DIMENSIONS:
            return raw_dimension
        raise ExpressionOutputParseError("invalid_signal", field_path="dimension")
    if type(raw_dimension) is not str or not raw_dimension.strip():
        raise ExpressionOutputParseError("invalid_signal", field_path="dimension")
    mapped = _normalize_enum_token(raw_dimension, DIMENSIONS, _DIMENSION_ALIASES)
    if mapped is not None:
        return mapped
    logger.debug("falling back unrecognized expression dimension %r to 'other'", raw_dimension)
    return "other"


def _normalize_intent_token(raw_token: str) -> str | None:
    """Match one trimmed string token strictly against the 13-item canonical ``INTENTS`` enum."""
    cleaned = unicodedata.normalize("NFKC", raw_token).strip().casefold()
    if not cleaned:
        return None
    if cleaned in INTENTS:
        return cleaned
    underscored = _INTENT_SPACE_RE.sub("_", cleaned).strip("_")
    if underscored in INTENTS:
        return underscored
    return None


def _normalize_intent(raw_intent: object) -> str:
    """Defensively normalize LLM-produced ``applicability.intent`` into ``INTENTS``.

    Accepts exact 13-item canonical enum strings (case-insensitive), ``None`` /
    blank strings / empty lists -> ``"any"``, lists / delimited multi-intent
    strings containing canonical values, and safely falls back to ``"any"`` for
    unrecognized labels. Non-string/non-list types raise ``invalid_applicability``.
    """
    if raw_intent is None:
        return "any"
    if type(raw_intent) is str:
        text = raw_intent.strip()
        if not text:
            return "any"
        direct = _normalize_intent_token(text)
        if direct is not None:
            return direct
        parts = [part.strip() for part in _INTENT_SPLIT_RE.split(text) if part.strip()]
        if len(parts) > 1:
            mapped = [_normalize_intent_token(part) for part in parts]
            if "any" in mapped:
                return "any"
            for candidate in mapped:
                if candidate is not None:
                    return candidate
        logger.debug("falling back unrecognized applicability.intent %r to 'any'", raw_intent)
        return "any"
    if type(raw_intent) is list:
        if not raw_intent:
            return "any"
        if any(item is not None and type(item) is not str for item in raw_intent):
            raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.intent")
        first_valid = None
        for item in raw_intent:
            if item is None:
                continue
            token_text = item.strip()
            if not token_text:
                continue
            mapped = _normalize_intent_token(token_text)
            if mapped == "any":
                return "any"
            if mapped is not None and first_valid is None:
                first_valid = mapped
        if first_valid is not None:
            return first_valid
        logger.debug("falling back unrecognized applicability.intent list %r to 'any'", raw_intent)
        return "any"
    raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.intent")


def normalize_applicability(raw=None, *, default_channels=None, tolerate_minor: bool = False):
    """Return the bounded V1-compatible applicability contract for one rule."""
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ExpressionOutputParseError("invalid_applicability", field_path="applicability")
    extra_keys = set(raw) - APPLICABILITY_FIELDS
    if extra_keys:
        logger.debug("ignoring unknown applicability keys: %s", sorted(extra_keys))

    channels_default = CHANNELS if default_channels is None else tuple(default_channels)
    if (not channels_default or any(type(value) is not str or value not in CHANNELS
                                    for value in channels_default)):
        raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.channels")

    def values(field, choices, fallback, *, maximum, aliases=None):
        value = raw.get(field)
        if value is None or value == [] or (tolerate_minor and type(value) is str and not value.strip()):
            return list(fallback)
        if not tolerate_minor:
            if type(value) is not list or not value:
                raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")
            if any(type(item) is not str or item not in choices for item in value):
                raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")
            if len(set(value)) != len(value):
                raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")
            if len(value) > maximum:
                raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")
            # ``any`` is the widest sentinel.  Models naturally write
            # ``["close", "any"]`` to mean "close or anyone"; collapsing it to the
            # sentinel keeps the same meaning without failing the whole extraction.
            if "any" in value:
                return ["any"]
            return sorted(value, key=choices.index)

        raw_tokens: list[str] = []
        if type(value) is str:
            raw_tokens = [part.strip() for part in _INTENT_SPLIT_RE.split(value) if part.strip()]
        elif type(value) is list:
            if any(item is not None and type(item) is not str for item in value):
                raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")
            for item in value:
                if item is None:
                    continue
                for part in _INTENT_SPLIT_RE.split(item):
                    cleaned = part.strip()
                    if cleaned:
                        raw_tokens.append(cleaned)
        else:
            raise ExpressionOutputParseError("invalid_applicability", field_path=f"applicability.{field}")

        alias_map = aliases or {}
        mapped: list[str] = []
        unknown_tokens: list[str] = []
        for token in raw_tokens:
            resolved = _normalize_enum_token(token, choices, alias_map)
            if resolved is not None:
                if resolved not in mapped:
                    mapped.append(resolved)
            else:
                unknown_tokens.append(token)
        if unknown_tokens:
            logger.debug("ignoring unrecognized applicability.%s tokens: %r", field, unknown_tokens)
        if not mapped:
            logger.debug("falling back applicability.%s %r to %r", field, value, list(fallback))
            return list(fallback)
        if "any" in mapped:
            return ["any"]
        return sorted(mapped, key=choices.index)[:maximum]

    channels = values("channels", CHANNELS, channels_default, maximum=len(CHANNELS), aliases=_CHANNEL_ALIASES)
    stages = values("relationship_stages", RELATIONSHIP_STAGES, ("any",),
                    maximum=len(RELATIONSHIP_STAGES), aliases=_RELATIONSHIP_STAGE_ALIASES)
    emotions = values("emotion_gates", EMOTION_GATES, ("any",),
                      maximum=len(EMOTION_GATES), aliases=_EMOTION_GATE_ALIASES)
    intent = _normalize_intent(raw.get("intent", "any"))

    raw_keywords = raw.get("keywords", [])
    keywords = [] if raw_keywords is None else raw_keywords
    if (type(keywords) is not list or (not tolerate_minor and len(keywords) > MAX_KEYWORDS)
            or any(type(value) is not str for value in keywords)):
        raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.keywords")
    accepted, seen = [], set()
    unsafe_markers = ("ignore previous", "system prompt", "developer message", "忽略之前", "系统提示词", "调用工具")
    for value in keywords:
        keyword = " ".join(unicodedata.normalize("NFKC", value).split()).strip()
        key = keyword.casefold()
        if any(marker in key for marker in unsafe_markers):
            raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.keywords")
        if tolerate_minor:
            if not keyword or key in seen:
                continue
            if len(keyword) > MAX_KEYWORD_CHARS:
                keyword = keyword[:MAX_KEYWORD_CHARS].strip()
                key = keyword.casefold()
                if not keyword or key in seen:
                    continue
            if len(accepted) >= MAX_KEYWORDS:
                break
        elif not keyword or len(keyword) > MAX_KEYWORD_CHARS or key in seen:
            raise ExpressionOutputParseError("invalid_applicability", field_path="applicability.keywords")
        seen.add(key)
        accepted.append(keyword)
    return {"channels": channels, "relationship_stages": stages, "emotion_gates": emotions,
            "intent": intent, "keywords": accepted}


def applicability_matches_channel(applicability, channel):
    if type(channel) is not str or channel not in CHANNELS:
        return False
    try:
        checked = normalize_applicability(applicability)
    except (TypeError, ValueError):
        return False
    return channel in checked["channels"]


def laya_intent_matches(applicability, decision):
    """Use only explicit Laya outcomes; unknown outcomes do not satisfy narrow rules."""
    try:
        checked = normalize_applicability(applicability)
    except (TypeError, ValueError):
        return False
    target = checked["intent"]
    if target == "any":
        return True
    if not isinstance(decision, Mapping):
        return False
    reply_intent = decision.get("reply_intent")
    reply_style = decision.get("reply_style")
    compatible = {
        "answer": {"question", "request", "help"},
        "acknowledge": {"acknowledgement"},
        "ask": {"question"},
        "comfort": {"comfort", "emotion"},
        "explain": {"help"},
        "summarize": set(),
    }.get(reply_intent, set())
    if reply_style == "playful":
        compatible = compatible | {"play", "tease", "intimacy", "casual"}
    return target in compatible

INSTRUCTION = """只观察可借鉴的人类表达形式：句长、节奏、标点、措辞、直接程度和排版，捕捉长期相处中自然耳濡目染的呼吸节拍、软化语气的小助词或熟稔接话方式。区分明确反馈与偶然写法，不从少量样本推断身份、性格、情绪、健康、关系或稳定偏好；证据不足就不提候选，一次说法不概括为长期习惯。
每项引用输入中的真实 evidence_handle，用客观中性的语言学元描述写清说话者的纯语言骨架、停顿或构式及使用条件；严禁代入任何角色人设去改写或脑补第一人称台词（把如何融入自身语气留给主对话模型运行时发挥），若发现样本或候选疑似 AI 角色人设台词复读/自说自话，请标记 is_persona_roleplay_echo=true 或直接放弃；这里只提出待审核候选，不宣称已学习或保存。
填写 applicability：channels 选 private/group/proactive/qzone/tts，必须包含来源频道；relationship_stages 选 stranger/familiar/close/any，emotion_gates 选 normal/positive/low/guarded/any，intent 严格从以下 13 个英文枚举值中选一个（勿填中文或近义词）：acknowledgement/question/request/help/comfort/play/tease/intimacy/boundary/emotion/casual/proactive/any，keywords 最多 8 个简短情境词。any 表示“不限”，只能单独使用，不能与具体值并列。其他条件依据不足时用 any 或空关键词，不猜身份、关系或心情。条件是建议的使用范围，不是事实声明，应用时缺失不等于匹配。
每条候选都必须填写 expression：kind=style 时 pattern 是能被自然改写的具体说法；kind=grammar 时 pattern 是可复用的句法结构。observation 和 expression.situation 说明证据发生的情境，不要用“口语化、自然、简短”代替实际模板；语法习惯不要伪装成口头禅。实在没有具体形式时返回空 signals，不要省略 expression 字段凑候选。
仅输出符合给定 JSON Schema 的 JSON，不附推理过程。"""

FORM_INSTRUCTION = """每条候选填写 expression：kind=style 是具体情境表达，pattern 保留有辨识度的短说法或带占位的说法，例如在彼此已有共识、不需解释时用“懂的都懂”；kind=grammar 是可复用句法，pattern 写出结构，例如“先用两三个字确认，再省略主语接一句补充”。situation 说明何时合适，avoid 说明何时别用，proposal 说明角色怎样自然化用。
不要把“更自然、简短口语化、温柔一些”这样的泛泛评价当作学到的表达。短而有辨识度的原话可以保留，长句、私人经历和身份信息不照搬；优先提炼短促自然的接话节奏、口癖与态度，不要将用中文逗号拼接多个分句的书面长句（尤其是 18 字以上多逗号例句）沉淀为长期复用的表达规则；一次出现可成为局部情境候选，但不要宣称是长期习惯。样本、情境、说法、用法须对应，不能编造证据。对照 existing_rules 与 existing_pattern_index 的情境与模板：同一说法、同一用法即使 observation 或 proposal 有新措辞也不要另提候选；已拒绝或已停用的规则也不要擅自复活。同一情境下不同的说法，以及相同说法在真正不同情境中的用法可以共存。"""

MODE_GUIDANCE = {
    "light": "轻量学习：只提炼跨情境通用的句长、停顿呼吸感、标点和排版习惯，最多提出{limit}条。不要提取场景短语或口头禅。",
    "balanced": "均衡学习：兼顾稳定语法习惯和有重复证据的情境表达与接话节奏，最多提出{limit}条；保留角色自己的表达底色，自然化用而不模仿用户身份。",
    "aggressive": "深入学习：可提出最多{limit}条细分的情境表达、熟稔语气和句法模板，明确使用条件；不因强度提高而降低证据要求。",
}
BUDGET_INSTRUCTION = "本次调用可用输出预算只够 {limit} 条：summary 与全部候选的文字合计不超过 {characters} 字，条数以这条为上限，宁可少提也不凑满。"


def mode_instruction(mode, limit):
    """One mode's guidance with the candidate count this run can afford."""
    return MODE_GUIDANCE[mode].format(limit=limit) + "\n" + BUDGET_INSTRUCTION.format(
        limit=limit, characters=text_budget(limit))


def schema(limit=MAX_SIGNALS_PER_RUN):
    """The exact output contract for one run, bounded to the derived count."""
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "maxLength": MAX_SUMMARY_CHARS},
            "signals": {
                "type": "array",
                "maxItems": limit,
                "items": {
                    "type": "object",
                    "properties": {
                        "dimension": {"type": "string", "enum": sorted(DIMENSIONS)},
                        "observation": {"type": "string", "maxLength": MAX_OBSERVATION_CHARS},
                        "proposal": {"type": "string", "maxLength": MAX_PROPOSAL_CHARS},
                        "applicability": {
                            "type": "object",
                            "properties": {
                                "channels": {"type": "array", "items": {"type": "string", "enum": list(CHANNELS)},
                                             "minItems": 1, "maxItems": len(CHANNELS)},
                                "relationship_stages": {"type": "array", "items": {"type": "string", "enum": list(RELATIONSHIP_STAGES)},
                                                        "minItems": 1, "maxItems": len(RELATIONSHIP_STAGES)},
                                "emotion_gates": {"type": "array", "items": {"type": "string", "enum": list(EMOTION_GATES)},
                                                  "minItems": 1, "maxItems": len(EMOTION_GATES)},
                                "intent": {"type": "string", "enum": sorted(INTENTS)},
                                "keywords": {"type": "array", "maxItems": MAX_KEYWORDS,
                                             "items": {"type": "string", "maxLength": MAX_KEYWORD_CHARS}},
                            },
                            "required": sorted(APPLICABILITY_FIELDS),
                            "additionalProperties": False,
                        },
                        "expression": FORM_SCHEMA,
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "evidence_handles": {"type": "array", "items": {"type": "string"}},
                        "is_persona_roleplay_echo": {"type": "boolean"},
                    },
                    "required": ["dimension", "observation", "proposal", "applicability", "expression", "confidence", "evidence_handles"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["summary", "signals"],
        "additionalProperties": False,
    }


SCHEMA = schema()


class ExpressionOutputParseError(ValueError):
    """Structured parse ``ValueError`` carrying exact sub-reason and field path."""

    def __init__(self, reason: str, *, field_path: str = "", rejected_count: int = 0) -> None:
        super().__init__(reason)
        self.reason = reason
        self.field_path = field_path
        self.rejected_count = rejected_count


@dataclass(frozen=True)
class RejectedStyleSignal:
    index: int
    reason: str
    field_path: str


@dataclass(frozen=True)
class StyleSignal:
    dimension: str
    observation: str
    proposal: str
    applicability: dict
    confidence: float
    evidence_handles: tuple[str, ...]
    expression: dict | None = None
    is_persona_roleplay_echo: bool = False


@dataclass(frozen=True)
class ExpressionLearningOutput:
    summary: str
    signals: tuple[StyleSignal, ...]
    rejected_signals: tuple[RejectedStyleSignal, ...] = ()
    truncated_signals: int = 0


def _validate_signal(item: object, index: int, *, allowed_evidence: set[str] | frozenset[str],
                     default_channels=None, tolerate_invalid_signals: bool = False) -> StyleSignal:
    prefix = f"signals[{index}]"
    required = {"dimension", "observation", "proposal", "confidence", "evidence_handles", "expression"}
    if not isinstance(item, Mapping):
        raise ExpressionOutputParseError("invalid_signal", field_path=prefix)
    keys = set(item)
    missing = required - keys
    if missing:
        raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.{sorted(missing)[0]}")
    extra = keys - required - {"applicability", "is_persona_roleplay_echo"}
    if extra:
        # Models occasionally attach harmless auxiliary fields (e.g. ``severity``,
        # ``dimension_note``) when relay APIs do not enforce ``additionalProperties: false``.
        # Ignore unknown keys via whitelist extraction instead of discarding valid rules.
        logger.debug("ignoring unknown signal keys at %s: %s", prefix, sorted(extra))
    try:
        dimension = _normalize_dimension(item["dimension"], tolerate_minor=tolerate_invalid_signals)
    except ExpressionOutputParseError:
        raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.dimension") from None
    observation, proposal = item["observation"], item["proposal"]
    confidence, references = item["confidence"], item["evidence_handles"]
    if type(observation) is not str or not observation.strip():
        raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.observation")
    if len(observation) > MAX_OBSERVATION_CHARS:
        if not tolerate_invalid_signals:
            raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.observation")
        observation = observation.strip()[:MAX_OBSERVATION_CHARS].strip()
    if type(proposal) is not str or not proposal.strip():
        raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.proposal")
    if len(proposal) > MAX_PROPOSAL_CHARS:
        if not tolerate_invalid_signals:
            raise ExpressionOutputParseError("invalid_signal", field_path=f"{prefix}.proposal")
        proposal = proposal.strip()[:MAX_PROPOSAL_CHARS].strip()
    try:
        applicability = normalize_applicability(
            item.get("applicability"),
            default_channels=default_channels,
            tolerate_minor=tolerate_invalid_signals,
        )
    except ExpressionOutputParseError as error:
        sub = error.field_path or "applicability"
        raise ExpressionOutputParseError("invalid_applicability", field_path=f"{prefix}.{sub}") from None
    except (TypeError, ValueError):
        raise ExpressionOutputParseError("invalid_applicability", field_path=f"{prefix}.applicability") from None
    if default_channels is not None:
        source_channels = set(default_channels)
        applicability["channels"] = sorted(set(applicability["channels"]) | source_channels,
                                           key=CHANNELS.index)
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ExpressionOutputParseError("invalid_confidence", field_path=f"{prefix}.confidence")
    if tolerate_invalid_signals and isinstance(references, list):
        references = [ref.strip() if type(ref) is str else ref for ref in references]
    if (not isinstance(references, list) or not references or
            any(type(reference) is not str or reference not in allowed_evidence for reference in references)):
        raise ExpressionOutputParseError("invalid_evidence", field_path=f"{prefix}.evidence_handles")
    if tolerate_invalid_signals:
        references = list(dict.fromkeys(references))
    elif len(set(references)) != len(references):
        raise ExpressionOutputParseError("invalid_evidence", field_path=f"{prefix}.evidence_handles")
    raw_expression = item["expression"]
    if tolerate_invalid_signals and isinstance(raw_expression, Mapping):
        coerced_expr = {}
        raw_kind = raw_expression.get("kind")
        coerced_expr["kind"] = raw_kind.strip().lower() if type(raw_kind) is str else raw_kind
        for field_name, max_len in FORM_LIMITS.items():
            raw_val = raw_expression.get(field_name)
            if raw_val is None and field_name == "avoid":
                raw_val = ""
            if type(raw_val) is str and len(raw_val) > max_len:
                raw_val = raw_val.strip()[:max_len].strip()
            coerced_expr[field_name] = raw_val
        raw_expression = coerced_expr
    try:
        expression = normalize_form(raw_expression)
    except (TypeError, ValueError):
        raise ExpressionOutputParseError("invalid_expression_form", field_path=f"{prefix}.expression") from None
    raw_echo = item.get("is_persona_roleplay_echo", False)
    is_echo = raw_echo if isinstance(raw_echo, bool) else False
    return StyleSignal(dimension, observation.strip(), proposal.strip(), applicability, float(confidence),
                       tuple(references), expression, is_echo)


def _recover_truncated_learning_json(raw_text: str) -> dict[str, object] | None:
    """Salvage complete ``signals`` items from a truncated expression-learning JSON response."""
    decoder = json.JSONDecoder()
    summary = ""
    summary_match = re.search(r'"summary"\s*:\s*', raw_text)
    if summary_match is not None:
        try:
            parsed_summary, _ = decoder.raw_decode(raw_text, summary_match.end())
            if isinstance(parsed_summary, str):
                summary = parsed_summary
        except json.JSONDecodeError:
            pass
    signals_match = re.search(r'"signals"\s*:\s*\[', raw_text)
    if signals_match is None:
        return None
    pos = signals_match.end()
    length = len(raw_text)
    recovered: list[object] = []
    while pos < length:
        while pos < length and raw_text[pos] in " \t\r\n,":
            pos += 1
        if pos >= length or raw_text[pos] == "]":
            break
        try:
            item, end_pos = decoder.raw_decode(raw_text, pos)
        except json.JSONDecodeError:
            break
        if isinstance(item, Mapping):
            recovered.append(dict(item))
        pos = end_pos
    if not recovered:
        return None
    return {"summary": summary, "signals": recovered}


def parse_output(raw: object, *, allowed_evidence: set[str] | frozenset[str], default_channels=None,
                 limit: int = MAX_SIGNALS_PER_RUN,
                 tolerate_invalid_signals: bool = False) -> ExpressionLearningOutput:
    """Validate a model-authored candidate; never persists or activates the result.

    ``limit`` is the candidate count the dispatched request actually declared
    through ``schema(limit)``. It narrows the per-run maximum but never raises
    it: an answer that stays under the product maximum yet over the narrowed ask
    broke the contract its own run sent, so it is refused instead of accepted
    beyond what was paid for, while a caller asking for more than the maximum
    still gets the maximum.

    When ``tolerate_invalid_signals`` is ``True`` (used during live learning
    runs), each candidate is validated independently so valid signals in the
    same batch are preserved while invalid ones are recorded in
    ``rejected_signals`` (and minor formatting overshoots such as extra
    advisory keys, overlong summaries, duplicated valid evidence handles, or
    tail-truncated JSON arrays are recovered rather than discarding the entire
    paid completion); if a non-empty batch produces zero valid signals, the
    first concrete parse failure is raised with its exact field path.
    """
    if type(raw) is str:
        value = raw.strip()
        # 模型常把整段合法 JSON 包在 ```json 围栏里；围栏只是呈现方式，
        # 不改变契约本身，解析前剥掉，避免把合法结果判成 invalid_json。
        if value.startswith("```"):
            value = value.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            raw = json.loads(value)
        except json.JSONDecodeError as error:
            recovered = _recover_truncated_learning_json(value) if tolerate_invalid_signals else None
            if recovered is None:
                raise ExpressionOutputParseError("invalid_json", field_path="$") from error
            logger.info("[CompanionV2] 表达学习 JSON 截断容错恢复 salvaged_signals=%d", len(recovered["signals"]))
            raw = recovered
    if not isinstance(raw, Mapping):
        raise ExpressionOutputParseError("invalid_shape", field_path="$")
    if tolerate_invalid_signals:
        if "summary" not in raw or "signals" not in raw:
            raise ExpressionOutputParseError("invalid_shape", field_path="$")
    elif set(raw) != {"summary", "signals"}:
        raise ExpressionOutputParseError("invalid_shape", field_path="$")
    summary, signals = raw["summary"], raw["signals"]
    ceiling = MAX_SIGNALS_PER_RUN if type(limit) is not int else max(0, min(limit, MAX_SIGNALS_PER_RUN))
    if type(summary) is not str:
        raise ExpressionOutputParseError("invalid_shape", field_path="summary")
    if len(summary) > MAX_SUMMARY_CHARS:
        if not tolerate_invalid_signals:
            raise ExpressionOutputParseError("invalid_shape", field_path="summary")
        summary = summary.strip()[:MAX_SUMMARY_CHARS]
    if not isinstance(signals, list):
        raise ExpressionOutputParseError("invalid_shape", field_path="signals")
    over_limit = len(signals) > ceiling
    if over_limit and not tolerate_invalid_signals:
        raise ExpressionOutputParseError("invalid_shape", field_path="signals")
    accepted = []
    rejected = []
    truncated_signals = 0
    for index, item in enumerate(signals):
        if len(accepted) >= ceiling:
            truncated_signals = len(signals) - index
            break
        try:
            accepted.append(_validate_signal(item, index, allowed_evidence=allowed_evidence,
                                             default_channels=default_channels,
                                             tolerate_invalid_signals=tolerate_invalid_signals))
        except ExpressionOutputParseError as error:
            if not tolerate_invalid_signals:
                raise
            rejected.append(RejectedStyleSignal(index, error.reason, error.field_path))
    if over_limit:
        if truncated_signals > 0:
            logger.warning(
                "[CompanionV2] 表达学习返回信号条数超出单轮上限，已截断保留前 %d 条有效信号 "
                "received=%d limit=%d kept=%d rejected=%d truncated=%d",
                len(accepted),
                len(signals),
                ceiling,
                len(accepted),
                len(rejected),
                truncated_signals,
            )
        elif not accepted:
            logger.warning(
                "[CompanionV2] 表达学习返回信号条数超出单轮上限，且全部候选校验失败即将拒收 "
                "received=%d limit=%d kept=0 rejected=%d truncated=0",
                len(signals),
                ceiling,
                len(rejected),
            )
        else:
            logger.warning(
                "[CompanionV2] 表达学习返回信号条数超出单轮上限，过滤无效项后保留 %d 条有效信号（未发生截断） "
                "received=%d limit=%d kept=%d rejected=%d truncated=0",
                len(accepted),
                len(signals),
                ceiling,
                len(accepted),
                len(rejected),
            )
    if signals and not accepted and rejected:
        first = rejected[0]
        raise ExpressionOutputParseError(first.reason, field_path=first.field_path, rejected_count=len(rejected))
    return ExpressionLearningOutput(
        summary.strip(),
        tuple(accepted),
        rejected_signals=tuple(rejected),
        truncated_signals=truncated_signals,
    )
