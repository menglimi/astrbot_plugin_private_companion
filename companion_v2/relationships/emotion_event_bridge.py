"""PC-side unidirectional ``companion_emotion_event.v1`` event bridge.

Contract parity: matches the exact 30-field ``companion_emotion_event.v1`` schema
and SHA-256 contract fingerprint shared with external companion plugins.
All published events are redacted (zero raw user/assistant message text) and
strictly unidirectional (subscribers observe PC affect updates without mutating
or feeding loops back into PC's affect ledger).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
import re
import threading
from types import MappingProxyType
from typing import Any, Protocol


logger = logging.getLogger(__name__)

PC_PRODUCER_PLUGIN = "astrbot_plugin_private_companion"
EMOTION_EVENT_SCHEMA_VERSION = "companion_emotion_event.v1"
EMOTION_EVENT_TYPES = frozenset({
    "neutral", "hurt", "apology", "comfort", "praise", "comfort_need",
    "external_negative", "scar_touched", "warm_memory", "vulnerable_resonance",
    "play", "intimacy", "boundary",
})
EMOTION_EVENT_ORIGINS = frozenset({
    "interaction",
    "memory_recall",
    "system_condition",
    "summary_observation",
})
EMOTION_EVENT_STATUSES = frozenset({"observed", "revised", "applied", "ignored", "expired"})
EMOTION_EVENT_CONTRACT_FIELDS = (
    "schema_version", "event_id", "trace_id", "revision", "producer_plugin",
    "origin_kind", "platform", "bot_id", "scope", "session_id", "actor_ref",
    "target_ref", "quoted_target_ref", "event_type", "intensity", "confidence",
    "valence_hint", "arousal_hint", "vulnerability_hint", "source_rule",
    "occurred_at", "expires_at", "dedupe_key", "payload_hash", "privacy_level",
    "applied_interaction", "applied_energy_delta", "correction_of", "status",
    "reason_codes",
)
EMOTION_EVENT_CONTRACT_FINGERPRINT = hashlib.sha256(
    "|".join(EMOTION_EVENT_CONTRACT_FIELDS).encode("ascii")
).hexdigest()[:20]

# Structural mapping from existing AffectDynamics InteractionSignal.kind ->
# (event_type, valence_hint, arousal_hint, vulnerability_hint). Zero new wordlists.
SIGNAL_TO_EVENT_SPEC: Mapping[str, tuple[str, float, float, float]] = MappingProxyType({
    "neutral": ("neutral", 0.0, 0.1, 0.0),
    "relaxed": ("play", 0.4, 0.25, 0.05),
    "lively": ("play", 0.65, 0.7, 0.05),
    "warm": ("praise", 0.6, 0.4, 0.1),
    "close": ("intimacy", 0.7, 0.5, 0.15),
    "affectionate": ("intimacy", 0.85, 0.65, 0.15),
    "avoidant": ("boundary", -0.45, 0.35, 0.4),
    "hurt": ("hurt", -0.8, 0.75, 0.7),
    "apology": ("apology", 0.35, 0.35, 0.25),
    "comfort": ("comfort", 0.55, 0.3, 0.2),
    "apology_comfort": ("apology", 0.65, 0.4, 0.2),
})


def _text(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "").replace("\u3000", " ")).strip()
    return text[:limit]


def _number(value: Any, default: float, low: float, high: float) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return round(max(low, min(high, number)), 4)


def _integer(value: Any, default: int = 1) -> int:
    if isinstance(value, bool):
        return default
    try:
        return max(1, min(1_000_000, int(value)))
    except (TypeError, ValueError):
        return default


def _entity(value: Any) -> dict[str, str]:
    source = value if isinstance(value, Mapping) else {}
    return {
        "kind": _text(source.get("kind"), 24) or "unknown",
        "id": _text(source.get("id"), 160),
        "role": _text(source.get("role"), 40),
    }


def _timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat(timespec="seconds")
    text = _text(value, 48)
    if text:
        return text
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stable_hash(*parts: Any) -> str:
    raw = "|".join(_text(part, 500) for part in parts)
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def normalize_emotion_event(value: Any, *, producer_plugin: str = PC_PRODUCER_PLUGIN) -> dict[str, Any]:
    """Return a bounded JSON-safe ``companion_emotion_event.v1`` event without raw text."""
    source = dict(value) if isinstance(value, Mapping) else {}
    producer = _text(source.get("producer_plugin") or producer_plugin, 80) or PC_PRODUCER_PLUGIN
    origin = _text(source.get("origin_kind"), 40)
    if origin not in EMOTION_EVENT_ORIGINS:
        origin = "interaction"
    event_type = _text(source.get("event_type"), 48).lower()
    if event_type not in EMOTION_EVENT_TYPES:
        event_type = "neutral"
    status = _text(source.get("status"), 24).lower()
    if status not in EMOTION_EVENT_STATUSES:
        status = "observed"
    session_id = _text(source.get("session_id"), 220)
    dedupe_key = _text(source.get("dedupe_key"), 160)
    payload_hash = _text(source.get("payload_hash"), 80)
    if not payload_hash:
        payload_hash = _stable_hash(
            producer, origin, session_id, event_type, dedupe_key,
            source.get("message_fingerprint"), source.get("source_rule"),
        )
    event_id = _text(source.get("event_id"), 96)
    if not event_id:
        event_id = "emo_" + _stable_hash(producer, origin, session_id, event_type, dedupe_key, payload_hash)[:24]
    trace_id = _text(source.get("trace_id"), 96)
    if not trace_id:
        trace_id = "etr_" + _stable_hash(session_id, dedupe_key or event_id)[:24]
    reason_codes = source.get("reason_codes")
    if not isinstance(reason_codes, (list, tuple)):
        reason_codes = []
    clean_reasons: list[str] = []
    for item in reason_codes[:12]:
        reason = _text(item, 64)
        if reason and reason not in clean_reasons:
            clean_reasons.append(reason)
    return {
        "schema_version": EMOTION_EVENT_SCHEMA_VERSION,
        "event_id": event_id,
        "trace_id": trace_id,
        "revision": _integer(source.get("revision"), 1),
        "producer_plugin": producer,
        "origin_kind": origin,
        "platform": _text(source.get("platform"), 80),
        "bot_id": _text(source.get("bot_id"), 160),
        "scope": _text(source.get("scope"), 24) or "private",
        "session_id": session_id,
        "actor_ref": _entity(source.get("actor_ref")),
        "target_ref": _entity(source.get("target_ref")),
        "quoted_target_ref": _entity(source.get("quoted_target_ref")),
        "event_type": event_type,
        "intensity": _number(source.get("intensity"), 0.0, 0.0, 100.0),
        "confidence": _number(source.get("confidence"), 0.0, 0.0, 1.0),
        "valence_hint": _number(source.get("valence_hint"), 0.0, -1.0, 1.0),
        "arousal_hint": _number(source.get("arousal_hint"), 0.0, 0.0, 1.0),
        "vulnerability_hint": _number(source.get("vulnerability_hint"), 0.0, 0.0, 1.0),
        "source_rule": _text(source.get("source_rule"), 80),
        "occurred_at": _timestamp(source.get("occurred_at")),
        "expires_at": _text(source.get("expires_at"), 48),
        "dedupe_key": dedupe_key or payload_hash[:32],
        "payload_hash": payload_hash,
        "privacy_level": _text(source.get("privacy_level"), 24) or "redacted",
        "applied_interaction": _text(source.get("applied_interaction"), 32),
        "applied_energy_delta": _number(source.get("applied_energy_delta"), 0.0, -100.0, 100.0),
        "correction_of": _text(source.get("correction_of"), 96),
        "status": status,
        "reason_codes": clean_reasons,
    }


def emotion_event_json(value: Any, *, producer_plugin: str = PC_PRODUCER_PLUGIN) -> str:
    return json.dumps(
        normalize_emotion_event(value, producer_plugin=producer_plugin),
        ensure_ascii=False,
        separators=(",", ":"),
    )


def build_affect_turn_emotion_event(
    *,
    role_id: str,
    user_key: str,
    signal,
    before_state,
    after_state,
    at: datetime,
    bot_id: str = "",
    platform: str = "",
    scope: str = "private",
    session_id: str = "",
) -> dict[str, Any]:
    """Project an ``AffectDynamicsStore.record_turn`` update to ``companion_emotion_event.v1``."""
    kind = str(getattr(signal, "kind", "neutral") or "neutral")
    event_type, valence, arousal, vulnerability = SIGNAL_TO_EVENT_SPEC.get(
        kind, ("neutral", 0.0, 0.1, 0.0),
    )
    raw_intensity = float(getattr(signal, "intensity", 0.0) or 0.0)
    intensity_100 = round(max(0.0, min(100.0, raw_intensity * 100.0)), 4)
    confidence = 0.85 if kind != "neutral" and raw_intensity > 0 else 0.5
    occurred_utc = at.astimezone(timezone.utc) if at.tzinfo is not None else at.replace(tzinfo=timezone.utc)
    expires_utc = occurred_utc + timedelta(hours=6)
    pos_delta = float(getattr(after_state, "positive_level", 0.0)) - float(getattr(before_state, "positive_level", 0.0))
    hurt_delta = float(getattr(after_state, "hurt_level", 0.0)) - float(getattr(before_state, "hurt_level", 0.0))
    avoid_delta = float(getattr(after_state, "avoidant_level", 0.0)) - float(getattr(before_state, "avoidant_level", 0.0))
    energy_delta = round((pos_delta * 3.0) - (hurt_delta * 5.0) - (avoid_delta * 2.5), 4)
    turn_no = max(1, int(getattr(after_state, "turn_count", 1) or 1))
    effective_session = session_id or f"{scope}:{bot_id}:{role_id}:{user_key}"
    dedupe_key = f"pc-affect:{role_id}:{user_key}:{turn_no}:{kind}"
    reasons = [f"affect_signal:{kind}"]
    raw_reason = str(getattr(signal, "reason", "") or "").strip()
    if raw_reason:
        reasons.append(raw_reason[:64])
    return normalize_emotion_event({
        "producer_plugin": PC_PRODUCER_PLUGIN,
        "origin_kind": "interaction",
        "platform": platform,
        "bot_id": bot_id,
        "scope": scope,
        "session_id": effective_session,
        "actor_ref": {"kind": "human", "id": user_key, "role": "user"},
        "target_ref": {"kind": "bot", "id": role_id, "role": "companion"},
        "quoted_target_ref": {"kind": "unknown", "id": "", "role": ""},
        "event_type": event_type,
        "intensity": intensity_100,
        "confidence": confidence,
        "valence_hint": valence,
        "arousal_hint": arousal,
        "vulnerability_hint": vulnerability,
        "source_rule": f"pc.affect_dynamics.{kind}",
        "occurred_at": occurred_utc.isoformat(timespec="seconds"),
        "expires_at": expires_utc.isoformat(timespec="seconds"),
        "dedupe_key": dedupe_key,
        "privacy_level": "redacted",
        "applied_interaction": kind,
        "applied_energy_delta": energy_delta,
        "status": "applied",
        "reason_codes": reasons,
    }, producer_plugin=PC_PRODUCER_PLUGIN)


class EmotionEventSubscriber(Protocol):
    def __call__(self, event: Mapping[str, Any]) -> Any:
        ...


class UnidirectionalEmotionEventBridge:
    """Thread-safe, fail-open unidirectional emitter for ``companion_emotion_event.v1``."""

    def __init__(self, *, max_recent: int = 64) -> None:
        self._lock = threading.RLock()
        self._subscribers: list[Callable[[Mapping[str, Any]], Any]] = []
        self._recent: deque[dict[str, Any]] = deque(maxlen=max(8, int(max_recent)))

    @property
    def contract_info(self) -> dict[str, Any]:
        return {
            "schema_version": EMOTION_EVENT_SCHEMA_VERSION,
            "contract_fingerprint": EMOTION_EVENT_CONTRACT_FINGERPRINT,
            "producer_plugin": PC_PRODUCER_PLUGIN,
            "direction": "unidirectional_outbound",
            "field_count": len(EMOTION_EVENT_CONTRACT_FIELDS),
        }

    def subscribe(self, callback: Callable[[Mapping[str, Any]], Any]) -> Callable[[], None]:
        if not callable(callback):
            raise TypeError("emotion event subscriber must be callable")
        with self._lock:
            if callback not in self._subscribers:
                self._subscribers.append(callback)
        return lambda: self.unsubscribe(callback)

    def unsubscribe(self, callback: Callable[[Mapping[str, Any]], Any]) -> bool:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)
                return True
            return False

    def publish(self, raw_event: Mapping[str, Any]) -> dict[str, Any]:
        normalized = normalize_emotion_event(raw_event, producer_plugin=PC_PRODUCER_PLUGIN)
        with self._lock:
            self._recent.append(normalized)
            subscribers = tuple(self._subscribers)
        for subscriber in subscribers:
            try:
                # Pass a fresh defensive copy so subscribers can never mutate bridge state.
                subscriber(dict(normalized))
            except Exception as error:
                logger.warning(
                    "[CompanionV2] 情绪事件单向桥接订阅方回调失败 event_id=%s error_type=%s",
                    normalized["event_id"], type(error).__name__,
                )
        return dict(normalized)

    def recent_events(self, *, limit: int = 16, session_id: str = "") -> tuple[dict[str, Any], ...]:
        bounded = max(1, min(64, int(limit)))
        with self._lock:
            items = list(self._recent)
        if session_id:
            items = [item for item in items if item.get("session_id") == session_id]
        return tuple(dict(item) for item in items[-bounded:])

    def clear_for_tests(self) -> None:
        with self._lock:
            self._recent.clear()
            self._subscribers.clear()


_SHARED_BRIDGE = UnidirectionalEmotionEventBridge()


def shared_emotion_event_bridge() -> UnidirectionalEmotionEventBridge:
    return _SHARED_BRIDGE


__all__ = [
    "EMOTION_EVENT_CONTRACT_FIELDS",
    "EMOTION_EVENT_CONTRACT_FINGERPRINT",
    "EMOTION_EVENT_ORIGINS",
    "EMOTION_EVENT_SCHEMA_VERSION",
    "EMOTION_EVENT_STATUSES",
    "EMOTION_EVENT_TYPES",
    "EmotionEventSubscriber",
    "PC_PRODUCER_PLUGIN",
    "SIGNAL_TO_EVENT_SPEC",
    "UnidirectionalEmotionEventBridge",
    "build_affect_turn_emotion_event",
    "emotion_event_json",
    "normalize_emotion_event",
    "shared_emotion_event_bridge",
]
