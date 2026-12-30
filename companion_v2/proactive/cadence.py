"""Recent proactive cadence telemetry (Tier 1) and 3-mode semantic assist (Tier 2).

Tier 1 runs locally in ~0.05ms over the last 3-5 confirmed proactive sends to
compute objective anti-monotony telemetry and inject crisp dynamic directives
into ``contact_intent`` (the user-side payload, leaving the system prompt
byte-for-byte static for KV-cache stability).

Tier 2 adds an optional 3-mode semantic assist engine:
- ``auto_jev`` (default): auto-detects live Laya / AstrBot SystemOne JEV for
  ~30ms pre-write posture selection and ~30ms post-draft AI-flavor screening,
  triggering at most one concise polish trim ONLY when flagged ``ai_formulaic``.
  Degrades silently to Tier 1 if JEV is unconfigured/offline/times out — never
  silently spends paid LLM tokens.
- ``llm``: reuses the existing Task Model Router for posture selection and
  AI-flavor polish without adding duplicate model configuration dropdowns.
- ``rules_only``: pure local Tier 1 telemetry & directives only.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import inspect
import json
import logging
import math
import re
from typing import Any


logger = logging.getLogger(__name__)

EXPRESSION_STYLES = ("casual_im", "classic_full")
DEFAULT_EXPRESSION_STYLE = "casual_im"

CADENCE_ENGINES = ("auto_jev", "llm", "rules_only")
DEFAULT_CADENCE_ENGINE = "auto_jev"

CORE_POSTURES = ("drop_fragment", "share_thought", "light_question")
POSTURES = CORE_POSTURES
RELATIONAL_POSTURES = ("gentle_call", "afterglow_rejoin", "tiny_choice_ask")
ALL_POSTURES = CORE_POSTURES + RELATIONAL_POSTURES
POSTURE_LABELS = {
    "drop_fragment": "极短碎碎念",
    "share_thought": "自然轻分享",
    "light_question": "轻巧小互动",
    "gentle_call": "轻唤敲门",
    "afterglow_rejoin": "余温轻戳接话",
    "tiny_choice_ask": "顺手讨个小主意",
}
POSTURE_GUIDANCE = {
    "drop_fragment": (
        "本轮开场姿态：随口短句（10–28字）。像随手丢出一句带个人小态度、吐槽或当下情绪的活人短话，"
        "别写成干巴巴的日程或天气播报，不铺垫长解释（短间隔跨场景时允许半句自然过渡承接，且不以「刚/刚才/刚刚」起头）。"
    ),
    "share_thought": (
        "本轮开场姿态：自然轻分享。轻快说清一个具体念头、生活切片或小态度，"
        "用陈述或感叹自然收尾，不必硬挂结尾追问。"
    ),
    "light_question": (
        "本轮开场姿态：轻巧小互动。可自然带出一个具体、轻松、无压力的小反问或轻互动，"
        "不连环追问，不审查对方作息或饮食。"
    ),
    "gentle_call": (
        "本轮开场姿态：轻唤敲门。像熟人隔了一阵想找对方待会儿时，先轻轻唤一声对方的称呼并留一点停顿余音，"
        "或只丢半句带体温的试探引子，不必一口气把话说满；若本轮允许语音，简短轻声尤为贴合。"
    ),
    "afterglow_rejoin": (
        "本轮开场姿态：余温轻戳接话。隔了一阵还没收到回音，可顺着角色的真实脾气轻轻戳一下对方，"
        "自然接回刚才没聊完的话头、拌嘴余温或想找对方待会儿的心意；傲娇或亲近性格允许带一句轻嗔或俏皮反问，点到即止。"
    ),
    "tiny_choice_ask": (
        "本轮开场姿态：顺手讨个小主意。结合角色手头正在准备或小纠结的事，抛一个零负担的二选一或轻巧小问题让对方顺手参谋，"
        "像把熟识的搭档拽进当下画面里，不盘问对方作息。"
    ),
}

AI_FLAVOR_CHOICES = ("natural_human", "ai_formulaic")

MAX_RECENT_SAMPLES = 5
LONG_MESSAGE_THRESHOLD_CHARS = 65
SHORT_DROP_MIN_CHARS = 8
SHORT_DROP_MAX_CHARS = 22
SHORT_FRAGMENT_MAX_CHARS = 24
CONSECUTIVE_SHORT_DROP_AVOID = 3
LOW_ENERGY_HARD_CLAMP = 28
LOW_ENERGY_SOFT_THRESHOLD = 42
SHORT_DIALOGUE_TRANSITION_MINUTES = 45.0
SHORT_DIALOGUE_SCENE_TRANSITION_DIRECTIVE = (
    "距上一轮私聊间隔较短（不足45分钟）：若当下场景或地点与刚刚聊过的不一致，"
    "允许用半句自然过渡承接（不受极短碎碎念「不铺垫起因」限制），但仍不得以「刚/刚才/刚刚」起头。"
)
JEV_TIMEOUT_SECONDS = 1.8
LLM_ASSIST_TIMEOUT_SECONDS = 15.0
FLOAT32_PROB_TOL = 1e-2

CADENCE_INSTRUCTION = (
    "按cadence(directives/posture)轮换开场收尾。"
)

_TRAILING_WRAP_RE = re.compile(r'[\s"”\'’）)\]】~～]+$')
_LEADING_TRIM_RE = re.compile(r'^[\s"“\'‘（(\[【·—\-]+')
_GANG_OPENER_RE = re.compile(
    r"^(?:(?:嗯+|啊+|哎+|呀+|哦+|诶+|对了|话说|那个|就是|我|其实)[，,、。…\.!！~～\s]{0,4})?"
    r"刚(?:才|刚)?"
)
_WHITESPACE_RE = re.compile(r"\s+")
_CODE_FENCE_RE = re.compile(r"\A```[A-Za-z0-9_+.-]*[ \t]*\r?\n?(.*?)\r?\n?```[ \t]*\Z", re.S)


def normalize_expression_style(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw not in EXPRESSION_STYLES:
        raise ValueError("proactive_expression_style must be casual_im or classic_full")
    return raw


def normalize_cadence_engine(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw not in CADENCE_ENGINES:
        raise ValueError("proactive_cadence_engine must be auto_jev, llm or rules_only")
    return raw


def _visible_char_count(text: str) -> int:
    return len(_WHITESPACE_RE.sub("", text))


def ends_with_question(text: str) -> bool:
    if not isinstance(text, str):
        return False
    cleaned = _TRAILING_WRAP_RE.sub("", text.strip())
    return cleaned.endswith(("?", "？"))


def opens_with_gang(text: str) -> bool:
    if not isinstance(text, str):
        return False
    cleaned = _LEADING_TRIM_RE.sub("", text.strip())
    return bool(cleaned and _GANG_OPENER_RE.match(cleaned))


def opener_snippet(text: str, *, max_chars: int = 8) -> str:
    if not isinstance(text, str):
        return ""
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    cleaned = _LEADING_TRIM_RE.sub("", first_line)
    return cleaned[:max_chars]


def extract_recent_proactive_texts(history: Any, *, max_samples: int = MAX_RECENT_SAMPLES) -> tuple[str, ...]:
    """Extract up to ``max_samples`` recent confirmed proactive sends (oldest -> newest).

    Supports raw ``BackgroundHistory.read(..., round_metadata=True)`` items (grouping
    multi-bubble deliveries by ``_history_round``), simple message dicts, or plain strings.
    """
    if not history or max_samples <= 0:
        return ()
    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for index, item in enumerate(history):
        if isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            key = f"str:{index}"
            groups[key] = {"texts": [text], "delivered_at": "", "index": index}
            order.append(key)
            continue
        if not isinstance(item, Mapping):
            continue
        owner = item.get("owner")
        if owner is not None and owner != "proactive.contact":
            continue
        if isinstance(item.get("messages"), list):
            parts = [
                str(msg.get("text") or "").strip()
                for msg in item["messages"]
                if isinstance(msg, Mapping) and str(msg.get("text") or "").strip()
            ]
            if not parts:
                continue
            key = str(item.get("_history_round") or f"round:{index}")
            delivered_at = str(item.get("delivered_at") or "")
            entry = groups.get(key)
            if entry is None:
                groups[key] = {"texts": list(parts), "delivered_at": delivered_at, "index": index}
                order.append(key)
            else:
                entry["texts"].extend(parts)
                if delivered_at > entry["delivered_at"]:
                    entry["delivered_at"] = delivered_at
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        key = str(item.get("_history_round") or f"item:{index}")
        delivered_at = str(item.get("delivered_at") or "")
        entry = groups.get(key)
        if entry is None:
            groups[key] = {"texts": [text], "delivered_at": delivered_at, "index": index}
            order.append(key)
        else:
            entry["texts"].append(text)
            if delivered_at > entry["delivered_at"]:
                entry["delivered_at"] = delivered_at

    items = [groups[key] for key in order]
    if any(entry["delivered_at"] for entry in items):
        items.sort(key=lambda entry: (entry["delivered_at"], entry["index"]))
    texts = ["\n".join(entry["texts"]).strip() for entry in items if entry["texts"]]
    return tuple(texts[-max_samples:])


@dataclass(frozen=True)
class CadenceTelemetry:
    sample_count: int
    recent_openers: tuple[str, ...]
    recent_question_ending_count: int
    last_ended_with_question: bool
    recent_gang_opener_count: int
    recent_avg_chars: float
    consecutive_long_count: int
    forbid_question_ending: bool
    forbid_gang_opener: bool
    soft_target_chars: tuple[int, int] | None
    directives: tuple[str, ...]
    allowed_postures: tuple[str, ...]
    consecutive_short_count: int = 0

    def to_payload(self, *, posture: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "sample_count": self.sample_count,
            "recent_openers": list(self.recent_openers),
            "recent_question_ending_count": self.recent_question_ending_count,
            "recent_gang_opener_count": self.recent_gang_opener_count,
            "recent_avg_chars": self.recent_avg_chars,
            "consecutive_long_count": self.consecutive_long_count,
            "consecutive_short_count": self.consecutive_short_count,
            "forbid_question_ending": self.forbid_question_ending,
            "forbid_gang_opener": self.forbid_gang_opener,
        }
        if self.soft_target_chars is not None:
            payload["soft_target_chars"] = {
                "min": self.soft_target_chars[0],
                "max": self.soft_target_chars[1],
            }
        directives = list(self.directives)
        if (
            posture in POSTURE_GUIDANCE
            and posture in self.allowed_postures
            and (not self.forbid_question_ending or posture not in ("light_question", "tiny_choice_ask"))
        ):
            payload["posture"] = posture
            payload["posture_label"] = POSTURE_LABELS[posture]
            directives.append(POSTURE_GUIDANCE[posture])
        payload["directives"] = directives
        return payload


def _coerce_energy(role_energy: Any) -> int | None:
    if isinstance(role_energy, bool) or role_energy is None:
        return None
    if isinstance(role_energy, (int, float)) and math.isfinite(role_energy):
        return max(0, min(100, int(round(role_energy))))
    return None


def analyze_recent_cadence(
    history: Any,
    *,
    max_samples: int = MAX_RECENT_SAMPLES,
    purpose: str | None = None,
    official_alert: bool = False,
    shorten_long_messages: bool = True,
    role_energy: int | float | None = None,
    unanswered_streak: int = 0,
    unanswered_afterglow: bool = False,
    afterglow_stage: int = 0,
    idle_minutes: int | float | None = None,
    minutes_since_latest_dialogue: int | float | None = None,
) -> CadenceTelemetry:
    """Tier 1: ~0.05ms local telemetry, energy breathing & anti-monotony directives."""
    texts = extract_recent_proactive_texts(history, max_samples=max_samples)
    sample_count = len(texts)
    energy_val = _coerce_energy(role_energy)
    idle_val = (
        float(idle_minutes)
        if isinstance(idle_minutes, (int, float)) and not isinstance(idle_minutes, bool) and math.isfinite(idle_minutes)
        else None
    )
    dialogue_mins = (
        float(minutes_since_latest_dialogue)
        if (
            isinstance(minutes_since_latest_dialogue, (int, float))
            and not isinstance(minutes_since_latest_dialogue, bool)
            and math.isfinite(minutes_since_latest_dialogue)
        )
        else None
    )
    recent_dialogue_gap = dialogue_mins if dialogue_mins is not None else idle_val
    has_context_signals = (
        energy_val is not None
        or unanswered_afterglow
        or int(afterglow_stage or 0) in (1, 2)
        or idle_val is not None
        or dialogue_mins is not None
        or int(unanswered_streak or 0) > 0
    )

    openers = tuple(snippet for snippet in (opener_snippet(text) for text in texts) if snippet)
    question_flags = [ends_with_question(text) for text in texts]
    question_count = sum(1 for flag in question_flags if flag)
    last_question = question_flags[-1] if question_flags else False
    consecutive_two_questions = len(question_flags) >= 2 and all(question_flags[-2:])
    gang_count = sum(1 for text in texts if opens_with_gang(text))

    lengths = [_visible_char_count(text) for text in texts]
    avg_chars = round(sum(lengths) / sample_count, 1) if sample_count > 0 else 0.0
    consecutive_long = 0
    for length in reversed(lengths):
        if length > LONG_MESSAGE_THRESHOLD_CHARS:
            consecutive_long += 1
        else:
            break

    consecutive_short = 0
    for length, is_q in reversed(list(zip(lengths, question_flags))):
        if length <= SHORT_FRAGMENT_MAX_CHARS and not is_q:
            consecutive_short += 1
        else:
            break

    # Only curb question endings after 2 consecutive question endings or >=3 in recent 5,
    # never locking out playful retorts or casual hooks after a single question.
    forbid_question = consecutive_two_questions or question_count >= 3
    forbid_gang = gang_count >= 1
    avoid_drop_fragment = (
        not official_alert
        and (
            consecutive_short >= CONSECUTIVE_SHORT_DROP_AVOID
            or (
                sample_count >= 3
                and avg_chars <= SHORT_DROP_MAX_CHARS
                and (energy_val is None or energy_val > LOW_ENERGY_HARD_CLAMP)
            )
            or (purpose == "invitation" and not forbid_question)
        )
    )

    soft_target: tuple[int, int] | None = None
    if not official_alert:
        if energy_val is not None and energy_val <= LOW_ENERGY_HARD_CLAMP:
            soft_target = (4, SHORT_DROP_MAX_CHARS)
        elif energy_val is not None and energy_val <= LOW_ENERGY_SOFT_THRESHOLD and not avoid_drop_fragment:
            soft_target = (4, SHORT_DROP_MAX_CHARS)
        elif energy_val is not None and energy_val >= 78:
            if shorten_long_messages and avg_chars > 85:
                soft_target = (SHORT_DROP_MIN_CHARS, SHORT_DROP_MAX_CHARS)
        elif shorten_long_messages and sample_count > 0 and avg_chars > LONG_MESSAGE_THRESHOLD_CHARS:
            soft_target = (SHORT_DROP_MIN_CHARS, SHORT_DROP_MAX_CHARS)

    if sample_count == 0 and not has_context_signals:
        return CadenceTelemetry(
            sample_count=0,
            recent_openers=(),
            recent_question_ending_count=0,
            last_ended_with_question=False,
            recent_gang_opener_count=0,
            recent_avg_chars=0.0,
            consecutive_long_count=0,
            forbid_question_ending=False,
            forbid_gang_opener=False,
            soft_target_chars=None,
            directives=(),
            allowed_postures=CORE_POSTURES,
            consecutive_short_count=0,
        )

    directives: list[str] = []
    if forbid_question:
        directives.append(
            "禁止以问号（? / ？）结尾：近期已连续多条主动消息用问句收尾，"
            "本轮改用纯陈述、观察碎片、轻唤停顿或感叹收尾；"
            "但不要把原本想猜问的事改成替对方下位置、醒睡或同在/不在身边的未核实结论。"
        )
    if forbid_gang:
        directives.append(
            "禁止以「刚」「刚才」「刚刚」起头（含「对了，刚…」「嗯，刚…」等变体）："
            "近期主动消息已用过同类起手，请直接切入画面、细节或当下念头。"
        )
    if avoid_drop_fragment and consecutive_short >= CONSECUTIVE_SHORT_DROP_AVOID:
        directives.append(
            "近期已连续发了多条极短单句状态碎片，本轮换更有活人对话感的开口（带点态度吐槽、轻唤互动或顺手抛个小选择），别再发干巴巴的一句话报备。"
        )
    if not official_alert and energy_val is not None:
        if energy_val <= LOW_ENERGY_HARD_CLAMP or (energy_val <= LOW_ENERGY_SOFT_THRESHOLD and not avoid_drop_fragment):
            directives.append(
                "角色此刻明显困倦犯懒：句子轻一点短一点（4–22字即可），带点懒散余温或轻声停顿。"
            )
        elif energy_val <= LOW_ENERGY_SOFT_THRESHOLD:
            directives.append(
                "角色此刻节奏偏慢安静：语气松弛带点余温，长短自然，不必硬压成单句报备。"
            )
        elif energy_val >= 78:
            directives.append(
                "角色此刻精力充沛、兴致正高：语气可更鲜活灵动，有好玩槽点或小得意时可顺势拆成两小句自然连发，或递个好接的小钩子。"
            )
    if soft_target is not None and (energy_val is None or energy_val > LOW_ENERGY_SOFT_THRESHOLD):
        directives.append(
            f"如果一个细节就能说清，可以写成 {soft_target[0]}–{soft_target[1]} 字的随口短句。"
            "有需要交代的情境或动作时，按角色的习惯自然写完整。"
        )
    if len(openers) >= 2:
        joined = " / ".join(openers[-4:])
        directives.append(f"避免重复近期开头（已用过：{joined}），本轮换一种更自然的切入方式。")
    if (
        not official_alert
        and recent_dialogue_gap is not None
        and 0.0 <= recent_dialogue_gap < SHORT_DIALOGUE_TRANSITION_MINUTES
    ):
        directives.append(SHORT_DIALOGUE_SCENE_TRANSITION_DIRECTIVE)

    posture_list: list[str] = (
        ["share_thought", "drop_fragment"]
        if forbid_question
        else ["share_thought", "light_question", "drop_fragment"]
    )
    if avoid_drop_fragment and "drop_fragment" in posture_list:
        posture_list.remove("drop_fragment")

    streak = max(0, int(unanswered_streak or 0))
    stage = int(afterglow_stage or 0)
    if not official_alert and (has_context_signals or sample_count > 0):
        if stage == 1:
            posture_list.insert(0, "gentle_call")
            directives.append(
                "余温一阶轻唤敲门：只需极轻唤一声称呼加停顿余音或半句试探（3–12字即可），留白等对方接话；允许语音时短轻声语音最自然。"
            )
        elif stage == 2 or unanswered_afterglow:
            posture_list.insert(0, "afterglow_rejoin")
            directives.append(
                "未回余温节奏：隔了一阵还没收到回音，可顺着角色真实脾气轻轻戳一下对方，"
                "自然接回刚才拌嘴、没说完的话头或想找对方待会儿的心意；傲娇或亲近性格可带一句俏皮轻嗔或小反问，点到即止。"
            )
        else:
            if (
                purpose in ("chat", "affection", "care", "greeting", "followup", "life", "invitation")
                and streak <= 1
                and (
                    (idle_val is not None and idle_val >= 12.0)
                    or (energy_val is not None and energy_val <= 60)
                    or consecutive_short >= 2
                )
            ):
                posture_list.insert(1 if len(posture_list) > 1 else len(posture_list), "gentle_call")
                directives.append(
                    "熟人轻唤可选：想找对方待会儿或确认对方在不在时，可轻唤一声称呼加停顿余音，留白等对方接话。"
                )
            if (
                not forbid_question
                and streak <= 1
                and purpose in ("chat", "life", "meal", "creation", "invitation", "play", "care")
            ):
                if purpose == "invitation":
                    posture_list.insert(0, "tiny_choice_ask")
                else:
                    posture_list.insert(1 if len(posture_list) > 1 else len(posture_list), "tiny_choice_ask")

    if not posture_list:
        posture_list = ["share_thought"]

    allowed_postures = tuple(dict.fromkeys(posture_list))
    return CadenceTelemetry(
        sample_count=sample_count,
        recent_openers=openers,
        recent_question_ending_count=question_count,
        last_ended_with_question=last_question,
        recent_gang_opener_count=gang_count,
        recent_avg_chars=avg_chars,
        consecutive_long_count=consecutive_long,
        forbid_question_ending=forbid_question,
        forbid_gang_opener=forbid_gang,
        soft_target_chars=soft_target,
        directives=tuple(directives),
        allowed_postures=allowed_postures,
        consecutive_short_count=consecutive_short,
    )


def validate_choice_answer_float32_safe(raw_answer: Any, allowed_choices: tuple[str, ...] | frozenset[str]) -> str | None:
    """Validate a SystemOne/Laya choice answer safely under fp16/float32 rounding drift.

    AstrBot's strict ``math.isclose(sum(probs), 1.0)`` uses float64 ``1e-9`` tolerance,
    which can reject valid float32 JEV outputs whose probabilities sum to ``0.9999998``.
    This validator enforces finite bounded probabilities within ``abs_tol=1e-2``.
    """
    if raw_answer is None:
        return None
    if isinstance(raw_answer, Mapping):
        choice = raw_answer.get("choice")
        probabilities = raw_answer.get("probabilities")
    else:
        choice = getattr(raw_answer, "choice", None)
        probabilities = getattr(raw_answer, "probabilities", None)
    if type(choice) is not str or choice not in allowed_choices:
        return None
    if isinstance(probabilities, Mapping) and probabilities:
        values = list(probabilities.values())
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and -1e-4 <= float(value) <= 1.0 + 1e-4
            for value in values
        ):
            return None
        total = sum(float(value) for value in values)
        if not math.isclose(total, 1.0, rel_tol=FLOAT32_PROB_TOL, abs_tol=FLOAT32_PROB_TOL):
            return None
    return choice


_POSTURE_CRITERIA_MAP = {
    "drop_fragment": "随口短句：10–28字带个人态度、小吐槽或鲜活情绪的短话，不写干瘪报备。",
    "share_thought": "自然轻分享：轻快说清一个具体念头、小抱怨或生活切片，陈述或感叹自然收尾。",
    "light_question": "轻巧小互动：自然带出一个具体轻松、无压力的小问题或小反问。",
    "gentle_call": "轻唤敲门：轻唤一声称呼加停顿余音，或只丢半句试探引子，留白等对方回应。",
    "afterglow_rejoin": "余温轻戳接话：顺着角色脾气轻戳对方、接回刚才拌嘴或未完话头，可带俏皮轻嗔。",
    "tiny_choice_ask": "顺手讨个小主意：就角色手头小事或邀约抛一个零压力二选一让对方顺手参谋。",
}


def posture_question(telemetry: CadenceTelemetry) -> dict[str, Any]:
    criteria = {
        key: _POSTURE_CRITERIA_MAP[key]
        for key in telemetry.allowed_postures
        if key in _POSTURE_CRITERIA_MAP
    }
    return {
        "type": "choice",
        "instructions": (
            "为即将发出的一条主动私聊挑选最自然、像真人随手发出的开场姿态；"
            "注意轮换变化，避免连续重复同一单调姿态，严格只从给定选项中选一个。"
        ),
        "criteria": criteria,
    }


def render_posture_state(
    telemetry: CadenceTelemetry,
    *,
    purpose: str,
    thought: str,
    expression_style: str,
    local_period: str = "",
) -> dict[str, Any]:
    return {
        "task": "proactive_posture",
        "purpose": str(purpose or "")[:40],
        "thought": str(thought or "").strip()[:240],
        "expression_style": expression_style,
        "local_period": str(local_period or "")[:32],
        "recent_avg_chars": telemetry.recent_avg_chars,
        "recent_question_ending_count": telemetry.recent_question_ending_count,
        "recent_gang_opener_count": telemetry.recent_gang_opener_count,
        "consecutive_long_count": telemetry.consecutive_long_count,
        "consecutive_short_count": telemetry.consecutive_short_count,
        "forbid_question_ending": telemetry.forbid_question_ending,
        "forbid_gang_opener": telemetry.forbid_gang_opener,
        "recent_openers": list(telemetry.recent_openers[-4:]),
    }


def ai_flavor_question() -> dict[str, Any]:
    return {
        "type": "choice",
        "instructions": (
            "判断这条待发主动私聊草稿是否像真人自然随手发出，还是带有明显 AI 模板味、"
            "小作文式自我解释、套话起手、客服式尾随追问，或脱离语境自言自语编冷笑话/和自己玩无聊小游戏；"
            "熟人轻唤称呼带停顿、傲娇嘴硬毛边或俏皮小反问均属真人自然表达。"
        ),
        "criteria": {
            "natural_human": "真人随口：自然口语、直接有重点、熟人轻唤停顿、傲娇吐槽或俏皮小反问，无生硬套话与尬梗。",
            "ai_formulaic": "明显AI模板味或尬聊：像小作文、刻意铺垫解释、公式化起手、空泛暖心套话、记者式尾随追问，或脱离语境自言自语编冷笑话/和自己玩无聊小游戏。",
        },
    }


def render_ai_flavor_state(
    draft_body: str,
    telemetry: CadenceTelemetry,
    *,
    purpose: str,
    posture: str | None = None,
) -> dict[str, Any]:
    state: dict[str, Any] = {
        "task": "proactive_ai_flavor",
        "purpose": str(purpose or "")[:40],
        "draft": str(draft_body or "").strip()[:800],
        "forbid_question_ending": telemetry.forbid_question_ending,
        "forbid_gang_opener": telemetry.forbid_gang_opener,
        "recent_openers": list(telemetry.recent_openers[-4:]),
    }
    if posture:
        state["posture"] = posture
    if telemetry.soft_target_chars is not None:
        state["soft_target_chars"] = list(telemetry.soft_target_chars)
    return state


@dataclass(frozen=True)
class _DuckChoiceQuestion:
    instructions: str
    criteria: dict[str, str]
    type: str = "choice"


def _make_decision_choice_question(question_dict: dict[str, Any], *, question_factory=None) -> Any:
    if callable(question_factory):
        try:
            return question_factory(
                instructions=question_dict["instructions"],
                criteria=dict(question_dict["criteria"]),
            )
        except Exception:
            pass
    return _DuckChoiceQuestion(
        instructions=question_dict["instructions"],
        criteria=dict(question_dict["criteria"]),
    )


async def _ask_astrbot_decision_provider(
    provider: Any,
    head: str,
    question_dict: dict[str, Any],
    state: dict[str, Any],
    *,
    allowed_choices: tuple[str, ...],
    timeout_seconds: float = JEV_TIMEOUT_SECONDS,
    question_factory=None,
) -> str | None:
    """Query a live DecisionProvider (e.g. host-adapted SystemOneDecisionProvider) float32-safely."""
    if provider is None:
        return None
    ask = getattr(provider, "ask", None)
    if not callable(ask):
        return None
    factory = question_factory if callable(question_factory) else getattr(provider, "make_choice_question", None)
    question_obj = _make_decision_choice_question(question_dict, question_factory=factory)
    try:
        answers = await asyncio.wait_for(
            ask({head: question_obj}, state=state),
            timeout=timeout_seconds,
        )
        if isinstance(answers, Mapping):
            raw_answer = answers.get(head)
            choice = validate_choice_answer_float32_safe(raw_answer, allowed_choices)
            if choice is not None:
                return choice
    except asyncio.CancelledError:
        raise
    except Exception as error:
        # Float32-safe fallback: upstream SystemOneDecisionProvider rejects valid
        # fp16/float32 probability vectors whose sum differs from 1.0 by ~1e-7.
        client = getattr(provider, "client", None)
        base_url = getattr(provider, "base_url", None)
        model = getattr(provider, "model", None)
        post = getattr(client, "post", None) if client is not None else None
        if (
            callable(post)
            and isinstance(base_url, str)
            and base_url
            and isinstance(model, str)
            and model
            and "invalid choice answer" in str(error).lower()
        ):
            try:
                response = await asyncio.wait_for(
                    post(
                        base_url,
                        json={
                            "model": model,
                            "state": state,
                            "questions": {head: question_dict},
                        },
                    ),
                    timeout=timeout_seconds,
                )
                raise_for_status = getattr(response, "raise_for_status", None)
                if callable(raise_for_status):
                    raise_for_status()
                body = response.json()
                raw_answers = body.get("answers") if isinstance(body, Mapping) else None
                raw_answer = raw_answers.get(head) if isinstance(raw_answers, Mapping) else None
                return validate_choice_answer_float32_safe(raw_answer, allowed_choices)
            except asyncio.CancelledError:
                raise
            except Exception:
                return None
        logger.debug("[CompanionV2] AstrBot DecisionProvider micro-check skipped error_type=%s", type(error).__name__)
        return None
    return None


async def _ask_laya_service(
    laya_service: Any,
    head: str,
    question_dict: dict[str, Any],
    state: dict[str, Any],
    *,
    allowed_choices: tuple[str, ...],
    timeout_seconds: float = JEV_TIMEOUT_SECONDS,
) -> str | None:
    if laya_service is None:
        return None
    classify = getattr(laya_service, "classify_choice", None)
    if not callable(classify):
        return None
    state_json = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    call_kwargs: dict[str, Any] = {
        "allowed_choices": allowed_choices,
        "timeout_seconds": timeout_seconds,
    }
    try:
        params = inspect.signature(classify).parameters
        if "logical_source" in params or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        ):
            call_kwargs["logical_source"] = "proactive_cadence"
    except (TypeError, ValueError):
        call_kwargs["logical_source"] = "proactive_cadence"
    try:
        result = await asyncio.wait_for(
            classify(head, question_dict, state_json, **call_kwargs),
            timeout=timeout_seconds + 0.25,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] Laya cadence micro-check skipped error_type=%s", type(error).__name__)
        return None
    if isinstance(result, Mapping) and result.get("status") == "ok":
        return validate_choice_answer_float32_safe({"choice": result.get("choice")}, allowed_choices)
    return None


def _unwrap_json(raw: str) -> dict[str, Any] | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    match = _CODE_FENCE_RE.match(text)
    if match is not None:
        text = match.group(1).strip()
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _polish_text_valid(
    candidate: str,
    original: str,
    telemetry: CadenceTelemetry,
    *,
    protected_statements: tuple[str, ...] = (),
) -> str | None:
    if not isinstance(candidate, str):
        return None
    text = candidate.strip()
    if not text or text == original.strip():
        return None
    if len(text) > min(4000, max(256, len(original) * 2)):
        return None
    for statement in protected_statements:
        if isinstance(statement, str) and statement and statement in original and statement not in text:
            return None
    # Never let a polish rewrite violate Tier-1 hard bans it was asked to respect.
    if telemetry.forbid_question_ending and ends_with_question(text):
        return None
    if telemetry.forbid_gang_opener and opens_with_gang(text):
        return None
    return text


def build_llm_posture_prompt(telemetry: CadenceTelemetry) -> str:
    options = "、".join(f'"{item}"' for item in telemetry.allowed_postures)
    descriptions = "\n".join(f"- {item}: {POSTURE_GUIDANCE[item]}" for item in telemetry.allowed_postures)
    return (
        "你只做一次轻量的主动消息开场姿态选择，不写消息正文。\n"
        f"可选姿态仅有：{options}。\n"
        f"{descriptions}\n"
        '仅输出一个 JSON 对象，不加 Markdown 围栏：{"posture":"<所选姿态>"}。'
    )


def build_llm_polish_prompt(*, include_verdict: bool) -> str:
    if include_verdict:
        return (
            "你负责对一条即将发出的主动私聊草稿做一次极轻量的去 AI 味复核与润色。\n"
            "若草稿已经像真人随手发的日常消息（含熟人轻唤停顿、口语毛边、傲娇回怼或自然小反问），没有小作文铺垫、公式化起手或客服套话，"
            '直接输出 {"verdict":"natural_human"}，绝不抹平角色棱角。\n'
            "只有当草稿明显偏书面、像小作文、刻意铺垫解释、套用「刚/刚才/刚刚」起手或在禁问时仍硬挂机械追问时，"
            '输出 {"verdict":"ai_formulaic","text":"润色后的更自然短句"}。\n'
            "润色要求：保留角色原语气、脾气毛边与事实；不得编造新经历、时间、数字或承诺；"
            "protected_statements 中每条原文必须逐字保留；遵守 cadence 禁止项与篇幅收紧提示。\n"
            "只输出 JSON 对象，不加 Markdown 围栏。"
        )
    return (
        "这条待发主动私聊草稿被筛查出带有明显的 AI 模板味、书面铺垫或机械套话。"
        "请做一次轻量精简润色，改写成更像真人随手发出的自然短句，保留角色原本的口吻与个性毛边，绝不改成礼貌平庸的客服腔。\n"
        "严格保留核心意思与事实；不得编造新经历、时间、数字或承诺；"
        "protected_statements 中每条原文必须逐字保留；遵守 cadence 禁止项与篇幅收紧提示。\n"
        '仅输出一个 JSON 对象，不加 Markdown 围栏：{"text":"润色后的完整正文"}。'
    )


@dataclass(frozen=True)
class CadencePostureSelection:
    posture: str | None
    source: str
    reason: str = "ok"


@dataclass(frozen=True)
class CadencePolishResult:
    text: str
    verdict: str
    polished: bool
    source: str


class ProactiveCadenceAssistant:
    """Coordinator for Tier-2 posture selection & post-draft AI-flavor screening."""

    async def _run_jev_choice(
        self,
        head: str,
        question_dict: dict[str, Any],
        state: dict[str, Any],
        *,
        allowed_choices: tuple[str, ...],
        laya_service: Any = None,
        decision_provider: Any = None,
        timeout_seconds: float = JEV_TIMEOUT_SECONDS,
    ) -> tuple[str | None, str]:
        choice = await _ask_laya_service(
            laya_service,
            head,
            question_dict,
            state,
            allowed_choices=allowed_choices,
            timeout_seconds=timeout_seconds,
        )
        if choice is not None:
            return choice, "jev_laya"
        choice = await _ask_astrbot_decision_provider(
            decision_provider,
            head,
            question_dict,
            state,
            allowed_choices=allowed_choices,
            timeout_seconds=timeout_seconds,
        )
        if choice is not None:
            return choice, "jev_astrbot"
        return None, "rules_only"

    async def select_posture(
        self,
        telemetry: CadenceTelemetry,
        *,
        engine: str,
        purpose: str,
        thought: str,
        expression_style: str = DEFAULT_EXPRESSION_STYLE,
        local_period: str = "",
        laya_service: Any = None,
        decision_provider: Any = None,
        llm_caller: Any = None,
    ) -> CadencePostureSelection:
        mode = normalize_cadence_engine(engine)
        if mode == "rules_only":
            return CadencePostureSelection(None, "rules_only", "rules_only")

        state = render_posture_state(
            telemetry,
            purpose=purpose,
            thought=thought,
            expression_style=expression_style,
            local_period=local_period,
        )
        if mode == "auto_jev":
            question = posture_question(telemetry)
            choice, source = await self._run_jev_choice(
                "proactive_posture",
                question,
                state,
                allowed_choices=telemetry.allowed_postures,
                laya_service=laya_service,
                decision_provider=decision_provider,
            )
            if choice is not None:
                return CadencePostureSelection(choice, source, "ok")
            # Crucial invariant: auto_jev NEVER silently spends paid LLM tokens on fallback.
            return CadencePostureSelection(None, "rules_only", "jev_unavailable")

        # mode == "llm": reuse existing Task Model Router via caller callback.
        if not callable(llm_caller):
            return CadencePostureSelection(None, "rules_only", "llm_unavailable")
        try:
            raw = await llm_caller(
                stage="posture",
                instruction=build_llm_posture_prompt(telemetry),
                payload=state,
                max_output_tokens=120,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2] LLM cadence posture assist skipped error_type=%s", type(error).__name__)
            return CadencePostureSelection(None, "rules_only", "llm_failed")
        parsed = _unwrap_json(raw)
        posture = parsed.get("posture") if parsed else None
        if type(posture) is str and posture in telemetry.allowed_postures:
            return CadencePostureSelection(posture, "llm_router", "ok")
        return CadencePostureSelection(None, "rules_only", "llm_invalid")

    async def screen_and_polish_draft(
        self,
        draft_body: str,
        telemetry: CadenceTelemetry,
        *,
        engine: str,
        purpose: str,
        posture: str | None = None,
        protected_statements: tuple[str, ...] = (),
        laya_service: Any = None,
        decision_provider: Any = None,
        llm_caller: Any = None,
    ) -> CadencePolishResult:
        mode = normalize_cadence_engine(engine)
        original = str(draft_body or "")
        if mode == "rules_only" or not original.strip():
            return CadencePolishResult(original, "skipped", False, "rules_only")

        state = render_ai_flavor_state(
            original,
            telemetry,
            purpose=purpose,
            posture=posture,
        )
        if protected_statements:
            state["protected_statements"] = list(protected_statements)

        if mode == "auto_jev":
            verdict, jev_source = await self._run_jev_choice(
                "proactive_ai_flavor",
                ai_flavor_question(),
                state,
                allowed_choices=AI_FLAVOR_CHOICES,
                laya_service=laya_service,
                decision_provider=decision_provider,
            )
            if verdict is None:
                # Degrade silently to Tier 1 ONLY — never spend LLM tokens when JEV is offline.
                return CadencePolishResult(original, "unavailable", False, "rules_only")
            if verdict == "natural_human":
                return CadencePolishResult(original, "natural_human", False, jev_source)
            # Flagged ai_formulaic by live JEV -> at most ONE concise polish trim via routed LLM.
            if not callable(llm_caller):
                return CadencePolishResult(original, "ai_formulaic", False, jev_source)
            try:
                raw = await llm_caller(
                    stage="polish",
                    instruction=build_llm_polish_prompt(include_verdict=False),
                    payload=state,
                    max_output_tokens=256,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.debug("[CompanionV2] JEV-triggered cadence polish skipped error_type=%s", type(error).__name__)
                return CadencePolishResult(original, "ai_formulaic", False, jev_source)
            parsed = _unwrap_json(raw)
            polished = _polish_text_valid(
                parsed.get("text") if parsed else "",
                original,
                telemetry,
                protected_statements=protected_statements,
            )
            if polished is not None:
                return CadencePolishResult(polished, "ai_formulaic", True, jev_source + "+polish")
            return CadencePolishResult(original, "ai_formulaic", False, jev_source)

        # mode == "llm": single lightweight screen+polish pass via existing Task Model Router.
        if not callable(llm_caller):
            return CadencePolishResult(original, "unavailable", False, "rules_only")
        try:
            raw = await llm_caller(
                stage="screen_and_polish",
                instruction=build_llm_polish_prompt(include_verdict=True),
                payload=state,
                max_output_tokens=256,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2] LLM cadence screen/polish skipped error_type=%s", type(error).__name__)
            return CadencePolishResult(original, "unavailable", False, "rules_only")
        parsed = _unwrap_json(raw)
        if not parsed:
            return CadencePolishResult(original, "invalid", False, "llm_router")
        verdict = parsed.get("verdict")
        if verdict == "natural_human":
            return CadencePolishResult(original, "natural_human", False, "llm_router")
        if verdict == "ai_formulaic":
            polished = _polish_text_valid(
                parsed.get("text"),
                original,
                telemetry,
                protected_statements=protected_statements,
            )
            if polished is not None:
                return CadencePolishResult(polished, "ai_formulaic", True, "llm_router")
            return CadencePolishResult(original, "ai_formulaic", False, "llm_router")
        return CadencePolishResult(original, "invalid", False, "llm_router")
