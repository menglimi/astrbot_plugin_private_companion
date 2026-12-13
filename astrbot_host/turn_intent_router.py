"""Single-pass Laya turn intent router wired at host turn entry.

Executes at most ONE ``classify_questions()`` call per turn, composing only the
heads whose feature or turn state is actually active. Stores the parsed
``TurnIntentBundle`` on ``prepared["laya_turn_bundle"]`` (and on the event
extra) so downstream consumers read it with zero duplicate Laya calls.

When Laya is disabled, in ``rules_only`` mode, unconfigured, or fails/times
out, this module gracefully returns ``None`` and NEVER blocks or breaks a turn.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping
from datetime import datetime, timezone
import logging
from time import perf_counter
from typing import Any

from companion_v2.decision.contract import CONFIGURABLE_DECISION_FIELDS, deterministic_skip_reason
from companion_v2.decision.prompt import decision_questions
from companion_v2.decision.service import _apply_followup_confidence_gate
from companion_v2.decision.turn_intent_bundle import (
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)
from companion_v2.foundation.refs import ScopeKind

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_decision import core_decision_facts
from .laya_client import _decision_from_result
from .turn_semantics_bus import publish_turn_semantics


logger = logging.getLogger(__name__)
TURN_INTENT_BUNDLE_EXTRA = "_companion_v2_laya_turn_bundle"
DEFAULT_BUNDLE_TIMEOUT_SECONDS = 3.0

_QUOTE_SKIP_KEYS = (
    "quoted_bot_message",
    "quotes_bot_message",
    "has_bot_quote",
    "referenced_bot_message",
    "reply_to_bot_message",
)


def _bundle_skip_reason(facts: Mapping[str, Any]) -> str | None:
    """Allow human replies that quote the bot while still skipping bot/system events."""
    if not isinstance(facts, dict):
        return deterministic_skip_reason(facts)
    sanitized = dict(facts)
    for key in _QUOTE_SKIP_KEYS:
        if sanitized.get(key) is True:
            sanitized[key] = False
    return deterministic_skip_reason(sanitized)


def get_event_turn_intent_bundle(event: Any) -> TurnIntentBundle | None:
    """Read an already-computed ``TurnIntentBundle`` attached to ``event``."""
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    try:
        direct = coerce_turn_intent_bundle(getter(TURN_INTENT_BUNDLE_EXTRA))
        if direct is not None and direct.is_authoritative:
            return direct
        core = getter(CORE_REPLY_CONTEXT_EXTRA)
        if isinstance(core, Mapping):
            prepared = core.get("prepared")
            if isinstance(prepared, Mapping):
                from_prepared = coerce_turn_intent_bundle(prepared.get("laya_turn_bundle"))
                if from_prepared is not None and from_prepared.is_authoritative:
                    return from_prepared
    except Exception:
        return None
    return None


def _detect_active_capabilities(*, application=None, context=None, voice_policy=None, event=None) -> frozenset[str]:
    caps: set[str] = set()
    if voice_policy is not None:
        caps.add("voice")
    if application is not None and context is not None:
        semantic = getattr(getattr(application, "tools", None), "semantic", None)
        capable = getattr(semantic, "reaction_capable", None)
        if callable(capable):
            try:
                if capable(context):
                    caps.add("reactions")
            except Exception:
                pass
        runtime = getattr(application, "runtime", None)
        if runtime is not None:
            try:
                from companion_v2.conversation.media.output_settings import (
                    effective_settings,
                    image_request_denial,
                )

                values = effective_settings(runtime, context)
                if image_request_denial(runtime, context, values) is None:
                    caps.add("image")
            except Exception:
                pass
    platform_getter = getattr(event, "get_platform_name", None)
    if callable(platform_getter):
        try:
            platform = str(platform_getter() or "").lower()
            if "onebot" in platform or "aiocqhttp" in platform:
                caps.add("qq_reaction")
        except Exception:
            pass
    return frozenset(caps)


def _detect_rest_or_busy_active(application, context, *, at: datetime) -> bool:
    if application is None or context is None:
        return False
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return False
    runtime = getattr(application, "runtime", None)
    if runtime is None:
        return False
    try:
        from companion_v2.role_work.life import rest_gate
        from companion_v2.role_work.life.rest_actions import (
            DEFAULT_REST_SLEEP_ACTION,
            REST_SLEEP_ACTION_HOLD,
            normalize_rest_sleep_action,
        )

        rest_settings = rest_gate.read_settings(runtime, context)
        if rest_settings.enable_rest_reply_simulation:
            if rest_gate.sleep_context(runtime, context, now=at, settings=rest_settings).get("resting"):
                return True
            if normalize_rest_sleep_action(
                getattr(rest_settings, "rest_sleep_action", DEFAULT_REST_SLEEP_ACTION),
                strict=False,
            ) == REST_SLEEP_ACTION_HOLD:
                if rest_gate.active_sleep_execution(runtime, context, now=at).get("resting"):
                    return True
    except Exception:
        pass
    try:
        from companion_v2.conversation import busy_gate

        busy_settings = busy_gate.SettingsReader(runtime).read(context)
        if busy_settings.busy_reply_gate_enabled:
            if busy_gate.scope_busy_context(runtime, context, now=at, settings=busy_settings).get("busy"):
                return True
    except Exception:
        pass
    return False


def _detect_prior_closing_active(application, context, *, at: datetime) -> bool:
    if application is None or context is None:
        return False
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return False
    try:
        from companion_v2.conversation import private_closing
        from .core_reply_closing import _apply_recorded_closing_marker, _read_dialogue, _settings

        settings = _settings(application, context, at)
        if not settings.enabled:
            return False
        recent = _apply_recorded_closing_marker(application, context, _read_dialogue(application, context, at))
        probe = private_closing.closing_decision(settings, recent, current_text="", at=at, has_media=False)
        return bool(probe.get("last_assistant_closing") or probe.get("prior_user_closing"))
    except Exception:
        return False


def _detect_has_recent_sticker(application, context, *, at: datetime) -> bool:
    if application is None or context is None:
        return False
    semantic = getattr(getattr(application, "tools", None), "semantic", None)
    prefs = getattr(semantic, "reaction_preferences", None)
    if prefs is None:
        return False
    try:
        from companion_v2.expression.reaction_preferences import REACTION_FEEDBACK_WINDOW_SECONDS

        owner = prefs.service.owner(context)
        actor = prefs.actor(context)
        cutoff = at.timestamp() - REACTION_FEEDBACK_WINDOW_SECONDS
        with prefs.store.db() as db:
            row = db.execute(
                "SELECT 1 FROM reaction_deliveries WHERE owner=? AND actor=? AND delivered_at>=? LIMIT 1",
                (owner, actor, cutoff),
            ).fetchone()
        return row is not None
    except Exception:
        return False


def _detect_narrow_style_rules_present(application, context, *, at: datetime) -> bool:
    if application is None or context is None:
        return False
    messages = getattr(application, "messages", None)
    owner = getattr(messages, "expression_style_context", None)
    runtime = getattr(application, "runtime", None)
    if owner is None or runtime is None:
        return False
    try:
        from companion_v2.expression.configuration import read_settings

        policy = read_settings(runtime, context)
        if not policy.get("enabled", True):
            return False
        snapshot = owner.capture(context, at, policy=policy)
        rules = getattr(snapshot, "rules", ()) or ()
        return len(rules) > 0
    except Exception:
        return False


def _detect_memory_provider_active(application, context, *, host_context=None) -> bool:
    """Return True when an external or delegated memory recall provider is active."""
    resolved_host = (
        host_context
        or getattr(application, "host_context", None)
        or getattr(getattr(application, "controller", None), "context", None)
    )
    if resolved_host is not None:
        try:
            from companion_v2.adapters.astrbot.memory_providers import memory_provider_registry

            registry = memory_provider_registry(resolved_host)
            if registry is not None:
                if registry.select(handles_model_memory=True) is not None or registry.select("read") is not None:
                    return True
        except Exception:
            pass
    if application is not None:
        messages = getattr(application, "messages", None)
        mem_ctx = getattr(messages, "memory_context", None)
        if mem_ctx is not None:
            delegated = getattr(mem_ctx, "delegated", None)
            if callable(delegated):
                try:
                    if delegated(context):
                        return True
                except TypeError:
                    try:
                        if delegated():
                            return True
                    except Exception:
                        pass
                except Exception:
                    pass
            ownership = getattr(mem_ctx, "ownership", None)
            if callable(ownership):
                try:
                    info = ownership() or {}
                    if isinstance(info, Mapping) and (info.get("provider") or info.get("module")):
                        return True
                except Exception:
                    pass
        tools = getattr(application, "tools", None)
        for attr in ("_memory_is_external", "_group_memory_is_external"):
            checker = getattr(tools, attr, None)
            if callable(checker) and context is not None:
                try:
                    if checker(context):
                        return True
                except Exception:
                    pass
    return False


def _detect_pending_host_signals(application, context, *, event=None) -> tuple[str, ...]:
    del event
    if application is None or context is None:
        return ()
    runtime = getattr(application, "runtime", None)
    if runtime is None:
        return ()
    signals: list[str] = []
    scope = getattr(context, "scope", None)
    # 1. Pending private relay confirmation waiting on this speaker.
    if getattr(scope, "kind", None) is ScopeKind.PRIVATE:
        try:
            from time import time as _now_ts
            from .relay_pending import _read as _read_relay_pending

            actor_id = str(getattr(getattr(context, "actor", None), "principal", None)
                           and getattr(context.actor.principal, "native_account_id", "") or "")
            if actor_id:
                data = _read_relay_pending(runtime)
                now_ts = _now_ts()
                for task in data.get("tasks", {}).values():
                    if (isinstance(task, Mapping)
                            and task.get("kind") == "private_receipt"
                            and task.get("state") == "waiting_permission"
                            and str(task.get("target_user_id") or "") == actor_id
                            and float(task.get("expires_at") or 0) > now_ts):
                        signals.extend(("relay_confirm", "relay_reject"))
                        break
        except Exception:
            pass
    # 2. Recent withdrawn/recalled inputs exist in this window -> recall_query signal.
    has_recalled = False
    try:
        row = runtime.read_one(
            """SELECT 1
               FROM conversation_inputs ci
               JOIN conversation_batches cb ON cb.batch_id = ci.batch_id
               WHERE cb.origin_key = ? AND ci.withdrawn = 1
               LIMIT 1""",
            (context.key,),
        )
        has_recalled = row is not None
    except Exception:
        pass
    if not has_recalled:
        try:
            row = runtime.read_one(
                """SELECT 1
                   FROM conversation_native_observations n
                   JOIN sources s
                     ON s.source_id = json_extract(n.source_json, '$.source_id')
                    AND s.lineage_id = json_extract(n.source_json, '$.version.lineage_id')
                    AND s.source_revision = json_extract(n.source_json, '$.version.revision')
                   WHERE n.context_key = ? AND n.kind = 'input' AND s.state = 'revoked'
                   LIMIT 1""",
                (context.key,),
            )
            has_recalled = row is not None
        except Exception:
            pass
    if has_recalled:
        signals.append("recall_query")
    return tuple(signals)


def _should_run_bundle(service, client, *, enabled: bool | None) -> tuple[bool, dict[str, Any] | None, str]:
    if enabled is False:
        return False, None, "explicitly_disabled"
    if service is None and client is None:
        return False, None, "laya_unavailable"
    store = getattr(service, "store", None) if service is not None else None
    if store is not None and callable(getattr(store, "raw", None)):
        try:
            values = store.raw()
        except Exception:
            return False, None, "laya_config_unreadable"
        if not isinstance(values, Mapping):
            return False, None, "laya_config_invalid"
        if values.get("enabled") is not True:
            return False, dict(values), "laya_disabled"
        if values.get("mode") == "rules_only":
            return False, dict(values), "rules_only"
        if enabled is None and values.get("turn_intent_bundle_enabled") is not True:
            return False, dict(values), "bundle_opt_in_disabled"
        return True, dict(values), "ready"
    return True, None, "ready"


def _attach_bundle(prepared: dict | None, event: Any, bundle: TurnIntentBundle) -> None:
    if isinstance(prepared, dict):
        prepared["laya_turn_bundle"] = bundle
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(TURN_INTENT_BUNDLE_EXTRA, bundle)
        except Exception:
            pass


def _extract_bundled_group_decision(
    answers: Mapping[str, Any],
    *,
    facts: Mapping[str, Any],
    store_values: Mapping[str, Any] | None,
    enabled_fields: Mapping[str, bool],
    elapsed_ms: int,
    mode: str,
) -> dict[str, Any] | None:
    try:
        decision = _decision_from_result({"answers": dict(answers)}, enabled_fields)
    except Exception:
        return None
    threshold = int((store_values or {}).get("followup_confidence_threshold") or 0)
    effective, confidence_gate = _apply_followup_confidence_gate(decision, dict(facts), threshold)
    response: dict[str, Any] = {
        "status": "ok",
        "decision": effective.document(),
        "mode": mode,
        "elapsed_ms": elapsed_ms,
        "enabled_fields": dict(enabled_fields),
        "action_confidence": decision.action_confidence,
        "from_turn_bundle": True,
    }
    if confidence_gate is not None:
        response["confidence_gate"] = confidence_gate
        if confidence_gate.get("status") == "below_threshold":
            response["reason"] = "laya_followup_confidence_below_threshold"
    return response


async def prepare_turn_intent_bundle(
    *,
    event: Any = None,
    application: Any = None,
    context: Any = None,
    captured: Any = None,
    prepared: dict[str, Any] | None = None,
    scope_kind: str | None = None,
    user_text: str | None = None,
    at: datetime | None = None,
    active_capabilities: Collection[str] | Mapping[str, bool] | None = None,
    voice_policy: Any = None,
    rest_or_busy_active: bool | None = None,
    prior_closing_active: bool | None = None,
    has_recent_sticker: bool | None = None,
    narrow_style_rules_present: bool | None = None,
    pending_host_signals: Collection[str] | Mapping[str, bool] | None = None,
    memory_provider_active: bool | None = None,
    include_temporal_recall_scope: bool | None = None,
    affect_tracking_active: bool = False,
    active_extension_mode: str = "",
    host_context: Any = None,
    group_admission: Mapping[str, Any] | None = None,
    group_trigger: Mapping[str, Any] | None = None,
    service: Any = None,
    client: Any = None,
    enabled: bool | None = None,
    include_group_decision: bool = False,
    timeout_seconds: float | None = DEFAULT_BUNDLE_TIMEOUT_SECONDS,
) -> TurnIntentBundle | None:
    """Evaluate the single-pass multi-head Laya turn intent bundle once per turn.

    Returns ``None`` cleanly whenever Laya is disabled, opted out, in
    ``rules_only`` mode, rule-skipped, or unavailable/timed out.
    """
    def _mark_outcome(outcome: str, reason: str = "", *, elapsed_ms: int | None = None) -> None:
        if isinstance(prepared, dict):
            prepared["_laya_bundle_outcome"] = outcome
            if reason:
                prepared["_laya_bundle_reason"] = reason
            if elapsed_ms is not None:
                prepared["_laya_bundle_elapsed_ms"] = max(0, int(elapsed_ms))

    if isinstance(prepared, Mapping):
        existing = coerce_turn_intent_bundle(prepared.get("laya_turn_bundle"))
        if existing is not None and existing.is_laya_bundle:
            _mark_outcome("ok")
            return existing

    if not include_group_decision:
        event_existing = get_event_turn_intent_bundle(event)
        requested_scope = (
            str(getattr(scope_kind, "value", scope_kind) or "").strip().lower()
            if scope_kind is not None else ""
        )
        if (
            event_existing is not None
            and event_existing.is_laya_bundle
            and (not requested_scope or event_existing.scope_kind == requested_scope)
        ):
            _mark_outcome("ok")
            if isinstance(prepared, dict):
                prepared["laya_turn_bundle"] = event_existing
            return event_existing

    def _collect_turn_bundle_inputs_sync():
        nonlocal service
        runtime = getattr(application, "runtime", None) if application is not None else None
        read_snapshot = getattr(runtime, "read_snapshot", None)

        def _collect():
            local_service = service
            if local_service is None and client is None and application is not None and context is not None:
                resolver = getattr(application, "laya_decision_resolver", None)
                if callable(resolver):
                    try:
                        local_service = resolver(context)
                    except Exception as error:
                        logger.debug("[CompanionV2] Laya 意图路由解析降级 error_type=%s", type(error).__name__)
                        return (
                            None, False, None, "resolver_error", type(error).__name__,
                            None, None, False, False, False, False, (), False,
                        )
            allowed_val, store_vals, reason_val = _should_run_bundle(local_service, client, enabled=enabled)
            if not allowed_val:
                return (
                    local_service, False, store_vals, reason_val, reason_val,
                    None, None, False, False, False, False, (), False,
                )

            if event is not None and application is not None and (captured is not None or isinstance(prepared, Mapping)):
                synth_prepared = dict(prepared) if isinstance(prepared, Mapping) else {}
                synth_prepared.setdefault("channel", scope_kind)
                synth_prepared.setdefault("context", context)
                if captured is not None:
                    synth_prepared.setdefault("native_input", captured)
                synth_prepared.setdefault("text", user_text)
                if group_admission is not None:
                    synth_prepared.setdefault("group_admission", dict(group_admission))
                if group_trigger is not None:
                    synth_prepared.setdefault("group_trigger", dict(group_trigger))
                try:
                    facts_val = core_decision_facts(event, synth_prepared, application, at=now)
                except Exception:
                    facts_val = {"scope_kind": scope_kind, "message_kind": "text", "user_text": user_text[:4000]}
            else:
                facts_val = {
                    "scope_kind": scope_kind,
                    "message_kind": "text",
                    "user_text": user_text[:4000],
                    "has_image": bool(getattr(captured, "images", ())),
                    "has_audio": bool(getattr(captured, "audios", ())),
                    "has_video": bool(getattr(captured, "videos", ())),
                }
            if _bundle_skip_reason(facts_val) is not None:
                return (
                    local_service, False, store_vals, "rule_skipped", "rule_skipped",
                    facts_val, None, False, False, False, False, (), False,
                )

            caps_val = (
                active_capabilities
                if active_capabilities is not None
                else _detect_active_capabilities(
                    application=application, context=context, voice_policy=voice_policy, event=event
                )
            )
            rest_busy_val = (
                bool(rest_or_busy_active)
                if rest_or_busy_active is not None
                else _detect_rest_or_busy_active(application, context, at=now)
            )
            prior_closing_val = (
                bool(prior_closing_active)
                if prior_closing_active is not None
                else _detect_prior_closing_active(application, context, at=now)
            )
            recent_sticker_val = (
                bool(has_recent_sticker)
                if has_recent_sticker is not None
                else _detect_has_recent_sticker(application, context, at=now)
            )
            narrow_style_val = (
                bool(narrow_style_rules_present)
                if narrow_style_rules_present is not None
                else _detect_narrow_style_rules_present(application, context, at=now)
            )
            host_signals_val = (
                pending_host_signals
                if pending_host_signals is not None
                else _detect_pending_host_signals(application, context, event=event)
            )
            memory_active_val = (
                bool(memory_provider_active)
                if memory_provider_active is not None
                else _detect_memory_provider_active(application, context, host_context=host_context)
            )
            return (
                local_service,
                True,
                store_vals,
                "ready",
                "",
                facts_val,
                caps_val,
                rest_busy_val,
                prior_closing_val,
                recent_sticker_val,
                narrow_style_val,
                host_signals_val,
                memory_active_val,
            )

        if callable(read_snapshot):
            with read_snapshot():
                return _collect()
        return _collect()

    now = at if isinstance(at, datetime) else getattr(captured, "at", None) or datetime.now(timezone.utc)
    if scope_kind is None:
        raw_kind = getattr(getattr(context, "scope", None), "kind", None)
        scope_kind = getattr(raw_kind, "value", None) or (
            prepared.get("channel") if isinstance(prepared, Mapping) else None
        ) or "private"

    if user_text is None:
        user_text = str(
            (prepared.get("text") if isinstance(prepared, Mapping) else None)
            or getattr(captured, "group_message_text", None)
            or getattr(captured, "text", None)
            or getattr(event, "message_str", "")
            or ""
        )

    (
        service,
        allowed,
        store_values,
        skip_reason,
        skip_detail,
        facts,
        caps,
        rest_busy,
        prior_closing,
        recent_sticker,
        narrow_style,
        host_signals,
        effective_memory_active,
    ) = await asyncio.to_thread(_collect_turn_bundle_inputs_sync)

    if not allowed or facts is None:
        if skip_reason == "resolver_error":
            _mark_outcome("bundle_failed", skip_detail or "resolver_error")
        elif skip_reason == "rule_skipped":
            _mark_outcome("rule_skipped", "rule_skipped")
        else:
            logger.debug("[CompanionV2] Laya 单次意图包跳过 reason=%s", skip_reason)
            _mark_outcome(skip_reason, skip_detail or skip_reason)
        return None

    effective_temporal_recall_scope = (
        bool(include_temporal_recall_scope)
        if include_temporal_recall_scope is not None
        else effective_memory_active
    )

    questions = compose_turn_intent_questions(
        scope_kind=scope_kind,
        active_capabilities=caps,
        rest_or_busy_active=rest_busy,
        prior_closing_active=prior_closing,
        has_recent_sticker=recent_sticker,
        narrow_style_rules_present=narrow_style,
        pending_host_signals=host_signals,
        include_temporal_recall_scope=effective_temporal_recall_scope,
        memory_provider_active=effective_memory_active,
        affect_tracking_active=affect_tracking_active,
        active_extension_mode=active_extension_mode,
        has_recent_group_image=bool(
            group_admission and group_admission.get("recent_bare_image_id")
            and group_trigger and group_trigger.get("mentioned")
            and not group_trigger.get("bare_mention"),
        ),
    )

    # Optionally piggyback enabled group DECISION_QUESTIONS into the exact same
    # single-pass call so group non-@ turns never pay a second Laya round-trip.
    piggybacked_fields: dict[str, bool] | None = None
    admission_map = group_admission if isinstance(group_admission, Mapping) else {}
    trigger_map = group_trigger if isinstance(group_trigger, Mapping) else {}
    is_explicit_mention = bool(admission_map.get("mentioned") or trigger_map.get("mentioned"))
    if (
        include_group_decision
        and scope_kind == "group"
        and not is_explicit_mention
        and deterministic_skip_reason(facts) is None
    ):
        raw_fields = (store_values or {}).get("decision_fields")
        if isinstance(raw_fields, Mapping):
            enabled_fields = {
                name: bool(raw_fields.get(name, True)) for name in CONFIGURABLE_DECISION_FIELDS
            }
            if any(enabled_fields.values()):
                group_qs = decision_questions(facts, enabled_fields)
                for q_name, q_spec in group_qs.items():
                    questions.setdefault(q_name, q_spec)
                piggybacked_fields = enabled_fields
                if isinstance(prepared, dict):
                    prepared["_laya_bundle_included_group_decision"] = True

    bundle_context = {
        "rest_or_busy_active": rest_busy,
        "prior_closing_active": prior_closing,
        "has_recent_sticker": recent_sticker,
        "narrow_style_rules_present": narrow_style,
        "pending_host_signals": list(host_signals) if isinstance(host_signals, (list, tuple, set, frozenset)) else [],
    }
    model_state = render_turn_intent_state(facts, questions, bundle_context=bundle_context)
    started = perf_counter()

    try:
        if service is not None:
            classify = getattr(service, "classify_questions", None)
            if not callable(classify):
                _mark_outcome("laya_custom_questions_unsupported", "laya_custom_questions_unsupported")
                return None
            trace = getattr(service, "set_trace", None)
            if callable(trace):
                event_ref = (
                    (prepared.get("turn_id") if isinstance(prepared, Mapping) else None)
                    or getattr(captured, "event_id", None)
                )
                trace(event_ref=event_ref, source="turn_intent_bundle")
            coro = classify(model_state, questions, timeout_seconds=timeout_seconds)
            response = await (
                asyncio.wait_for(coro, timeout=timeout_seconds)
                if timeout_seconds is not None and timeout_seconds > 0
                else coro
            )
            if not isinstance(response, Mapping) or response.get("status") != "ok":
                reason = str(response.get("reason") or "laya_bundle_failed") if isinstance(response, Mapping) else "laya_response_invalid"
                _mark_outcome("bundle_failed", reason, elapsed_ms=round((perf_counter() - started) * 1000))
                return None
            answers = response.get("answers")
            mode = str(response.get("mode") or (store_values or {}).get("mode") or "unknown")
        else:
            classify = getattr(client, "classify_questions", None)
            if not callable(classify):
                _mark_outcome("laya_custom_questions_unsupported", "laya_custom_questions_unsupported")
                return None
            coro = classify(model_state, questions, timeout_seconds=timeout_seconds)
            raw = await (
                asyncio.wait_for(coro, timeout=timeout_seconds)
                if timeout_seconds is not None and timeout_seconds > 0
                else coro
            )
            if not isinstance(raw, Mapping):
                _mark_outcome("bundle_failed", "laya_response_invalid", elapsed_ms=round((perf_counter() - started) * 1000))
                return None
            answers = raw.get("answers") if isinstance(raw.get("answers"), Mapping) else raw
            mode = str(getattr(client, "mode", "custom") or "custom")
    except asyncio.CancelledError:
        raise
    except asyncio.TimeoutError:
        failed_elapsed_ms = round((perf_counter() - started) * 1000)
        logger.warning(
            "[CompanionV2] Laya 单次意图路由降级回退本地规则 error_type=TimeoutError code=laya_inference_timeout",
        )
        _mark_outcome("bundle_failed", "laya_inference_timeout", elapsed_ms=failed_elapsed_ms)
        return None
    except Exception as error:
        failed_elapsed_ms = round((perf_counter() - started) * 1000)
        logger.warning(
            "[CompanionV2] Laya 单次意图路由降级回退本地规则 error_type=%s code=%s",
            type(error).__name__,
            getattr(error, "code", "-"),
        )
        _mark_outcome(
            "bundle_failed",
            str(getattr(error, "code", None) or type(error).__name__),
            elapsed_ms=failed_elapsed_ms,
        )
        return None

    elapsed_ms = round((perf_counter() - started) * 1000)
    bundle = parse_turn_intent_bundle(answers, asked_questions=questions, scope_kind=scope_kind)
    if not bundle.is_laya_bundle:
        _mark_outcome("bundle_failed", "laya_response_invalid", elapsed_ms=elapsed_ms)
        return None

    _mark_outcome("ok", elapsed_ms=elapsed_ms)
    _attach_bundle(prepared, event, bundle)
    resolved_turn_id = str(
        (prepared.get("turn_id") if isinstance(prepared, Mapping) else None)
        or getattr(captured, "event_id", None)
        or getattr(getattr(event, "message_obj", None), "message_id", None)
        or ""
    ).strip()
    resolved_host_ctx = (
        host_context
        or getattr(application, "host_context", None)
        or getattr(getattr(application, "controller", None), "context", None)
    )
    semantics_payload = publish_turn_semantics(
        resolved_turn_id,
        bundle,
        host_context=resolved_host_ctx,
        scope_kind=bundle.scope_kind,
    )
    if isinstance(prepared, dict):
        prepared["turn_semantics"] = semantics_payload
    if piggybacked_fields is not None and isinstance(prepared, dict) and isinstance(answers, Mapping):
        bundled_decision = _extract_bundled_group_decision(
            answers,
            facts=facts,
            store_values=store_values,
            enabled_fields=piggybacked_fields,
            elapsed_ms=elapsed_ms,
            mode=mode,
        )
        if bundled_decision is not None:
            prepared["_laya_bundle_decision"] = bundled_decision
            if service is not None:
                prepared["_laya_bundle_service"] = service

    voice_lang_suffix = (
        f" voice_lang={bundle.voice_lang}"
        if bundle.has_head("voice_lang") and bundle.voice_lang not in (None, "auto")
        else ""
    )
    logger.info(
        "[CompanionV2] Laya 单次意图路由完成 scope=%s heads=%d posture=%s media=%s tone=%s recall=%s%s elapsed_ms=%s",
        bundle.scope_kind,
        len(bundle.evaluated_heads),
        bundle.turn_posture,
        bundle.media_request,
        bundle.turn_tone,
        bundle.memory_recall_need,
        voice_lang_suffix,
        elapsed_ms,
    )
    return bundle


__all__ = [
    "DEFAULT_BUNDLE_TIMEOUT_SECONDS",
    "TURN_INTENT_BUNDLE_EXTRA",
    "get_event_turn_intent_bundle",
    "prepare_turn_intent_bundle",
]
