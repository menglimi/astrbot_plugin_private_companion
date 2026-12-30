"""Pure-domain group debounce batch state machine.

Models situational human-like group message batching without any host/SDK
dependencies:
1. **Quiet vs Active dual-mode opening**:
   - Quiet group (idle > ``quiet_idle_threshold_s`` = 30s): quick initial wait (2.0s).
   - Active group (recent traffic <= 30s): broader initial window (4.5s).
2. **Same-speaker continuation vs Speaker-switch fast-close**:
   - Same speaker continuing their thought: extends up to ``same_speaker_extend_s`` (2.0s).
   - Different speaker cutting in: tightens remaining wait to at most
     ``speaker_change_fast_close_s`` (0.8s) so the open turn settles quickly.
3. **Pure sticker follow-up**: piggybacks into the open batch without extending deadline.
4. **Bare image without text**: holds at least ``bare_image_min_wait_s`` (4.0s)
   to capture a trailing caption.
5. **Explicit @mention cap**: fast upper bound (``mention_cap_s`` = 1.8s).
6. **Expired-deadline lock (到期锁死不无限续杯)**:
   - Once ``now >= batch.deadline`` (e.g. waiting on a busy LLM lock), the batch
     locks its deadline so arriving messages piggyback with ``wait_seconds = 0.0``
     and NEVER re-extend the deadline infinitely under sustained chatter.

Zero ``astrbot`` or ``astrbot_host`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DebounceMachineConfig:
    quiet_idle_threshold_s: float = 30.0
    quiet_open_s: float = 2.0
    active_open_s: float = 4.5
    same_speaker_extend_s: float = 2.0
    speaker_change_fast_close_s: float = 0.8
    bare_image_min_wait_s: float = 4.0
    mention_cap_s: float = 1.8
    hard_total_cap_s: float = 10.0


@dataclass
class DebounceBatchState:
    opened_at: float
    deadline: float
    hard_cap_at: float
    last_sender_id: str
    last_arrival_at: float
    message_count: int = 1
    deadline_locked: bool = False
    mode: str = "quiet"


@dataclass(frozen=True)
class DebounceStepResult:
    wait_seconds: float
    deadline: float
    deadline_locked: bool
    extended: bool
    reason: str


class GroupDebounceStateMachine:
    """Pure-domain state machine for one group's open debounce batch."""

    def __init__(self, config: DebounceMachineConfig | None = None) -> None:
        self.config = config or DebounceMachineConfig()
        self._last_group_message_at: float | None = None
        self._batch: DebounceBatchState | None = None

    @property
    def active_batch(self) -> DebounceBatchState | None:
        return self._batch

    @property
    def last_group_activity_at(self) -> float | None:
        return self._last_group_message_at

    def close_batch(self) -> None:
        self._batch = None

    def reset_for_new_batch(self, prior_group_activity_at: float | None = None) -> None:
        """Close any prior batch and seed strictly prior group activity timestamp."""
        self._batch = None
        self._last_group_message_at = float(prior_group_activity_at) if prior_group_activity_at is not None else None

    def sync_active_bounds(
        self,
        *,
        deadline: float | None = None,
        hard_cap_at: float | None = None,
    ) -> None:
        """Tighten active batch bounds when an external clamp updated them."""
        if self._batch is None:
            return
        if deadline is not None:
            self._batch.deadline = min(self._batch.deadline, float(deadline))
        if hard_cap_at is not None:
            self._batch.hard_cap_at = min(self._batch.hard_cap_at, float(hard_cap_at))

    def note_group_activity(self, now: float) -> None:
        """Record observed group traffic without opening or mutating a batch."""
        ts = float(now)
        if self._last_group_message_at is None or ts > self._last_group_message_at:
            self._last_group_message_at = ts

    def is_group_active(self, now: float) -> bool:
        """Return True when group traffic arrived within ``quiet_idle_threshold_s``."""
        if self._last_group_message_at is None:
            return False
        return (float(now) - self._last_group_message_at) <= self.config.quiet_idle_threshold_s

    def on_arrival(
        self,
        *,
        sender_id: str,
        now: float,
        is_mentioned: bool = False,
        is_bare_image: bool = False,
        is_pure_sticker: bool = False,
    ) -> DebounceStepResult:
        cfg = self.config
        ts = float(now)
        sid = str(sender_id or "").strip()

        if self._batch is None:
            is_active = (
                self._last_group_message_at is not None
                and (ts - self._last_group_message_at) <= cfg.quiet_idle_threshold_s
            )
            mode = "active" if is_active else "quiet"
            if is_mentioned:
                wait = min(cfg.mention_cap_s, cfg.hard_total_cap_s)
                reason = "open_mentioned_fast"
            elif is_bare_image:
                wait = min(cfg.bare_image_min_wait_s, cfg.hard_total_cap_s)
                reason = "open_bare_image"
            else:
                wait = min(cfg.active_open_s if is_active else cfg.quiet_open_s, cfg.hard_total_cap_s)
                reason = "open_active" if is_active else "open_quiet"
            self._batch = DebounceBatchState(
                opened_at=ts,
                deadline=ts + wait,
                hard_cap_at=ts + cfg.hard_total_cap_s,
                last_sender_id=sid,
                last_arrival_at=ts,
                message_count=1,
                deadline_locked=False,
                mode=mode,
            )
            self._last_group_message_at = ts
            return DebounceStepResult(
                wait_seconds=wait,
                deadline=self._batch.deadline,
                deadline_locked=False,
                extended=True,
                reason=reason,
            )

        batch = self._batch
        batch.message_count += 1
        batch.last_arrival_at = ts
        self._last_group_message_at = ts

        # Expired-batch lock: once the deadline has passed while waiting on a busy
        # consumer, NEVER re-extend the deadline; piggyback immediately.
        if batch.deadline_locked or ts >= batch.deadline or ts >= batch.hard_cap_at:
            batch.deadline_locked = True
            batch.last_sender_id = sid
            return DebounceStepResult(
                wait_seconds=0.0,
                deadline=batch.deadline,
                deadline_locked=True,
                extended=False,
                reason="expired_deadline_locked",
            )

        remaining_cap = max(0.0, batch.hard_cap_at - ts)
        current_remaining = max(0.0, batch.deadline - ts)

        if is_pure_sticker:
            return DebounceStepResult(
                wait_seconds=current_remaining,
                deadline=batch.deadline,
                deadline_locked=False,
                extended=False,
                reason="pure_sticker_no_extend",
            )

        if is_mentioned:
            new_deadline = min(batch.deadline, ts + min(cfg.mention_cap_s, remaining_cap))
            batch.deadline = new_deadline
            batch.last_sender_id = sid
            return DebounceStepResult(
                wait_seconds=max(0.0, new_deadline - ts),
                deadline=new_deadline,
                deadline_locked=False,
                extended=False,
                reason="mentioned_cap_tighten",
            )

        same_speaker = bool(sid and batch.last_sender_id and sid == batch.last_sender_id)
        batch.last_sender_id = sid
        if is_bare_image:
            target = min(batch.hard_cap_at, ts + cfg.bare_image_min_wait_s)
            extended = target > batch.deadline
            batch.deadline = max(batch.deadline, target)
            return DebounceStepResult(
                wait_seconds=max(0.0, batch.deadline - ts),
                deadline=batch.deadline,
                deadline_locked=False,
                extended=extended,
                reason="bare_image_extend",
            )
        if same_speaker:
            target = min(batch.hard_cap_at, ts + cfg.same_speaker_extend_s)
            extended = target > batch.deadline
            batch.deadline = max(batch.deadline, target)
            return DebounceStepResult(
                wait_seconds=max(0.0, batch.deadline - ts),
                deadline=batch.deadline,
                deadline_locked=False,
                extended=extended,
                reason="same_speaker_extend",
            )

        # Speaker switch: fast-close by tightening remaining wait instead of stretching!
        tightened_deadline = min(batch.deadline, ts + cfg.speaker_change_fast_close_s)
        batch.deadline = tightened_deadline
        return DebounceStepResult(
            wait_seconds=max(0.0, tightened_deadline - ts),
            deadline=tightened_deadline,
            deadline_locked=False,
            extended=False,
            reason="speaker_change_fast_close",
        )


def plan_smart_natural_step(
    config: DebounceMachineConfig,
    *,
    total_cap_seconds: float,
    min_seconds: float = 0.0,
    is_active_group: bool = False,
    is_followup: bool = False,
    is_same_speaker_followup: bool = False,
    is_speaker_change_followup: bool = False,
    is_bare_image_without_text: bool = False,
    is_pure_sticker: bool = False,
    is_mentioned: bool = False,
    elapsed_seconds: float = 0.0,
    current_remaining_seconds: float = 0.0,
    is_deadline_expired: bool = False,
) -> tuple[float, bool, float, str]:
    """Stateless projection of ``GroupDebounceStateMachine`` rules for situational wait planning."""
    elapsed = max(0.0, float(elapsed_seconds))
    cap = min(config.hard_total_cap_s, float(total_cap_seconds))
    remaining_cap = max(0.0, cap - elapsed)
    if is_deadline_expired or (is_followup and remaining_cap <= 0.0):
        return (0.0, False, cap, "expired_deadline_locked")
    if is_mentioned:
        mention_wait = min(config.mention_cap_s, remaining_cap)
        return (mention_wait, True, config.mention_cap_s, "mentioned_fast")
    if is_pure_sticker and is_followup:
        return (
            max(0.0, min(float(current_remaining_seconds), remaining_cap)),
            False,
            cap,
            "pure_sticker_no_extend",
        )
    if is_bare_image_without_text:
        wait = min(max(config.bare_image_min_wait_s, float(min_seconds)), remaining_cap)
        return (wait, True, cap, "bare_image_wait_caption")
    if is_followup:
        if is_same_speaker_followup:
            base = config.same_speaker_extend_s
            reason = "same_speaker_extend"
        elif is_speaker_change_followup:
            base = config.speaker_change_fast_close_s
            if current_remaining_seconds > 0.0:
                base = min(base, float(current_remaining_seconds))
            reason = "speaker_change_extend"
        else:
            base = config.quiet_open_s
            reason = "followup_default"
        return (min(base, remaining_cap), True, cap, reason)
    base = config.active_open_s if is_active_group else config.quiet_open_s
    reason = "active_group_open" if is_active_group else "quiet_group_open"
    return (min(base, remaining_cap), True, cap, reason)


__all__ = [
    "DebounceBatchState",
    "DebounceMachineConfig",
    "DebounceStepResult",
    "GroupDebounceStateMachine",
    "plan_smart_natural_step",
]
