"""Passive chat anti-monotony streak detector and posture-aware cadence cue composer.

This module is pure and deterministic (0ms, zero I/O, zero model calls). It
inspects the last 3-5 sent assistant turns in passive private or group chat for
four repetitive patterns:

* ``trailing_q_streak``: last 2+ consecutive assistant replies ended with ``?`` / ``？``;
* ``gang_opener_streak``: recent replies repeatedly opened with ``刚`` / ``刚才`` / ``刚刚``;
* ``service_closer_hit``: cliché customer-service closer phrasing
  (``还有什么可以帮``, ``随时告诉我``, ``希望这能帮到你``, etc.);
* ``essay_drift``: sustained essay-length replies during short casual user turns.

KV-cache invariant:
* Healthy turns return ``None`` (zero extra tokens injected, zero external calls).
* Triggered turns return one crisp single-line cue intended ONLY for per-turn
  user-side context (``extra_user_content_parts``), never ``system_prompt``.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import unicodedata

from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.humanized_expression import (
    DEFAULT_REPLY_LENGTH_PREFERENCE,
    REPLY_LENGTH_PREFERENCES,
    resolve_reply_length_policy,
)
from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.conversation.voice_reply import strip_voice_markup
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle


ENGINES = frozenset({"auto_jev", "llm", "rules_only"})
DEFAULT_ENGINE = "auto_jev"
POSTURES = frozenset({"casual_banter", "emotional_comfort", "practical_task", "brief_ack"})

DEFAULTS = {
    "passive_cadence_enabled": True,
    "passive_cadence_engine": DEFAULT_ENGINE,
    "passive_cadence_opener_diversity_enabled": False,
}

INSPECT_ASSISTANT_TURNS = 5
TRAILING_Q_MIN_STREAK = 2
GANG_OPENER_MIN_HITS = 2
OPENER_PREFIX_WINDOW = 4
OPENER_PREFIX_MIN_HITS = 2
ESSAY_ASSISTANT_MIN_CHARS = 180
ESSAY_ASSISTANT_LATEST_MIN_CHARS = 160
ESSAY_COMFORT_EXTREME_CHARS = 320
SHORT_USER_MAX_CHARS = 36
RECENT_USER_CASUAL_MAX_AVG_CHARS = 55

_MEDIA_PLACEHOLDER_RE = re.compile(
    r"(?:\[(?:图片|表情|语音|音频|视频|文件|合并转发|引用消息|分享卡片)[^\]]*\])"
    r"|(?:【(?:图片|表情|语音|音频|视频|文件|合并转发|引用消息|分享卡片)[^】]*】)"
)
_LEADING_DECOR_RE = re.compile(r"""^[\s"'“”‘’「」『』（）()【】《》<>~～·•\-—…]+""")
_GANG_OPENER_RE = re.compile(
    r"^(?:(?:嗯+|诶|欸|哎|唉|哈+|哦|啊)[,，、!！\s]{1,3})?"
    r"(?:我)?(?:刚刚|刚才|刚(?![强毅硬烈性健猛正直柔果愎]))"
)
_SERVICE_CLOSER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("还有什么可以帮", re.compile(r"还有什么(?:可以|能|需要)帮")),
    ("有什么可以帮", re.compile(r"(?:还|若|如果)有什么(?:可以|能|需要)帮")),
    ("随时告诉我", re.compile(r"随时(?:告诉我|联系我|找我|可以找我|向我提问|问我)")),
    ("希望这能帮到你", re.compile(r"希望(?:这|这些|上面|以上)?能帮(?:到你|上你|上忙)|希望对你有帮助")),
    ("如果需要进一步", re.compile(r"如果(?:你|您)?需要进一步|如有(?:其他|任何)(?:问题|疑问|需要)")),
    ("请随时提问", re.compile(r"请随时(?:提问|告知|联系|发问)")),
    ("很高兴为您服务", re.compile(r"很高兴为您服务|祝您(?:生活|工作|今天)愉快")),
)
# Pure syntax/structural practical detector (zero hardcoded Chinese NLP keyword lists).
# Semantic posture classification is handled upstream by Laya ``TurnIntentBundle`` / JEV.
_STRUCTURAL_PRACTICAL_RE = re.compile(
    r"```|https?://|www\.|Traceback\s*\(most recent call last\)|"
    r'File\s+"[^"]+",\s+line\s+\d+|'
    r"\b[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\s*:|"
    r"(?:^|\s)--[a-z][a-z0-9-]{1,30}\b|"
    r"\b[A-Z]{2,}(?:[0-9/_.-]+[A-Z0-9]+)?\b",
)
_URL_OR_CODE_RE = re.compile(r"```|https?://|www\.", re.IGNORECASE)
_ASCII_TECH_TOKEN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_.-]{2,}\b")
_TRAILING_NON_CORE_CHARS = frozenset(" \t\r\n\"'”’」』）)】》>~～·•!！。.,，;；:：…—-")

LLM_POSTURE_SYSTEM_PROMPT = (
    "你是轻量对话姿态分类器。根据用户最新发言与近几轮简略上下文，"
    "将当前这一轮归类为以下四个标签之一：\n"
    "- casual_banter：轻松闲聊、开玩笑、日常随口分享，适合简短自然接话\n"
    "- emotional_comfort：倾诉低落、疲惫、焦虑、委屈或寻求情绪安慰与陪伴\n"
    "- practical_task：明确提问、技术排错、代码、步骤、分析、总结、写作或具体办事需求\n"
    "- brief_ack：简短应声、哈哈附和、表情回应或确认（如“嗯”“哈哈”“好的”）\n"
    '只输出单行 JSON，不要任何解释：{"posture":"casual_banter"}'
)


@dataclass(frozen=True)
class PassiveCadenceSettings:
    """Validated role-shared settings for passive chat anti-monotony guard."""

    enabled: bool = True
    engine: str = DEFAULT_ENGINE
    reply_length_preference: str = DEFAULT_REPLY_LENGTH_PREFERENCE
    opener_diversity_enabled: bool = False

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ConfigurationError(
                "reply_configuration_invalid",
                "passive cadence enabled must be boolean",
            )
        if type(self.opener_diversity_enabled) is not bool:
            raise ConfigurationError(
                "reply_configuration_invalid",
                "passive cadence opener diversity switch must be boolean",
            )
        if type(self.engine) is not str or self.engine not in ENGINES:
            raise ConfigurationError(
                "reply_configuration_invalid",
                "passive cadence engine must be auto_jev, llm, or rules_only",
            )
        if type(self.reply_length_preference) is not str or self.reply_length_preference not in REPLY_LENGTH_PREFERENCES:
            raise ConfigurationError(
                "reply_configuration_invalid",
                "reply_length_preference must be compact_chat, concise, balanced, detailed, or custom",
            )

    @classmethod
    def from_values(cls, values=None) -> "PassiveCadenceSettings":
        values = values or {}
        return cls(
            enabled=values.get("passive_cadence_enabled", DEFAULTS["passive_cadence_enabled"]),
            engine=values.get("passive_cadence_engine", DEFAULTS["passive_cadence_engine"]),
            reply_length_preference=values.get("reply_length_preference", DEFAULT_REPLY_LENGTH_PREFERENCE),
            opener_diversity_enabled=values.get(
                "passive_cadence_opener_diversity_enabled",
                DEFAULTS["passive_cadence_opener_diversity_enabled"],
            ),
        )


def validate(values):
    """Read-side validation hook used by ``reply_settings.validate``."""
    PassiveCadenceSettings.from_values(values)
    return values


def visible_text(raw) -> str:
    """Strip internal protocol tags, voice tags, and media placeholders."""
    if not isinstance(raw, str) or not raw:
        return ""
    cleaned = strip_voice_markup(strip_internal_expression_protocol(raw))
    cleaned = _MEDIA_PLACEHOLDER_RE.sub("", cleaned)
    return cleaned.strip()


def visible_char_count(text: str) -> int:
    """Count visible non-whitespace characters."""
    return sum(1 for ch in text if not ch.isspace())


def ends_with_question(raw: str) -> bool:
    """True when the reply's visible prose ends with ``?`` or ``？``."""
    text = visible_text(raw)
    if not text:
        return False
    index = len(text) - 1
    while index >= 0:
        ch = text[index]
        if ch in ("?", "？"):
            return True
        cat = unicodedata.category(ch)
        if ch in _TRAILING_NON_CORE_CHARS or cat in ("So", "Sk", "Cf", "Mn", "Zs"):
            index -= 1
            continue
        return False
    return False


_OPENER_PAUSE_CHARS = frozenset("，,、！!？?…—-。~～ \t:：;；")


def extract_structural_opener_prefix(raw: str) -> str:
    """Extract a wordlist-free structural leading discourse opener (1-3 chars)."""
    text = visible_text(raw)
    if not text:
        return ""
    stripped = _LEADING_DECOR_RE.sub("", text).strip()
    if not stripped:
        return ""
    first_line = stripped.splitlines()[0].strip()
    if not first_line:
        return ""
    # If a short discourse marker precedes a pause within 1..3 chars (e.g. "哼，...", "不过，..."),
    # use that exact opener unit; otherwise take the leading 2 non-punctuation characters.
    for idx, ch in enumerate(first_line[:4]):
        if ch in _OPENER_PAUSE_CHARS:
            token = first_line[:idx].strip()
            return token if 1 <= len(token) <= 3 and any(c.isalpha() for c in token) else ""
    chars: list[str] = []
    for ch in first_line:
        if ch in _OPENER_PAUSE_CHARS or not ch.isalpha():
            break
        chars.append(ch)
        if len(chars) >= 2:
            break
    token = "".join(chars)
    return token if len(token) >= 2 else ""


def extract_two_bubble_skeleton(raw: str) -> tuple[str, str] | None:
    """Extract leading opener pair across multi-bubble replies (zero wordlists)."""
    text = visible_text(raw)
    if not text:
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    first = extract_structural_opener_prefix(lines[0])
    second = extract_structural_opener_prefix(lines[1])
    if first and second:
        return (first, second)
    return None


def opens_with_gang(raw: str) -> bool:
    """True when the reply opens with ``刚`` / ``刚才`` / ``刚刚`` (excl. static adjectives)."""
    text = visible_text(raw)
    if not text:
        return False
    stripped = _LEADING_DECOR_RE.sub("", text)
    if not stripped:
        return False
    return _GANG_OPENER_RE.match(stripped) is not None


def matched_service_closers(raw: str) -> tuple[str, ...]:
    """Return canonical cliché customer-service closer labels hit in ``raw``."""
    text = visible_text(raw)
    if not text:
        return ()
    # Inspect the full reply for short replies or the tail window for long ones.
    window = text[-240:] if len(text) > 240 else text
    hits = [label for label, pattern in _SERVICE_CLOSER_PATTERNS if pattern.search(window)]
    return tuple(hits)


def _posture_from_turn_bundle(turn_intent_bundle) -> str | None:
    """Map Laya ``TurnIntentBundle`` posture/tone heads to passive-cadence posture."""
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is None or not bundle.is_laya_bundle:
        return None
    if bundle.has_head("turn_posture"):
        posture = str(bundle.turn_posture or "").strip().lower()
        if posture == "serious":
            return "practical_task"
        if posture == "distressed":
            return "emotional_comfort"
        if posture in ("playful", "casual"):
            return "casual_banter"
    if bundle.has_head("turn_tone"):
        tone = str(bundle.turn_tone or "").strip().lower()
        if tone in ("sad", "anxious", "vulnerable", "distressed"):
            return "emotional_comfort"
    return None


def looks_like_practical_request(raw: str, *, turn_intent_bundle=None) -> bool:
    """Prefer Laya ``TurnIntentBundle`` posture; offline fallback uses pure syntax features."""
    bundle_posture = _posture_from_turn_bundle(turn_intent_bundle)
    if bundle_posture is not None:
        return bundle_posture == "practical_task"
    text = visible_text(raw)
    if not text:
        return False
    if _URL_OR_CODE_RE.search(text):
        return True
    if _STRUCTURAL_PRACTICAL_RE.search(text) is not None:
        return True
    # Pure syntax offline heuristic: substantive question containing an ASCII identifier token.
    return ends_with_question(text) and len(text) >= 6 and _ASCII_TECH_TOKEN_RE.search(text) is not None


@dataclass(frozen=True)
class CadenceSignals:
    """Deterministic Tier 1 inspection summary over the recent passive history."""

    inspected_assistant_turns: int
    trailing_q_streak: int
    trailing_q_triggered: bool
    gang_opener_hits: int
    gang_opener_triggered: bool
    service_closer_hits: tuple[str, ...]
    service_closer_triggered: bool
    essay_drift_candidate: bool
    essay_drift_triggered: bool
    looks_practical_by_rules: bool
    recent_assistant_avg_chars: int
    latest_assistant_chars: int
    current_user_chars: int
    essay_comfort_extreme_chars: int = ESSAY_COMFORT_EXTREME_CHARS
    repeated_opener_prefix_token: str = ""
    repeated_opener_prefix_hits: int = 0
    repeated_opener_prefix_triggered: bool = False
    user_echo_opener_hits: int = 0
    user_echo_opener_triggered: bool = False

    @property
    def any_rule_triggered(self) -> bool:
        return (
            self.trailing_q_triggered
            or self.gang_opener_triggered
            or self.service_closer_triggered
            or self.essay_drift_triggered
            or self.repeated_opener_prefix_triggered
            or self.user_echo_opener_triggered
        )

    @property
    def needs_posture_check(self) -> bool:
        """True only when a monotony streak or essay-drift candidate is present."""
        return self.any_rule_triggered or self.essay_drift_candidate

    @property
    def reasons(self) -> tuple[str, ...]:
        items: list[str] = []
        if self.trailing_q_triggered:
            items.append("trailing_q_streak")
        if self.gang_opener_triggered:
            items.append("gang_opener_streak")
        if self.service_closer_triggered:
            items.append("service_closer_hit")
        if self.essay_drift_triggered:
            items.append("essay_drift")
        if self.repeated_opener_prefix_triggered:
            items.append("repeated_opener_prefix")
        if self.user_echo_opener_triggered:
            items.append("user_echo_opener")
        return tuple(items)

    def effective_reasons(self, posture: str | None = None) -> tuple[str, ...]:
        """Return active monotony reasons after applying an optional Tier 2 posture tag."""
        items: list[str] = []
        if self.trailing_q_triggered:
            items.append("trailing_q_streak")
        if self.gang_opener_triggered:
            items.append("gang_opener_streak")
        if self.service_closer_triggered:
            items.append("service_closer_hit")
        if self.repeated_opener_prefix_triggered:
            items.append("repeated_opener_prefix")
        if self.user_echo_opener_triggered:
            items.append("user_echo_opener")
        if posture == "practical_task":
            # Never shorten genuine practical/technical answers.
            pass
        elif posture == "emotional_comfort":
            # Keep emotional comfort unhurried unless replies drifted into extreme walls of text.
            if self.essay_drift_candidate and self.latest_assistant_chars >= self.essay_comfort_extreme_chars:
                items.append("essay_drift")
        elif posture in ("casual_banter", "brief_ack"):
            if self.essay_drift_candidate:
                items.append("essay_drift")
        else:
            if self.essay_drift_triggered:
                items.append("essay_drift")
        return tuple(items)


def _strip_echo_punct(text: str) -> str:
    return "".join(ch for ch in text if ch.isalnum())


def detect_user_echo_opener(assistant_text: str, user_text: str) -> float:
    """0ms char-level overlap ratio detecting parrot-like echoing of user's opening words."""
    a_vis = visible_text(assistant_text)
    u_vis = visible_text(user_text)
    if not a_vis or not u_vis:
        return 0.0
    # Inspect the assistant's leading clause (before first strong pause or <= 24 chars);
    # guard punctuation-only replies such as "……" / "..." / "~~~" so splitlines() never crashes.
    stripped_a = _LEADING_DECOR_RE.sub("", a_vis).strip()
    if not stripped_a:
        return 0.0
    a_lead = stripped_a.splitlines()[0]
    for sep in ("。", "！", "？", "!", "?", "，", ",", "；", ";"):
        pos = a_lead.find(sep)
        if 3 <= pos <= 28:
            a_lead = a_lead[:pos]
            break
    a_norm = _strip_echo_punct(a_lead[:24]).casefold()
    u_norm = _strip_echo_punct(u_vis[:36]).casefold()
    if len(a_norm) < 4 or len(u_norm) < 4:
        return 0.0
    # Exact substring containment of >=4-char user phrase in assistant opening
    if len(u_norm) >= 4 and u_norm[: min(len(u_norm), 12)] in a_norm:
        return 1.0
    # Character bigram containment on the opening window
    a_bg = {a_norm[i:i + 2] for i in range(len(a_norm) - 1)}
    u_bg = {u_norm[i:i + 2] for i in range(len(u_norm) - 1)}
    if not a_bg or not u_bg:
        return 0.0
    overlap = len(a_bg & u_bg) / float(min(len(a_bg), len(u_bg)))
    return round(overlap, 4)


TOOL_ORAL_RETELLING_HEADER = "【工具结果口语化转述】"
_SEARCH_FETCH_TOOL_MARKERS = ("search", "fetch", "browse", "wiki", "weather", "news", "lookup", "query")


def build_tool_oral_retelling_cue(
    *,
    tool_names=(),
    posture: str = "casual_banter",
) -> str:
    """Build concise Zone C oral-retelling hint when search/fetch tools ran in chat posture (0 KV drift)."""
    names = [str(n or "").strip().lower() for n in (tool_names or ()) if str(n or "").strip()]
    if not names:
        return ""
    if not any(any(marker in name for marker in _SEARCH_FETCH_TOOL_MARKERS) for name in names):
        return ""
    if str(posture or "").strip().lower() == "practical_task":
        return ""
    return (
        f"{TOOL_ORAL_RETELLING_HEADER}"
        "把刚查到的信息消化成自然口语聊出来，直接挑重点说给对方听，"
        "别照搬网页标题列表、Markdown 报告或百科腔；若没查到确切结论就坦诚说不清楚或没搜到，别硬编。"
    )


def detect_passive_cadence_streaks(
    recent_assistant_turns,
    *,
    current_user_text: str = "",
    recent_user_turns=(),
    dialogue_view=(),
    window: int = INSPECT_ASSISTANT_TURNS,
    reply_length_preference: str = DEFAULT_REPLY_LENGTH_PREFERENCE,
    turn_intent_bundle=None,
    opener_diversity_enabled: bool = False,
) -> CadenceSignals:
    """Inspect the last 3-5 sent assistant turns in 0ms for monotony streaks."""
    length_spec = resolve_reply_length_policy(reply_length_preference).spec()
    cap = max(1, min(int(window), INSPECT_ASSISTANT_TURNS))
    assistant_clean = [
        text for item in (recent_assistant_turns or ())
        if (text := visible_text(item))
    ][-cap:]
    user_clean = [
        text for item in (recent_user_turns or ())
        if (text := visible_text(item))
    ][-cap:]
    current_clean = visible_text(current_user_text)
    current_user_chars = visible_char_count(current_clean)
    looks_practical = looks_like_practical_request(current_clean, turn_intent_bundle=turn_intent_bundle)

    if not assistant_clean:
        return CadenceSignals(
            inspected_assistant_turns=0,
            trailing_q_streak=0,
            trailing_q_triggered=False,
            gang_opener_hits=0,
            gang_opener_triggered=False,
            service_closer_hits=(),
            service_closer_triggered=False,
            essay_drift_candidate=False,
            essay_drift_triggered=False,
            looks_practical_by_rules=looks_practical,
            recent_assistant_avg_chars=0,
            latest_assistant_chars=0,
            current_user_chars=current_user_chars,
        )

    # 1. Trailing question streak: last 2+ consecutive assistant replies ended with ? / ？
    trailing_q_streak = 0
    for reply in reversed(assistant_clean):
        if ends_with_question(reply):
            trailing_q_streak += 1
        else:
            break
    trailing_q_triggered = trailing_q_streak >= TRAILING_Q_MIN_STREAK

    # 2. Repeated "刚/刚才/刚刚" opener across recent 3-5 turns (active in latest 2 turns)
    gang_flags = [opens_with_gang(reply) for reply in assistant_clean]
    gang_opener_hits = sum(1 for flag in gang_flags if flag)
    gang_recent_active = any(gang_flags[-2:])
    gang_opener_triggered = gang_opener_hits >= GANG_OPENER_MIN_HITS and gang_recent_active

    # 3. Cliché customer-service closer hits (latest turn hit, or 2+ hits in window)
    closer_per_turn = [matched_service_closers(reply) for reply in assistant_clean]
    closer_turn_count = sum(1 for hits in closer_per_turn if hits)
    latest_closer_hits = closer_per_turn[-1]
    all_closer_hits = tuple(dict.fromkeys(label for hits in closer_per_turn for label in hits))
    service_closer_triggered = bool(latest_closer_hits) or closer_turn_count >= 2

    # 4. Sustained essay-length drift during short casual user turns
    # Thresholds dynamically follow reply_length_preference (compact_chat=55, concise=90, balanced=180, detailed=360).
    essay_min_chars = length_spec.essay_assistant_min_chars
    essay_latest_min_chars = length_spec.essay_assistant_latest_min_chars
    lengths = [visible_char_count(reply) for reply in assistant_clean]
    latest_chars = lengths[-1]
    tail_for_avg = lengths[-3:]
    avg_chars = round(sum(tail_for_avg) / len(tail_for_avg))
    sustained_essay = False
    if length_spec.single_turn_casual_trigger and lengths[-1] > essay_min_chars:
        sustained_essay = True
    elif len(lengths) >= 2 and lengths[-1] >= essay_min_chars and lengths[-2] >= essay_min_chars:
        sustained_essay = True
    elif (
        len(lengths) >= 3
        and lengths[-1] >= essay_latest_min_chars
        and avg_chars >= essay_min_chars
        and sum(1 for size in lengths[-3:] if size >= essay_min_chars) >= 2
    ):
        sustained_essay = True

    recent_user_lengths = [visible_char_count(msg) for msg in user_clean[-3:]]
    recent_user_casual = (
        not recent_user_lengths
        or (sum(recent_user_lengths) / len(recent_user_lengths)) <= RECENT_USER_CASUAL_MAX_AVG_CHARS
    )
    short_current_user = (
        1 <= current_user_chars <= SHORT_USER_MAX_CHARS
        and "\n" not in current_clean
        and not _URL_OR_CODE_RE.search(current_clean)
    )
    essay_drift_candidate = sustained_essay and short_current_user and recent_user_casual
    essay_drift_triggered = essay_drift_candidate and not looks_practical

    # 5. Purely structural self-prefix & 2-bubble skeleton anti-repeat (0 wordlists).
    repeated_opener_prefix_token = ""
    repeated_opener_prefix_hits = 0
    repeated_opener_prefix_triggered = False
    if opener_diversity_enabled and len(assistant_clean) >= OPENER_PREFIX_MIN_HITS:
        recent_slice = assistant_clean[-OPENER_PREFIX_WINDOW:]
        prefixes = [extract_structural_opener_prefix(reply) for reply in recent_slice]
        latest_prefix = prefixes[-1]
        if latest_prefix:
            hits = sum(1 for tok in prefixes if tok == latest_prefix)
            if hits >= OPENER_PREFIX_MIN_HITS:
                repeated_opener_prefix_token = latest_prefix
                repeated_opener_prefix_hits = hits
                repeated_opener_prefix_triggered = True
        if not repeated_opener_prefix_triggered:
            skeletons = [extract_two_bubble_skeleton(reply) for reply in recent_slice]
            latest_skeleton = skeletons[-1]
            if latest_skeleton is not None:
                sk_hits = sum(1 for sk in skeletons if sk == latest_skeleton)
                if sk_hits >= OPENER_PREFIX_MIN_HITS:
                    repeated_opener_prefix_token = f"{latest_skeleton[0]}…/{latest_skeleton[1]}…"
                    repeated_opener_prefix_hits = sk_hits
                    repeated_opener_prefix_triggered = True

    # 6. 0ms char-level repetitive user-echo opener detection using true adjacent
    # (user -> assistant) pairs from dialogue_view so trailing current-turn user
    # inputs or group interjections never cause off-by-one misalignment.
    user_echo_opener_hits = 0
    paired_turns: list[tuple[str, str]] = []
    if dialogue_view:
        clean_view: list[tuple[str, str]] = []
        for item in dialogue_view:
            role_val = ""
            raw_txt = ""
            if isinstance(item, dict):
                role_val = str(item.get("role") or "")
                raw_txt = str(item.get("text") if item.get("text") is not None else item.get("content") or "")
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                role_val = str(item[0] or "")
                raw_txt = str(item[1] or "")
            if role_val in ("user", "assistant"):
                vis = visible_text(raw_txt)
                if vis:
                    clean_view.append((role_val, vis))
        for idx in range(1, len(clean_view)):
            prev_role, prev_text = clean_view[idx - 1]
            cur_role, cur_text = clean_view[idx]
            if prev_role == "user" and cur_role == "assistant":
                paired_turns.append((cur_text, prev_text))
        paired_turns = paired_turns[-3:]
    elif user_clean and len(assistant_clean) >= 2:
        aligned_users = list(user_clean)
        if current_clean and aligned_users and aligned_users[-1] == current_clean and len(aligned_users) > len(assistant_clean):
            aligned_users = aligned_users[:-1]
        if len(aligned_users) == len(assistant_clean):
            pair_count = min(len(assistant_clean), 3)
            paired_turns = list(zip(assistant_clean[-pair_count:], aligned_users[-pair_count:]))
    for a_msg, u_msg in paired_turns:
        if detect_user_echo_opener(a_msg, u_msg) >= 0.65:
            user_echo_opener_hits += 1
    user_echo_opener_triggered = user_echo_opener_hits >= 2

    return CadenceSignals(
        inspected_assistant_turns=len(assistant_clean),
        trailing_q_streak=trailing_q_streak,
        trailing_q_triggered=trailing_q_triggered,
        gang_opener_hits=gang_opener_hits,
        gang_opener_triggered=gang_opener_triggered,
        service_closer_hits=all_closer_hits if service_closer_triggered else (),
        service_closer_triggered=service_closer_triggered,
        essay_drift_candidate=essay_drift_candidate,
        essay_drift_triggered=essay_drift_triggered,
        looks_practical_by_rules=looks_practical,
        recent_assistant_avg_chars=avg_chars,
        latest_assistant_chars=latest_chars,
        current_user_chars=current_user_chars,
        essay_comfort_extreme_chars=length_spec.essay_comfort_extreme_chars,
        repeated_opener_prefix_token=repeated_opener_prefix_token,
        repeated_opener_prefix_hits=repeated_opener_prefix_hits,
        repeated_opener_prefix_triggered=repeated_opener_prefix_triggered,
        user_echo_opener_hits=user_echo_opener_hits,
        user_echo_opener_triggered=user_echo_opener_triggered,
    )


def compose_cadence_cue(signals: CadenceSignals, *, posture: str | None = None) -> str | None:
    """Return one crisp single-line user-side cue when triggered, or ``None`` when healthy."""
    if posture is not None and posture not in POSTURES:
        posture = None
    reasons = signals.effective_reasons(posture)
    if not reasons:
        return None

    parts: list[str] = []
    if "trailing_q_streak" in reasons:
        parts.append("连着几轮都以问句收尾了，本轮用陈述或自然感叹收口，别再抛反问")
    if "gang_opener_streak" in reasons:
        parts.append("近期多次用「刚/刚才」起句，换个更直接自然的开头")
    if "service_closer_hit" in reasons:
        parts.append("去掉「还有什么可以帮你/随时告诉我/希望帮到你」类客服收尾")
    if "repeated_opener_prefix" in reasons and signals.repeated_opener_prefix_token:
        parts.append(f"近几轮多次用「{signals.repeated_opener_prefix_token}…」相近起句结构，本轮直接换一种自然起手切入")
    if "user_echo_opener" in reasons:
        parts.append("近几轮开头常复读对方原话，本轮直接给自己的第一反应，别先复述对方刚说的话")
    if "essay_drift" in reasons:
        if posture == "brief_ack":
            parts.append("对方只是简短应声，本轮顺手回一两句轻快短话即可，不要长篇展开")
        elif posture == "emotional_comfort":
            parts.append("近期回复偏长，本轮保持温和真诚但精炼自然，别写成说教长文")
        else:
            parts.append("对方只是简短闲聊，本轮收短成自然的一两句口语，别展开写长段")

    if posture == "practical_task":
        prefix = "本轮表达节奏微调（实用解答，保持充实清楚）："
    elif posture == "casual_banter":
        prefix = "本轮表达节奏微调（轻松闲聊，简短自然）："
    elif posture == "brief_ack":
        prefix = "本轮表达节奏微调（简短应声，轻快收口）："
    elif posture == "emotional_comfort":
        prefix = "本轮表达节奏微调（情绪陪伴，温和真诚）："
    else:
        prefix = "本轮表达节奏微调："

    cue = prefix + "；".join(parts) + "。"
    return " ".join(cue.split())


def build_llm_posture_prompt(
    *,
    channel: str,
    current_user_text: str,
    recent_dialogue=(),
) -> str:
    """Build a compact JSON user prompt for routed light-LLM posture classification."""
    compact_recent = []
    for item in (recent_dialogue or ())[-4:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role") or item.get("speaker")
        if role not in ("user", "assistant"):
            continue
        text = visible_text(str(item.get("text") or ""))[:180]
        if text:
            compact_recent.append({"role": role, "text": text})
    payload = {
        "channel": "group" if channel == "group" else "private",
        "current_user_text": visible_text(current_user_text)[:600],
        "recent": compact_recent,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*([\s\S]*?)\s*```\s*$", re.IGNORECASE)


def parse_llm_posture_response(raw: object) -> str | None:
    """Extract a validated posture tag from a light-LLM JSON or bare-token reply."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    fenced = _CODE_FENCE_RE.match(text)
    if fenced is not None:
        text = fenced.group(1).strip()
    if text in POSTURES:
        return text
    candidate = text
    if "{" in text and "}" in text:
        start = text.find("{")
        end = text.rfind("}")
        if end > start:
            candidate = text[start:end + 1]
    try:
        parsed = json.loads(candidate)
    except (TypeError, ValueError):
        return None
    if isinstance(parsed, dict):
        for key in ("posture", "turn_posture", "label", "choice"):
            value = parsed.get(key)
            if isinstance(value, str):
                normalized = value.strip()
                if normalized in POSTURES:
                    return normalized
    return None


# ---------------------------------------------------------------------------
# Same-target secondary follow-up anti-repeat guard (Zone C, 0 KV-Cache drift)
# ---------------------------------------------------------------------------

SAME_TARGET_ANTIREPEAT_HEADER = "【同条消息二次补充提醒】"
DEFAULT_SAME_TARGET_TTL_SECONDS = 300.0
DEFAULT_SAME_TARGET_MAX_EXCERPT_CHARS = 120


def build_same_target_antirepeat_cue(
    previous_reply_text: str,
    *,
    target_message_id: str = "",
    max_chars: int = DEFAULT_SAME_TARGET_MAX_EXCERPT_CHARS,
) -> str:
    """Build a bounded <=120-char Zone C reminder preventing duplicate replies to the same message."""
    cleaned = " ".join(visible_text(str(previous_reply_text or "")).split()).strip()
    if not cleaned:
        return ""
    cap = max(24, min(200, int(max_chars or DEFAULT_SAME_TARGET_MAX_EXCERPT_CHARS)))
    excerpt = cleaned[:cap] + ("…" if len(cleaned) > cap else "")
    return (
        f"{SAME_TARGET_ANTIREPEAT_HEADER}你刚才已经针对同一条消息回复过：「{excerpt}」。"
        "本轮属于补充或续说，严禁复读上面已经说过的内容或原句，只补新信息、漏掉的细节或自然追句。"
    )


class SameTargetReplyTracker:
    """Bounded in-memory LRU tracking the bot's last reply per ``(scope_key, target_message_id)``."""

    def __init__(
        self,
        *,
        max_entries: int = 512,
        ttl_seconds: float = DEFAULT_SAME_TARGET_TTL_SECONDS,
    ) -> None:
        from collections import OrderedDict
        import threading

        self._max_entries = max(16, int(max_entries))
        self._ttl_seconds = max(10.0, float(ttl_seconds))
        self._lock = threading.RLock()
        self._entries: OrderedDict[tuple[str, str], tuple[str, float]] = OrderedDict()

    def record(self, scope_key: str, target_message_id: str, reply_text: str, *, now_ts: float | None = None) -> None:
        import time

        s_key = str(scope_key or "").strip()
        t_id = str(target_message_id or "").strip()
        cleaned = " ".join(visible_text(str(reply_text or "")).split()).strip()
        if not (s_key and t_id and cleaned):
            return
        ts = float(now_ts) if now_ts is not None else time.monotonic()
        key = (s_key, t_id)
        with self._lock:
            self._entries[key] = (cleaned[:240], ts)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def lookup(self, scope_key: str, target_message_id: str, *, now_ts: float | None = None) -> str:
        import time

        s_key = str(scope_key or "").strip()
        t_id = str(target_message_id or "").strip()
        if not (s_key and t_id):
            return ""
        ts = float(now_ts) if now_ts is not None else time.monotonic()
        key = (s_key, t_id)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return ""
            text, recorded_at = entry
            if (ts - recorded_at) > self._ttl_seconds:
                self._entries.pop(key, None)
                return ""
            self._entries.move_to_end(key)
            return text

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
