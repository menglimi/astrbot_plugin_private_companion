"""Host adapter for asynchronous read-only background research subagents.

Bridges ``companion_v2.execution.background_research`` with AstrBot core reply
turns without coupling to ``core_reply.py`` or ``multi_session.py``:

- Reads ``conversation.runtime.async_subagent_research_enabled`` /
  ``runtime.async_subagent_research_enabled`` (default ``True``) and
  ``async_subagent_max_concurrent`` (default ``3``).
- Harvests ONLY strictly read-only host & companion tools behind a send-blocked
  ``_ReadOnlyEventProxy`` so subagents can NEVER emit messages directly to users.
- Dispatches ``research.delegate_background`` in ``<100ms``, returning the
  verbatim Carbon Module 5 accepted receipt so the main role acknowledges
  naturally in ``<4s`` and immediately releases the chat queue.
- Delivers completions via a decoupled, scope-isolated wakeup bus & Zone C
  ``.mark_as_temp()`` ``<background_research_completed>`` envelope injector.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
import inspect
import json
import logging
import threading
from typing import Any

from companion_v2.execution.background_research import (
    BACKGROUND_RESEARCH_CONFIG_SPEC,
    BACKGROUND_RESEARCH_WAKEUP_ENVELOPE,
    BACKGROUND_RESEARCH_WORKER_SYSTEM_PROMPT,
    BackgroundResearchCompletion,
    BackgroundResearchConfig,
    BackgroundResearchCoordinator,
    CONFIG_GROUP,
    CONFIG_KEY_ENABLED,
    CONFIG_KEY_MAX_CONCURRENT,
    CONFIG_KEY_MAX_STEPS,
    CONFIG_KEY_TIMEOUT_SECONDS,
    CONFIG_MAX_TIMEOUT_SECONDS,
    CONFIG_MIN_TIMEOUT_SECONDS,
    DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED,
    DEFAULT_MAX_CONCURRENT_PER_ROLE,
    DEFAULT_MAX_STEPS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_TOOL_SCOPE,
    DELEGATE_RESEARCH_ACTION,
    DELEGATE_RESEARCH_SPEC,
    HOST_CONFIG_KEY_ENABLED,
    HOST_CONFIG_KEY_MAX_CONCURRENT,
    HOST_CONFIG_KEY_MAX_STEPS,
    HOST_CONFIG_KEY_TIMEOUT_SECONDS,
    MAX_CONCURRENT_PER_ROLE,
    MAX_MAX_STEPS,
    MIN_CONCURRENT_PER_ROLE,
    MIN_MAX_STEPS,
    ReadOnlyResearchTool,
    ResearchFinding,
    ResearchScopeEnvelope,
    ResearchSubmissionResult,
    ResearchTaskBrief,
    ResearchToolBlockedError,
    ResearchWakeupBus,
    SUBAGENT_TOOL_LINE,
    WakeupCallback,
    WorkerLLMCallable,
    classify_readonly_tool,
    effective_outer_timeout_seconds,
    format_background_research_wakeup_envelope,
    format_delegate_accepted_receipt,
    resolve_effective_timeout_seconds,
)
from companion_v2.execution.models import SideEffect, TaskContext, TaskError, digest
from companion_v2.foundation.refs import ScopeKind

from .core_reply import CORE_REPLY_CONTEXT_EXTRA


logger = logging.getLogger(__name__)

BACKGROUND_RESEARCH_MANAGER_ATTR = "_core_background_research_manager"
BACKGROUND_RESEARCH_HOST_TOOLS_STATE_KEY = "_background_research_host_tools"
BACKGROUND_RESEARCH_EVENT_TOPIC = "research.background_completed"
CEP_EXTENSION_BUS_ATTRIBUTE = "_private_companion_extension_bus"

_MANAGER_LOCK = threading.RLock()
_READONLY_EVENT_BLOCKED_ATTRS: frozenset[str] = frozenset({
    "send",
    "send_message",
    "send_streaming",
    "send_text",
    "send_image",
    "send_voice",
    "send_chain",
    "reply",
    "set_result",
    "plain_result",
    "image_result",
    "chain_result",
    "make_result",
    "call_action",
    "bot",
    "stop_event",
    "should_call_llm",
    "get_extra",
    "set_extra",
    "clear_extra",
    "get_extras",
    "extras",
    "_extras",
    "context",
})

_READONLY_HOST_CONTEXT_BLOCKED_ATTRS: frozenset[str] = frozenset({
    "send_message",
    "send_event",
    "platform_manager",
    "get_platform_inst",
    "get_platform",
    "register_task",
    "add_llm_tools",
    "activate_llm_tool",
    "deactivate_llm_tool",
    "remove_llm_tool",
    "conversation_manager",
    "persona_manager",
    "plugin_manager",
    "star_manager",
    "get_event_queue",
    "bot",
    "call_action",
    "get_extra",
    "set_extra",
    CEP_EXTENSION_BUS_ATTRIBUTE,
})

_READONLY_HOST_CONTEXT_BLOCKED_PREFIXES: tuple[str, ...] = (
    "send_",
    "reply",
    "delete_",
    "remove_",
    "create_",
    "update_",
    "set_",
    "write_",
    "put_",
    "post_",
    "emit_",
    "publish_",
    "register_",
    "unregister_",
)

_PRIVATE_MEMORY_QUERY_OPTIONAL_KEYS: frozenset[str] = frozenset({
    "namespace",
    "kind",
    "limit",
    "cursor",
    "time_start",
    "time_end",
    "subjects",
    "at_time",
})


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _extract_bool_from_sources(sources: Sequence[Any], keys: Sequence[str]) -> bool | None:
    for src in sources:
        if src is None:
            continue
        if isinstance(src, Mapping):
            for key in keys:
                val = src.get(key)
                if type(val) is bool:
                    return val
        else:
            for key in keys:
                val = getattr(src, key, None)
                if type(val) is bool:
                    return val
    return None


def _extract_int_from_sources(sources: Sequence[Any], keys: Sequence[str]) -> int | None:
    for src in sources:
        if src is None:
            continue
        if isinstance(src, Mapping):
            for key in keys:
                val = src.get(key)
                if type(val) is int and not isinstance(val, bool):
                    return val
        else:
            for key in keys:
                val = getattr(src, key, None)
                if type(val) is int and not isinstance(val, bool):
                    return val
    return None


def _config_layers(application: Any = None, prepared: Any = None, config: Any = None) -> list[Any]:
    layers: list[Any] = []
    if prepared is not None:
        layers.append(prepared)
        if isinstance(prepared, Mapping):
            conv = prepared.get("conversation")
            if isinstance(conv, Mapping) and isinstance(conv.get("runtime"), Mapping):
                layers.append(conv["runtime"])
            rt = prepared.get("runtime")
            if isinstance(rt, Mapping):
                layers.append(rt)
    for holder in (
        config,
        getattr(application, "config", None),
        getattr(application, "settings", None),
        getattr(getattr(application, "settings", None), "common", None),
    ):
        if holder is None:
            continue
        if isinstance(holder, Mapping):
            conv = holder.get("conversation")
            if isinstance(conv, Mapping) and isinstance(conv.get("runtime"), Mapping):
                layers.append(conv["runtime"])
            rt = holder.get("runtime")
            if isinstance(rt, Mapping):
                layers.append(rt)
            layers.append(holder)
        else:
            layers.append(holder)
    return layers


def _extract_number_from_sources(sources: Sequence[Any], keys: Sequence[str]) -> float | None:
    for src in sources:
        if src is None:
            continue
        if isinstance(src, Mapping):
            for key in keys:
                val = src.get(key)
                if type(val) in (int, float) and not isinstance(val, bool):
                    return float(val)
        else:
            for key in keys:
                val = getattr(src, key, None)
                if type(val) in (int, float) and not isinstance(val, bool):
                    return float(val)
    return None


def read_background_research_config(
    application: Any = None,
    prepared: Any = None,
    config: Any = None,
    *,
    parent_timeout_seconds: float | None = None,
) -> BackgroundResearchConfig:
    """Resolve effective ``BackgroundResearchConfig`` from prepared/config/application.

    Strict child-over-parent timeout hierarchy rule:
    - ``async_subagent_timeout_seconds`` (default 180s, 15..600s) is the true
      background research work budget (completely separate from the <4s
      main-session non-blocking handoff).
    - A shorter parent/turn timeout (e.g. ``turn_timeout_seconds=60``) NEVER
      silently clips a longer explicit ``async_subagent_timeout_seconds``!
    """
    layers = _config_layers(application=application, prepared=prepared, config=config)
    enabled = _extract_bool_from_sources(
        layers,
        (
            "async_subagent_research_enabled",
            CONFIG_KEY_ENABLED,
            HOST_CONFIG_KEY_ENABLED,
            "async_background_subagent_enabled",
        ),
    )
    max_concurrent = _extract_int_from_sources(
        layers,
        (
            "async_subagent_max_concurrent",
            CONFIG_KEY_MAX_CONCURRENT,
            HOST_CONFIG_KEY_MAX_CONCURRENT,
        ),
    )
    timeout_raw = _extract_number_from_sources(
        layers,
        (
            "async_subagent_timeout_seconds",
            CONFIG_KEY_TIMEOUT_SECONDS,
            HOST_CONFIG_KEY_TIMEOUT_SECONDS,
        ),
    )
    max_steps_raw = _extract_int_from_sources(
        layers,
        (
            "async_subagent_max_steps",
            CONFIG_KEY_MAX_STEPS,
            HOST_CONFIG_KEY_MAX_STEPS,
        ),
    )
    detected_parent = parent_timeout_seconds
    if detected_parent is None:
        detected_parent = _extract_number_from_sources(layers, ("turn_timeout_seconds",))
        if detected_parent is None:
            policy = getattr(getattr(application, "settings", None), "policy", None)
            if policy is None:
                policy = getattr(getattr(getattr(application, "settings", None), "common", None), "policy", None)
            raw_turn = getattr(policy, "turn_timeout_seconds", None)
            if type(raw_turn) in (int, float) and not isinstance(raw_turn, bool) and raw_turn > 0:
                detected_parent = float(raw_turn)

    if timeout_raw is not None:
        clamped_timeout = max(
            float(CONFIG_MIN_TIMEOUT_SECONDS),
            min(float(CONFIG_MAX_TIMEOUT_SECONDS), float(timeout_raw)),
        )
    else:
        clamped_timeout = resolve_effective_timeout_seconds(
            None,
            parent_timeout_seconds=None,
            default_timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        )
    clamped_steps = (
        DEFAULT_MAX_STEPS
        if max_steps_raw is None
        else max(MIN_MAX_STEPS, min(MAX_MAX_STEPS, max_steps_raw))
    )
    return BackgroundResearchConfig(
        enabled=DEFAULT_ASYNC_SUBAGENT_RESEARCH_ENABLED if enabled is None else enabled,
        max_concurrent_per_role=(
            DEFAULT_MAX_CONCURRENT_PER_ROLE
            if max_concurrent is None
            else max(MIN_CONCURRENT_PER_ROLE, min(MAX_CONCURRENT_PER_ROLE, max_concurrent))
        ),
        default_max_steps=clamped_steps,
        timeout_seconds=clamped_timeout,
        parent_timeout_seconds=detected_parent,
    )


def is_background_research_enabled(
    application: Any = None,
    prepared: Any = None,
    config: Any = None,
) -> bool:
    """Window/config-level static switch for mounting ``research.delegate_background``."""
    return read_background_research_config(
        application=application,
        prepared=prepared,
        config=config,
    ).enabled


# ---------------------------------------------------------------------------
# Send-Blocked Read-Only Event Proxy (Sole Voice Outlet Invariant)
# ---------------------------------------------------------------------------

class _ReadOnlyEventProxy:
    """Proxy around ``AstrMessageEvent`` that physically blocks any outbound message send."""

    def __init__(self, event: Any) -> None:
        self._event = event

    def __getattr__(self, name: str) -> Any:
        if name in _READONLY_EVENT_BLOCKED_ATTRS:
            raise ResearchToolBlockedError(
                f"event.{name}",
                "background research subagent is strictly forbidden from sending messages or mutating platform state",
            )
        if self._event is None:
            raise AttributeError(name)
        return getattr(self._event, name)

    async def send(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.send",
            "background research subagent cannot send messages directly to users",
        )

    async def send_message(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.send_message",
            "background research subagent cannot send messages directly to users",
        )

    async def send_streaming(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.send_streaming",
            "background research subagent cannot stream messages directly to users",
        )

    async def reply(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.reply",
            "background research subagent cannot reply directly to users",
        )

    def get_extra(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.get_extra",
            "background research subagent cannot inspect internal host event extras",
        )

    def set_extra(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.set_extra",
            "background research subagent cannot mutate internal host event extras",
        )

    def set_result(self, *args: Any, **kwargs: Any) -> Any:
        raise ResearchToolBlockedError(
            "event.set_result",
            "background research subagent cannot set direct user reply results",
        )


class _ReadOnlyHostContextProxy:
    """Strictly read-only facade around AstrBot ``Context`` blocking all outbound/mutating surfaces."""

    def __init__(self, host_context: Any) -> None:
        object.__setattr__(self, "_host_context", host_context)

    def __getattr__(self, name: str) -> Any:
        if (
            name in _READONLY_HOST_CONTEXT_BLOCKED_ATTRS
            or name.startswith(_READONLY_HOST_CONTEXT_BLOCKED_PREFIXES)
        ):
            raise ResearchToolBlockedError(
                f"host_context.{name}",
                "background research subagent is strictly forbidden from sending messages or mutating host state",
            )
        target = object.__getattribute__(self, "_host_context")
        if target is None:
            raise AttributeError(name)
        return getattr(target, name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise ResearchToolBlockedError(
            f"host_context.{name}",
            "background research subagent cannot mutate host context attributes",
        )


class _ReadOnlyToolRunContext:
    """Minimal AstrBot-compatible tool run context carrying only send-blocked read-only proxies."""

    def __init__(self, event: Any, *, host_context: Any = None) -> None:
        self.context = _ReadOnlyRunInner(event=event, host_context=host_context)
        self.messages: list[Any] = []


class _ReadOnlyRunInner:
    def __init__(self, *, event: Any, host_context: Any = None) -> None:
        self.event = _ReadOnlyEventProxy(event)
        self.context = _ReadOnlyHostContextProxy(host_context) if host_context is not None else None


def _extract_text_from_tool_return(result: Any) -> str:
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    content = getattr(result, "content", None)
    if isinstance(content, Sequence) and not isinstance(content, (str, bytes)):
        parts: list[str] = []
        for item in content:
            text = getattr(item, "text", None)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        if parts:
            return "\n".join(parts)
    if isinstance(result, Mapping):
        try:
            return json.dumps(result, ensure_ascii=False, separators=(",", ":"), default=str)
        except Exception:
            return str(result)
    return str(result)


def _wrap_host_function_tool(
    tool: Any,
    *,
    event: Any,
    host_context: Any = None,
) -> tuple[ReadOnlyResearchTool | None, str | None]:
    """Wrap one host ``FunctionTool`` if and only if it passes strict read-only classification."""
    name = str(getattr(tool, "name", "") or "").strip()
    action = str(getattr(tool, "_action", "") or getattr(tool, "action", "") or "").strip()
    raw_annotations = getattr(tool, "annotations", None)
    annotations = raw_annotations if isinstance(raw_annotations, Mapping) else None
    allowed, category, _reason = classify_readonly_tool(
        name,
        action=action,
        mcp_annotations=annotations,
    )
    if not allowed or category is None:
        return None, name or repr(tool)

    run_ctx = _ReadOnlyToolRunContext(event, host_context=host_context)

    async def _invoke(arguments: dict[str, Any]) -> str:
        call_fn = getattr(tool, "call", None)
        handler_fn = getattr(tool, "handler", None)
        if callable(call_fn):
            out = call_fn(run_ctx, **arguments)
        elif callable(handler_fn):
            out = handler_fn(run_ctx.context.event, **arguments)
        else:
            raise ResearchToolBlockedError(name, f"tool {name!r} has no callable interface")
        if inspect.isasyncgen(out):
            chunks: list[str] = []
            async for chunk in out:
                text = _extract_text_from_tool_return(chunk)
                if text:
                    chunks.append(text)
            return "\n".join(chunks)
        if inspect.isawaitable(out):
            out = await out
        return _extract_text_from_tool_return(out)

    params = getattr(tool, "parameters", None)
    if not isinstance(params, Mapping):
        params = {"type": "object", "properties": {"query": {"type": "string"}}}
    desc = str(getattr(tool, "description", "") or name).strip()
    return (
        ReadOnlyResearchTool(
            name=name,
            action=action,
            category=category,
            description=desc,
            parameters=dict(params),
            invoke=_invoke,
            read_only=True,
            side_effect=SideEffect.NONE,
        ),
        None,
    )


def collect_readonly_research_tools(
    session: Any,
    *,
    host_tools: Sequence[Any] = (),
    tool_scope: str = DEFAULT_TOOL_SCOPE,
    extra_tools: Sequence[ReadOnlyResearchTool | Any] = (),
) -> tuple[tuple[ReadOnlyResearchTool, ...], tuple[str, ...]]:
    """Harvest strictly read-only tools for the background subagent and record blocked ones."""
    from companion_v2.execution.background_research import filter_tools_for_scope

    candidates: list[ReadOnlyResearchTool | Any] = []
    pre_blocked: list[str] = []
    event = getattr(session, "event", None)
    app = getattr(session, "application", None)
    context = getattr(session, "context", None)
    host_context = getattr(app, "host_context", None) or getattr(event, "context", None)

    for raw_tool in host_tools:
        if isinstance(raw_tool, ReadOnlyResearchTool):
            candidates.append(raw_tool)
            continue
        wrapped, blocked_name = _wrap_host_function_tool(
            raw_tool,
            event=event,
            host_context=host_context,
        )
        if wrapped is not None:
            candidates.append(wrapped)
        elif blocked_name:
            pre_blocked.append(blocked_name)

    # Companion read-only memory/web tools scoped STRICTLY to this session's context.
    app_tools = getattr(app, "tools", None)
    if context is not None and app_tools is not None:
        scope_kind = getattr(getattr(context, "scope", None), "kind", None)

        # Read-only web search tool (when factory available)
        web_tools = getattr(app_tools, "web", None)
        if web_tools is not None and callable(getattr(web_tools, "catalog_for", None)):
            try:
                web_specs = tuple(web_tools.catalog_for(context) or ())
            except Exception:
                web_specs = ()
            for spec in web_specs:
                if getattr(spec, "action", "") != "web.search":
                    continue
                async def _invoke_web(arguments: dict[str, Any], *, _web=web_tools, _ctx=context, _app=app) -> Any:
                    class _ReadRun:
                        task = type("_T", (), {"task_id": f"bgweb-{digest([_ctx.key, arguments])[:12]}"})()

                        def validate(self) -> None:
                            if hasattr(_app, "require_running"):
                                _app.require_running()

                    now_fn = getattr(getattr(_app, "tasks", None), "now", None)
                    observed = now_fn() if callable(now_fn) else None
                    return await _web.execute(_ReadRun(), _ctx, arguments, observed_at=observed)

                candidates.append(
                    ReadOnlyResearchTool(
                        name="companion_v2_web_search",
                        action="web.search",
                        category="web",
                        description=spec.description,
                        parameters=json.loads(spec.parameters_json),
                        invoke=_invoke_web,
                        read_only=True,
                        side_effect=SideEffect.NONE,
                    )
                )

        # Scoped read-only memory query tools (strictly private->private, group->group)
        if scope_kind is ScopeKind.PRIVATE:
            memory_owner = getattr(app_tools, "memory", None)
            if memory_owner is not None and callable(getattr(memory_owner, "execute", None)):
                async def _invoke_private_memory(
                    arguments: dict[str, Any],
                    *,
                    _mem=memory_owner,
                    _ctx=context,
                    _turn=str(getattr(session, "turn_id", "bg")),
                ) -> Any:
                    normalized: dict[str, Any] = {}
                    raw_args = arguments if isinstance(arguments, Mapping) else {}
                    intent = ""
                    for candidate_key in ("query_intent", "query", "q", "question", "keywords", "text"):
                        raw_val = raw_args.get(candidate_key)
                        if isinstance(raw_val, str) and raw_val.strip():
                            intent = raw_val.strip()
                            break
                    if not intent:
                        raise ValueError("private memory query requires non-empty query_intent")
                    normalized["query_intent"] = intent
                    for opt_key in _PRIVATE_MEMORY_QUERY_OPTIONAL_KEYS:
                        if opt_key in raw_args and raw_args[opt_key] is not None:
                            normalized[opt_key] = raw_args[opt_key]

                    def _run_sync():
                        query_mgr = getattr(getattr(_mem, "memory", None), "query", None)
                        if query_mgr is not None and callable(getattr(query_mgr, "begin", None)):
                            query_mgr.begin(_ctx, "memory:" + _turn)
                        res, _ = _mem.execute(_ctx, _turn, "read", "memory.query", normalized)
                        return res

                    return await asyncio.to_thread(_run_sync)

                candidates.append(
                    ReadOnlyResearchTool(
                        name="companion_v2_memory_query",
                        action="memory.query",
                        category="memory",
                        description="只读查询当前私聊作用域的历史记忆。",
                        parameters={
                            "type": "object",
                            "properties": {
                                "query_intent": {"type": "string", "description": "要查询的历史记忆主题或线索"},
                                "namespace": {"type": "string"},
                                "kind": {"type": "string"},
                                "limit": {"type": "integer"},
                            },
                            "required": ["query_intent"],
                        },
                        invoke=_invoke_private_memory,
                        read_only=True,
                        side_effect=SideEffect.NONE,
                    )
                )
        elif scope_kind is ScopeKind.GROUP:
            group_mem = getattr(app_tools, "group_memory", None)
            if group_mem is not None and callable(getattr(group_mem, "execute", None)):
                async def _invoke_group_memory(
                    arguments: dict[str, Any],
                    *,
                    _gm=group_mem,
                    _ctx=context,
                    _turn=str(getattr(session, "turn_id", "bg")),
                ) -> Any:
                    def _run_sync():
                        res, _ = _gm.execute(_ctx, _turn, "read", "group.memory.query", arguments)
                        return res

                    return await asyncio.to_thread(_run_sync)

                candidates.append(
                    ReadOnlyResearchTool(
                        name="companion_v2_group_memory_query",
                        action="group.memory.query",
                        category="memory",
                        description="只读查询当前群聊作用域的群内公开记忆。",
                        parameters={"type": "object", "properties": {"query": {"type": "string"}}},
                        invoke=_invoke_group_memory,
                        read_only=True,
                        side_effect=SideEffect.NONE,
                    )
                )

    for item in extra_tools:
        if isinstance(item, ReadOnlyResearchTool):
            candidates.append(item)
        else:
            wrapped, blocked_name = _wrap_host_function_tool(item, event=event, host_context=host_context)
            if wrapped is not None:
                candidates.append(wrapped)
            elif blocked_name:
                pre_blocked.append(blocked_name)

    allowed, scope_blocked = filter_tools_for_scope(candidates, tool_scope)
    all_blocked = tuple(dict.fromkeys([*pre_blocked, *scope_blocked]))
    return allowed, all_blocked


def scope_envelope_from_session(
    session: Any,
    *,
    parent_tool_use_id: str = "",
) -> ResearchScopeEnvelope:
    """Build a strictly bound ``ResearchScopeEnvelope`` from a ``CoreReplyToolSession``."""
    context = getattr(session, "context", None)
    event = getattr(session, "event", None)
    prepared = getattr(session, "prepared", None)
    origin = str(getattr(event, "unified_msg_origin", "") or "")
    requester_label = ""
    if event is not None:
        name_fn = getattr(event, "get_sender_name", None)
        if callable(name_fn):
            try:
                requester_label = str(name_fn() or "").strip()
            except Exception:
                requester_label = ""
    if not requester_label and isinstance(prepared, Mapping):
        requester_label = str(
            prepared.get("speaker_display_name")
            or prepared.get("requester_label")
            or ""
        ).strip()
    if isinstance(context, TaskContext):
        return ResearchScopeEnvelope.from_task_context(
            context,
            requester_label=requester_label,
            unified_msg_origin=origin,
            origin_turn_id=str(getattr(session, "turn_id", "") or ""),
            parent_tool_use_id=parent_tool_use_id,
        )
    # Fallback for lightweight mock sessions in unit tests.
    scope = getattr(context, "scope", None)
    role_obj = getattr(getattr(context, "role_binding", None), "role", None)
    actor_obj = getattr(context, "actor", None)
    principal = getattr(actor_obj, "principal", None)
    installation_id = str(getattr(scope, "installation_id", "default-inst") or "default-inst")
    role_id = str(getattr(role_obj, "subject_id", role_obj) or "default-role")
    kind_val = getattr(getattr(scope, "kind", None), "value", "group")
    scope_kind = "private" if str(kind_val) == "private" else "group"
    platform = str(getattr(scope, "platform", "default") or "default")
    account_id = str(getattr(scope, "account_id", "") or "")
    bot_id = str(getattr(scope, "bot_id", "") or "")
    native_scope_id = str(getattr(scope, "native_scope_id", origin or "default-scope") or "default-scope")
    window_key = str(getattr(context, "key", "") or digest([installation_id, role_id, scope_kind, native_scope_id]))
    requester_id = str(getattr(principal, "native_account_id", "") or getattr(getattr(actor_obj, "subject", None), "subject_id", "") or "")
    return ResearchScopeEnvelope(
        installation_id=installation_id,
        role_id=role_id,
        scope_kind=scope_kind,
        platform=platform,
        account_id=account_id,
        bot_id=bot_id,
        native_scope_id=native_scope_id,
        window_key=window_key,
        requester_id=requester_id,
        requester_label=requester_label or requester_id or "对方",
        unified_msg_origin=origin,
        origin_turn_id=str(getattr(session, "turn_id", "") or ""),
        parent_tool_use_id=parent_tool_use_id,
    )


def scope_envelope_from_event_state(event: Any) -> ResearchScopeEnvelope | None:
    """Resolve ``ResearchScopeEnvelope`` for an active core-reply event (for Zone C wakeup drain)."""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    state = getter(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(state, Mapping):
        return None
    session = state.get("_tool_session")
    if session is not None:
        try:
            return scope_envelope_from_session(session)
        except Exception:
            pass
    prepared = state.get("prepared")
    if not isinstance(prepared, Mapping):
        return None
    context = prepared.get("context")
    if context is None:
        return None
    proxy = type("_SessionProxy", (), {"context": context, "event": event, "prepared": prepared, "turn_id": ""})()
    try:
        return scope_envelope_from_session(proxy)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Host Manager (Per-Application Decoupled Orchestrator)
# ---------------------------------------------------------------------------

class CoreBackgroundResearchManager:
    """Application-scoped manager owning the coordinator, wakeup bus, and CEP bridge."""

    def __init__(
        self,
        application: Any = None,
        *,
        config: BackgroundResearchConfig | None = None,
        worker_llm: WorkerLLMCallable | None = None,
    ) -> None:
        self.application = application
        resolved_cfg = config or read_background_research_config(application=application)
        supervisor_source = getattr(application, "tasks", None) if application is not None else None
        self.wakeup_bus = ResearchWakeupBus()
        self.coordinator = BackgroundResearchCoordinator(
            config=resolved_cfg,
            wakeup_bus=self.wakeup_bus,
            supervisor_source=supervisor_source,
            now=getattr(supervisor_source, "now", None),
        )
        self._worker_llm = worker_llm
        self._cep_token = self.wakeup_bus.register(
            self._bridge_to_cep_extension_bus,
            subscriber_id="cep_extension_bus_bridge",
        )

    def _bridge_to_cep_extension_bus(self, completion: BackgroundResearchCompletion) -> None:
        host_context = getattr(self.application, "host_context", None)
        if host_context is None:
            return
        cep_bus = getattr(host_context, CEP_EXTENSION_BUS_ATTRIBUTE, None)
        if cep_bus is None:
            return
        emit_nowait = getattr(cep_bus, "emit_event_nowait", None)
        if not callable(emit_nowait):
            return
        try:
            emit_nowait(
                BACKGROUND_RESEARCH_EVENT_TOPIC,
                {
                    "task_id": completion.task_id,
                    "parent_tool_use_id": completion.parent_tool_use_id,
                    "scope": completion.scope.to_public_metadata(),
                    "status": completion.finding.status,
                    "elapsed_seconds": round(completion.elapsed_seconds, 2),
                    "steps_used": completion.steps_used,
                },
            )
        except Exception as error:
            logger.debug("[CompanionV2] CEP 后台协查事件桥接失败 error_type=%s", type(error).__name__)

    def set_worker_llm(self, worker_llm: WorkerLLMCallable | None) -> None:
        self._worker_llm = worker_llm

    def _resolve_worker_llm(self, session: Any) -> WorkerLLMCallable | None:
        if self._worker_llm is not None:
            return self._worker_llm
        app = getattr(session, "application", None) or self.application
        direct = getattr(app, "background_research_worker_llm", None)
        if callable(direct):
            return direct
        factory = getattr(app, "background_research_worker_llm_factory", None)
        if callable(factory):
            try:
                built = factory(session)
                if callable(built):
                    return built
            except Exception:
                return None
        return None

    def register_wakeup_handler(
        self,
        callback: WakeupCallback,
        *,
        subscriber_id: str | None = None,
        role_id: str | None = None,
        scope: ResearchScopeEnvelope | None = None,
        window_key: str | None = None,
    ) -> str:
        return self.wakeup_bus.register(
            callback,
            subscriber_id=subscriber_id,
            role_id=role_id,
            scope=scope,
            window_key=window_key,
        )

    def unregister_wakeup_handler(self, token: str) -> bool:
        return self.wakeup_bus.unregister(token)

    def drain_wakeups(
        self,
        scope_or_context: ResearchScopeEnvelope | TaskContext,
    ) -> tuple[BackgroundResearchCompletion, ...]:
        scope = (
            scope_or_context
            if isinstance(scope_or_context, ResearchScopeEnvelope)
            else ResearchScopeEnvelope.from_task_context(scope_or_context)
        )
        return self.wakeup_bus.drain(scope)

    def peek_wakeups(
        self,
        scope_or_context: ResearchScopeEnvelope | TaskContext,
    ) -> tuple[BackgroundResearchCompletion, ...]:
        scope = (
            scope_or_context
            if isinstance(scope_or_context, ResearchScopeEnvelope)
            else ResearchScopeEnvelope.from_task_context(scope_or_context)
        )
        return self.wakeup_bus.peek(scope)

    def submit_from_core_session(
        self,
        session: Any,
        *,
        call_id: str,
        arguments: Mapping[str, Any],
        host_tools: Sequence[Any] = (),
        extra_tools: Sequence[ReadOnlyResearchTool | Any] = (),
        scope_validator: Any = None,
    ) -> ResearchSubmissionResult:
        """Validate arguments, isolate read-only tools, and launch async background research (<100ms)."""
        app = getattr(session, "application", None) or self.application
        prepared = getattr(session, "prepared", None)
        cfg = read_background_research_config(application=app, prepared=prepared)
        brief = ResearchTaskBrief.from_arguments(
            arguments,
            default_max_steps=cfg.default_max_steps,
            max_steps_limit=cfg.default_max_steps,
        )
        scope = scope_envelope_from_session(session, parent_tool_use_id=call_id)
        allowed_tools, _blocked = collect_readonly_research_tools(
            session,
            host_tools=host_tools,
            tool_scope=brief.tool_scope,
            extra_tools=extra_tools,
        )
        task_ctx = session.context if isinstance(getattr(session, "context", None), TaskContext) else None
        effective_validator = (
            scope_validator
            if scope_validator is not None
            else _build_session_scope_validator(session, application=app, task_context=task_ctx)
        )
        return self.coordinator.submit(
            brief=brief,
            scope=scope,
            candidate_tools=allowed_tools,
            worker_llm=self._resolve_worker_llm(session),
            task_context=task_ctx,
            scope_validator=effective_validator,
            config_override=cfg,
        )

    async def wait_for(self, task_id: str, *, timeout: float | None = None) -> BackgroundResearchCompletion | None:
        return await self.coordinator.wait_for(task_id, timeout=timeout)

    async def cancel(self, task_id: str, *, grace_seconds: float = 0.5) -> bool:
        return await self.coordinator.cancel(task_id, grace_seconds=grace_seconds)

    async def cancel_for_scope(self, scope: ResearchScopeEnvelope, *, grace_seconds: float = 0.5) -> int:
        return await self.coordinator.cancel_for_scope(scope, grace_seconds=grace_seconds)

    async def close(self, *, grace_seconds: float = 0.5) -> None:
        await self.coordinator.close(grace_seconds=grace_seconds)


def background_research_manager_for(
    application: Any,
    *,
    create: bool = True,
) -> CoreBackgroundResearchManager | None:
    """Return the per-application ``CoreBackgroundResearchManager`` (created lazily by default)."""
    if application is None:
        return None
    with _MANAGER_LOCK:
        existing = getattr(application, BACKGROUND_RESEARCH_MANAGER_ATTR, None)
        if isinstance(existing, CoreBackgroundResearchManager):
            return existing
        if not create:
            return None
        manager = CoreBackgroundResearchManager(application)
        try:
            setattr(application, BACKGROUND_RESEARCH_MANAGER_ATTR, manager)
        except Exception:
            pass
        return manager


def register_background_research_wakeup_handler(
    application: Any,
    callback: WakeupCallback,
    *,
    subscriber_id: str | None = None,
    role_id: str | None = None,
    scope: ResearchScopeEnvelope | None = None,
    window_key: str | None = None,
) -> str:
    """Decoupled registration API for host session schedulers (zero coupling to ``multi_session.py``)."""
    manager = background_research_manager_for(application, create=True)
    if manager is None:
        raise ValueError("application is required to register a background research wakeup handler")
    return manager.register_wakeup_handler(
        callback,
        subscriber_id=subscriber_id,
        role_id=role_id,
        scope=scope,
        window_key=window_key,
    )


def unregister_background_research_wakeup_handler(application: Any, token: str) -> bool:
    manager = background_research_manager_for(application, create=False)
    if manager is None:
        return False
    return manager.unregister_wakeup_handler(token)


def _build_session_scope_validator(
    session: Any,
    *,
    application: Any = None,
    task_context: TaskContext | None = None,
) -> Any:
    """Build a live runtime validator that blocks result delivery on role switch or revoked access."""
    app = application if application is not None else getattr(session, "application", None)
    ctx = task_context if task_context is not None else getattr(session, "context", None)
    if app is None or not isinstance(ctx, TaskContext):
        return None

    def _validate(envelope: ResearchScopeEnvelope) -> bool:
        if getattr(app, "closed", False):
            return False
        req_run = getattr(app, "require_running", None)
        if callable(req_run):
            try:
                req_run()
            except Exception:
                return False
        now_fn = getattr(app, "now", None) or getattr(getattr(app, "tasks", None), "now", None)
        observed_at = None
        if callable(now_fn):
            try:
                observed_at = now_fn()
            except Exception:
                observed_at = None
        if ctx.scope.kind is ScopeKind.PRIVATE:
            state_maint = getattr(app, "state_maintenance", None)
            bindings = getattr(state_maint, "bindings", None)
            if isinstance(bindings, Mapping) and bindings:
                binding = bindings.get(ctx.key)
                if binding is None:
                    # If another role/window is now bound on this exact scope, reject!
                    for entry in bindings.values():
                        bound_ctx = entry[0] if isinstance(entry, tuple) and entry else None
                        if isinstance(bound_ctx, TaskContext) and bound_ctx.scope == ctx.scope:
                            return False
                else:
                    bound_ctx = binding[0] if isinstance(binding, tuple) and binding else None
                    if not isinstance(bound_ctx, TaskContext) or not bound_ctx.same_window(ctx):
                        return False
            private_gate = getattr(app, "private_access_gate", None)
            denied_fn = getattr(private_gate, "denied", None)
            if callable(denied_fn):
                try:
                    if observed_at is not None:
                        if denied_fn(ctx, at=observed_at):
                            return False
                    elif denied_fn(ctx):
                        return False
                except Exception:
                    return False
        tasks = getattr(app, "tasks", None)
        check_access = getattr(tasks, "check_context_access", None)
        if callable(check_access):
            try:
                if observed_at is not None:
                    access_res = check_access(ctx, action="conversation.reply", observed_at=observed_at)
                else:
                    access_res = check_access(ctx, action="conversation.reply")
                if getattr(access_res, "failure", None) is not None:
                    return False
            except Exception:
                return False
        if envelope.window_key and envelope.window_key != ctx.key:
            return False
        return True

    return _validate


async def execute_core_background_research(
    session: Any,
    wrapper: Any,
    call_id: str,
    arguments: Mapping[str, Any],
) -> str:
    """CoreReplyToolSession dispatch handler for ``research.delegate_background`` (<100ms return)."""
    _ = wrapper
    app = getattr(session, "application", None)
    manager = background_research_manager_for(app, create=True)
    if manager is None:
        raise TaskError("background_research_unavailable", "background research manager is unavailable")
    state = getattr(session, "state", None)
    host_tools = (
        tuple(state.get(BACKGROUND_RESEARCH_HOST_TOOLS_STATE_KEY) or ())
        if isinstance(state, Mapping)
        else ()
    )
    task_ctx = session.context if isinstance(getattr(session, "context", None), TaskContext) else None
    scope_validator = _build_session_scope_validator(session, application=app, task_context=task_ctx)
    submission = manager.submit_from_core_session(
        session,
        call_id=call_id,
        arguments=arguments,
        host_tools=host_tools,
        scope_validator=scope_validator,
    )
    if isinstance(state, dict) and submission.accepted:
        delegated = state.setdefault("_background_research_tasks", [])
        if isinstance(delegated, list):
            delegated.append(submission.task_id)
    return submission.receipt_json


def _part_text(part: Any) -> str:
    if isinstance(part, Mapping):
        return str(part.get("text") or "") if part.get("type") == "text" else ""
    return str(getattr(part, "text", "") or "") if getattr(part, "type", None) == "text" else ""


def inject_background_research_wakeup_envelope(req: Any, envelope_text: str, *, task_id: str = "") -> bool:
    """Append one verbatim ``<background_research_completed>`` envelope as a Zone C temp part."""
    text = str(envelope_text or "").strip()
    if not text or req is None:
        return False
    parts = getattr(req, "extra_user_content_parts", None)
    if not isinstance(parts, list):
        parts = []
        setattr(req, "extra_user_content_parts", parts)
    if task_id:
        marker = f'task_id="{task_id}"'
        if any(marker in _part_text(existing) for existing in parts):
            return False
    try:
        from astrbot.core.agent.message import TextPart

        parts.append(TextPart(text=text).mark_as_temp())
    except Exception:
        parts.append({"type": "text", "text": text, "_no_save": True})
    return True


def inject_background_research_wakeups(
    event: Any,
    req: Any,
    *,
    application: Any = None,
    scope: ResearchScopeEnvelope | None = None,
) -> int:
    """Drain scope-matched completed research envelopes and inject them into Zone C (0 Zone A/B mutation)."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    resolved_app = application
    if resolved_app is None and isinstance(state, Mapping):
        resolved_app = state.get("application")
        if resolved_app is None:
            session = state.get("_tool_session")
            resolved_app = getattr(session, "application", None)
    manager = background_research_manager_for(resolved_app, create=False)
    if manager is None:
        return 0
    resolved_scope = scope or scope_envelope_from_event_state(event)
    if resolved_scope is None:
        return 0
    completions = manager.drain_wakeups(resolved_scope)
    injected = 0
    for item in completions:
        if item.wakeup_envelope and inject_background_research_wakeup_envelope(
            req, item.wakeup_envelope, task_id=item.task_id
        ):
            injected += 1
    return injected


async def close_core_background_research(application: Any) -> None:
    """Cancel all active background research tasks and detach the manager on host shutdown."""
    if application is None:
        return
    with _MANAGER_LOCK:
        manager = getattr(application, BACKGROUND_RESEARCH_MANAGER_ATTR, None)
        if isinstance(manager, CoreBackgroundResearchManager):
            try:
                delattr(application, BACKGROUND_RESEARCH_MANAGER_ATTR)
            except Exception:
                try:
                    setattr(application, BACKGROUND_RESEARCH_MANAGER_ATTR, None)
                except Exception:
                    pass
    if isinstance(manager, CoreBackgroundResearchManager):
        await manager.close()


__all__ = [
    "BACKGROUND_RESEARCH_CONFIG_SPEC",
    "BACKGROUND_RESEARCH_EVENT_TOPIC",
    "BACKGROUND_RESEARCH_HOST_TOOLS_STATE_KEY",
    "BACKGROUND_RESEARCH_MANAGER_ATTR",
    "BACKGROUND_RESEARCH_WAKEUP_ENVELOPE",
    "BACKGROUND_RESEARCH_WORKER_SYSTEM_PROMPT",
    "BackgroundResearchCompletion",
    "BackgroundResearchConfig",
    "CONFIG_GROUP",
    "CONFIG_KEY_ENABLED",
    "CONFIG_KEY_MAX_CONCURRENT",
    "CONFIG_KEY_MAX_STEPS",
    "CONFIG_KEY_TIMEOUT_SECONDS",
    "CoreBackgroundResearchManager",
    "DELEGATE_RESEARCH_ACTION",
    "DELEGATE_RESEARCH_SPEC",
    "HOST_CONFIG_KEY_ENABLED",
    "HOST_CONFIG_KEY_MAX_CONCURRENT",
    "HOST_CONFIG_KEY_MAX_STEPS",
    "HOST_CONFIG_KEY_TIMEOUT_SECONDS",
    "ReadOnlyResearchTool",
    "ResearchFinding",
    "ResearchScopeEnvelope",
    "ResearchSubmissionResult",
    "ResearchTaskBrief",
    "ResearchToolBlockedError",
    "SUBAGENT_TOOL_LINE",
    "background_research_manager_for",
    "close_core_background_research",
    "collect_readonly_research_tools",
    "effective_outer_timeout_seconds",
    "execute_core_background_research",
    "format_background_research_wakeup_envelope",
    "format_delegate_accepted_receipt",
    "inject_background_research_wakeup_envelope",
    "inject_background_research_wakeups",
    "is_background_research_enabled",
    "read_background_research_config",
    "register_background_research_wakeup_handler",
    "resolve_effective_timeout_seconds",
    "scope_envelope_from_event_state",
    "scope_envelope_from_session",
    "unregister_background_research_wakeup_handler",
]
