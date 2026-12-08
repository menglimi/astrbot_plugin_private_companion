"""Per-(role, user) bounded interaction affect dynamics, milestones, and spill signals.

Pure domain module (zero AstrBot imports). Models how recent interactions with one
specific person colour the character's transient emotional state:

* Bounded positive levels (``baseline -> relaxed -> lively -> warm -> close -> affectionate``)
  and negative levels (``avoidant``, ``hurt``).
* Exponential half-life decay toward baseline (default 90m positive / 120m negative,
  configurable 15-720m).
* Strict ``±1`` tier-unit clamp per turn so no single message causes sudden mood whiplash.
* Smooth apology (``0.35``) and comfort (``0.25``) repair factors so sincere coaxing
  genuinely softens hurt over 1-3 turns.
* Read-only 9-stage relationship milestone projection (UI badge + gentle tone hint,
  never locks out owners or blocks any feature).
* Optional, default-off emotional spill signal for QZone / private owner chat reflection.

Persistence uses the existing ``runtime_metadata`` SQLite table via deterministic
per-(installation, bot, role, user) keys so upgrades stay 100% backward-compatible.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import math
import re
from typing import Any, Mapping

from companion_v2.execution.models import digest, normalize_utc, stamp


POSITIVE_TIERS: tuple[str, ...] = (
    "baseline",
    "relaxed",
    "lively",
    "warm",
    "close",
    "affectionate",
)
NEGATIVE_TIERS: tuple[str, ...] = ("none", "avoidant", "hurt")
AFFECT_LABELS: tuple[str, ...] = (
    "baseline",
    "relaxed",
    "lively",
    "warm",
    "close",
    "affectionate",
    "avoidant",
    "hurt",
)
AFFECT_LABEL_ZH: dict[str, str] = {
    "baseline": "平稳",
    "relaxed": "松弛",
    "lively": "轻快",
    "warm": "温和",
    "close": "亲近",
    "affectionate": "依恋",
    "avoidant": "疏离",
    "hurt": "委屈",
}

POSITIVE_MAX = 5.0
NEGATIVE_MAX = 3.0
MAX_STEP_PER_TURN = 1.0
ACTIVE_NEGATIVE_THRESHOLD = 0.75
DECAY_SNAP_EPSILON = 0.04

APOLOGY_REPAIR_FACTOR = 0.35
COMFORT_REPAIR_FACTOR = 0.25
COMBINED_REPAIR_FACTOR = round(
    1.0 - (1.0 - APOLOGY_REPAIR_FACTOR) * (1.0 - COMFORT_REPAIR_FACTOR),
    4,
)

DEFAULT_POSITIVE_HALF_LIFE_MINUTES = 90.0
DEFAULT_NEGATIVE_HALF_LIFE_MINUTES = 120.0
MIN_HALF_LIFE_MINUTES = 15.0
MAX_HALF_LIFE_MINUTES = 720.0
DEFAULT_SPILL_COOLDOWN_MINUTES = 180
MIN_SPILL_COOLDOWN_MINUTES = 30
MAX_SPILL_COOLDOWN_MINUTES = 1440
MAX_AFFINITY_SCORE = 1200.0

STATE_KEY_PREFIX = "relationship.affect.state.v1:"
SETTINGS_KEY_PREFIX = "relationship.affect.settings.v1:"

# 9 read-only milestone stages: (stage_id, title, min_affinity, gentle_tone_hint)
MILESTONE_STAGES: tuple[tuple[str, str, int, str], ...] = (
    ("stranger", "初识", 0, "保持自然礼貌，慢慢熟悉彼此的节奏"),
    ("acquaintance", "点头之交", 40, "轻松搭话，不用刻意套近乎"),
    ("familiar", "渐渐熟络", 110, "日常闲聊自然接话，语气松快些"),
    ("friendly", "合得来", 220, "可以自然打趣，多一点熟人间的默契"),
    ("trusted", "信得过", 360, "愿意分享真切感受，彼此有稳定信任感"),
    ("close_friend", "知己好友", 540, "语气温和贴心，熟稔中带着体谅"),
    ("intimate", "心有灵犀", 740, "格外亲近自然，细节里流露惦记"),
    ("deep_bond", "深厚羁绊", 960, "彼此牵挂，轻松时可带些偏爱与撒娇"),
    ("soulmate", "灵魂相伴", 1120, "细水长流的笃定默契，柔和而真实"),
)

_APOLOGY_RE = re.compile(
    r"(?:对不起|抱歉|不好意思|我错了|是我的错|怪我|刚才是我不好|别生气|别气了|原谅我|赔个不是|赔罪|是我太急|是我说重了|sorry|apologize)",
    re.IGNORECASE,
)
_COMFORT_RE = re.compile(
    r"(?:抱抱|摸摸头|摸头|别难过|别委屈|不委屈|不难过|哄哄你|哄你|乖啦|辛苦了|没事了|我陪你|我在呢|别伤心|给你顺顺毛|贴贴安慰)",
    re.IGNORECASE,
)
_AFFECTION_RE = re.compile(
    r"(?:好想你|很想你|想你了|超喜欢你|最喜欢你|喜欢你|爱你|贴贴|蹭蹭|亲亲|晚安好梦|么么|离不开你)",
    re.IGNORECASE,
)
_CLOSE_RE = re.compile(
    r"(?:有你真好|还是你懂我|只跟你说|跟你说个悄悄话|谢谢你一直陪我|靠你了|幸好有你|真贴心)",
    re.IGNORECASE,
)
_WARM_RE = re.compile(
    r"(?:谢谢|感谢|开心|太棒了|太好了|真不错|好玩|好吃|分享给你|陪我聊聊|辛苦啦|夸夸|你真好)",
    re.IGNORECASE,
)
_LIVELY_RE = re.compile(
    r"(?:哈哈|嘿嘿|嘻嘻|哇塞|绝了|笑死|冲呀|太逗了|好耶|耶！|yyds)",
    re.IGNORECASE,
)
_RELAXED_RE = re.compile(
    r"(?:早安|早上好|午安|晚安|吃了吗|在干嘛|忙完啦|下班啦|歇会儿|摸鱼|慢慢聊)",
    re.IGNORECASE,
)
# Explicitly companion-directed harsh/hurtful phrases.
# Generic venting terms ("烦死了", "气死了", "累死了", "好烦", "真没用", "有病吧")
# MUST be syntactically anchored to a second-person target so everyday venting
# ("今天上班烦死了", "老板这个需求烦死了", "加班累死了", "你没用过这个吗", "你讨厌什么")
# is never misclassified as hostility toward the companion.
_HURT_SECOND_PERSON_RE = re.compile(
    r"(?:"
    r"讨厌你|恨你|别烦我|别理我|不想理你|别跟我说话|离我远点|"
    r"懒得搭理你|少管我|关你屁事|"
    r"(?:烦死|气死|讨厌死)你|"
    r"(?:被你|让你|叫你)(?:烦死|气死|气坏|折腾死)|"
    r"你(?:是不是)?有病吧?|"
    r"你(?:怎么(?:这么|老是|总是)?|真是?|真的|实在|太|好|很|这么|老是|总是|简直)?(?:烦死了|烦死人|太烦了|好烦|真烦|很烦|烦人|气死我了?)|"
    r"你(?:怎么(?:这么|老是|总是)?|真是?|真的|实在|太|好|很|这么|简直)(?:笨|蠢|没用|讨厌|恶心)|"
    r"你(?:别|不要|能不能别)(?:再)?(?:烦我|理我|说话|吵我|管我)"
    r")",
    re.IGNORECASE,
)
_HURT_RE = _HURT_SECOND_PERSON_RE
_HURT_IMPERATIVE_RE = re.compile(r"(?:滚开|滚蛋|滚吧|闭嘴|去死)", re.IGNORECASE)
_SELF_DIRECTED_HURT_RE = re.compile(r"我(?:自己)?(?:真笨|真蠢|真没用|好笨|好蠢|好烦|烦死了|气死了|累死了)")
_REPORTED_THIRD_PARTY_RE = re.compile(
    r"(?:他|她|老板|领导|同事|客户|甲方|老师|同学|别人|人家|对方)(?:居然|竟然|直接|还|就)?(?:让我|叫我|冲我|对我|跟我说|说我|骂我)",
    re.IGNORECASE,
)
_AVOIDANT_RE = re.compile(
    r"(?:算了吧|算了|随你吧|随便吧|随便你|没什么好说的|不想聊了|不聊了|懒得说|就那样吧|呵呵|哦。?$)",
    re.IGNORECASE,
)

SIGNAL_KINDS = frozenset({
    "neutral",
    "relaxed",
    "lively",
    "warm",
    "close",
    "affectionate",
    "avoidant",
    "hurt",
    "apology",
    "comfort",
    "apology_comfort",
})


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round4(value: float) -> float:
    return round(float(value), 4)


def _positive_tier_index(level: float) -> int:
    bounded = _clamp(float(level), 0.0, POSITIVE_MAX)
    if bounded < 0.5:
        return 0
    if bounded < 1.5:
        return 1
    if bounded < 2.5:
        return 2
    if bounded < 3.5:
        return 3
    if bounded < 4.5:
        return 4
    return 5


@dataclass(frozen=True)
class AffectSettings:
    """Configurable per-(role, user) settings for interaction affect dynamics."""

    enabled: bool = True
    positive_half_life_minutes: float = DEFAULT_POSITIVE_HALF_LIFE_MINUTES
    negative_half_life_minutes: float = DEFAULT_NEGATIVE_HALF_LIFE_MINUTES
    show_milestone: bool = True
    emotional_spill_enabled: bool = False
    emotional_spill_cooldown_minutes: int = DEFAULT_SPILL_COOLDOWN_MINUTES

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("affect enabled must be boolean")
        if type(self.show_milestone) is not bool:
            raise ValueError("show_milestone must be boolean")
        if type(self.emotional_spill_enabled) is not bool:
            raise ValueError("emotional_spill_enabled must be boolean")
        for attr in ("positive_half_life_minutes", "negative_half_life_minutes"):
            raw = getattr(self, attr)
            if type(raw) not in (int, float) or not math.isfinite(raw):
                raise ValueError(f"{attr} must be a finite number")
            if not MIN_HALF_LIFE_MINUTES <= float(raw) <= MAX_HALF_LIFE_MINUTES:
                raise ValueError(
                    f"{attr} must be between {int(MIN_HALF_LIFE_MINUTES)} and {int(MAX_HALF_LIFE_MINUTES)} minutes"
                )
            object.__setattr__(self, attr, float(raw))
        cooldown = self.emotional_spill_cooldown_minutes
        if type(cooldown) is not int or not MIN_SPILL_COOLDOWN_MINUTES <= cooldown <= MAX_SPILL_COOLDOWN_MINUTES:
            raise ValueError(
                f"emotional_spill_cooldown_minutes must be between {MIN_SPILL_COOLDOWN_MINUTES} and {MAX_SPILL_COOLDOWN_MINUTES}"
            )

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "AffectSettings":
        if not isinstance(raw, Mapping):
            return cls()
        half_life_override = raw.get("half_life_minutes")
        pos_hl = raw.get(
            "positive_half_life_minutes",
            half_life_override if half_life_override is not None else DEFAULT_POSITIVE_HALF_LIFE_MINUTES,
        )
        neg_hl = raw.get(
            "negative_half_life_minutes",
            half_life_override if half_life_override is not None else DEFAULT_NEGATIVE_HALF_LIFE_MINUTES,
        )
        cooldown = raw.get("emotional_spill_cooldown_minutes", DEFAULT_SPILL_COOLDOWN_MINUTES)
        if type(cooldown) is float and cooldown.is_integer():
            cooldown = int(cooldown)
        return cls(
            enabled=raw.get("enabled", True),
            positive_half_life_minutes=pos_hl,
            negative_half_life_minutes=neg_hl,
            show_milestone=raw.get("show_milestone", True),
            emotional_spill_enabled=raw.get("emotional_spill_enabled", False),
            emotional_spill_cooldown_minutes=cooldown,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "positive_half_life_minutes": self.positive_half_life_minutes,
            "negative_half_life_minutes": self.negative_half_life_minutes,
            "show_milestone": self.show_milestone,
            "emotional_spill_enabled": self.emotional_spill_enabled,
            "emotional_spill_cooldown_minutes": self.emotional_spill_cooldown_minutes,
        }


@dataclass(frozen=True)
class InteractionSignal:
    """Normalized turn-level emotional cue extracted from user interaction."""

    kind: str = "neutral"
    intensity: float = 1.0
    apology: bool = False
    comfort: bool = False

    def __post_init__(self) -> None:
        if self.kind not in SIGNAL_KINDS:
            raise ValueError(f"unsupported interaction signal kind: {self.kind!r}")
        if type(self.intensity) not in (int, float) or not math.isfinite(self.intensity):
            raise ValueError("interaction signal intensity must be finite")
        object.__setattr__(self, "intensity", _clamp(float(self.intensity), 0.0, 1.5))
        if type(self.apology) is not bool or type(self.comfort) is not bool:
            raise ValueError("apology and comfort flags must be boolean")


@dataclass(frozen=True)
class InteractionDynamics:
    """Bounded per-(role, user) transient affect state plus cumulative affinity."""

    role_id: str
    user_key: str
    positive_level: float = 0.0
    avoidant_level: float = 0.0
    hurt_level: float = 0.0
    affinity_score: float = 0.0
    turn_count: int = 0
    recent_repair_turns: int = 0
    updated_at: datetime | None = None
    last_spill_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.role_id, str) or not self.role_id.strip():
            raise ValueError("role_id must be a non-empty string")
        if not isinstance(self.user_key, str) or not self.user_key.strip():
            raise ValueError("user_key must be a non-empty string")
        object.__setattr__(self, "positive_level", _round4(_clamp(float(self.positive_level), 0.0, POSITIVE_MAX)))
        object.__setattr__(self, "avoidant_level", _round4(_clamp(float(self.avoidant_level), 0.0, NEGATIVE_MAX)))
        object.__setattr__(self, "hurt_level", _round4(_clamp(float(self.hurt_level), 0.0, NEGATIVE_MAX)))
        object.__setattr__(self, "affinity_score", _round4(_clamp(float(self.affinity_score), 0.0, MAX_AFFINITY_SCORE)))
        object.__setattr__(self, "turn_count", max(0, int(self.turn_count)))
        object.__setattr__(self, "recent_repair_turns", max(0, int(self.recent_repair_turns)))
        if self.updated_at is not None:
            object.__setattr__(self, "updated_at", normalize_utc(self.updated_at, field="updated_at"))
        if self.last_spill_at is not None:
            object.__setattr__(self, "last_spill_at", normalize_utc(self.last_spill_at, field="last_spill_at"))

    @property
    def positive_tier_index(self) -> int:
        return _positive_tier_index(self.positive_level)

    @property
    def positive_tier(self) -> str:
        return POSITIVE_TIERS[self.positive_tier_index]

    @property
    def negative_tier(self) -> str:
        if self.hurt_level >= ACTIVE_NEGATIVE_THRESHOLD and self.hurt_level >= self.avoidant_level:
            return "hurt"
        if self.avoidant_level >= ACTIVE_NEGATIVE_THRESHOLD:
            return "avoidant"
        return "none"

    @property
    def affect_label(self) -> str:
        if self.negative_tier != "none":
            return self.negative_tier
        return self.positive_tier

    @property
    def affect_label_zh(self) -> str:
        return AFFECT_LABEL_ZH[self.affect_label]

    def to_dict(self) -> dict[str, Any]:
        return {
            "role_id": self.role_id,
            "user_key": self.user_key,
            "positive_level": self.positive_level,
            "avoidant_level": self.avoidant_level,
            "hurt_level": self.hurt_level,
            "affinity_score": self.affinity_score,
            "turn_count": self.turn_count,
            "recent_repair_turns": self.recent_repair_turns,
            "updated_at": stamp(self.updated_at) if self.updated_at is not None else None,
            "last_spill_at": stamp(self.last_spill_at) if self.last_spill_at is not None else None,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], *, role_id: str, user_key: str) -> "InteractionDynamics":
        if not isinstance(raw, Mapping):
            return cls(role_id=role_id, user_key=user_key)
        updated_raw = raw.get("updated_at")
        spill_raw = raw.get("last_spill_at")
        updated_at = None
        last_spill_at = None
        if isinstance(updated_raw, str) and updated_raw.strip():
            try:
                updated_at = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
            except ValueError:
                updated_at = None
        if isinstance(spill_raw, str) and spill_raw.strip():
            try:
                last_spill_at = datetime.fromisoformat(spill_raw.replace("Z", "+00:00"))
            except ValueError:
                last_spill_at = None
        return cls(
            role_id=str(raw.get("role_id") or role_id),
            user_key=str(raw.get("user_key") or user_key),
            positive_level=float(raw.get("positive_level", 0.0) or 0.0),
            avoidant_level=float(raw.get("avoidant_level", 0.0) or 0.0),
            hurt_level=float(raw.get("hurt_level", 0.0) or 0.0),
            affinity_score=float(raw.get("affinity_score", 0.0) or 0.0),
            turn_count=int(raw.get("turn_count", 0) or 0),
            recent_repair_turns=int(raw.get("recent_repair_turns", 0) or 0),
            updated_at=updated_at,
            last_spill_at=last_spill_at,
        )


@dataclass(frozen=True)
class RelationshipMilestone:
    """Read-only 9-stage milestone projection for UI display and soft tone context."""

    stage_index: int
    stage_id: str
    title: str
    tone_hint: str
    affinity_score: float
    next_threshold: int | None
    progress: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage_index": self.stage_index,
            "stage_id": self.stage_id,
            "title": self.title,
            "tone_hint": self.tone_hint,
            "affinity_score": round(self.affinity_score, 1),
            "next_threshold": self.next_threshold,
            "progress": round(self.progress, 3),
        }


@dataclass(frozen=True)
class EmotionalSpillSignal:
    """Optional subtle spill cue when a character feels genuinely hurt/wronged."""

    active: bool
    kind: str = "none"
    intensity: float = 0.0
    qzone_hint: str = ""
    owner_chat_hint: str = ""
    reason: str = ""
    triggered_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "kind": self.kind,
            "intensity": round(self.intensity, 3),
            "qzone_hint": self.qzone_hint,
            "owner_chat_hint": self.owner_chat_hint,
            "reason": self.reason,
            "triggered_at": stamp(self.triggered_at) if self.triggered_at is not None else None,
        }


def _is_directed_hurt(cleaned: str) -> bool:
    """Return True only when harsh/hurtful phrasing is directed at the companion."""
    if _HURT_SECOND_PERSON_RE.search(cleaned):
        return True
    if _SELF_DIRECTED_HURT_RE.search(cleaned):
        return False
    if _HURT_IMPERATIVE_RE.search(cleaned) and not _REPORTED_THIRD_PARTY_RE.search(cleaned):
        return True
    return False


def classify_interaction_signal(
    text: str | None = None,
    *,
    explicit_kind: str | None = None,
    intensity: float = 1.0,
) -> InteractionSignal:
    """Deterministic zero-LLM turn cue classifier with explicit override support."""
    if explicit_kind is not None:
        kind = str(explicit_kind).strip().lower()
        return InteractionSignal(
            kind=kind,
            intensity=intensity,
            apology=kind in ("apology", "apology_comfort"),
            comfort=kind in ("comfort", "apology_comfort"),
        )
    cleaned = " ".join(str(text or "").split()).strip()
    if not cleaned:
        return InteractionSignal(kind="neutral", intensity=0.5)

    has_apology = bool(_APOLOGY_RE.search(cleaned))
    has_comfort = bool(_COMFORT_RE.search(cleaned))
    if has_apology and has_comfort:
        return InteractionSignal(kind="apology_comfort", intensity=intensity, apology=True, comfort=True)
    if has_apology:
        return InteractionSignal(kind="apology", intensity=intensity, apology=True, comfort=False)
    if has_comfort:
        return InteractionSignal(kind="comfort", intensity=intensity, apology=False, comfort=True)

    # Check companion-directed hurt before positive cues, never mistaking everyday
    # third-party/work venting ("今天上班烦死了") or self-criticism ("我真笨") for hostility.
    if _is_directed_hurt(cleaned):
        return InteractionSignal(kind="hurt", intensity=intensity)
    if _AVOIDANT_RE.search(cleaned) and len(cleaned) <= 24:
        return InteractionSignal(kind="avoidant", intensity=intensity)
    if _AFFECTION_RE.search(cleaned):
        return InteractionSignal(kind="affectionate", intensity=intensity)
    if _CLOSE_RE.search(cleaned):
        return InteractionSignal(kind="close", intensity=intensity)
    if _WARM_RE.search(cleaned):
        return InteractionSignal(kind="warm", intensity=intensity)
    if _LIVELY_RE.search(cleaned):
        return InteractionSignal(kind="lively", intensity=intensity)
    if _RELAXED_RE.search(cleaned):
        return InteractionSignal(kind="relaxed", intensity=intensity)
    return InteractionSignal(kind="neutral", intensity=0.5)


def decay_dynamics(
    state: InteractionDynamics,
    *,
    at: datetime,
    settings: AffectSettings | None = None,
) -> InteractionDynamics:
    """Apply exponential half-life decay toward baseline without mutating history."""
    cfg = settings or AffectSettings()
    now = normalize_utc(at, field="at")
    if state.updated_at is None or now <= state.updated_at:
        return state
    elapsed_minutes = (now - state.updated_at).total_seconds() / 60.0
    pos_factor = 0.5 ** (elapsed_minutes / cfg.positive_half_life_minutes)
    neg_factor = 0.5 ** (elapsed_minutes / cfg.negative_half_life_minutes)

    def _decay(value: float, factor: float) -> float:
        next_value = value * factor
        return 0.0 if next_value < DECAY_SNAP_EPSILON else _round4(next_value)

    decayed_hurt = _decay(state.hurt_level, neg_factor)
    decayed_avoidant = _decay(state.avoidant_level, neg_factor)
    return replace(
        state,
        positive_level=_decay(state.positive_level, pos_factor),
        avoidant_level=decayed_avoidant,
        hurt_level=decayed_hurt,
        recent_repair_turns=state.recent_repair_turns if (decayed_hurt > 0 or decayed_avoidant > 0) else 0,
        updated_at=now,
    )


def _bound_positive_step(decayed_level: float, raw_target: float) -> float:
    """Enforce both continuous <=1.0 step and discrete <=±1 positive tier change."""
    stepped = _clamp(
        raw_target,
        max(0.0, decayed_level - MAX_STEP_PER_TURN),
        min(POSITIVE_MAX, decayed_level + MAX_STEP_PER_TURN),
    )
    old_idx = _positive_tier_index(decayed_level)
    new_idx = _positive_tier_index(stepped)
    if new_idx > old_idx + 1:
        stepped = min(stepped, float(old_idx + 1) + 0.49)
    elif new_idx < old_idx - 1:
        stepped = max(stepped, max(0.0, float(old_idx - 1) - 0.49))
    return _round4(_clamp(stepped, 0.0, POSITIVE_MAX))


def _bound_negative_step(decayed_level: float, raw_target: float) -> float:
    stepped = _clamp(
        raw_target,
        max(0.0, decayed_level - MAX_STEP_PER_TURN),
        min(NEGATIVE_MAX, decayed_level + MAX_STEP_PER_TURN),
    )
    return 0.0 if stepped < DECAY_SNAP_EPSILON else _round4(stepped)


def apply_interaction_turn(
    state: InteractionDynamics,
    signal: InteractionSignal,
    *,
    at: datetime,
    settings: AffectSettings | None = None,
) -> InteractionDynamics:
    """Advance one turn with half-life decay, ±1/turn clamp, and smooth repair."""
    cfg = settings or AffectSettings()
    now = normalize_utc(at, field="at")
    decayed = decay_dynamics(state, at=now, settings=cfg)

    pos = decayed.positive_level
    av = decayed.avoidant_level
    hurt = decayed.hurt_level
    repair_turns = decayed.recent_repair_turns
    affinity_gain = 0.0

    is_apology = signal.apology or signal.kind in ("apology", "apology_comfort")
    is_comfort = signal.comfort or signal.kind in ("comfort", "apology_comfort")
    scale = _clamp(signal.intensity, 0.2, 1.5)

    if is_apology or is_comfort:
        if is_apology and is_comfort:
            factor = COMBINED_REPAIR_FACTOR
        elif is_apology:
            factor = APOLOGY_REPAIR_FACTOR
        else:
            factor = COMFORT_REPAIR_FACTOR
        had_negative = hurt > 0.0 or av > 0.0
        hurt_target = hurt * (1.0 - factor)
        av_target = av * (1.0 - factor)
        pos_lift = (0.45 if is_comfort else 0.25) * min(scale, 1.0)
        pos_target = pos + (pos_lift if hurt_target < ACTIVE_NEGATIVE_THRESHOLD else pos_lift * 0.4)
        repair_turns = (repair_turns + 1) if had_negative else repair_turns
        affinity_gain = 6.0 if had_negative else 5.0
    elif signal.kind == "hurt":
        hurt_target = hurt + 0.95 * scale
        av_target = av + 0.35 * scale
        pos_target = pos - 0.85 * scale
        repair_turns = 0
        affinity_gain = 0.0
    elif signal.kind == "avoidant":
        hurt_target = hurt
        av_target = av + 0.85 * scale
        pos_target = pos - 0.65 * scale
        repair_turns = 0
        affinity_gain = 0.0
    elif signal.kind in ("relaxed", "lively", "warm", "close", "affectionate"):
        desired_floor = {
            "relaxed": 1.0,
            "lively": 2.0,
            "warm": 3.0,
            "close": 4.0,
            "affectionate": 5.0,
        }[signal.kind]
        # Dampen positive climb while character still feels hurt so banter doesn't erase hurt instantly.
        if hurt >= ACTIVE_NEGATIVE_THRESHOLD:
            pos_target = pos + 0.25 * min(scale, 1.0)
            hurt_target = hurt * 0.92
            av_target = av * 0.88
            affinity_gain = 2.0
        else:
            delta = 0.85 * min(scale, 1.0) if pos < desired_floor else 0.25 * min(scale, 1.0)
            pos_target = min(POSITIVE_MAX, pos + delta)
            hurt_target = max(0.0, hurt - 0.15)
            av_target = max(0.0, av - 0.25)
            affinity_gain = {
                "relaxed": 4.0,
                "lively": 6.0,
                "warm": 8.0,
                "close": 10.0,
                "affectionate": 12.0,
            }[signal.kind]
    else:
        # Neutral everyday chat keeps warmth gently steady and nudges tiny positive familiarity.
        pos_target = pos + (0.15 if hurt < ACTIVE_NEGATIVE_THRESHOLD and av < ACTIVE_NEGATIVE_THRESHOLD else 0.0)
        hurt_target = hurt
        av_target = av
        affinity_gain = 2.0

    next_pos = _bound_positive_step(pos, pos_target)
    next_hurt = _bound_negative_step(hurt, hurt_target)
    next_av = _bound_negative_step(av, av_target)
    if next_hurt == 0.0 and next_av == 0.0:
        repair_turns = 0

    return InteractionDynamics(
        role_id=state.role_id,
        user_key=state.user_key,
        positive_level=next_pos,
        avoidant_level=next_av,
        hurt_level=next_hurt,
        affinity_score=min(MAX_AFFINITY_SCORE, state.affinity_score + affinity_gain),
        turn_count=state.turn_count + 1,
        recent_repair_turns=repair_turns,
        updated_at=now,
        last_spill_at=state.last_spill_at,
    )


def project_relationship_milestone(state: InteractionDynamics) -> RelationshipMilestone:
    """Project cumulative affinity onto 9 read-only milestone stages (never a hard gate)."""
    score = _clamp(float(state.affinity_score), 0.0, MAX_AFFINITY_SCORE)
    stage_idx = 0
    for idx, (_sid, _title, threshold, _hint) in enumerate(MILESTONE_STAGES):
        if score >= threshold:
            stage_idx = idx
    stage_id, title, current_floor, tone_hint = MILESTONE_STAGES[stage_idx]
    if stage_idx + 1 < len(MILESTONE_STAGES):
        next_threshold = MILESTONE_STAGES[stage_idx + 1][2]
        span = max(1, next_threshold - current_floor)
        progress = _clamp((score - current_floor) / span, 0.0, 1.0)
    else:
        next_threshold = None
        progress = 1.0
    return RelationshipMilestone(
        stage_index=stage_idx + 1,
        stage_id=stage_id,
        title=title,
        tone_hint=tone_hint,
        affinity_score=score,
        next_threshold=next_threshold,
        progress=progress,
    )


def evaluate_emotional_spill(
    state: InteractionDynamics,
    *,
    at: datetime,
    settings: AffectSettings | None = None,
) -> EmotionalSpillSignal:
    """Evaluate whether a gentle, optional emotional spill signal is active.

    Default is strictly OFF (``settings.emotional_spill_enabled == False``).
    Never exposes user names or private quotes; emits only subtle self-mood hints.
    """
    cfg = settings or AffectSettings()
    if not cfg.enabled or not cfg.emotional_spill_enabled:
        return EmotionalSpillSignal(active=False, reason="disabled")
    now = normalize_utc(at, field="at")
    decayed = decay_dynamics(state, at=now, settings=cfg)
    if decayed.last_spill_at is not None:
        cooldown = timedelta(minutes=cfg.emotional_spill_cooldown_minutes)
        if now - decayed.last_spill_at < cooldown:
            return EmotionalSpillSignal(active=False, reason="cooldown")
    if decayed.hurt_level >= 1.4:
        return EmotionalSpillSignal(
            active=True,
            kind="hurt",
            intensity=min(1.0, decayed.hurt_level / NEGATIVE_MAX),
            qzone_hint="心里还带着一点闷闷的小委屈，可以发一条含蓄、不指名道姓的心情碎片。",
            owner_chat_hint="心里还有点小委屈，可以轻描淡写撒娇倾诉，不放大指责。",
            reason="hurt_threshold_reached",
            triggered_at=now,
        )
    if decayed.avoidant_level >= 1.5 and decayed.hurt_level >= 0.85:
        return EmotionalSpillSignal(
            active=True,
            kind="avoidant",
            intensity=min(1.0, decayed.avoidant_level / NEGATIVE_MAX),
            qzone_hint="此刻有点提不起劲，适合发一句安静、含蓄的日常心情。",
            owner_chat_hint="情绪略显低落疏离，可以轻声吐露一点没来由的闷气。",
            reason="avoidant_hurt_combo",
            triggered_at=now,
        )
    return EmotionalSpillSignal(active=False, reason="calm")


class AffectDynamicsStore:
    """Backward-compatible SQLite persistence backed by ``runtime_metadata``."""

    def __init__(self, runtime) -> None:
        self.runtime = runtime

    def _pair_digest(self, role_id: str, user_key: str, *, bot_id: str = "") -> str:
        installation_id = getattr(self.runtime, "installation_id", "") or ""
        return digest([installation_id, str(bot_id or ""), str(role_id), str(user_key)])

    def _state_key(self, role_id: str, user_key: str, *, bot_id: str = "") -> str:
        return STATE_KEY_PREFIX + self._pair_digest(role_id, user_key, bot_id=bot_id)

    def _settings_key(self, role_id: str, user_key: str, *, bot_id: str = "") -> str:
        return SETTINGS_KEY_PREFIX + self._pair_digest(role_id, user_key, bot_id=bot_id)

    def _read_json(self, key: str) -> dict[str, Any] | None:
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
        if row is None:
            return None
        try:
            loaded = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return loaded if isinstance(loaded, dict) else None

    def _write_json(self, key: str, payload: Mapping[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, encoded),
            )

    def read_settings_with_revision(
        self,
        role_id: str,
        user_key: str,
        *,
        bot_id: str = "",
    ) -> tuple[AffectSettings, int]:
        raw = self._read_json(self._settings_key(role_id, user_key, bot_id=bot_id))
        if raw is None:
            return AffectSettings(), 0
        rev_raw = raw.get("_revision", 0)
        revision = rev_raw if type(rev_raw) is int and rev_raw >= 0 else 0
        try:
            return AffectSettings.from_mapping(raw), revision
        except ValueError:
            return AffectSettings(), revision

    def read_settings(self, role_id: str, user_key: str, *, bot_id: str = "") -> AffectSettings:
        settings, _ = self.read_settings_with_revision(role_id, user_key, bot_id=bot_id)
        return settings

    def write_settings(
        self,
        role_id: str,
        user_key: str,
        changes: AffectSettings | Mapping[str, Any],
        *,
        bot_id: str = "",
    ) -> AffectSettings:
        with self.runtime.transaction():
            current_settings, current_rev = self.read_settings_with_revision(role_id, user_key, bot_id=bot_id)
            if isinstance(changes, AffectSettings):
                validated = changes
            elif isinstance(changes, Mapping):
                merged = {**current_settings.to_dict(), **changes}
                validated = AffectSettings.from_mapping(merged)
            else:
                raise ValueError("affect settings changes must be a mapping or AffectSettings")
            payload = {**validated.to_dict(), "_revision": current_rev + 1}
            self._write_json(self._settings_key(role_id, user_key, bot_id=bot_id), payload)
            return validated

    def bump_settings_revision(self, role_id: str, user_key: str, *, bot_id: str = "") -> int:
        with self.runtime.transaction():
            current_settings, current_rev = self.read_settings_with_revision(role_id, user_key, bot_id=bot_id)
            next_rev = current_rev + 1
            payload = {**current_settings.to_dict(), "_revision": next_rev}
            self._write_json(self._settings_key(role_id, user_key, bot_id=bot_id), payload)
            return next_rev

    def read_state(
        self,
        role_id: str,
        user_key: str,
        *,
        bot_id: str = "",
        at: datetime | None = None,
    ) -> InteractionDynamics:
        raw = self._read_json(self._state_key(role_id, user_key, bot_id=bot_id))
        state = (
            InteractionDynamics.from_dict(raw, role_id=role_id, user_key=user_key)
            if raw is not None
            else InteractionDynamics(role_id=role_id, user_key=user_key)
        )
        if at is not None:
            settings = self.read_settings(role_id, user_key, bot_id=bot_id)
            return decay_dynamics(state, at=at, settings=settings)
        return state

    def save_state(self, state: InteractionDynamics, *, bot_id: str = "") -> InteractionDynamics:
        self._write_json(self._state_key(state.role_id, state.user_key, bot_id=bot_id), state.to_dict())
        return state

    def record_turn(
        self,
        role_id: str,
        user_key: str,
        *,
        text: str | None = None,
        signal: InteractionSignal | None = None,
        at: datetime,
        bot_id: str = "",
        platform: str = "",
        scope: str = "private",
        session_id: str = "",
    ) -> tuple[InteractionDynamics, InteractionSignal]:
        resolved = signal if isinstance(signal, InteractionSignal) else classify_interaction_signal(text)
        with self.runtime.transaction():
            settings = self.read_settings(role_id, user_key, bot_id=bot_id)
            current = self.read_state(role_id, user_key, bot_id=bot_id)
            if not settings.enabled:
                return decay_dynamics(current, at=at, settings=settings), resolved
            if current.updated_at is not None:
                at = max(at, current.updated_at)
            updated = apply_interaction_turn(current, resolved, at=at, settings=settings)
            self.save_state(updated, bot_id=bot_id)
        if resolved.kind != "neutral" or updated.turn_count != current.turn_count:
            try:
                from .emotion_event_bridge import (
                    build_affect_turn_emotion_event,
                    shared_emotion_event_bridge,
                )
                event = build_affect_turn_emotion_event(
                    role_id=role_id,
                    user_key=user_key,
                    signal=resolved,
                    before_state=current,
                    after_state=updated,
                    at=at,
                    bot_id=bot_id,
                    platform=platform,
                    scope=scope,
                    session_id=session_id,
                )
                shared_emotion_event_bridge().publish(event)
            except Exception:
                pass
        return updated, resolved

    def reset_state(
        self,
        role_id: str,
        user_key: str,
        *,
        at: datetime,
        bot_id: str = "",
        keep_affinity: bool = True,
    ) -> InteractionDynamics:
        current = self.read_state(role_id, user_key, bot_id=bot_id)
        reset = InteractionDynamics(
            role_id=role_id,
            user_key=user_key,
            positive_level=0.0,
            avoidant_level=0.0,
            hurt_level=0.0,
            affinity_score=current.affinity_score if keep_affinity else 0.0,
            turn_count=current.turn_count if keep_affinity else 0,
            recent_repair_turns=0,
            updated_at=normalize_utc(at, field="at"),
            last_spill_at=current.last_spill_at,
        )
        return self.save_state(reset, bot_id=bot_id)

    def mark_spill_emitted(
        self,
        role_id: str,
        user_key: str,
        *,
        at: datetime,
        bot_id: str = "",
    ) -> InteractionDynamics:
        now = normalize_utc(at, field="at")
        current = self.read_state(role_id, user_key, bot_id=bot_id, at=now)
        updated = replace(current, last_spill_at=now)
        return self.save_state(updated, bot_id=bot_id)


def pair_from_context(context) -> tuple[str, str, str] | None:
    """Extract ``(role_id, user_key, bot_id)`` from a private TaskContext, else None."""
    try:
        from companion_v2.foundation.refs import ScopeKind, SubjectKind
        if context is None or context.scope.kind is not ScopeKind.PRIVATE:
            return None
        subject = context.actor.subject
        if subject.kind is not SubjectKind.HUMAN:
            return None
        role_id = context.role_binding.role.subject_id
        user_key = subject.subject_id
        bot_id = context.scope.bot_id or ""
        if not role_id or not user_key:
            return None
        return role_id, user_key, bot_id
    except Exception:
        return None


def emotional_spill_context_for(runtime, context, at: datetime) -> EmotionalSpillSignal:
    """Read optional emotional spill signal for a private context (default inactive)."""
    pair = pair_from_context(context)
    if pair is None or runtime is None:
        return EmotionalSpillSignal(active=False, reason="no_private_pair")
    role_id, user_key, bot_id = pair
    store = AffectDynamicsStore(runtime)
    settings = store.read_settings(role_id, user_key, bot_id=bot_id)
    state = store.read_state(role_id, user_key, bot_id=bot_id)
    return evaluate_emotional_spill(state, at=at, settings=settings)


__all__ = [
    "ACTIVE_NEGATIVE_THRESHOLD",
    "AFFECT_LABELS",
    "AFFECT_LABEL_ZH",
    "APOLOGY_REPAIR_FACTOR",
    "AffectDynamicsStore",
    "AffectSettings",
    "COMBINED_REPAIR_FACTOR",
    "COMFORT_REPAIR_FACTOR",
    "DECAY_SNAP_EPSILON",
    "DEFAULT_NEGATIVE_HALF_LIFE_MINUTES",
    "DEFAULT_POSITIVE_HALF_LIFE_MINUTES",
    "DEFAULT_SPILL_COOLDOWN_MINUTES",
    "EmotionalSpillSignal",
    "InteractionDynamics",
    "InteractionSignal",
    "MAX_AFFINITY_SCORE",
    "MAX_HALF_LIFE_MINUTES",
    "MAX_STEP_PER_TURN",
    "MILESTONE_STAGES",
    "MIN_HALF_LIFE_MINUTES",
    "NEGATIVE_MAX",
    "NEGATIVE_TIERS",
    "POSITIVE_MAX",
    "POSITIVE_TIERS",
    "RelationshipMilestone",
    "SIGNAL_KINDS",
    "apply_interaction_turn",
    "classify_interaction_signal",
    "decay_dynamics",
    "emotional_spill_context_for",
    "evaluate_emotional_spill",
    "pair_from_context",
    "project_relationship_milestone",
]
