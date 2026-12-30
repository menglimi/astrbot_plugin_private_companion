"""Per-(umo, sender_id) private turn lifecycle and pre-first-token soft barge-in.

Tracks each private core reply across explicit stages:

    COLLECTING -> PREPARING -> LLM_PRE_FIRST_TOKEN -> DELIVERED -> FINISHED

If a follow-up (plain text, ``[Reply/Quote]``, or ``[Image]``) arrives during
``PREPARING`` or ``LLM_PRE_FIRST_TOKEN`` — strictly BEFORE any bubble is sent,
BEFORE the first assistant token arrives, and BEFORE any side-effect tool runs
— this coordinator performs a clean LangGraph-style rollback-merge:

1. Aborts the in-flight pre-delivery run with zero conversation history write
   and zero platform message recall.
2. Hands the prior entries, attachments, and pre-warmed read-only bundle back
   to the caller so Turn 1 + Turn 2 merge into one unified turn with a short
   ``0.8s`` settle window (capped at 2 soft rollbacks per burst).

Once ``DELIVERED`` (or once a tool starts or the rollback cap is reached), soft
barge-in is permanently disabled for that turn and normal ``session_lock`` /
``CoreReplyFollowUpGuard`` serialization takes over.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
import logging
import time
from typing import Any

from companion_v2.conversation.media.models import MAX_INPUT_IMAGES

from .core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    SOFT_BARGE_IN_EXTRA,
    abort_core_reply_runner,
    suppress_recalled_turn_history,
)
from .core_reply_followup_guard import event_sender_id, event_umo
from .private_reply_followup import _attachment_kind, _transfer_attachment_files


logger = logging.getLogger(__name__)

MAX_SOFT_ROLLBACKS_PER_BURST = 2
SOFT_ROLLBACK_SETTLE_SECONDS = 0.8
SOFT_ROLLBACK_EXIT_TIMEOUT_SECONDS = 2.5


class TurnStage(str, Enum):
    COLLECTING = "collecting"
    PREPARING = "preparing"
    LLM_PRE_FIRST_TOKEN = "llm_pre_first_token"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    FINISHED = "finished"


@dataclass
class ActivePrivateTurn:
    key: tuple[str, str]
    target_key: str
    event: Any
    event_ref: str
    owner_task: asyncio.Task[Any] | None
    stage: TurnStage = TurnStage.PREPARING
    entries: list[tuple[Any, str, Any]] = field(default_factory=list)
    attachments: list[Any] = field(default_factory=list)
    rollback_count: int = 0
    tool_started: bool = False
    first_token_seen: bool = False
    bubble_sent: bool = False
    rolled_back: bool = False
    rollback_enabled: bool = True
    prewarm_bundle: Any = None
    created: float = 0.0

    @property
    def combined_text(self) -> str:
        return "\n".join(str(item[1]).strip() for item in self.entries if len(item) >= 2 and str(item[1]).strip())


@dataclass(frozen=True)
class SoftRollbackPayload:
    entries: tuple[tuple[Any, str, Any], ...]
    attachments: tuple[Any, ...]
    rollback_count: int
    settle_seconds: float
    prewarm_bundle: Any = None
    aborted_event: Any = None
    aborted_event_ref: str = ""
    aborted_stage: TurnStage = TurnStage.LLM_PRE_FIRST_TOKEN
    aborted_owner_task: asyncio.Task[Any] | None = None


def is_soft_barge_in_aborted(event: Any) -> bool:
    """Return True when ``event`` was intentionally rolled back for a merged retry."""
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return False
    try:
        if getter(SOFT_BARGE_IN_EXTRA) is True:
            return True
        state = getter(CORE_REPLY_CONTEXT_EXTRA)
        return isinstance(state, dict) and state.get("soft_barge_in_aborted") is True
    except Exception:
        return False


def _mark_event_soft_aborted(event: Any) -> None:
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(SOFT_BARGE_IN_EXTRA, True)
        except Exception:
            pass
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            state = getter(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(state, dict):
                state["soft_barge_in_aborted"] = True
                try:
                    from .core_reply import cancel_deferred_sticker_tasks
                    cancel_deferred_sticker_tasks(state)
                except Exception:
                    pass
        except Exception:
            pass


class PrivateTurnLifecycle:
    """In-memory per-``(umo, sender_id)`` stage tracker for private core replies."""

    def __init__(
        self,
        *,
        max_rollbacks: int = MAX_SOFT_ROLLBACKS_PER_BURST,
        settle_seconds: float = SOFT_ROLLBACK_SETTLE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(max_rollbacks) is not int or max_rollbacks < 0:
            raise ValueError("max_rollbacks must be a non-negative integer")
        if type(settle_seconds) not in (int, float) or settle_seconds <= 0:
            raise ValueError("settle_seconds must be positive")
        self._max_rollbacks = max_rollbacks
        self._settle_seconds = float(settle_seconds)
        self._clock = clock
        self._active: dict[tuple[str, str], ActivePrivateTurn] = {}
        self._closed = False

    @staticmethod
    def key_for(event: Any, *, target_key: str = "") -> tuple[str, str] | None:
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        if umo and sender_id:
            return (umo, sender_id)
        if target_key:
            return (f"target:{target_key}", sender_id or target_key)
        return None

    @staticmethod
    def _current_task() -> asyncio.Task[Any] | None:
        try:
            return asyncio.current_task()
        except RuntimeError:
            return None

    def _find_by_event(self, event: Any) -> ActivePrivateTurn | None:
        if event is None:
            return None
        for record in self._active.values():
            if record.event is event:
                return record
        return None

    def _lookup(self, event: Any, *, target_key: str = "") -> ActivePrivateTurn | None:
        key = self.key_for(event, target_key=target_key)
        if key is not None and key in self._active:
            return self._active[key]
        if target_key:
            for record in self._active.values():
                if record.target_key == target_key:
                    return record
        return self._find_by_event(event)

    def begin_preparing(
        self,
        event: Any,
        *,
        target_key: str = "",
        event_ref: str = "",
        entries: tuple[tuple[Any, str, Any], ...] | list[tuple[Any, str, Any]] = (),
        attachments: tuple[Any, ...] | list[Any] = (),
        rollback_count: int = 0,
        rollback_enabled: bool = True,
        prewarm_bundle: Any = None,
    ) -> ActivePrivateTurn | None:
        """Register a private turn entering ``PREPARING`` right after debounce settles."""
        if self._closed or event is None:
            return None
        key = self.key_for(event, target_key=target_key)
        if key is None:
            return None
        existing = self._active.get(key)
        if (
            existing is not None
            and existing.event is not event
            and not existing.rolled_back
            and existing.stage is TurnStage.DELIVERED
            and (existing.owner_task is None or not existing.owner_task.done())
        ):
            return None
        normalized_entries = [
            (item[0], str(item[1]), item[2] if len(item) > 2 else None)
            for item in entries
            if isinstance(item, (tuple, list)) and len(item) >= 2
        ]
        if not normalized_entries:
            text = str(getattr(event, "message_str", "") or "")
            normalized_entries = [(event, text, getattr(event, "created_at", None))]
        record = ActivePrivateTurn(
            key=key,
            target_key=str(target_key or ""),
            event=event,
            event_ref=str(event_ref or ""),
            owner_task=self._current_task(),
            stage=TurnStage.PREPARING,
            entries=normalized_entries,
            attachments=list(attachments or ()),
            rollback_count=max(0, int(rollback_count or 0)),
            rollback_enabled=bool(rollback_enabled),
            prewarm_bundle=prewarm_bundle,
            created=self._clock(),
        )
        self._active[key] = record
        return record

    def update_entries(
        self,
        event: Any,
        *,
        entries: tuple[tuple[Any, str, Any], ...] | list[tuple[Any, str, Any]] | None = None,
        attachments: tuple[Any, ...] | list[Any] | None = None,
        prewarm_bundle: Any = None,
    ) -> bool:
        """Keep a preparing turn's merged entries/attachments synchronized after folding."""
        record = self._find_by_event(event)
        if record is None or record.rolled_back:
            return False
        if entries is not None:
            record.entries = [
                (item[0], str(item[1]), item[2] if len(item) > 2 else None)
                for item in entries
                if isinstance(item, (tuple, list)) and len(item) >= 2
            ]
        if attachments is not None:
            record.attachments = list(attachments)
        if prewarm_bundle is not None:
            record.prewarm_bundle = prewarm_bundle
        return True

    def mark_llm_pre_first_token(self, event: Any) -> bool:
        """Advance a ``PREPARING`` turn into ``LLM_PRE_FIRST_TOKEN``."""
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                state = getter(CORE_REPLY_CONTEXT_EXTRA)
                if isinstance(state, dict):
                    state["_core_agent_began"] = True
            except Exception:
                pass
        record = self._find_by_event(event)
        if record is None or record.rolled_back:
            return False
        if record.owner_task is None or record.owner_task.done():
            current = self._current_task()
            if current is not None and not current.done():
                record.owner_task = current
        if record.stage is TurnStage.PREPARING:
            record.stage = TurnStage.LLM_PRE_FIRST_TOKEN
            return True
        return False

    def mark_tool_started(self, event: Any) -> bool:
        """Permanently lock out soft rollback once any tool starts executing."""
        record = self._find_by_event(event)
        if record is None:
            return False
        record.tool_started = True
        return True

    def mark_first_token_or_delivered(self, event: Any) -> bool:
        """Transition to ``DELIVERED`` as soon as the first assistant token/response arrives."""
        record = self._find_by_event(event)
        if record is None or record.rolled_back:
            return False
        record.first_token_seen = True
        if record.stage in (TurnStage.COLLECTING, TurnStage.PREPARING, TurnStage.LLM_PRE_FIRST_TOKEN):
            record.stage = TurnStage.DELIVERED
        return True

    def mark_delivered(self, event: Any) -> bool:
        """Transition to ``DELIVERED`` strictly before the first outbound bubble sends."""
        record = self._find_by_event(event)
        if record is None or record.rolled_back:
            return False
        record.bubble_sent = True
        record.first_token_seen = True
        if record.stage not in (TurnStage.CANCELLED, TurnStage.FINISHED):
            record.stage = TurnStage.DELIVERED
        return True

    def active_for(self, event: Any, *, target_key: str = "") -> ActivePrivateTurn | None:
        if self._closed:
            return None
        record = self._lookup(event, target_key=target_key)
        if record is None:
            return None
        if record.owner_task is not None and record.owner_task.done() and record.stage in (
            TurnStage.PREPARING,
            TurnStage.LLM_PRE_FIRST_TOKEN,
        ):
            self._active.pop(record.key, None)
            return None
        return record

    def stage_for(self, event: Any, *, target_key: str = "") -> TurnStage | None:
        record = self.active_for(event, target_key=target_key)
        return record.stage if record is not None else None

    def can_soft_rollback(
        self,
        incoming_event: Any,
        *,
        target_key: str = "",
        incoming_attachments: tuple[Any, ...] | list[Any] = (),
    ) -> bool:
        """Whether an active pre-delivery turn can be rolled back and merged with ``incoming_event``."""
        if self._closed or incoming_event is None:
            return False
        record = self.active_for(incoming_event, target_key=target_key)
        if record is None or record.event is incoming_event:
            return False
        if not record.rollback_enabled:
            return False
        if record.rolled_back or record.bubble_sent or record.first_token_seen or record.tool_started:
            return False
        if record.stage not in (TurnStage.PREPARING, TurnStage.LLM_PRE_FIRST_TOKEN):
            return False
        if record.rollback_count >= self._max_rollbacks:
            return False
        if incoming_attachments or record.attachments:
            kinds = [_attachment_kind(part) for part in (*record.attachments, *incoming_attachments)]
            if kinds.count("Image") > MAX_INPUT_IMAGES or kinds.count("Reply") > 1:
                return False
        return True

    def try_soft_rollback(
        self,
        incoming_event: Any,
        *,
        target_key: str = "",
        incoming_attachments: tuple[Any, ...] | list[Any] = (),
        cancel_turn_fn: Callable[[Any], Any] | None = None,
    ) -> SoftRollbackPayload | None:
        """Atomically abort an eligible pre-first-token turn and return merge payload."""
        if not self.can_soft_rollback(
            incoming_event,
            target_key=target_key,
            incoming_attachments=incoming_attachments,
        ):
            return None
        record = self._lookup(incoming_event, target_key=target_key)
        if record is None:
            return None
        aborted_stage = record.stage
        record.rolled_back = True
        record.stage = TurnStage.CANCELLED
        self._active.pop(record.key, None)

        _mark_event_soft_aborted(record.event)
        suppress_recalled_turn_history(record.event)
        abort_core_reply_runner(record.event)

        owner_task = record.owner_task
        current_task = self._current_task()
        if owner_task is not None and owner_task is not current_task and not owner_task.done():
            try:
                owner_task.cancel()
            except Exception:
                logger.debug("[CompanionV2] 软打断取消旧回合任务失败", exc_info=True)

        if callable(cancel_turn_fn):
            try:
                cancel_turn_fn(record.event)
            except Exception:
                logger.debug("[CompanionV2] 软打断清理回调异常", exc_info=True)

        if record.attachments:
            _transfer_attachment_files(record.attachments, record.event, incoming_event)

        logger.info(
            "[CompanionV2] 触发首字前软打断回滚合并 target=%s aborted_event_ref=%s "
            "stage=%s rollback_count=%d/%d carried_entries=%d carried_attachments=%d settle_ms=%d",
            record.target_key or record.key[0],
            record.event_ref or "unknown",
            aborted_stage.value,
            record.rollback_count + 1,
            self._max_rollbacks,
            len(record.entries),
            len(record.attachments),
            round(self._settle_seconds * 1000),
        )
        return SoftRollbackPayload(
            entries=tuple(record.entries),
            attachments=tuple(record.attachments),
            rollback_count=record.rollback_count + 1,
            settle_seconds=self._settle_seconds,
            prewarm_bundle=record.prewarm_bundle,
            aborted_event=record.event,
            aborted_event_ref=record.event_ref,
            aborted_stage=aborted_stage,
            aborted_owner_task=(owner_task if owner_task is not current_task else None),
        )

    async def wait_soft_rollback_exit(
        self,
        payload: SoftRollbackPayload | None,
        *,
        timeout_seconds: float = SOFT_ROLLBACK_EXIT_TIMEOUT_SECONDS,
        host_context: Any = None,
    ) -> bool:
        """Await cancelled pre-first-token ``owner_task`` exit with bounded grace.

        Prevents silently abandoning a cancelled turn that still holds AstrBot's
        per-UMO session/execution lock (including AstrBot 4.30+ turns shielded
        behind ``AgentTurn.result()``).
        """
        if payload is None:
            return True
        from .astrbot_compat import (
            is_host_session_lock_held,
            resolve_active_host_turn,
            stop_active_host_turn,
        )

        budget = max(0.0, float(timeout_seconds))
        started = self._clock()
        owner_task = payload.aborted_owner_task
        current_task = self._current_task()
        waited_task = False
        if owner_task is not None and owner_task is not current_task and not owner_task.done():
            waited_task = True
            await asyncio.wait({owner_task}, timeout=budget)

        umo = event_umo(payload.aborted_event)
        host_turn, host_runner = (
            resolve_active_host_turn(umo, context=host_context, match_event=payload.aborted_event)
            if umo and payload.aborted_event is not None
            else (None, None)
        )
        task_still_alive = owner_task is not None and owner_task is not current_task and not owner_task.done()
        host_still_alive = host_turn is not None or host_runner is not None

        if host_still_alive:
            # Escalate to force-cancelling the host turn/runner if graceful stop
            # or owner_task cancellation did not detach it yet (e.g. shielded AgentTurn).
            cancel_tasks: set[asyncio.Task[Any]] = set()
            action = stop_active_host_turn(
                host_turn, host_runner, force_cancel=True, pending_tasks=cancel_tasks
            )
            if action is None:
                stop_active_host_turn(
                    host_turn, host_runner, force_cancel=False, pending_tasks=cancel_tasks
                )
            remaining = max(0.0, budget - (self._clock() - started))
            settle_grace = min(0.5, remaining) if remaining > 0 else 0.05
            wait_targets: set[asyncio.Task[Any]] = set(cancel_tasks)
            if task_still_alive and owner_task is not None:
                wait_targets.add(owner_task)
            if wait_targets:
                await asyncio.wait(wait_targets, timeout=settle_grace)
            else:
                await asyncio.sleep(0)
            host_turn, host_runner = (
                resolve_active_host_turn(umo, context=host_context, match_event=payload.aborted_event)
                if umo and payload.aborted_event is not None
                else (None, None)
            )
            task_still_alive = owner_task is not None and owner_task is not current_task and not owner_task.done()
            host_still_alive = host_turn is not None or host_runner is not None

        if task_still_alive or host_still_alive:
            lock_held = is_host_session_lock_held(umo) if umo else None
            task_label = (
                owner_task.get_name()
                if owner_task is not None and callable(getattr(owner_task, "get_name", None))
                else repr(owner_task)
            )
            logger.warning(
                "[CompanionV2] 软打断旧回合任务未在超时内退出，会话锁可能仍被占用 "
                "aborted_event_ref=%s stage=%s owner_task=%s timeout_s=%.2f "
                "task_done=%s host_turn_alive=%s session_lock_held=%s",
                payload.aborted_event_ref or "unknown",
                payload.aborted_stage.value,
                task_label,
                budget,
                not task_still_alive,
                host_still_alive,
                "unknown" if lock_held is None else str(bool(lock_held)).lower(),
            )
            return False

        if waited_task:
            elapsed_ms = max(0, round((self._clock() - started) * 1000))
            logger.debug(
                "[CompanionV2] 软打断旧回合任务已确认退出 aborted_event_ref=%s stage=%s elapsed_ms=%d",
                payload.aborted_event_ref or "unknown",
                payload.aborted_stage.value,
                elapsed_ms,
            )
        return True

    def finish(self, event: Any) -> bool:
        """Release the turn record owned by ``event`` without disturbing a newer turn."""
        if event is None:
            return False
        removed = False
        for key, record in tuple(self._active.items()):
            if record.event is event:
                record.stage = TurnStage.FINISHED
                self._active.pop(key, None)
                removed = True
        return removed

    def close(self) -> None:
        self._closed = True
        for record in self._active.values():
            record.stage = TurnStage.FINISHED
        self._active.clear()


__all__ = [
    "ActivePrivateTurn",
    "MAX_SOFT_ROLLBACKS_PER_BURST",
    "PrivateTurnLifecycle",
    "SOFT_BARGE_IN_EXTRA",
    "SOFT_ROLLBACK_EXIT_TIMEOUT_SECONDS",
    "SOFT_ROLLBACK_SETTLE_SECONDS",
    "SoftRollbackPayload",
    "TurnStage",
    "is_soft_barge_in_aborted",
]
