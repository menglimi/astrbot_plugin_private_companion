"""Pure-domain CEP v2.5 standardized activity event bus and companion consumer hook.

ZERO ``astrbot`` or ``astrbot_host`` imports. Pure Python stdlib only.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import inspect
import logging
import math
import threading
import time
from typing import Any
from uuid import uuid4

from .contracts import redact_mapping, sanitize_text

logger = logging.getLogger(__name__)

ACTIVITY_INTERACTION_TOPIC = "activity.interaction"
ACTIVITY_EVENT_SCHEMA_VERSION = "cep.activity.v2.5"

ALLOWED_ACTIVITY_PHASES: tuple[str, ...] = ("start", "update", "end")
_ALLOWED_PHASE_SET = frozenset(ALLOWED_ACTIVITY_PHASES)

ALLOWED_ACTIVITY_DOMAINS: tuple[str, ...] = ("game", "video", "map", "music", "custom")
_ALLOWED_DOMAIN_SET = frozenset(ALLOWED_ACTIVITY_DOMAINS)

DEFAULT_ACTIVITY_TTL_SECONDS = 300.0
MIN_ACTIVITY_TTL_SECONDS = 10.0
MAX_ACTIVITY_TTL_SECONDS = 86400.0
DEFAULT_SUBSCRIBER_TIMEOUT_SECONDS = 2.0


def _iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()


def _clamp_ttl(raw: Any) -> float:
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_ACTIVITY_TTL_SECONDS
    if not math.isfinite(val):
        return DEFAULT_ACTIVITY_TTL_SECONDS
    return max(MIN_ACTIVITY_TTL_SECONDS, min(MAX_ACTIVITY_TTL_SECONDS, val))


@dataclass(frozen=True)
class ActivityInteractionEvent:
    """Typed, pure-JSON ``activity.interaction`` event emitted by any extension."""

    extension_id: str
    domain: str
    phase: str
    session_id: str
    user_id: str = ""
    role_id: str = ""
    window_id: str = ""
    activity_label: str = ""
    summary: str = ""
    revision: int = 0
    ttl_seconds: float = DEFAULT_ACTIVITY_TTL_SECONDS
    metadata: dict[str, Any] = field(default_factory=dict)
    result: dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: f"act-{uuid4().hex[:16]}")
    occurred_at: float = field(default_factory=time.time)
    topic: str = ACTIVITY_INTERACTION_TOPIC
    schema_version: str = ACTIVITY_EVENT_SCHEMA_VERSION

    @classmethod
    def from_raw(
        cls,
        raw: ActivityInteractionEvent | Mapping[str, Any],
    ) -> ActivityInteractionEvent:
        """Validate & sanitize an event payload; unknown optional keys are safely ignored."""
        if isinstance(raw, cls):
            raw_map: Mapping[str, Any] = {
                "extension_id": raw.extension_id,
                "domain": raw.domain,
                "phase": raw.phase,
                "session_id": raw.session_id,
                "user_id": raw.user_id,
                "role_id": raw.role_id,
                "window_id": raw.window_id,
                "activity_label": raw.activity_label,
                "summary": raw.summary,
                "revision": raw.revision,
                "ttl_seconds": raw.ttl_seconds,
                "metadata": raw.metadata,
                "result": raw.result,
                "event_id": raw.event_id,
                "occurred_at": raw.occurred_at,
                "topic": raw.topic,
                "schema_version": raw.schema_version,
            }
        elif isinstance(raw, Mapping):
            raw_map = raw
        else:
            raise ValueError("activity event must be an ActivityInteractionEvent or mapping")

        ext_id = sanitize_text(str(raw_map.get("extension_id") or raw_map.get("extension") or ""), 120)
        if not ext_id:
            raise ValueError("activity event requires non-empty extension_id")

        raw_domain = str(raw_map.get("domain") or "").strip().lower()
        if raw_domain not in _ALLOWED_DOMAIN_SET:
            raise ValueError(
                f"invalid activity domain '{raw_domain}'; expected one of {', '.join(ALLOWED_ACTIVITY_DOMAINS)}"
            )

        raw_phase = str(raw_map.get("phase") or "").strip().lower()
        if raw_phase not in _ALLOWED_PHASE_SET:
            raise ValueError(
                f"invalid activity phase '{raw_phase}'; expected one of {', '.join(ALLOWED_ACTIVITY_PHASES)}"
            )

        session_id = sanitize_text(str(raw_map.get("session_id") or ""), 120)
        if not session_id:
            raise ValueError("activity event requires non-empty session_id")

        try:
            rev = max(0, int(raw_map.get("revision", 0)))
        except (TypeError, ValueError):
            rev = 0

        raw_ts = raw_map.get("occurred_at")
        if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) and math.isfinite(float(raw_ts)):
            occurred_at = float(raw_ts)
        else:
            occurred_at = time.time()

        raw_meta = raw_map.get("metadata")
        clean_meta = redact_mapping(raw_meta) if isinstance(raw_meta, Mapping) else {}
        if not isinstance(clean_meta, dict):
            clean_meta = {}

        raw_result = raw_map.get("result")
        clean_result = redact_mapping(raw_result) if isinstance(raw_result, Mapping) else {}
        if not isinstance(clean_result, dict):
            clean_result = {}

        event_id = sanitize_text(str(raw_map.get("event_id") or ""), 80) or f"act-{uuid4().hex[:16]}"
        topic = sanitize_text(str(raw_map.get("topic") or ACTIVITY_INTERACTION_TOPIC), 80) or ACTIVITY_INTERACTION_TOPIC
        schema_ver = (
            sanitize_text(str(raw_map.get("schema_version") or ACTIVITY_EVENT_SCHEMA_VERSION), 48)
            or ACTIVITY_EVENT_SCHEMA_VERSION
        )

        return cls(
            extension_id=ext_id,
            domain=raw_domain,
            phase=raw_phase,
            session_id=session_id,
            user_id=sanitize_text(str(raw_map.get("user_id") or ""), 120),
            role_id=sanitize_text(str(raw_map.get("role_id") or ""), 120),
            window_id=sanitize_text(str(raw_map.get("window_id") or ""), 160),
            activity_label=sanitize_text(str(raw_map.get("activity_label") or ""), 80),
            summary=sanitize_text(str(raw_map.get("summary") or ""), 240),
            revision=rev,
            ttl_seconds=_clamp_ttl(raw_map.get("ttl_seconds", DEFAULT_ACTIVITY_TTL_SECONDS)),
            metadata=clean_meta,
            result=clean_result,
            event_id=event_id,
            occurred_at=occurred_at,
            topic=topic,
            schema_version=schema_ver,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "topic": self.topic,
            "event_id": self.event_id,
            "extension_id": self.extension_id,
            "domain": self.domain,
            "phase": self.phase,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "role_id": self.role_id,
            "window_id": self.window_id,
            "activity_label": self.activity_label,
            "summary": self.summary,
            "revision": self.revision,
            "ttl_seconds": self.ttl_seconds,
            "active": self.phase != "end",
            "co_present": self.phase != "end",
            "metadata": deepcopy(self.metadata),
            "result": deepcopy(self.result),
            "occurred_at": self.occurred_at,
            "occurred_at_iso": _iso_utc(self.occurred_at),
        }


@dataclass(frozen=True)
class _ActivitySubscriber:
    token: str
    extension_id: str
    topic: str
    domains: frozenset[str] | None
    phases: frozenset[str] | None
    callback: Callable[..., Any]
    subscriber_id: str


@dataclass(frozen=True)
class _ActiveActivityState:
    extension_id: str
    domain: str
    session_id: str
    user_id: str
    role_id: str
    window_id: str
    activity_label: str
    summary: str
    revision: int
    started_at: float
    updated_at: float
    expires_at: float
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "extension_id": self.extension_id,
            "domain": self.domain,
            "session_id": self.session_id,
            "user_id": self.user_id,
            "role_id": self.role_id,
            "window_id": self.window_id,
            "activity_label": self.activity_label,
            "summary": self.summary,
            "revision": self.revision,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "expires_at": self.expires_at,
            "metadata": deepcopy(self.metadata),
        }


@dataclass(frozen=True)
class CompanionActivityConsumer:
    """Lightweight companion-side consumer hooks attached to ``ActivityEventBus``."""

    on_state_change: Callable[[str, dict[str, Any]], Any] | None = None
    on_afterglow: Callable[[dict[str, Any]], Any] | None = None
    on_expired: Callable[[dict[str, Any]], Any] | None = None


def _call_subscriber_sync(
    callback: Callable[..., Any],
    payload: dict[str, Any],
    timeout: float,
    *,
    pending_tasks: set[asyncio.Task[Any]] | None = None,
    subscriber_id: str = "",
) -> Any:
    res = callback(payload)
    if inspect.isawaitable(res):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(asyncio.wait_for(res, timeout=timeout))

        async def _run_guarded() -> None:
            try:
                await asyncio.wait_for(res, timeout=timeout)
            except Exception as exc:
                logger.warning(
                    "[CEP v2.5] async activity subscriber '%s' failed: %s",
                    subscriber_id or "subscriber",
                    type(exc).__name__,
                )

        task = loop.create_task(_run_guarded())
        if pending_tasks is not None:
            pending_tasks.add(task)
            task.add_done_callback(pending_tasks.discard)
        return task
    return res


async def _call_subscriber_async(callback: Callable[..., Any], payload: dict[str, Any], timeout: float) -> Any:
    is_coro_fn = inspect.iscoroutinefunction(callback) or inspect.iscoroutinefunction(getattr(callback, "__call__", None))
    if is_coro_fn:
        return await asyncio.wait_for(callback(payload), timeout=timeout)
    res = await asyncio.wait_for(asyncio.to_thread(callback, payload), timeout=timeout)
    if inspect.isawaitable(res):
        return await asyncio.wait_for(res, timeout=timeout)
    return res


class ActivityEventBus:
    """Thread-safe pure-domain bus for ``activity.interaction`` lifecycle events."""

    def __init__(
        self,
        *,
        host_active: Callable[[], bool] = lambda: True,
        subscriber_timeout_seconds: float = DEFAULT_SUBSCRIBER_TIMEOUT_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._host_active = host_active
        self._timeout = max(0.1, float(subscriber_timeout_seconds))
        self._clock = clock if callable(clock) else time.time
        self._closed = False
        self._subscribers: dict[str, _ActivitySubscriber] = {}
        # Keyed by (extension_id, domain, session_id, conversation)
        self._active_states: dict[tuple[str, str, str, tuple[str, ...]], _ActiveActivityState] = {}
        self._consumer: CompanionActivityConsumer | None = None
        self._pending_tasks: set[asyncio.Task[Any]] = set()

    def _invoke_consumer_hook(self, callback: Callable[..., Any], *args: Any, label: str) -> None:
        """Invoke a sync or async consumer hook cleanly without dropping awaitables."""
        try:
            res = callback(*args)
            if not inspect.isawaitable(res):
                return
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                asyncio.run(asyncio.wait_for(res, timeout=self._timeout))
                return

            async def _run_guarded() -> None:
                try:
                    await asyncio.wait_for(res, timeout=self._timeout)
                except Exception:
                    logger.debug("[CEP v2.5] async consumer %s hook failed", label)

            task = loop.create_task(_run_guarded())
            self._pending_tasks.add(task)
            task.add_done_callback(self._pending_tasks.discard)
        except Exception:
            logger.debug("[CEP v2.5] consumer %s hook failed", label)

    @property
    def closed(self) -> bool:
        return self._closed

    def _is_live(self) -> bool:
        if self._closed:
            return False
        try:
            return bool(self._host_active())
        except Exception:
            return False

    def attach_companion_consumer(
        self,
        *,
        on_state_change: Callable[[str, dict[str, Any]], Any] | None = None,
        on_afterglow: Callable[[dict[str, Any]], Any] | None = None,
        on_expired: Callable[[dict[str, Any]], Any] | None = None,
    ) -> CompanionActivityConsumer:
        """Attach lightweight companion-side cleanup & optional afterglow consumer hooks."""
        consumer = CompanionActivityConsumer(
            on_state_change=on_state_change,
            on_afterglow=on_afterglow,
            on_expired=on_expired,
        )
        with self._lock:
            self._consumer = consumer
        return consumer

    def detach_companion_consumer(self) -> None:
        with self._lock:
            self._consumer = None

    def subscribe(
        self,
        callback: Callable[[dict[str, Any]], Any],
        *,
        extension_id: str = "",
        topic: str = ACTIVITY_INTERACTION_TOPIC,
        domains: Iterable[str] | None = None,
        phases: Iterable[str] | None = None,
        subscriber_id: str = "",
    ) -> str:
        """Subscribe to standardized ``activity.interaction`` events."""
        if not callable(callback):
            raise ValueError("subscriber callback must be callable")
        if not self._is_live():
            raise ValueError("activity event bus is closed")

        clean_topic = sanitize_text(str(topic or ACTIVITY_INTERACTION_TOPIC), 80) or ACTIVITY_INTERACTION_TOPIC
        clean_ext = sanitize_text(str(extension_id or ""), 120)

        domain_filter: frozenset[str] | None = None
        if domains is not None:
            raw_doms = (domains,) if isinstance(domains, str) else tuple(domains)
            cleaned_doms = {str(d).strip().lower() for d in raw_doms if isinstance(d, str) and d.strip()}
            invalid = cleaned_doms - _ALLOWED_DOMAIN_SET
            if invalid:
                raise ValueError(f"unsupported activity domains: {sorted(invalid)}")
            domain_filter = frozenset(cleaned_doms) if cleaned_doms else None

        phase_filter: frozenset[str] | None = None
        if phases is not None:
            raw_phases = (phases,) if isinstance(phases, str) else tuple(phases)
            cleaned_phases = {str(p).strip().lower() for p in raw_phases if isinstance(p, str) and p.strip()}
            invalid = cleaned_phases - _ALLOWED_PHASE_SET
            if invalid:
                raise ValueError(f"unsupported activity phases: {sorted(invalid)}")
            phase_filter = frozenset(cleaned_phases) if cleaned_phases else None

        token = f"actsub:{uuid4().hex}"
        sub = _ActivitySubscriber(
            token=token,
            extension_id=clean_ext,
            topic=clean_topic,
            domains=domain_filter,
            phases=phase_filter,
            callback=callback,
            subscriber_id=sanitize_text(subscriber_id, 80) or clean_ext or token,
        )
        with self._lock:
            if not self._is_live():
                raise ValueError("activity event bus is closed")
            self._subscribers[token] = sub
        return token

    def unsubscribe(self, token: str) -> bool:
        if not isinstance(token, str) or not token.strip():
            return False
        with self._lock:
            return self._subscribers.pop(token.strip(), None) is not None

    def unsubscribe_extension(self, extension_id: str) -> int:
        """Remove all subscriptions AND clear active activity states owned by ``extension_id``."""
        if not isinstance(extension_id, str) or not extension_id.strip():
            return 0
        clean_id = extension_id.strip()
        removed_subs = 0
        removed_states: list[dict[str, Any]] = []
        consumer: CompanionActivityConsumer | None = None
        with self._lock:
            for tok, sub in tuple(self._subscribers.items()):
                if sub.extension_id == clean_id:
                    self._subscribers.pop(tok, None)
                    removed_subs += 1
            for state_key in tuple(self._active_states.keys()):
                if state_key[0] == clean_id:
                    state = self._active_states.pop(state_key)
                    removed_states.append(state.to_dict())
            consumer = self._consumer

        if consumer is not None and consumer.on_state_change is not None:
            for state_dict in removed_states:
                self._invoke_consumer_hook(
                    consumer.on_state_change,
                    "unregistered",
                    state_dict,
                    label="on_state_change",
                )
        return removed_subs

    def prune_expired(self, now: float | None = None) -> list[dict[str, Any]]:
        """Auto-cleanup expired active activity states and notify the companion consumer."""
        now_ts = float(now if now is not None else self._clock())
        expired: list[dict[str, Any]] = []
        consumer: CompanionActivityConsumer | None = None
        with self._lock:
            for key, state in tuple(self._active_states.items()):
                if state.expires_at <= now_ts:
                    self._active_states.pop(key, None)
                    expired.append(state.to_dict())
            consumer = self._consumer

        if expired and consumer is not None:
            for state_dict in expired:
                if consumer.on_expired is not None:
                    self._invoke_consumer_hook(
                        consumer.on_expired,
                        state_dict,
                        label="on_expired",
                    )
                if consumer.on_state_change is not None:
                    self._invoke_consumer_hook(
                        consumer.on_state_change,
                        "expired",
                        state_dict,
                        label="on_state_change",
                    )
        return expired

    def snapshot_active_activities(
        self,
        *,
        extension_id: str = "",
        domain: str = "",
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """Pure read-only snapshot of active sessions at ``now`` (never mutates or prunes)."""
        if self._closed:
            return []
        now_ts = float(now if now is not None else self._clock())
        ext_f = extension_id.strip()
        dom_f = domain.strip().lower()
        uid_f = user_id.strip()
        rid_f = role_id.strip()
        wid_f = window_id.strip()
        with self._lock:
            items = [
                state.to_dict()
                for state in self._active_states.values()
                if now_ts < state.expires_at
                and (not ext_f or state.extension_id == ext_f)
                and (not dom_f or state.domain == dom_f)
                and (not uid_f or state.user_id == uid_f)
                and (not rid_f or state.role_id == rid_f)
                and (not wid_f or state.window_id == wid_f)
            ]
        items.sort(key=lambda item: (-item["updated_at"], item["extension_id"], item["session_id"]))
        return items

    def list_active_activities(
        self,
        *,
        extension_id: str = "",
        domain: str = "",
        user_id: str = "",
        role_id: str = "",
        window_id: str = "",
        now: float | None = None,
    ) -> list[dict[str, Any]]:
        """List currently active (non-expired, non-ended) activity sessions."""
        if self._closed:
            return []
        self.prune_expired(now=now)
        ext_f = extension_id.strip()
        dom_f = domain.strip().lower()
        uid_f = user_id.strip()
        rid_f = role_id.strip()
        wid_f = window_id.strip()
        with self._lock:
            items = [
                state.to_dict()
                for state in self._active_states.values()
                if (not ext_f or state.extension_id == ext_f)
                and (not dom_f or state.domain == dom_f)
                and (not uid_f or state.user_id == uid_f)
                and (not rid_f or state.role_id == rid_f)
                and (not wid_f or state.window_id == wid_f)
            ]
        items.sort(key=lambda item: (-item["updated_at"], item["extension_id"], item["session_id"]))
        return items

    def _apply_event_state(
        self,
        event: ActivityInteractionEvent,
        *,
        now: float | None = None,
    ) -> tuple[list[_ActivitySubscriber], CompanionActivityConsumer | None, dict[str, Any] | None, dict[str, Any] | None]:
        """Update active session table & snapshot matching subscribers under lock."""
        host_now = float(now if now is not None else self._clock())
        # Prune and compute TTL strictly against host wall-clock time so untrusted caller
        # `occurred_at` values can never wipe sibling extensions or bypass MAX_ACTIVITY_TTL_SECONDS.
        self.prune_expired(now=host_now)
        clamped_ts = min(event.occurred_at, host_now + 300.0)
        bounded_ttl = max(MIN_ACTIVITY_TTL_SECONDS, min(MAX_ACTIVITY_TTL_SECONDS, float(event.ttl_seconds)))
        # A provider can reuse a session ID in different conversations. Windowless
        # providers identify their conversation by the user and role instead.
        target = (event.window_id,) if event.window_id else (event.user_id, event.role_id)
        state_key = (event.extension_id, event.domain, event.session_id, target)
        afterglow_payload: dict[str, Any] | None = None
        state_snapshot: dict[str, Any] | None = None

        with self._lock:
            if not self._is_live():
                return [], None, None, None
            if event.phase == "end":
                previous = self._active_states.pop(state_key, None)
                state_snapshot = previous.to_dict() if previous is not None else event.to_dict()
                label = event.activity_label or (previous.activity_label if previous is not None else "")
                summary = event.summary or (previous.summary if previous is not None else "")
                mood_cue = ""
                if isinstance(event.result, Mapping):
                    mood_cue = sanitize_text(str(event.result.get("mood_cue") or ""), 80)
                if label or summary or event.result:
                    afterglow_payload = {
                        "event_id": event.event_id,
                        "extension_id": event.extension_id,
                        "domain": event.domain,
                        "session_id": event.session_id,
                        "user_id": event.user_id or (previous.user_id if previous is not None else ""),
                        "role_id": event.role_id or (previous.role_id if previous is not None else ""),
                        "window_id": event.window_id or (previous.window_id if previous is not None else ""),
                        "activity_label": label,
                        "summary": summary or label,
                        "mood_cue": mood_cue,
                        "result": deepcopy(event.result),
                        "occurred_at": clamped_ts,
                    }
            else:
                previous = self._active_states.get(state_key)
                started_at = previous.started_at if previous is not None else clamped_ts
                state = _ActiveActivityState(
                    extension_id=event.extension_id,
                    domain=event.domain,
                    session_id=event.session_id,
                    user_id=event.user_id or (previous.user_id if previous is not None else ""),
                    role_id=event.role_id or (previous.role_id if previous is not None else ""),
                    window_id=event.window_id or (previous.window_id if previous is not None else ""),
                    activity_label=event.activity_label or (previous.activity_label if previous is not None else ""),
                    summary=event.summary or (previous.summary if previous is not None else ""),
                    revision=event.revision,
                    started_at=started_at,
                    updated_at=clamped_ts,
                    expires_at=host_now + bounded_ttl,
                    metadata=deepcopy(event.metadata),
                )
                if state_key not in self._active_states:
                    ext_keys = [
                        (st.updated_at, k)
                        for k, st in self._active_states.items()
                        if k[0] == event.extension_id
                    ]
                    if len(ext_keys) >= 64:
                        ext_keys.sort(key=lambda item: item[0])
                        for _, evict_k in ext_keys[: len(ext_keys) - 63]:
                            self._active_states.pop(evict_k, None)
                    if len(self._active_states) >= 512:
                        all_keys = sorted((st.updated_at, k) for k, st in self._active_states.items())
                        for _, evict_k in all_keys[: len(all_keys) - 511]:
                            self._active_states.pop(evict_k, None)
                self._active_states[state_key] = state
                state_snapshot = state.to_dict()

            matching = [
                sub
                for sub in self._subscribers.values()
                if sub.topic == event.topic
                and (sub.domains is None or event.domain in sub.domains)
                and (sub.phases is None or event.phase in sub.phases)
            ]
            consumer = self._consumer

        return matching, consumer, state_snapshot, afterglow_payload

    def publish(
        self,
        event: ActivityInteractionEvent | Mapping[str, Any] | None = None,
        *,
        now: float | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Synchronously publish an ``activity.interaction`` event to active subscribers."""
        if not self._is_live():
            return {
                "ok": False,
                "error": "activity_bus_closed",
                "delivered": 0,
                "failed": 0,
                "active_sessions": 0,
                "afterglow_dispatched": False,
            }
        ev = ActivityInteractionEvent.from_raw(event if event is not None else kwargs)
        matching, consumer, state_snapshot, afterglow_payload = self._apply_event_state(ev, now=now)
        payload = ev.to_dict()

        delivered = 0
        failed = 0
        for sub in matching:
            try:
                _call_subscriber_sync(
                    sub.callback,
                    deepcopy(payload),
                    self._timeout,
                    pending_tasks=self._pending_tasks,
                    subscriber_id=sub.subscriber_id,
                )
                delivered += 1
            except Exception as exc:
                failed += 1
                logger.warning(
                    "[CEP v2.5] activity subscriber '%s' failed: %s",
                    sub.subscriber_id,
                    type(exc).__name__,
                )

        afterglow_dispatched = False
        if consumer is not None:
            if consumer.on_state_change is not None and state_snapshot is not None:
                try:
                    _call_subscriber_sync(
                        lambda snap: consumer.on_state_change(ev.phase, snap),  # type: ignore[misc]
                        deepcopy(state_snapshot),
                        self._timeout,
                        pending_tasks=self._pending_tasks,
                        subscriber_id="consumer:on_state_change",
                    )
                except Exception:
                    logger.debug("[CEP v2.5] consumer on_state_change hook failed")
            if consumer.on_afterglow is not None and afterglow_payload is not None:
                try:
                    _call_subscriber_sync(
                        consumer.on_afterglow,
                        deepcopy(afterglow_payload),
                        self._timeout,
                        pending_tasks=self._pending_tasks,
                        subscriber_id="consumer:on_afterglow",
                    )
                    afterglow_dispatched = True
                except Exception:
                    logger.debug("[CEP v2.5] consumer on_afterglow hook failed")

        with self._lock:
            active_sessions = len(self._active_states)

        return {
            "ok": True,
            "event_id": ev.event_id,
            "topic": ev.topic,
            "phase": ev.phase,
            "domain": ev.domain,
            "delivered": delivered,
            "failed": failed,
            "active_sessions": active_sessions,
            "afterglow_dispatched": afterglow_dispatched,
        }

    async def apublish(
        self,
        event: ActivityInteractionEvent | Mapping[str, Any] | None = None,
        *,
        now: float | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Asynchronously publish an ``activity.interaction`` event to sync or async subscribers."""
        if not self._is_live():
            return {
                "ok": False,
                "error": "activity_bus_closed",
                "delivered": 0,
                "failed": 0,
                "active_sessions": 0,
                "afterglow_dispatched": False,
            }
        ev = ActivityInteractionEvent.from_raw(event if event is not None else kwargs)
        matching, consumer, state_snapshot, afterglow_payload = self._apply_event_state(ev, now=now)
        payload = ev.to_dict()

        delivered = 0
        failed = 0
        for sub in matching:
            try:
                await _call_subscriber_async(sub.callback, deepcopy(payload), self._timeout)
                delivered += 1
            except Exception as exc:
                failed += 1
                logger.warning(
                    "[CEP v2.5] async activity subscriber '%s' failed: %s",
                    sub.subscriber_id,
                    type(exc).__name__,
                )

        afterglow_dispatched = False
        if consumer is not None:
            if consumer.on_state_change is not None and state_snapshot is not None:
                try:
                    await _call_subscriber_async(
                        lambda snap: consumer.on_state_change(ev.phase, snap),  # type: ignore[misc]
                        deepcopy(state_snapshot),
                        self._timeout,
                    )
                except Exception:
                    logger.debug("[CEP v2.5] async consumer on_state_change hook failed")
            if consumer.on_afterglow is not None and afterglow_payload is not None:
                try:
                    await _call_subscriber_async(consumer.on_afterglow, deepcopy(afterglow_payload), self._timeout)
                    afterglow_dispatched = True
                except Exception:
                    logger.debug("[CEP v2.5] async consumer on_afterglow hook failed")

        with self._lock:
            active_sessions = len(self._active_states)

        return {
            "ok": True,
            "event_id": ev.event_id,
            "topic": ev.topic,
            "phase": ev.phase,
            "domain": ev.domain,
            "delivered": delivered,
            "failed": failed,
            "active_sessions": active_sessions,
            "afterglow_dispatched": afterglow_dispatched,
        }

    def subscriber_count(self, *, extension_id: str = "") -> int:
        clean_ext = extension_id.strip()
        with self._lock:
            if not clean_ext:
                return len(self._subscribers)
            return sum(1 for sub in self._subscribers.values() if sub.extension_id == clean_ext)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._subscribers.clear()
            self._active_states.clear()
            self._consumer = None
            pending = tuple(self._pending_tasks)
            self._pending_tasks.clear()
        for task in pending:
            try:
                if not task.done():
                    task.cancel()
            except Exception:
                pass
