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
import base64
from collections.abc import Collection, Mapping
from datetime import datetime, timezone
import inspect
import logging
from time import perf_counter
from typing import Any

from companion_v2.decision.contract import CONFIGURABLE_DECISION_FIELDS, deterministic_skip_reason
from companion_v2.decision.prompt import decision_questions
from companion_v2.decision.service import LayaDecisionService, _apply_followup_confidence_gate
from companion_v2.decision.turn_intent_bundle import (
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    fit_turn_questions,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)
from companion_v2.foundation.refs import ScopeKind

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_decision import core_decision_facts, resolve_service_decision_context_limits
from .laya_client import (
    DECISION_TIER_GEMINI,
    DECISION_TIER_OFFICIAL_JEV,
    _decision_from_result,
    resolve_decision_context_limits,
)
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
    from .core_reply_context import has_narrow_expression_style_candidates

    return has_narrow_expression_style_candidates(application, context, at)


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
    # Check access & recall transcription toggle via Outcome (avoiding exception-driven
    # control flow, TaskError log spam on non-core speakers, or wasted SQLite scans).
    recall_enabled = True
    configuration = getattr(application, "configuration", None)
    now_fn = getattr(application, "now", None)
    actor = getattr(context, "actor", None)
    if configuration is not None and callable(now_fn) and actor is not None:
        try:
            from companion_v2.conversation.recall_settings import (
                GROUP as RECALL_GROUP,
                target_for as recall_target_for,
            )

            read_outcome = configuration.read(
                actor,
                target=recall_target_for(context),
                group_id=RECALL_GROUP,
                observed_at=now_fn(),
            )
            if not getattr(read_outcome, "is_success", False):
                recall_enabled = False
            else:
                values = getattr(getattr(read_outcome, "value", None), "values", None)
                if isinstance(values, Mapping):
                    recall_enabled = bool(values.get(f"{RECALL_GROUP}.transcribe_enabled", True))
        except Exception:
            recall_enabled = False
    has_recalled = False
    if recall_enabled:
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
    if decision.reply_now_confidence is not None:
        response["reply_now_confidence"] = decision.reply_now_confidence
        response["confidences"] = {"reply_now": decision.reply_now_confidence}
    if confidence_gate is not None:
        response["confidence_gate"] = confidence_gate
        if confidence_gate.get("status") == "below_threshold":
            response["reason"] = "laya_followup_confidence_below_threshold"
    return response


_TURN_BUNDLE_MAX_IMAGES = 2
_TURN_BUNDLE_MAX_IMAGE_BYTES = 6 * 1024 * 1024


def _backend_supports_multimodal_bundle(
    service: Any,
    client: Any,
    store_values: Mapping[str, Any] | None,
) -> bool:
    """Return True when the active decision backend supports multi-head multimodal inputs (e.g. GD2)."""
    if isinstance(store_values, Mapping) and store_values.get("multimodal_image_enabled", True) is False:
        return False
    mode = str((store_values or {}).get("mode") or getattr(client, "mode", "") or "").strip().lower()
    target = service if service is not None else client
    caps_getter = getattr(target, "_backend_multimodal_capabilities", None)
    caps: Mapping[str, Any] | None = None
    if callable(caps_getter) and isinstance(store_values, Mapping):
        try:
            raw_caps = caps_getter(dict(store_values))
            if isinstance(raw_caps, Mapping):
                caps = raw_caps
        except Exception:
            caps = None
    if caps is None:
        raw_caps = getattr(target, "multimodal_image_capabilities", None)
        if isinstance(raw_caps, Mapping):
            caps = raw_caps
    if isinstance(caps, Mapping):
        if caps.get("supported") is not True or caps.get("negative_cached"):
            return False
        if caps.get("single_question"):
            return False
        return True
    if mode == "gemini_decision":
        return True
    return False


def _extract_turn_input_images(
    captured: Any,
    *,
    max_images: int = _TURN_BUNDLE_MAX_IMAGES,
) -> tuple[list[dict[str, Any]], str | None]:
    """Extract up to ``max_images`` incoming user images for multimodal TurnIntentBundle.

    Smart resolution policy: ``"medium"`` (529 tok) for a single image (sharper Chinese text/memes,
    $0 extra on per-request billing) and ``"low"`` (256 tok/img) for 2-image batches.
    """
    raw_images = getattr(captured, "images", None)
    if not raw_images:
        return [], None
    collected: list[tuple[str, str]] = []
    for item in raw_images:
        if len(collected) >= max_images:
            break
        mime = ""
        b64 = ""
        if isinstance(item, str):
            text = item.strip()
            if text.startswith("data:image/") and ";base64," in text:
                header, b64 = text.split(";base64,", 1)
                mime = header[5:].strip()
        elif isinstance(item, Mapping):
            mime = str(item.get("mime_type") or item.get("mimeType") or "").strip()
            b64 = str(item.get("data") or item.get("base64") or "").strip()
            if not b64 and isinstance(item.get("data_url"), str) and ";base64," in item["data_url"]:
                header, b64 = item["data_url"].split(";base64,", 1)
                mime = header[5:].strip() if header.startswith("data:") else mime
        else:
            desc = getattr(item, "descriptor", None)
            mime = str(getattr(desc, "mime_type", "") or getattr(item, "mime_type", "") or "").strip()
            raw_bytes = getattr(item, "content", None)
            raw_b64 = getattr(item, "data_base64", None)
            if isinstance(raw_bytes, (bytes, bytearray)) and 0 < len(raw_bytes) <= _TURN_BUNDLE_MAX_IMAGE_BYTES:
                b64 = base64.b64encode(bytes(raw_bytes)).decode("ascii")
            elif isinstance(raw_b64, str) and raw_b64.strip():
                b64 = raw_b64.strip()
        if mime.lower().startswith("image/") and b64:
            collected.append((mime, b64))
    if not collected:
        return [], None
    resolution = "medium" if len(collected) == 1 else "low"
    blocks = [
        {"type": "image", "mime_type": mime, "data": b64, "resolution": resolution}
        for mime, b64 in collected
    ]
    return blocks, resolution


def _detect_piggyback_gates(
    application: Any,
    context: Any,
    *,
    scope_kind: str,
    active_capabilities: Collection[str] | Mapping[str, bool],
) -> dict[str, bool]:
    """Detect active lightweight micro-gates eligible for 0-extra-RTT TurnIntentBundle piggybacking."""
    caps_set = (
        {str(k).strip().lower() for k, v in active_capabilities.items() if v}
        if isinstance(active_capabilities, Mapping)
        else {str(item).strip().lower() for item in (active_capabilities or ())}
    )
    runtime = getattr(application, "runtime", None) if application is not None else None
    harassment_active = False
    if scope_kind == "private" and runtime is not None:
        try:
            from companion_v2.relationships import harassment as rel_harassment

            h_cfg = rel_harassment.read_settings(runtime)
            harassment_active = bool(h_cfg.get("enabled") and h_cfg.get("judge_enabled"))
        except Exception:
            harassment_active = False
    group_repeat_active = False
    if scope_kind == "group" and runtime is not None and context is not None:
        try:
            from companion_v2.conversation.participation import group_participation_settings

            gp_cfg = group_participation_settings(runtime, context)
            group_repeat_active = bool(gp_cfg.get("enable_group_repeat_follow", gp_cfg.get("group_repeat_enabled")))
        except Exception:
            group_repeat_active = False
    return {
        "include_harassment_triage": harassment_active,
        "include_qq_reaction_emoji": "qq_reaction" in caps_set,
        "include_group_repeat_worthy": group_repeat_active,
        "include_sticker_appropriate": "reactions" in caps_set,
    }


def _supports_classify_kwarg(fn: Any, kwarg: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return kwarg in sig.parameters or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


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
    include_harassment_triage: bool | None = None,
    include_qq_reaction_emoji: bool | None = None,
    include_group_repeat_worthy: bool | None = None,
    include_sticker_appropriate: bool | None = None,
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
                collect_limits = resolve_service_decision_context_limits(
                    local_service if local_service is not None else client,
                    fallback_values=store_vals,
                )
                try:
                    facts_val = core_decision_facts(
                        event, synth_prepared, application, at=now, context_limits=collect_limits,
                    )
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
            from companion_v2.sources.dependencies import validation_batch

            with read_snapshot(), validation_batch(runtime, now):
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

    ctx_limits = (
        resolve_decision_context_limits(
            store_values,
            astrbot_context=getattr(service, "astrbot_context", None),
        )
        if isinstance(store_values, Mapping) and store_values
        else resolve_service_decision_context_limits(service if service is not None else client)
    )
    active_tier = str(ctx_limits.get("tier") or "")

    limit = (service.turn_question_limit(store_values or {}) if isinstance(service, LayaDecisionService)
             else getattr(service or client, "max_questions", None))
    if type(limit) is not int or limit <= 0:
        limit = None

    # Conditionally piggyback active lightweight micro-gates into the single
    # TurnIntentBundle call (0 extra HTTP requests) when backend has headroom
    # (GD2 128-head, official Jev 64-head shared-prefix, or >=24q provider).
    has_piggyback_headroom = (
        active_tier in {DECISION_TIER_GEMINI, DECISION_TIER_OFFICIAL_JEV}
        or (limit is not None and limit >= 24)
    )
    detected_piggyback = (
        await asyncio.to_thread(
            _detect_piggyback_gates,
            application,
            context,
            scope_kind=scope_kind,
            active_capabilities=caps,
        )
        if has_piggyback_headroom
        else {}
    )
    eff_harassment = (
        bool(include_harassment_triage)
        if include_harassment_triage is not None
        else bool(detected_piggyback.get("include_harassment_triage"))
    )
    eff_qq_react = (
        bool(include_qq_reaction_emoji)
        if include_qq_reaction_emoji is not None
        else bool(detected_piggyback.get("include_qq_reaction_emoji"))
    )
    eff_group_repeat = (
        bool(include_group_repeat_worthy)
        if include_group_repeat_worthy is not None
        else bool(detected_piggyback.get("include_group_repeat_worthy"))
    )
    eff_sticker_app = (
        bool(include_sticker_appropriate)
        if include_sticker_appropriate is not None
        else bool(detected_piggyback.get("include_sticker_appropriate"))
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
        include_harassment_triage=eff_harassment,
        include_qq_reaction_emoji=eff_qq_react,
        include_group_repeat_worthy=eff_group_repeat,
        include_sticker_appropriate=eff_sticker_app,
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

    selected = fit_turn_questions(questions, limit, recent_sticker=recent_sticker)
    plan = {"count": len(selected), "limit": limit, "asked": list(selected),
            "omitted": [key for key in questions if key not in selected]}
    questions = selected
    if isinstance(prepared, dict):
        prepared["_laya_question_plan"] = plan
    if piggybacked_fields is not None:
        piggybacked_fields = {key: active and key in questions for key, active in piggybacked_fields.items()}

    # [ROI #2] When user sent 1-2 images and backend supports multi-head multimodal
    # (e.g. GD2), attach them directly into the exact same TurnIntentBundle pass.
    turn_images: list[dict[str, Any]] = []
    turn_image_resolution: str | None = None
    if (facts.get("has_image") or getattr(captured, "images", None)) and _backend_supports_multimodal_bundle(
        service, client, store_values,
    ):
        turn_images, turn_image_resolution = await asyncio.to_thread(_extract_turn_input_images, captured)
    bundle_context = {
        "rest_or_busy_active": rest_busy,
        "prior_closing_active": prior_closing,
        "has_recent_sticker": recent_sticker,
        "narrow_style_rules_present": narrow_style,
        "pending_host_signals": list(host_signals) if isinstance(host_signals, (list, tuple, set, frozenset)) else [],
        **({"turn_images_attached": len(turn_images)} if turn_images else {}),
    }
    model_state = render_turn_intent_state(
        facts, questions, bundle_context=bundle_context, context_limits=ctx_limits,
    )
    started = perf_counter()

    def _build_classify_kwargs(classify_fn: Any, *, include_plan: bool, include_images: bool) -> dict[str, Any]:
        kw: dict[str, Any] = {"timeout_seconds": timeout_seconds}
        if include_plan:
            kw["question_plan"] = plan
        if include_images and turn_images and _supports_classify_kwarg(classify_fn, "images"):
            kw["images"] = turn_images
            if turn_image_resolution and _supports_classify_kwarg(classify_fn, "image_resolution"):
                kw["image_resolution"] = turn_image_resolution
        return kw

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
            if isinstance(service, LayaDecisionService):
                # Let the service own its deadline so timeout is recorded exactly once.
                response = await classify(
                    model_state,
                    questions,
                    **_build_classify_kwargs(classify, include_plan=True, include_images=True),
                )
                if (
                    turn_images
                    and isinstance(response, Mapping)
                    and response.get("status") == "skipped"
                    and response.get("reason") == "laya_multimodal_unsupported"
                ):
                    response = await classify(
                        model_state,
                        questions,
                        **_build_classify_kwargs(classify, include_plan=True, include_images=False),
                    )
            else:
                coro = classify(
                    model_state,
                    questions,
                    **_build_classify_kwargs(classify, include_plan=False, include_images=True),
                )
                response = await (asyncio.wait_for(coro, timeout=timeout_seconds)
                                  if timeout_seconds is not None and timeout_seconds > 0 else coro)
                if (
                    turn_images
                    and isinstance(response, Mapping)
                    and response.get("status") == "skipped"
                    and response.get("reason") == "laya_multimodal_unsupported"
                ):
                    coro = classify(
                        model_state,
                        questions,
                        **_build_classify_kwargs(classify, include_plan=False, include_images=False),
                    )
                    response = await (asyncio.wait_for(coro, timeout=timeout_seconds)
                                      if timeout_seconds is not None and timeout_seconds > 0 else coro)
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
            try:
                coro = classify(
                    model_state,
                    questions,
                    **_build_classify_kwargs(classify, include_plan=False, include_images=True),
                )
                raw = await (
                    asyncio.wait_for(coro, timeout=timeout_seconds)
                    if timeout_seconds is not None and timeout_seconds > 0
                    else coro
                )
            except Exception as mm_err:
                if turn_images and getattr(mm_err, "code", None) == "laya_multimodal_unsupported":
                    coro = classify(
                        model_state,
                        questions,
                        **_build_classify_kwargs(classify, include_plan=False, include_images=False),
                    )
                    raw = await (
                        asyncio.wait_for(coro, timeout=timeout_seconds)
                        if timeout_seconds is not None and timeout_seconds > 0
                        else coro
                    )
                else:
                    raise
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
