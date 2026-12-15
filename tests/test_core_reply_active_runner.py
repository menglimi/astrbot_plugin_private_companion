"""Locate the turn's runner on hosts that moved it out of ``follow_up``.

AstrBot 4.30 dropped ``astrbot.core.pipeline.process_stage.follow_up._ACTIVE_AGENT_RUNNERS``
and keeps the live ``ToolLoopAgentRunner`` on the agent session instead.  These
cases pin both lookups, and pin that a runner belonging to another turn or
another event is never returned.
"""

import asyncio
import sys
import types
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from astrbot_host.core_reply_tool_dispatch import active_core_runner


FOLLOW_UP = "astrbot.core.pipeline.process_stage.follow_up"
UMO = "default:GroupMessage:123456"


def _legacy_registry(mapping):
    """Stand in for the pre-4.30 module-level registry."""
    module = types.ModuleType(FOLLOW_UP)
    module._ACTIVE_AGENT_RUNNERS = mapping
    return patch.dict(sys.modules, {FOLLOW_UP: module})


def _run_context(event, *, output_turn=None, runtime=None):
    context = NS(event=event)
    if output_turn is not None:
        context._output_turn = output_turn
    if runtime is not None:
        context._runtime = runtime
    return NS(context=context)


class ActiveCoreRunnerTests(unittest.TestCase):
    def setUp(self):
        self.event = NS(unified_msg_origin=UMO)
        self.runner = NS(run_context=None)
        self.run_context = _run_context(self.event)
        self.runner.run_context = self.run_context

    def test_legacy_registry_still_wins_when_present(self):
        with _legacy_registry({UMO: self.runner}):
            self.assertIs(active_core_runner(self.event, self.run_context), self.runner)

    def test_legacy_registry_miss_falls_through_to_the_session_runner(self):
        other = NS(run_context=NS(context=NS(event=self.event)))
        output_turn = NS(session=NS(_runner=self.runner))
        run_context = _run_context(self.event, output_turn=output_turn)
        self.runner.run_context = run_context
        with _legacy_registry({UMO: other}):
            self.assertIs(active_core_runner(self.event, run_context), self.runner)

    def test_session_runner_is_used_when_the_registry_is_gone(self):
        run_context = _run_context(self.event, output_turn=NS(session=NS(_runner=self.runner)))
        self.runner.run_context = run_context
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIs(active_core_runner(self.event, run_context), self.runner)

    def test_active_turn_is_used_when_the_session_has_no_runner(self):
        run_context = _run_context(
            self.event,
            output_turn=NS(session=NS(_runner=None)),
            runtime=NS(active_turn=lambda umo: NS(session=NS(_runner=self.runner))),
        )
        self.runner.run_context = run_context
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIs(active_core_runner(self.event, run_context), self.runner)

    def test_active_turn_is_used_when_the_output_runner_belongs_to_another_turn(self):
        run_context = _run_context(
            self.event,
            output_turn=NS(session=NS(_runner=self.runner)),
            runtime=NS(active_turn=lambda umo: NS(session=NS(_runner=current))),
        )
        current = NS(run_context=run_context)
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIs(active_core_runner(self.event, run_context), current)

    def test_runner_of_another_turn_is_rejected(self):
        foreign_context = _run_context(self.event)
        foreign = NS(run_context=foreign_context)
        run_context = _run_context(self.event, output_turn=NS(session=NS(_runner=foreign)))
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIsNone(active_core_runner(self.event, run_context))

    def test_runner_of_another_event_is_rejected(self):
        other_event = NS(unified_msg_origin=UMO)
        runner = NS(run_context=NS(context=NS(event=other_event)))
        run_context = _run_context(self.event, output_turn=NS(session=NS(_runner=runner)))
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIsNone(active_core_runner(self.event, run_context))

    def test_a_failing_active_turn_lookup_stays_silent(self):
        def _explode(_umo):
            raise RuntimeError("runtime unavailable")

        run_context = _run_context(
            self.event,
            output_turn=NS(session=NS(_runner=None)),
            runtime=NS(active_turn=_explode),
        )
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIsNone(active_core_runner(self.event, run_context))

    def test_a_missing_context_resolves_to_nothing(self):
        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIsNone(active_core_runner(self.event, NS(context=None)))


class _Event:
    """Minimal event surface the plugin's dispatch observer and gate read."""

    def __init__(self, umo):
        self.unified_msg_origin = umo
        self._extras = {}
        self.send = None

    def get_extra(self, key):
        return self._extras.get(key)

    def set_extra(self, key, value):
        self._extras[key] = value


class _Turn:
    def __init__(self, runner):
        self.session = NS(_runner=runner)


class _RunContext:
    def __init__(self, event):
        self.context = NS(event=event, _runtime=None)
        self.messages = []
        self.run_end_reason = None


class RealRunnerInstallTests(unittest.TestCase):
    """The host's own runner class must be reachable and installable on both hosts."""

    def _runner(self):
        from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
        return ToolLoopAgentRunner()

    def test_legacy_registry_installs_observer_and_gate_on_the_real_runner(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import (
            CORE_TOOL_DISPATCH_EXTRA, observe_core_tool_dispatch_begin,
        )
        from astrbot_host.core_reply_turn_gate import CORE_TURN_GATE_EXTRA, install_core_reply_turn

        event = _Event(UMO)
        run_context = _RunContext(event)
        runner = self._runner()
        runner.run_context = run_context
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})

        with _legacy_registry({UMO: runner}):
            state = observe_core_tool_dispatch_begin(event, run_context)
            gate = install_core_reply_turn(event, run_context)

        self.assertIs(state["runner"], runner)
        self.assertIs(gate["runner"], runner)
        self.assertIs(event.get_extra(CORE_TOOL_DISPATCH_EXTRA)["runner"], runner)
        self.assertIs(event.get_extra(CORE_TURN_GATE_EXTRA)["runner"], runner)

    def test_astrbot_430_session_installs_observer_and_gate_on_the_real_runner(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import (
            CORE_TOOL_DISPATCH_EXTRA, observe_core_tool_dispatch_begin,
        )
        from astrbot_host.core_reply_turn_gate import CORE_TURN_GATE_EXTRA, install_core_reply_turn

        event = _Event(UMO)
        run_context = _RunContext(event)
        runner = self._runner()
        runner.run_context = run_context
        run_context.context._output_turn = _Turn(runner)
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})

        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            state = observe_core_tool_dispatch_begin(event, run_context)
            gate = install_core_reply_turn(event, run_context)

        self.assertIs(state["runner"], runner)
        self.assertIs(gate["runner"], runner)
        self.assertIs(event.get_extra(CORE_TOOL_DISPATCH_EXTRA)["runner"], runner)
        self.assertIs(event.get_extra(CORE_TURN_GATE_EXTRA)["runner"], runner)

    def test_without_a_runner_neither_observer_nor_gate_installs(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import observe_core_tool_dispatch_begin
        from astrbot_host.core_reply_turn_gate import install_core_reply_turn

        event = _Event(UMO)
        run_context = _RunContext(event)
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})

        with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
            self.assertIsNone(observe_core_tool_dispatch_begin(event, run_context))
            self.assertIsNone(install_core_reply_turn(event, run_context))

    def test_final_provider_error_releases_the_first_running_step(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import observe_core_tool_dispatch_begin, restore_core_tool_dispatch

        async def run():
            event = _Event(UMO)
            run_context = _RunContext(event)
            runner = self._runner()
            runner.run_context = run_context
            run_context.context._output_turn = _Turn(runner)
            event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})
            errors = []

            async def after_fallback():
                yield NS(role="err", is_chunk=True)
                yield NS(role="err", is_chunk=False)
                yield NS(role="err", is_chunk=False)

            runner._iter_llm_responses_with_fallback = after_fallback
            with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
                observe_core_tool_dispatch_begin(event, run_context, on_failure=lambda: errors.append("failed"))
            replies = [response async for response in runner._iter_llm_responses_with_fallback()]
            self.assertEqual(len(replies), 3)
            self.assertEqual(errors, ["failed"])
            restore_core_tool_dispatch(event, run_context)
            self.assertIs(runner._iter_llm_responses_with_fallback, after_fallback)

        asyncio.run(run())

    def test_steering_preemption_is_not_a_reply_failure(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_tool_dispatch import observe_core_tool_dispatch_begin

        class _ModelInterruptedBySteering(Exception):
            pass

        async def run():
            event = _Event(UMO)
            run_context = _RunContext(event)
            runner = self._runner()
            runner.run_context = run_context
            run_context.context._output_turn = _Turn(runner)
            event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {}})
            errors = []

            async def steered():
                raise _ModelInterruptedBySteering()
                yield  # pragma: no cover

            runner._iter_llm_responses_with_fallback = steered
            with patch.dict(sys.modules, {FOLLOW_UP: types.ModuleType(FOLLOW_UP)}):
                observe_core_tool_dispatch_begin(event, run_context, on_failure=lambda: errors.append("failed"))
            with self.assertRaises(_ModelInterruptedBySteering):
                async for _ in runner._iter_llm_responses_with_fallback():
                    pass
            self.assertEqual(errors, [])

        asyncio.run(run())

if __name__ == "__main__":
    unittest.main()
