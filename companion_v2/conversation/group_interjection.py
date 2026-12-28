"""Group self-initiated speech: interjection budget, cooldown and feedback.

V1 let the role interject into a busy group, bounded by a minimum interval and a
per-group daily count, and let member reactions adjust how eager it was later
(``_group_interjection_allowed`` / ``_update_group_interjection_feedback``). V2
deliberately has no separate unprompted send path: a group turn exists only
because an admitted member message opened it, the decision stays with the role
through ``group.participation.choose``, and anything the role says still leaves
through the ordinary authorized delivery chain. This module therefore owns the
bookkeeping half of V1's feature -- how often the role itself spoke in this
group, and how the group reacted -- and hands the result to the prompt as a
reference rather than a hard quota, which is what
``CORE_GROUP_PARTICIPATION_20260925.md`` requires ("没有固定触发词、回复配额或
强制疲劳阈值").

The same ledger carries repeat-follow acts, because V1 counted both against one
per-group daily budget (``group_interject_max_daily``). Records are owner-scoped
documents on the shared ``runtime_metadata`` table, so this slice adds no table
and no schema version. An act only counts once its original delivery receipt
exists: a preview turn, a not-sent turn or an unknown outcome never turns into a
"the role already spoke here" fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta, timezone
import math
from types import MappingProxyType
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re

from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

from .group_observation import GroupPresenceStore, parse_moment
from .group_timing import ADDRESS_MARKERS, clean_group_text, repeat_burst, repeat_decision, repeat_signature


SPEECH_KIND = "speech"
INTERJECTION = "interjection"
REPEAT_FOLLOW = "repeat_follow"
REPEAT_INTERRUPT = "repeat_interrupt"
ACT_KINDS = (INTERJECTION, REPEAT_FOLLOW, REPEAT_INTERRUPT)

# Feedback keeps V1's direction and adds a floor so one ignored attempt cannot
# remove the ability entirely: being answered holds the tendency, being ignored
# lowers it, and it recovers as later attempts are answered again.
WEIGHT_START = 0.7
WEIGHT_MIN = 0.2
WEIGHT_MAX = 1.0
ACKNOWLEDGED_STEP = 0.15
IGNORED_STEP = 0.2

DEFAULT_INTERJECT_STYLE_PRESET = "classic"
DEFAULT_REPLY_NOW_THRESHOLD = 0.58
DYNAMIC_DECAY_WINDOW_SECONDS = 3600
DYNAMIC_DECAY_MAX_RECENT_ACTS = 24
DYNAMIC_DECAY_EXPONENT_BASE = 1.45
DYNAMIC_DECAY_MAX_MULTIPLIER = 3.0


@dataclass(frozen=True, slots=True)
class InterjectionStylePreset:
    """Selectable group interjection cadence preset (including restrained tsundere tier)."""

    id: str
    label: str
    soft_daily_cap: int
    base_interval_minutes: int
    dynamic_decay_enabled: bool
    reply_now_threshold: float
    recent_threshold_step: float
    max_cooldown_multiplier: float
    description: str


GROUP_INTERJECT_STYLE_PRESETS: MappingProxyType[str, InterjectionStylePreset] = MappingProxyType({
    "classic": InterjectionStylePreset(
        id="classic",
        label="经典保守档（旧默认）",
        soft_daily_cap=2,
        base_interval_minutes=180,
        dynamic_decay_enabled=False,
        reply_now_threshold=0.70,
        recent_threshold_step=0.0,
        max_cooldown_multiplier=1.0,
        description="沿用经典固定冷却与每日上限，默认完全向后兼容。",
    ),
    "tsundere_restrained": InterjectionStylePreset(
        id="tsundere_restrained",
        label="傲娇高冷克制档（推荐）",
        soft_daily_cap=10,
        base_interval_minutes=18,
        dynamic_decay_enabled=True,
        reply_now_threshold=0.62,
        recent_threshold_step=0.07,
        max_cooldown_multiplier=2.5,
        description="约 10 次/天软上限、15–20 分钟动态衰减冷却，只在真正有梗或想吐槽时顺口搭一句，克制不刷屏。",
    ),
    "natural_peer": InterjectionStylePreset(
        id="natural_peer",
        label="自然群友档",
        soft_daily_cap=18,
        base_interval_minutes=8,
        dynamic_decay_enabled=True,
        reply_now_threshold=0.52,
        recent_threshold_step=0.06,
        max_cooldown_multiplier=3.0,
        description="像熟络群友那样自然接梗吐槽，靠滑动衰减冷却与 Laya 自然度自适应节流。",
    ),
    "lively_peer": InterjectionStylePreset(
        id="lively_peer",
        label="活跃接梗档",
        soft_daily_cap=32,
        base_interval_minutes=3,
        dynamic_decay_enabled=True,
        reply_now_threshold=0.42,
        recent_threshold_step=0.04,
        max_cooldown_multiplier=3.0,
        description="适合高活跃闲聊群，低底噪高参与感，同时保留连发自然降温保护。",
    ),
    "custom": InterjectionStylePreset(
        id="custom",
        label="自定义宽幅档",
        soft_daily_cap=10,
        base_interval_minutes=18,
        dynamic_decay_enabled=True,
        reply_now_threshold=0.58,
        recent_threshold_step=0.06,
        max_cooldown_multiplier=3.0,
        description="完全按你自定义的每日额度、冷却时长与自然度门槛生效。",
    ),
})
GROUP_INTERJECT_STYLE_PRESET_IDS = tuple(GROUP_INTERJECT_STYLE_PRESETS.keys())


def resolve_interjection_preset(name: str | None) -> InterjectionStylePreset:
    key = str(name or DEFAULT_INTERJECT_STYLE_PRESET).strip().lower()
    return GROUP_INTERJECT_STYLE_PRESETS.get(key, GROUP_INTERJECT_STYLE_PRESETS[DEFAULT_INTERJECT_STYLE_PRESET])


@dataclass(frozen=True, slots=True)
class DynamicInterjectionGate:
    """Computed dynamic decay cooldown and effective Laya ``reply_now`` threshold."""

    preset_id: str
    dynamic_decay_enabled: bool
    recent_window_count: int
    effective_cooldown_seconds: float
    effective_reply_now_threshold: float
    soft_daily_cap: int
    used_today: int
    cooled: bool
    over_soft_cap: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "preset_id": self.preset_id,
            "dynamic_decay_enabled": self.dynamic_decay_enabled,
            "recent_window_count": self.recent_window_count,
            "effective_cooldown_seconds": round(self.effective_cooldown_seconds, 1),
            "effective_reply_now_threshold": round(self.effective_reply_now_threshold, 4),
            "soft_daily_cap": self.soft_daily_cap,
            "used_today": self.used_today,
            "cooled": self.cooled,
            "over_soft_cap": self.over_soft_cap,
        }


def compute_dynamic_interjection_cooldown(
    *,
    base_interval_seconds: int,
    recent_act_timestamps,
    at,
    used_today: int = 0,
    soft_daily_cap: int = 10,
    base_reply_now_threshold: float = DEFAULT_REPLY_NOW_THRESHOLD,
    dynamic_decay_enabled: bool = True,
    preset_id: str = DEFAULT_INTERJECT_STYLE_PRESET,
    window_seconds: int = DYNAMIC_DECAY_WINDOW_SECONDS,
    decay_base: float = DYNAMIC_DECAY_EXPONENT_BASE,
    recent_threshold_step: float = 0.06,
    max_multiplier: float = DYNAMIC_DECAY_MAX_MULTIPLIER,
) -> DynamicInterjectionGate:
    """Compute sliding-window exponential decay cooldown and ``reply_now`` threshold."""
    parsed_recent = []
    cutoff = at - timedelta(seconds=max(60, int(window_seconds)))
    for raw_ts in (recent_act_timestamps or ()):
        moment = parse_moment(raw_ts) if isinstance(raw_ts, str) else raw_ts
        if moment is not None and cutoff <= moment <= at:
            parsed_recent.append(moment)
    parsed_recent.sort()
    recent_count = len(parsed_recent)
    last_moment = parsed_recent[-1] if parsed_recent else None
    elapsed = max(0.0, (at - last_moment).total_seconds()) if last_moment is not None else None

    base_sec = max(0.0, float(base_interval_seconds))
    base_thresh = min(0.95, max(0.15, float(base_reply_now_threshold)))
    cap = max(0, int(soft_daily_cap))
    used = max(0, int(used_today))

    if not dynamic_decay_enabled:
        cooled = base_sec <= 0.0 or elapsed is None or elapsed >= base_sec
        return DynamicInterjectionGate(
            preset_id=str(preset_id or DEFAULT_INTERJECT_STYLE_PRESET),
            dynamic_decay_enabled=False,
            recent_window_count=recent_count,
            effective_cooldown_seconds=base_sec,
            effective_reply_now_threshold=base_thresh,
            soft_daily_cap=cap,
            used_today=used,
            cooled=cooled,
            over_soft_cap=(cap > 0 and used >= cap),
        )

    if recent_count == 0:
        multiplier = 0.75
    else:
        multiplier = min(float(max_multiplier), math.pow(float(decay_base), recent_count - 1))
    effective_cooldown = base_sec * multiplier

    over_soft = cap > 0 and used >= cap
    overage = max(0, used - cap) if cap > 0 else 0
    soft_cap_lift = (0.08 + 0.03 * overage) if over_soft else 0.0
    effective_threshold = min(
        0.95,
        max(0.15, base_thresh + float(recent_threshold_step) * recent_count + soft_cap_lift),
    )
    cooled = effective_cooldown <= 0.0 or elapsed is None or elapsed >= effective_cooldown
    return DynamicInterjectionGate(
        preset_id=str(preset_id or DEFAULT_INTERJECT_STYLE_PRESET),
        dynamic_decay_enabled=True,
        recent_window_count=recent_count,
        effective_cooldown_seconds=effective_cooldown,
        effective_reply_now_threshold=effective_threshold,
        soft_daily_cap=cap,
        used_today=used,
        cooled=cooled,
        over_soft_cap=over_soft,
    )


def evaluate_reply_now_naturalness(
    raw_score: float | None,
    *,
    gate: DynamicInterjectionGate,
    choice: str = "",
) -> tuple[bool, str]:
    """Decide whether a Laya ``reply_now`` naturalness score clears the dynamic gate."""
    if gate.soft_daily_cap <= 0:
        return False, "daily_cap_disabled"
    if not gate.cooled:
        return False, "dynamic_cooldown"
    norm_choice = str(choice or "").strip().lower()
    if norm_choice in {"stay_silent", "silent", "skip", "no", "false"}:
        return False, "laya_stay_silent"
    if raw_score is None:
        return (norm_choice in {"reply_now", "interject", "reply", "yes", "true"}), "choice_only"
    score = min(1.0, max(0.0, float(raw_score)))
    if score >= gate.effective_reply_now_threshold:
        return True, "reply_now_natural"
    return False, "below_dynamic_threshold"

# Structural question cue fallback when Laya TurnIntentBundle is unavailable.
_QUESTION_PUNCT_RE = re.compile(r"[?？]")


def _low(value, default=0.0):
    if type(value) is bool or type(value) not in (int, float):
        return default
    return float(value)


def day_key(at, timezone_name):
    """The group's local calendar day; an unusable zone falls back to UTC."""
    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        zone = timezone.utc
    return at.astimezone(zone).date().isoformat()


@dataclass(frozen=True)
class InterjectionPolicy:
    """One bounded interjection rule set, read from the registered settings."""

    enabled: bool = False
    min_interval_seconds: int = 10800
    max_daily: int = 2
    feedback_enabled: bool = True
    feedback_window_seconds: int = 600
    address_words: tuple = ()
    style_preset: str = DEFAULT_INTERJECT_STYLE_PRESET
    dynamic_decay_enabled: bool = False
    reply_now_threshold: float = DEFAULT_REPLY_NOW_THRESHOLD

    def __post_init__(self):
        for name in ("enabled", "feedback_enabled", "dynamic_decay_enabled"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be boolean")
        for name in ("min_interval_seconds", "max_daily", "feedback_window_seconds"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if str(self.style_preset or "") not in GROUP_INTERJECT_STYLE_PRESETS:
            raise ValueError(f"unsupported interjection style_preset: {self.style_preset!r}")
        if (
            type(self.reply_now_threshold) not in (int, float)
            or isinstance(self.reply_now_threshold, bool)
            or not 0.15 <= float(self.reply_now_threshold) <= 0.95
        ):
            raise ValueError("reply_now_threshold must be between 0.15 and 0.95")
        if type(self.address_words) is not tuple or any(
                type(word) is not str or not word.strip() for word in self.address_words):
            raise ValueError("address words must be a bounded tuple of non-empty strings")
        from companion_v2.foundation.display_names import sanitize_display_name
        normalized_words = tuple(
            cleaned for word in self.address_words
            if (cleaned := sanitize_display_name(word, max_graphemes=64))
        )
        object.__setattr__(self, "address_words", normalized_words)
        object.__setattr__(self, "reply_now_threshold", float(self.reply_now_threshold))


def addresses_role(text, words):
    """Deterministic "this message is aimed at the role" reference.

    The host marks a direct mention in the admitted text; configured direct words
    and the role's own configured name are the other registered hints. Nothing
    here decides participation -- it only separates an addressed reply from a
    self-initiated one for the budget and the feedback signal.
    """
    compact = clean_group_text(text)
    if not compact:
        return False
    if any(marker in compact for marker in ADDRESS_MARKERS):
        return True
    return any(word in compact for word in words)


def openings(text, *, mood_top="", turn_intent_bundle=None):
    """Natural openings and refusals of the current message via Laya TurnIntentBundle."""
    compact = clean_group_text(text)
    reasons = []
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle:
        posture = bundle.turn_posture if bundle.has_head("turn_posture") else None
        mood = bundle.group_mood if bundle.has_head("group_mood") else None
        urgency = bundle.wake_urgency if bundle.has_head("wake_urgency") else None
        if posture == "hostile" or urgency == "quiet_respect":
            reasons.append("refusal")
        if mood == "help_request":
            reasons.append("open_question")
        if mood == "playful_tease" or posture == "playful":
            reasons.append("joke_reaction")
    elif compact and _QUESTION_PUNCT_RE.search(compact):
        reasons.append("open_question")
    if mood_top == "tease":
        reasons.append("playful_mood")
    elif mood_top in ("serious", "tension"):
        reasons.append("sober_mood")
    return tuple(dict.fromkeys(reasons))


def delivered_at(runtime, batch_id, origin_key):
    """When that original turn really reached this group, from its own receipt."""
    row = runtime.read_one("""SELECT MAX(p.delivered_at) AS delivered_at FROM conversation_parts p
        JOIN conversation_sent_history h ON h.part_id = p.part_id AND h.batch_id = p.batch_id
        JOIN conversation_delivery_receipts r ON r.part_id = p.part_id AND r.receipt_ref = p.receipt_ref
        WHERE p.batch_id = ? AND p.state = 'delivered' AND h.origin_key = ?""", (batch_id, origin_key))
    return parse_moment(row["delivered_at"]) if row is not None and row["delivered_at"] else None


class GroupSpeechLedger:
    """One bounded record per group owner for what the role itself said here."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.store = GroupPresenceStore(runtime)

    def load(self, owner):
        raw = self.store.read(owner, SPEECH_KIND) or {}
        repeat = raw.get("repeat") if type(raw.get("repeat")) is dict else {}
        raw_signature = str(repeat.get("signature") or "")
        signature = repeat_signature(raw_signature)
        pending = raw.get("pending") if type(raw.get("pending")) is dict else None
        if pending is not None and pending.get("kind") in (REPEAT_FOLLOW, REPEAT_INTERRUPT):
            pending_signature = repeat_signature(pending.get("signature"))
            pending = ({**pending, "signature": pending_signature} if pending_signature else None)
        awaiting = raw.get("awaiting") if type(raw.get("awaiting")) is dict else None
        raw_recent = raw.get("recent_acts") if isinstance(raw.get("recent_acts"), list) else []
        recent_acts = [str(ts) for ts in raw_recent if isinstance(ts, str) and ts.strip()][-DYNAMIC_DECAY_MAX_RECENT_ACTS:]
        return {"day": str(raw.get("day") or ""), "used_today": max(0, int(_low(raw.get("used_today")))),
                "last_act_at": str(raw.get("last_act_at") or ""),
                "recent_acts": recent_acts,
                "weight": min(WEIGHT_MAX, max(WEIGHT_MIN, _low(raw.get("weight"), WEIGHT_START))),
                "pending": pending, "awaiting": awaiting, "recorded_batch": str(raw.get("recorded_batch") or ""),
                "repeat": {"signature": signature,
                           "acts": max(0, int(_low(repeat.get("acts")))) if signature == raw_signature else 0,
                           "last_act_at": str(repeat.get("last_act_at") or "") if signature == raw_signature else ""}}

    def resolve(self, record, *, at, day, policy, items, origin_key, timezone_name):
        """Confirm or drop the last decision and settle its feedback.

        Called while reading, before this turn's own decision is computed: an act
        becomes a fact only after its receipt exists, and a reaction counts only
        when a later admitted member message either is aimed at the role inside
        the feedback window or never arrives at all.
        """
        record = dict(record)
        if day != record["day"]:
            record["day"], record["used_today"] = day, 0
        confirmed, feedback = "", ""
        # Only a window that was already open can be judged here: an act confirmed
        # in this very call has not had its chance to be answered yet.
        awaiting = record.get("awaiting")
        pending = record.get("pending")
        if pending is not None:
            moment = delivered_at(self.runtime, str(pending.get("batch_id") or ""), origin_key)
            decided = parse_moment(pending.get("at"))
            if moment is not None:
                confirmed = str(pending.get("kind") or "")
                record["pending"] = None
                if day_key(moment, timezone_name) == day:
                    record["used_today"] += 1
                record["last_act_at"] = moment.isoformat()
                recent_acts = list(record.get("recent_acts") or ())
                recent_acts.append(moment.isoformat())
                record["recent_acts"] = recent_acts[-DYNAMIC_DECAY_MAX_RECENT_ACTS:]
                if confirmed in (REPEAT_FOLLOW, REPEAT_INTERRUPT):
                    previous = record["repeat"]
                    acts = previous["acts"] + 1 if previous["signature"] == str(pending.get("signature") or "") else 1
                    record["repeat"] = {"signature": str(pending.get("signature") or ""), "acts": acts,
                                        "last_act_at": moment.isoformat()}
                record["awaiting"] = {"kind": confirmed, "at": moment.isoformat()}
            elif decided is None or (at - decided).total_seconds() > policy.feedback_window_seconds:
                # An undelivered, not-sent or unknown decision is never counted.
                record["pending"] = None
        if awaiting is not None and policy.feedback_enabled:
            start = parse_moment(awaiting.get("at"))
            if start is None:
                record["awaiting"] = None if record.get("awaiting") == awaiting else record["awaiting"]
            else:
                end = min(at, start + timedelta(seconds=policy.feedback_window_seconds))
                seen = [item for item in items if item.get("kind") == "member"
                        and start < (parse_moment(item.get("received_at")) or start) <= end]
                if any(addresses_role(item.get("text"), policy.address_words) for item in seen):
                    feedback = "acknowledged"
                elif at >= start + timedelta(seconds=policy.feedback_window_seconds):
                    feedback = "ignored"
                if feedback:
                    step = ACKNOWLEDGED_STEP if feedback == "acknowledged" else -IGNORED_STEP
                    record["weight"] = round(min(WEIGHT_MAX, max(WEIGHT_MIN, record["weight"] + step)), 4)
                    if record.get("awaiting") == awaiting:
                        record["awaiting"] = None  # a newer act keeps its own open window
        return {"record": record, "confirmed": confirmed, "feedback": feedback}

    @staticmethod
    def act(record, *, kind, batch_id, at, day, signature=""):
        """Record this turn's decision; it stays pending until its receipt exists."""
        if kind not in ACT_KINDS:
            raise ValueError("unsupported group self-initiated speech kind")
        if record.get("recorded_batch") == batch_id and type(record.get("pending")) is dict:
            return dict(record)
        record = dict(record)
        record["day"] = day
        record["recorded_batch"] = batch_id
        record["pending"] = {"batch_id": batch_id, "kind": kind, "at": at.isoformat(), "signature": signature}
        return record

    def persist(self, connection, owner, record):
        self.store.write(connection, owner, SPEECH_KIND, record)


def interjection_state(policy, record, *, at, initiative, reasons, interest_probability):
    """The bounded interjection reference handed to the group prompt."""
    preset = resolve_interjection_preset(getattr(policy, "style_preset", DEFAULT_INTERJECT_STYLE_PRESET))
    dynamic_on = bool(getattr(policy, "dynamic_decay_enabled", False))
    recent_acts = list(record.get("recent_acts") or ())
    if not recent_acts and record.get("last_act_at"):
        recent_acts = [record["last_act_at"]]
    gate = compute_dynamic_interjection_cooldown(
        base_interval_seconds=policy.min_interval_seconds,
        recent_act_timestamps=recent_acts,
        at=at,
        used_today=record["used_today"],
        soft_daily_cap=policy.max_daily,
        base_reply_now_threshold=getattr(policy, "reply_now_threshold", preset.reply_now_threshold),
        dynamic_decay_enabled=dynamic_on,
        preset_id=preset.id,
        recent_threshold_step=preset.recent_threshold_step or 0.06,
        max_multiplier=preset.max_cooldown_multiplier,
    )
    last = parse_moment(record["last_act_at"])
    elapsed = max(0.0, (at - last).total_seconds()) if last is not None else None
    remaining = max(0, policy.max_daily - record["used_today"])
    cooled = gate.cooled if dynamic_on else (policy.min_interval_seconds <= 0 or elapsed is None or elapsed >= policy.min_interval_seconds)
    hard_daily_closed = (policy.max_daily <= 0)
    hard_daily_used = (not dynamic_on and remaining <= 0)
    state = ("disabled" if not policy.enabled else "daily_closed" if hard_daily_closed else
             "daily_used" if hard_daily_used else "cooldown" if not cooled else
             "refused" if "refusal" in reasons else "open")
    return {"enabled": policy.enabled, "initiative": bool(initiative), "state": state,
            "used_today": record["used_today"], "max_daily": policy.max_daily, "remaining": remaining,
            "elapsed_minutes": None if elapsed is None else round(elapsed / 60),
            "min_interval_minutes": round(policy.min_interval_seconds / 60),
            "effective_cooldown_minutes": round(gate.effective_cooldown_seconds / 60, 1),
            "style_preset": preset.id,
            "dynamic_decay_enabled": dynamic_on,
            "reply_now_threshold": gate.effective_reply_now_threshold,
            "recent_window_count": gate.recent_window_count,
            "over_soft_cap": gate.over_soft_cap,
            "weight": round(record["weight"], 4), "feedback_enabled": policy.feedback_enabled,
            "interest_percent": max(0, min(100, round(interest_probability * record["weight"] * 100))),
            "reasons": tuple(reasons), "allowed": state == "open"}


def repeat_state(policy, record, *, at, burst):
    """The repeat decision plus the bounded facts the prompt may quote."""
    repeat = record["repeat"]
    last_act = parse_moment(repeat["last_act_at"])
    same_burst = bool(burst and repeat["signature"] == burst["signature"] and last_act is not None
                      and 0 <= (at - last_act).total_seconds() <= max(1, policy.window_seconds))
    cooled = (policy.cooldown_seconds <= 0 or last_act is None
              or (at - last_act).total_seconds() >= policy.cooldown_seconds)
    decision = repeat_decision(policy, burst, acts=repeat["acts"], same_burst=same_burst,
                               cooled=cooled, used_today=record["used_today"])
    return {"burst": burst, "decision": decision, "acts": repeat["acts"], "same_burst": same_burst,
            "used_today": record["used_today"], "max_daily": policy.max_daily,
            "cooldown_minutes": round(policy.cooldown_seconds / 60), "threshold": policy.threshold,
            "distinct_users_only": policy.distinct_users_only, "window_seconds": policy.window_seconds,
            "interrupt_text": policy.interrupt_text, "allowed": bool(decision["action"])}


def visible_burst(items, text, *, at, policy):
    """The current message's own repeat burst inside the visible window."""
    signature = repeat_signature(text)
    return None if not signature else repeat_burst(signature, items, at=at, window_seconds=policy.window_seconds)


def best_burst(items, texts, *, at, policy):
    """The strongest burst among this turn's own admitted messages.

    A turn may carry several merged messages from the same member. Comparing
    them by (count, distinct, signature) keeps the choice deterministic instead
    of depending on the merge order.
    """
    best = None
    for text in texts:
        burst = visible_burst(items, text, at=at, policy=policy)
        if burst is None:
            continue
        if best is None or (burst["count"], burst["distinct"], burst["signature"]) > (
                best["count"], best["distinct"], best["signature"]):
            best = burst
    return best
