"""V2-native high-intensity group closeout.

V1 counted the role's delivered turns inside a short window and, once the
threshold was reached, kept the group quiet for a cooldown.  V2 already exposes
the same window/count/cooldown values through the air guard; this module adds
the opt-in *hard* part without reintroducing V1's separate merge queue.  The
generic group turn/batch path remains responsible for merging.

Only explicit addresses and verified follow-ups bypass the closeout.  Questions,
interest words, cold-group openings, repeats and behaviour guesses all stay
quiet while it is active.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
from types import MappingProxyType
from typing import Any, Literal, Protocol

BYPASS_REASONS = frozenset((
    "mention", "native_wakeup", "quoted_reply", "native_quote", "direct_word",
    "active_follow_up", "reply_follow_up",
))

GroupAirGuardMode = Literal["prompt_hint", "hard_debt"]
GROUP_AIR_GUARD_MODES = frozenset(("prompt_hint", "hard_debt"))
DEFAULT_GROUP_AIR_GUARD_MODE: GroupAirGuardMode = "prompt_hint"

_RECENT_INTERVAL_SAMPLE = 10
_COLD_GROUP_MIN_AVG_INTERVAL_SECONDS = 90.0
_COLD_GROUP_SILENCE_RATIO = 1.5
_MAX_TURN_DEBT = 6
_MIN_AUTONOMOUS_PROBABILITY = 0.05


@dataclass(frozen=True)
class GroupAirGuardInput:
    """Read-only snapshot for air-guard policy evaluation (reuses ``GroupSpeechLedger``)."""

    reason: str
    addressed: bool
    at: datetime
    closeout: Mapping[str, Any]
    bot_rounds: tuple[datetime, ...] = ()
    recent_member_timestamps: tuple[datetime, ...] = ()
    ledger_record: Mapping[str, Any] | None = None
    window_seconds: int = 60
    max_bot_replies: int = 3
    owner_key: str = ""
    event_id: str = ""
    echo_loop_backoff: bool = False


@dataclass(frozen=True)
class GroupAirGuardDecision:
    """Unified domain decision returned by all air-guard policies."""

    allowed: bool
    reason: str
    inspect_probability: float = 1.0
    debt_turns: int = 0
    turns_since_bot_reply: int = 0
    cold_group_detected: bool = False
    avg_member_interval_seconds: float | None = None


class GroupAirGuardPolicy(Protocol):
    """Boundary policy for autonomous group chatter throttling."""

    def evaluate(self, snapshot: GroupAirGuardInput) -> GroupAirGuardDecision: ...


def _parse_iso_aware(raw: Any) -> datetime | None:
    if isinstance(raw, datetime) and raw.tzinfo is not None:
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _deterministic_unit_draw(*parts: str) -> float:
    digest_bytes = hashlib.sha256("\x1f".join(parts).encode("utf-8")).digest()
    value = int.from_bytes(digest_bytes[:8], "big")
    return value / float(1 << 64)


def _recent_member_cadence(
    timestamps: Sequence[datetime],
    at: datetime,
) -> tuple[float | None, bool]:
    """Compute average interval of the latest 10 member messages & cold-group state."""
    valid = sorted(ts for ts in timestamps if isinstance(ts, datetime) and ts.tzinfo is not None and ts <= at)
    tail = valid[-_RECENT_INTERVAL_SAMPLE:]
    if len(tail) < 2:
        return None, False
    gaps = [
        max(0.0, (tail[idx] - tail[idx - 1]).total_seconds())
        for idx in range(1, len(tail))
    ]
    avg_gap = sum(gaps) / len(gaps)
    latest_idle = max(0.0, (at - tail[-1]).total_seconds())
    cold = (
        avg_gap >= _COLD_GROUP_MIN_AVG_INTERVAL_SECONDS
        or (avg_gap > 0.0 and latest_idle >= avg_gap * _COLD_GROUP_SILENCE_RATIO and latest_idle >= 30.0)
    )
    return round(avg_gap, 3), cold


class PromptHintAirGuardPolicy:
    """Classic upstream policy: only honors explicit high-intensity closeout."""

    def evaluate(self, snapshot: GroupAirGuardInput) -> GroupAirGuardDecision:
        if not snapshot.reason:
            return GroupAirGuardDecision(allowed=False, reason="no_candidate")
        if snapshot.echo_loop_backoff:
            return GroupAirGuardDecision(allowed=False, reason="peer_echo_loop_backoff")
        if snapshot.addressed or allows(snapshot.reason, snapshot.closeout):
            return GroupAirGuardDecision(allowed=True, reason="prompt_hint_allow")
        return GroupAirGuardDecision(allowed=False, reason="high_intensity_closeout")


class HardDebtAirGuardPolicy:
    """Clean-room hard rhythm anti-chatter guard reusing ``GroupSpeechLedger``.

    Zero LLM cost and zero hardcoded wordlists:
    1. Explicit addresses & bypass reasons always pass immediately.
    2. Computes cold-group silence awareness from the last 10 member intervals.
    3. Enforces turn-debt cooldown derived from recent bot replies and
       ``GroupSpeechLedger`` adaptive weight.
    4. Applies a quadratic inspection probability curve with deterministic
       replayable sampling for autonomous interjections.
    """

    def evaluate(self, snapshot: GroupAirGuardInput) -> GroupAirGuardDecision:
        if not snapshot.reason:
            return GroupAirGuardDecision(allowed=False, reason="no_candidate", inspect_probability=0.0)
        if snapshot.echo_loop_backoff:
            return GroupAirGuardDecision(allowed=False, reason="peer_echo_loop_backoff", inspect_probability=0.0)
        if snapshot.addressed or snapshot.reason in BYPASS_REASONS:
            return GroupAirGuardDecision(allowed=True, reason="addressed_bypass", inspect_probability=1.0)
        if not allows(snapshot.reason, snapshot.closeout):
            return GroupAirGuardDecision(allowed=False, reason="high_intensity_closeout", inspect_probability=0.0)

        avg_interval, cold_group = _recent_member_cadence(snapshot.recent_member_timestamps, snapshot.at)
        window_start = snapshot.at - timedelta(seconds=max(1, int(snapshot.window_seconds)))
        eligible_rounds = sorted(
            when for when in snapshot.bot_rounds
            if isinstance(when, datetime) and when.tzinfo is not None and when <= snapshot.at
        )
        recent_bot_replies = sum(1 for when in eligible_rounds if when >= window_start)

        ledger = snapshot.ledger_record if isinstance(snapshot.ledger_record, Mapping) else {}
        try:
            ledger_weight = float(ledger.get("weight", 0.6))
        except (TypeError, ValueError):
            ledger_weight = 0.6
        ledger_weight = min(1.0, max(0.2, ledger_weight))

        last_bot_at = eligible_rounds[-1] if eligible_rounds else None
        ledger_last_at = _parse_iso_aware(ledger.get("last_act_at"))
        if ledger_last_at is not None and ledger_last_at <= snapshot.at:
            last_bot_at = ledger_last_at if last_bot_at is None else max(last_bot_at, ledger_last_at)

        member_after_bot = [
            ts for ts in snapshot.recent_member_timestamps
            if isinstance(ts, datetime) and ts.tzinfo is not None and ts <= snapshot.at
            and (last_bot_at is None or ts > last_bot_at)
        ]
        turns_since_bot = len(member_after_bot)

        # Turn-debt hard deduction (0 LLM calls): speaking recently incurs turn debt
        # that must be repaid by other members speaking before autonomous re-entry.
        debt_turns = 0
        if last_bot_at is not None and recent_bot_replies > 0:
            base_debt = min(_MAX_TURN_DEBT, recent_bot_replies * 2)
            # Low GroupSpeechLedger weight (after ignored interjections) adds debt.
            if ledger_weight < 0.45:
                base_debt = min(_MAX_TURN_DEBT, base_debt + 2)
            elif ledger_weight < 0.6:
                base_debt = min(_MAX_TURN_DEBT, base_debt + 1)
            if cold_group and base_debt > 0:
                base_debt = max(0, base_debt - 1)
            debt_turns = base_debt

        if debt_turns > 0 and turns_since_bot < debt_turns:
            return GroupAirGuardDecision(
                allowed=False,
                reason="turn_debt_active",
                inspect_probability=0.0,
                debt_turns=debt_turns,
                turns_since_bot_reply=turns_since_bot,
                cold_group_detected=cold_group,
                avg_member_interval_seconds=avg_interval,
            )

        # Quadratic inspection probability curve modulated by GroupSpeechLedger
        # weight, remaining window headroom, and cold-group silence boost.
        max_replies = max(1, int(snapshot.max_bot_replies))
        headroom = max(0.0, 1.0 - (recent_bot_replies / float(max_replies)))
        linear_interest = ledger_weight * (0.4 + 0.6 * headroom)
        probability = linear_interest * linear_interest
        if cold_group:
            probability = min(1.0, probability * 1.35)
        probability = round(min(1.0, max(_MIN_AUTONOMOUS_PROBABILITY, probability)), 4)

        draw = _deterministic_unit_draw(
            "hard_debt_air_guard",
            str(snapshot.owner_key or ""),
            str(snapshot.event_id or ""),
            snapshot.at.isoformat(),
        )
        if draw >= probability:
            return GroupAirGuardDecision(
                allowed=False,
                reason="quadratic_probability_skip",
                inspect_probability=probability,
                debt_turns=debt_turns,
                turns_since_bot_reply=turns_since_bot,
                cold_group_detected=cold_group,
                avg_member_interval_seconds=avg_interval,
            )
        return GroupAirGuardDecision(
            allowed=True,
            reason="hard_debt_allow",
            inspect_probability=probability,
            debt_turns=debt_turns,
            turns_since_bot_reply=turns_since_bot,
            cold_group_detected=cold_group,
            avg_member_interval_seconds=avg_interval,
        )


GROUP_AIR_GUARD_REGISTRY: MappingProxyType[str, GroupAirGuardPolicy] = MappingProxyType({
    "prompt_hint": PromptHintAirGuardPolicy(),
    "hard_debt": HardDebtAirGuardPolicy(),
})


def resolve_group_air_guard_policy(mode: str | None) -> GroupAirGuardPolicy:
    """Resolve the air-guard strategy from ``GROUP_AIR_GUARD_REGISTRY``."""
    key = str(mode or DEFAULT_GROUP_AIR_GUARD_MODE).strip().lower()
    return GROUP_AIR_GUARD_REGISTRY.get(key, GROUP_AIR_GUARD_REGISTRY[DEFAULT_GROUP_AIR_GUARD_MODE])


def evaluate_group_air_guard(mode: str | None, snapshot: GroupAirGuardInput) -> GroupAirGuardDecision:
    """Dispatch air-guard evaluation through the boundary policy registry."""
    return resolve_group_air_guard_policy(mode).evaluate(snapshot)


def state(rounds, at, *, window_seconds, threshold, cooldown_seconds):
    """Return the closeout state for already-returned role turns.

    ``rounds`` are timestamps of confirmed delivered turns.  A burst is
    ``threshold`` turns whose first and last timestamps fit in the window.
    Recomputing from bounded history makes the state replay-safe and leaves no
    separate mutable cooldown row to get stale.
    """
    if type(at) is not datetime or at.tzinfo is None:
        raise ValueError("high-intensity group closeout needs an aware time")
    if type(window_seconds) is not int or window_seconds < 1:
        raise ValueError("high-intensity window is invalid")
    if type(threshold) is not int or threshold < 2:
        raise ValueError("high-intensity threshold is invalid")
    if type(cooldown_seconds) is not int or cooldown_seconds < 0:
        raise ValueError("high-intensity cooldown is invalid")
    eligible = sorted(when for when in rounds if isinstance(when, datetime) and when <= at)
    until = None
    for end in range(threshold - 1, len(eligible)):
        burst = eligible[end - threshold + 1:end + 1]
        if (burst[-1] - burst[0]).total_seconds() <= window_seconds:
            candidate = burst[-1] + timedelta(seconds=cooldown_seconds)
            until = candidate if until is None else max(until, candidate)
    active = until is not None and at < until
    start = at - timedelta(seconds=window_seconds)
    return {
        "active": active,
        "recent_wakeups": sum(when >= start for when in eligible),
        "threshold": threshold,
        "window_seconds": window_seconds,
        "cooldown_seconds": cooldown_seconds,
        "until": until.isoformat() if active and until is not None else "",
        "remaining_seconds": max(0, round((until - at).total_seconds())) if active and until is not None else 0,
    }


def allows(reason, closeout):
    """Whether a candidate reason can still speak during the closeout."""
    return not closeout.get("active") or reason in BYPASS_REASONS
