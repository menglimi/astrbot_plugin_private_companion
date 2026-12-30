"""Pure-domain peer-bot echo and rapid alternating ping-pong loop breaker.

Prevents infinite quote/@ ping-pong loops between two bots in group chats
without interfering with natural human conversations (zero static wordlists,
zero over-defensive human suppression, zero host/AstrBot imports).

State machine per ``(group_key, sender_id)``:
- **Known Peer-Bot** (same-host multi-bot self IDs, configured peer-bot UIDs,
  or platform ``sender.is_bot`` flag): never blindly blacklisted (allows 1
  playful turn per window), always suppresses outbound ``Reply(id)`` + ``@``
  so the remote bot cannot be quote-triggered into a loop; rapid 2nd return
  within window enters exponential backoff (30s -> 120s -> 300s).
- **Unknown sender rapid alternating loop** (strictly ``sender -> bot -> sender
  -> bot`` with 0 third-party human interjections and every return within
  ``rapid_gap_seconds = 20s``):
  * Rounds 0..2: ``action="allow"`` (100% transparent to normal human chats).
  * Round 3: ``action="deescalate"`` — still replies naturally, but unilaterally
    strips outbound ``[CQ:reply]`` and ``@sender`` to break remote quote loops.
  * Round >= 4: ``action="backoff"`` — denies forced ``mention``/``quoted_reply``
    bypass with exponential backoff ``30s -> 120s -> 300s``.
- **Instant human-safe reset**:
  * ANY third-party speaker posting in the group immediately resets the group's
    active alternating chain to 0.
  * Any pause ``> human_pause_reset_seconds`` (45s) immediately resets to 0.
- **Pure read-only ``evaluate()``**:
  * All state mutations happen exclusively in ``observe_member_message()`` and
    ``observe_bot_reply()``; repeated ``evaluate()`` or
    ``should_suppress_quote_and_mention()`` queries never mutate backoff state.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
import threading
import time
from typing import Literal


EchoAction = Literal["allow", "deescalate", "backoff"]

DEFAULT_ALTERNATION_WINDOW_SECONDS = 90.0
DEFAULT_RAPID_GAP_SECONDS = 20.0
DEFAULT_HUMAN_PAUSE_RESET_SECONDS = 45.0
DEFAULT_DEESCALATE_ROUND = 3
DEFAULT_BACKOFF_ROUND = 4
DEFAULT_BACKOFF_SCHEDULE_SECONDS: tuple[float, ...] = (30.0, 120.0, 300.0)
_MAX_TRACKED_GROUPS = 512
_MAX_SENDERS_PER_GROUP = 64


@dataclass(frozen=True)
class PeerEchoDecision:
    """Pure-domain verdict for an inbound group turn or outbound quote decision."""

    action: EchoAction
    allow_bypass: bool
    suppress_quote_and_mention: bool
    backoff_seconds: float
    alternating_rounds: int
    is_known_peer_bot: bool
    reason: str


@dataclass
class _SenderLoopState:
    alternating_rounds: int = 0
    last_bot_reply_ts: float = 0.0
    last_sender_ts: float = 0.0
    backoff_until: float = 0.0
    backoff_level: int = 0


@dataclass
class _GroupEchoState:
    active_sender_id: str = ""
    last_speaker_was_bot: bool = False
    last_bot_reply_ts: float = 0.0
    last_human_ts: float = 0.0
    last_event_id: str = ""
    last_event_sender_id: str = ""
    last_event_prior_bot: bool = False
    last_event_prior_bot_ts: float = 0.0
    last_event_prior_human_ts: float = 0.0
    last_event_prior_active_sender: str = ""
    last_event_prior_rounds: int = 0
    last_event_prior_backoff_until: float = 0.0
    last_event_prior_backoff_level: int = 0
    last_event_prior_sender_ts: float = 0.0
    last_event_reset_states: dict[str, tuple[int, float, int]] = None  # type: ignore[assignment]
    last_event_counted: bool = False
    last_event_known_counted: bool = False
    senders: OrderedDict[str, _SenderLoopState] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.senders is None:
            self.senders = OrderedDict()
        if self.last_event_reset_states is None:
            self.last_event_reset_states = {}


class PeerEchoLoopBreaker:
    """Thread-safe, bounded per-(group, sender) echo & ping-pong circuit breaker."""

    def __init__(
        self,
        *,
        known_peer_bot_ids: Iterable[str] = (),
        rapid_gap_seconds: float = DEFAULT_RAPID_GAP_SECONDS,
        human_pause_reset_seconds: float = DEFAULT_HUMAN_PAUSE_RESET_SECONDS,
        deescalate_round: int = DEFAULT_DEESCALATE_ROUND,
        backoff_round: int = DEFAULT_BACKOFF_ROUND,
        backoff_schedule: tuple[float, ...] = DEFAULT_BACKOFF_SCHEDULE_SECONDS,
        max_groups: int = _MAX_TRACKED_GROUPS,
        clock=time.time,
    ) -> None:
        self._lock = threading.RLock()
        self._peer_bot_ids: set[str] = {
            str(uid).strip() for uid in (known_peer_bot_ids or ()) if str(uid).strip()
        }
        self._rapid_gap = max(1.0, float(rapid_gap_seconds))
        self._pause_reset = max(self._rapid_gap, float(human_pause_reset_seconds))
        self._deescalate_round = max(2, int(deescalate_round))
        self._backoff_round = max(self._deescalate_round + 1, int(backoff_round))
        self._backoff_schedule = tuple(
            max(1.0, float(v)) for v in (backoff_schedule or DEFAULT_BACKOFF_SCHEDULE_SECONDS)
        )
        self._max_groups = max(16, int(max_groups))
        self._clock = clock
        self._groups: OrderedDict[str, _GroupEchoState] = OrderedDict()

    def reset_group(self, group_key: str) -> bool:
        """Clear tracked echo-loop state for one group key."""
        gkey = str(group_key or "").strip()
        if not gkey:
            return False
        with self._lock:
            return self._groups.pop(gkey, None) is not None

    def reset_groups_matching(self, predicate) -> int:
        """Clear tracked echo-loop states for all group keys matching ``predicate``."""
        if not callable(predicate):
            return 0
        removed = 0
        with self._lock:
            for gkey in tuple(self._groups):
                try:
                    matched = bool(predicate(gkey))
                except Exception:
                    matched = False
                if matched:
                    self._groups.pop(gkey, None)
                    removed += 1
        return removed

    def register_peer_bot_ids(self, bot_ids: Iterable[str]) -> None:
        """Add same-host or operator-configured peer bot IDs."""
        with self._lock:
            for uid in bot_ids or ():
                clean = str(uid or "").strip()
                if clean:
                    self._peer_bot_ids.add(clean)

    def known_peer_bot_ids(self) -> frozenset[str]:
        """Return a snapshot of all registered peer-bot account IDs."""
        with self._lock:
            return frozenset(self._peer_bot_ids)

    def is_known_peer_bot(self, sender_id: str, *, extra_peer_ids: Iterable[str] = (), platform_is_bot: bool = False) -> bool:
        if platform_is_bot:
            return True
        clean = str(sender_id or "").strip()
        if not clean:
            return False
        with self._lock:
            if clean in self._peer_bot_ids:
                return True
        for uid in extra_peer_ids or ():
            if str(uid or "").strip() == clean:
                return True
        return False

    def _group_state(self, group_key: str) -> _GroupEchoState:
        state = self._groups.get(group_key)
        if state is None:
            state = _GroupEchoState()
            self._groups[group_key] = state
        self._groups.move_to_end(group_key)
        while len(self._groups) > self._max_groups:
            self._groups.popitem(last=False)
        return state

    def _sender_state(self, group: _GroupEchoState, sender_id: str) -> _SenderLoopState:
        st = group.senders.get(sender_id)
        if st is None:
            st = _SenderLoopState()
            group.senders[sender_id] = st
        group.senders.move_to_end(sender_id)
        while len(group.senders) > _MAX_SENDERS_PER_GROUP:
            group.senders.popitem(last=False)
        return st

    def _release_expired_backoff(
        self,
        rounds: int,
        backoff_until: float,
        backoff_level: int,
        last_sender_ts: float,
        ts: float,
        *,
        known: bool,
    ) -> tuple[int, float, int]:
        """Release expired backoff or reset loop state after a human-paced silence."""
        if backoff_until > 0.0 and ts >= backoff_until:
            if last_sender_ts > 0.0 and (ts - last_sender_ts) > self._pause_reset:
                return 0, 0.0, 0
            return (1 if known else self._deescalate_round), 0.0, backoff_level
        if backoff_until <= 0.0 and last_sender_ts > 0.0 and (ts - last_sender_ts) > self._pause_reset:
            return 0, 0.0, 0
        return rounds, backoff_until, backoff_level

    def observe_member_message(
        self,
        group_key: str,
        sender_id: str,
        *,
        now: float | None = None,
        addressed_bot: bool = False,
        is_known_peer_bot: bool = False,
        extra_peer_ids: Iterable[str] = (),
        event_id: str = "",
    ) -> None:
        """Observe an inbound non-self message in *group_key*.

        Any third-party member speaking immediately clears the previous
        two-party alternating chain (zero false positives in active human groups).
        When the same ``event_id`` is observed first during early intake and
        then re-observed with resolved addressing during candidate admission,
        the pre-event bot-turn snapshot is preserved so the message is neither
        double-counted nor prematurely wiped.
        """
        gkey = str(group_key or "").strip()
        sid = str(sender_id or "").strip()
        if not (gkey and sid):
            return
        ts = self._clock() if now is None else float(now)
        ev_id = str(event_id or "").strip()
        with self._lock:
            group = self._group_state(gkey)
            known = is_known_peer_bot or self.is_known_peer_bot(sid, extra_peer_ids=extra_peer_ids)

            if ev_id and group.last_event_id == ev_id and group.last_event_sender_id == sid:
                if group.last_event_counted:
                    if known and not group.last_event_known_counted:
                        group.last_event_known_counted = True
                        st = self._sender_state(group, sid)
                        if st.alternating_rounds >= 2 and st.backoff_until <= ts:
                            idx = min(st.backoff_level, len(self._backoff_schedule) - 1)
                            duration = self._backoff_schedule[idx]
                            st.backoff_until = max(st.backoff_until, ts + duration)
                            st.backoff_level = min(st.backoff_level + 1, len(self._backoff_schedule) - 1)
                    return
                if not addressed_bot and not known:
                    return
                st = self._sender_state(group, sid)
                base_rounds, base_until, base_level = self._release_expired_backoff(
                    group.last_event_prior_rounds,
                    group.last_event_prior_backoff_until,
                    group.last_event_prior_backoff_level,
                    group.last_event_prior_sender_ts,
                    ts,
                    known=known,
                )
                if group.last_event_prior_active_sender == sid:
                    if known:
                        # Stage 1 saw this sender without extra_peer_ids and treated it
                        # as human: restore last_human_ts and any cleared other senders.
                        group.last_human_ts = group.last_event_prior_human_ts
                        if group.last_event_reset_states:
                            for r_sid, (r_rounds, r_until, r_level) in group.last_event_reset_states.items():
                                restored = group.senders.get(r_sid)
                                if restored is not None:
                                    restored.alternating_rounds = r_rounds
                                    restored.backoff_until = r_until
                                    restored.backoff_level = r_level
                            group.last_event_reset_states.clear()
                    if group.last_event_prior_bot:
                        gap = max(0.0, ts - group.last_event_prior_bot_ts)
                        if gap > self._pause_reset:
                            st.alternating_rounds = 0
                            st.backoff_level = 0
                            st.backoff_until = 0.0
                        elif gap <= self._rapid_gap:
                            st.alternating_rounds = base_rounds + 1
                            st.backoff_level = base_level
                            st.backoff_until = base_until
                            if (known and st.alternating_rounds >= 2) or st.alternating_rounds >= self._backoff_round:
                                idx = min(st.backoff_level, len(self._backoff_schedule) - 1)
                                duration = self._backoff_schedule[idx]
                                st.backoff_until = max(st.backoff_until, ts + duration)
                                st.backoff_level = min(st.backoff_level + 1, len(self._backoff_schedule) - 1)
                            group.last_event_counted = True
                            group.last_event_known_counted = bool(known)
                elif known:
                    # Stage 1 saw a different sender without extra_peer_ids and treated it
                    # as a human interjection. Roll back every mistakenly cleared peer
                    # bot's state and last_human_ts, then advance this peer bot's 3+ Bot
                    # ring count cleanly using bot_replied_since (never masked by another
                    # peer bot speaking or entering backoff).
                    if group.last_event_reset_states:
                        for r_sid, (r_rounds, r_until, r_level) in group.last_event_reset_states.items():
                            restored = group.senders.get(r_sid)
                            if restored is not None:
                                restored.alternating_rounds = r_rounds
                                restored.backoff_until = r_until
                                restored.backoff_level = r_level
                        group.last_event_reset_states.clear()
                    group.last_human_ts = group.last_event_prior_human_ts
                    st.alternating_rounds = base_rounds
                    st.backoff_level = base_level
                    st.backoff_until = base_until
                    bot_replied_since = (
                        group.last_event_prior_bot_ts > 0.0
                        and group.last_event_prior_bot_ts >= group.last_human_ts
                        and group.last_event_prior_bot_ts >= group.last_event_prior_sender_ts
                    )
                    if bot_replied_since:
                        gap = max(0.0, ts - group.last_event_prior_bot_ts)
                        if gap > self._pause_reset:
                            st.alternating_rounds = 0
                            st.backoff_level = 0
                            st.backoff_until = 0.0
                        elif gap <= self._rapid_gap:
                            st.alternating_rounds = base_rounds + 1
                            st.backoff_level = base_level
                            st.backoff_until = base_until
                            group.last_event_counted = True
                            group.last_event_known_counted = True
                            if st.alternating_rounds >= 2:
                                idx = min(st.backoff_level, len(self._backoff_schedule) - 1)
                                duration = self._backoff_schedule[idx]
                                st.backoff_until = max(st.backoff_until, ts + duration)
                                st.backoff_level = min(st.backoff_level + 1, len(self._backoff_schedule) - 1)
                return

            prior_bot = group.last_speaker_was_bot
            prior_bot_ts = group.last_bot_reply_ts
            prior_human_ts = group.last_human_ts
            prior_active = group.active_sender_id
            prev_same_st = group.senders.get(sid)
            prior_rounds = prev_same_st.alternating_rounds if prev_same_st is not None else 0
            prior_backoff_until = prev_same_st.backoff_until if prev_same_st is not None else 0.0
            prior_backoff_level = prev_same_st.backoff_level if prev_same_st is not None else 0
            prior_sender_ts = prev_same_st.last_sender_ts if prev_same_st is not None else 0.0

            group.last_event_id = ev_id
            group.last_event_sender_id = sid
            group.last_event_prior_bot = prior_bot
            group.last_event_prior_bot_ts = prior_bot_ts
            group.last_event_prior_human_ts = prior_human_ts
            group.last_event_prior_active_sender = prior_active
            group.last_event_prior_rounds = prior_rounds
            group.last_event_prior_backoff_until = prior_backoff_until
            group.last_event_prior_backoff_level = prior_backoff_level
            group.last_event_prior_sender_ts = prior_sender_ts
            group.last_event_reset_states.clear()
            group.last_event_counted = False
            group.last_event_known_counted = False

            if group.active_sender_id and group.active_sender_id != sid:
                if not known:
                    # Non-peer (human) interjection resets all active peer-bot echo chains
                    # & backoffs in this group (snapshotted for Stage 2 rollback).
                    for other_sid, other_st in group.senders.items():
                        if other_sid == sid:
                            continue
                        if other_st.alternating_rounds or other_st.backoff_until > 0.0 or other_st.backoff_level:
                            group.last_event_reset_states[other_sid] = (
                                other_st.alternating_rounds,
                                other_st.backoff_until,
                                other_st.backoff_level,
                            )
                            other_st.alternating_rounds = 0
                            other_st.backoff_until = 0.0
                            other_st.backoff_level = 0
                    group.active_sender_id = sid
                    group.last_speaker_was_bot = False
                    group.last_human_ts = ts
                    st = self._sender_state(group, sid)
                    st.last_sender_ts = ts
                    return
                # 3+ Bot ring: another known peer bot speaking after our reply MUST NOT
                # clear the previous peer bot's backoff OR mask another peer bot from
                # counting its rapid response to our bot's latest reply.
                st = self._sender_state(group, sid)
                st.alternating_rounds, st.backoff_until, st.backoff_level = self._release_expired_backoff(
                    st.alternating_rounds,
                    st.backoff_until,
                    st.backoff_level,
                    st.last_sender_ts,
                    ts,
                    known=True,
                )
                bot_replied_since = (
                    group.last_bot_reply_ts > 0.0
                    and group.last_bot_reply_ts >= group.last_human_ts
                    and group.last_bot_reply_ts >= prior_sender_ts
                )
                if bot_replied_since:
                    gap = max(0.0, ts - group.last_bot_reply_ts)
                    if gap > self._pause_reset:
                        st.alternating_rounds = 0
                        st.backoff_level = 0
                        st.backoff_until = 0.0
                    elif gap <= self._rapid_gap:
                        st.alternating_rounds += 1
                        group.last_event_counted = True
                        group.last_event_known_counted = True
                        if st.alternating_rounds >= 2:
                            idx = min(st.backoff_level, len(self._backoff_schedule) - 1)
                            duration = self._backoff_schedule[idx]
                            st.backoff_until = max(st.backoff_until, ts + duration)
                            st.backoff_level = min(st.backoff_level + 1, len(self._backoff_schedule) - 1)
                group.active_sender_id = sid
                group.last_speaker_was_bot = False
                st.last_sender_ts = ts
                return

            st = self._sender_state(group, sid)
            # When a prior backoff period has expired, release the sender into a
            # single unilateral-deescalated probe round rather than trapping them
            # in an infinite self-lock between backoff expiry (30s) and pause_reset (45s).
            st.alternating_rounds, st.backoff_until, st.backoff_level = self._release_expired_backoff(
                st.alternating_rounds,
                st.backoff_until,
                st.backoff_level,
                st.last_sender_ts,
                ts,
                known=known,
            )
            if group.last_speaker_was_bot and group.active_sender_id == sid:
                gap = max(0.0, ts - group.last_bot_reply_ts)
                if gap > self._pause_reset:
                    st.alternating_rounds = 0
                    st.backoff_level = 0
                    st.backoff_until = 0.0
                elif (addressed_bot or known) and gap <= self._rapid_gap:
                    st.alternating_rounds += 1
                    group.last_event_counted = True
                    group.last_event_known_counted = bool(known)
                    if (known and st.alternating_rounds >= 2) or st.alternating_rounds >= self._backoff_round:
                        idx = min(st.backoff_level, len(self._backoff_schedule) - 1)
                        duration = self._backoff_schedule[idx]
                        st.backoff_until = max(st.backoff_until, ts + duration)
                        st.backoff_level = min(st.backoff_level + 1, len(self._backoff_schedule) - 1)
                elif not addressed_bot and not known:
                    st.alternating_rounds = 0
            elif st.last_sender_ts > 0 and (ts - st.last_sender_ts) > self._pause_reset:
                st.alternating_rounds = 0
                st.backoff_level = 0
                st.backoff_until = 0.0
            group.active_sender_id = sid
            group.last_speaker_was_bot = False
            if not known:
                group.last_human_ts = ts
                for other_sid, other_st in group.senders.items():
                    if other_sid == sid:
                        continue
                    if other_st.alternating_rounds or other_st.backoff_until > 0.0 or other_st.backoff_level:
                        group.last_event_reset_states[other_sid] = (
                            other_st.alternating_rounds,
                            other_st.backoff_until,
                            other_st.backoff_level,
                        )
                        other_st.alternating_rounds = 0
                        other_st.backoff_until = 0.0
                        other_st.backoff_level = 0
            st.last_sender_ts = ts

    def observe_bot_reply(
        self,
        group_key: str,
        target_sender_id: str = "",
        *,
        now: float | None = None,
    ) -> None:
        """Record that our bot just sent a reply in *group_key*."""
        gkey = str(group_key or "").strip()
        if not gkey:
            return
        ts = self._clock() if now is None else float(now)
        sid = str(target_sender_id or "").strip()
        with self._lock:
            group = self._group_state(gkey)
            effective_target = sid or group.active_sender_id
            if effective_target:
                group.active_sender_id = effective_target
                st = self._sender_state(group, effective_target)
                st.last_bot_reply_ts = ts
            group.last_speaker_was_bot = True
            group.last_bot_reply_ts = ts
            group.last_event_id = ""
            group.last_event_counted = False

    def evaluate(
        self,
        group_key: str,
        sender_id: str,
        *,
        now: float | None = None,
        addressed_bot: bool = False,
        is_known_peer_bot: bool = False,
        extra_peer_ids: Iterable[str] = (),
        platform_is_bot: bool = False,
    ) -> PeerEchoDecision:
        """Pure read-only evaluation for ``(group_key, sender_id)`` (zero state mutation)."""
        gkey = str(group_key or "").strip()
        sid = str(sender_id or "").strip()
        known = is_known_peer_bot or self.is_known_peer_bot(
            sid, extra_peer_ids=extra_peer_ids, platform_is_bot=platform_is_bot,
        )
        if not (gkey and sid):
            return PeerEchoDecision(
                action="allow",
                allow_bypass=True,
                suppress_quote_and_mention=known,
                backoff_seconds=0.0,
                alternating_rounds=0,
                is_known_peer_bot=known,
                reason="missing_key",
            )
        ts = self._clock() if now is None else float(now)
        with self._lock:
            group = self._groups.get(gkey)
            st = group.senders.get(sid) if group is not None else None
            if st is not None:
                rounds, eff_until, eff_level = self._release_expired_backoff(
                    st.alternating_rounds,
                    st.backoff_until,
                    st.backoff_level,
                    st.last_sender_ts,
                    ts,
                    known=known,
                )
                expired_within_pause = (
                    st.backoff_until > 0.0
                    and ts >= st.backoff_until
                    and not (st.last_sender_ts > 0.0 and (ts - st.last_sender_ts) > self._pause_reset)
                )
            else:
                rounds, eff_until, eff_level = 0, 0.0, 0
                expired_within_pause = False
            if eff_until > ts:
                remaining = round(eff_until - ts, 2)
                return PeerEchoDecision(
                    action="backoff",
                    allow_bypass=False,
                    suppress_quote_and_mention=True,
                    backoff_seconds=remaining,
                    alternating_rounds=rounds,
                    is_known_peer_bot=known,
                    reason="peer_bot_backoff" if known else "rapid_echo_loop_backoff",
                )
            if expired_within_pause:
                return PeerEchoDecision(
                    action="deescalate",
                    allow_bypass=True,
                    suppress_quote_and_mention=True,
                    backoff_seconds=0.0,
                    alternating_rounds=rounds,
                    is_known_peer_bot=known,
                    reason="backoff_expired_probe",
                )
            if known:
                if rounds >= 2:
                    idx = min(eff_level, len(self._backoff_schedule) - 1)
                    duration = self._backoff_schedule[idx]
                    return PeerEchoDecision(
                        action="backoff",
                        allow_bypass=False,
                        suppress_quote_and_mention=True,
                        backoff_seconds=duration,
                        alternating_rounds=rounds,
                        is_known_peer_bot=True,
                        reason="peer_bot_rapid_repeat",
                    )
                return PeerEchoDecision(
                    action="deescalate",
                    allow_bypass=True,
                    suppress_quote_and_mention=True,
                    backoff_seconds=0.0,
                    alternating_rounds=rounds,
                    is_known_peer_bot=True,
                    reason="known_peer_bot_strip_quote",
                )
            if rounds >= self._backoff_round and addressed_bot:
                idx = min(eff_level, len(self._backoff_schedule) - 1)
                duration = self._backoff_schedule[idx]
                return PeerEchoDecision(
                    action="backoff",
                    allow_bypass=False,
                    suppress_quote_and_mention=True,
                    backoff_seconds=duration,
                    alternating_rounds=rounds,
                    is_known_peer_bot=False,
                    reason="rapid_echo_loop_backoff",
                )
            if rounds >= self._deescalate_round:
                return PeerEchoDecision(
                    action="deescalate",
                    allow_bypass=True,
                    suppress_quote_and_mention=True,
                    backoff_seconds=0.0,
                    alternating_rounds=rounds,
                    is_known_peer_bot=False,
                    reason="rapid_echo_round3_strip_quote",
                )
            return PeerEchoDecision(
                action="allow",
                allow_bypass=True,
                suppress_quote_and_mention=False,
                backoff_seconds=0.0,
                alternating_rounds=rounds,
                is_known_peer_bot=False,
                reason="normal",
            )

    def should_suppress_quote_and_mention(
        self,
        group_key: str,
        sender_id: str,
        *,
        now: float | None = None,
        is_known_peer_bot: bool = False,
        extra_peer_ids: Iterable[str] = (),
        platform_is_bot: bool = False,
    ) -> bool:
        decision = self.evaluate(
            group_key,
            sender_id,
            now=now,
            is_known_peer_bot=is_known_peer_bot,
            extra_peer_ids=extra_peer_ids,
            platform_is_bot=platform_is_bot,
        )
        return decision.suppress_quote_and_mention

    def clear(self) -> None:
        with self._lock:
            self._groups.clear()


__all__ = [
    "DEFAULT_ALTERNATION_WINDOW_SECONDS",
    "DEFAULT_BACKOFF_ROUND",
    "DEFAULT_BACKOFF_SCHEDULE_SECONDS",
    "DEFAULT_DEESCALATE_ROUND",
    "DEFAULT_HUMAN_PAUSE_RESET_SECONDS",
    "DEFAULT_RAPID_GAP_SECONDS",
    "EchoAction",
    "PeerEchoDecision",
    "PeerEchoLoopBreaker",
]
