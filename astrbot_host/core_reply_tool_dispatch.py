"""Bind native tool dispatch independently of optional usage statistics."""

import asyncio
from contextlib import aclosing
import inspect
import logging
from pathlib import Path
import re
import time
from types import SimpleNamespace

from .core_reply_turn_gate import (
    begin_core_reply_tool_batch, discard_skipped_core_reply, restore_core_turn_text,
)


CORE_TOOL_DISPATCH_EXTRA = "_companion_v2_core_tool_dispatch"
_IMAGE_PART_HEADER_RE = re.compile(r"^\[Image from tool '([^']+)', path='(.+)'\]$")
_DATA_URL_MIME_RE = re.compile(r"^data:([^;,]+);base64,", re.IGNORECASE)
_INDEXED_STEM_RE = re.compile(r"^(.+)_\d+$")
logger = logging.getLogger(__name__)


def is_core_tool_batch_active(event) -> bool:
    """Return True while the native runner is executing a tool-call batch on *event*."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TOOL_DISPATCH_EXTRA) if callable(getter) else None
    return isinstance(state, dict) and bool(state.get("batch_active"))


def has_core_tool_round_started(event) -> bool:
    """Return True once *event* has entered or completed at least one native tool-call round."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TOOL_DISPATCH_EXTRA) if callable(getter) else None
    if not isinstance(state, dict):
        return False
    if state.get("batch_active"):
        return True
    try:
        return int(state.get("tool_rounds_started", 0) or 0) > 0
    except (TypeError, ValueError):
        return False


def core_tool_round_names(event) -> tuple[str, ...]:
    """Return tool names recorded across started tool-call rounds on *event*."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TOOL_DISPATCH_EXTRA) if callable(getter) else None
    if not isinstance(state, dict):
        return ()
    raw = state.get("tool_round_names")
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(str(name) for name in raw if isinstance(name, str) and name)


def _extract_round_tool_names(response) -> tuple[str, ...]:
    """Extract resolved tool names from a tool-calling LLM response."""
    raw_names = getattr(response, "tools_call_name", None) or ()
    raw_args = list(getattr(response, "tools_call_args", None) or ())
    if not raw_names:
        return ()
    try:
        from .core_reply_tools import unwrap_deferred_tool_call
    except Exception:
        unwrap_deferred_tool_call = None
    resolved: list[str] = []
    for idx, name in enumerate(raw_names):
        if not isinstance(name, str) or not name.strip():
            continue
        cleaned = name.strip()
        if callable(unwrap_deferred_tool_call):
            arg_item = raw_args[idx] if idx < len(raw_args) else None
            try:
                unwrapped, _ = unwrap_deferred_tool_call(cleaned, arg_item)
                if isinstance(unwrapped, str) and unwrapped.strip():
                    cleaned = unwrapped.strip()
            except Exception:
                pass
        if cleaned not in resolved:
            resolved.append(cleaned)
    return tuple(resolved)


def active_core_runner(event, run_context):
    def _matches(candidate):
        return (
            candidate is not None
            and getattr(candidate, "run_context", None) is run_context
            and getattr(getattr(run_context, "context", None), "event", None) is event
        )

    from .astrbot_compat import active_host_runners
    registry = active_host_runners()
    if registry is not None:
        runner = registry.get(event.unified_msg_origin)
        if _matches(runner):
            return runner

    ctx = getattr(run_context, "context", None)
    runner = getattr(getattr(getattr(ctx, "_output_turn", None), "session", None), "_runner", None)
    if _matches(runner):
        return runner
    rt = getattr(ctx, "_runtime", None)
    umo = getattr(event, "unified_msg_origin", None)
    active_turn = getattr(rt, "active_turn", None)
    if callable(active_turn) and umo is not None:
        try:
            turn = active_turn(umo)
        except Exception:
            return None
        runner = getattr(getattr(turn, "session", None), "_runner", None)
        if _matches(runner):
            return runner
    return None


def _cached_images_from_image_parts(image_parts, response):
    """Read early 4.30 cache events using the tool name and call ID from the same batch."""
    from .core_reply_tools import unwrap_deferred_tool_call

    raw_names = getattr(response, "tools_call_name", None) or ()
    raw_args = list(getattr(response, "tools_call_args", None) or ())
    raw_ids = getattr(response, "tools_call_ids", None) or ()
    calls = set()
    for idx, (name, call_id) in enumerate(zip(raw_names, raw_ids)):
        calls.add((name, call_id))
        arg_item = raw_args[idx] if idx < len(raw_args) else None
        resolved_name, _ = unwrap_deferred_tool_call(name, arg_item)
        if resolved_name != name:
            calls.add((resolved_name, call_id))
    pending_header = None
    for part in image_parts:
        if getattr(part, "type", None) == "text":
            pending_header = _IMAGE_PART_HEADER_RE.fullmatch((getattr(part, "text", "") or "").strip())
            continue
        image_url = getattr(part, "image_url", None)
        if pending_header is None or image_url is None:
            pending_header = None
            continue
        tool_name, file_path = pending_header.groups()
        pending_header = None
        actual_path = getattr(image_url, "id", None)
        call = _INDEXED_STEM_RE.fullmatch(Path(file_path).stem)
        if (actual_path and actual_path != file_path) or not call or (tool_name, call[1]) not in calls:
            continue
        mime = _DATA_URL_MIME_RE.match(getattr(image_url, "url", "") or "")
        yield SimpleNamespace(tool_name=tool_name, tool_call_id=call[1], file_path=file_path,
                              mime_type=mime[1] if mime else "image/png")


def _observe_cached_image(event, cached_image, *, seen=None) -> None:
    if cached_image is None:
        return
    if isinstance(seen, set):
        key = (
            str(getattr(cached_image, "tool_name", "") or ""),
            str(getattr(cached_image, "tool_call_id", "") or ""),
            str(getattr(cached_image, "file_path", "") or ""),
        )
        if key in seen:
            return
        seen.add(key)
    from .core_reply_image_delivery import observe_generated_image_cache
    from .core_reply_reactions import observe_core_cached_image
    from .core_reply_external_images import observe_external_cached_image
    observe_generated_image_cache(event, cached_image)
    observe_core_cached_image(event, cached_image)
    observe_external_cached_image(event, cached_image)


def restore_core_tool_dispatch(event, run_context=None):
    state = event.get_extra(CORE_TOOL_DISPATCH_EXTRA)
    if not isinstance(state, dict) or (run_context is not None and state["run_context"] is not run_context):
        return
    restore_core_turn_text(event)
    runner = state["runner"]
    if "budget_max" in state:
        runner._step_budget_max = state["budget_max"]
    saved_providers = state.pop("_saved_fast_path_providers", None)
    if isinstance(saved_providers, dict):
        for attr_name, (had_attr, old_val) in saved_providers.items():
            try:
                if had_attr:
                    setattr(runner, attr_name, old_val)
                elif hasattr(runner, attr_name):
                    delattr(runner, attr_name)
            except Exception:
                pass
    for name, (had_local, old_local, wrapper) in state["methods"].items():
        try:
            if getattr(runner, name, None) is wrapper:
                if had_local:
                    setattr(runner, name, old_local)
                else:
                    delattr(runner, name)
        except Exception:
            pass
    state["restored"] = True


def observe_core_tool_dispatch_begin(event, run_context, *, on_failure=None):
    """Capture authentic call IDs at the SDK dispatch point, before execution."""
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA, assert_core_reply_connection, watch_core_reply_connection
    if not isinstance(event.get_extra(CORE_REPLY_CONTEXT_EXTRA), dict):
        return None
    runner = active_core_runner(event, run_context)
    if runner is None:
        return None
    watch_core_reply_connection(event)
    state = event.get_extra(CORE_TOOL_DISPATCH_EXTRA)
    if isinstance(state, dict) and state["runner"] is runner and not state["restored"]:
        if on_failure is not None:
            state["on_failure"] = on_failure
        return state
    original_tools, original_step = getattr(runner, "_handle_function_tools", None), getattr(runner, "step", None)
    if not callable(original_tools) or not callable(original_step):
        return None
    state = {"runner": runner, "run_context": run_context, "methods": {}, "finished": [],
             "on_failure": on_failure,
             "restored": False, "batch_active": False, "tool_rounds_started": 0,
             "tool_round_names": [], "silent_pending": False,
             "deferred_append_follow_ups": False, "batch_seen_images": None}
    original_consume = getattr(runner, "_consume_follow_up_notice", None)
    original_append_follow_ups = getattr(runner, "_append_pending_follow_ups", None)
    original_prepare_tool_result = getattr(runner, "prepare_tool_result", None)
    original_model_arguments = getattr(runner, "_model_arguments", None)

    core_ctx = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    fast_path_meta = core_ctx.get("_group_banter_fast_path") if isinstance(core_ctx, dict) else None
    fast_path_active = isinstance(fast_path_meta, dict) and fast_path_meta.get("active") is True
    fast_thinking_mode = (
        str(fast_path_meta.get("thinking_mode") or "inherit").strip().lower()
        if fast_path_active
        else "inherit"
    )
    fast_provider_id = (
        str(fast_path_meta.get("provider_id") or "").strip()
        if fast_path_active
        else ""
    )
    # Mode 1 (same flagship model, provider_id=="") preserves tools & KV prefix verbatim;
    # Mode 2 (independent fast provider) enforces true 0-tool wire arguments.
    fast_zero_tool = bool(
        fast_path_active
        and (
            fast_path_meta.get("zero_tool_wire") is True
            if "zero_tool_wire" in fast_path_meta
            else bool(fast_provider_id)
        )
    )

    def _provider_accepts_reasoning_effort(provider_obj) -> bool:
        for fn_name in ("text_chat_stream", "text_chat"):
            fn = getattr(provider_obj, fn_name, None)
            if not callable(fn):
                continue
            try:
                sig = inspect.signature(fn)
            except (TypeError, ValueError):
                continue
            for param in sig.parameters.values():
                if param.kind is inspect.Parameter.VAR_KEYWORD or param.name == "reasoning_effort":
                    return True
        return False

    fast_provider_switched = None
    if fast_zero_tool and fast_provider_id:
        from .live_provider_catalog import get_live_provider

        fast_provider_switched = get_live_provider(core_ctx.get("_native_context"), fast_provider_id, kind="text")

    def project_banter_arguments(active_provider, payload, *, include_model):
        if fast_path_active and isinstance(payload, dict):
            if fast_zero_tool:
                payload["func_tool"] = None
            if fast_provider_switched is not None and active_provider is fast_provider_switched:
                if include_model:
                    get_model = getattr(fast_provider_switched, "get_model", None)
                    try:
                        target_model = get_model() if callable(get_model) else None
                    except Exception:
                        target_model = None
                    if isinstance(target_model, str) and target_model.strip():
                        payload["model"] = target_model.strip()
                    else:
                        payload.pop("model", None)
                else:
                    payload.pop("model", None)
            if (
                fast_thinking_mode in {"low", "minimal", "off"}
                and _provider_accepts_reasoning_effort(active_provider)
            ):
                # OpenAI-compatible & Ollama endpoints expect "none" rather than "off";
                # Gemini accepts both "OFF" and "NONE" natively.
                wire_effort = "none" if fast_thinking_mode == "off" else fast_thinking_mode
                payload["reasoning_effort"] = wire_effort
        return payload

    def wrapped_model_arguments(active_provider, func_tool, *, include_model=True):
        effective_tools = None if fast_zero_tool else func_tool
        payload = original_model_arguments(active_provider, effective_tools, include_model=include_model)
        return project_banter_arguments(active_provider, payload, include_model=include_model)

    def consume_follow_up():
        # A later tool in this batch can still choose to listen. Do not mark new
        # input consumed until the complete batch has made its participation choice.
        if state["batch_active"] or state["silent_pending"]:
            return ""
        return original_consume()

    async def append_pending_follow_ups(*args, **kwargs):
        # AstrBot 4.30+: pause async follow-up consumption during a tool batch
        # or after a listening decision declines this turn.
        if state["silent_pending"]:
            return None
        if state["batch_active"]:
            state["deferred_append_follow_ups"] = True
            return None
        return await original_append_follow_ups(*args, **kwargs)

    async def prepared_tool_result(*args, **kwargs):
        result = await original_prepare_tool_result(*args, **kwargs)
        if state["batch_active"] and isinstance(result, tuple) and len(result) >= 2:
            cached_images = result[1]
            seen = state.get("batch_seen_images")
            for cached_image in cached_images or ():
                try:
                    _observe_cached_image(event, cached_image, seen=seen)
                except Exception:
                    pass
        return result

    def cleanup_dispatch():
        # Cancellation or a failed done hook can bypass the normal close sequence.
        # Release deferred input and unwind the instance wrappers from outside in.
        from .core_reply_turn_gate import _finish_gate, turn_gate
        from .core_reply_tool_guard import close_core_reply_tool_guard
        try:
            from .core_reply_external_images import clear_active_external_tools
            clear_active_external_tools(event)
        except Exception:
            pass
        resolve = getattr(runner, "_resolve_unconsumed_follow_ups", None)
        if callable(resolve):
            resolve()
        _finish_gate(turn_gate(event))
        close_core_reply_tool_guard(event, run_context)
        restore_core_tool_dispatch(event, run_context)

    async def bound_tools(*args, **kwargs):
        assert_core_reply_connection(event)
        # Text the round gate withheld belongs on the response again before the
        # tool runs: the SDK writes the assistant history from it right below.
        restore_core_turn_text(event)
        response = args[1] if len(args) > 1 else kwargs.get("llm_response")
        # A binding error leaves the tool unavailable; it must never substitute
        # a model-supplied ID or execute an operation under a guessed identity.
        try:
            if active_core_runner(event, run_context) is runner:
                from .core_reply_tools import observe_core_tool_calls
                begin_core_reply_tool_batch(event, response)
                observe_core_tool_calls(event, response, run_context)
        except Exception as error:
            logger.warning("[CompanionV2] 核心工具调用绑定暂不可用 error_type=%s", type(error).__name__)
        blocks = None
        seen_images = set()
        round_tool_names = _extract_round_tool_names(response)
        state["batch_active"] = True
        state["tool_rounds_started"] = int(state.get("tool_rounds_started", 0) or 0) + 1
        recorded_names = state.setdefault("tool_round_names", [])
        for tool_name in round_tool_names:
            if tool_name not in recorded_names:
                recorded_names.append(tool_name)
        try:
            from .core_reply_steering import mark_steering_tool_round_started
            mark_steering_tool_round_started(event, tool_names=round_tool_names)
        except Exception:
            pass
        state["batch_seen_images"] = seen_images
        state["deferred_append_follow_ups"] = False
        try:
            async for item in original_tools(*args, **kwargs):
                assert_core_reply_connection(event)
                item_kind = getattr(item, "kind", None)
                if item_kind == "tool_call_result_blocks":
                    blocks = item.tool_call_result_blocks
                try:
                    if item_kind == "cached_image" and getattr(item, "cached_image", None) is not None:
                        _observe_cached_image(event, item.cached_image, seen=seen_images)
                    elif (not callable(original_prepare_tool_result) and item_kind == "image_parts"
                          and getattr(item, "image_parts", None)):
                        for cached_image in _cached_images_from_image_parts(item.image_parts, response=response):
                            _observe_cached_image(event, cached_image, seen=seen_images)
                    if (
                        item_kind == "tool_call_result_blocks"
                        or getattr(getattr(item, "message_chain", None), "type", None) == "tool_call_result"
                    ):
                        from .core_reply_external_images import clear_active_external_tools
                        clear_active_external_tools(event)
                except Exception:
                    pass
                yield item
                assert_core_reply_connection(event)
            if discard_skipped_core_reply(event):
                state["silent_pending"] = True
                state["deferred_append_follow_ups"] = False
                state["budget_max"] = getattr(runner, "_step_budget_max", None)
                state["tool_set"] = runner.req.func_tool
                # The native step still has to append this batch to both histories.
                # Its budget notice asks for another answer, which this turn declined.
                runner._step_budget_max = None
            elif blocks and callable(original_consume):
                notice = original_consume()
                if notice:
                    from astrbot.core.agent.message import TextPart
                    last = blocks[-1]
                    if isinstance(last.content, str):
                        last.content += notice
                    else:
                        last.content = [*(last.content or ()), TextPart(text=notice)]
            elif state.get("deferred_append_follow_ups") and callable(original_append_follow_ups):
                state["deferred_append_follow_ups"] = False
                await original_append_follow_ups()
        except (asyncio.CancelledError, GeneratorExit):
            cleanup_dispatch()
            raise
        except Exception:
            # Native user-stop exceptions still run the host's abort hook, which
            # owns ordinary draft delivery. Only release our deferred input here.
            resolve = getattr(runner, "_resolve_unconsumed_follow_ups", None)
            if callable(resolve):
                resolve()
            raise
        finally:
            try:
                from .core_reply_external_images import clear_active_external_tools
                clear_active_external_tools(event)
            except Exception:
                pass
            state["batch_seen_images"] = None
            state["batch_active"] = False

    async def complete_skipped_turn():
        from astrbot.core.agent.runners.base import AgentState
        from astrbot.core.provider.entities import LLMResponse

        # on_agent_begin runs inside the first step, so its wrapper only takes
        # effect on the next step. At the budget boundary the host may have added
        # its forced-answer instruction before reaching that wrapper. The native
        # batch is already recorded; only that exact trailing host notice is removed.
        messages = runner.run_context.messages
        if (state["budget_max"] is not None
                and runner._step_budget_used >= state["budget_max"]
                and runner.req.func_tool is None and state["tool_set"] is not None):
            if (messages and messages[-1].role == "user"
                    and messages[-1].content == runner.MAX_STEPS_REACHED_PROMPT):
                messages.pop()
            runner.req.func_tool = state["tool_set"]
        discard_skipped_core_reply(event)
        state["silent_pending"] = False
        state["silently_completed"] = True
        runner.final_llm_resp = LLMResponse(role="assistant", completion_text="")
        runner._transition_state(AgentState.DONE)
        runner.stats.end_time = time.time()
        try:
            if not getattr(runner, "_done_hook_called", False):
                if hasattr(runner, "_done_hook_called"):
                    runner._done_hook_called = True
                await runner.agent_hooks.on_agent_done(run_context, runner.final_llm_resp)
        except Exception:
            logger.exception("[CompanionV2] 群聊旁听结束回调失败")
        finally:
            cleanup_dispatch()
        logger.info("[CompanionV2] 群聊旁听已静默结束原生 Agent")

    def observe_failure():
        callback = state.pop("on_failure", None)
        if callback is not None:
            try:
                callback()
            except Exception:
                logger.debug("[CompanionV2] 核心回复失败观察未能登记", exc_info=True)

    # The first step is already running when on_agent_begin installs this
    # observer. The iterator is entered later and yields only the final error
    # after the host has exhausted provider fallbacks.
    original_fallback = getattr(runner, "_iter_llm_responses_with_fallback", None)

    async def observed_fallback(*args, **kwargs):
        try:
            async with aclosing(original_fallback(*args, **kwargs)) as responses:
                async for response in responses:
                    if getattr(response, "role", None) == "err" and not getattr(response, "is_chunk", False):
                        observe_failure()
                    yield response
        except Exception:
            observe_failure()
            raise

    async def observed_step(*args, **kwargs):
        failed = False
        try:
            assert_core_reply_connection(event)
            watch_core_reply_connection(event)
            if not state["silent_pending"]:
                async for item in original_step(*args, **kwargs):
                    assert_core_reply_connection(event)
                    yield item
            if state["silent_pending"]:
                await complete_skipped_turn()
        except BaseException as error:
            failed = True
            if isinstance(error, Exception):
                observe_failure()
            cleanup_dispatch()
            raise
        finally:
            try:
                done = runner.done()
            except Exception:
                done = False
            if failed or done:
                for callback in tuple(state["finished"]):
                    try:
                        callback(runner, failed)
                    except Exception:
                        pass
                restore_core_tool_dispatch(event, run_context)

    event.set_extra(CORE_TOOL_DISPATCH_EXTRA, state)
    try:
        if fast_provider_switched is not None and fast_provider_switched is not getattr(runner, "provider", None):
            saved_providers = {}
            state["_saved_fast_path_providers"] = saved_providers
            for attr_name in ("provider", "_configured_provider"):
                if attr_name == "_configured_provider" and not hasattr(runner, attr_name):
                    continue
                had_attr = attr_name in getattr(runner, "__dict__", {})
                saved_providers[attr_name] = (had_attr, getattr(runner, attr_name, None))
                setattr(runner, attr_name, fast_provider_switched)
        wrappers = [("_handle_function_tools", bound_tools), ("step", observed_step)]
        if callable(original_fallback):
            wrappers.append(("_iter_llm_responses_with_fallback", observed_fallback))
        if callable(original_consume):
            wrappers.append(("_consume_follow_up_notice", consume_follow_up))
        if callable(original_append_follow_ups):
            wrappers.append(("_append_pending_follow_ups", append_pending_follow_ups))
        if callable(original_prepare_tool_result):
            wrappers.append(("prepare_tool_result", prepared_tool_result))
        if fast_path_active and callable(original_model_arguments):
            wrappers.append(("_model_arguments", wrapped_model_arguments))
        elif fast_path_active:
            state["project_banter_arguments"] = project_banter_arguments
        for name, wrapper in wrappers:
            local = getattr(runner, "__dict__", {})
            state["methods"][name] = (name in local, local.get(name), wrapper)
            setattr(runner, name, wrapper)
    except Exception:
        restore_core_tool_dispatch(event, run_context)
        return None
    return state
