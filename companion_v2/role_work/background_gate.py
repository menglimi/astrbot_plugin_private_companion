"""Hybrid 2-tier pre-gate for background state maintenance and journal material selection.

Tier 1 (0ms deterministic local filter, always active):
  - State maintenance: filters trivial phatic small-talk turns (such as "嗯", "好的",
    "哈哈", "早安", or isolated neutral emoji/sticker placeholders without state clues)
    so casual pings do not trigger full multi-thousand-token `role.state.maintain` rounds,
    while explicit sleep/fatigue/illness/schedule/location/mood transitions ALWAYS pass.
  - Journal selection: deterministically deduplicates near-identical conversation/filler
    items and prunes low-salience phatic fillers BEFORE `needs_selection` triggers
    multi-batch 48KB `role.journal.select` LLM calls, without ever mutating or fabricating
    material identities or dropping distinct activity/reading/creative evidence.

Tier 2 (optional semantic pre-gate for 15-min dialogue-fallback state maintenance):
  Controlled by `role.state.background_gate_engine` in {"auto_jev", "llm", "rules_only"}:
  - "auto_jev" (default): runs a lightweight Laya JEV `state_delta_present` check on the
    new dialogue slice when Laya is configured and enabled; silently falls back to Tier 1
    (fail-open) whenever Laya is unconfigured, disabled, warming, or unavailable.
  - "llm": reuses the existing Task Model Router (`gateway.router.selected_route`) with a
    tiny JSON-only `state_delta_present` prompt to judge whether the new dialogue slice
    carries any role-state delta; fails open on any routing/provider/parse error.
  - "rules_only": 0ms deterministic Tier 1 only (zero JEV or LLM calls).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import json
import logging
import re
from typing import TYPE_CHECKING, Any, Sequence

from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import digest, encode
from companion_v2.model_gateway.models import ModelEnvelope

if TYPE_CHECKING:
    from companion_v2.role_work.journal.materials import JournalMaterial


logger = logging.getLogger(__name__)

BACKGROUND_GATE_ENGINE_AUTO_JEV = "auto_jev"
BACKGROUND_GATE_ENGINE_LLM = "llm"
BACKGROUND_GATE_ENGINE_RULES_ONLY = "rules_only"
DEFAULT_BACKGROUND_GATE_ENGINE = BACKGROUND_GATE_ENGINE_AUTO_JEV
BACKGROUND_GATE_ENGINES = frozenset({
    BACKGROUND_GATE_ENGINE_AUTO_JEV,
    BACKGROUND_GATE_ENGINE_LLM,
    BACKGROUND_GATE_ENGINE_RULES_ONLY,
})
STATE_DELTA_CHOICES = frozenset({"yes", "no"})

JEV_STATE_DELTA_TIMEOUT_SECONDS = 3.0
LLM_STATE_DELTA_TIMEOUT_SECONDS = 12.0
LLM_STATE_DELTA_MAX_OUTPUT_TOKENS = 64

# Concrete objective routine, location, sleep, physical, and schedule transitions
# that MUST ALWAYS trigger state maintenance even in a playful tone.
_CONCRETE_STATE_TRANSITION_PATTERN = (
    # Core activity / location / daily routine transitions
    r"起床|醒来|刚醒|刚起|出门|到家|回来|回屋|回家|吃完|吃好|喝完|洗完|洗好|"
    r"晾完|晒完|做完|写完|忙完|下班|放学|下课|散完步|睡下|去睡|躺下|准备睡|去洗(?:个)?澡|洗漱|"
    r"出发|到了|上班|开会|加班|出差|去医院|在路上|搬家|"
    # Explicit sleep / fatigue transitions
    r"熬夜|通宵|失眠|睡着|睡醒|午睡|补觉|犯困|好困|困了|困死|累瘫|好累|累死了|精疲力竭|疲惫|"
    # Explicit illness / physical discomfort / hunger transitions
    r"发烧|感冒|头疼|头痛|肚子疼|胃疼|不舒服|生病|难受|痛经|好饿|饿了|饿死|吃饱|吃撑|吃药|看病|拉肚子|咳嗽|过敏|呕吐|发冷|发炎|"
    # Explicit schedule / busyness shifts
    r"改期|取消|推迟|提前|计划有变|临时有事|没空|很忙|忙死了|闲下来|有空了|请假"
)
# Expressive mood shifts (suppressed when Laya identifies playful banter such as "笑死气死了").
_MOOD_STATE_TRANSITION_PATTERN = (
    r"生气|难过|委屈|哭了|崩溃|崩了|焦虑|紧张|害怕|开心死了|气死了|烦死了|心情不好|心情很好|低落|吵架|受委屈"
)
CONCRETE_STATE_TRANSITION_RE = re.compile(r"(?:" + _CONCRETE_STATE_TRANSITION_PATTERN + r")")
STATE_TRANSITION_RE = re.compile(
    r"(?:" + _CONCRETE_STATE_TRANSITION_PATTERN + r"|" + _MOOD_STATE_TRANSITION_PATTERN + r")"
)

# Multi-character physical, routine, location, and mood clues (no noisy single-character
# tokens like 冷/热/烧/气/忙 that false-trigger on everyday nouns such as 热搜, 冷笑话, 烧烤).
STATE_CLUE_RE = re.compile(
    r"(?:"
    r"好累|好困|好饿|好冷|好热|有点冷|有点热|很冷|很热|有点累|有点困|有点饿|生病|"
    r"开心|高兴|难过|伤心|郁闷|焦虑|紧张|害怕|担心|感动|兴奋|无聊|委屈|生气|疲惫|清醒|"
    r"睡觉|睡了|晚安|早饭|午饭|晚饭|夜宵|吃饭|喝水|喝酒|喝茶|咖啡|洗澡|上班|下班|开会|加班|请假|约会|日程|计划|安排|行程|"
    r"出门|回家|在家|公司|学校|医院|外面|下雨|下雪|大姨妈|经期|姨妈|感冒|发烧|吃药|失眠|熬夜"
    r")"
)

# Bracketed media/sticker placeholders that carry no standalone state text.
_PLACEHOLDER_RE = re.compile(
    r"(?i)(?:"
    r"\[(?:CQ:(?:face|mface|image|record|video|poke|at|reply|forward|json|xml)[^\]]*|"
    r"表情|动画表情|图片|语音|视频|戳一戳|点赞|贴纸|大表情|系统表情|礼物|红包|"
    r"sticker|emoji|face(?::[^\]]*)?|mface|image|img|voice|audio)\]"
    r"|/(?:微笑|呲牙|偷笑|调皮|害羞|得意|流汗|大笑|发呆|惊讶|尴尬|撇嘴|色|捂脸|破涕为笑|狗头|点赞|ok|OK)"
    r")"
)

# Neutral / phatic emojis (deliberately excludes crying/angry/sick/sleepy emojis like 😭😢😡🤒😷😴🥱).
_NEUTRAL_EMOJI_RE = re.compile(
    r"[\U0001F44D\U0001F44C\U0001F44F\U0001F64F\U0001F91D\U0001F600-\U0001F606"
    r"\U0001F609\U0001F60A\U0001F60E\U0001F642\U0001F923\U0001F602\U0001F605"
    r"\U0001F970\U0001F495\U0001F496\U0001F497\U0001F499-\U0001F49C\U0001F525"
    r"\U0001F389\U0001F38A\U0001F440\U0001F914\U0001F917\U0001F4AB\U0001F31F"
    r"\u2728\u2764\u263A\u2615\u2600\uFE0F\u200D]+"
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_SPLIT_PUNCT_RE = re.compile(r"[\s，。！？!?,.~～…、；;：:()（）\[\]【】\"'“”‘’「」『』·—\-_+=*/\\<>《》^`|]+")
_COLLAPSE_REPEAT_RE = re.compile(r"(哈|呵|嘿|嘻|嗯|哦|噢|啊|呀|呐|呢|啦|咯|呜|唔|哇|嗷|h|k|6|3)\1+", re.IGNORECASE)
_DIGITS_RE = re.compile(r"\d+(?:\.\d+)?")

_PHATIC_TOKENS = frozenset({
    # Chinese acknowledgments & backchannels
    "嗯", "嗯哼", "嗯呐", "嗯呢", "嗯啊", "嗯好", "嗯好的", "嗯好呀", "嗯好啊", "嗯好哒", "嗯收到",
    "哦", "噢", "好", "好的", "好的呀", "好的呢", "好的哦", "好的啦", "好的嘛", "好的谢谢",
    "好呀", "好啊", "好哒", "好滴", "好滴呀", "好嘞", "好吧", "好耶", "好呢", "好哦",
    "行", "行吧", "行呀", "行啊", "可以", "可以的", "可以呀", "没问题",
    "收到", "收到啦", "明白", "明白啦", "知道了", "知道啦", "了解", "了解啦", "懂了", "懂啦",
    "是的", "是呀", "是啊", "是呢", "对", "对的", "对呀", "对啊", "没错", "确实", "确实是",
    "谢谢", "谢谢你", "谢谢啦", "多谢", "感谢", "不客气", "没事", "没事儿", "没关系", "不用谢", "不用客气",
    # Laughter & short exclamations
    "哈", "哈哈", "呵", "呵呵", "嘿", "嘿嘿", "嘻", "嘻嘻", "噗", "噗嗤", "笑死", "草",
    "哇", "哇哦", "嗷", "呜", "唔", "诶", "哎", "哎呀", "嘛", "呐", "呀", "啊", "啦", "咯", "呢", "哦豁",
    "牛", "厉害", "6", "66", "666", "23", "233", "2333", "?", "？",
    # Pure phatic greetings / pings (intentionally excludes "晚安" so bedtime cues stay intact)
    "早", "早安", "早安呀", "早安啊", "早安安", "早上好", "早上好呀", "早呀", "早啊",
    "午安", "中午好", "下午好", "晚上好", "你好", "你好呀", "你好啊", "您好", "嗨", "哈喽", "哈喽呀", "哈喽啊",
    "在吗", "在么", "在不在", "在嘛", "干嘛呢", "在干嘛", "干啥呢",
    "拜", "拜拜", "拜拜啦", "再见", "再见啦", "回见", "回头见", "一会见",
    # English phatic tokens
    "ok", "okay", "k", "kk", "ojbk", "yes", "yep", "yeah", "yup", "sure", "alright", "roger",
    "gotit", "nice", "cool", "good", "great", "thx", "thanks", "thankyou", "ty", "np",
    "lol", "lmao", "haha", "hahaha", "hehe", "hh", "h", "hi", "hello", "hey", "yo", "bye", "byebye",
    "morning", "goodmorning", "gm",
})

_JOURNAL_CONVERSATION_PREFIX = "对方当时表达："
_JOURNAL_EMPTY_CONVERSATION_MARKERS = frozenset({
    "收到了一条没有可读取文本的消息。",
    "收到了一条没有可读取文本的消息",
})

_NEAR_DUP_MIN_NORMALIZED_CHARS = 6
_NEAR_DUP_JACCARD_THRESHOLD = 0.85
_NEAR_DUP_WINDOW = 32

_LLM_STATE_DELTA_INSTRUCTION = (
    "你是后台状态维护的轻量预筛分类器。仅判断最新私聊对话片段中是否包含可能影响角色自身当前状态的新线索"
    "（睡眠/起床/困倦、精力疲劳、饥饿进食、身体不适或恢复、明显情绪起伏、位置移动、忙碌程度或日程计划变化）。\n"
    "若对话仅为寒暄、应声、普通闲聊、知识/技术问答或与角色自身状态无关的内容，输出 {\"state_delta_present\":\"no\"}；\n"
    "只要存在可能引起角色状态变化的线索，输出 {\"state_delta_present\":\"yes\"}。\n"
    "严禁输出多余解释，仅输出合法 JSON 对象。"
)


@dataclass(frozen=True)
class BackgroundGateDecision:
    should_run: bool
    engine: str
    tier: str
    reason: str
    choice: str | None = None


def normalize_gate_engine(value: object) -> str:
    """Return a validated engine name, defaulting safely to ``auto_jev``."""
    if type(value) is str and value in BACKGROUND_GATE_ENGINES:
        return value
    return DEFAULT_BACKGROUND_GATE_ENGINE


def validate_gate_engine(values: dict[str, Any]) -> None:
    """Reject unknown or non-string ``background_gate_engine`` configuration values."""
    engine = values.get("background_gate_engine", DEFAULT_BACKGROUND_GATE_ENGINE)
    if type(engine) is not str or engine not in BACKGROUND_GATE_ENGINES:
        raise ConfigurationError(
            "state_background_gate_engine_invalid",
            "background_gate_engine must be 'auto_jev', 'llm', or 'rules_only'",
        )


def has_explicit_state_transition(text: object) -> bool:
    """True when ``text`` contains an explicit sleep/fatigue/illness/schedule/location/mood shift."""
    return isinstance(text, str) and bool(STATE_TRANSITION_RE.search(text))


def has_state_clue(text: object) -> bool:
    """True when ``text`` contains any direct physical, schedule, location, or mood clue."""
    return isinstance(text, str) and bool(STATE_TRANSITION_RE.search(text) or STATE_CLUE_RE.search(text))


def _canonicalize_phatic_token(token: str) -> str:
    lowered = token.lower().strip()
    if not lowered:
        return ""
    collapsed = _COLLAPSE_REPEAT_RE.sub(r"\1", lowered)
    return collapsed


def is_trivial_phatic_dialogue(text: object) -> bool:
    """0ms deterministic filter for trivial phatic small-talk turns without state clues.

    Returns True ONLY for empty/placeholder turns, isolated neutral emoji/sticker turns,
    or short pure phatic acks/greetings/laughter (e.g. "嗯", "好的", "哈哈", "早安").
    NEVER returns True for turns carrying any state clue or substantive content.
    """
    if not isinstance(text, str):
        return True
    cleaned = _ZERO_WIDTH_RE.sub("", text).strip()
    if not cleaned:
        return True
    if has_state_clue(cleaned):
        return False
    without_placeholders = _PLACEHOLDER_RE.sub(" ", cleaned)
    without_neutral_emoji = _NEUTRAL_EMOJI_RE.sub(" ", without_placeholders)
    parts = [part for part in _SPLIT_PUNCT_RE.split(without_neutral_emoji) if part]
    if not parts:
        return True
    joined_len = sum(len(part) for part in parts)
    if joined_len > 16:
        return False
    if len(parts) == 1:
        single = parts[0].lower()
        if single in _PHATIC_TOKENS or _canonicalize_phatic_token(single) in _PHATIC_TOKENS:
            return True
    # Allow short compound English/Chinese phatic phrases like "got it", "thank you", "嗯嗯 好的".
    merged_en = "".join(parts).lower()
    if merged_en in _PHATIC_TOKENS or _canonicalize_phatic_token(merged_en) in _PHATIC_TOKENS:
        return True
    return all(
        part.lower() in _PHATIC_TOKENS or _canonicalize_phatic_token(part) in _PHATIC_TOKENS
        for part in parts
    )


def dialogue_slice_has_explicit_transition(dialogue_slice: Sequence[dict[str, Any]]) -> bool:
    """True when any turn in the dialogue slice contains an explicit state transition."""
    for item in dialogue_slice:
        if isinstance(item, dict) and has_explicit_state_transition(item.get("text", "")):
            return True
    return False


def dialogue_slice_is_all_phatic(dialogue_slice: Sequence[dict[str, Any]]) -> bool:
    """True when a non-empty dialogue slice consists exclusively of trivial phatic turns."""
    if not dialogue_slice:
        return False
    for item in dialogue_slice:
        text = item.get("text", "") if isinstance(item, dict) else ""
        if not is_trivial_phatic_dialogue(text):
            return False
    return True


def _material_kind_value(item: JournalMaterial) -> str:
    kind = getattr(item, "kind", "")
    return str(getattr(kind, "value", kind))


def _strip_journal_prefix(item: JournalMaterial) -> str:
    text = item.text.strip()
    if _material_kind_value(item) == "conversation" and text.startswith(_JOURNAL_CONVERSATION_PREFIX):
        return text[len(_JOURNAL_CONVERSATION_PREFIX):].strip()
    return text


def _normalize_for_dedup(text: str) -> str:
    cleaned = _ZERO_WIDTH_RE.sub("", text).strip().lower()
    cleaned = _PLACEHOLDER_RE.sub(" ", cleaned)
    cleaned = _NEUTRAL_EMOJI_RE.sub(" ", cleaned)
    parts = [part for part in _SPLIT_PUNCT_RE.split(cleaned) if part]
    if not parts:
        return ""
    return _COLLAPSE_REPEAT_RE.sub(r"\1", " ".join(parts))


def _char_bigrams(text: str) -> frozenset[str]:
    compact = text.replace(" ", "")
    if len(compact) < 2:
        return frozenset((compact,)) if compact else frozenset()
    return frozenset(compact[i:i + 2] for i in range(len(compact) - 1))


def _is_near_duplicate_text(
    norm_a: str,
    grams_a: frozenset[str],
    digits_a: tuple[str, ...],
    norm_b: str,
    grams_b: frozenset[str],
    digits_b: tuple[str, ...],
) -> bool:
    if norm_a == norm_b:
        return True
    if digits_a != digits_b:
        return False
    if len(norm_a) < _NEAR_DUP_MIN_NORMALIZED_CHARS or len(norm_b) < _NEAR_DUP_MIN_NORMALIZED_CHARS:
        return False
    if not grams_a or not grams_b:
        return False
    # Fast length-ratio bound before Jaccard calculation.
    short_len, long_len = (len(grams_a), len(grams_b)) if len(grams_a) <= len(grams_b) else (len(grams_b), len(grams_a))
    if short_len / long_len < _NEAR_DUP_JACCARD_THRESHOLD:
        return False
    overlap = len(grams_a & grams_b)
    union = len(grams_a | grams_b)
    return union > 0 and (overlap / union) >= _NEAR_DUP_JACCARD_THRESHOLD


def _is_low_salience_journal_filler(item: JournalMaterial) -> bool:
    """True for low-salience conversational/unbacked filler items with no state/event value."""
    # Never prune trusted activity, reading, creative, published, or plan evidence.
    if _material_kind_value(item) not in ("conversation", "reflection"):
        return False
    if item.activity is not None:
        return False
    body = _strip_journal_prefix(item)
    if not body or body in _JOURNAL_EMPTY_CONVERSATION_MARKERS:
        return True
    return is_trivial_phatic_dialogue(body)


def prefilter_journal_materials(
    materials: Sequence[JournalMaterial],
) -> tuple[JournalMaterial, ...]:
    """0ms deterministic pre-gate for journal candidates before `needs_selection` / batch LLM.

    - Prunes low-salience phatic conversation fillers (without state clues) and empty
      placeholder lines.
    - Deduplicates exact and near-identical conversation/unbacked items (keeping the
      richer/longer original item while preserving original relative ordering and
      untouched `JournalMaterial` identities).
    - Never drops distinct `ACTION`, `READING`, `CREATIVE_TEXT`, `PUBLISHED_TEXT`, or
      `PLAN` provenance records with distinct `activity` references.
    """
    if not materials:
        return ()
    kept: list[JournalMaterial] = []
    # Exact key -> index in `kept`
    exact_seen: dict[tuple[Any, ...], int] = {}
    # Sliding window of recent conversation entries: (kept_index, norm, bigrams, digits)
    recent_conv: list[tuple[int, str, frozenset[str], tuple[str, ...]]] = []

    for item in materials:
        if _is_low_salience_journal_filler(item):
            continue
        body = _strip_journal_prefix(item)
        norm = _normalize_for_dedup(body)
        kind_value = _material_kind_value(item)
        if kind_value == "conversation" and item.activity is None:
            digits = tuple(_DIGITS_RE.findall(body))
            grams = _char_bigrams(norm)
            exact_key: tuple[Any, ...] = (kind_value, item.local_date, norm, digits)
            prior_index = exact_seen.get(exact_key)
            if prior_index is None and norm:
                for idx, prev_norm, prev_grams, prev_digits in reversed(recent_conv[-_NEAR_DUP_WINDOW:]):
                    if kept[idx].local_date != item.local_date:
                        continue
                    if _is_near_duplicate_text(norm, grams, digits, prev_norm, prev_grams, prev_digits):
                        prior_index = idx
                        break
            if prior_index is not None:
                if len(item.text) > len(kept[prior_index].text):
                    kept[prior_index] = item
                continue
            new_index = len(kept)
            kept.append(item)
            exact_seen[exact_key] = new_index
            if norm:
                recent_conv.append((new_index, norm, grams, digits))
            continue

        # For non-conversation kinds, only deduplicate when provenance (kind, origin,
        # activity, local_date) AND normalized text are identical; distinct activity
        # records are always preserved intact.
        exact_key = (
            kind_value,
            item.origin,
            item.activity,
            item.local_date,
            norm,
        )
        prior_index = exact_seen.get(exact_key)
        if prior_index is not None:
            if len(item.text) > len(kept[prior_index].text):
                kept[prior_index] = item
            continue
        exact_seen[exact_key] = len(kept)
        kept.append(item)

    return tuple(kept)


def _compact_dialogue_slice(dialogue_slice: Sequence[dict[str, Any]], *, max_items: int = 12,
                            max_chars: int = 400) -> list[dict[str, str]]:
    compact: list[dict[str, str]] = []
    for item in dialogue_slice[-max_items:]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        compact.append({
            "speaker": str(item.get("speaker") or "user")[:32],
            "at": str(item.get("at") or "")[:64],
            "text": text[:max_chars],
        })
    return compact


def _compact_previous_state(previous: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(previous, dict) or previous.get("state") == "unavailable":
        return None
    values = previous.get("values") if isinstance(previous.get("values"), dict) else {}
    summary = {}
    for key in ("energy", "sleep", "hunger", "health", "busy", "location"):
        val = values.get(key)
        if val is not None:
            summary[key] = val if isinstance(val, (int, float)) else str(val)[:120]
    mood = values.get("mood")
    if isinstance(mood, dict) and mood.get("description"):
        summary["mood"] = str(mood["description"])[:120]
    elif isinstance(mood, str) and mood.strip():
        summary["mood"] = mood.strip()[:120]
    return summary or None


def _parse_state_delta_json(raw_text: object) -> str | None:
    """Extract strict 'yes' / 'no' from a lightweight LLM JSON response."""
    if not isinstance(raw_text, str):
        return None
    text = raw_text.strip()
    if not text:
        return None
    # Strip optional markdown code fences.
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        parsed = json.loads(text)
    except ValueError:
        match = re.search(r"\{[^{}]*\"state_delta_present\"[^{}]*\}", text)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
        except ValueError:
            return None
    if not isinstance(parsed, dict):
        return None
    value = parsed.get("state_delta_present")
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in STATE_DELTA_CHOICES:
            return lowered
        if lowered in ("true", "1"):
            return "yes"
        if lowered in ("false", "0"):
            return "no"
    return None


async def _run_jev_state_delta_gate(
    app: Any,
    context: Any,
    *,
    request_id: str,
    dialogue_slice: Sequence[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    timeout_seconds: float = JEV_STATE_DELTA_TIMEOUT_SECONDS,
) -> BackgroundGateDecision:
    """Run ~30ms Laya JEV `state_delta_present` check; silently fall back to Tier 1 if unavailable."""
    resolver = getattr(app, "laya_decision_resolver", None)
    if not callable(resolver):
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", "jev_unconfigured")
    try:
        service = resolver(context)
    except Exception as error:
        logger.debug("[CompanionV2] 后台状态预筛 JEV 解析降级 error_type=%s", type(error).__name__)
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", "jev_resolver_failed")
    classify = getattr(service, "classify_state_delta", None) if service is not None else None
    if not callable(classify):
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", "jev_unsupported")
    set_trace = getattr(service, "set_trace", None)
    if callable(set_trace):
        set_trace(event_ref=request_id, source="state_background_gate")
    facts: dict[str, Any] = {
        "scope_kind": "private",
        "dialogue": _compact_dialogue_slice(dialogue_slice),
    }
    prev_summary = _compact_previous_state(previous)
    if prev_summary is not None:
        facts["previous_state"] = prev_summary
    try:
        result = await classify(facts, timeout_seconds=timeout_seconds)
    except Exception as error:
        logger.debug(
            "[CompanionV2] 后台状态预筛 JEV 调用降级回落 Tier1 code=%s",
            getattr(error, "code", type(error).__name__),
        )
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", "jev_failed")
    if not isinstance(result, dict) or result.get("status") != "ok":
        reason = str(result.get("reason") or "jev_skipped") if isinstance(result, dict) else "jev_invalid"
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", reason)
    choice = result.get("state_delta_present")
    if choice == "no":
        return BackgroundGateDecision(
            False, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier2_jev", "background_gate_no_state_delta", choice="no",
        )
    if choice == "yes":
        return BackgroundGateDecision(
            True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier2_jev", "jev_state_delta_present", choice="yes",
        )
    return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_AUTO_JEV, "tier1_fallback", "jev_choice_invalid")


async def _run_routed_llm_state_delta_gate(
    gateway: Any,
    context: Any,
    *,
    task_kind: str,
    request_id: str,
    at: Any,
    dialogue_slice: Sequence[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    timeout_seconds: float = LLM_STATE_DELTA_TIMEOUT_SECONDS,
) -> BackgroundGateDecision:
    """Reuse the Task Model Router for a lightweight JSON-only `state_delta_present` check."""
    router = getattr(gateway, "router", None)
    if router is None or not callable(getattr(router, "selected_route", None)):
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_LLM, "tier1_fallback", "router_unavailable")
    payload: dict[str, Any] = {"dialogue": _compact_dialogue_slice(dialogue_slice)}
    prev_summary = _compact_previous_state(previous)
    if prev_summary is not None:
        payload["previous_state"] = prev_summary
    request = PromptRequest(
        BackgroundPromptTrigger(request_id + ":bg-gate", context.actor.principal, context.scope, at),
        "后台状态预筛助手",
        SealedForegroundContext(
            (PromptMaterial("role.state", "state_delta_dialogue_slice", encode(payload)),),
            (),
            (),
        ),
        _LLM_STATE_DELTA_INSTRUCTION,
        context.role_binding,
        output_format="role_state",
        response_format="json_object",
    )
    try:
        _provider_id, model_override, providers = router.selected_route(context, task_kind, request, at=at)
    except Exception as error:
        logger.debug(
            "[CompanionV2] 后台状态预筛轻量 LLM 路由降级 code=%s",
            getattr(error, "code", type(error).__name__),
        )
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_LLM, "tier1_fallback", "llm_route_unavailable")
    from companion_v2.model_gateway.aux_dispatch import (
        adapt_aux_llm_timeout,
        build_live_aux_fence,
        prefer_fast_non_thinking_providers,
        resolve_aux_reasoning_policy,
    )
    if not providers:
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_LLM, "tier1_fallback", "llm_no_provider")
    effective_reasoning_policy = resolve_aux_reasoning_policy(
        router,
        context,
        task_kind,
        selected_provider_id=_provider_id,
        at=at,
    )
    ordered = prefer_fast_non_thinking_providers(
        providers,
        primary_model=model_override,
        reasoning_policy=effective_reasoning_policy,
    )
    provider, cand_model = ordered[0]
    max_output = min(
        LLM_STATE_DELTA_MAX_OUTPUT_TOKENS,
        int(getattr(provider, "maximum_output_tokens", LLM_STATE_DELTA_MAX_OUTPUT_TOKENS) or LLM_STATE_DELTA_MAX_OUTPUT_TOKENS),
    )
    live_fence = build_live_aux_fence(
        runtime=getattr(gateway, "runtime", None),
        tasks=getattr(gateway, "tasks", None),
    )
    envelope = ModelEnvelope(
        request,
        "判断这组最新私聊是否需要更新角色状态。",
        max(16, max_output),
        digest([task_kind, request_id, "background-gate"]),
        model_override=cand_model if cand_model != getattr(provider, "model", "") else "",
        provider_capabilities=getattr(provider, "capabilities", ()),
        before_dispatch=live_fence,
        reasoning_policy=effective_reasoning_policy,
    )
    effective_timeout = adapt_aux_llm_timeout(
        timeout_seconds,
        provider,
        model_name=cand_model or getattr(provider, "model", ""),
        thinking_floor=25.0,
    )
    try:
        response = await asyncio.wait_for(provider.generate(envelope), timeout=effective_timeout)
    except Exception as error:
        logger.debug(
            "[CompanionV2] 后台状态预筛轻量 LLM 调用降级 error_type=%s",
            type(error).__name__,
        )
        return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_LLM, "tier1_fallback", "llm_call_failed")
    draft = getattr(response, "draft", None)
    text = getattr(draft, "text", None) if draft is not None else None
    choice = _parse_state_delta_json(text)
    if choice == "no":
        return BackgroundGateDecision(
            False, BACKGROUND_GATE_ENGINE_LLM, "tier2_llm", "background_gate_no_state_delta", choice="no",
        )
    if choice == "yes":
        return BackgroundGateDecision(
            True, BACKGROUND_GATE_ENGINE_LLM, "tier2_llm", "llm_state_delta_present", choice="yes",
        )
    return BackgroundGateDecision(True, BACKGROUND_GATE_ENGINE_LLM, "tier1_fallback", "llm_parse_failed")


async def evaluate_state_maintenance_gate(
    *,
    app: Any,
    gateway: Any,
    context: Any,
    engine: object,
    task_kind: str,
    request_id: str,
    at: Any,
    dialogue_slice: Sequence[dict[str, Any]],
    previous: dict[str, Any] | None = None,
    state_delta: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
) -> BackgroundGateDecision:
    """Evaluate semantic-first pre-gate before a full `role.state.maintain` LLM round.

    Priority order:
    1. Empty dialogue slice -> pass through (never blocks non-dialogue triggers).
    2. Prepared `<pc_meta>` / lease `state_delta["needs_maintain"]` boolean ->
       strictly authoritative before any regex scan.
    3. Prepared Laya `turn_intent_bundle` emotional/distress signals -> run.
    4. All-phatic dialogue slice (without explicit transitions) -> skip at 0ms.
    5. Available async Laya JEV (`auto_jev`) or routed light LLM (`llm`)
       `state_delta_present` verdict -> strictly precedes `STATE_TRANSITION_RE`.
    6. Offline regex fallback (`STATE_TRANSITION_RE`) only when Laya / LLM is
       unavailable, failed, or configured as `rules_only`.
    """
    resolved_engine = normalize_gate_engine(engine)
    if not dialogue_slice:
        return BackgroundGateDecision(True, resolved_engine, "tier1", "no_dialogue_slice")

    if isinstance(state_delta, Mapping):
        needs = state_delta.get("needs_maintain")
        if type(needs) is bool:
            if not needs:
                return BackgroundGateDecision(
                    False, resolved_engine, "trailing_meta", "state_delta_false", choice="no",
                )
            return BackgroundGateDecision(
                True, resolved_engine, "trailing_meta", "state_delta_true", choice="yes",
            )

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle:
        if (bundle.has_head("turn_posture") and bundle.turn_posture in {"distressed", "hostile"}) or (
            bundle.has_head("turn_tone") and bundle.turn_tone in {"stressed", "upset"}
        ):
            return BackgroundGateDecision(
                True, resolved_engine, "laya_bundle", "laya_bundle_state_signal", choice="yes",
            )

    if dialogue_slice_is_all_phatic(dialogue_slice) and not dialogue_slice_has_explicit_transition(dialogue_slice):
        return BackgroundGateDecision(False, resolved_engine, "tier1", "background_gate_phatic_only", choice="no")

    if resolved_engine == BACKGROUND_GATE_ENGINE_AUTO_JEV:
        decision = await _run_jev_state_delta_gate(
            app, context, request_id=request_id, dialogue_slice=dialogue_slice, previous=previous,
        )
        if decision.tier == "tier2_jev":
            return decision
        if dialogue_slice_has_explicit_transition(dialogue_slice):
            return BackgroundGateDecision(True, resolved_engine, "tier1", "explicit_state_transition")
        return decision

    if resolved_engine == BACKGROUND_GATE_ENGINE_LLM:
        decision = await _run_routed_llm_state_delta_gate(
            gateway, context, task_kind=task_kind, request_id=request_id, at=at,
            dialogue_slice=dialogue_slice, previous=previous,
        )
        if decision.tier == "tier2_llm":
            return decision
        if dialogue_slice_has_explicit_transition(dialogue_slice):
            return BackgroundGateDecision(True, resolved_engine, "tier1", "explicit_state_transition")
        return decision

    if dialogue_slice_has_explicit_transition(dialogue_slice):
        return BackgroundGateDecision(True, resolved_engine, "tier1", "explicit_state_transition")
    return BackgroundGateDecision(True, resolved_engine, "tier1", "rules_only_pass")


@dataclass(frozen=True)
class StateMaintainGateDecision:
    should_run: bool
    reason: str
    source: str
    mood_shift: str = ""
    activity: str = ""


def _bounded_str(value: Any, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def evaluate_state_maintain_gate(
    *,
    text: str = "",
    state_delta: Mapping[str, Any] | None = None,
    laya_state_delta: str | None = None,
    turn_intent_bundle: Any = None,
    force: bool = False,
    include_clues: bool = True,
) -> StateMaintainGateDecision:
    """Decide whether a turn warrants scheduling ``role.state.maintain``.

    Priority:
    1. ``force=True`` -> run immediately.
    2. Authoritative ``state_delta["needs_maintain"]`` boolean from trailing
       ``<pc_meta>`` -> strictly trusted over any regex clue/transition match.
    3. Available Laya semantic signals (``laya_state_delta`` ``"yes"``/``"no"``
       or ``turn_intent_bundle`` posture/tone) -> evaluated BEFORE
       ``STATE_TRANSITION_RE``.
    4. Fallback regex scan (``STATE_TRANSITION_RE``, then optional tightened
       ``STATE_CLUE_RE``) only when semantic signals are absent.
    """
    if force:
        return StateMaintainGateDecision(True, "force", "force")

    if isinstance(state_delta, Mapping):
        needs = state_delta.get("needs_maintain")
        mood_shift = _bounded_str(state_delta.get("mood_shift"))
        activity = _bounded_str(state_delta.get("activity"))
        if type(needs) is bool:
            if not needs:
                return StateMaintainGateDecision(
                    should_run=False,
                    reason="state_delta_false",
                    source="trailing_meta",
                )
            return StateMaintainGateDecision(
                should_run=True,
                reason="state_delta_true",
                source="trailing_meta",
                mood_shift=mood_shift,
                activity=activity,
            )

    if isinstance(laya_state_delta, str):
        normalized_delta = laya_state_delta.strip().lower()
        if normalized_delta == "no":
            return StateMaintainGateDecision(False, "laya_state_delta_no", "laya_state_delta")
        if normalized_delta == "yes":
            return StateMaintainGateDecision(True, "laya_state_delta_yes", "laya_state_delta")

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    is_playful = False
    if bundle is not None and bundle.is_laya_bundle:
        has_posture = bundle.has_head("turn_posture")
        has_tone = bundle.has_head("turn_tone")
        if (has_posture and bundle.turn_posture in {"distressed", "hostile"}) or (
            has_tone and bundle.turn_tone in {"stressed", "upset"}
        ):
            return StateMaintainGateDecision(True, "laya_turn_posture_signal", "laya_bundle")
        if has_posture and bundle.turn_posture == "playful":
            is_playful = True

    if isinstance(text, str) and text.strip():
        if CONCRETE_STATE_TRANSITION_RE.search(text):
            return StateMaintainGateDecision(True, "state_transition_re", "heuristic")
        if is_playful:
            return StateMaintainGateDecision(False, "laya_turn_posture_playful", "laya_bundle")
        if has_explicit_state_transition(text):
            return StateMaintainGateDecision(True, "state_transition_re", "heuristic")
        if include_clues and has_state_clue(text):
            return StateMaintainGateDecision(True, "state_clue_re", "heuristic")

    if is_playful:
        return StateMaintainGateDecision(False, "laya_turn_posture_playful", "laya_bundle")

    return StateMaintainGateDecision(False, "no_signal", "heuristic")


def should_run_state_maintain(
    *,
    text: str = "",
    state_delta: Mapping[str, Any] | None = None,
    laya_state_delta: str | None = None,
    turn_intent_bundle: Any = None,
    force: bool = False,
    include_clues: bool = True,
) -> bool:
    """Boolean convenience wrapper around :func:`evaluate_state_maintain_gate`."""
    return evaluate_state_maintain_gate(
        text=text,
        state_delta=state_delta,
        laya_state_delta=laya_state_delta,
        turn_intent_bundle=turn_intent_bundle,
        force=force,
        include_clues=include_clues,
    ).should_run
