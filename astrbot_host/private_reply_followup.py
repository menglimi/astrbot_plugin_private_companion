"""Coalesce private follow-ups that arrive after debounce through end of request prep.

AstrBot's own debounce ends before the core model request is built. A second
private message (plain text, ``[Reply/Quote]``, or ``[Image]``) can arrive
after the quiet window while pre-LLM preparation or ``on_llm_request`` is still
running and still belong to the same turn.

This owner keeps the pre-request turn open continuously from
``PrivateDebounce.finish()`` through the END of ``on_llm_request`` preparation
so there is zero black-hole gap between debounce and provider dispatch. Once
request preparation completes, the window closes cleanly and hands off to
pre-first-token soft barge-in or ordinary post-delivery handling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import time
from typing import Any
import weakref

from companion_v2.conversation.media.models import MAX_INPUT_IMAGES


logger = logging.getLogger(__name__)

FOLLOWUP_TURN_TOKEN_EXTRA = "_companion_v2_followup_token"
_SOFT_BARGE_IN_EXTRA = "_companion_v2_soft_barge_in_aborted"
_CORE_REPLY_CONTEXT_EXTRA = "_companion_v2_core_reply_context"
_MAX_OWNED_TOKENS = 256
_MAX_GUARDED_SESSIONS = 256
_ABORT_REASONS = frozenset({
    "soft_barge_in",
    "owner_soft_barge_in",
    "recall_aborted",
    "owner_recalled",
    "owner_aborted",
    "owner_suppressed",
    "cancelled",
    "prepare_cancelled",
})


def _attachment_kind(part: Any) -> str:
    raw = getattr(part, "type", None)
    kind = getattr(raw, "value", getattr(raw, "name", raw))
    if isinstance(kind, str) and kind:
        return kind
    return type(part).__name__


def _transfer_attachment_files(attachments, source, destination):
    """Move cleanup responsibility for temporary local files to ``destination``."""
    owned = getattr(source, "_temporary_local_files", ())
    untrack = getattr(source, "untrack_temporary_local_file", None)
    track = getattr(destination, "track_temporary_local_file", None)
    if not owned or not callable(untrack) or not callable(track):
        return
    for attachment in attachments:
        for part in (attachment, *(getattr(attachment, "chain", None) or ())):
            attrs = ("file_", "path", "url") if hasattr(part, "file_") else ("file", "path", "url")
            for attr in attrs:
                path = getattr(part, attr, None)
                if isinstance(path, str) and path in owned:
                    track(path)
                    untrack(path)


@dataclass
class _ActiveReply:
    key: str
    event: object
    event_ref: str
    entries: list[tuple[object, str, object]]
    applied: int
    created: float
    session_key: str = ""
    turn_token: int = 0
    request_started: bool = False
    expired: bool = False
    attachments: list[Any] = field(default_factory=list)
    applied_attachments: int = 0
    allow_media_fold: bool = True


def _entry_has_media_or_forward(event) -> bool:
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            if getter("_companion_v2_parsed_forwards") is not None:
                return True
            urls = getter("image_urls")
            if isinstance(urls, (list, tuple)) and any(isinstance(u, str) and u.strip() for u in urls):
                return True
        except Exception:
            pass
    message = getattr(getattr(event, "message_obj", None), "message", None)
    if isinstance(message, (list, tuple)):
        for part in message:
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            if kind in ("Image", "Reply", "Forward", "Nodes", "Node"):
                return True
            if type(part).__name__ in ("Image", "Reply", "Forward", "Nodes", "Node"):
                return True
    return False


class PrivateReplyFollowUps:
    """Small in-memory guard for one plugin process.

    It stores no conversation content and never sends. Entries and attachments
    are retained only until request preparation finishes or a bounded idle
    timeout expires. Each active window carries a monotonic ``turn_token`` so
    concurrent soft-barge-in teardown of an older turn can never destroy a
    newer turn's active merge window.
    """

    def __init__(self, *, clock=time.monotonic, idle_seconds=120.0,
                 request_deadline_seconds=15.0):
        if type(idle_seconds) not in (int, float) or idle_seconds <= 0:
            raise ValueError("private follow-up idle timeout must be positive")
        if type(request_deadline_seconds) not in (int, float) or request_deadline_seconds <= 0:
            raise ValueError("private follow-up request deadline must be positive")
        self._clock = clock
        self._idle_seconds = float(idle_seconds)
        self._request_deadline_seconds = float(request_deadline_seconds)
        self._active: dict[str, _ActiveReply] = {}
        self._next_turn_token = 0
        self._owned_tokens: dict[int, tuple[weakref.ref[Any] | None, int]] = {}
        self._guarded_sessions: dict[str, int] = {}

    def _record_event_token(self, event: Any, token: int) -> None:
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter(FOLLOWUP_TURN_TOKEN_EXTRA, token)
            except Exception:
                pass
        if event is None:
            return
        try:
            ref: weakref.ref[Any] | None = weakref.ref(event)
        except TypeError:
            ref = None
        if len(self._owned_tokens) >= _MAX_OWNED_TOKENS:
            stale_ids = [
                eid for eid, (wref, _) in self._owned_tokens.items()
                if wref is not None and wref() is None
            ]
            for eid in stale_ids:
                self._owned_tokens.pop(eid, None)
            while len(self._owned_tokens) >= _MAX_OWNED_TOKENS:
                oldest = next(iter(self._owned_tokens))
                self._owned_tokens.pop(oldest, None)
        self._owned_tokens[id(event)] = (ref, token)

    def _event_turn_token(self, event: Any) -> int | None:
        if event is None:
            return None
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                raw = getter(FOLLOWUP_TURN_TOKEN_EXTRA)
            except Exception:
                raw = None
            if type(raw) is int and raw > 0:
                return raw
        entry = self._owned_tokens.get(id(event))
        if entry is not None:
            wref, token = entry
            if wref is not None:
                if wref() is event:
                    return token
                self._owned_tokens.pop(id(event), None)
        return None

    @staticmethod
    def _event_is_discarded(event: Any) -> bool:
        if event is None:
            return False
        getter = getattr(event, "get_extra", None)
        if not callable(getter):
            return False
        try:
            if getter(_SOFT_BARGE_IN_EXTRA) is True:
                return True
            state = getter(_CORE_REPLY_CONTEXT_EXTRA)
        except Exception:
            return False
        return isinstance(state, dict) and bool(
            state.get("soft_barge_in_aborted")
            or state.get("recall_aborted")
            or state.get("silent_suppressed")
        )

    def _guard_session(self, session_key: str, token: int) -> None:
        if not session_key:
            return
        if len(self._guarded_sessions) >= _MAX_GUARDED_SESSIONS and session_key not in self._guarded_sessions:
            oldest = next(iter(self._guarded_sessions))
            self._guarded_sessions.pop(oldest, None)
        self._guarded_sessions[session_key] = max(token, self._guarded_sessions.get(session_key, 0))

    def _clear_session_guard(self, session_key: str, token: int) -> None:
        if session_key and self._guarded_sessions.get(session_key, 0) <= token:
            self._guarded_sessions.pop(session_key, None)

    def _release(self, key, active, reason):
        self._active.pop(key, None)
        if reason in _ABORT_REASONS and active.session_key:
            self._guard_session(active.session_key, active.turn_token)
        logger.info(
            "[CompanionV2] 私聊后续合并窗口关闭 target=%s event_ref=%s reason=%s waited_ms=%s",
            key, active.event_ref, reason,
            round(max(0.0, self._clock() - active.created) * 1000))

    def _prune(self):
        now = self._clock()
        for key, active in tuple(self._active.items()):
            if now - active.created > self._idle_seconds:
                self._release(key, active, "idle")

    @staticmethod
    def _event_session(event):
        """A stable session identity even when AstrBot hands us a new wrapper."""
        if event is None:
            return ""
        origin = getattr(event, "unified_msg_origin", None)
        if isinstance(origin, str) and origin:
            return origin
        getter = getattr(event, "get_session_id", None)
        if callable(getter):
            try:
                value = getter()
            except Exception:
                value = None
            if isinstance(value, str) and value:
                return value
        value = getattr(event, "session_id", None)
        return value if isinstance(value, str) and value else ""

    def start(self, key, event, event_ref, entries, *, attachments=(), allow_empty=False, allow_media_fold=True):
        """Register the admitted turn immediately when debounce settles (or at intake)."""
        self._prune()
        if not isinstance(key, str) or not key or not entries:
            return None
        initial_attachments = list(attachments or ())
        allow_blank = bool(allow_empty or initial_attachments)
        normalized = tuple(
            (entry[0], str(entry[1]), entry[2] if len(entry) > 2 else None)
            for entry in entries
            if len(entry) >= 2 and (
                allow_blank or str(entry[1]).strip() or _entry_has_media_or_forward(entry[0])
            )
        )
        if not normalized:
            return None
        self._next_turn_token += 1
        token = self._next_turn_token
        session_key = self._event_session(event)
        previous = self._active.get(key)
        if previous is not None and previous.event is not event and previous.session_key:
            self._guard_session(previous.session_key, previous.turn_token)
        active = _ActiveReply(
            key=key,
            event=event,
            event_ref=str(event_ref or ""),
            entries=list(normalized),
            applied=len(normalized),
            created=self._clock(),
            session_key=session_key,
            turn_token=token,
            attachments=initial_attachments,
            applied_attachments=len(initial_attachments),
            allow_media_fold=bool(allow_media_fold),
        )
        self._record_event_token(event, token)
        self._active[key] = active
        return active

    def fold(self, key, event, text, *, allow_empty=False, attachments=()):
        """Append a text, quote, or image follow-up while request preparation is pending."""
        self._prune()
        active = self._active.get(key)
        if active is None:
            return None
        if active.event is event or active.request_started:
            return None
        is_stopped = getattr(active.event, "is_stopped", None)
        if callable(is_stopped) and is_stopped():
            self._release(key, active, "owner_stopped")
            return None
        getter = getattr(active.event, "get_extra", None)
        owner_state = getter("_companion_v2_core_reply_context") if callable(getter) else None
        if isinstance(owner_state, dict) and (
                owner_state.get("recall_aborted")
                or owner_state.get("silent_suppressed")
                or owner_state.get("soft_barge_in_aborted")):
            reason = (
                "owner_recalled"
                if owner_state.get("recall_aborted")
                else ("owner_soft_barge_in" if owner_state.get("soft_barge_in_aborted") else "owner_suppressed")
            )
            self._release(key, active, reason)
            return None
        waited = self._clock() - active.created
        if waited > self._request_deadline_seconds:
            if active.applied >= len(active.entries) and active.applied_attachments >= len(active.attachments):
                self._release(key, active, "request_missing")
                return None
            if not active.expired:
                active.expired = True
                logger.info(
                    "[CompanionV2] 私聊后续合并窗口停止合并 target=%s event_ref=%s "
                    "reason=request_missing waited_ms=%s",
                    key, active.event_ref, round(max(0.0, waited) * 1000))
            return None
        if waited > self._idle_seconds:
            self._active.pop(key, None)
            return None
        incoming_attachments = tuple(attachments or ())
        if incoming_attachments:
            if not active.allow_media_fold:
                return None
            combined_kinds = [_attachment_kind(p) for p in (*active.attachments, *incoming_attachments)]
            if combined_kinds.count("Image") > MAX_INPUT_IMAGES or combined_kinds.count("Reply") > 1:
                return None
        body = str(text or "").strip()
        if not body and not allow_empty and not incoming_attachments and not _entry_has_media_or_forward(event):
            return None
        if incoming_attachments:
            _transfer_attachment_files(incoming_attachments, event, active.event)
            active.attachments.extend(incoming_attachments)
        active.entries.append((event, body, getattr(event, "created_at", None)))
        return active

    def _find_active(self, event):
        active = next((item for item in self._active.values() if item.event is event), None)
        if active is not None:
            return active
        event_token = self._event_turn_token(event)
        if event_token is not None:
            return next(
                (item for item in self._active.values() if item.turn_token == event_token),
                None,
            )
        if self._event_is_discarded(event):
            return None
        session_key = self._event_session(event)
        if session_key:
            return next((item for item in self._active.values()
                         if item.session_key == session_key), None)
        return None

    def drain_for_request(self, event, *, close_window: bool = True):
        """Return newly folded entries and attachments, optionally keeping the window open."""
        self._prune()
        active = self._find_active(event)
        if active is None:
            return None
        if close_window:
            active.request_started = True
        pending_entries = tuple(active.entries[active.applied:])
        active.applied = len(active.entries)
        pending_attachments = tuple(active.attachments[active.applied_attachments:])
        active.applied_attachments = len(active.attachments)
        return pending_entries, tuple(active.entries), pending_attachments, tuple(active.attachments)

    def for_request(self, event, *, close_window: bool = True):
        """Close the merge window (unless ``close_window=False``) and return pending entries."""
        drained = self.drain_for_request(event, close_window=close_window)
        if drained is None:
            return None
        pending_entries, all_entries, _pending_att, _all_att = drained
        return pending_entries, all_entries

    def close_window(self, event) -> bool:
        """Close the merge window for ``event`` without discarding already-folded state."""
        self._prune()
        active = self._find_active(event)
        if active is None:
            return False
        active.request_started = True
        return True

    def finish(self, event):
        """Release a turn after its provider run or delivery is over.

        Matches by exact event identity or ``turn_token`` ownership first so a
        soft-barge-in aborted or superseded turn can never destroy a newer turn's
        active merge window. Only untokened, non-discarded host wrappers may
        fall back to ``session_key`` matching, and never against an unstarted
        window in a session with recent concurrent/aborted turn handoff.
        """
        session_key = self._event_session(event)
        event_token = self._event_turn_token(event)
        discarded = self._event_is_discarded(event)
        removed = False
        for key, active in tuple(self._active.items()):
            exact_owner = active.event is event or (
                event_token is not None and active.turn_token == event_token
            )
            if exact_owner:
                self._active.pop(key, None)
                if not discarded:
                    self._clear_session_guard(active.session_key, active.turn_token)
                removed = True
                continue
            if event_token is not None or discarded:
                continue
            if session_key and active.session_key == session_key:
                if active.request_started or session_key not in self._guarded_sessions:
                    self._active.pop(key, None)
                    self._clear_session_guard(active.session_key, active.turn_token)
                    removed = True
        return removed

    def finish_event(self, event, *, reason=None):
        """Release only the merge window owned by this exact event or its turn token."""
        event_token = self._event_turn_token(event)
        removed = False
        for key, active in tuple(self._active.items()):
            if active.event is event or (
                event_token is not None and active.turn_token == event_token
            ):
                if reason in _ABORT_REASONS and active.session_key:
                    self._guard_session(active.session_key, active.turn_token)
                if reason:
                    self._release(key, active, reason)
                else:
                    self._active.pop(key, None)
                removed = True
        return removed

    def active_for(self, key):
        self._prune()
        return self._active.get(key)

    def active_for_event(self, event):
        self._prune()
        event_token = self._event_turn_token(event)
        return next(
            (
                item
                for item in self._active.values()
                if item.event is event
                or (event_token is not None and item.turn_token == event_token)
            ),
            None,
        )

    def close(self):
        self._active.clear()
        self._owned_tokens.clear()
        self._guarded_sessions.clear()
