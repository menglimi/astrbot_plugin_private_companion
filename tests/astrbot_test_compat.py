"""Shared dual-version AstrBot test helpers for v4.28-v4.29.4 and v4.30.2+."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch


class HostFollowUpTestAdapter:
    """Bridge legacy <=4.29 and 4.30+ ``follow_up`` registration in tests."""

    def __init__(self) -> None:
        from astrbot.core.pipeline.process_stage import follow_up

        self._follow_up = follow_up
        self._legacy = callable(getattr(follow_up, "register_active_runner", None))
        self._turns: dict[str, object] = {}

    def register(self, umo: str, runner) -> None:
        if self._legacy:
            self._follow_up.register_active_runner(umo, runner)
            return
        from astrbot.core.agent.runtime import InputReceipt

        runner_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
        owner_sender = runner_event.get_sender_id() if runner_event is not None and callable(getattr(runner_event, "get_sender_id", None)) else ""
        target_id = str(getattr(getattr(runner_event, "message_obj", None), "message_id", None) or "turn-430")
        session = NS(_runner=runner)

        def steer(agent_input):
            incoming = agent_input.event
            if runner.done() or runner._is_stop_requested():
                return None
            if owner_sender and incoming.get_sender_id() != owner_sender:
                return None
            text = (incoming.get_message_str() or "").strip() or incoming.get_message_outline().strip()
            ticket = runner.follow_up(message_text=text)
            if ticket is None:
                return None
            receipt = InputReceipt()

            async def _relay():
                await ticket.resolved.wait()
                receipt.resolve(bool(ticket.consumed))

            asyncio.create_task(_relay())
            return receipt

        turn = NS(
            id=target_id,
            session=session,
            steer=steer,
            done=False,
            emit=lambda _event: None,
            input=NS(event=runner_event),
            elapsed_seconds=0.0,
            has_emitted_visible_text=False,
        )
        self._turns[umo] = turn
        agent_ctx = getattr(getattr(runner, "run_context", None), "context", None)
        if agent_ctx is not None:
            agent_ctx._runtime = NS(active_turn=lambda key: self._turns.get(key))
            agent_ctx._output_turn = turn

    def unregister(self, umo: str, runner) -> None:
        if self._legacy:
            self._follow_up.unregister_active_runner(umo, runner)
            return
        current = self._turns.get(umo)
        if current is not None and getattr(getattr(current, "session", None), "_runner", None) is runner:
            self._turns.pop(umo, None)

    def try_capture(self, event):
        if self._legacy:
            return self._follow_up.try_capture_follow_up(event)
        turn = self._turns.get(event.unified_msg_origin)
        return self._follow_up.try_capture_follow_up(event, turn)


def import_run_agent():
    try:
        from astrbot.core.astr_agent_runtime.runner import run_agent
        return run_agent
    except ImportError:
        from astrbot.core.astr_agent_run_util import run_agent
        return run_agent


def import_function_tool_executor():
    try:
        from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
        return FunctionToolExecutor
    except ImportError:
        from astrbot.core.astr_agent_tool_exec import FunctionToolExecutor
        return FunctionToolExecutor


def import_call_local_llm_tool():
    try:
        from astrbot.core.astr_agent_tool_exec import call_local_llm_tool
        return call_local_llm_tool
    except ImportError:
        from astrbot.core.star.tool_execution import call_local_llm_tool
        return call_local_llm_tool


def import_web_search_tools():
    try:
        from astrbot.core.astr_agent_runtime.tools import web_search_tools
        return web_search_tools
    except ImportError:
        from astrbot.core.tools import web_search_tools
        return web_search_tools


def legacy_active_runners_dict():
    try:
        from astrbot.core.pipeline.process_stage.follow_up import _ACTIVE_AGENT_RUNNERS
        return _ACTIVE_AGENT_RUNNERS
    except ImportError:
        return None


@contextmanager
def bind_active_core_runner(event, run_context, runner):
    """Register *runner* for *(event, run_context)* on either AstrBot <=4.29 or 4.30+."""
    legacy = legacy_active_runners_dict()
    umo = getattr(event, "unified_msg_origin", None)
    if legacy is not None:
        legacy[umo] = runner
        try:
            yield
        finally:
            if legacy.get(umo) is runner:
                legacy.pop(umo, None)
        return

    agent_ctx = getattr(run_context, "context", None)
    session = NS(_runner=runner)
    turn = NS(session=session)
    runtime = NS(
        _active_main={umo: turn} if umo else {},
        active_turn=lambda key: turn if key == umo else None,
    )
    had_runtime = hasattr(agent_ctx, "_runtime")
    old_runtime = getattr(agent_ctx, "_runtime", None)
    had_output_turn = hasattr(agent_ctx, "_output_turn")
    old_output_turn = getattr(agent_ctx, "_output_turn", None)
    if agent_ctx is not None:
        agent_ctx._runtime = runtime
        agent_ctx._output_turn = turn
    try:
        yield
    finally:
        session._runner = None
        if umo:
            runtime._active_main.pop(umo, None)
        if agent_ctx is not None:
            if had_runtime:
                agent_ctx._runtime = old_runtime
            elif hasattr(agent_ctx, "_runtime"):
                delattr(agent_ctx, "_runtime")
            if had_output_turn:
                agent_ctx._output_turn = old_output_turn
            elif hasattr(agent_ctx, "_output_turn"):
                delattr(agent_ctx, "_output_turn")


async def save_agent_history_compat(event, request, runner, messages):
    """Persist runner history using <=4.29 InternalAgentSubStage or 4.30 save_agent_history."""
    from astrbot.core.pipeline.process_stage.method.agent_sub_stages.internal import InternalAgentSubStage

    saver = getattr(InternalAgentSubStage, "_save_to_history", None)
    if callable(saver):
        storage = NS(conv_manager=NS(update_conversation=AsyncMock()))
        await saver(
            storage,
            event,
            request,
            runner.get_final_llm_resp(),
            messages,
            runner.stats,
        )
        storage.conv_manager.update_conversation.assert_awaited_once()
        return storage.conv_manager.update_conversation.await_args.kwargs["history"]

    from astrbot.core.astr_agent_runtime.history import save_agent_history

    committed = []

    async def commit(history, _token_usage):
        committed.append(history)

    saved = await save_agent_history(
        req=request,
        llm_response=runner.get_final_llm_resp(),
        all_messages=messages,
        runner_stats=runner.stats,
        user_aborted=runner.was_aborted(),
        commit=commit,
    )
    assert saved and len(committed) == 1
    return committed[0]


@contextmanager
def patch_session_tts_enabled(return_value: bool = True):
    """Patch session TTS enablement cleanly on both <=4.29 and 4.30+."""
    with patch(
        "astrbot_host.astrbot_compat.SessionOverridesCompat.is_tts_enabled",
        new_callable=AsyncMock,
        return_value=return_value,
    ) as mock_fn:
        yield mock_fn
