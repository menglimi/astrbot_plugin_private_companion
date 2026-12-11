"""Structural group reply guards: delayed @other cancellation and temporary group mute.

This module intentionally contains ZERO natural-language phrase lists or
keyword matchers:
- Delayed ``@other`` cancellation inspects native message component structure
  only (``At`` / whitespace-only ``Plain`` / optional ``Reply``).
- Temporary group mute is triggered solely through:
  1. the structured LLM tool ``group.mute_temporarily(minutes=...)``,
  2. explicit slash commands (``/group_mute``, ``/group_unmute``,
     ``/group_mute_status``), or
  3. direct host API calls on ``GroupTemporaryMuteRegistry``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import threading
import time
from typing import Any
import weakref

from companion_v2.foundation.refs import ScopeKind, ScopeRef


logger = logging.getLogger(__name__)

DEFAULT_DELAYED_AT_OTHER_WINDOW_SECONDS = 10.0
DELAYED_AT_OTHER_CANCELLED_EXTRA = "companion_v2_delayed_at_other_cancelled"

MIN_GROUP_MUTE_MINUTES = 1
MAX_GROUP_MUTE_MINUTES = 1440
DEFAULT_GROUP_MUTE_MINUTES = 10

_ALLOWED_STANDALONE_COMPONENT_NAMES = frozenset({"At", "Plain", "Reply"})


def _utc_now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _normalize_id(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    return str(value).strip()


def _extract_event_self_id(event: Any) -> str:
    getter = getattr(event, "get_self_id", None)
    if callable(getter):
        try:
            self_id = _normalize_id(getter())
            if self_id:
                return self_id
        except Exception:
            pass
    message_obj = getattr(event, "message_obj", None)
    return _normalize_id(getattr(message_obj, "self_id", ""))


def _extract_event_group_id(event: Any) -> str:
    getter = getattr(event, "get_group_id", None)
    if callable(getter):
        try:
            group_id = _normalize_id(getter())
            if group_id:
                return group_id
        except Exception:
            pass
    message_obj = getattr(event, "message_obj", None)
    return _normalize_id(getattr(message_obj, "group_id", ""))


def _extract_event_sender_id(event: Any) -> str:
    getter = getattr(event, "get_sender_id", None)
    if callable(getter):
        try:
            sender_id = _normalize_id(getter())
            if sender_id:
                return sender_id
        except Exception:
            pass
    message_obj = getattr(event, "message_obj", None)
    sender = getattr(message_obj, "sender", None)
    return _normalize_id(getattr(sender, "user_id", ""))


def _extract_event_platform_id(event: Any) -> str:
    getter = getattr(event, "get_platform_id", None)
    if callable(getter):
        try:
            pid = _normalize_id(getter())
            if pid:
                return pid
        except Exception:
            pass
    meta = getattr(event, "platform_meta", None)
    return _normalize_id(getattr(meta, "id", "") or getattr(meta, "name", ""))


def group_mute_key(
    target_or_scope: Any = None,
    *,
    event: Any = None,
    route: Any = None,
    target: Any = None,
) -> str:
    """Resolve one canonical group key shared between tool calls and group intake.

    Produces identical keys for ``ScopeRef`` (from ``TaskContext``),
    ``GroupEventRoute`` (from ``group_event_route(event)``), and fallback host
    events so tools, slash commands, and intake suppression always agree.
    """
    if isinstance(target_or_scope, str):
        return target_or_scope.strip()
    if isinstance(target_or_scope, ScopeRef):
        if target_or_scope.kind is not ScopeKind.GROUP:
            return ""
        platform = _normalize_id(target_or_scope.platform)
        account = _normalize_id(target_or_scope.account_id)
        group_id = _normalize_id(target_or_scope.native_scope_id)
        return f"group:{platform}:{account}:{group_id}" if group_id else ""
    if route is not None:
        platform = _normalize_id(getattr(route, "platform_id", ""))
        account = _normalize_id(getattr(route, "account_id", ""))
        group_id = _normalize_id(getattr(route, "group_id", ""))
        if group_id:
            return f"group:{platform}:{account}:{group_id}"
    if event is not None:
        platform = _extract_event_platform_id(event)
        account = _extract_event_self_id(event)
        group_id = _extract_event_group_id(event)
        if group_id:
            return f"group:{platform}:{account}:{group_id}"
    if target is not None:
        target_id = _normalize_id(getattr(target, "target_id", ""))
        if target_id:
            return target_id
    return ""


def is_standalone_at_other_message(event: Any, *, bot_self_id: str | None = None) -> bool:
    """Return True iff ``event`` is a structural standalone ``@other`` message.

    Conditions (100% component-structural, zero natural-language wordlists):
    - Contains at least one ``At`` component addressing a concrete member whose
      ID is neither empty, ``"all"``, nor ``bot_self_id``.
    - Does NOT contain ``AtAll`` or any ``At`` addressing ``bot_self_id`` or
      ``"all"``.
    - Contains NO non-whitespace ``Plain`` text and NO media/rich payload
      components (only ``At``, whitespace-only ``Plain``, and optional
      ``Reply`` are allowed).
    """
    message_obj = getattr(event, "message_obj", None)
    components = getattr(message_obj, "message", None)
    if not isinstance(components, Sequence) or isinstance(components, (str, bytes)) or not components:
        return False

    self_id = _normalize_id(bot_self_id) or _extract_event_self_id(event)
    other_at_targets: list[str] = []

    for comp in components:
        comp_name = type(comp).__name__
        if comp_name == "AtAll":
            return False
        if comp_name not in _ALLOWED_STANDALONE_COMPONENT_NAMES:
            return False
        if comp_name == "At":
            qq = _normalize_id(getattr(comp, "qq", ""))
            if not qq or qq.casefold() == "all":
                return False
            if self_id and qq == self_id:
                return False
            other_at_targets.append(qq)
        elif comp_name == "Plain":
            text = getattr(comp, "text", "")
            if isinstance(text, str) and text.strip():
                return False
            if text is not None and not isinstance(text, str) and str(text).strip():
                return False

    return bool(other_at_targets)


def is_delayed_at_other_cancelled(event: Any) -> bool:
    """Return True if ``event`` was cancelled by a same-speaker delayed ``@other``."""
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            if getter(DELAYED_AT_OTHER_CANCELLED_EXTRA):
                return True
        except Exception:
            pass
    return bool(getattr(event, "_companion_v2_delayed_at_other_cancelled", False))


def _mark_event_delayed_at_other_cancelled(event: Any) -> None:
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(DELAYED_AT_OTHER_CANCELLED_EXTRA, True)
        except Exception:
            pass
    try:
        setattr(event, "_companion_v2_delayed_at_other_cancelled", True)
    except Exception:
        pass


@dataclass
class _PendingGroupCandidate:
    group_key: str
    speaker_id: str
    event_ref: weakref.ReferenceType[Any]
    event_id: int
    created_at: float
    mentioned: bool = False
    sent: bool = False
    cancelled: bool = False
    on_cancel: Callable[[Any], Any] | None = None


class GroupDelayedAtOtherTracker:
    """Track recent un-sent non-mentioned group reply candidates per ``(group, speaker)``.

    If the same speaker follows up within ``window_seconds`` (default 10s) with
    a standalone ``@other`` message while an earlier regular candidate reply has
    not yet started sending, that un-sent candidate is immediately cancelled.
    """

    def __init__(
        self,
        *,
        window_seconds: float = DEFAULT_DELAYED_AT_OTHER_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.window_seconds = max(0.0, float(window_seconds))
        self._clock = clock
        self._lock = threading.Lock()
        self._by_speaker: dict[tuple[str, str], list[_PendingGroupCandidate]] = {}
        self._by_event_id: dict[int, _PendingGroupCandidate] = {}

    def _prune_locked(self, now: float) -> None:
        ttl = max(self.window_seconds * 3.0, 30.0)
        for key in tuple(self._by_speaker.keys()):
            kept: list[_PendingGroupCandidate] = []
            for entry in self._by_speaker.get(key, ()):
                alive = entry.event_ref() is not None
                fresh = (now - entry.created_at) <= ttl
                if alive and fresh and not entry.cancelled and not entry.sent:
                    kept.append(entry)
                else:
                    self._by_event_id.pop(entry.event_id, None)
            if kept:
                self._by_speaker[key] = kept
            else:
                self._by_speaker.pop(key, None)

    def register_candidate(
        self,
        group_key: str,
        speaker_id: str,
        event: Any,
        *,
        mentioned: bool = False,
        now: float | None = None,
        on_cancel: Callable[[Any], Any] | None = None,
    ) -> bool:
        norm_group = _normalize_id(group_key)
        norm_speaker = _normalize_id(speaker_id)
        if not norm_group or not norm_speaker or event is None:
            return False
        ts = self._clock() if now is None else float(now)
        ev_id = id(event)
        with self._lock:
            self._prune_locked(ts)
            existing = self._by_event_id.get(ev_id)
            if existing is not None:
                if mentioned:
                    existing.mentioned = True
                if on_cancel is not None:
                    existing.on_cancel = on_cancel
                return True
            entry = _PendingGroupCandidate(
                group_key=norm_group,
                speaker_id=norm_speaker,
                event_ref=weakref.ref(event),
                event_id=ev_id,
                created_at=ts,
                mentioned=bool(mentioned),
                on_cancel=on_cancel,
            )
            self._by_speaker.setdefault((norm_group, norm_speaker), []).append(entry)
            self._by_event_id[ev_id] = entry
        return True

    def mark_mentioned(self, event: Any) -> None:
        if event is None:
            return
        with self._lock:
            entry = self._by_event_id.get(id(event))
            if entry is not None:
                entry.mentioned = True

    def mark_sent(self, event: Any) -> None:
        if event is None:
            return
        with self._lock:
            entry = self._by_event_id.get(id(event))
            if entry is not None:
                entry.sent = True

    def unregister_candidate(self, event: Any) -> None:
        if event is None:
            return
        ev_id = id(event)
        with self._lock:
            entry = self._by_event_id.pop(ev_id, None)
            if entry is None:
                return
            key = (entry.group_key, entry.speaker_id)
            bucket = self._by_speaker.get(key)
            if bucket is not None:
                remaining = [item for item in bucket if item.event_id != ev_id]
                if remaining:
                    self._by_speaker[key] = remaining
                else:
                    self._by_speaker.pop(key, None)

    def cancel_for_delayed_at_other(
        self,
        group_key: str,
        speaker_id: str,
        *,
        now: float | None = None,
    ) -> int:
        """Cancel all un-sent non-mentioned candidates for ``(group_key, speaker_id)`` within window."""
        norm_group = _normalize_id(group_key)
        norm_speaker = _normalize_id(speaker_id)
        if not norm_group or not norm_speaker:
            return 0
        ts = self._clock() if now is None else float(now)
        to_cancel: list[tuple[_PendingGroupCandidate, Any]] = []
        with self._lock:
            self._prune_locked(ts)
            bucket = list(self._by_speaker.get((norm_group, norm_speaker), ()))
            for entry in bucket:
                if entry.mentioned or entry.cancelled or entry.sent:
                    continue
                age = ts - entry.created_at
                if age < 0 or age > self.window_seconds:
                    continue
                candidate_event = entry.event_ref()
                if candidate_event is None:
                    continue
                to_cancel.append((entry, candidate_event))

        cancelled_count = 0
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA, cancel_unsent_core_reply_event

        for entry, candidate_event in to_cancel:
            getter = getattr(candidate_event, "get_extra", None)
            state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
            if isinstance(state, Mapping):
                if int(state.get("send_attempts", 0) or 0) > 0 or int(state.get("send_returns", 0) or 0) > 0:
                    entry.sent = True
                    continue
                if not cancel_unsent_core_reply_event(candidate_event, reason="delayed_at_other"):
                    entry.sent = True
                    continue
            _mark_event_delayed_at_other_cancelled(candidate_event)
            entry.cancelled = True
            if callable(entry.on_cancel):
                try:
                    entry.on_cancel(candidate_event)
                except Exception:
                    pass
            cancelled_count += 1
        if cancelled_count:
            logger.info(
                "[CompanionV2] 群聊同人 %.1fs 内补发 @他人，已取消未发送抢答 group=%s speaker=%s count=%d",
                self.window_seconds,
                norm_group,
                norm_speaker,
                cancelled_count,
            )
        return cancelled_count

    def handle_incoming_at_other(
        self,
        event: Any,
        *,
        group_key: str,
        speaker_id: str = "",
        bot_self_id: str | None = None,
        now: float | None = None,
    ) -> int:
        """If ``event`` is a standalone ``@other`` message, cancel pending un-sent candidates."""
        if not is_standalone_at_other_message(event, bot_self_id=bot_self_id):
            return 0
        resolved_speaker = _normalize_id(speaker_id) or _extract_event_sender_id(event)
        return self.cancel_for_delayed_at_other(group_key, resolved_speaker, now=now)


@dataclass(frozen=True)
class GroupMuteCommand:
    action: str  # "mute" | "unmute" | "status" | "invalid"
    minutes: int | None = None
    error: str = ""


def parse_group_mute_command(text: Any) -> GroupMuteCommand | None:
    """Parse explicit leading-slash temporary group mute commands ONLY.

    Zero natural-language matching: returns ``None`` unless the trimmed text
    begins with an exact slash command token:
    - ``/group_mute [minutes]``
    - ``/group_unmute``
    - ``/group_mute_status``
    """
    if type(text) is not str:
        return None
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    parts = stripped.split()
    head = parts[0].casefold()
    if head == "/group_unmute" and len(parts) == 1:
        return GroupMuteCommand(action="unmute")
    if head == "/group_mute_status" and len(parts) == 1:
        return GroupMuteCommand(action="status")
    if head == "/group_mute":
        if len(parts) == 1:
            return GroupMuteCommand(action="mute", minutes=DEFAULT_GROUP_MUTE_MINUTES)
        if len(parts) == 2:
            raw_minutes = parts[1]
            if raw_minutes.isascii() and raw_minutes.isdecimal():
                minutes = int(raw_minutes)
                if MIN_GROUP_MUTE_MINUTES <= minutes <= MAX_GROUP_MUTE_MINUTES:
                    return GroupMuteCommand(action="mute", minutes=minutes)
            return GroupMuteCommand(
                action="invalid",
                error=f"静默时长需为 {MIN_GROUP_MUTE_MINUTES}–{MAX_GROUP_MUTE_MINUTES} 之间的整数分钟。",
            )
        return GroupMuteCommand(
            action="invalid",
            error=f"用法：/group_mute [分钟数，{MIN_GROUP_MUTE_MINUTES}-{MAX_GROUP_MUTE_MINUTES}]",
        )
    return None


@dataclass(frozen=True)
class GroupMuteRecord:
    group_key: str
    muted_at: datetime
    until: datetime
    minutes: int
    reason: str = ""
    source: str = "tool"
    actor_id: str = ""

    def remaining_seconds(self, *, now: datetime | None = None) -> int:
        current = _utc_now(now)
        delta = (self.until - current).total_seconds()
        return max(0, int(delta))


class GroupTemporaryMuteRegistry:
    """Structured temporary group mute store (tool / slash command / host API)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, GroupMuteRecord] = {}

    def set_mute(
        self,
        group_key: str,
        *,
        minutes: int,
        now: datetime | None = None,
        reason: str = "",
        source: str = "tool",
        actor_id: str = "",
    ) -> GroupMuteRecord:
        key = _normalize_id(group_key)
        if not key:
            raise ValueError("group_key is required for temporary group mute")
        if isinstance(minutes, bool) or type(minutes) is not int:
            raise ValueError("minutes must be an integer")
        if not (MIN_GROUP_MUTE_MINUTES <= minutes <= MAX_GROUP_MUTE_MINUTES):
            raise ValueError(
                f"minutes must be between {MIN_GROUP_MUTE_MINUTES} and {MAX_GROUP_MUTE_MINUTES}"
            )
        current = _utc_now(now)
        until = current + timedelta(minutes=minutes)
        clean_reason = " ".join(str(reason or "").split())[:200]
        record = GroupMuteRecord(
            group_key=key,
            muted_at=current,
            until=until,
            minutes=minutes,
            reason=clean_reason,
            source=_normalize_id(source) or "tool",
            actor_id=_normalize_id(actor_id),
        )
        with self._lock:
            self._records[key] = record
        return record

    def clear_mute(self, group_key: str) -> bool:
        key = _normalize_id(group_key)
        if not key:
            return False
        with self._lock:
            return self._records.pop(key, None) is not None

    def get_mute(self, group_key: str, *, now: datetime | None = None) -> GroupMuteRecord | None:
        key = _normalize_id(group_key)
        if not key:
            return None
        current = _utc_now(now)
        with self._lock:
            record = self._records.get(key)
            if record is None:
                return None
            if current >= record.until:
                self._records.pop(key, None)
                return None
            return record

    def is_muted(self, group_key: str, *, now: datetime | None = None) -> bool:
        return self.get_mute(group_key, now=now) is not None

    def remaining_seconds(self, group_key: str, *, now: datetime | None = None) -> int:
        record = self.get_mute(group_key, now=now)
        return record.remaining_seconds(now=now) if record is not None else 0

    def active_mutes(self, *, now: datetime | None = None) -> dict[str, GroupMuteRecord]:
        current = _utc_now(now)
        with self._lock:
            expired = [key for key, rec in self._records.items() if current >= rec.until]
            for key in expired:
                self._records.pop(key, None)
            return dict(self._records)

    def clear_all(self) -> None:
        with self._lock:
            self._records.clear()


_MUTE_REGISTRIES_LOCK = threading.Lock()
_MUTE_REGISTRIES: weakref.WeakKeyDictionary[Any, GroupTemporaryMuteRegistry] = weakref.WeakKeyDictionary()
_TRACKERS_LOCK = threading.Lock()
_TRACKERS: weakref.WeakKeyDictionary[Any, GroupDelayedAtOtherTracker] = weakref.WeakKeyDictionary()


def group_mute_registry_for(owner: Any) -> GroupTemporaryMuteRegistry:
    """Return the shared ``GroupTemporaryMuteRegistry`` bound to ``owner`` (e.g. application)."""
    if owner is None:
        return GroupTemporaryMuteRegistry()
    direct = getattr(owner, "_group_temporary_mute_registry", None)
    if isinstance(direct, GroupTemporaryMuteRegistry):
        return direct
    with _MUTE_REGISTRIES_LOCK:
        existing = _MUTE_REGISTRIES.get(owner)
        if existing is not None:
            return existing
        registry = GroupTemporaryMuteRegistry()
        try:
            _MUTE_REGISTRIES[owner] = registry
        except TypeError:
            pass
        try:
            setattr(owner, "_group_temporary_mute_registry", registry)
        except Exception:
            pass
        return registry


def delayed_at_other_tracker_for(owner: Any) -> GroupDelayedAtOtherTracker:
    """Return the shared ``GroupDelayedAtOtherTracker`` bound to ``owner``."""
    if owner is None:
        return GroupDelayedAtOtherTracker()
    direct = getattr(owner, "_group_delayed_at_other_tracker", None)
    if isinstance(direct, GroupDelayedAtOtherTracker):
        return direct
    with _TRACKERS_LOCK:
        existing = _TRACKERS.get(owner)
        if existing is not None:
            return existing
        tracker = GroupDelayedAtOtherTracker()
        try:
            _TRACKERS[owner] = tracker
        except TypeError:
            pass
        try:
            setattr(owner, "_group_delayed_at_other_tracker", tracker)
        except Exception:
            pass
        return tracker
