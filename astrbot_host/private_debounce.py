"""Per-target private-text debounce with latest-event ownership.

Each eligible event is registered synchronously at intake. The latest event
owns the eventual core reply, so its native event ID and authorization remain
aligned with AstrBot's current event sequence. This module has no SDK calls or
storage writes; the caller decides whether a message is eligible.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from companion_v2.conversation import debounce_log
from companion_v2.conversation.media.models import MAX_INPUT_IMAGES
from companion_v2.conversation.private_debounce import (
    Policy,
    has_deferral_or_media_cue,
    merge_texts,
    quiet_seconds,
)


logger = logging.getLogger(__name__)

DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS = 2.5
DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS = 1.2


def _attachment_kind(part: Any) -> str:
    raw = getattr(part, "type", None)
    kind = getattr(raw, "value", getattr(raw, "name", raw))
    if isinstance(kind, str) and kind:
        return kind
    return type(part).__name__


@dataclass
class Pending:
    key: str
    owner: Any
    entries: list[tuple[Any, str, Any]]
    tickets: list[int]
    owner_ticket: int
    created: float
    latest_received: float
    policy: Policy | None = None
    state: str = "collecting"
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    version: int = 0
    wake_logged: bool = False
    followups_logged: int = 0
    force_ready: bool = False
    attachments: list[Any] = field(default_factory=list)
    context: Any = None
    event_ref: str | None = None
    last_judged_text: str | None = None
    semantic_calls: int = 0
    waiting_for_reply_input: bool = False
    semantic_launches: int = 0
    deferral_cue_active: bool = False
    deferral_satisfied: bool = False
    recent_dialogue: tuple[dict[str, str], ...] = ()
    settle_override_seconds: float | None = None
    rollback_count: int = 0
    prewarm_task: asyncio.Task[Any] | None = None
    prewarm_bundle: Any = None
    parallel_semantic_task: asyncio.Task[Any] | None = None
    parallel_semantic_text: str | None = None
    parallel_semantic_classifier: Any = None
    parallel_semantic_refund: Any = None

    @property
    def latest_text(self):
        return self.entries[-1][1] if self.entries else ""

    @property
    def latest_ticket(self):
        return max(self.tickets, default=-1)


@dataclass(frozen=True)
class Reservation:
    pending: Pending
    ticket: int

    @property
    def key(self):
        return self.pending.key


DEFAULT_RESOLUTION_TIMEOUT_SECONDS = 30.0
MAX_SEMANTIC_JUDGMENTS_PER_TURN = 3
MAX_SEMANTIC_LAUNCHES_PER_TURN = 6


class PrivateDebounce:
    """Shared per-target debounce state for one running plugin instance."""

    def __init__(self, policy=None, *, clock=time.monotonic, log_enabled=True,
                 resolution_timeout=DEFAULT_RESOLUTION_TIMEOUT_SECONDS,
                 semantic=None, laya_semantic=None):
        self.semantic = semantic
        self.laya_semantic = laya_semantic
        self.policy = policy
        self._clock = clock
        self._log_enabled = log_enabled
        self._resolution_timeout = (float(resolution_timeout)
                                    if resolution_timeout is not None and resolution_timeout > 0 else None)
        self._pending: dict[str, Pending] = {}
        self._active_prewarm_tasks: set[asyncio.Task[Any]] = set()
        self._active_semantic_tasks: set[asyncio.Task[Any]] = set()
        self._lock = asyncio.Lock()
        self._sequence = 0
        self._closed = False

    def _is_live(self, pending):
        return self._pending.get(pending.key) is pending

    def has_active(self, key: str) -> bool:
        """Whether ``key`` currently has a collecting or active debounce burst."""
        pending = self._pending.get(key)
        return pending is not None and pending.state in {"collecting", "active"}

    def _detach(self, pending):
        if self._pending.get(pending.key) is pending:
            self._pending.pop(pending.key, None)

    @property
    def closed(self):
        return self._closed

    def _quiet_for(self, pending: Pending) -> float:
        policy = pending.policy
        if policy is None:
            return 0.0
        return quiet_seconds(
            pending.latest_text,
            policy,
            input_count=len(pending.entries),
            has_attachment=bool(pending.attachments),
            deferral_satisfied=pending.deferral_satisfied,
            settle_override_seconds=pending.settle_override_seconds,
        )

    def _timing(self, pending):
        policy = pending.policy
        if policy is None:
            return ""
        quiet = self._quiet_for(pending) * 1000
        return debounce_log.timing(
            quiet_ms=quiet,
            min_ms=policy.min_seconds * 1000,
            max_ms=policy.max_seconds * 1000,
            total_ms=policy.total_seconds * 1000,
        )

    def _ensure_wake_logged(self, pending):
        if not self._log_enabled or pending.wake_logged or not pending.entries:
            return
        first_text = pending.entries[0][1]
        pending.wake_logged = True
        debounce_log.wake(
            "private", "private_message", first_text,
            target=pending.key, timing_text=self._timing(pending))
        self._log_followups(pending)

    def _log_followups(self, pending):
        if not self._log_enabled or not pending.wake_logged:
            return
        while pending.followups_logged < len(pending.entries) - 1:
            index = pending.followups_logged + 1
            text = pending.entries[index][1]
            pending.followups_logged = index
            debounce_log.followup(
                "private", text, target=pending.key, count=index + 1,
                elapsed_ms=max(0.0, (self._clock() - pending.created) * 1000),
                timing_text=self._timing(pending),
            )

    @staticmethod
    def _cancel_parallel_semantic(pending: Pending) -> None:
        sem_task = pending.parallel_semantic_task
        refund = pending.parallel_semantic_refund
        pending.parallel_semantic_task = None
        pending.parallel_semantic_text = None
        pending.parallel_semantic_classifier = None
        pending.parallel_semantic_refund = None
        if sem_task is not None and not sem_task.done():
            sem_task.cancel()
            if callable(refund):
                refund(refund_launch=False)

    @classmethod
    def _cancel_prewarm(cls, pending: Pending) -> None:
        task = pending.prewarm_task
        pending.prewarm_task = None
        if task is not None and not task.done():
            task.cancel()
        cls._cancel_parallel_semantic(pending)

    def reserve(
        self,
        key,
        event,
        text,
        *,
        received_at=None,
        policy_override: Policy | None = None,
        attachments=(),
        settle_override_seconds: float | None = None,
        rollback_count: int = 0,
        initial_entries: tuple[tuple[Any, str, Any], ...] | list[tuple[Any, str, Any]] = (),
        initial_attachments: tuple[Any, ...] | list[Any] = (),
        prewarm_bundle: Any = None,
    ):
        """Register an event before the handler's first await.

        AstrBot's event loop runs this synchronous method atomically, preserving
        intake order even if later context capture has different latency.
        Supports plain text, ``[Reply/Quote]``, ``[Image]``, and mixed inputs
        both as burst starters and as follow-ups.
        """
        if self._closed or not isinstance(key, str) or not key:
            return None
        policy = self.policy if policy_override is None else policy_override
        if policy is not None and not policy.enabled:
            return None
        received = self._clock() if received_at is None else received_at
        pending = self._pending.get(key)
        created_at = getattr(event, "created_at", None)
        stale_collecting = (
            pending is not None
            and pending.state == "collecting"
            and self._resolution_timeout is not None
            and (received - pending.latest_received) >= self._resolution_timeout
        )
        if stale_collecting:
            self._cancel_prewarm(pending)
            pending.state = "aborted"
            pending.wake.set()
            self._pending.pop(key, None)
            pending = None

        incoming_attachments = tuple(attachments or ())
        incoming_has_image = any(_attachment_kind(part) == "Image" for part in incoming_attachments)
        incoming_has_cue = has_deferral_or_media_cue(text)

        if pending is None or pending.state in {"finished", "aborted", "closed", "bypass"}:
            seeded_attachments = [*initial_attachments, *incoming_attachments]
            if seeded_attachments:
                kinds = [_attachment_kind(part) for part in seeded_attachments]
                if kinds.count("Image") > MAX_INPUT_IMAGES or kinds.count("Reply") > 1:
                    return None
            entries = [*initial_entries, (event, text, created_at)]
            tickets: list[int] = []
            # Assign strictly increasing global sequence tickets for any replayed
            # entries first, then for the new owning event (never reusing prior tickets).
            for _ in initial_entries:
                self._sequence += 1
                tickets.append(self._sequence)
            self._sequence += 1
            ticket = self._sequence
            tickets.append(ticket)
            any_prior_cue = any(has_deferral_or_media_cue(item[1]) for item in initial_entries)
            deferral_active = (incoming_has_cue and not incoming_has_image) or (
                any_prior_cue and not incoming_has_image and not any(
                    _attachment_kind(part) == "Image" for part in initial_attachments
                )
            )
            deferral_satisfied = bool(any_prior_cue and incoming_has_image and not incoming_has_cue)
            pending = Pending(
                key=key,
                owner=event,
                entries=entries,
                tickets=tickets,
                owner_ticket=ticket,
                created=received,
                latest_received=received,
                policy=policy,
                state="active" if policy is not None else "collecting",
                attachments=seeded_attachments,
                deferral_cue_active=deferral_active,
                deferral_satisfied=deferral_satisfied,
                settle_override_seconds=settle_override_seconds,
                rollback_count=max(0, int(rollback_count or 0)),
                prewarm_bundle=prewarm_bundle,
            )
            self._pending[key] = pending
            return Reservation(pending, ticket)

        if pending.force_ready:
            return None

        combined_attachments = (*pending.attachments, *initial_attachments, *incoming_attachments)
        if initial_attachments or incoming_attachments:
            combined_types = [_attachment_kind(part) for part in combined_attachments]
            if combined_types.count("Image") > MAX_INPUT_IMAGES or combined_types.count("Reply") > 1:
                self.flush(key)
                return None
        if pending.attachments and pending.state == "active" and pending.owner is not event:
            self._transfer_attachment_files(pending.attachments, pending.owner, event)
        if initial_attachments:
            pending.attachments.extend(initial_attachments)
        pending.attachments.extend(incoming_attachments)
        for item in initial_entries:
            self._sequence += 1
            pending.entries.append(item)
            pending.tickets.append(self._sequence)
        self._sequence += 1
        ticket = self._sequence
        pending.entries.append((event, text, created_at))
        pending.tickets.append(ticket)
        pending.created = min(pending.created, received)
        if incoming_has_cue:
            pending.deferral_cue_active = not incoming_has_image
            pending.deferral_satisfied = False
        elif pending.deferral_cue_active and incoming_has_image:
            pending.deferral_cue_active = False
            pending.deferral_satisfied = True
        elif pending.deferral_satisfied and str(text or "").strip():
            pending.deferral_satisfied = False
        if settle_override_seconds is not None:
            pending.settle_override_seconds = settle_override_seconds
        if rollback_count > pending.rollback_count:
            pending.rollback_count = int(rollback_count)
        if prewarm_bundle is not None and pending.prewarm_bundle is None:
            pending.prewarm_bundle = prewarm_bundle
        pending.version += 1
        pending.owner = event
        pending.owner_ticket = ticket
        pending.latest_received = received
        pending.wake.set()
        if pending.state == "active":
            self._log_followups(pending)
        return Reservation(pending, ticket)

    @staticmethod
    def _private_text_parts(event):
        message_obj = getattr(event, "message_obj", None)
        kind = getattr(getattr(message_obj, "type", None), "value",
                       getattr(message_obj, "type", None))
        if kind != "FriendMessage":
            return None
        try:
            parts = tuple(message_obj.message)
        except (AttributeError, TypeError):
            return None
        if not parts:
            return None
        getter = getattr(event, "get_platform_name", None)
        official = callable(getter) and getter() in {"qq_official", "qq_official_webhook"}
        bodies = []
        for part in parts:
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            text = getattr(part, "text", None)
            if kind == "Plain" and isinstance(text, str):
                bodies.append(part)
            elif not (official and kind == "At" and getattr(part, "qq", None) == "qq_official"):
                return None
        return (parts, bodies) if bodies else None

    @staticmethod
    def private_plain_text(event):
        """Read plain private text, including QQ Official's synthetic bot mention."""
        parsed = PrivateDebounce._private_text_parts(event)
        if parsed is None:
            return None
        text = "".join(part.text for part in parsed[1])
        return text if text.strip() else None

    @staticmethod
    def private_trailing_media(event):
        """Read the caption and native image or quote components of a trailing message."""
        message_obj = getattr(event, "message_obj", None)
        kind = getattr(getattr(message_obj, "type", None), "value",
                       getattr(message_obj, "type", None))
        if kind != "FriendMessage":
            return None
        try:
            parts = tuple(message_obj.message)
        except (AttributeError, TypeError):
            return None
        if not parts:
            return None
        getter = getattr(event, "get_platform_name", None)
        official = callable(getter) and getter() in {"qq_official", "qq_official_webhook"}
        texts = []
        attachments = []
        for part in parts:
            part_kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            if part_kind in ("Image", "Reply"):
                attachments.append(part)
            elif part_kind == "Plain" and isinstance(getattr(part, "text", None), str):
                texts.append(part.text)
            elif official and part_kind == "At" and getattr(part, "qq", None) == "qq_official":
                continue
            else:
                return None
        return ("".join(texts), attachments) if attachments else None

    @staticmethod
    def _transfer_attachment_files(attachments, source, destination):
        """Move cleanup responsibility for paths AstrBot tracked on the prior event."""
        owned = getattr(source, "_temporary_local_files", ())
        untrack = getattr(source, "untrack_temporary_local_file", None)
        track = getattr(destination, "track_temporary_local_file", None)
        if not owned or not callable(untrack) or not callable(track):
            return
        for attachment in attachments:
            for part in (attachment, *(getattr(attachment, "chain", None) or ())):
                for attr in ("file", "path", "url"):
                    path = getattr(part, attr, None)
                    if isinstance(path, str) and path in owned:
                        track(path)
                        untrack(path)

    @staticmethod
    def replace_private_plain_text(event, text):
        """Replace only the body while retaining the latest native event identity."""
        message_obj = getattr(event, "message_obj", None)
        parsed = PrivateDebounce._private_text_parts(event)
        if parsed is None:
            return False
        parts, bodies = parsed
        try:
            bodies[0].text = text
            output = []
            body_added = False
            for part in parts:
                kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
                if kind == "Plain":
                    if not body_added:
                        output.append(part)
                        body_added = True
                else:
                    output.append(part)
            message_obj.message = output
            message_obj.message_str = text
            event.message_str = text
        except (AttributeError, TypeError):
            return False
        return True

    async def join(self, key, event, text, policy=None, *, received_at=None):
        """Compatibility wrapper for direct users of the state machine."""
        if policy is not None and self.policy is None:
            self.policy = policy
        return self.reserve(key, event, text, received_at=received_at)

    async def configure(
        self,
        reservation,
        event,
        policy,
        *,
        context=None,
        event_ref=None,
        recent_dialogue=None,
        prewarm_starter=None,
    ):
        """Install the first available policy, or bypass an unconfigured turn."""
        pending = reservation.pending
        async with self._lock:
            if self._closed or pending.state == "closed":
                return "closed"
            if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                return "configuring" if pending.state == "collecting" else "superseded"
            if context is not None:
                pending.context = context
            if event_ref is not None:
                pending.event_ref = event_ref
            if recent_dialogue is not None:
                bounded = []
                for item in list(recent_dialogue)[-2:]:
                    if not isinstance(item, dict):
                        continue
                    speaker = item.get("speaker") or item.get("role")
                    body = str(item.get("text") or "").strip()[:150]
                    if speaker in {"user", "assistant"} and body:
                        bounded.append({"speaker": speaker, "text": body})
                if bounded:
                    pending.recent_dialogue = tuple(bounded)
            if pending.state == "aborted":
                return "aborted"
            if pending.state == "bypass":
                return "bypass"
            if pending.state == "finished" or not self._is_live(pending):
                return "finished"
            if policy is None or not policy.enabled:
                # Once one message has entered an active burst, retain its
                # window policy so already-suppressed inputs still get a reply.
                if pending.state == "active":
                    return "active"
                self._cancel_prewarm(pending)
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"
            if pending.state == "active":
                if pending.policy != policy:
                    pending.policy = policy
                    pending.version += 1
                    pending.wake.set()
                self._maybe_start_prewarm(pending, prewarm_starter)
                self._ensure_wake_logged(pending)
                return "active"
            pending.policy = policy
            pending.state = "active"
            if pending.attachments:
                for prior, _, _ in pending.entries:
                    if prior is not event:
                        self._transfer_attachment_files(pending.attachments, prior, event)
            self._maybe_start_prewarm(pending, prewarm_starter)
            pending.version += 1
            pending.wake.set()
            self._ensure_wake_logged(pending)
            return "active"

    def _maybe_start_prewarm(self, pending: Pending, prewarm_starter) -> None:
        if (
            self._closed
            or not callable(prewarm_starter)
            or pending.prewarm_task is not None
            or pending.prewarm_bundle is not None
        ):
            return
        try:
            coro = prewarm_starter()
            if coro is None:
                return
            task = asyncio.create_task(coro, name=f"companion:debounce-prewarm:{pending.key}")
            self._active_prewarm_tasks.add(task)

            def _capture(done_task: asyncio.Task[Any]) -> None:
                self._active_prewarm_tasks.discard(done_task)
                if done_task.cancelled():
                    return
                try:
                    exc = done_task.exception()
                except Exception:
                    return
                if exc is not None:
                    logger.debug(
                        "[CompanionV2] 防抖期预热任务降级 key=%s error_type=%s",
                        pending.key, type(exc).__name__,
                    )
                    return
                try:
                    pending.prewarm_bundle = done_task.result()
                except Exception:
                    pass

            task.add_done_callback(_capture)
            pending.prewarm_task = task
        except Exception as error:
            logger.debug("[CompanionV2] 防抖期预热启动跳过 error_type=%s", type(error).__name__)

    @staticmethod
    async def harvest_prewarm(reservation, *, timeout: float = 0.05):
        """Return the burst's pre-warmed bundle without blocking past ``timeout``.

        Never swallows an outer caller cancellation (``asyncio.CancelledError``);
        only treats cancellation of the prewarm task itself as a soft miss.
        """
        pending = reservation.pending
        if pending.prewarm_bundle is not None:
            return pending.prewarm_bundle
        task = pending.prewarm_task
        if task is None:
            return None
        if task.done():
            if not task.cancelled():
                try:
                    if task.exception() is None:
                        pending.prewarm_bundle = task.result()
                except Exception:
                    return None
            return pending.prewarm_bundle
        if timeout <= 0:
            return None
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            pending.prewarm_bundle = result
            return result
        except asyncio.TimeoutError:
            return pending.prewarm_bundle
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if (current is not None and callable(getattr(current, "cancelling", None))
                    and current.cancelling() > 0) or not task.cancelled():
                raise
            return pending.prewarm_bundle
        except Exception:
            return pending.prewarm_bundle

    async def wait_for_resolution(self, reservation, event, *, timeout=None):
        """Wait until the latest event installs a policy or releases the burst."""
        pending = reservation.pending
        limit = self._resolution_timeout if timeout is None else timeout
        deadline = (self._clock() + float(limit)) if (limit is not None and limit > 0) else None
        while True:
            remaining = None
            async with self._lock:
                if self._closed or pending.state == "closed":
                    return "closed"
                if pending.state == "collecting":
                    version = pending.version
                    pending.wake.clear()
                    if pending.version != version:
                        continue
                    if deadline is not None:
                        remaining = deadline - self._clock()
                        if remaining <= 0:
                            if self._pending.get(pending.key) is pending:
                                self._pending.pop(pending.key, None)
                            pending.state = "aborted"
                            pending.wake.set()
                            return "aborted"
                elif pending.state == "active":
                    return "active" if (pending.owner_ticket == reservation.ticket
                                         and pending.owner is event) else "superseded"
                else:
                    return pending.state
            try:
                if remaining is None:
                    await pending.wake.wait()
                else:
                    await asyncio.wait_for(pending.wake.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                async with self._lock:
                    if self._closed or pending.state == "closed":
                        return "closed"
                    if pending.state == "collecting":
                        if self._pending.get(pending.key) is pending:
                            self._pending.pop(pending.key, None)
                        pending.state = "aborted"
                        pending.wake.set()
                        return "aborted"
                    if pending.state == "active":
                        return "active" if (pending.owner_ticket == reservation.ticket
                                             and pending.owner is event) else "superseded"
                    return pending.state
            except asyncio.CancelledError:
                raise

    def _semantic_backend(self, policy):
        mode = getattr(policy, "semantic_mode", None)
        if mode is None:
            mode = "onnx" if getattr(policy, "semantic_enabled", False) else "off"
        if mode == "laya":
            return mode, self.laya_semantic
        if mode == "onnx":
            return mode, self.semantic
        return "off", None

    @staticmethod
    async def _run_laya_classifier(
        classifier,
        text: str,
        remaining: float,
        *,
        context,
        input_parts: tuple[str, ...],
        event_ref: str | None,
        recent_dialogue: tuple[dict[str, str], ...],
        elapsed_ms: int,
        input_count: int,
        attachment_kinds: tuple[str, ...],
    ) -> tuple[str | None, bool]:
        """Run Laya classifier and return ``(turn_state | None, fast_path)``."""
        if hasattr(classifier, "classify_turn_state"):
            outcome = await classifier.classify_turn_state(
                text,
                remaining,
                context=context,
                input_parts=input_parts,
                event_ref=event_ref,
                recent_dialogue=recent_dialogue,
                elapsed_ms=elapsed_ms,
                input_count=input_count,
                attachment_kinds=attachment_kinds,
            )
            if not isinstance(outcome, dict):
                return None, False
            return outcome.get("turn_state"), bool(outcome.get("fast_path"))
        decision = await classifier.check_incomplete(
            text,
            remaining,
            context=context,
            input_parts=input_parts,
            event_ref=event_ref,
        )
        if decision is True:
            return "unfinished", False
        if decision is False:
            return "complete", False
        return None, False

    async def wait_for_quiet(self, reservation, event):
        """Wait until this event is still latest after its quiet window.

        When ``semantic_mode == "laya"`` on an ambiguous burst, launches the
        single-head turn completeness check at ``t=0ms`` concurrently with the
        base quiet timer so network latency is completely hidden behind the
        timer (0ms extra critical-path overhead).
        """
        pending = reservation.pending
        judged_version, extended_until = None, 0.0
        parallel_base_deadline = 0.0
        try:
            while True:
                run_onnx = False
                onnx_classifier = None
                onnx_text = ""
                onnx_remaining = 0.0
                collect_parallel = False
                task_to_collect: asyncio.Task[Any] | None = None
                collect_text = ""
                collect_classifier: Any = None
                async with self._lock:
                    if self._closed or pending.state == "closed":
                        return "closed"
                    if pending.state != "active":
                        return pending.state
                    if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                        return "superseded"
                    if not self._is_live(pending):
                        return pending.state
                    if pending.force_ready:
                        return "ready"
                    version = pending.version
                    policy = pending.policy
                    if policy is None:
                        return "bypass"
                    base_quiet = self._quiet_for(pending)
                    base_quiet_deadline = pending.latest_received + base_quiet
                    quiet_deadline = base_quiet_deadline
                    total_deadline = pending.created + policy.total_seconds
                    if judged_version == version:
                        quiet_deadline = max(quiet_deadline, extended_until)
                    now = self._clock()
                    timeout = min(quiet_deadline, total_deadline) - now
                    semantic_mode, classifier = self._semantic_backend(policy)

                    # Layer 1: Fire Laya concurrently at t=0ms alongside the base quiet timer.
                    # Reuse an in-flight/completed task on Pending if combined text is unchanged
                    # (e.g., whitespace-only follow-up) so we never make redundant HTTP calls.
                    # Reserve a semantic slot at launch; refund if local fast-path hits or if a
                    # newer bubble cancels this in-flight task, while bounding total launches
                    # with MAX_SEMANTIC_LAUNCHES_PER_TURN to guard against burst storms.
                    combined_text = self.combined(reservation) if semantic_mode == "laya" else ""
                    if (
                        pending.parallel_semantic_task is not None
                        and (semantic_mode != "laya" or pending.parallel_semantic_text != combined_text)
                    ):
                        self._cancel_parallel_semantic(pending)

                    can_launch_laya = (
                        semantic_mode == "laya"
                        and classifier is not None
                        and judged_version != version
                        and now < total_deadline
                        and not pending.deferral_satisfied
                        and pending.semantic_calls < MAX_SEMANTIC_JUDGMENTS_PER_TURN
                        and pending.semantic_launches < MAX_SEMANTIC_LAUNCHES_PER_TURN
                    )
                    if can_launch_laya:
                        if combined_text == pending.last_judged_text:
                            judged_version = version
                        elif pending.parallel_semantic_task is None:
                            input_parts = tuple(item[1] for item in pending.entries)
                            attachment_kinds = tuple(_attachment_kind(p) for p in pending.attachments)
                            elapsed_ms = round(max(0.0, (now - pending.created) * 1000))
                            parallel_base_deadline = base_quiet_deadline
                            pending.parallel_semantic_text = combined_text
                            pending.parallel_semantic_classifier = classifier
                            pending.semantic_calls += 1
                            pending.semantic_launches += 1
                            slot_state = {"refunded": False}

                            def _refund_slot(
                                *,
                                refund_launch: bool = False,
                                _pending: Pending = pending,
                                _slot: dict[str, bool] = slot_state,
                            ) -> None:
                                if _slot["refunded"]:
                                    return
                                _slot["refunded"] = True
                                _pending.semantic_calls = max(0, _pending.semantic_calls - 1)
                                if refund_launch:
                                    _pending.semantic_launches = max(0, _pending.semantic_launches - 1)

                            task = asyncio.create_task(
                                self._run_laya_classifier(
                                    classifier,
                                    combined_text,
                                    total_deadline - now,
                                    context=pending.context,
                                    input_parts=input_parts,
                                    event_ref=pending.event_ref,
                                    recent_dialogue=pending.recent_dialogue,
                                    elapsed_ms=elapsed_ms,
                                    input_count=len(pending.entries),
                                    attachment_kinds=attachment_kinds,
                                ),
                                name=f"companion:laya-debounce:{pending.key}",
                            )

                            self._active_semantic_tasks.add(task)

                            def _on_semantic_done(
                                done_task: asyncio.Task[tuple[str | None, bool]],
                                _refund=_refund_slot,
                            ) -> None:
                                self._active_semantic_tasks.discard(done_task)
                                if done_task.cancelled():
                                    _refund(refund_launch=False)
                                    return
                                try:
                                    _, was_fast_path = done_task.result()
                                except Exception:
                                    return
                                if was_fast_path:
                                    _refund(refund_launch=True)

                            task.add_done_callback(_on_semantic_done)
                            pending.parallel_semantic_task = task
                            pending.parallel_semantic_refund = _refund_slot
                        else:
                            parallel_base_deadline = base_quiet_deadline

                    if timeout <= 0:
                        if pending.parallel_semantic_task is not None and judged_version != version:
                            collect_parallel = True
                            task_to_collect = pending.parallel_semantic_task
                            collect_text = pending.parallel_semantic_text or ""
                            collect_classifier = pending.parallel_semantic_classifier
                        elif (
                            semantic_mode == "onnx"
                            and classifier is not None
                            and now < total_deadline
                            and judged_version != version
                            and pending.semantic_calls < MAX_SEMANTIC_JUDGMENTS_PER_TURN
                        ):
                            candidate_text = self.combined(reservation)
                            if candidate_text == pending.last_judged_text:
                                judged_version = version
                            else:
                                run_onnx = True
                                onnx_classifier = classifier
                                onnx_text = candidate_text
                                onnx_remaining = total_deadline - now
                        if not collect_parallel and not run_onnx:
                            return "ready"
                    pending.wake.clear()
                    if pending.version != version:
                        continue

                if collect_parallel and task_to_collect is not None:
                    if not task_to_collect.done():
                        wait_limit = max(0.05, total_deadline - self._clock())
                        wake_waiter = asyncio.create_task(pending.wake.wait())
                        try:
                            done, _ = await asyncio.wait(
                                {task_to_collect, wake_waiter},
                                timeout=wait_limit,
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if wake_waiter in done and not task_to_collect.done():
                                # Keep task available on pending if next event has identical combined text.
                                continue
                            if task_to_collect not in done:
                                task_to_collect.cancel()
                                turn_state, fast_path = None, False
                            else:
                                turn_state, fast_path = task_to_collect.result()
                        except asyncio.CancelledError:
                            task_to_collect.cancel()
                            raise
                        except Exception:
                            turn_state, fast_path = None, False
                        finally:
                            if not wake_waiter.done():
                                wake_waiter.cancel()
                    else:
                        try:
                            turn_state, fast_path = task_to_collect.result()
                        except Exception:
                            turn_state, fast_path = None, False

                    async with self._lock:
                        if pending.parallel_semantic_task is task_to_collect:
                            pending.parallel_semantic_task = None
                            pending.parallel_semantic_text = None
                            pending.parallel_semantic_classifier = None
                            pending.parallel_semantic_refund = None
                        if pending.state != "active":
                            continue
                        if collect_text and turn_state is not None:
                            pending.last_judged_text = collect_text
                        if pending.version != version:
                            continue
                        judged_version = version
                        pending.last_judged_text = collect_text
                        if turn_state == "unfinished":
                            ext = min(
                                float(getattr(
                                    collect_classifier,
                                    "unfinished_extension_seconds",
                                    DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS,
                                )),
                                float(getattr(
                                    collect_classifier,
                                    "wait_seconds",
                                    DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS,
                                )),
                            )
                            extended_until = max(parallel_base_deadline, self._clock()) + ext
                            action = "wait"
                        elif turn_state == "uncertain":
                            ext = min(
                                float(getattr(
                                    collect_classifier,
                                    "uncertain_extension_seconds",
                                    DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS,
                                )),
                                float(getattr(
                                    collect_classifier,
                                    "wait_seconds",
                                    DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS,
                                )),
                            )
                            extended_until = max(parallel_base_deadline, self._clock()) + ext
                            action = "wait"
                        else:
                            extended_until = 0.0
                            action = "reply"
                        if self._log_enabled:
                            logger.info(
                                "私聊语义收口 mode=laya inputs=%d result=%s action=%s",
                                len(pending.entries),
                                turn_state or "fallback",
                                action,
                            )
                    continue

                if run_onnx and onnx_classifier is not None:
                    score_fn = onnx_classifier.score
                    accepts_session_key = False
                    try:
                        import inspect
                        inspect_target = getattr(score_fn, "side_effect", None)
                        if not callable(inspect_target):
                            inspect_target = score_fn
                        params = inspect.signature(inspect_target).parameters
                        accepts_session_key = (
                            "session_key" in params
                            or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
                        )
                    except (TypeError, ValueError):
                        accepts_session_key = False
                    if accepts_session_key:
                        score = await score_fn(onnx_text, onnx_remaining, session_key=pending.key)
                    else:
                        score = await score_fn(onnx_text, onnx_remaining)
                    incomplete = score is not None and score < onnx_classifier.threshold
                    wait_seconds = onnx_classifier.wait_seconds
                    async with self._lock:
                        if pending.version != version or pending.state != "active":
                            continue
                        judged_version = version
                        pending.last_judged_text = onnx_text
                        pending.semantic_calls += 1
                        extended_until = pending.latest_received + wait_seconds if incomplete else 0.0
                        if self._log_enabled:
                            logger.info(
                                "私聊语义收口 mode=onnx inputs=%d result=%s action=%s",
                                len(pending.entries),
                                score,
                                "wait" if incomplete else "reply",
                            )
                    continue

                try:
                    await asyncio.wait_for(pending.wake.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            if pending.owner_ticket == reservation.ticket and pending.owner is event:
                self._cancel_parallel_semantic(pending)
            raise

    async def wait_for_reply_input(self, reservation, event, *, seconds):
        """Keep this burst available while the optional reply decision waits."""
        pending = reservation.pending
        deadline = self._clock() + seconds
        while True:
            if self._closed or pending.state == "closed":
                return "closed"
            if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                return "superseded"
            if not self._is_live(pending) or pending.state != "active":
                return pending.state
            remaining = deadline - self._clock()
            if pending.force_ready or remaining <= 0:
                return "ready"
            pending.wake.clear()
            try:
                await asyncio.wait_for(pending.wake.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                continue

    def release_reply_wait(self, key):
        """Release a waiting burst when an input cannot join its text merge."""
        pending = self._pending.get(key)
        if pending is not None and pending.waiting_for_reply_input:
            self.flush(key)

    async def finish(self, reservation, event):
        """Atomically close the turn only for its latest event."""
        pending = reservation.pending
        async with self._lock:
            if (not self._is_live(pending) or pending.state != "active"
                    or pending.owner_ticket != reservation.ticket
                    or pending.owner is not event or self._closed):
                return None
            self._detach(pending)
            pending.state = "finished"
            self._cancel_parallel_semantic(pending)
            ordered = sorted(zip(pending.tickets, pending.entries), key=lambda item: item[0])
            entries = tuple(entry for _, entry in ordered)
            if pending.wake_logged:
                debounce_log.settled(
                    "private", target=pending.key, inputs=len(entries),
                    followups=max(0, len(entries) - 1),
                    waited_ms=max(0.0, (self._clock() - pending.created) * 1000),
                    timing_text=self._timing(pending),
                )
            return entries

    async def abort(self, reservation, *, event):
        pending = reservation.pending
        async with self._lock:
            if (not self._is_live(pending)
                    or pending.owner_ticket != reservation.ticket or pending.owner is not event):
                return False
            self._cancel_prewarm(pending)
            self._detach(pending)
            if pending.state not in {"finished", "closed"}:
                pending.state = "aborted"
                if pending.wake_logged:
                    debounce_log.cancelled("private", target=pending.key, reason="aborted")
            pending.wake.set()
            return True

    def flush(self, key):
        """End a collecting or active window at the next event-loop turn without dropping it."""
        pending = self._pending.get(key)
        if pending is None or pending.state not in {"active", "collecting"}:
            return False
        pending.force_ready = True
        pending.wake.set()
        return True

    @staticmethod
    def superseded_by_same_event(reservation, event):
        """Whether a stale handler aliases the event object owned by a newer ticket."""
        pending = reservation.pending
        return pending.owner is event and pending.owner_ticket != reservation.ticket

    @staticmethod
    def combined(reservation, entries=None):
        pending = reservation.pending
        items = pending.entries if entries is None else entries
        return merge_texts(item[1] for item in items)

    async def close(self):
        semantic_tasks: list[asyncio.Task[Any]] = []
        async with self._lock:
            self._closed = True
            pending = tuple(self._pending.values())
            self._pending.clear()
            for item in pending:
                sem_task = item.parallel_semantic_task
                if sem_task is not None:
                    semantic_tasks.append(sem_task)
                self._cancel_prewarm(item)
                item.state = "closed"
                item.wake.set()
            prewarm_tasks = tuple(self._active_prewarm_tasks)
            self._active_prewarm_tasks.clear()
            tracked_semantic = tuple(self._active_semantic_tasks)
            self._active_semantic_tasks.clear()
        seen_ids: set[int] = set()
        cancelling: list[asyncio.Task[Any]] = []
        for task in (*prewarm_tasks, *semantic_tasks, *tracked_semantic):
            if task is not None and not task.done() and id(task) not in seen_ids:
                seen_ids.add(id(task))
                cancelling.append(task)
        for task in cancelling:
            cancelling_count = getattr(task, "cancelling", None)
            if not (callable(cancelling_count) and cancelling_count() > 0):
                task.cancel()
        if cancelling:
            await asyncio.wait(cancelling, timeout=0.5)
        if self.semantic is not None:
            aclose = getattr(self.semantic, "aclose", None)
            if callable(aclose):
                await aclose()
            else:
                self.semantic.close()
        if self.laya_semantic is not None:
            self.laya_semantic.close()


class PrivateDeliveryDedup:
    """Suppress a repeated delivery of the same native message id.

    AstrBot can emit one platform message more than once (adapter reconnect,
    duplicate acknowledgement, or a file upload event arriving beside the
    message event).  The private text debounce is not a substitute: media and
    file messages do not enter it, and the duplicate can arrive while the first
    reply is still running.  Keys are scoped per target and expire quickly, so
    a deliberate re-send later still reaches the model.
    """

    def __init__(self, ttl_seconds=120.0, limit=512, *, clock=time.monotonic):
        if type(ttl_seconds) not in (int, float) or ttl_seconds <= 0:
            raise ValueError("dedup window must be positive")
        if type(limit) is not int or limit <= 0:
            raise ValueError("dedup limit must be a positive integer")
        self.ttl_seconds = float(ttl_seconds)
        self.limit = limit
        self._clock = clock
        self._seen: dict[tuple[str, str], float] = {}

    def duplicate(self, key: tuple[str, str]) -> bool:
        """Record one delivery and report whether it is already in the window."""
        now = self._clock()
        previous = self._seen.get(key)
        if previous is not None and now - previous < self.ttl_seconds:
            return True
        if len(self._seen) >= self.limit:
            self._prune(now)
            if len(self._seen) >= self.limit:
                oldest = min(self._seen, key=self._seen.get)
                self._seen.pop(oldest, None)
        self._seen[key] = now
        return False

    def _prune(self, now: float) -> None:
        expired = [key for key, at in self._seen.items() if now - at >= self.ttl_seconds]
        for key in expired:
            del self._seen[key]
