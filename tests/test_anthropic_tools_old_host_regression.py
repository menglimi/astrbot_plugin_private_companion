"""Regression tests for AstrBot 4.29 fallback wire projection of Anthropic tool schemas."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot_host.core_reply_wire_projection import (
    install_core_reply_wire_projection,
    restore_core_reply_wire_projection,
)
from tests.astrbot_test_compat import bind_active_core_runner


class _Event:
    def __init__(self, umo="qq:FriendMessage:u-1"):
        self.unified_msg_origin = umo
        self._extra = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _FakeAnthropicProvider:
    provider_config = {"type": "anthropic_chat_completion"}


class _FakeOpenAIProvider:
    provider_config = {"type": "openai_chat_completion"}


def _tool_set_with_allof() -> ToolSet:
    return ToolSet(tools=[
        FunctionTool(
            name="calendar.command",
            description="calendar tool",
            parameters={
                "type": "object",
                "properties": {"action": {"type": "string"}},
                "allOf": [{"required": ["action"]}],
            },
        )
    ])


class AnthropicToolsOldHostTests(unittest.TestCase):
    def test_429_fallback_projects_provider_kwarg_and_supports_zero_arg_resolver(self):
        class _RunnerWithKwarg:
            def __init__(self):
                self.provider = _FakeOpenAIProvider()
                self.req = SimpleNamespace(model="claude-sonnet-4-6")

            def _sanitize_contexts_for_provider(self, contexts, *_a, **_kw):
                return contexts

            def _func_tool_for_provider(self, *, provider=None):
                return _tool_set_with_allof()

        runner = _RunnerWithKwarg()
        event = _Event()
        run_context = SimpleNamespace(context=SimpleNamespace(event=event))
        runner.run_context = run_context
        with bind_active_core_runner(event, run_context, runner):
            self.assertTrue(install_core_reply_wire_projection(event, run_context))
            try:
                openai_tools = runner._func_tool_for_provider(provider=_FakeOpenAIProvider())
                self.assertIn("allOf", openai_tools.tools[0].parameters)

                anthropic_tools = runner._func_tool_for_provider(provider=_FakeAnthropicProvider())
                self.assertNotIn("allOf", anthropic_tools.tools[0].parameters)
            finally:
                restore_core_reply_wire_projection(event, run_context)

        restored_tools = runner._func_tool_for_provider(provider=_FakeAnthropicProvider())
        self.assertIn("allOf", restored_tools.tools[0].parameters)

        class _RunnerZeroArg:
            def __init__(self):
                self.provider = _FakeAnthropicProvider()
                self.req = SimpleNamespace(model="claude-sonnet-4-6")

            def _sanitize_contexts_for_provider(self, contexts, *_a, **_kw):
                return contexts

            def _func_tool_for_provider(self):
                return _tool_set_with_allof()

        zero_runner = _RunnerZeroArg()
        zero_event = _Event("qq:FriendMessage:u-2")
        zero_ctx = SimpleNamespace(context=SimpleNamespace(event=zero_event))
        zero_runner.run_context = zero_ctx
        with bind_active_core_runner(zero_event, zero_ctx, zero_runner):
            self.assertTrue(install_core_reply_wire_projection(zero_event, zero_ctx))
            try:
                projected = zero_runner._func_tool_for_provider(provider=_FakeAnthropicProvider())
                self.assertNotIn("allOf", projected.tools[0].parameters)
            finally:
                restore_core_reply_wire_projection(zero_event, zero_ctx)

        class _RunnerPositional:
            def __init__(self):
                self.provider = _FakeOpenAIProvider()
                self.req = SimpleNamespace(model="claude-sonnet-4-6")

            def _sanitize_contexts_for_provider(self, contexts, *_a, **_kw):
                return contexts

            def _func_tool_for_provider(self, provider=None):
                return _tool_set_with_allof()

        pos_runner = _RunnerPositional()
        pos_event = _Event("qq:FriendMessage:u-pos")
        pos_ctx = SimpleNamespace(context=SimpleNamespace(event=pos_event))
        pos_runner.run_context = pos_ctx
        with bind_active_core_runner(pos_event, pos_ctx, pos_runner):
            self.assertTrue(install_core_reply_wire_projection(pos_event, pos_ctx))
            try:
                projected_pos = pos_runner._func_tool_for_provider(_FakeAnthropicProvider())
                self.assertNotIn("allOf", projected_pos.tools[0].parameters)
                openai_pos = pos_runner._func_tool_for_provider(_FakeOpenAIProvider())
                self.assertIn("allOf", openai_pos.tools[0].parameters)
            finally:
                restore_core_reply_wire_projection(pos_event, pos_ctx)

    def test_atomic_rollback_when_second_setattr_fails(self):
        class _ReadOnlyToolRunner:
            def __init__(self):
                self.provider = _FakeAnthropicProvider()
                self.req = SimpleNamespace(model="claude-sonnet-4-6")
                self._sanitize_contexts_for_provider = lambda contexts, *_a, **_kw: contexts

            @property
            def _func_tool_for_provider(self):
                return lambda: _tool_set_with_allof()

        runner = _ReadOnlyToolRunner()
        original_sanitizer = runner._sanitize_contexts_for_provider
        event = _Event("qq:FriendMessage:u-3")
        run_context = SimpleNamespace(context=SimpleNamespace(event=event))
        runner.run_context = run_context
        with bind_active_core_runner(event, run_context, runner):
            with self.assertRaises(AttributeError):
                install_core_reply_wire_projection(event, run_context)
        self.assertIs(runner._sanitize_contexts_for_provider, original_sanitizer)
        self.assertIsNone(event.get_extra("companion_v2_core_wire_projection"))


if __name__ == "__main__":
    unittest.main()
