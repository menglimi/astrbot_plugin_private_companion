"""Keep a turn alive when the model asks for a tool this request never declared.

A request's tool declarations are the only thing a provider is allowed to call.
The model can still name a tool it learned somewhere else -- most often from the
history we ourselves wrote: every companion turn stores its assistant tool calls,
so a later request that carries *no* companion tools (V2 bailed out to AstrBot's
own pipeline, or the lean manifest dropped the action) shows the model an example
of calling ``companion_v2_*`` and the model imitates it.

AstrBot answers such a call with ``未找到指定的工具`` and moves on; nothing names
the turn, nothing names what *was* available, and one host branch returns before
writing any tool result at all, which leaves the assistant tool call unanswered
and makes the *next* request fail with HTTP 400 -- a whole reply lost with no log
line anywhere.

This guard is the execution-time safety net for both shapes:

* every requested-but-undeclared name is reported once per turn with the tool
  name, a summary of what this request really declares, and the turn's identity;
* the round always keeps a matching tool result, so the loop can continue on the
  host's normal "no such tool" path instead of dying on an unpaired call;
* Local computer-tool isolation and permission refusals prepend an explicit
  execution status and anti-fabrication warning before the host's original
  reason.

It never removes a call, never rewrites an argument and never answers on the
user's behalf: the plugin cannot make an undeclared tool executable, only make
the miss visible and survivable.  History that advertises undeclared companion
tools is dropped earlier, in ``core_reply_history_guard``.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger(__name__)

MANAGED_TURN_EXTRA = "_companion_v2_managed_turn"
CORE_TOOL_GUARD_EXTRA = "_companion_v2_core_tool_guard"
HANDLE_FUNCTION_TOOLS = "_handle_function_tools"
COMPANION_TOOL_PREFIX = "companion_v2_"
# Enough names to recognise the manifest in a log line, few enough to stay one line.
SUMMARY_LIMIT = 12
_HOST_COMPUTER_TOOL_PREFIX = "astrbot_"
DEFERRED_TOOL_META_NAMES = frozenset({"astrbot_tool_search", "astrbot_invoke_tool"})
_HOST_TOOL_BLOCKED_MARKER = "[TOOL_BLOCKED | 操作未执行]"
_HOST_TOOL_BLOCKED_GUIDANCE = (
    "实际未执行任何操作。请向用户如实说明本次操作失败及被拦截的原因，"
    "禁止宣称操作已完成、已执行、已设置或“快好了”。"
)
_ADMIN_OR_ROLE_POLICY_RE = re.compile(
    r"^error:\s*permission denied\.\s+.+?\s+"
    r"(?:is only allowed for admin users|is disabled by the local permission policy)\b",
    re.IGNORECASE,
)
_WINDOWS_WORKSPACE_ONLY_RE = re.compile(
    r"^error:\s*windows local isolation supports\b",
    re.IGNORECASE,
)


def mark_managed_turn(event, *, channel: str, event_ref: str) -> dict:
    """Mark a turn of a conversation this plugin owns, before any V2 decision.

    The guard and the history repair both have to know whether an agent run is
    ours.  A V2-admitted turn answers that with its context extra; a turn V2
    declined early (``继续 AstrBot 核心处理``) has no such state but is still the
    same conversation, and it is exactly where the model echoed a name we had
    written into the history.  ``channel`` is kept so the mark survives even when
    a later hook replaces the request.
    """
    marker = {"channel": channel, "event_ref": event_ref}
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(MANAGED_TURN_EXTRA, marker)
        except Exception:
            return marker
    return marker


def clear_managed_turn(event) -> None:
    """Clear any composition-owned turn marker after a fail-closed unmanaged downgrade."""
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(MANAGED_TURN_EXTRA, None)
        except Exception:
            pass


def managed_turn(event) -> dict | None:
    """The composition-owned turn marker, if this event carries one."""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    try:
        marker = getter(MANAGED_TURN_EXTRA)
    except Exception:
        return None
    return marker if isinstance(marker, dict) else None


def is_managed_request(event) -> bool:
    """Whether this agent run belongs to a conversation this plugin serves."""
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        if isinstance(event.get_extra(CORE_REPLY_CONTEXT_EXTRA), dict):
            return True
    except Exception:
        pass
    return managed_turn(event) is not None


_MISSING = object()


def declared_tool_names(request) -> frozenset[str] | None:
    """Every tool name this request declares, or None when it cannot be read.

    An explicit ``func_tool is None`` means "this request declares nothing" and
    answers with an empty set.  A request that does not carry the attribute at all
    is a different thing -- it comes from a caller whose shape we do not know --
    and answers None, because rewriting history against an unreadable declaration
    is how a working turn would be broken.
    """
    if request is None:
        return None
    tool_set = getattr(request, "func_tool", _MISSING)
    if tool_set is _MISSING:
        return None
    if tool_set is None:
        return frozenset()
    names: set[str] = set()
    getter = getattr(tool_set, "names", None)
    if callable(getter):
        try:
            names.update(str(name) for name in getter() if isinstance(name, str))
        except Exception:
            return None
    for tool in getattr(tool_set, "tools", None) or ():
        name = getattr(tool, "name", None)
        if isinstance(name, str):
            names.add(name)
    return frozenset(names)


def turn_identity(event) -> tuple[str, str]:
    """``(turn_id, event_ref)`` for logs, from V2 state when the turn has any."""
    marker = managed_turn(event) or {}
    turn, reference = "-", str(marker.get("event_ref") or "-")
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        core = None
    prepared = core.get("prepared") if isinstance(core, dict) else None
    if isinstance(prepared, Mapping):
        candidate = prepared.get("turn_id")
        if isinstance(candidate, str) and candidate:
            turn = candidate
        reference = str(prepared.get("event_ref") or reference)
    return turn, reference


def summarize_names(names) -> str:
    """``count:n1,n2,…`` -- a summary a log reader can compare with a manifest."""
    ordered = sorted(names)
    head = ",".join(ordered[:SUMMARY_LIMIT])
    suffix = ",…" if len(ordered) > SUMMARY_LIMIT else ""
    return f"{len(ordered)}:{head or '-'}{suffix}"


class _RoundGap:
    """The tool calls of one round that this request cannot execute."""

    __slots__ = ("requests", "available", "state", "event")

    def __init__(self, event, state, requests, available):
        self.event, self.state = event, state
        self.requests, self.available = requests, available

    def fill(self, blocks) -> int:
        """Answer every still-unanswered call so the round keeps a legal history."""
        if blocks is None:
            return 0
        answered = {getattr(block, "tool_call_id", None) for block in blocks}
        added = 0
        for call_id, name in self.requests:
            if not call_id or call_id in answered:
                continue
            blocks.append(_tool_result(call_id, self._message(name)))
            answered.add(call_id)
            added += 1
        if added:
            self.state["filled"] = self.state.get("filled", 0) + added
            turn, reference = turn_identity(self.event)
            logger.warning(
                "[CompanionV2] 未挂载工具调用已补上工具结果 reason=tool_not_in_request "
                "filled=%s available=%s turn=%s event_ref=%s",
                added, summarize_names(self.available), turn, reference)
        return added

    def build(self):
        blocks = []
        self.fill(blocks)
        return blocks

    def _message(self, name):
        """Answer in the host's own words so the model reacts the way it always does."""
        available = ",".join(sorted(self.available)) or "none"
        return f"error: Tool {name} not found. Available tools are: {available}"


def _tool_result(call_id: str, text: str):
    from astrbot.core.agent.message import ToolCallMessageSegment
    return ToolCallMessageSegment(role="tool", tool_call_id=call_id, content=text)


def _blocks_result(blocks):
    """The host reads ``kind`` and ``tool_call_result_blocks``; nothing else."""
    return SimpleNamespace(kind="tool_call_result_blocks", tool_call_result_blocks=blocks,
                           message_chain=None, cached_image=None)


def _round_text(response) -> bool:
    text = getattr(response, "completion_text", None)
    if isinstance(text, str) and text.strip():
        return True
    return bool(getattr(response, "result_chain", None))


def observe_round(event, state, request, response):
    """Report this round's undeclared tool names once, and return what to fill."""
    names = [name for name in (getattr(response, "tools_call_name", None) or ())
             if isinstance(name, str) and name]
    if not names:
        return None
    declared = declared_tool_names(request)
    if declared is None:
        return None
    runner = state.get("runner") if isinstance(state, Mapping) else None
    deferred_active = (
        getattr(runner, "tool_schema_mode", None) == "deferred_tool_search"
        or getattr(runner, "_deferred_tool_session", None) is not None
    )
    effective_declared = declared | DEFERRED_TOOL_META_NAMES if deferred_active else set(declared)
    getter = getattr(event, "get_extra", None) if event is not None else None
    if callable(getter):
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        core_state = getter(CORE_REPLY_CONTEXT_EXTRA)
        reg = core_state.get("_deferred_tool_registry") if isinstance(core_state, Mapping) else None
        if reg is not None and isinstance(getattr(reg, "deferred_by_name", None), Mapping):
            effective_declared = effective_declared | set(reg.deferred_by_name.keys())
    unknown = list(dict.fromkeys(name for name in names if name not in effective_declared))
    if not unknown:
        return None
    provider = getattr(getattr(state.get("runner"), "provider", None), "provider_config", {}) or {}
    provider_id = provider.get("id", "-") if isinstance(provider, Mapping) else "-"
    turn, reference = turn_identity(event)
    warned = state.setdefault("warned", {})
    for name in unknown:
        seen = warned.get(name, 0) + 1
        warned[name] = seen
        if seen > 1:
            continue
        logger.warning(
            "[CompanionV2] 模型请求了本轮未挂载的工具，已记录并继续 reason=tool_not_in_request "
            "tool=%s available=%s turn=%s event_ref=%s provider=%s round_text=%s",
            name, summarize_names(declared), turn, reference, provider_id,
            "yes" if _round_text(response) else "no")
    identifiers = list(getattr(response, "tools_call_ids", None) or ())
    requests = [(call_id, name) for name, call_id in zip(names, identifiers)
                if name in unknown and isinstance(call_id, str) and call_id]
    return _RoundGap(event, state, requests, declared)


def _host_tool_refusal_reason(content: str) -> str | None:
    """Return a concise Chinese reason for recognized AstrBot computer-tool refusals."""
    stripped = content.lstrip()
    lowered = stripped.lower()
    if lowered.startswith("error: local isolation unavailable."):
        return "AstrBot 因本地隔离不可用拦截了本次工具调用"
    if lowered.startswith("error: permission denied. local computer tools are disabled"):
        return "AstrBot 因当前用户角色未启用本地计算机工具拦截了本次工具调用"
    match = _ADMIN_OR_ROLE_POLICY_RE.match(stripped)
    if match:
        if "only allowed for admin users" in match.group(0).lower():
            return "AstrBot 因管理员权限限制拦截了本次工具调用"
        return "AstrBot 因本地权限策略限制拦截了本次工具调用"
    if _WINDOWS_WORKSPACE_ONLY_RE.match(stripped):
        return "AstrBot 因 Windows 本地隔离仅支持工作区范围拦截了本次工具调用"
    return None


def _clarify_host_tool_refusal_block(blocks, request, response) -> None:
    """Prepend an explicit execution status before AstrBot computer-tool refusals."""
    from .core_reply_tools import unwrap_deferred_tool_call

    names = getattr(response, "tools_call_name", None) or ()
    args_list = list(getattr(response, "tools_call_args", None) or ())
    declared = declared_tool_names(request) or ()
    identifiers = getattr(response, "tools_call_ids", None) or ()
    host_calls = {}
    for idx, (name, call_id) in enumerate(zip(names, identifiers)):
        if not isinstance(name, str) or not call_id:
            continue
        raw_arg = args_list[idx] if idx < len(args_list) else None
        resolved_name, _ = unwrap_deferred_tool_call(name, raw_arg)
        if (
            isinstance(resolved_name, str)
            and resolved_name.startswith(_HOST_COMPUTER_TOOL_PREFIX)
            and resolved_name not in DEFERRED_TOOL_META_NAMES
            and resolved_name in declared
        ):
            host_calls[call_id] = resolved_name
    if not host_calls:
        return
    for block in blocks or ():
        if block.tool_call_id not in host_calls:
            continue
        content = block.content
        if not isinstance(content, str):
            continue
        stripped = content.lstrip()
        if stripped.startswith(_HOST_TOOL_BLOCKED_MARKER):
            continue
        reason = _host_tool_refusal_reason(stripped)
        if not reason:
            continue
        header = f"{_HOST_TOOL_BLOCKED_MARKER} {reason}，{_HOST_TOOL_BLOCKED_GUIDANCE}"
        block.content = f"{header}\n\n{stripped.rstrip()}"


def _resolve_group_tool_step_cap(event) -> int:
    """Return configured group-only soft tool-step cap (0 = follow AstrBot global limit)."""
    try:
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA
        from .core_reply_tools import resolve_group_max_tool_steps
        getter = getattr(event, "get_extra", None)
        core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
        prepared = core.get("prepared") if isinstance(core, Mapping) else None
        return resolve_group_max_tool_steps(prepared)
    except Exception:
        return 0


def _append_group_cap_notice(blocks, *, used: int, cap: int) -> None:
    if not blocks:
        return
    notice = (
        f"\n\n[SYSTEM NOTICE: Group turn tool-step limit reached ({used}/{cap}). "
        "Do not call any more tools in this turn; answer directly with the information you already have.]"
    )
    last_block = blocks[-1]
    content = getattr(last_block, "content", None)
    if isinstance(content, str):
        if "Group turn tool-step limit reached" not in content:
            last_block.content = content + notice
    elif isinstance(content, list):
        try:
            from astrbot.core.agent.message import TextPart
            last_block.content = [*content, TextPart(text=notice)]
        except Exception:
            pass


def _provider_accepts_tool_choice(provider: Any) -> bool:
    """Return True when a provider's chat method accepts a ``tool_choice`` keyword."""
    if provider is None:
        return False
    for method_name in ("text_chat_stream", "text_chat"):
        method = getattr(provider, method_name, None)
        if not callable(method):
            continue
        try:
            params = inspect.signature(method).parameters
        except (TypeError, ValueError):
            continue
        if "tool_choice" in params or any(
            param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values()
        ):
            return True
    return False


def _suppress_runner_tools_for_group_cap(state: dict[str, Any], runner: Any, run_context: Any) -> None:
    """Suppress further tool calls after group cap without altering wire ``tools`` declarations.

    Clearing ``req.func_tool`` or ``ctx.tools`` mid-loop changes the provider's wire
    ``tools`` schema array and invalidates the KV-cache prefix on the final reply
    turn.  Instead, keep ``req.func_tool`` / ``ctx.tools`` byte-identical, pass
    ``tool_choice="none"`` via ``req.extra_body`` and the runner's model-argument
    builder when supported, and enforce dispatch-time refusal in ``guarded_tools``
    if the model still emits a tool call.
    """
    if state.get("_group_cap_tools_suppressed"):
        return
    req = getattr(runner, "req", None)
    if req is not None:
        req_local = getattr(req, "__dict__", {})
        had_extra_body = "extra_body" in req_local
        prev_extra_body = req_local.get("extra_body") if had_extra_body else getattr(req, "extra_body", None)
        if isinstance(prev_extra_body, Mapping):
            next_extra_body = dict(prev_extra_body)
            next_extra_body["tool_choice"] = "none"
        else:
            next_extra_body = {"tool_choice": "none"}
        try:
            setattr(req, "extra_body", next_extra_body)
            state["_group_cap_saved_extra_body"] = (req, had_extra_body, prev_extra_body)
        except Exception:
            pass

    model_args_fn = getattr(runner, "_model_arguments", None)
    if callable(model_args_fn) and "_group_cap_saved_model_args" not in state:
        runner_local = getattr(runner, "__dict__", {})
        had_local_model_args = "_model_arguments" in runner_local
        prev_model_args = runner_local.get("_model_arguments")

        def guarded_model_arguments(*args, **kwargs):
            payload = model_args_fn(*args, **kwargs)
            if state.get("group_tool_cap_tripped") and isinstance(payload, dict):
                active_provider = args[0] if args else kwargs.get("active_provider")
                if active_provider is None or _provider_accepts_tool_choice(active_provider):
                    payload["tool_choice"] = "none"
            return payload

        try:
            setattr(runner, "_model_arguments", guarded_model_arguments)
            state["_group_cap_saved_model_args"] = (
                runner, had_local_model_args, prev_model_args, guarded_model_arguments,
            )
        except Exception:
            pass
    state["_group_cap_tools_suppressed"] = True


def _restore_group_cap_state(state: dict[str, Any]) -> None:
    saved_extra = state.pop("_group_cap_saved_extra_body", None)
    if isinstance(saved_extra, tuple) and len(saved_extra) == 3:
        req, had_extra_body, prev_extra_body = saved_extra
        try:
            if had_extra_body:
                setattr(req, "extra_body", prev_extra_body)
            elif hasattr(req, "extra_body"):
                delattr(req, "extra_body")
        except Exception:
            pass
    saved_model_args = state.pop("_group_cap_saved_model_args", None)
    if isinstance(saved_model_args, tuple) and len(saved_model_args) == 4:
        runner_obj, had_local, prev_fn, wrapper_fn = saved_model_args
        try:
            if getattr(runner_obj, "_model_arguments", None) is wrapper_fn:
                if had_local:
                    setattr(runner_obj, "_model_arguments", prev_fn)
                else:
                    delattr(runner_obj, "_model_arguments")
        except Exception:
            pass
    saved_budget = state.pop("_group_cap_saved_budget", None)
    runner = state.get("runner")
    if saved_budget is not None and runner is not None:
        had_budget, prev_budget = saved_budget
        try:
            if had_budget:
                setattr(runner, "_step_budget_max", prev_budget)
            elif hasattr(runner, "_step_budget_max"):
                delattr(runner, "_step_budget_max")
        except Exception:
            pass


def install_core_reply_tool_guard(event, run_context):
    """Watch this turn's tool rounds from the host's own dispatch point.

    Installed on top of the existing dispatch observer, so the guard sees a round
    before anything else looks at it.  Every step fails open: an unusable host
    shape returns None and the turn behaves exactly as it does without the guard.
    """
    try:
        if not is_managed_request(event):
            return None
        from .core_reply_tool_dispatch import active_core_runner
        runner = active_core_runner(event, run_context)
        if runner is None:
            return None
        existing = event.get_extra(CORE_TOOL_GUARD_EXTRA)
        if (isinstance(existing, dict) and existing.get("runner") is runner
                and not existing.get("restored")):
            return existing
        original = getattr(runner, HANDLE_FUNCTION_TOOLS, None)
        if not callable(original):
            return None
        local = getattr(runner, "__dict__", {})
        group_cap = _resolve_group_tool_step_cap(event)
        state = {"runner": runner, "run_context": run_context, "warned": {}, "filled": 0,
                 "group_tool_step_cap": group_cap, "group_tool_steps": 0, "group_tool_cap_tripped": False,
                 "previous": (HANDLE_FUNCTION_TOOLS in local, local.get(HANDLE_FUNCTION_TOOLS)),
                 "wrapper": None, "restored": False}
        if group_cap > 0:
            current_budget = getattr(runner, "_step_budget_max", None)
            if type(current_budget) is int and current_budget > group_cap:
                state["_group_cap_saved_budget"] = ("_step_budget_max" in local, current_budget)
                try:
                    setattr(runner, "_step_budget_max", group_cap)
                except Exception:
                    state.pop("_group_cap_saved_budget", None)

        async def guarded_tools(*args, **kwargs):
            request = _argument(args, kwargs, "req", 0)
            response = _argument(args, kwargs, "llm_response", 1)
            if state["group_tool_step_cap"] > 0 and state["group_tool_cap_tripped"]:
                identifiers = list(getattr(response, "tools_call_ids", None) or ())
                refused = [
                    _tool_result(
                        call_id,
                        "error: Group turn tool-step limit reached; do not call more tools and answer directly.",
                    )
                    for call_id in identifiers
                    if isinstance(call_id, str) and call_id
                ]
                if refused:
                    yield _blocks_result(refused)
                return
            try:
                gap = observe_round(event, state, request, response)
            except Exception as error:
                # A detector that raises must never cost the round AstrBot is
                # already executing; report it and behave as if not installed.
                logger.warning("[CompanionV2] 工具缺席兜底判定失败 reason=detector_error error_type=%s",
                               type(error).__name__)
                gap = None
            carried = False
            cap = state["group_tool_step_cap"]
            cap_reached_this_round = False
            if cap > 0:
                state["group_tool_steps"] += 1
                if state["group_tool_steps"] >= cap:
                    state["group_tool_cap_tripped"] = True
                    cap_reached_this_round = True
                    _suppress_runner_tools_for_group_cap(state, runner, run_context)
                    _turn, reference = turn_identity(event)
                    logger.info(
                        "[CompanionV2] 群聊单轮工具步数达到软上限，引导模型直接收口作答 event_ref=%s steps=%d cap=%d",
                        reference, state["group_tool_steps"], cap,
                    )
            try:
                async for item in original(*args, **kwargs):
                    if getattr(item, "kind", None) == "tool_call_result_blocks":
                        carried = True
                        try:
                            if gap is not None:
                                gap.fill(item.tool_call_result_blocks)
                        except Exception as error:
                            logger.warning(
                                "[CompanionV2] 工具结果补齐失败 reason=shape_changed error_type=%s",
                                type(error).__name__)
                        try:
                            _clarify_host_tool_refusal_block(
                                item.tool_call_result_blocks, request, response,
                            )
                        except Exception as error:
                            logger.warning(
                                "[CompanionV2] 工具拒绝反馈整理失败 error_type=%s",
                                type(error).__name__)
                        if cap_reached_this_round:
                            _append_group_cap_notice(
                                item.tool_call_result_blocks,
                                used=state["group_tool_steps"],
                                cap=cap,
                            )
                    yield item
            except (GeneratorExit, asyncio.CancelledError):
                # The host stopped reading this round; the turn's own close hook
                # puts the runner back. Disarming here would leave later rounds of
                # the same turn unguarded.
                raise
            if gap is not None and not carried:
                # The host answered nothing for this round (its own early return
                # for a request without tools). Writing the results here keeps the
                # assistant tool call paired, which is what the next request needs.
                blocks = gap.build()
                if blocks:
                    if cap_reached_this_round:
                        _append_group_cap_notice(blocks, used=state["group_tool_steps"], cap=cap)
                    yield _blocks_result(blocks)

        state["wrapper"] = guarded_tools
        try:
            setattr(runner, HANDLE_FUNCTION_TOOLS, guarded_tools)
        except Exception as error:
            logger.warning("[CompanionV2] 工具缺席兜底不可用 reason=install_failed error_type=%s",
                           type(error).__name__)
            return None
        event.set_extra(CORE_TOOL_GUARD_EXTRA, state)
        return state
    except Exception as error:
        logger.warning("[CompanionV2] 工具缺席兜底不可用 reason=install_failed error_type=%s",
                       type(error).__name__)
        return None


def _argument(args, kwargs, name, index):
    if len(args) > index:
        return args[index]
    return kwargs.get(name)


def close_core_reply_tool_guard(event, run_context=None):
    """Put the runner's own dispatch method back; safe to call more than once."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TOOL_GUARD_EXTRA) if callable(getter) else None
    if not isinstance(state, dict) or state.get("restored"):
        return
    if run_context is not None and state.get("run_context") is not run_context:
        return
    state["restored"] = True
    _restore_group_cap_state(state)
    runner, wrapper = state.get("runner"), state.get("wrapper")
    had_local, previous = state.get("previous") or (False, None)
    try:
        if getattr(runner, HANDLE_FUNCTION_TOOLS, None) is wrapper:
            if had_local:
                setattr(runner, HANDLE_FUNCTION_TOOLS, previous)
            else:
                delattr(runner, HANDLE_FUNCTION_TOOLS)
    except Exception:
        pass
    if state.get("filled") or state.get("warned"):
        logger.info("[CompanionV2] 工具缺席兜底结束 missing_tools=%s filled=%s",
                    ",".join(sorted(state.get("warned") or ())) or "-", state.get("filled", 0))


def undeclared_companion_calls(messages, declared) -> list[dict[str, Any]]:
    """Assistant tool calls to this plugin that ``declared`` does not offer.

    ``declared is None`` means the request's declarations could not be read, which
    is not the same as "declares nothing": nothing is reported then.
    """
    if declared is None:
        return []
    found = []
    for message in messages or ():
        if _value(message, "role") != "assistant":
            continue
        for call in _value(message, "tool_calls") or ():
            name = _call_name(call)
            if not isinstance(name, str) or not name.startswith(COMPANION_TOOL_PREFIX):
                continue
            if name in declared:
                continue
            found.append({"name": name, "id": _call_id(call), "message": message})
    return found


def drop_undeclared_companion_calls(messages, declared) -> dict[str, Any]:
    """Remove the companion tool calls this request cannot execute, with results.

    Both sides go together so the pairing the caller just proved stays legal: a
    call without its result kills the next request, and a result without its call
    is rejected as well.  Declared companion tools are untouched, and no other
    plugin's tool calls are ever rewritten here -- only our own namespace, which
    is what this plugin wrote into the history in the first place.
    """
    if not isinstance(messages, list) or not messages:
        return {}
    dropped = undeclared_companion_calls(messages, declared)
    if not dropped:
        return {}
    names = sorted({item["name"] for item in dropped})
    ids = {item["id"] for item in dropped if isinstance(item.get("id"), str) and item["id"]}
    by_message: dict[int, set[str]] = {}
    for item in dropped:
        by_message.setdefault(id(item["message"]), set()).add(item["name"])
    survivors, results, emptied = [], 0, 0
    for message in messages:
        if _value(message, "role") == "tool" and _value(message, "tool_call_id") in ids:
            results += 1
            continue
        wanted = by_message.get(id(message))
        if wanted:
            calls = list(_value(message, "tool_calls") or ())
            kept = [call for call in calls if _call_name(call) not in wanted]
            if len(kept) != len(calls):
                if kept:
                    _set_value(message, "tool_calls", kept)
                else:
                    _drop_value(message, "tool_calls")
                    if not _has_content(message):
                        # The message existed only to carry the call; keeping an
                        # empty assistant turn would make the model answer its own
                        # silence.
                        emptied += 1
                        continue
        survivors.append(message)
    messages[:] = survivors
    return {"names": names, "calls": len(dropped), "results": results, "emptied": emptied}


def _has_content(message) -> bool:
    content = _value(message, "content")
    if isinstance(content, str):
        return bool(content.strip())
    return bool(content)


def _set_value(message, key, value) -> bool:
    if isinstance(message, Mapping):
        if not isinstance(message, dict):
            return False
        message[key] = value
        return True
    try:
        setattr(message, key, value)
    except Exception:
        return False
    return True


def _drop_value(message, key) -> bool:
    if isinstance(message, Mapping):
        if not isinstance(message, dict) or key not in message:
            return False
        message.pop(key, None)
        return True
    try:
        setattr(message, key, None)
    except Exception:
        return False
    return True


def _value(item, key, default=None):
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _call_name(call):
    name = _value(_value(call, "function"), "name")
    return name if isinstance(name, str) else None


def _call_id(call):
    identifier = _value(call, "id")
    return identifier if isinstance(identifier, str) else None
