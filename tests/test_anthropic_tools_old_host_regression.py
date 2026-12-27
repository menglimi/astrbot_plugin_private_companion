"""Old-host (AstrBot 4.29.x) Core reply must project Anthropic tool schemas.

AstrBot 4.29.0/4.29.1 ``ToolLoopAgentRunner._iter_llm_responses`` builds its payload
from ``self._sanitize_contexts_for_provider(...)`` and ``self._func_tool_for_provider()``,
and ``ToolSet.anthropic_schema()`` copies the whole ``tool.parameters`` dict into
``input_schema``. Root-level allOf/anyOf/oneOf (for example ``calendar.command``)
therefore reached Claude unchanged unless the outbound tool set is projected per attempt.
"""

from __future__ import annotations

import json
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_wire_projection import (
    install_core_reply_wire_projection,
    restore_core_reply_wire_projection,
)
from companion_v2.agenda.calendar_tools import CalendarTools


class _FakeEvent:
    def __init__(self, umo: str = "qq:FriendMessage:old-host"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _FakeProvider:
    def __init__(self, provider_type: str):
        self.provider_config = {"type": provider_type, "id": provider_type}


class _FakeOldRunner:
    """AstrBot 4.29 ToolLoopAgentRunner surface: no ``_recorded_responses``."""

    def __init__(self, event, req, provider):
        self.req = req
        self.provider = provider
        self.run_context = NS(
            messages=[],
            context=NS(event=event, _output_turn=NS(session=NS(_runner=self))),
        )

    def _sanitize_contexts_for_provider(self, contexts):
        return contexts

    def _func_tool_for_provider(self):
        if not self.req.func_tool:
            return None
        return self.req.func_tool

    def build_payload(self):
        # Mirrors the 4.29 payload keys that carry conversation history and tools.
        return {
            "contexts": self._sanitize_contexts_for_provider(self.run_context.messages),
            "func_tool": self._func_tool_for_provider(),
        }


class OldHostAnthropicToolProjectionTests(unittest.TestCase):
    def _fixture(self):
        event = _FakeEvent()
        schema = json.loads(CalendarTools(None, None).catalog[1].parameters_json)
        handler = object()
        tools = [NS(name=f"tool_{i}", parameters={"type": "object"}) for i in range(20)]
        tools.append(NS(name="calendar_command", parameters=schema, handler=handler))
        tools.append(NS(name="external", parameters={"type": "object", "oneOf": [{"required": ["x"]}]}))
        tool_set = NS(tools=tools)
        anthropic = _FakeProvider("anthropic_chat_completion")
        runner = _FakeOldRunner(event, NS(prompt="hello", func_tool=tool_set), anthropic)
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)
        return event, runner, tool_set, anthropic, schema, handler

    def test_old_host_wire_tools_are_projected_for_anthropic(self):
        _event, runner, tool_set, _anthropic, schema, handler = self._fixture()
        sent = runner.build_payload()["func_tool"]
        self.assertIsNot(sent, tool_set)
        self.assertEqual(len(sent.tools), 22)
        self.assertIs(sent.tools[20].handler, handler)
        self.assertEqual(sent.tools[20].parameters["then"], schema["allOf"][0]["then"])
        for tool in sent.tools:
            self.assertFalse({"allOf", "oneOf", "anyOf"}.intersection(tool.parameters))
        # The registered request tool set stays untouched for execution and other providers.
        self.assertEqual(tool_set.tools[20].parameters, schema)
        self.assertIn("oneOf", tool_set.tools[21].parameters)

    def test_fallback_attempt_provider_controls_projection_and_restore(self):
        event, runner, tool_set, anthropic, _schema, _handler = self._fixture()
        openai = _FakeProvider("openai_chat_completion")
        runner.provider = openai
        self.assertIs(runner.build_payload()["func_tool"], tool_set)
        # Native fallback switches runner.provider before each attempt's payload.
        runner.provider = anthropic
        self.assertIsNot(runner.build_payload()["func_tool"], tool_set)

        restore_core_reply_wire_projection(event, runner.run_context)
        self.assertIs(runner._func_tool_for_provider(), tool_set)
        self.assertIs(runner.build_payload()["func_tool"], tool_set)


if __name__ == "__main__":
    unittest.main()
