"""Host orchestration for passive chat anti-monotony guard and 3-mode posture assist.

Runs strictly before ``inject_core_turn_notes`` on passive private and group
replies.

KV-cache invariant:
* Never modifies ``req.system_prompt`` or ``stable_prompt_instruction``.
* On healthy turns (no Tier 1 streak triggered), writes ``""`` so
  ``set_turn_context`` appends zero content parts (**0 extra tokens**, 0ms,
  and 0 external calls).
* On monotony-triggered turns, writes one crisp single-line cue into
  ``state["_turn_notes"]["passive_cadence"]``, delivered as a temporary
  user-side ``TextPart`` via ``inject_core_turn_notes``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timezone
import inspect
import json
import logging
from time import perf_counter
from types import SimpleNamespace
from typing import Any

from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger,
    PromptMaterial,
    PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.passive_cadence import (
    LLM_POSTURE_SYSTEM_PROMPT,
    POSTURES,
    PassiveCadenceSettings,
    build_llm_posture_prompt,
    build_same_target_antirepeat_cue,
    compose_cadence_cue,
    detect_passive_cadence_streaks,
    parse_llm_posture_response,
    visible_text,
)
from companion_v2.conversation.reply_settings import GROUP as REPLY_SETTINGS_GROUP
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskContext, digest, require, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.models import ModelEnvelope

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .turn_intent_router import get_event_turn_intent_bundle


logger = logging.getLogger(__name__)
_PRESENTATION_PREFIX = REPLY_SETTINGS_GROUP + "."
DEFAULT_JEV_TIMEOUT_SECONDS = 1.5
DEFAULT_LLM_TIMEOUT_SECONDS = 2.5
ROUTED_LLM_TASK_KINDS: tuple[str, ...] = (
    "role.expression.review",
    "proactive.judge",
    "conversation.reply",
)
_ROUTED_LLM_TASK_LABELS = {
    "role.expression.review": "回复表达复核",
    "proactive.judge": "主动联系复核",
    "conversation.reply": "对话回复",
}


def _posture_from_turn_intent_bundle(event: Any, prepared: Any, *, signals: Any) -> str | None:
    """Map an already-computed ``TurnIntentBundle.turn_posture`` with 0 extra LLM/JEV calls."""
    raw_bundle = None
    if isinstance(prepared, Mapping):
        raw_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    bundle = coerce_turn_intent_bundle(raw_bundle)
    if bundle is None or not bundle.is_laya_bundle:
        bundle = get_event_turn_intent_bundle(event)
    if bundle is None or not bundle.is_laya_bundle or not bundle.has_head("turn_posture"):
        return None
    turn_posture = bundle.turn_posture
    help_request = bundle.has_head("group_mood") and bundle.group_mood == "help_request"
    if turn_posture == "distressed":
        return "emotional_comfort"
    if turn_posture == "hostile":
        return "emotional_comfort"
    if turn_posture == "serious":
        if help_request or getattr(signals, "looks_practical_by_rules", False):
            return "practical_task"
        if bundle.has_head("turn_tone") and bundle.turn_tone in {"stressed", "upset"}:
            return "emotional_comfort"
        return "practical_task"
    if turn_posture in {"casual", "playful"}:
        if help_request or getattr(signals, "looks_practical_by_rules", False):
            return "practical_task"
        if turn_posture == "casual" and getattr(signals, "current_user_chars", 999) <= 4:
            return "brief_ack"
        return "casual_banter"
    return None


def _elapsed_ms(started: float) -> int:
    return round(max(0.0, perf_counter() - started) * 1000)


def _merge_adjacent_turns(items: list[dict[str, str]]) -> tuple[tuple[str, ...], tuple[str, ...], list[dict[str, str]]]:
    """Merge consecutive segmented bubbles from the same speaker/round into logical turns.

    Empty/media-only user turns are preserved as ``text=""`` barriers in ``dialogue_view``
    so a later assistant reply cannot look adjacent to an older visible user message.
    """
    merged: list[dict[str, str]] = []
    for entry in items:
        role = entry.get("role")
        text = visible_text(str(entry.get("text") or ""))
        round_key = str(entry.get("round_key") or "")
        if role not in ("user", "assistant"):
            continue
        if not text:
            if role != "user":
                continue
            same_round = bool(round_key) and bool(merged) and (
                merged[-1]["role"] == "user" and merged[-1].get("round_key") == round_key
            )
            if not same_round:
                merged.append({"role": role, "text": "", "round_key": round_key})
            continue
        if (
            merged
            and merged[-1]["role"] == role
            and (
                (round_key and merged[-1].get("round_key") == round_key)
                or (not round_key and not merged[-1].get("round_key") and merged[-1]["text"])
                or role == "assistant"
            )
        ):
            merged[-1]["text"] = f"{merged[-1]['text']}\n{text}" if merged[-1]["text"] else text
            if round_key:
                merged[-1]["round_key"] = round_key
        else:
            merged.append({"role": role, "text": text, "round_key": round_key})

    assistant_turns = tuple(item["text"] for item in merged if item["role"] == "assistant" and item["text"])[-5:]
    user_turns = tuple(item["text"] for item in merged if item["role"] == "user" and item["text"])[-5:]
    dialogue_view = [{"role": item["role"], "text": item["text"]} for item in merged[-6:]]
    return assistant_turns, user_turns, dialogue_view


def _extract_part_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        chunks: list[str] = []
        for part in content:
            if isinstance(part, str):
                chunks.append(part)
            elif isinstance(part, Mapping):
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
            else:
                if getattr(part, "type", None) == "text" and isinstance(getattr(part, "text", None), str):
                    chunks.append(part.text)
        return "\n".join(chunks)
    return ""


def _turns_from_request_contexts(req: Any) -> tuple[tuple[str, ...], tuple[str, ...], list[dict[str, str]]]:
    """Fallback history extraction from ``req.contexts`` when V2 history is absent."""
    contexts = getattr(req, "contexts", None)
    if not isinstance(contexts, (list, tuple)):
        return (), (), []
    from companion_v2.conversation.begin_dialogs_isolation import strip_synthetic_begin_dialogs

    filtered_contexts = strip_synthetic_begin_dialogs(contexts)
    items: list[dict[str, str]] = []
    start_idx = max(0, len(filtered_contexts) - 24)
    for idx in range(start_idx, len(filtered_contexts)):
        message = filtered_contexts[idx]
        if isinstance(message, Mapping):
            if message.get("_no_save") or message.get("_turn_continuation"):
                continue
            role = message.get("role")
            raw_content = message.get("content")
        else:
            if getattr(message, "_no_save", False) or getattr(message, "_turn_continuation", False):
                continue
            role = getattr(message, "role", None)
            raw_content = getattr(message, "content", None)
        if role not in ("user", "assistant"):
            continue
        text = _extract_part_text(raw_content)
        items.append({"role": role, "text": text, "round_key": ""})
    return _merge_adjacent_turns(items)


def _read_recent_turns_sync(
    application: Any,
    context: Any,
    event_id: str | None,
    at: datetime,
    *,
    channel: str,
) -> tuple[tuple[str, ...], tuple[str, ...], list[dict[str, str]]]:
    """Read up to the last 5 sent assistant turns (plus user context) from V2 history."""
    if application is None or not isinstance(context, TaskContext):
        return (), (), []
    from .core_reply_decision import resolve_application_decision_context_limits

    ctx_limits = resolve_application_decision_context_limits(application, context)
    eff_private = max(6, int(ctx_limits.get("private_messages") or 6))
    eff_priv_chars = max(360, int(ctx_limits.get("private_msg_chars") or 360))
    eff_group = max(18, int(ctx_limits.get("group_messages") or 18))
    if channel == "private":
        priv_fetch_limit = max(14, eff_private + 2)
        priv_fetch_chars = max(5000, eff_private * max(480, eff_priv_chars + 120))
        background_history = getattr(application, "background_history", None)
        if background_history is not None:
            try:
                from companion_v2.conversation.private_history import PrivateConversationHistory

                history = PrivateConversationHistory(background_history)
                snapshot = history.capture(
                    context, at, limit=priv_fetch_limit, max_chars=priv_fetch_chars,
                    exclude_event_id=event_id, action="conversation.reply",
                )
                rows = history.read(
                    snapshot, context, at, action="conversation.reply", round_metadata=True,
                )
                items = [
                    {
                        "role": str(item.get("role") or ""),
                        "text": str(item.get("text") or ""),
                        "round_key": str(item.get("_history_round") or ""),
                    }
                    for item in rows
                    if isinstance(item, Mapping)
                ]
                return _merge_adjacent_turns(items)
            except Exception as error:
                logger.debug("[CompanionV2] 防单调私聊历史读取降级 error_type=%s", type(error).__name__)
        messages = getattr(application, "messages", None)
        if messages is not None:
            try:
                from companion_v2.conversation.native_history import dialogue

                require(messages.tasks.authorize_context(context, action="conversation.reply", observed_at=at))
                rows = dialogue(messages, context, at, limit=priv_fetch_limit, max_chars=priv_fetch_chars)
                items = [
                    {
                        "role": str(item.get("speaker") or ""),
                        "text": str(item.get("text") or ""),
                        "round_key": str(item.get("turn_id") or ""),
                    }
                    for item in rows
                    if isinstance(item, Mapping)
                ]
                return _merge_adjacent_turns(items)
            except Exception as error:
                logger.debug("[CompanionV2] 防单调原生私聊历史降级 error_type=%s", type(error).__name__)
        return (), (), []

    # Group chat: inspect this authorized group's actual bot send returns + recent inputs across all speakers.
    messages = getattr(application, "messages", None)
    if messages is None:
        return (), (), []
    try:
        from companion_v2.conversation.native_history import body, group_body, group_rows, reference, rows as native_rows
        from companion_v2.execution.models import TaskError

        require(messages.tasks.authorize_context(context, action="conversation.reply", observed_at=at))
        use_group = getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP
        grp_fetch_limit = max(20, eff_group + 4)
        candidates = (
            group_rows(messages.runtime, context, end=stamp(at), limit=grp_fetch_limit)
            if use_group
            else native_rows(messages.runtime, context, end=stamp(at), limit=max(18, eff_private + 4))
        )
        items: list[dict[str, str]] = []
        for row in reversed(candidates):
            if event_id and row["event_id"] == event_id:
                continue
            try:
                item = (
                    group_body(messages, row, context, at)
                    if use_group
                    else body(messages, reference(row), context, at)
                )
            except (TaskError, ValueError, KeyError, TypeError):
                continue
            role = item.get("role")
            text = str(item.get("text") or "")
            if role not in ("user", "assistant"):
                continue
            turn_key = str(row["turn_id"] or "") if "turn_id" in row.keys() else ""
            items.append({"role": role, "text": text, "round_key": turn_key})
        return _merge_adjacent_turns(items)
    except Exception as error:
        logger.debug("[CompanionV2] 防单调群聊历史读取降级 error_type=%s", type(error).__name__)
        return (), (), []


def _read_cadence_settings_sync(application: Any, context: Any, prepared: Mapping, at: datetime) -> PassiveCadenceSettings:
    override = prepared.get("passive_cadence_settings")
    if isinstance(override, PassiveCadenceSettings):
        return override
    if isinstance(override, Mapping):
        try:
            return PassiveCadenceSettings.from_values(override)
        except Exception:
            return PassiveCadenceSettings()
    owner = getattr(application, "reply_settings", None)
    if owner is None or not isinstance(context, TaskContext):
        return PassiveCadenceSettings()
    try:
        snapshot = owner.snapshot(context.actor, context, at)
        values = {
            key.removeprefix(_PRESENTATION_PREFIX): value
            for key, value in snapshot.values.items()
        }
        return PassiveCadenceSettings.from_values(values)
    except Exception as error:
        logger.debug("[CompanionV2] 防单调配置读取降级 error_type=%s", type(error).__name__)
        return PassiveCadenceSettings()


def _resolve_current_user_text(event: Any, prepared: Mapping, req: Any) -> str:
    native = prepared.get("native_input")
    for candidate in (
        prepared.get("text"),
        getattr(native, "group_message_text", None),
        getattr(native, "text", None),
        getattr(req, "prompt", None),
        getattr(event, "message_str", None),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


async def _classify_posture_via_jev(
    application: Any,
    context: Any,
    *,
    channel: str,
    current_user_text: str,
    recent_dialogue: list[dict[str, str]],
    event_ref: str | None = None,
    timeout_seconds: float | None = None,
) -> str | None:
    """Use configured Laya/JEV service for ~30ms float32-safe posture tagging.

    Silently returns ``None`` whenever Laya/JEV is unconfigured, disabled,
    warming up, unreachable, or times out — never spending paid LLM tokens.
    """
    resolver = getattr(application, "laya_decision_resolver", None)
    if not callable(resolver) or not current_user_text.strip():
        return None
    try:
        service = resolver(context)
    except Exception:
        return None
    if service is None:
        return None
    classifier = getattr(service, "classify_passive_posture", None)
    if not callable(classifier):
        return None

    configured_timeout = None
    store = getattr(service, "store", None)
    if store is not None and callable(getattr(store, "raw", None)):
        try:
            values = store.raw()
            if not values.get("enabled"):
                return None
            raw_configured = values.get("timeout_seconds")
            if type(raw_configured) in (int, float) and raw_configured > 0:
                configured_timeout = float(raw_configured)
        except Exception:
            return None
    if timeout_seconds is not None and timeout_seconds > 0:
        budget = max(0.1, float(timeout_seconds))
    elif configured_timeout is not None:
        budget = max(0.1, configured_timeout)
    else:
        budget = DEFAULT_JEV_TIMEOUT_SECONDS

    set_trace = getattr(service, "set_trace", None)
    if callable(set_trace):
        try:
            set_trace(event_ref=event_ref, source="passive_cadence")
        except Exception:
            pass

    from .core_reply_decision import resolve_service_decision_context_limits

    has_real_ctx = (
        getattr(service, "context_limits", None) is not None
        or getattr(service, "store", None) is not None
    )
    ctx_limits = resolve_service_decision_context_limits(service) if has_real_ctx else None
    is_group_scope = channel == "group"
    eff_limit = (
        max(4, int(ctx_limits["group_messages" if is_group_scope else "private_messages"]))
        if isinstance(ctx_limits, dict)
        else 4
    )
    eff_chars = (
        max(240, int(ctx_limits["group_msg_chars" if is_group_scope else "private_msg_chars"]))
        if isinstance(ctx_limits, dict)
        else 240
    )
    facts = {
        "scope_kind": "group" if is_group_scope else "private",
        "user_text": visible_text(current_user_text)[:1200],
        "recent_dialogue": [
            {"role": item["role"], "text": item["text"][:eff_chars]}
            for item in recent_dialogue[-eff_limit:]
        ],
    }
    try:
        result = await asyncio.wait_for(
            classifier(facts, timeout_seconds=budget),
            timeout=budget + 0.15,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] Laya JEV 姿态分类降级本地规则 code=%s",
                     getattr(error, "code", type(error).__name__))
        return None
    if isinstance(result, Mapping) and result.get("status") == "ok":
        posture = result.get("turn_posture")
        if isinstance(posture, str) and posture in POSTURES:
            return posture
    return None


def _unwrap_router_provider(provider: Any) -> Any:
    """Return an AstrBot native provider supporting ``text_chat`` if wrapped."""
    if provider is None:
        return None
    native = getattr(provider, "native", None)
    if native is not None and callable(getattr(native, "text_chat", None)):
        return native
    gen = getattr(provider, "generate", None)
    owner = getattr(gen, "__self__", None)
    if owner is not None:
        owner_native = getattr(owner, "native", None)
        if owner_native is not None and callable(getattr(owner_native, "text_chat", None)):
            return owner_native
    if callable(getattr(provider, "text_chat", None)):
        return provider
    return None


def _select_routed_llm_chain(application: Any, context: Any, at: datetime) -> tuple[str, str, tuple[Any, ...]]:
    """Resolve an existing Task Model Router route (``模型与连接 → 任务路由``)."""
    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    if router is None or not isinstance(context, TaskContext):
        return "", "", ()
    profiles = getattr(router, "profiles", None) or {}
    selector = getattr(router, "selected_route", None)
    if not callable(selector):
        return "", "", ()
    stub_request = SimpleNamespace(event=SimpleNamespace(), context=SimpleNamespace(materials=()))
    for kind in ROUTED_LLM_TASK_KINDS:
        if kind not in profiles:
            continue
        try:
            _provider_id, model, providers = selector(context, kind, stub_request, at=at)
            if providers:
                return kind, str(model or ""), tuple(providers)
        except Exception:
            continue
    return "", "", ()


async def _invoke_native_text_chat(
    native: Any,
    *,
    user_prompt: str,
    model: str = "",
    max_tokens: int = 64,
) -> str:
    kwargs: dict[str, Any] = {
        "prompt": user_prompt,
        "system_prompt": LLM_POSTURE_SYSTEM_PROMPT,
    }
    effective_tokens = max(1, int(max_tokens))
    try:
        response = await native.text_chat(**kwargs, max_tokens=effective_tokens, **({"model": model} if model else {}))
    except TypeError:
        try:
            response = await native.text_chat(**kwargs)
        except TypeError:
            response = await native.text_chat(prompt=LLM_POSTURE_SYSTEM_PROMPT + "\n" + user_prompt)
    raw_text = getattr(response, "completion_text", response)
    if inspect.isawaitable(raw_text):
        raw_text = await raw_text
    return str(raw_text or "")


async def _invoke_local_provider(provider: Any, context: TaskContext, *, user_prompt: str,
                                 model: str, at: datetime, application: Any = None,
                                 reasoning_policy: str = "inherit",
                                 max_output_tokens: int | None = None) -> str:
    from companion_v2.model_gateway.aux_dispatch import build_live_aux_fence

    trigger = BackgroundPromptTrigger(
        digest(["passive-cadence", context.key, user_prompt]),
        context.actor.principal,
        context.scope,
        at,
    )
    prompt_request = PromptRequest(
        trigger,
        LLM_POSTURE_SYSTEM_PROMPT,
        SealedForegroundContext(
            (PromptMaterial("conversation.passive_cadence", "cadence_posture_input", user_prompt),),
            (),
            (),
        ),
        LLM_POSTURE_SYSTEM_PROMPT,
        context.role_binding,
        output_format="role_expression_review",
        response_schema_json=json.dumps({
            "type": "object",
            "required": ["posture"],
            "additionalProperties": False,
            "properties": {"posture": {"type": "string", "enum": sorted(POSTURES)}},
        }),
    )
    live_fence = build_live_aux_fence(
        runtime=getattr(application, "runtime", None),
        tasks=getattr(application, "tasks", None),
    )
    if type(max_output_tokens) is int and max_output_tokens > 0:
        resolved_budget = max_output_tokens
    else:
        resolved_budget = min(128, int(getattr(provider, "maximum_output_tokens", 128) or 128))
    envelope = ModelEnvelope(
        prompt_request,
        LLM_POSTURE_SYSTEM_PROMPT,
        resolved_budget,
        "passive-cadence",
        model_override=model,
        provider_capabilities=getattr(provider, "capabilities", ("text",)),
        before_dispatch=live_fence,
        reasoning_policy=reasoning_policy,
    )
    response = await provider.generate(envelope)
    draft = getattr(response, "draft", None)
    if draft is not None and isinstance(getattr(draft, "text", None), str):
        return draft.text
    captured = getattr(response, "captured_output", None)
    if captured is not None:
        captured_text = getattr(captured, "text", None)
        if not isinstance(captured_text, str):
            captured_text = getattr(captured, "raw_text", None)
        if isinstance(captured_text, str):
            return captured_text
    return ""


async def _classify_posture_via_routed_llm(
    application: Any,
    context: Any,
    *,
    channel: str,
    current_user_text: str,
    recent_dialogue: list[dict[str, str]],
    at: datetime,
    timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
) -> tuple[str | None, str]:
    """Reuse existing Task Model Router (``模型与连接 → 任务路由``) for posture assist."""
    if not current_user_text.strip():
        return None, ""
    kind, primary_model, providers = _select_routed_llm_chain(application, context, at)
    if not providers:
        return None, ""
    user_prompt = build_llm_posture_prompt(
        channel=channel,
        current_user_text=current_user_text,
        recent_dialogue=recent_dialogue,
    )
    from companion_v2.model_gateway.aux_dispatch import (
        adapt_aux_llm_output_tokens,
        adapt_aux_llm_timeout,
        prefer_fast_non_thinking_providers,
        resolve_aux_reasoning_policy,
        resolve_aux_thinking_output_cap,
    )
    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    primary_binding = getattr(providers[0], "binding", None)
    primary_provider_id = str(getattr(primary_binding, "provider", "") or getattr(providers[0], "provider_id", "") or "")
    effective_reasoning_policy = resolve_aux_reasoning_policy(
        router,
        context,
        kind,
        selected_provider_id=primary_provider_id,
        at=at,
    )
    thinking_output_cap = resolve_aux_thinking_output_cap(router, context, kind)
    ordered = prefer_fast_non_thinking_providers(
        providers,
        primary_model=primary_model,
        reasoning_policy=effective_reasoning_policy,
    )
    first_provider, first_model = ordered[0]
    effective_budget = adapt_aux_llm_timeout(
        timeout_seconds,
        first_provider,
        model_name=first_model or getattr(first_provider, "model", ""),
        thinking_floor=15.0,
        max_timeout=25.0,
    )
    deadline = perf_counter() + max(0.2, float(effective_budget))
    for local_provider, cand_model in ordered:
        remaining = deadline - perf_counter()
        if remaining <= 0.05:
            break
        native = _unwrap_router_provider(local_provider)
        target_model = cand_model or getattr(local_provider, "model", "")
        try:
            if native is not None:
                native_budget = adapt_aux_llm_output_tokens(
                    64,
                    local_provider,
                    model_name=target_model,
                    reasoning_policy=effective_reasoning_policy,
                    thinking_output_cap=thinking_output_cap,
                )
                raw = await asyncio.wait_for(
                    _invoke_native_text_chat(
                        native,
                        user_prompt=user_prompt,
                        model=cand_model,
                        max_tokens=native_budget,
                    ),
                    timeout=remaining,
                )
            elif callable(getattr(local_provider, "generate", None)):
                local_budget = adapt_aux_llm_output_tokens(
                    128,
                    local_provider,
                    model_name=target_model,
                    reasoning_policy=effective_reasoning_policy,
                    thinking_output_cap=thinking_output_cap,
                )
                raw = await asyncio.wait_for(
                    _invoke_local_provider(local_provider, context, user_prompt=user_prompt,
                                           model=cand_model, at=at, application=application,
                                           reasoning_policy=effective_reasoning_policy,
                                           max_output_tokens=local_budget),
                    timeout=remaining,
                )
            else:
                continue
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2] 任务路由姿态分类降级 kind=%s error_type=%s",
                         kind, type(error).__name__)
            continue
        posture = parse_llm_posture_response(raw)
        if posture is not None:
            return posture, kind
    return None, kind


def passive_cadence_status(*, data_root=None, router=None) -> dict[str, Any]:
    """Return secret-free readiness metadata for the Cottage expression page."""
    from .private_semantic_debounce import _laya_readiness

    laya = _laya_readiness(data_root)
    profiles = getattr(router, "profiles", None) or {}
    route_kind = next((kind for kind in ROUTED_LLM_TASK_KINDS if kind in profiles), "")
    return {
        "laya": laya,
        "llm": {
            "ready": bool(route_kind),
            "task_kind": route_kind,
            "task_label": _ROUTED_LLM_TASK_LABELS.get(route_kind, ""),
        },
    }


async def prefetch_core_reply_passive_cadence_io(
    event: Any,
    req: Any = None,
    *,
    application: Any = None,
    now=None,
    jev_timeout_seconds: float = DEFAULT_JEV_TIMEOUT_SECONDS,
    llm_timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
) -> dict[str, Any] | None:
    """Pure read-only cadence IO prefetch (never mutates ``event``, ``req``, or ``state``)."""
    started = perf_counter()
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if hasattr(event, "get_extra") else None
    if not isinstance(state, Mapping):
        return None
    prepared = state.get("prepared")
    if not isinstance(prepared, Mapping):
        return None
    if state.get("_passive_cadence_prepared") is prepared and isinstance(state.get("_passive_cadence_result"), dict):
        return None
    group_admission = prepared.get("group_admission") or {}
    if prepared.get("channel") == "group" and group_admission.get("reason") == "repeat":
        return {
            "status": "skipped", "reason": "group_repeat",
            "triggered": False, "cue": None, "engine": "auto_jev",
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }

    context = prepared.get("context")
    native = prepared.get("native_input")
    at = getattr(native, "at", None)
    if not isinstance(at, datetime):
        at = now() if callable(now) else datetime.now(timezone.utc)
    channel = "group" if prepared.get("channel") == "group" else "private"
    event_id = prepared.get("event_id") or getattr(native, "event_id", None)
    current_user_text = _resolve_current_user_text(event, prepared, req)

    def _load_sync():
        cfg = _read_cadence_settings_sync(application, context, prepared, at)
        if not cfg.enabled:
            return cfg, (), (), []
        assistant_turns, user_turns, dialogue_view = _read_recent_turns_sync(
            application, context, event_id, at, channel=channel,
        )
        return cfg, assistant_turns, user_turns, dialogue_view

    settings, assistant_turns, user_turns, dialogue_view = await asyncio.to_thread(_load_sync)
    if not settings.enabled:
        return {
            "status": "disabled", "reason": "disabled",
            "triggered": False, "cue": None, "engine": settings.engine,
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }

    if not assistant_turns and req is not None:
        assistant_turns, user_turns, dialogue_view = _turns_from_request_contexts(req)

    signals = detect_passive_cadence_streaks(
        assistant_turns,
        current_user_text=current_user_text,
        recent_user_turns=user_turns,
        dialogue_view=dialogue_view,
        reply_length_preference=settings.reply_length_preference,
        opener_diversity_enabled=settings.opener_diversity_enabled,
    )

    if not signals.needs_posture_check:
        return {
            "status": "ok",
            "triggered": False,
            "cue": None,
            "engine": settings.engine,
            "engine_used": "none",
            "posture": None,
            "reasons": (),
            "inspected_turns": signals.inspected_assistant_turns,
            "elapsed_ms": _elapsed_ms(started),
        }

    posture: str | None = None
    engine_used = "rules_only"
    routed_task_kind = ""
    if settings.engine in ("auto_jev", "llm"):
        bundled_posture = _posture_from_turn_intent_bundle(event, prepared, signals=signals)
        if bundled_posture is not None:
            posture = bundled_posture
            engine_used = "laya_bundle"
    if posture is None and settings.engine == "auto_jev":
        posture = await _classify_posture_via_jev(
            application,
            context,
            channel=channel,
            current_user_text=current_user_text,
            recent_dialogue=dialogue_view,
            event_ref=prepared.get("event_ref") or prepared.get("turn_id"),
            timeout_seconds=jev_timeout_seconds,
        )
        engine_used = "jev" if posture is not None else "rules_fallback"
    elif posture is None and settings.engine == "llm":
        posture, routed_task_kind = await _classify_posture_via_routed_llm(
            application,
            context,
            channel=channel,
            current_user_text=current_user_text,
            recent_dialogue=dialogue_view,
            at=at,
            timeout_seconds=llm_timeout_seconds,
        )
        engine_used = "llm" if posture is not None else "rules_fallback"

    cue = compose_cadence_cue(signals, posture=posture)
    effective_reasons = signals.effective_reasons(posture)
    return {
        "status": "ok",
        "triggered": bool(cue),
        "cue": cue,
        "engine": settings.engine,
        "engine_used": engine_used,
        "routed_task_kind": routed_task_kind or None,
        "posture": posture,
        "reasons": effective_reasons,
        "inspected_turns": signals.inspected_assistant_turns,
        "elapsed_ms": _elapsed_ms(started),
    }


def _apply_same_target_antirepeat_note(
    event: Any,
    prepared: Mapping[str, Any],
    notes: dict[str, Any],
    event_id: Any,
) -> None:
    """Apply Zone C same-target anti-repeat cue without mutating state during read-only prefetch."""
    pres_map = prepared.get("presentation_settings")
    outbound_map = prepared.get("outbound_settings")
    antirepeat_on = bool(
        (isinstance(pres_map, Mapping) and pres_map.get("same_target_antirepeat_enabled") is True)
        or (isinstance(outbound_map, Mapping) and outbound_map.get("same_target_antirepeat_enabled") is True)
    )
    if antirepeat_on and event_id:
        from .core_reply_outbound import _group_scroll_key, same_target_reply_tracker

        scope_id_key = _group_scroll_key(event, prepared) or str(getattr(event, "unified_msg_origin", "") or "")
        prev_for_target = same_target_reply_tracker().lookup(scope_id_key, str(event_id))
        if prev_for_target:
            notes["same_target_antirepeat"] = build_same_target_antirepeat_cue(
                prev_for_target, target_message_id=str(event_id),
            )
        else:
            notes["same_target_antirepeat"] = ""
    else:
        notes.pop("same_target_antirepeat", None)


async def prepare_core_reply_passive_cadence(
    event: Any,
    req: Any = None,
    *,
    application: Any = None,
    now=None,
    jev_timeout_seconds: float = DEFAULT_JEV_TIMEOUT_SECONDS,
    llm_timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    prefetched: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate Tier 1 streaks (+ optional Tier 2 posture) and set ``_turn_notes['passive_cadence']``."""
    started = perf_counter()
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if hasattr(event, "get_extra") else None
    if not isinstance(state, dict):
        return {
            "status": "skipped", "reason": "no_core_reply_state",
            "triggered": False, "cue": None, "engine": "auto_jev",
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }
    prepared = state.get("prepared")
    notes = state.setdefault("_turn_notes", {})
    if not isinstance(notes, dict):
        notes = {}
        state["_turn_notes"] = notes

    if not isinstance(prepared, Mapping):
        notes["passive_cadence"] = ""
        return {
            "status": "skipped", "reason": "no_prepared",
            "triggered": False, "cue": None, "engine": "auto_jev",
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }

    # Reuse the per-turn result across multi-step tool loop iterations.
    if state.get("_passive_cadence_prepared") is prepared and isinstance(state.get("_passive_cadence_result"), dict):
        cached = state["_passive_cadence_result"]
        notes["passive_cadence"] = str(cached.get("cue") or "")
        return cached

    if isinstance(prefetched, dict):
        native_pf = prepared.get("native_input")
        event_id_pf = prepared.get("event_id") or getattr(native_pf, "event_id", None)
        _apply_same_target_antirepeat_note(event, prepared, notes, event_id_pf)
        result = prefetched
        cue = result.get("cue")
        notes["passive_cadence"] = str(cue or "")
        state["_passive_cadence_prepared"] = prepared
        state["_passive_cadence_result"] = result
        channel = "group" if prepared.get("channel") == "group" else "private"
        if cue:
            logger.info(
                "[CompanionV2] 日常防单调节奏触发 event_ref=%s channel=%s engine=%s used=%s posture=%s reasons=%s elapsed_ms=%s",
                prepared.get("event_ref"), channel, result.get("engine"), result.get("engine_used"),
                result.get("posture") or "-", ",".join(result.get("reasons") or ()) or "-", result.get("elapsed_ms"),
            )
        return result

    group_admission = prepared.get("group_admission") or {}
    if prepared.get("channel") == "group" and group_admission.get("reason") == "repeat":
        notes["passive_cadence"] = ""
        notes.pop("same_target_antirepeat", None)
        result = {
            "status": "skipped", "reason": "group_repeat",
            "triggered": False, "cue": None, "engine": "auto_jev",
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }
        state["_passive_cadence_prepared"] = prepared
        state["_passive_cadence_result"] = result
        return result

    context = prepared.get("context")
    native = prepared.get("native_input")
    at = getattr(native, "at", None)
    if not isinstance(at, datetime):
        at = now() if callable(now) else datetime.now(timezone.utc)
    channel = "group" if prepared.get("channel") == "group" else "private"
    event_id = prepared.get("event_id") or getattr(native, "event_id", None)
    _apply_same_target_antirepeat_note(event, prepared, notes, event_id)
    current_user_text = _resolve_current_user_text(event, prepared, req)

    def _load_sync():
        cfg = _read_cadence_settings_sync(application, context, prepared, at)
        if not cfg.enabled:
            return cfg, (), (), []
        assistant_turns, user_turns, dialogue_view = _read_recent_turns_sync(
            application, context, event_id, at, channel=channel,
        )
        return cfg, assistant_turns, user_turns, dialogue_view

    settings, assistant_turns, user_turns, dialogue_view = await asyncio.to_thread(_load_sync)
    if not settings.enabled:
        notes["passive_cadence"] = ""
        result = {
            "status": "disabled", "reason": "disabled",
            "triggered": False, "cue": None, "engine": settings.engine,
            "engine_used": "none", "posture": None, "reasons": (), "elapsed_ms": _elapsed_ms(started),
        }
        state["_passive_cadence_prepared"] = prepared
        state["_passive_cadence_result"] = result
        return result

    if not assistant_turns and req is not None:
        assistant_turns, user_turns, dialogue_view = _turns_from_request_contexts(req)

    signals = detect_passive_cadence_streaks(
        assistant_turns,
        current_user_text=current_user_text,
        recent_user_turns=user_turns,
        dialogue_view=dialogue_view,
        reply_length_preference=settings.reply_length_preference,
        opener_diversity_enabled=settings.opener_diversity_enabled,
    )

    if not signals.needs_posture_check:
        notes["passive_cadence"] = ""
        result = {
            "status": "ok",
            "triggered": False,
            "cue": None,
            "engine": settings.engine,
            "engine_used": "none",
            "posture": None,
            "reasons": (),
            "inspected_turns": signals.inspected_assistant_turns,
            "elapsed_ms": _elapsed_ms(started),
        }
        state["_passive_cadence_prepared"] = prepared
        state["_passive_cadence_result"] = result
        return result

    posture: str | None = None
    engine_used = "rules_only"
    routed_task_kind = ""
    if settings.engine in ("auto_jev", "llm"):
        bundled_posture = _posture_from_turn_intent_bundle(event, prepared, signals=signals)
        if bundled_posture is not None:
            posture = bundled_posture
            engine_used = "laya_bundle"
    if posture is None and settings.engine == "auto_jev":
        posture = await _classify_posture_via_jev(
            application,
            context,
            channel=channel,
            current_user_text=current_user_text,
            recent_dialogue=dialogue_view,
            event_ref=prepared.get("event_ref") or prepared.get("turn_id"),
            timeout_seconds=jev_timeout_seconds,
        )
        engine_used = "jev" if posture is not None else "rules_fallback"
    elif posture is None and settings.engine == "llm":
        posture, routed_task_kind = await _classify_posture_via_routed_llm(
            application,
            context,
            channel=channel,
            current_user_text=current_user_text,
            recent_dialogue=dialogue_view,
            at=at,
            timeout_seconds=llm_timeout_seconds,
        )
        engine_used = "llm" if posture is not None else "rules_fallback"

    cue = compose_cadence_cue(signals, posture=posture)
    effective_reasons = signals.effective_reasons(posture)
    notes["passive_cadence"] = cue or ""

    result = {
        "status": "ok",
        "triggered": bool(cue),
        "cue": cue,
        "engine": settings.engine,
        "engine_used": engine_used,
        "routed_task_kind": routed_task_kind or None,
        "posture": posture,
        "reasons": effective_reasons,
        "inspected_turns": signals.inspected_assistant_turns,
        "elapsed_ms": _elapsed_ms(started),
    }
    state["_passive_cadence_prepared"] = prepared
    state["_passive_cadence_result"] = result
    if cue:
        logger.info(
            "[CompanionV2] 日常防单调节奏触发 event_ref=%s channel=%s engine=%s used=%s posture=%s reasons=%s elapsed_ms=%s",
            prepared.get("event_ref"), channel, settings.engine, engine_used,
            posture or "-", ",".join(effective_reasons) or "-", result["elapsed_ms"],
        )
    else:
        logger.debug(
            "[CompanionV2] 日常防单调节奏放行 event_ref=%s channel=%s engine=%s used=%s posture=%s elapsed_ms=%s",
            prepared.get("event_ref"), channel, settings.engine, engine_used,
            posture or "-", result["elapsed_ms"],
        )
    return result
