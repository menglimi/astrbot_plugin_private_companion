"""Neutral CEP v1 Unified Turn Semantic Bus (`turn.semantics_resolved`).

Resolves turn semantics ONCE per turn on the host and publishes a neutral
``turn_semantics.v1`` snapshot so companion plugins (core, memory, map, etc.)
consume one shared truth with zero duplicate parsing and zero hardcoded plugin
identifiers.

Works seamlessly in both modes:
- **CEP v1 active**: bridges automatically to ``CompanionExtensionBus`` attached
  on ``host_context`` (``emit_event_nowait("turn.semantics_resolved", payload)``).
- **Standalone (no CEP v1 installed)**: operates through its own lightweight
  in-process LRU snapshot cache and subscriber registry with zero external deps.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Mapping
from copy import deepcopy
import inspect
import logging
import threading
import time
from typing import Any
from uuid import uuid4

from companion_v2.decision.turn_intent_bundle import TurnIntentBundle, coerce_turn_intent_bundle


logger = logging.getLogger(__name__)

TURN_SEMANTICS_SCHEMA = "turn_semantics.v1"
TURN_SEMANTICS_TOPIC = "turn.semantics_resolved"
TURN_SEMANTICS_BUS_ATTRIBUTE = "_private_companion_turn_semantics_bus"
CEP_EXTENSION_BUS_ATTRIBUTE = "_private_companion_extension_bus"
DEFAULT_MAX_CACHED_TURNS = 256


def build_turn_semantics_payload(
    bundle: TurnIntentBundle | Mapping[str, Any] | None,
    *,
    turn_id: str,
    scope_kind: str = "private",
    source: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a strictly neutral ``turn_semantics.v1`` JSON dictionary."""
    resolved_bundle = coerce_turn_intent_bundle(bundle)
    raw_map = bundle if isinstance(bundle, Mapping) else {}
    resolved_turn_id = str(turn_id or "").strip()
    if resolved_bundle is not None:
        resolved_source = str(source or resolved_bundle.source or "fallback")
        resolved_scope = str(resolved_bundle.scope_kind or scope_kind or "private")
        temporal_scope = str(
            getattr(resolved_bundle, "temporal_recall_scope", None)
            or raw_map.get("temporal_recall_scope")
            or "none"
        )
        payload: dict[str, Any] = {
            "schema": TURN_SEMANTICS_SCHEMA,
            "turn_id": resolved_turn_id,
            "scope_kind": resolved_scope,
            "source": resolved_source,
            "turn_tone": resolved_bundle.turn_tone,
            "turn_posture": resolved_bundle.turn_posture,
            "media_request": resolved_bundle.media_request,
            "memory_recall_need": resolved_bundle.memory_recall_need,
            "temporal_recall_scope": temporal_scope,
            "memory_query_focus": resolved_bundle.memory_query_focus or "none",
            "affect_interaction_cue": resolved_bundle.affect_interaction_cue or "neutral",
            "sticker_pref_signal": resolved_bundle.sticker_pref_signal or "none",
            "voice_lang": resolved_bundle.voice_lang,
            "wake_urgency": resolved_bundle.wake_urgency,
            "private_closing_intent": resolved_bundle.private_closing_intent,
            "group_mood": resolved_bundle.group_mood,
            "host_tool_hint": resolved_bundle.host_tool_hint,
            "active_extension_control": resolved_bundle.active_extension_control,
            "evaluated_heads": list(resolved_bundle.evaluated_heads),
            "resolved_at": time.time(),
        }
    else:
        payload = {
            "schema": TURN_SEMANTICS_SCHEMA,
            "turn_id": resolved_turn_id,
            "scope_kind": str(scope_kind or "private"),
            "source": str(source or "fallback"),
            "turn_tone": "neutral",
            "turn_posture": "casual",
            "media_request": "none",
            "memory_recall_need": "light",
            "temporal_recall_scope": str(raw_map.get("temporal_recall_scope") or "none"),
            "memory_query_focus": str(raw_map.get("memory_query_focus") or "none"),
            "affect_interaction_cue": str(raw_map.get("affect_interaction_cue") or "neutral"),
            "sticker_pref_signal": str(raw_map.get("sticker_pref_signal") or "none"),
            "voice_lang": None,
            "wake_urgency": None,
            "private_closing_intent": None,
            "group_mood": None,
            "host_tool_hint": None,
            "active_extension_control": None,
            "evaluated_heads": [],
            "resolved_at": time.time(),
        }
    if isinstance(extra, Mapping):
        for key, value in extra.items():
            if key not in payload and isinstance(key, str) and key and not key.startswith("_"):
                payload[key] = value
    return payload


class TurnSemanticsBus:
    """Per-turn semantic snapshot cache + neutral ``turn.semantics_resolved`` broadcaster."""

    def __init__(
        self,
        host_context: Any = None,
        *,
        max_entries: int = DEFAULT_MAX_CACHED_TURNS,
        install: bool = True,
    ) -> None:
        self.host_context = host_context
        self._max_entries = max(16, int(max_entries))
        self._lock = threading.RLock()
        self._turns: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._subscribers: dict[str, tuple[str, Callable[[dict[str, Any]], Any]]] = {}
        self._background_tasks: set[asyncio.Task] = set()
        self._closed = False
        if install and host_context is not None:
            try:
                setattr(host_context, TURN_SEMANTICS_BUS_ATTRIBUTE, self)
            except Exception:
                pass

    def _cep_extension_bus(self) -> Any:
        if self.host_context is None:
            return None
        bus = getattr(self.host_context, CEP_EXTENSION_BUS_ATTRIBUTE, None)
        if bus is None:
            return None
        is_live = getattr(bus, "is_live", None)
        if callable(is_live):
            try:
                if not is_live():
                    return None
            except Exception:
                return None
        return bus

    def subscribe(
        self,
        callback: Callable[[dict[str, Any]], Any],
        *,
        subscriber_id: str | None = None,
    ) -> str:
        """Subscribe to ``turn.semantics_resolved`` events (works with or without CEP v1)."""
        if not callable(callback):
            raise ValueError("turn semantics subscriber callback must be callable")
        token = f"tsub-{uuid4().hex}"
        sub_id = str(subscriber_id or token).strip() or token
        with self._lock:
            self._subscribers[token] = (sub_id, callback)
        return token

    def unsubscribe(self, token: str) -> bool:
        with self._lock:
            return self._subscribers.pop(str(token or ""), None) is not None

    def get_turn_semantics(self, turn_id: str) -> dict[str, Any] | None:
        """Return an immutable copy of the resolved ``turn_semantics.v1`` snapshot, or ``None``."""
        key = str(turn_id or "").strip()
        if not key:
            return None
        with self._lock:
            cached = self._turns.get(key)
            if cached is None:
                return None
            self._turns.move_to_end(key)
            return deepcopy(cached)

    def publish(
        self,
        turn_id: str,
        payload: Mapping[str, Any],
        *,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Store and broadcast a turn's semantic snapshot at most once per ``turn_id``."""
        key = str(turn_id or payload.get("turn_id") or "").strip()
        snapshot = deepcopy(dict(payload))
        snapshot.setdefault("schema", TURN_SEMANTICS_SCHEMA)
        if key:
            snapshot["turn_id"] = key

        with self._lock:
            if self._closed:
                return snapshot
            if key and not overwrite and key in self._turns:
                self._turns.move_to_end(key)
                return deepcopy(self._turns[key])
            if key:
                self._turns[key] = deepcopy(snapshot)
                self._turns.move_to_end(key)
                while len(self._turns) > self._max_entries:
                    self._turns.popitem(last=False)
            subscribers = list(self._subscribers.values())

        # Deliver to local standalone subscribers safely without blocking the turn.
        for sub_id, callback in subscribers:
            try:
                res = callback(deepcopy(snapshot))
                if inspect.isawaitable(res):
                    try:
                        loop = asyncio.get_running_loop()
                        task = loop.create_task(res, name=f"companion-v2:turn-semantics:{sub_id}")
                        self._background_tasks.add(task)

                        def _reap(done: asyncio.Task, sid: str = sub_id) -> None:
                            self._background_tasks.discard(done)
                            if done.cancelled():
                                return
                            exc = done.exception()
                            if exc is not None:
                                logger.debug(
                                    "[CompanionV2] turn.semantics_resolved async subscriber=%s failed: %s",
                                    sid,
                                    type(exc).__name__,
                                )

                        task.add_done_callback(_reap)
                    except RuntimeError:
                        if inspect.iscoroutine(res):
                            res.close()
            except Exception as exc:
                logger.debug(
                    "[CompanionV2] turn.semantics_resolved subscriber=%s failed: %s",
                    sub_id,
                    type(exc).__name__,
                )

        # Transparently bridge into CEP v1 CompanionExtensionBus when installed and live.
        cep_bus = self._cep_extension_bus()
        if cep_bus is not None:
            emit_nowait = getattr(cep_bus, "emit_event_nowait", None)
            if callable(emit_nowait):
                try:
                    emit_nowait(TURN_SEMANTICS_TOPIC, deepcopy(snapshot))
                except Exception as exc:
                    logger.debug(
                        "[CompanionV2] CEP turn.semantics_resolved bridge emit failed: %s",
                        type(exc).__name__,
                    )
        return snapshot

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._turns.clear()
            self._subscribers.clear()
        for task in tuple(self._background_tasks):
            if not task.done():
                task.cancel()
        self._background_tasks.clear()
        if self.host_context is not None and getattr(self.host_context, TURN_SEMANTICS_BUS_ATTRIBUTE, None) is self:
            try:
                delattr(self.host_context, TURN_SEMANTICS_BUS_ATTRIBUTE)
            except Exception:
                pass


_PROCESS_DEFAULT_BUS = TurnSemanticsBus(host_context=None, install=False)


def turn_semantics_bus_for(host_context: Any = None) -> TurnSemanticsBus:
    """Return the active ``TurnSemanticsBus`` for ``host_context``, or the process default."""
    if host_context is not None:
        existing = getattr(host_context, TURN_SEMANTICS_BUS_ATTRIBUTE, None)
        if isinstance(existing, TurnSemanticsBus) and not existing._closed:
            return existing
        return TurnSemanticsBus(host_context, install=True)
    return _PROCESS_DEFAULT_BUS


def get_turn_semantics(turn_id: str, *, host_context: Any = None) -> dict[str, Any] | None:
    """Convenience reader for ``turn_semantics.v1`` by ``turn_id`` (with or without CEP)."""
    if host_context is not None:
        existing = getattr(host_context, TURN_SEMANTICS_BUS_ATTRIBUTE, None)
        if isinstance(existing, TurnSemanticsBus):
            found = existing.get_turn_semantics(turn_id)
            if found is not None:
                return found
    return _PROCESS_DEFAULT_BUS.get_turn_semantics(turn_id)


def publish_turn_semantics(
    turn_id: str,
    bundle: TurnIntentBundle | Mapping[str, Any] | None,
    *,
    host_context: Any = None,
    scope_kind: str = "private",
    source: str | None = None,
    extra: Mapping[str, Any] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Build and publish ``turn_semantics.v1`` once per turn."""
    payload = build_turn_semantics_payload(
        bundle,
        turn_id=turn_id,
        scope_kind=scope_kind,
        source=source,
        extra=extra,
    )
    bus = turn_semantics_bus_for(host_context)
    return bus.publish(turn_id, payload, overwrite=overwrite)


__all__ = [
    "CEP_EXTENSION_BUS_ATTRIBUTE",
    "DEFAULT_MAX_CACHED_TURNS",
    "TURN_SEMANTICS_BUS_ATTRIBUTE",
    "TURN_SEMANTICS_SCHEMA",
    "TURN_SEMANTICS_TOPIC",
    "TurnSemanticsBus",
    "build_turn_semantics_payload",
    "get_turn_semantics",
    "publish_turn_semantics",
    "turn_semantics_bus_for",
]
