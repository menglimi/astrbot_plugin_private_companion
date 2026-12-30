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

from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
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

# 5 orthogonal continuous micro-emotion axes [0.0, 1.0] (never mutually exclusive)
MICRO_EMOTION_AXES: tuple[str, ...] = (
    "warmth",
    "playfulness",
    "mild_friction",
    "guarded_bashful",
    "expectation_tension",
)
MICRO_EMOTION_HALF_LIFE_MINUTES: dict[str, float] = {
    "warmth": 90.0,
    "playfulness": 25.0,
    "mild_friction": 35.0,
    "guarded_bashful": 40.0,
    "expectation_tension": 30.0,
}
MAX_PIGGYBACK_AXIS_DELTA = 0.35
MIN_EXPECTATION_TTL_MINUTES = 20
MAX_EXPECTATION_TTL_MINUTES = 45
MAX_EXPECTATION_CUE_CHARS = 120
PREV_EXPECTATION_OUTCOMES = frozenset({"met", "playful_deflect", "missed", "none"})
RELATIONSHIP_AXIS_NAMES: tuple[str, ...] = ("familiarity", "trust", "resonance")
MAX_RELATIONSHIP_AXIS_VALUE = 100.0
MAX_RELATIONSHIP_MILESTONES = 8
MAX_MILESTONE_SUMMARY_CHARS = 120
SLOW_BURN_DAILY_CAPS: dict[str, float] = {
    "familiarity": 8.0,
    "trust": 3.5,
    "resonance": 2.0,
}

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

# Authoritative mapping from Laya / PrototypeRouter `affect_interaction_cue`
# (and fallback `turn_posture`/`turn_tone`) to bounded `InteractionSignal`.
_AFFECT_CUE_TO_SIGNAL_KIND: dict[str, str] = {
    "neutral": "neutral",
    "warm_affection": "warm",
    "playful_banter": "lively",
    "apology": "apology",
    "comfort": "comfort",
    "avoidant_cool": "avoidant",
    "hurt_directed": "hurt",
}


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


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class MicroEmotionVector:
    """Five orthogonal continuous micro-emotions in [0.0, 1.0] allowing mixed states."""

    warmth: float = 0.0
    playfulness: float = 0.0
    mild_friction: float = 0.0
    guarded_bashful: float = 0.0
    expectation_tension: float = 0.0

    def __post_init__(self) -> None:
        for axis in MICRO_EMOTION_AXES:
            val = _safe_float(getattr(self, axis), 0.0)
            object.__setattr__(self, axis, _round4(_clamp(val, 0.0, 1.0)))

    @property
    def is_mixed(self) -> bool:
        has_warm_or_play = self.warmth >= 0.25 or self.playfulness >= 0.25
        has_tension = self.mild_friction >= 0.25 or self.guarded_bashful >= 0.25
        return has_warm_or_play and has_tension

    def active_axes(self, threshold: float = 0.20) -> tuple[str, ...]:
        return tuple(axis for axis in MICRO_EMOTION_AXES if getattr(self, axis) >= threshold)

    def to_dict(self) -> dict[str, float]:
        return {axis: getattr(self, axis) for axis in MICRO_EMOTION_AXES}

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "MicroEmotionVector":
        if not isinstance(raw, Mapping):
            return cls()
        return cls(**{axis: _safe_float(raw.get(axis, 0.0), 0.0) for axis in MICRO_EMOTION_AXES})


@dataclass(frozen=True)
class ActiveExpectation:
    """Single-slot short-lived interpersonal micro-expectation (TTL 20-45 minutes)."""

    cue: str
    created_at: datetime
    ttl_minutes: int = 30

    def __post_init__(self) -> None:
        cleaned = re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(self.cue or "")).strip()[:MAX_EXPECTATION_CUE_CHARS]
        if not cleaned:
            raise ValueError("active expectation cue must be non-empty")
        object.__setattr__(self, "cue", cleaned)
        object.__setattr__(self, "created_at", normalize_utc(self.created_at, field="created_at"))
        ttl = int(self.ttl_minutes)
        object.__setattr__(
            self,
            "ttl_minutes",
            max(MIN_EXPECTATION_TTL_MINUTES, min(MAX_EXPECTATION_TTL_MINUTES, ttl)),
        )

    def is_expired(self, at: datetime) -> bool:
        now = normalize_utc(at, field="at")
        return now >= self.created_at + timedelta(minutes=self.ttl_minutes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cue": self.cue,
            "created_at": stamp(self.created_at),
            "ttl_minutes": self.ttl_minutes,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "ActiveExpectation | None":
        if not isinstance(raw, Mapping):
            return None
        cue = str(raw.get("cue") or "").strip()
        created_raw = raw.get("created_at")
        if not cue or not isinstance(created_raw, str) or not created_raw.strip():
            return None
        try:
            created = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        ttl_raw = raw.get("ttl_minutes", raw.get("ttl_min", 30))
        try:
            ttl = int(ttl_raw)
        except (TypeError, ValueError):
            ttl = 30
        return cls(cue=cue, created_at=created, ttl_minutes=ttl)


@dataclass(frozen=True)
class RelationshipAxes:
    """Three orthogonal long-term relationship axes in [0.0, 100.0]."""

    familiarity: float = 0.0
    trust: float = 0.0
    resonance: float = 0.0

    def __post_init__(self) -> None:
        for axis in RELATIONSHIP_AXIS_NAMES:
            val = _safe_float(getattr(self, axis), 0.0)
            object.__setattr__(self, axis, _round4(_clamp(val, 0.0, MAX_RELATIONSHIP_AXIS_VALUE)))

    def to_dict(self) -> dict[str, float]:
        return {axis: getattr(self, axis) for axis in RELATIONSHIP_AXIS_NAMES}

    @classmethod
    def from_legacy_affinity(cls, affinity_score: float) -> "RelationshipAxes":
        ratio = _clamp(_safe_float(affinity_score, 0.0) / MAX_AFFINITY_SCORE, 0.0, 1.0)
        return cls(
            familiarity=_round4(min(MAX_RELATIONSHIP_AXIS_VALUE, ratio * 115.0)),
            trust=_round4(ratio * 100.0),
            resonance=_round4(ratio * 90.0),
        )

    @classmethod
    def from_mapping(
        cls,
        raw: Mapping[str, Any] | None,
        *,
        legacy_affinity: float = 0.0,
    ) -> "RelationshipAxes":
        if not isinstance(raw, Mapping):
            return cls.from_legacy_affinity(legacy_affinity) if legacy_affinity > 0.0 else cls()
        return cls(**{axis: _safe_float(raw.get(axis, 0.0), 0.0) for axis in RELATIONSHIP_AXIS_NAMES})


@dataclass(frozen=True)
class MilestoneLedgerEntry:
    """Immutable narrative anchor celebrating a genuine relationship turning point."""

    milestone_id: str
    summary: str
    axis: str = "resonance"
    unlocked_at: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __post_init__(self) -> None:
        mid = re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(self.milestone_id or "")).strip()[:64]
        summary = re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(self.summary or "")).strip()[:MAX_MILESTONE_SUMMARY_CHARS]
        if not mid or not summary:
            raise ValueError("milestone_id and summary must be non-empty")
        axis = str(self.axis or "resonance").strip().lower()
        if axis not in RELATIONSHIP_AXIS_NAMES:
            axis = "resonance"
        object.__setattr__(self, "milestone_id", mid)
        object.__setattr__(self, "summary", summary)
        object.__setattr__(self, "axis", axis)
        object.__setattr__(self, "unlocked_at", normalize_utc(self.unlocked_at, field="unlocked_at"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "milestone_id": self.milestone_id,
            "summary": self.summary,
            "axis": self.axis,
            "unlocked_at": stamp(self.unlocked_at),
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "MilestoneLedgerEntry | None":
        if not isinstance(raw, Mapping):
            return None
        mid = str(raw.get("milestone_id") or "").strip()
        summary = str(raw.get("summary") or "").strip()
        ts_raw = raw.get("unlocked_at")
        if not mid or not summary or not isinstance(ts_raw, str):
            return None
        try:
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        return cls(milestone_id=mid, summary=summary, axis=str(raw.get("axis") or "resonance"), unlocked_at=ts)


@dataclass(frozen=True)
class PiggybackAppraisal:
    """Compact ~25-token structured JSON piggyback update from an existing LLM turn."""

    appraisal_delta: Mapping[str, float]
    expectation_cue: str = ""
    expectation_ttl_minutes: int = 30
    prev_expectation_outcome: str = "none"
    milestone_summary: str = ""
    milestone_axis: str = "resonance"


@dataclass(frozen=True)
class AffectSettings:
    """Configurable per-(role, user) settings for interaction affect dynamics."""

    enabled: bool = True
    positive_half_life_minutes: float = DEFAULT_POSITIVE_HALF_LIFE_MINUTES
    negative_half_life_minutes: float = DEFAULT_NEGATIVE_HALF_LIFE_MINUTES
    show_milestone: bool = True
    emotional_spill_enabled: bool = False
    emotional_spill_cooldown_minutes: int = DEFAULT_SPILL_COOLDOWN_MINUTES
    relationship_slow_burn_enabled: bool = False

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("affect enabled must be boolean")
        if type(self.show_milestone) is not bool:
            raise ValueError("show_milestone must be boolean")
        if type(self.emotional_spill_enabled) is not bool:
            raise ValueError("emotional_spill_enabled must be boolean")
        if type(self.relationship_slow_burn_enabled) is not bool:
            raise ValueError("relationship_slow_burn_enabled must be boolean")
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
            relationship_slow_burn_enabled=raw.get("relationship_slow_burn_enabled", False),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "positive_half_life_minutes": self.positive_half_life_minutes,
            "negative_half_life_minutes": self.negative_half_life_minutes,
            "show_milestone": self.show_milestone,
            "emotional_spill_enabled": self.emotional_spill_enabled,
            "emotional_spill_cooldown_minutes": self.emotional_spill_cooldown_minutes,
            "relationship_slow_burn_enabled": self.relationship_slow_burn_enabled,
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
    """Bounded per-(role, user) transient affect state plus 5-axis micro-emotions & 3-axis relationship."""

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
    micro_emotions: MicroEmotionVector = MicroEmotionVector()
    active_expectation: ActiveExpectation | None = None
    relationship_axes: RelationshipAxes = RelationshipAxes()
    milestones: tuple[MilestoneLedgerEntry, ...] = ()
    daily_gain_date: str = ""
    daily_axis_gains: tuple[tuple[str, float], ...] = ()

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
        if not isinstance(self.micro_emotions, MicroEmotionVector):
            object.__setattr__(self, "micro_emotions", MicroEmotionVector.from_mapping(self.micro_emotions))
        if not isinstance(self.relationship_axes, RelationshipAxes):
            object.__setattr__(self, "relationship_axes", RelationshipAxes.from_mapping(self.relationship_axes))
        object.__setattr__(self, "milestones", tuple(self.milestones[:MAX_RELATIONSHIP_MILESTONES]))
        object.__setattr__(self, "daily_gain_date", str(self.daily_gain_date or "")[:16])
        if isinstance(self.daily_axis_gains, Mapping):
            gains = tuple(
                (k, _round4(max(0.0, float(v))))
                for k, v in sorted(self.daily_axis_gains.items())
                if k in RELATIONSHIP_AXIS_NAMES
            )
            object.__setattr__(self, "daily_axis_gains", gains)

    def daily_gain_map(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.daily_axis_gains if k in RELATIONSHIP_AXIS_NAMES}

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
            "micro_emotions": self.micro_emotions.to_dict(),
            "active_expectation": self.active_expectation.to_dict() if self.active_expectation is not None else None,
            "relationship_axes": self.relationship_axes.to_dict(),
            "milestones": [m.to_dict() for m in self.milestones],
            "daily_gain_date": self.daily_gain_date,
            "daily_axis_gains": self.daily_gain_map(),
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
        affinity = _safe_float(raw.get("affinity_score", 0.0), 0.0)
        raw_milestones = raw.get("milestones")
        parsed_milestones: list[MilestoneLedgerEntry] = []
        if isinstance(raw_milestones, list):
            for item in raw_milestones[:MAX_RELATIONSHIP_MILESTONES]:
                parsed = MilestoneLedgerEntry.from_mapping(item)
                if parsed is not None:
                    parsed_milestones.append(parsed)
        raw_daily = raw.get("daily_axis_gains")
        daily_gains: tuple[tuple[str, float], ...] = ()
        if isinstance(raw_daily, Mapping):
            daily_gains = tuple(
                (k, _round4(max(0.0, _safe_float(v, 0.0))))
                for k, v in sorted(raw_daily.items())
                if k in RELATIONSHIP_AXIS_NAMES
            )
        return cls(
            role_id=str(raw.get("role_id") or role_id),
            user_key=str(raw.get("user_key") or user_key),
            positive_level=_safe_float(raw.get("positive_level", 0.0), 0.0),
            avoidant_level=_safe_float(raw.get("avoidant_level", 0.0), 0.0),
            hurt_level=_safe_float(raw.get("hurt_level", 0.0), 0.0),
            affinity_score=affinity,
            turn_count=max(0, _safe_int(raw.get("turn_count", 0), 0)),
            recent_repair_turns=max(0, _safe_int(raw.get("recent_repair_turns", 0), 0)),
            updated_at=updated_at,
            last_spill_at=last_spill_at,
            micro_emotions=MicroEmotionVector.from_mapping(raw.get("micro_emotions")),
            active_expectation=ActiveExpectation.from_mapping(raw.get("active_expectation")),
            relationship_axes=RelationshipAxes.from_mapping(
                raw.get("relationship_axes"),
                legacy_affinity=affinity,
            ),
            milestones=tuple(parsed_milestones),
            daily_gain_date=str(raw.get("daily_gain_date") or ""),
            daily_axis_gains=daily_gains,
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


def _signal_from_cue(cue: str | None, *, intensity: float = 1.0) -> InteractionSignal | None:
    if not isinstance(cue, str) or not cue.strip():
        return None
    normalized = cue.strip().lower()
    if normalized in SIGNAL_KINDS:
        return InteractionSignal(
            kind=normalized,
            intensity=0.5 if normalized == "neutral" else intensity,
            apology=normalized in ("apology", "apology_comfort"),
            comfort=normalized in ("comfort", "apology_comfort"),
        )
    mapped = _AFFECT_CUE_TO_SIGNAL_KIND.get(normalized)
    if mapped is None:
        return None
    return InteractionSignal(
        kind=mapped,
        intensity=0.5 if mapped == "neutral" else intensity,
        apology=mapped == "apology",
        comfort=mapped == "comfort",
    )


def classify_interaction_signal(
    text: str | None = None,
    *,
    explicit_kind: str | None = None,
    intensity: float = 1.0,
    turn_intent_bundle: Any = None,
    turn_semantics: Mapping[str, Any] | None = None,
    prototype_router: Any = None,
    query_vector: Any = None,
) -> InteractionSignal:
    """Resolve turn-level affect cue via Laya/CEP semantics or Embedding prototypes.

    Replaces the legacy 210-branch regex heuristics with strict semantic authority
    and Fail-Open ``neutral`` safety when neither Laya nor an Embedding prototype
    vector is available, eliminating false positives such as:
    - ``"不好意思问下这题怎么解"`` -> ``neutral`` (never ``apology``)
    - ``"这家店一点都不好吃"`` -> ``neutral`` (never ``warm``)
    - ``"随便吧"`` -> ``neutral`` (never ``avoidant``)
    """
    if explicit_kind is not None:
        kind = str(explicit_kind).strip().lower()
        return InteractionSignal(
            kind=kind,
            intensity=intensity,
            apology=kind in ("apology", "apology_comfort"),
            comfort=kind in ("comfort", "apology_comfort"),
        )

    # 1. Authoritative Laya / PrototypeRouter TurnIntentBundle head.
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative:
        if bundle.has_head("affect_interaction_cue") and bundle.affect_interaction_cue is not None:
            resolved = _signal_from_cue(bundle.affect_interaction_cue, intensity=intensity)
            if resolved is not None:
                return resolved
        # Secondary derivation from core posture/tone heads when affect head was not mounted.
        if bundle.turn_posture == "hostile":
            return InteractionSignal(kind="hurt", intensity=intensity)
        if bundle.turn_tone == "distant":
            return InteractionSignal(kind="avoidant", intensity=intensity)
        if bundle.turn_tone == "warm":
            return InteractionSignal(kind="warm", intensity=intensity)
        if bundle.turn_tone == "playful" or bundle.turn_posture == "playful":
            return InteractionSignal(kind="lively", intensity=intensity)
        return InteractionSignal(kind="neutral", intensity=0.5)

    # 2. Shared CEP v1 `turn_semantics.v1` snapshot (zero duplicate parsing).
    if isinstance(turn_semantics, Mapping) and turn_semantics.get("source") in {"laya_bundle", "prototype_router"}:
        cue_sig = _signal_from_cue(turn_semantics.get("affect_interaction_cue"), intensity=intensity)
        if cue_sig is not None:
            return cue_sig
        posture = str(turn_semantics.get("turn_posture") or "").strip().lower()
        tone = str(turn_semantics.get("turn_tone") or "").strip().lower()
        if posture == "hostile":
            return InteractionSignal(kind="hurt", intensity=intensity)
        if tone == "distant":
            return InteractionSignal(kind="avoidant", intensity=intensity)
        if tone == "warm":
            return InteractionSignal(kind="warm", intensity=intensity)
        if tone == "playful" or posture == "playful":
            return InteractionSignal(kind="lively", intensity=intensity)
        return InteractionSignal(kind="neutral", intensity=0.5)

    # 3. Zero-LLM <0.3ms Embedding Semantic Prototype Router offline fallback.
    if prototype_router is not None and query_vector is not None:
        route_fn = getattr(prototype_router, "route_vector", None)
        if callable(route_fn):
            match = route_fn(query_vector)
            if getattr(match, "matched", False) and getattr(match, "route", None):
                proto_sig = _signal_from_cue(str(match.route), intensity=intensity)
                if proto_sig is not None:
                    return proto_sig

    # 4. Strict Fail-Open: never guess affect from hand-written regexes.
    del text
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
    decayed_micro_kwargs: dict[str, float] = {}
    for axis in MICRO_EMOTION_AXES:
        hl = MICRO_EMOTION_HALF_LIFE_MINUTES[axis]
        axis_factor = 0.5 ** (elapsed_minutes / hl)
        decayed_micro_kwargs[axis] = _decay(getattr(state.micro_emotions, axis), axis_factor)
    next_expectation = state.active_expectation
    if next_expectation is not None and next_expectation.is_expired(now):
        next_expectation = None
        decayed_micro_kwargs["expectation_tension"] = _decay(
            decayed_micro_kwargs["expectation_tension"],
            0.5,
        )
    return replace(
        state,
        positive_level=_decay(state.positive_level, pos_factor),
        avoidant_level=decayed_avoidant,
        hurt_level=decayed_hurt,
        recent_repair_turns=state.recent_repair_turns if (decayed_hurt > 0 or decayed_avoidant > 0) else 0,
        updated_at=now,
        micro_emotions=MicroEmotionVector(**decayed_micro_kwargs),
        active_expectation=next_expectation,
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

    # Synchronize orthogonal 5-axis micro-emotions without letting mild friction erase warmth.
    m = decayed.micro_emotions
    mw = m.warmth
    mp = m.playfulness
    mf = m.mild_friction
    mg = m.guarded_bashful
    me = m.expectation_tension
    if is_apology or is_comfort:
        mw = min(1.0, mw + 0.16 * min(scale, 1.0))
        mf = max(0.0, mf * (1.0 - factor))
        mg = max(0.0, mg * 0.85)
    elif signal.kind == "hurt":
        mf = min(1.0, mf + 0.25 * min(scale, 1.0))
        mg = min(1.0, mg + 0.20 * min(scale, 1.0))
        # Preserve warm undercurrent unless hurt escalates deeply
        mw = max(0.0, mw - 0.10 * min(scale, 1.0))
    elif signal.kind == "avoidant":
        mf = min(1.0, mf + 0.18 * min(scale, 1.0))
        mg = min(1.0, mg + 0.18 * min(scale, 1.0))
    elif signal.kind == "lively":
        mp = min(1.0, mp + 0.22 * min(scale, 1.0))
        mw = min(1.0, mw + 0.10 * min(scale, 1.0))
    elif signal.kind in ("warm", "close", "affectionate"):
        mw = min(1.0, mw + 0.18 * min(scale, 1.0))
        if cfg.relationship_slow_burn_enabled and decayed.relationship_axes.trust < 35.0:
            mg = min(1.0, mg + 0.12 * min(scale, 1.0))
    elif signal.kind == "relaxed":
        mw = min(1.0, mw + 0.10 * min(scale, 1.0))
        mf = max(0.0, mf - 0.06)

    next_axes, next_day, next_daily_gains = _advance_relationship_axes(
        decayed,
        signal=signal,
        is_repair=(is_apology or is_comfort),
        at=now,
        settings=cfg,
    )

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
        micro_emotions=MicroEmotionVector(
            warmth=mw,
            playfulness=mp,
            mild_friction=mf,
            guarded_bashful=mg,
            expectation_tension=me,
        ),
        active_expectation=decayed.active_expectation,
        relationship_axes=next_axes,
        milestones=decayed.milestones,
        daily_gain_date=next_day,
        daily_axis_gains=next_daily_gains,
    )


def _apply_relationship_axis_deltas(
    state: InteractionDynamics,
    raw_deltas: Mapping[str, float],
    *,
    at: datetime,
    settings: AffectSettings,
) -> tuple[RelationshipAxes, str, tuple[tuple[str, float], ...]]:
    """Apply positive axis deltas honoring optional slow-burn daily caps and saturation."""
    today = at.date().isoformat()
    daily_used = state.daily_gain_map() if state.daily_gain_date == today else {
        axis: 0.0 for axis in RELATIONSHIP_AXIS_NAMES
    }
    updated_vals = state.relationship_axes.to_dict()
    for axis in RELATIONSHIP_AXIS_NAMES:
        gain = max(0.0, _safe_float(raw_deltas.get(axis, 0.0), 0.0))
        if gain <= 0.0:
            continue
        if settings.relationship_slow_burn_enabled:
            cap = SLOW_BURN_DAILY_CAPS[axis]
            used = daily_used.get(axis, 0.0)
            remaining = max(0.0, cap - used)
            if remaining <= 0.0:
                gain = 0.0
            else:
                # Diminishing returns as today's cap fills up so spamming casual chat cannot speedrun trust/resonance.
                saturation = 1.0 / (1.0 + (used / max(0.5, cap * 0.45)))
                gain = min(remaining, gain * saturation)
        updated_vals[axis] = _round4(min(MAX_RELATIONSHIP_AXIS_VALUE, updated_vals[axis] + gain))
        daily_used[axis] = _round4(daily_used.get(axis, 0.0) + gain)
    gains_tuple = tuple((k, daily_used[k]) for k in RELATIONSHIP_AXIS_NAMES)
    return RelationshipAxes(**updated_vals), today, gains_tuple


def _advance_relationship_axes(
    state: InteractionDynamics,
    *,
    signal: InteractionSignal,
    is_repair: bool,
    at: datetime,
    settings: AffectSettings,
) -> tuple[RelationshipAxes, str, tuple[tuple[str, float], ...]]:
    """Advance 3 orthogonal relationship axes with optional slow-burn daily caps & diminishing returns."""
    raw_deltas = {"familiarity": 0.6, "trust": 0.0, "resonance": 0.0}
    if is_repair:
        raw_deltas = {"familiarity": 0.6, "trust": 1.1, "resonance": 0.9}
    elif signal.kind in ("warm", "close", "affectionate"):
        raw_deltas = {"familiarity": 1.1, "trust": 0.85, "resonance": 0.75}
    elif signal.kind in ("lively", "relaxed"):
        raw_deltas = {"familiarity": 1.0, "trust": 0.45, "resonance": 0.35}
    elif signal.kind in ("hurt", "avoidant"):
        raw_deltas = {"familiarity": 0.15, "trust": 0.0, "resonance": 0.0}
    return _apply_relationship_axis_deltas(state, raw_deltas, at=at, settings=settings)


def slow_burn_guarded_floor(
    state: InteractionDynamics,
    settings: AffectSettings | None = None,
) -> float:
    """Dynamic baseline guardedness for slow-burn mode that relaxes as trust/resonance/milestones grow."""
    cfg = settings or AffectSettings()
    if not cfg.relationship_slow_burn_enabled:
        return 0.0
    axes = state.relationship_axes
    progress = _clamp(
        (axes.trust * 0.45 + axes.resonance * 0.40 + len(state.milestones) * 4.5) / 60.0,
        0.0,
        1.0,
    )
    return _round4(max(0.0, 0.38 * (1.0 - progress)))


def parse_piggyback_appraisal(raw: Mapping[str, Any] | str | None) -> PiggybackAppraisal | None:
    """Parse ~25-token structured JSON piggyback update (zero extra LLM calls, zero wordlists)."""
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return None
        try:
            raw = json.loads(stripped)
        except ValueError:
            return None
    if not isinstance(raw, Mapping):
        return None
    raw_delta = raw.get("appraisal_delta")
    cleaned_delta: dict[str, float] = {}
    if isinstance(raw_delta, Mapping):
        for axis in MICRO_EMOTION_AXES:
            val = raw_delta.get(axis)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                clamped = _round4(_clamp(float(val), -MAX_PIGGYBACK_AXIS_DELTA, MAX_PIGGYBACK_AXIS_DELTA))
                if clamped != 0.0:
                    cleaned_delta[axis] = clamped

    exp_cue = ""
    exp_ttl = 30
    raw_exp = raw.get("expectation")
    if isinstance(raw_exp, Mapping):
        exp_cue = str(raw_exp.get("cue") or "").strip()[:MAX_EXPECTATION_CUE_CHARS]
        try:
            exp_ttl = int(raw_exp.get("ttl_min", raw_exp.get("ttl_minutes", 30)))
        except (TypeError, ValueError):
            exp_ttl = 30
        exp_ttl = max(MIN_EXPECTATION_TTL_MINUTES, min(MAX_EXPECTATION_TTL_MINUTES, exp_ttl))

    outcome = str(raw.get("prev_expectation_outcome") or "none").strip().lower()
    if outcome not in PREV_EXPECTATION_OUTCOMES:
        outcome = "none"

    ms_summary = ""
    ms_axis = "resonance"
    raw_ms = raw.get("milestone_event")
    if isinstance(raw_ms, str):
        ms_summary = raw_ms.strip()[:MAX_MILESTONE_SUMMARY_CHARS]
    elif isinstance(raw_ms, Mapping):
        ms_summary = str(raw_ms.get("summary") or "").strip()[:MAX_MILESTONE_SUMMARY_CHARS]
        cand_axis = str(raw_ms.get("axis") or "resonance").strip().lower()
        if cand_axis in RELATIONSHIP_AXIS_NAMES:
            ms_axis = cand_axis

    if not cleaned_delta and not exp_cue and outcome == "none" and not ms_summary:
        return None
    return PiggybackAppraisal(
        appraisal_delta=cleaned_delta,
        expectation_cue=exp_cue,
        expectation_ttl_minutes=exp_ttl,
        prev_expectation_outcome=outcome,
        milestone_summary=ms_summary,
        milestone_axis=ms_axis,
    )


def apply_piggyback_appraisal(
    state: InteractionDynamics,
    raw_appraisal: PiggybackAppraisal | Mapping[str, Any] | str | None,
    *,
    at: datetime,
    settings: AffectSettings | None = None,
) -> InteractionDynamics:
    """Apply zero-extra-call JSON piggyback appraisal, single-slot ActiveExpectation, and milestones."""
    cfg = settings or AffectSettings()
    now = normalize_utc(at, field="at")
    decayed = decay_dynamics(state, at=now, settings=cfg)
    appraisal = (
        raw_appraisal
        if isinstance(raw_appraisal, PiggybackAppraisal)
        else parse_piggyback_appraisal(raw_appraisal)
    )
    if appraisal is None:
        return decayed

    vec = decayed.micro_emotions.to_dict()
    for axis, delta in appraisal.appraisal_delta.items():
        if axis in vec:
            vec[axis] = _round4(_clamp(vec[axis] + float(delta), 0.0, 1.0))

    next_axes = decayed.relationship_axes
    next_gain_date = decayed.daily_gain_date
    next_daily_gains = decayed.daily_axis_gains
    next_expectation = decayed.active_expectation
    if next_expectation is not None and appraisal.prev_expectation_outcome != "none":
        if appraisal.prev_expectation_outcome == "met":
            vec["warmth"] = _round4(min(1.0, vec["warmth"] + 0.18))
            vec["expectation_tension"] = _round4(max(0.0, vec["expectation_tension"] - 0.30))
            next_axes, next_gain_date, next_daily_gains = _apply_relationship_axis_deltas(
                decayed,
                {"resonance": 0.65},
                at=now,
                settings=cfg,
            )
        elif appraisal.prev_expectation_outcome == "playful_deflect":
            vec["playfulness"] = _round4(min(1.0, vec["playfulness"] + 0.16))
            vec["warmth"] = _round4(min(1.0, vec["warmth"] + 0.08))
            vec["expectation_tension"] = _round4(max(0.0, vec["expectation_tension"] - 0.22))
        elif appraisal.prev_expectation_outcome == "missed":
            vec["mild_friction"] = _round4(min(1.0, vec["mild_friction"] + 0.12))
            vec["expectation_tension"] = _round4(max(0.0, vec["expectation_tension"] - 0.25))
        next_expectation = None

    if appraisal.expectation_cue:
        next_expectation = ActiveExpectation(
            cue=appraisal.expectation_cue,
            created_at=now,
            ttl_minutes=appraisal.expectation_ttl_minutes,
        )
        vec["expectation_tension"] = _round4(max(vec["expectation_tension"], 0.32))

    milestones = list(decayed.milestones)
    if appraisal.milestone_summary and len(milestones) < MAX_RELATIONSHIP_MILESTONES:
        if not any(m.summary == appraisal.milestone_summary for m in milestones):
            mid = "ms-" + digest([state.role_id, state.user_key, appraisal.milestone_summary])[:12]
            milestones.append(
                MilestoneLedgerEntry(
                    milestone_id=mid,
                    summary=appraisal.milestone_summary,
                    axis=appraisal.milestone_axis,
                    unlocked_at=now,
                )
            )

    return replace(
        decayed,
        updated_at=now,
        micro_emotions=MicroEmotionVector(**vec),
        active_expectation=next_expectation,
        relationship_axes=next_axes,
        milestones=tuple(milestones[:MAX_RELATIONSHIP_MILESTONES]),
        daily_gain_date=next_gain_date,
        daily_axis_gains=next_daily_gains,
    )


def project_affect_zone_c_hint(
    state: InteractionDynamics,
    *,
    at: datetime,
    settings: AffectSettings | None = None,
) -> str:
    """Project orthogonal 5-axis micro-emotions & slow-burn boundary into Zone C prose (never Zone A)."""
    cfg = settings or AffectSettings()
    if not cfg.enabled:
        return ""
    decayed = decay_dynamics(state, at=at, settings=cfg)
    m = decayed.micro_emotions
    effective_guarded = max(m.guarded_bashful, slow_burn_guarded_floor(decayed, cfg))
    clauses: list[str] = []

    if m.warmth >= 0.40 and m.mild_friction >= 0.28 and m.playfulness >= 0.30:
        clauses.append(
            "此刻心里对对方带着点轻嗔或小不耐烦，但底色仍是熟稔亲昵和想反将一军的玩心；不必非黑即白，情绪可以自然交织出半嗔半笑或嘴硬的分寸。"
        )
    elif m.warmth >= 0.40 and m.mild_friction >= 0.28:
        clauses.append(
            "心里一边有点小小的别扭或不顺心，一边又依然在意对方，语气里可以带点又好气又放不下的真实层次。"
        )
    elif m.warmth >= 0.45 and effective_guarded >= 0.35:
        clauses.append(
            "心里其实是受用且想靠近的，但一时有点拉不下脸或不太好意思直说，流露出微妙的克制与口是心非。"
        )
    elif m.playfulness >= 0.45 and m.mild_friction < 0.28:
        clauses.append("此刻兴致轻快、带着点想轻轻逗一逗对方的玩心，接话松弛自然。")
    elif m.mild_friction >= 0.40 and m.warmth < 0.30:
        clauses.append("心里还存着一点淡淡的别扭或小不耐，不用刻意讨好，按真实脾气留一点余地即可。")
    elif cfg.relationship_slow_burn_enabled and effective_guarded >= 0.25:
        clauses.append("彼此还在慢慢熟络的阶段，保持自然礼貌与一点慢热分寸，不急着过度热络。")

    if decayed.active_expectation is not None and m.expectation_tension >= 0.20:
        clauses.append(f"心里还悄悄留着一点小期待（{decayed.active_expectation.cue}），留意对方是否自然接住。")

    return "".join(clauses)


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

    def _read_json(self, key: str, *, connection=None) -> dict[str, Any] | None:
        sql = "SELECT value FROM runtime_metadata WHERE key = ?"
        row = (
            connection.execute(sql, (key,)).fetchone()
            if connection is not None
            else self.runtime.read_one(sql, (key,))
        )
        if row is None:
            return None
        try:
            loaded = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return loaded if isinstance(loaded, dict) else None

    def _write_json(self, key: str, payload: Mapping[str, Any], *, connection=None) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        sql = (
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
        )
        if connection is not None:
            connection.execute(sql, (key, encoded))
            return
        with self.runtime.transaction() as active:
            active.execute(sql, (key, encoded))

    def read_settings_with_revision(
        self,
        role_id: str,
        user_key: str,
        *,
        bot_id: str = "",
        connection=None,
    ) -> tuple[AffectSettings, int]:
        raw = self._read_json(self._settings_key(role_id, user_key, bot_id=bot_id), connection=connection)
        if raw is None:
            return AffectSettings(), 0
        rev_raw = raw.get("_revision", 0)
        revision = rev_raw if type(rev_raw) is int and rev_raw >= 0 else 0
        try:
            return AffectSettings.from_mapping(raw), revision
        except ValueError:
            return AffectSettings(), revision

    def read_settings(self, role_id: str, user_key: str, *, bot_id: str = "", connection=None) -> AffectSettings:
        settings, _ = self.read_settings_with_revision(role_id, user_key, bot_id=bot_id, connection=connection)
        return settings

    def write_settings(
        self,
        role_id: str,
        user_key: str,
        changes: AffectSettings | Mapping[str, Any],
        *,
        bot_id: str = "",
    ) -> AffectSettings:
        with self.runtime.transaction() as connection:
            current_settings, current_rev = self.read_settings_with_revision(
                role_id, user_key, bot_id=bot_id, connection=connection,
            )
            if isinstance(changes, AffectSettings):
                validated = changes
            elif isinstance(changes, Mapping):
                merged = {**current_settings.to_dict(), **changes}
                validated = AffectSettings.from_mapping(merged)
            else:
                raise ValueError("affect settings changes must be a mapping or AffectSettings")
            payload = {**validated.to_dict(), "_revision": current_rev + 1}
            self._write_json(self._settings_key(role_id, user_key, bot_id=bot_id), payload, connection=connection)
            return validated

    def bump_settings_revision(self, role_id: str, user_key: str, *, bot_id: str = "") -> int:
        with self.runtime.transaction() as connection:
            current_settings, current_rev = self.read_settings_with_revision(
                role_id, user_key, bot_id=bot_id, connection=connection,
            )
            next_rev = current_rev + 1
            payload = {**current_settings.to_dict(), "_revision": next_rev}
            self._write_json(self._settings_key(role_id, user_key, bot_id=bot_id), payload, connection=connection)
            return next_rev

    def read_state(
        self,
        role_id: str,
        user_key: str,
        *,
        bot_id: str = "",
        at: datetime | None = None,
        connection=None,
    ) -> InteractionDynamics:
        raw = self._read_json(self._state_key(role_id, user_key, bot_id=bot_id), connection=connection)
        state = (
            InteractionDynamics.from_dict(raw, role_id=role_id, user_key=user_key)
            if raw is not None
            else InteractionDynamics(role_id=role_id, user_key=user_key)
        )
        if at is not None:
            settings = self.read_settings(role_id, user_key, bot_id=bot_id, connection=connection)
            return decay_dynamics(state, at=at, settings=settings)
        return state

    def save_state(self, state: InteractionDynamics, *, bot_id: str = "", connection=None) -> InteractionDynamics:
        self._write_json(
            self._state_key(state.role_id, state.user_key, bot_id=bot_id),
            state.to_dict(),
            connection=connection,
        )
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
        turn_intent_bundle: Any = None,
        turn_semantics: Mapping[str, Any] | None = None,
        prototype_router: Any = None,
        query_vector: Any = None,
        platform: str = "",
        scope: str = "private",
        session_id: str = "",
        piggyback: PiggybackAppraisal | Mapping[str, Any] | str | None = None,
    ) -> tuple[InteractionDynamics, InteractionSignal]:
        resolved = (
            signal
            if isinstance(signal, InteractionSignal)
            else classify_interaction_signal(
                text,
                turn_intent_bundle=turn_intent_bundle,
                turn_semantics=turn_semantics,
                prototype_router=prototype_router,
                query_vector=query_vector,
            )
        )
        at = normalize_utc(at, field="at")
        with self.runtime.transaction() as connection:
            settings = self.read_settings(role_id, user_key, bot_id=bot_id, connection=connection)
            current = self.read_state(role_id, user_key, bot_id=bot_id, connection=connection)
            if not settings.enabled:
                return decay_dynamics(current, at=at, settings=settings), resolved
            if current.updated_at is not None:
                at = max(at, current.updated_at)
            updated = apply_interaction_turn(current, resolved, at=at, settings=settings)
            if piggyback is not None:
                updated = apply_piggyback_appraisal(updated, piggyback, at=at, settings=settings)
            self.save_state(updated, bot_id=bot_id, connection=connection)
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

    def apply_piggyback(
        self,
        role_id: str,
        user_key: str,
        raw_appraisal: PiggybackAppraisal | Mapping[str, Any] | str | None,
        *,
        at: datetime,
        bot_id: str = "",
    ) -> InteractionDynamics:
        at = normalize_utc(at, field="at")
        with self.runtime.transaction() as connection:
            settings = self.read_settings(role_id, user_key, bot_id=bot_id, connection=connection)
            current = self.read_state(role_id, user_key, bot_id=bot_id, connection=connection)
            if not settings.enabled:
                return decay_dynamics(current, at=at, settings=settings)
            if current.updated_at is not None:
                at = max(at, current.updated_at)
            updated = apply_piggyback_appraisal(current, raw_appraisal, at=at, settings=settings)
            self.save_state(updated, bot_id=bot_id, connection=connection)
            return updated

    def reset_state(
        self,
        role_id: str,
        user_key: str,
        *,
        at: datetime,
        bot_id: str = "",
        keep_affinity: bool = True,
    ) -> InteractionDynamics:
        now = normalize_utc(at, field="at")
        with self.runtime.transaction() as connection:
            current = self.read_state(role_id, user_key, bot_id=bot_id, connection=connection)
            reset = InteractionDynamics(
                role_id=role_id,
                user_key=user_key,
                positive_level=0.0,
                avoidant_level=0.0,
                hurt_level=0.0,
                affinity_score=current.affinity_score if keep_affinity else 0.0,
                turn_count=current.turn_count if keep_affinity else 0,
                recent_repair_turns=0,
                updated_at=now,
                last_spill_at=current.last_spill_at,
                relationship_axes=current.relationship_axes if keep_affinity else RelationshipAxes(),
                milestones=current.milestones if keep_affinity else (),
                daily_gain_date=current.daily_gain_date if keep_affinity else "",
                daily_axis_gains=current.daily_axis_gains if keep_affinity else (),
            )
            return self.save_state(reset, bot_id=bot_id, connection=connection)

    def mark_spill_emitted(
        self,
        role_id: str,
        user_key: str,
        *,
        at: datetime,
        bot_id: str = "",
    ) -> InteractionDynamics:
        now = normalize_utc(at, field="at")
        with self.runtime.transaction() as connection:
            current = self.read_state(role_id, user_key, bot_id=bot_id, at=now, connection=connection)
            updated = replace(current, last_spill_at=now)
            return self.save_state(updated, bot_id=bot_id, connection=connection)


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
    "ActiveExpectation",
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
    "MAX_PIGGYBACK_AXIS_DELTA",
    "MAX_RELATIONSHIP_MILESTONES",
    "MAX_STEP_PER_TURN",
    "MICRO_EMOTION_AXES",
    "MICRO_EMOTION_HALF_LIFE_MINUTES",
    "MILESTONE_STAGES",
    "MIN_HALF_LIFE_MINUTES",
    "MicroEmotionVector",
    "MilestoneLedgerEntry",
    "NEGATIVE_MAX",
    "NEGATIVE_TIERS",
    "POSITIVE_MAX",
    "POSITIVE_TIERS",
    "PiggybackAppraisal",
    "RELATIONSHIP_AXIS_NAMES",
    "RelationshipAxes",
    "RelationshipMilestone",
    "SIGNAL_KINDS",
    "SLOW_BURN_DAILY_CAPS",
    "apply_interaction_turn",
    "apply_piggyback_appraisal",
    "classify_interaction_signal",
    "decay_dynamics",
    "emotional_spill_context_for",
    "evaluate_emotional_spill",
    "pair_from_context",
    "parse_piggyback_appraisal",
    "project_affect_zone_c_hint",
    "project_relationship_milestone",
    "slow_burn_guarded_floor",
]
