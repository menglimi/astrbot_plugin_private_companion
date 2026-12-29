"""Policy registry for private rest-sleep inbound handling (defer_15m vs hold_until_wake).

Uses a clean ``Protocol + PolicyRegistry`` boundary so ``rest_gate.py`` retains its
original bounded 900s ``ConversationFlow`` contract untouched, while opt-in
``hold_until_wake`` silently records inbound private messages into ``rest_backlog``
before ``begin_inflight_turn`` and skips ``watchdog.note_chat_input()``.

Zero hardcoded keyword/crisis/emotion wordlists are defined here: urgent wake-up
delegates strictly to existing ``has_hard_crisis_signal`` and Laya
``turn_intent_bundle`` (``wake_urgency == "urgent"``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
import logging
from types import MappingProxyType
from typing import Any, Literal, Protocol

from companion_v2.configuration.models import ConfigurationError
from companion_v2.decision.turn_intent_bundle import (
    coerce_turn_intent_bundle,
    has_hard_crisis_signal,
)
from companion_v2.execution.models import digest, stamp
from companion_v2.foundation.refs import SourceRef, VersionRef, normalize_utc
from companion_v2.sources.models import SourceRecord
from companion_v2.sources.repositories import SourceRepository


logger = logging.getLogger(__name__)

REST_SLEEP_ACTION_DEFER = "defer_15m"
REST_SLEEP_ACTION_HOLD = "hold_until_wake"
REST_SLEEP_ACTIONS = (REST_SLEEP_ACTION_DEFER, REST_SLEEP_ACTION_HOLD)
DEFAULT_REST_SLEEP_ACTION = REST_SLEEP_ACTION_DEFER
PRIVATE_SLEEP_HOLD_REASON = "private_sleep_hold"
REST_BACKLOG_SOURCE_OWNER = "role.life.rest_backlog"


@dataclass(frozen=True)
class RestActionOutcome:
    kind: Literal["defer", "hold_backlog", "wake_now"]
    defer_until: datetime | None
    record_backlog: bool
    reason: str


class RestSleepActionPolicy(Protocol):
    name: str

    def decide(
        self,
        *,
        now: datetime,
        sleep: dict[str, Any],
        inbound_text: str,
        turn_intent_bundle: Any = None,
    ) -> RestActionOutcome:
        ...


class Defer15mClassicPolicy:
    """Preserves the original bounded 900s rest-gate deferral contract."""

    name = REST_SLEEP_ACTION_DEFER

    def decide(
        self,
        *,
        now: datetime,
        sleep: dict[str, Any],
        inbound_text: str,
        turn_intent_bundle: Any = None,
    ) -> RestActionOutcome:
        del now, inbound_text, turn_intent_bundle
        return RestActionOutcome(
            kind="defer",
            defer_until=sleep.get("wake_at"),
            record_backlog=False,
            reason="defer_15m_classic",
        )


class HoldUntilWakeNaturalPolicy:
    """True-sleep silent hold: wakes only on hard crisis or Laya urgent intent."""

    name = REST_SLEEP_ACTION_HOLD

    def decide(
        self,
        *,
        now: datetime,
        sleep: dict[str, Any],
        inbound_text: str,
        turn_intent_bundle: Any = None,
    ) -> RestActionOutcome:
        del now
        if has_hard_crisis_signal(inbound_text):
            return RestActionOutcome(
                kind="wake_now",
                defer_until=None,
                record_backlog=False,
                reason="hard_safety_crisis",
            )
        bundle = coerce_turn_intent_bundle(turn_intent_bundle)
        if bundle is not None and bundle.is_laya_bundle and bundle.has_head("wake_urgency"):
            if bundle.wake_urgency == "urgent":
                return RestActionOutcome(
                    kind="wake_now",
                    defer_until=None,
                    record_backlog=False,
                    reason="laya_wake_urgent",
                )
        return RestActionOutcome(
            kind="hold_backlog",
            defer_until=sleep.get("wake_at"),
            record_backlog=True,
            reason=PRIVATE_SLEEP_HOLD_REASON,
        )


REST_SLEEP_ACTION_REGISTRY: Mapping[str, RestSleepActionPolicy] = MappingProxyType({
    REST_SLEEP_ACTION_DEFER: Defer15mClassicPolicy(),
    REST_SLEEP_ACTION_HOLD: HoldUntilWakeNaturalPolicy(),
})


def normalize_rest_sleep_action(value: Any, *, strict: bool = False) -> str:
    raw = str(value or "").strip().lower()
    if raw in REST_SLEEP_ACTION_REGISTRY:
        return raw
    if strict:
        raise ConfigurationError(
            "rest_gate_settings_invalid",
            "rest_sleep_action must be 'defer_15m' or 'hold_until_wake'",
        )
    return DEFAULT_REST_SLEEP_ACTION


def resolve_rest_sleep_action(name: str | None) -> RestSleepActionPolicy:
    normalized = normalize_rest_sleep_action(name, strict=False)
    return REST_SLEEP_ACTION_REGISTRY[normalized]


def _publish_backlog_source(runtime, context, *, text: str, event_id: str, now: datetime) -> SourceRef | None:
    cleaned = str(text or "").strip()
    if not cleaned:
        return None
    try:
        identifier = "rest-backlog-" + digest([context.key, event_id or stamp(now), cleaned])
        ref = SourceRef(
            identifier,
            REST_BACKLOG_SOURCE_OWNER,
            context.scope,
            VersionRef(identifier, 1),
            now,
        )
        SourceRepository(runtime).publish(
            SourceRecord(ref, context.audience, digest(cleaned), cleaned),
            observed_at=now,
        )
        return ref
    except Exception:
        return None


def _precheck_private_sleep_hold(
    runtime,
    context,
    *,
    now: datetime,
    settings=None,
) -> dict[str, Any]:
    """Read-only precheck shared by candidate inspection and full sleep-hold decisions."""
    from . import rest_gate

    utc_now = normalize_utc(now, field="rest sleep hold time")
    life_settings = settings or rest_gate.read_settings(runtime, context)
    action_name = normalize_rest_sleep_action(
        getattr(life_settings, "rest_sleep_action", DEFAULT_REST_SLEEP_ACTION),
        strict=False,
    )
    if not getattr(life_settings, "enable_rest_reply_simulation", False):
        return {
            "candidate": False,
            "utc_now": utc_now,
            "settings": life_settings,
            "action": action_name,
            "decision": {
                "held": False,
                "resting": False,
                "action": action_name,
                "outcome": "wake_now",
                "reason": "rest_reply_simulation_disabled",
                "sleep": None,
                "wake_at": None,
                "recorded_backlog": False,
            },
        }
    if action_name != REST_SLEEP_ACTION_HOLD:
        return {
            "candidate": False,
            "utc_now": utc_now,
            "settings": life_settings,
            "action": action_name,
            "decision": {
                "held": False,
                "resting": False,
                "action": action_name,
                "outcome": "defer",
                "reason": "defer_15m_classic",
                "sleep": None,
                "wake_at": None,
                "recorded_backlog": False,
            },
        }

    sleep = rest_gate.active_sleep_execution(runtime, context, now=utc_now)
    if not sleep.get("resting"):
        return {
            "candidate": False,
            "utc_now": utc_now,
            "settings": life_settings,
            "action": action_name,
            "decision": {
                "held": False,
                "resting": False,
                "action": action_name,
                "outcome": "wake_now",
                "reason": sleep.get("reason") or "not_sleeping",
                "sleep": sleep.get("sleep"),
                "wake_at": sleep.get("wake_at"),
                "recorded_backlog": False,
            },
        }

    state = rest_gate.document(runtime, context)
    grace = rest_gate.awake_grace(state, now=utc_now)
    grace_key = rest_gate.sleep_grace_key(sleep)
    if grace.get("active") and grace_key is not None and grace.get("sleep") == grace_key:
        return {
            "candidate": False,
            "utc_now": utc_now,
            "settings": life_settings,
            "action": action_name,
            "decision": {
                "held": False,
                "resting": True,
                "action": action_name,
                "outcome": "wake_now",
                "reason": "awake_grace",
                "sleep": sleep.get("sleep"),
                "wake_at": sleep.get("wake_at"),
                "recorded_backlog": False,
            },
        }

    return {
        "candidate": True,
        "utc_now": utc_now,
        "settings": life_settings,
        "action": action_name,
        "sleep": sleep,
        "state": state,
        "grace_key": grace_key,
        "decision": None,
    }


def inspect_private_sleep_hold_candidate(
    runtime,
    context,
    *,
    now: datetime,
    text: str = "",
    settings=None,
) -> dict[str, Any]:
    """Read-only probe indicating whether private sleep-hold needs a turn intent bundle.

    On normal awake turns, ``defer_15m`` mode, or active ``awake_grace``, returns
    ``candidate=False`` with the final ``decision`` dict so callers avoid both
    early intent classification and duplicate storage reads.
    """
    precheck = _precheck_private_sleep_hold(runtime, context, now=now, settings=settings)
    if not precheck["candidate"]:
        return {
            "candidate": False,
            "needs_intent": False,
            "settings": precheck["settings"],
            "decision": precheck["decision"],
        }
    return {
        "candidate": True,
        "needs_intent": not has_hard_crisis_signal(text),
        "settings": precheck["settings"],
        "decision": None,
    }


def private_sleep_hold_decision(
    runtime,
    context,
    *,
    now: datetime,
    text: str = "",
    event_id: str = "",
    source: SourceRef | None = None,
    capability: str = "",
    turn_intent_bundle: Any = None,
    settings=None,
) -> dict[str, Any]:
    """Evaluate private true-sleep silent hold before ``begin_inflight_turn``.

    Aligned with ``rest_gate.judgement`` and ``group_sleep_mute_decision``: only
    activates when ``role.life.enable_rest_reply_simulation`` is enabled,
    ``role.life.rest_sleep_action`` is ``hold_until_wake``, AND the role has an
    active execution-confirmed sleep receipt (master switch OFF or default
    ``defer_15m`` is a zero-impact no-op here).
    """
    from . import rest_gate

    precheck = _precheck_private_sleep_hold(runtime, context, now=now, settings=settings)
    if not precheck["candidate"]:
        return precheck["decision"]

    utc_now = precheck["utc_now"]
    life_settings = precheck["settings"]
    action_name = precheck["action"]
    sleep = precheck["sleep"]
    state = precheck["state"]
    grace_key = precheck["grace_key"]
    policy = resolve_rest_sleep_action(action_name)

    outcome = policy.decide(
        now=utc_now,
        sleep=sleep,
        inbound_text=text,
        turn_intent_bundle=turn_intent_bundle,
    )
    recorded_backlog = False
    wakeup = None
    if outcome.kind == "hold_backlog":
        stored_source = source or _publish_backlog_source(
            runtime, context, text=text, event_id=event_id, now=utc_now,
        )
        updated = rest_gate.append_backlog(
            state,
            now=utc_now,
            settings=life_settings,
            entry=rest_gate.backlog_entry(
                now=utc_now,
                reason=outcome.reason,
                source=stored_source,
                capability=capability,
                sleep=sleep.get("sleep"),
            ),
        )
        rest_gate.save(runtime, context, updated)
        recorded_backlog = bool(life_settings.enable_rest_backlog_reply)
        logger.info("V2 rest backlog action=%s pending=%d",
                    "held" if recorded_backlog else "disabled", len(updated.get("backlog", ())))
    elif outcome.kind == "wake_now":
        from .coordinator import coordinate_active_reply_wakeup

        wakeup = coordinate_active_reply_wakeup(
            runtime,
            context,
            utc_now,
            explicit_awake=False,
            reason=outcome.reason,
            grace_minutes=life_settings.rest_reply_awake_grace_minutes,
        )
        updated = rest_gate.mark_awake(
            state, now=utc_now, settings=life_settings, sleep=grace_key,
        )
        updated = dict(updated)
        updated["backlog"] = []
        rest_gate.save(runtime, context, updated)

    return {
        "held": outcome.kind == "hold_backlog",
        "resting": not bool(wakeup and wakeup.get("transitioned")),
        "action": action_name,
        "outcome": outcome.kind,
        "reason": outcome.reason,
        "sleep": sleep.get("sleep"),
        "wake_at": outcome.defer_until,
        "recorded_backlog": recorded_backlog,
        **({"wakeup": wakeup} if wakeup is not None else {}),
    }


__all__ = [
    "DEFAULT_REST_SLEEP_ACTION",
    "Defer15mClassicPolicy",
    "HoldUntilWakeNaturalPolicy",
    "PRIVATE_SLEEP_HOLD_REASON",
    "REST_BACKLOG_SOURCE_OWNER",
    "REST_SLEEP_ACTIONS",
    "REST_SLEEP_ACTION_DEFER",
    "REST_SLEEP_ACTION_HOLD",
    "REST_SLEEP_ACTION_REGISTRY",
    "RestActionOutcome",
    "RestSleepActionPolicy",
    "inspect_private_sleep_hold_candidate",
    "normalize_rest_sleep_action",
    "private_sleep_hold_decision",
    "resolve_rest_sleep_action",
]
