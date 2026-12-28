"""Pure-domain group chat view rhythm, turn-debt pacing, silent-view prediction,
short wait-watch loop, distance-weighted probabilistic quoting, and unified
chatroom transcript with short ``mN`` message aliases.

Clean-room domain implementation (zero host/AstrBot imports, zero NLP wordlists).
Conceptual architecture inspired by MaiBot/MaiSaka (see ``THIRD_PARTY_NOTICES.md``).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import re
from types import MappingProxyType
from typing import Any
from zoneinfo import ZoneInfo

from companion_v2.execution.models import digest
from .group_observation import parse_moment


GROUP_TALK_VALUE_PRESETS: MappingProxyType[str, float] = MappingProxyType({
    "off": 0.0,
    "quiet": 0.15,
    "normal": 0.35,
    "active": 0.60,
})
DEFAULT_WAIT_WATCH_SECONDS: float = 12.0
MAX_CONSECUTIVE_WAITS: int = 3
MAX_TURN_DEBT: int = 32
MAX_TRACKED_GROUPS: int = 256
MAX_INTERVAL_SAMPLES: int = 16
MAX_TRANSCRIPT_ENTRIES: int = 16
_SHORT_ALIAS_RE = re.compile(r"^m([1-9]\d{0,2})$")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def resolve_talk_value(raw: Any, *, default: float = 0.0) -> float:
    """Resolve a numeric ``talk_value`` in ``[0.0, 1.0]`` or named preset string."""
    if raw is None or isinstance(raw, bool):
        return _clamp(float(default), 0.0, 1.0)
    if isinstance(raw, str):
        key = raw.strip().lower()
        if not key:
            return _clamp(float(default), 0.0, 1.0)
        if key in GROUP_TALK_VALUE_PRESETS:
            return GROUP_TALK_VALUE_PRESETS[key]
        try:
            parsed = float(key)
        except ValueError:
            return _clamp(float(default), 0.0, 1.0)
        return _clamp(parsed, 0.0, 1.0) if math.isfinite(parsed) else _clamp(float(default), 0.0, 1.0)
    if isinstance(raw, (int, float)):
        parsed = float(raw)
        return _clamp(parsed, 0.0, 1.0) if math.isfinite(parsed) else _clamp(float(default), 0.0, 1.0)
    return _clamp(float(default), 0.0, 1.0)


def view_probability(talk_value: Any) -> float:
    """Quadratic view-check probability ``P_view = clamp(talk_value, 0, 1) ** 2``."""
    v = resolve_talk_value(talk_value)
    return round(v * v, 6)


def regular_turn_budget(talk_value: Any) -> int:
    """Regular active-cycle reply budget: ``ceil(16 * talk_value)`` capped at 8 (<0.5) or 16 (>=0.5)."""
    v = resolve_talk_value(talk_value)
    if v <= 0.0:
        return 0
    cap = 8 if v < 0.5 else 16
    return min(cap, max(1, math.ceil(16.0 * v)))


def deterministic_view_draw(
    scope_key: str,
    event_id: str,
    probability: float,
    *,
    salt: str = "natural_view",
) -> bool:
    """Deterministic unit-interval hash draw so re-evaluations of one event stay stable."""
    if probability <= 0.0:
        return False
    if probability >= 1.0:
        return True
    token = digest(["group-view-rhythm.v1", salt, str(scope_key), str(event_id)])
    sample = int(token[:16], 16) / float(1 << 64)
    return sample < probability


def predict_next_silence_seconds(
    intervals: Sequence[float],
    *,
    min_seconds: float = 15.0,
    max_seconds: float = 300.0,
    calm_multiplier: float = 1.5,
) -> float | None:
    """Predict silence threshold from current & previous external message arrival intervals.

    Excludes non-positive or implausibly large gaps (>3600s). Averages the previous
    and current window means when at least 4 samples exist, or uses the available
    window mean when 2-3 samples exist. Returns ``None`` with fewer than 2 samples.
    """
    clean = [
        float(gap)
        for gap in intervals
        if isinstance(gap, (int, float)) and not isinstance(gap, bool)
        and math.isfinite(gap) and 0.0 < float(gap) <= 3600.0
    ]
    if len(clean) < 2:
        return None
    recent = clean[-8:]
    if len(recent) >= 4:
        mid = len(recent) // 2
        prev_mean = sum(recent[:mid]) / mid
        curr_mean = sum(recent[mid:]) / (len(recent) - mid)
        avg_gap = (prev_mean + curr_mean) * 0.5
    else:
        avg_gap = sum(recent) / len(recent)
    predicted = avg_gap * max(1.0, float(calm_multiplier))
    return round(_clamp(predicted, float(min_seconds), float(max_seconds)), 2)


@dataclass(frozen=True)
class ViewDecision:
    """Result of evaluating a natural-view, silent-view, or wait-due check."""

    admit: bool
    reason: str
    probability: float
    debt_consumed: bool = False
    debt_remaining: int = 0


@dataclass(frozen=True)
class WaitWatchState:
    """Result of registering a short Laya ``wait`` observation timer."""

    active: bool
    wake_at: float | None
    consecutive_waits: int
    exhausted: bool


@dataclass
class _GroupRhythmState:
    active_turns: int = 0
    debt: int = 0
    recent_external_intervals: deque[float] = None  # type: ignore[assignment]
    last_external_at: float | None = None
    last_silent_view_at: float | None = None
    last_bot_reply_at: float | None = None
    consecutive_waits: int = 0
    wait_until: float | None = None

    def __post_init__(self) -> None:
        if self.recent_external_intervals is None:
            self.recent_external_intervals = deque(maxlen=MAX_INTERVAL_SAMPLES)


class GroupRhythmLedger:
    """Per-group bounded ledger tracking turn debt, silence intervals, and ``wait`` holds.

    Key invariants:
    - Over-budget autonomous turns accumulate ``debt``.
    - Ordinary ``natural_view`` draws that HIT consume 1 unit of ``debt`` and silently skip.
    - ``natural_view`` draws that MISS never repay debt; idle silence never repays debt.
    - Explicit ``@Bot`` / direct quotes (``forced=True``) bypass the draw and ALWAYS
      preserve remaining debt untouched.
    - Silent-view triggers at most once per quiet spell and only when ``debt == 0``.
    """

    def __init__(self, *, max_groups: int = MAX_TRACKED_GROUPS) -> None:
        self._max_groups = max(16, int(max_groups))
        self._groups: OrderedDict[str, _GroupRhythmState] = OrderedDict()

    def _state(self, group_key: str) -> _GroupRhythmState:
        key = str(group_key or "").strip()
        state = self._groups.get(key)
        if state is None:
            state = _GroupRhythmState()
            self._groups[key] = state
            while len(self._groups) > self._max_groups:
                self._groups.popitem(last=False)
        else:
            self._groups.move_to_end(key)
        return state

    def observe_external_message(self, group_key: str, *, timestamp: float) -> dict[str, Any]:
        """Record an incoming non-bot member message timestamp."""
        state = self._state(group_key)
        ts = float(timestamp)
        if state.last_external_at is not None:
            gap = ts - state.last_external_at
            if gap < 0.0:
                return self.state_snapshot(group_key)
            if 0.0 < gap <= 3600.0:
                state.recent_external_intervals.append(gap)
            elif gap > 3600.0:
                # A gap outside the existing cadence horizon is a new conversation.
                state.recent_external_intervals.clear()
                state.active_turns = state.debt = 0
        if state.last_external_at is None or ts >= state.last_external_at:
            state.last_external_at = ts
        # New external speech clears any pending silence one-shot and wakes active wait holds.
        state.last_silent_view_at = None
        state.wait_until = None
        state.consecutive_waits = 0
        return self.state_snapshot(group_key)

    def record_bot_turn(
        self,
        group_key: str,
        *,
        talk_value: Any,
        forced: bool = False,
        timestamp: float | None = None,
    ) -> dict[str, Any]:
        """Record a completed bot turn; over-budget autonomous turns accrue debt."""
        state = self._state(group_key)
        if timestamp is not None:
            state.last_bot_reply_at = float(timestamp)
        if forced:
            # Explicit @ / direct quote never forgives or alters accrued debt.
            return self.state_snapshot(group_key)
        budget = regular_turn_budget(talk_value)
        state.active_turns += 1
        if budget == 0 or state.active_turns > budget:
            state.debt = min(MAX_TURN_DEBT, state.debt + 1)
        return self.state_snapshot(group_key)

    def evaluate_natural_view(
        self,
        group_key: str,
        *,
        talk_value: Any,
        event_id: str,
        forced: bool = False,
    ) -> ViewDecision:
        """Evaluate whether a group message batch earns a view check (or repays debt)."""
        state = self._state(group_key)
        if forced:
            return ViewDecision(
                admit=True,
                reason="forced",
                probability=1.0,
                debt_consumed=False,
                debt_remaining=state.debt,
            )
        prob = view_probability(talk_value)
        if prob <= 0.0:
            return ViewDecision(
                admit=False,
                reason="disabled",
                probability=0.0,
                debt_consumed=False,
                debt_remaining=state.debt,
            )
        drawn = deterministic_view_draw(group_key, event_id, prob, salt="natural_view")
        if not drawn:
            return ViewDecision(
                admit=False,
                reason="draw_miss",
                probability=prob,
                debt_consumed=False,
                debt_remaining=state.debt,
            )
        if state.debt > 0:
            state.debt -= 1
            if state.debt == 0:
                state.active_turns = 0
            return ViewDecision(
                admit=False,
                reason="debt_repaid",
                probability=prob,
                debt_consumed=True,
                debt_remaining=state.debt,
            )
        return ViewDecision(
            admit=True,
            reason="natural_view",
            probability=prob,
            debt_consumed=False,
            debt_remaining=0,
        )

    def predicted_silence_seconds(
        self,
        group_key: str,
        *,
        min_seconds: float = 15.0,
        max_seconds: float = 300.0,
    ) -> float | None:
        state = self._groups.get(str(group_key or "").strip())
        if state is None:
            return None
        return predict_next_silence_seconds(
            tuple(state.recent_external_intervals),
            min_seconds=min_seconds,
            max_seconds=max_seconds,
        )

    def check_silent_view(
        self,
        group_key: str,
        *,
        now_ts: float,
        talk_value: Any,
        seed_id: str = "",
        min_seconds: float = 15.0,
        max_seconds: float = 300.0,
    ) -> ViewDecision:
        """Trigger at most one probabilistic silent check after predicted quiet interval."""
        state = self._state(group_key)
        prob = view_probability(talk_value)
        if prob <= 0.0:
            return ViewDecision(admit=False, reason="disabled", probability=0.0, debt_remaining=state.debt)
        if state.debt > 0:
            return ViewDecision(admit=False, reason="debt_blocked", probability=prob, debt_remaining=state.debt)
        if state.last_external_at is None:
            return ViewDecision(admit=False, reason="no_external_history", probability=prob, debt_remaining=0)
        if state.last_silent_view_at is not None and state.last_silent_view_at >= state.last_external_at:
            return ViewDecision(admit=False, reason="already_checked", probability=prob, debt_remaining=0)
        predicted = predict_next_silence_seconds(
            tuple(state.recent_external_intervals),
            min_seconds=min_seconds,
            max_seconds=max_seconds,
        )
        if predicted is None:
            return ViewDecision(admit=False, reason="insufficient_intervals", probability=prob, debt_remaining=0)
        elapsed = float(now_ts) - state.last_external_at
        if elapsed < predicted:
            return ViewDecision(admit=False, reason="not_silent_yet", probability=prob, debt_remaining=0)
        state.last_silent_view_at = float(now_ts)
        draw_seed = seed_id or f"silent:{int(state.last_external_at)}:{int(predicted)}"
        drawn = deterministic_view_draw(group_key, draw_seed, prob, salt="silent_view")
        return ViewDecision(
            admit=drawn,
            reason="silent_view" if drawn else "silent_draw_miss",
            probability=prob,
            debt_remaining=0,
        )

    def register_wait(
        self,
        group_key: str,
        *,
        now_ts: float,
        wait_seconds: float = DEFAULT_WAIT_WATCH_SECONDS,
        max_consecutive_waits: int = MAX_CONSECUTIVE_WAITS,
    ) -> WaitWatchState:
        """Schedule a bounded short watch hold when Laya returns ``action == 'wait'``."""
        state = self._state(group_key)
        limit = max(1, int(max_consecutive_waits))
        if state.consecutive_waits >= limit:
            state.wait_until = None
            return WaitWatchState(
                active=False,
                wake_at=None,
                consecutive_waits=state.consecutive_waits,
                exhausted=True,
            )
        clamped_wait = _clamp(float(wait_seconds), 3.0, 60.0)
        state.consecutive_waits += 1
        state.wait_until = float(now_ts) + clamped_wait
        return WaitWatchState(
            active=True,
            wake_at=state.wait_until,
            consecutive_waits=state.consecutive_waits,
            exhausted=False,
        )

    def expire_wait(self, key, *, wake_at, now_ts) -> bool:
        """Consume this exact watch once without drawing another reply chance."""
        state = self._groups.get(key)
        if state is None or state.wait_until != wake_at or wake_at is None or now_ts < wake_at:
            return False
        state.wait_until = None
        return True

    def check_wait_due(
        self,
        group_key: str,
        *,
        now_ts: float,
        talk_value: Any,
        seed_id: str = "",
    ) -> ViewDecision:
        """Evaluate whether a previously registered ``wait`` timer matured without new chatter."""
        state = self._state(group_key)
        prob = view_probability(talk_value)
        if state.wait_until is None:
            return ViewDecision(admit=False, reason="no_active_wait", probability=prob, debt_remaining=state.debt)
        if float(now_ts) < state.wait_until:
            return ViewDecision(admit=False, reason="wait_pending", probability=prob, debt_remaining=state.debt)
        wake_ts = state.wait_until
        state.wait_until = None
        if state.debt > 0:
            return ViewDecision(admit=False, reason="debt_blocked", probability=prob, debt_remaining=state.debt)
        if prob <= 0.0:
            return ViewDecision(admit=False, reason="disabled", probability=0.0, debt_remaining=0)
        draw_seed = seed_id or f"wait:{int(wake_ts)}:{state.consecutive_waits}"
        drawn = deterministic_view_draw(group_key, draw_seed, prob, salt="wait_recheck")
        return ViewDecision(
            admit=drawn,
            reason="wait_recheck" if drawn else "wait_draw_miss",
            probability=prob,
            debt_remaining=0,
        )

    def state_snapshot(self, group_key: str) -> dict[str, Any]:
        state = self._groups.get(str(group_key or "").strip())
        if state is None:
            return {
                "active_turns": 0,
                "debt": 0,
                "interval_count": 0,
                "last_external_at": None,
                "consecutive_waits": 0,
                "wait_until": None,
            }
        return {
            "active_turns": state.active_turns,
            "debt": state.debt,
            "interval_count": len(state.recent_external_intervals),
            "last_external_at": state.last_external_at,
            "consecutive_waits": state.consecutive_waits,
            "wait_until": state.wait_until,
        }

    def reset_group(self, group_key: str) -> None:
        self._groups.pop(str(group_key or "").strip(), None)


class GroupWaitWatchScheduler:
    """Async cancellable short watch scheduler for Laya ``action == 'wait'`` turns.

    Holds at most one timer task per group. Incoming group messages cancel the timer
    immediately (early wake-up); if the timer matures with no new messages, the
    callback runs once.
    """

    def __init__(self, ledger: GroupRhythmLedger) -> None:
        self.ledger = ledger
        self._tasks: dict[str, asyncio.Task] = {}

    def schedule(
        self,
        group_key: str,
        *,
        now_ts: float,
        wait_seconds: float = DEFAULT_WAIT_WATCH_SECONDS,
        max_consecutive_waits: int = MAX_CONSECUTIVE_WAITS,
        on_due: Callable[[str, WaitWatchState], Awaitable[Any]] | None = None,
    ) -> WaitWatchState:
        key = str(group_key or "").strip()
        self.cancel(key)
        watch = self.ledger.register_wait(
            key,
            now_ts=now_ts,
            wait_seconds=wait_seconds,
            max_consecutive_waits=max_consecutive_waits,
        )
        if not watch.active or on_due is None:
            return watch
        delay = max(0.0, (watch.wake_at or now_ts) - now_ts)

        async def _runner():
            try:
                await asyncio.sleep(delay)
                await on_due(key, watch)
            except asyncio.CancelledError:
                raise
            finally:
                if self._tasks.get(key) is asyncio.current_task():
                    self._tasks.pop(key, None)

        self._tasks[key] = asyncio.create_task(_runner(), name=f"group-wait-watch:{key[:32]}")
        return watch

    def on_new_message(self, group_key: str, *, timestamp: float) -> dict[str, Any]:
        key = str(group_key or "").strip()
        self.cancel(key)
        return self.ledger.observe_external_message(key, timestamp=timestamp)

    def cancel(self, group_key: str) -> bool:
        task = self._tasks.pop(str(group_key or "").strip(), None)
        if task is not None and not task.done():
            task.cancel()
            return True
        return False

    async def close(self) -> None:
        tasks = tuple(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------------------
# Distance-weighted probabilistic quoting (human-like group reply quoting)
# ---------------------------------------------------------------------------

def distance_quote_multiplier(target_distance: int) -> float:
    """Return distance multiplier: 0->0.5, 1-2->1.0, 3-5->1.1, >=6->1.5."""
    dist = max(0, int(target_distance))
    if dist == 0:
        return 0.5
    if dist <= 2:
        return 1.0
    if dist <= 5:
        return 1.1
    return 1.5


def probabilistic_quote_probability(
    *,
    reply_chars: int,
    prev_was_self: bool,
    elapsed_seconds: float,
    target_distance: int,
) -> float:
    """Compute human-like quote probability from 8 state buckets x distance multiplier.

    - Tightly adjacent fast replies (``distance == 0``) stay restrained (~12-20%).
    - Replies targeting an older message (``distance >= 6``) quote at high probability (~80-98%).
    - Consecutive self-messages suppress redundant quoting unless messages intervened.
    """
    chars = max(0, int(reply_chars))
    elapsed = max(0.0, float(elapsed_seconds))
    is_empty = chars == 0
    is_long = chars > 50

    if is_empty:
        if prev_was_self:
            base = 0.12 if elapsed < 3.0 else (0.24 if elapsed < 60.0 else 0.42)
        else:
            base = 0.20 if elapsed < 3.0 else (0.38 if elapsed < 60.0 else 0.58)
    elif prev_was_self:
        if elapsed < 3.0:
            base = 0.22 if is_long else 0.16
        elif elapsed < 60.0:
            base = 0.40 if is_long else 0.30
        else:
            base = 0.62 if is_long else 0.52
    else:
        if elapsed < 3.0:
            base = 0.34 if is_long else 0.26
        elif elapsed < 60.0:
            base = 0.64 if is_long else 0.56
        else:
            base = 0.78 if is_long else 0.68

    scaled = base * distance_quote_multiplier(target_distance)
    return round(_clamp(scaled, 0.0, 0.98), 4)


def should_attach_probabilistic_quote(
    *,
    seed_key: str,
    target_id: str,
    reply_chars: int,
    prev_was_self: bool,
    elapsed_seconds: float,
    target_distance: int,
) -> tuple[bool, float]:
    """Deterministically decide whether to attach ``Reply(id)`` under probabilistic policy."""
    prob = probabilistic_quote_probability(
        reply_chars=reply_chars,
        prev_was_self=prev_was_self,
        elapsed_seconds=elapsed_seconds,
        target_distance=target_distance,
    )
    if not str(target_id or "").strip():
        return False, prob
    token = digest([
        "group-prob-quote.v1",
        str(seed_key),
        str(target_id),
        int(max(0, target_distance)),
        int(max(0, reply_chars)),
    ])
    sample = int(token[:16], 16) / float(1 << 64)
    return sample < prob, prob


def private_burst_quote_probability(
    *,
    previous_burst: int,
    target_distance: int,
    reply_chars: int = 20,
    prev_was_self: bool = False,
    elapsed_seconds: float = 0.0,
) -> float:
    """Logistic probability for quoting a specific message inside a private multi-message burst.

    - Single-message Q&A (``previous_burst <= 1`` and ``target_distance == 0``) stays
      restrained (< 5%) so normal 1-to-1 private chat stays clean and clutter-free.
    - When the user sent a multi-message burst (``>= 3`` messages) and the reply targets
      an earlier line (``target_distance >= 1``), probability rises smoothly (>= 60%) so
      the user immediately knows which thought is being answered.
    """
    burst = max(1, int(previous_burst))
    dist = max(0, int(target_distance))
    chars = max(0, int(reply_chars))
    elapsed = max(0.0, float(elapsed_seconds))
    if prev_was_self and dist == 0:
        return 0.01
    if burst <= 1 and dist == 0:
        return 0.02 if elapsed < 120.0 else 0.08
    z = (
        -2.9
        + 0.85 * min(6, burst - 1)
        + 1.35 * min(5, dist)
        + (0.35 if elapsed >= 60.0 else 0.0)
        - (0.35 if chars > 80 else 0.0)
        - (0.60 if prev_was_self else 0.0)
    )
    prob = 1.0 / (1.0 + math.exp(-z))
    return round(_clamp(prob, 0.01, 0.95), 4)


def should_attach_private_burst_quote(
    *,
    seed_key: str,
    target_id: str,
    previous_burst: int,
    target_distance: int,
    reply_chars: int = 20,
    prev_was_self: bool = False,
    elapsed_seconds: float = 0.0,
) -> tuple[bool, float]:
    """Deterministically decide whether to attach ``Reply(id)`` on a private multi-message burst."""
    prob = private_burst_quote_probability(
        previous_burst=previous_burst,
        target_distance=target_distance,
        reply_chars=reply_chars,
        prev_was_self=prev_was_self,
        elapsed_seconds=elapsed_seconds,
    )
    if not str(target_id or "").strip():
        return False, prob
    token = digest([
        "private-burst-quote.v1",
        str(seed_key),
        str(target_id),
        int(max(1, previous_burst)),
        int(max(0, target_distance)),
        int(max(0, reply_chars)),
    ])
    sample = int(token[:16], 16) / float(1 << 64)
    return sample < prob, prob


def should_buffer_unmentioned_group_first_bubble(
    *,
    channel: str,
    freshness_gate_enabled: bool,
    voluntary_silence_enabled: bool = False,
    is_directly_addressed: bool = False,
) -> bool:
    """Buffer group first bubble pre-TTS ONLY on unmentioned turns so stale/silent drafts emit 0 text & 0 voice.

    Directly mentioned / quoted replies bypass buffering for snappy low-TTFB responsiveness.
    """
    if str(channel or "").strip().lower() != "group":
        return False
    if is_directly_addressed:
        return False
    return bool(freshness_gate_enabled or voluntary_silence_enabled)


# ---------------------------------------------------------------------------
# Unified chatroom transcript with immutable short ``mN`` message alias map
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UnifiedTranscriptResult:
    """Unified chronological group transcript and immutable ``mN -> message_id`` map."""

    lines: tuple[str, ...]
    entries: tuple[dict[str, Any], ...]
    alias_to_message_id: MappingProxyType[str, str]
    alias_to_meta: MappingProxyType[str, dict[str, Any]]


def _format_hhmm(raw_ts: Any, tz: ZoneInfo | timezone) -> str:
    moment = raw_ts if isinstance(raw_ts, datetime) else parse_moment(raw_ts)
    if moment is None:
        return "--:--"
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(tz).strftime("%H:%M")


def _sort_ts(raw_ts: Any) -> float:
    moment = raw_ts if isinstance(raw_ts, datetime) else parse_moment(raw_ts)
    if moment is None:
        return 0.0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _format_member_display_label(
    speaker_id: str,
    *,
    explicit_name: str = "",
    display_names: Mapping[str, str] | None = None,
) -> str:
    sid = str(speaker_id or "").strip()
    name = " ".join(str(explicit_name or "").split()).strip()
    if not name and isinstance(display_names, Mapping) and sid:
        name = " ".join(str(display_names.get(sid) or "").split()).strip()
    name = name.replace("[", "").replace("]", "").replace("\n", " ")[:28]
    tail = sid[-4:] if len(sid) > 4 else sid
    if name:
        return f"{name}(*{tail})" if tail else name
    return f"群友(*{tail})" if tail else "群友"


def build_unified_group_transcript(
    member_items: Sequence[Mapping[str, Any]],
    bot_turns: Sequence[Mapping[str, Any]] = (),
    *,
    display_names: Mapping[str, str] | None = None,
    bot_label: str = "我",
    timezone_name: str = "Asia/Shanghai",
    max_entries: int = MAX_TRANSCRIPT_ENTRIES,
) -> UnifiedTranscriptResult:
    """Build unified ``[HH:MM][mN][nickname]`` transcript with interleaved ``[我]`` replies.

    Produces an immutable ``alias_to_message_id`` map (``m1``..``m16``) so the model
    references short aliases instead of hallucinating long platform message IDs.
    """
    try:
        tz: ZoneInfo | timezone = ZoneInfo(timezone_name)
    except Exception:
        tz = timezone.utc

    timeline: list[tuple[float, int, dict[str, Any]]] = []
    order_idx = 0
    for item in member_items or ():
        if not isinstance(item, Mapping):
            continue
        speaker_id = str(item.get("speaker_id") or "").strip()
        text = " ".join(str(item.get("text") or "").split()).strip()
        if not speaker_id or not text:
            continue
        raw_ts = item.get("received_at") or item.get("at") or ""
        msg_id = str(item.get("message_id") or item.get("event_id") or "").strip()
        explicit_name = str(item.get("display_name") or item.get("nickname") or "").strip()
        label = _format_member_display_label(
            speaker_id,
            explicit_name=explicit_name,
            display_names=display_names,
        )
        timeline.append((
            _sort_ts(raw_ts),
            order_idx,
            {
                "is_self": False,
                "speaker_id": speaker_id,
                "display_name": label,
                "message_id": msg_id,
                "time": _format_hhmm(raw_ts, tz),
                "text": text[:160],
            },
        ))
        order_idx += 1

    clean_bot_label = " ".join(str(bot_label or "我").split()).strip()[:16] or "我"
    for turn in bot_turns or ():
        if not isinstance(turn, Mapping):
            continue
        text = " ".join(str(turn.get("text") or "").split()).strip()
        if not text:
            continue
        raw_ts = turn.get("returned_at") or turn.get("delivered_at") or turn.get("at") or ""
        platform_ids = turn.get("platform_ids") or ()
        msg_id = str(platform_ids[0]).strip() if isinstance(platform_ids, (list, tuple)) and platform_ids else ""
        timeline.append((
            _sort_ts(raw_ts),
            order_idx,
            {
                "is_self": True,
                "speaker_id": "",
                "display_name": clean_bot_label,
                "message_id": msg_id,
                "time": _format_hhmm(raw_ts, tz),
                "text": text[:160],
            },
        ))
        order_idx += 1

    timeline.sort(key=lambda row: (row[0], row[1]))
    cap = max(1, min(MAX_TRANSCRIPT_ENTRIES, int(max_entries)))
    trimmed = [row[2] for row in timeline[-cap:]]

    lines: list[str] = []
    entries: list[dict[str, Any]] = []
    alias_to_id: dict[str, str] = {}
    alias_to_meta: dict[str, dict[str, Any]] = {}
    alias_seq = 0
    total = len(trimmed)

    for idx, row in enumerate(trimmed):
        distance_from_latest = (total - 1) - idx
        if row["is_self"]:
            line = f"[{row['time']}][{row['display_name']}] {row['text']}"
            lines.append(line)
            entries.append({
                "time": row["time"],
                "speaker": row["display_name"],
                "is_self": True,
                "text": row["text"],
            })
            continue
        alias = ""
        if row["message_id"]:
            alias_seq += 1
            alias = f"m{alias_seq}"
            alias_to_id[alias] = row["message_id"]
            alias_to_meta[alias] = {
                "alias": alias,
                "message_id": row["message_id"],
                "speaker_id": row["speaker_id"],
                "display_name": row["display_name"],
                "distance_from_latest": distance_from_latest,
                "time": row["time"],
            }
            line = f"[{row['time']}][{alias}][{row['display_name']}] {row['text']}"
        else:
            line = f"[{row['time']}][{row['display_name']}] {row['text']}"
        lines.append(line)
        entry: dict[str, Any] = {
            "time": row["time"],
            "speaker": row["display_name"],
            "speaker_id": row["speaker_id"],
            "text": row["text"],
        }
        if alias:
            entry["alias"] = alias
        entries.append(entry)

    return UnifiedTranscriptResult(
        lines=tuple(lines),
        entries=tuple(entries),
        alias_to_message_id=MappingProxyType(alias_to_id),
        alias_to_meta=MappingProxyType(alias_to_meta),
    )


def resolve_short_message_alias(alias: Any, alias_map: Mapping[str, str] | None) -> str:
    """Resolve a short ``mN`` alias strictly against the turn's immutable whitelist."""
    if not isinstance(alias_map, Mapping) or not alias_map:
        return ""
    cleaned = str(alias or "").strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        cleaned = cleaned[1:-1].strip()
    if not _SHORT_ALIAS_RE.match(cleaned):
        return ""
    resolved = alias_map.get(cleaned)
    return str(resolved).strip() if isinstance(resolved, str) and resolved.strip() else ""


__all__ = [
    "DEFAULT_WAIT_WATCH_SECONDS",
    "GROUP_TALK_VALUE_PRESETS",
    "GroupRhythmLedger",
    "GroupWaitWatchScheduler",
    "MAX_CONSECUTIVE_WAITS",
    "MAX_TRANSCRIPT_ENTRIES",
    "MAX_TURN_DEBT",
    "UnifiedTranscriptResult",
    "ViewDecision",
    "WaitWatchState",
    "build_unified_group_transcript",
    "deterministic_view_draw",
    "distance_quote_multiplier",
    "predict_next_silence_seconds",
    "private_burst_quote_probability",
    "probabilistic_quote_probability",
    "regular_turn_budget",
    "resolve_short_message_alias",
    "resolve_talk_value",
    "should_attach_private_burst_quote",
    "should_attach_probabilistic_quote",
    "should_buffer_unmentioned_group_first_bubble",
    "view_probability",
]
