"""Bind native tool dispatch independently of optional usage statistics."""

import asyncio
from contextlib import aclosing
import logging
import time

from .core_reply_turn_gate import (
    begin_core_reply_tool_batch, discard_skipped_core_reply, restore_core_turn_text,
)


CORE_TOOL_DISPATCH_EXTRA = "_companion_v2_core_tool_dispatch"
logger = logging.getLogger(__name__)


def is_core_tool_batch_active(event) -> bool:
    """Return True while the native runner is executing a tool-call batch on *event*."""
    getter = getattr(event, "get_extra", None)
    state = getter(CORE_TOOL_DISPATCH_EXTRA) if callable(getter) else None
    return isinstance(state, dict) and bool(state.get("batch_active"))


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


def restore_core_tool_dispatch(event, run_context=None):
    state = event.get_extra(CORE_TOOL_DISPATCH_EXTRA)
    if not isinstance(state, dict) or (run_context is not None and state["run_context"] is not run_context):
        return
    restore_core_turn_text(event)
    runner = state["runner"]
    if "budget_max" in state:
        runner._step_budget_max = state["budget_max"]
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
             "restored": False, "batch_active": False, "silent_pending": False}
    original_consume = getattr(runner, "_consume_follow_up_notice", None)
    original_prepare_result = getattr(runner, "prepare_tool_result", None)

    async def observe_prepared_result(*args, **kwargs):
        result = await original_prepare_result(*args, **kwargs)
        if isinstance(result, tuple) and len(result) == 2:
            from .core_reply_image_delivery import observe_generated_image_cache

            try:
                for cached in result[1]:
                    observe_generated_image_cache(event, cached)
            except (AttributeError, OSError, TypeError, ValueError):
                logger.debug("[CompanionV2] 无法登记生图缓存回执", exc_info=True)
        return result

    def consume_follow_up():
        # A later tool in this batch can still choose to listen. Do not mark new
        # input consumed until the complete batch has made its participation choice.
        if state["batch_active"] or state["silent_pending"]:
            return ""
        return original_consume()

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
        # A binding error leaves the tool unavailable; it must never substitute
        # a model-supplied ID or execute an operation under a guessed identity.
        try:
            if active_core_runner(event, run_context) is runner:
                from .core_reply_tools import observe_core_tool_calls
                response = args[1] if len(args) > 1 else kwargs.get("llm_response")
                begin_core_reply_tool_batch(event, response)
                observe_core_tool_calls(event, response, run_context)
        except Exception as error:
            logger.warning("[CompanionV2] 核心工具调用绑定暂不可用 error_type=%s", type(error).__name__)
        blocks = None
        state["batch_active"] = True
        try:
            async for item in original_tools(*args, **kwargs):
                assert_core_reply_connection(event)
                if getattr(item, "kind", None) == "tool_call_result_blocks":
                    blocks = item.tool_call_result_blocks
                try:
                    if getattr(item, "kind", None) == "cached_image" and item.cached_image is not None:
                        from .core_reply_image_delivery import observe_generated_image_cache
                        from .core_reply_reactions import observe_core_cached_image
                        observe_generated_image_cache(event, item.cached_image)
                        observe_core_cached_image(event, item.cached_image)
                        from .core_reply_external_images import observe_external_cached_image
                        observe_external_cached_image(event, item.cached_image)
                    if (
                        getattr(item, "kind", None) == "tool_call_result_blocks"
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
        async with aclosing(original_fallback(*args, **kwargs)) as responses:
            async for response in responses:
                if getattr(response, "role", None) == "err" and not getattr(response, "is_chunk", False):
                    observe_failure()
                yield response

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
        wrappers = [("_handle_function_tools", bound_tools), ("step", observed_step)]
        if callable(original_prepare_result):
            wrappers.append(("prepare_tool_result", observe_prepared_result))
        if callable(original_fallback):
            wrappers.append(("_iter_llm_responses_with_fallback", observed_fallback))
        if callable(original_consume):
            wrappers.append(("_consume_follow_up_notice", consume_follow_up))
        for name, wrapper in wrappers:
            local = getattr(runner, "__dict__", {})
            state["methods"][name] = (name in local, local.get(name), wrapper)
            setattr(runner, name, wrapper)
    except Exception:
        restore_core_tool_dispatch(event, run_context)
        return None
    return state
