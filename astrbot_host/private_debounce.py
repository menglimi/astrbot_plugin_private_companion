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
from companion_v2.conversation.private_debounce import Policy, merge_texts, quiet_seconds


logger = logging.getLogger(__name__)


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
        self._lock = asyncio.Lock()
        self._sequence = 0
        self._closed = False

    def _is_live(self, pending):
        return self._pending.get(pending.key) is pending

    def _detach(self, pending):
        if self._pending.get(pending.key) is pending:
            self._pending.pop(pending.key, None)

    @property
    def closed(self):
        return self._closed

    def _timing(self, pending):
        policy = pending.policy
        if policy is None:
            return ""
        quiet = quiet_seconds(pending.latest_text, policy) * 1000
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

    def reserve(self, key, event, text, *, received_at=None, attachments=()):
        """Register an event before the handler's first await.

        AstrBot's event loop runs this synchronous method atomically, preserving
        intake order even if later context capture has different latency.
        """
        if self._closed or not isinstance(key, str) or not key:
            return None
        if self.policy is not None and not self.policy.enabled:
            return None
        self._sequence += 1
        ticket = self._sequence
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
            pending.state = "aborted"
            pending.wake.set()
            self._pending.pop(key, None)
            pending = None
        if pending is None or pending.state in {"finished", "aborted", "closed", "bypass"}:
            if attachments:
                return None
            policy = self.policy
            pending = Pending(
                key=key,
                owner=event,
                entries=[(event, text, created_at)],
                tickets=[ticket],
                owner_ticket=ticket,
                created=received,
                latest_received=received,
                policy=policy,
                state="active" if policy is not None else "collecting",
            )
            self._pending[key] = pending
            return Reservation(pending, ticket)

        if attachments:
            combined_types = [getattr(part.type, "value", part.type)
                              for part in (*pending.attachments, *attachments)]
            if combined_types.count("Image") > MAX_INPUT_IMAGES or combined_types.count("Reply") > 1:
                return None
        if pending.attachments and pending.state == "active" and pending.owner is not event:
            self._transfer_attachment_files(pending.attachments, pending.owner, event)
        pending.attachments.extend(attachments)
        pending.entries.append((event, text, created_at))
        pending.tickets.append(ticket)
        pending.created = min(pending.created, received)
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

    async def configure(self, reservation, event, policy, *, context=None, event_ref=None):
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
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"
            if pending.state == "active":
                if pending.policy != policy:
                    pending.policy = policy
                    pending.version += 1
                    pending.wake.set()
                self._ensure_wake_logged(pending)
                return "active"
            pending.policy = policy
            pending.state = "active"
            if pending.attachments:
                for prior, _, _ in pending.entries:
                    if prior is not event:
                        self._transfer_attachment_files(pending.attachments, prior, event)
            pending.version += 1
            pending.wake.set()
            self._ensure_wake_logged(pending)
            return "active"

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

    async def wait_for_quiet(self, reservation, event):
        """Wait until this event is still latest after its quiet window."""
        pending = reservation.pending
        judged_version, extended_until = None, 0.0
        while True:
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
                quiet_deadline = pending.latest_received + quiet_seconds(pending.latest_text, policy)
                total_deadline = pending.created + policy.total_seconds
                if judged_version == version:
                    quiet_deadline = max(quiet_deadline, extended_until)
                now = self._clock()
                timeout = min(quiet_deadline, total_deadline) - now
                semantic_mode, classifier = self._semantic_backend(policy)
                can_judge = (timeout <= 0 and now < total_deadline and classifier is not None
                             and judged_version != version
                             and pending.semantic_calls < MAX_SEMANTIC_JUDGMENTS_PER_TURN)
                text = self.combined(reservation) if can_judge else ""
                if can_judge and text == pending.last_judged_text:
                    judged_version = version
                    can_judge = False
                if timeout <= 0 and not can_judge:
                    return "ready"
                input_parts = tuple(item[1] for item in pending.entries) if can_judge else ()
                turn_context = pending.context if can_judge else None
                turn_event_ref = pending.event_ref if can_judge else None
                pending.wake.clear()
                if pending.version != version:
                    continue
            if can_judge:
                if semantic_mode == "laya" and hasattr(classifier, "check_incomplete"):
                    decision = await classifier.check_incomplete(
                        text, total_deadline - now,
                        context=turn_context, input_parts=input_parts, event_ref=turn_event_ref,
                    )
                    incomplete = decision is True
                    detail = "unfinished" if decision is True else ("complete" if decision is False else "fallback")
                    wait_seconds = getattr(classifier, "wait_seconds", 15.0)
                else:
                    score_fn = classifier.score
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
                        score = await score_fn(text, total_deadline - now, session_key=pending.key)
                    else:
                        score = await score_fn(text, total_deadline - now)
                    incomplete = score is not None and score < classifier.threshold
                    detail = score
                    wait_seconds = classifier.wait_seconds
                async with self._lock:
                    if pending.version != version or pending.state != "active":
                        continue
                    judged_version = version
                    pending.last_judged_text = text
                    pending.semantic_calls += 1
                    extended_until = pending.latest_received + wait_seconds if incomplete else 0.0
                    if self._log_enabled:
                        logger.info("私聊语义收口 mode=%s inputs=%d result=%s action=%s",
                                    semantic_mode, len(pending.entries),
                                    detail, "wait" if incomplete else "reply")
                continue
            try:
                await asyncio.wait_for(pending.wake.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                continue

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
            self._detach(pending)
            if pending.state not in {"finished", "closed"}:
                pending.state = "aborted"
                if pending.wake_logged:
                    debounce_log.cancelled("private", target=pending.key, reason="aborted")
            pending.wake.set()
            return True

    def flush(self, key):
        """End a collecting window at the next event-loop turn without dropping it."""
        pending = self._pending.get(key)
        if pending is None or pending.state != "active":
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
        async with self._lock:
            self._closed = True
            pending = tuple(self._pending.values())
            self._pending.clear()
            for item in pending:
                item.state = "closed"
                item.wake.set()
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
