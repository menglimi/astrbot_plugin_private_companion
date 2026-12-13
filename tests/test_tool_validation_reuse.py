"""A reply reuses the host's tool schema validation instead of repeating it for every tool."""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root as _astrbot_test_root
import jsonschema
from astrbot.core.agent.tool import FunctionTool, ToolSet

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_native_send import (CurrentReplySendTool, SendMessageToUserTool,
                                                 inject_core_reply_send_tool)
from astrbot_host.core_reply_tools import close_core_reply_tools, inject_core_reply_tools
from companion_v2.agenda.service import AgendaService
from companion_v2.execution.models import require
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_external_tools import ExternalFixture
from tests.test_management_access import SCOPE


async def host_handler(event, **arguments):
    return "host"


def host_tools():
    """The host registers its tools once and hands the same objects to every request."""
    return [FunctionTool(f"host_tool_{index}", "Host tool", {"type": "object", "properties": {
        "query": {"type": "string"}}}, host_handler) for index in range(3)]


def declarations(tools):
    return [(tool.name, tool.description, tool.parameters) for tool in tools]


class ToolValidationReuseTests(ExternalFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.app = NS(runtime=self.runtime, tasks=self.tasks, messages=self.messages, tools=self.tools,
                      agenda=AgendaService(self.runtime), require_running=lambda: require(self.tasks.check_generation()))
        self.addAsyncCleanup(close_core_reply_tools, self.app)
        for action in ("memo.create", "memo.list", "reminder.create"):
            self.grant(self.important, SCOPE, action)
        self.host = host_tools()

    def reply(self, event_id, tools=None):
        """Admit one incoming message and return its event and provider request."""
        event = FakeEvent()
        event.unified_msg_origin = "telegram:FriendMessage:owner"

        async def authorize(_prepared):
            return Outcome.success(True)

        prepare_core_reply_event(event, {"context": self.context, "event_id": event_id}, authorize=authorize)
        return event, NS(func_tool=ToolSet(tools=list(tools or self.host)), system_prompt="persona")

    def test_a_later_reply_offers_the_same_tools_without_validating_any_schema_again(self):
        first_event, first = self.reply("first")
        offered = inject_core_reply_tools(first_event, first, application=self.app)
        self.assertGreater(len(offered), 1)
        later_event, later = self.reply("later")
        with patch.object(jsonschema, "validate", wraps=jsonschema.validate) as validate:
            self.assertEqual(inject_core_reply_tools(later_event, later, application=self.app), offered)
        self.assertEqual(validate.call_count, 0)
        self.assertEqual(declarations(later.func_tool.tools), declarations(first.func_tool.tools))
        self.assertEqual(len(later.func_tool.tools), len(offered) + len(self.host))
        for host_tool in self.host:
            self.assertIs(later.func_tool.get_tool(host_tool.name), host_tool)
        # Each reply owns its declarations: a provider adapter that edits one request's
        # schema must not change what the next reply sends.
        companion = [tool for tool in first.func_tool.tools if tool not in self.host]
        for tool in companion:
            self.assertIsNot(later.func_tool.get_tool(tool.name), tool)
            self.assertIsNot(later.func_tool.get_tool(tool.name).parameters, tool.parameters)

    def test_a_schema_the_host_rejects_is_rejected_on_every_reply(self):
        invalid = {"type": "object", "properties": {"query": {"type": "no-such-type"}}}
        for event_id in ("first", "later"):
            event, request = self.reply(event_id)
            event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]["channel"] = "private"
            send = SendMessageToUserTool()
            send.parameters = invalid
            request.func_tool.tools.append(send)
            with self.assertRaises(jsonschema.ValidationError):
                inject_core_reply_send_tool(event, request)

    def test_binding_the_send_tool_keeps_the_other_tools_without_validating_them_again(self):
        send = SendMessageToUserTool()
        bound = []
        for event_id in ("first", "later"):
            event, request = self.reply(event_id, [*self.host, send])
            event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]["channel"] = "private"
            with patch.object(jsonschema, "validate", wraps=jsonschema.validate) as validate:
                self.assertTrue(inject_core_reply_send_tool(event, request))
            validations = validate.call_count
            bound.append(request.func_tool.get_tool(send.name))
            self.assertIsInstance(bound[-1], CurrentReplySendTool)
            bound[-1].assert_current()
            self.assertEqual(bound[-1].parameters, send.parameters)
            self.assertIsNot(bound[-1].parameters, send.parameters)
            for host_tool in self.host:
                self.assertIs(request.func_tool.get_tool(host_tool.name), host_tool)
        self.assertEqual(validations, 0, "the later reply validated a schema the host had already accepted")
        self.assertIsNot(bound[0], bound[1])
        self.assertEqual(declarations(bound[:1]), declarations(bound[1:]))


if __name__ == "__main__":
    unittest.main()
