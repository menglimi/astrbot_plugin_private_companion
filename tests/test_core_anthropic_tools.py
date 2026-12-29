"""Exercise Core's recorded-response hook, not the independent V2 gateway."""
import json
import unittest
from types import SimpleNamespace as NS

from astrbot_host.core_reply_wire_projection import install_core_reply_wire_projection, restore_core_reply_wire_projection
from companion_v2.adapters.astrbot.anthropic_compat import is_anthropic_provider
from companion_v2.agenda.calendar_tools import CalendarTools


class CoreAnthropicToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_projection_per_attempt_stream_retry_and_fallback(self):
        extras = {}
        event = NS(get_extra=extras.get, set_extra=extras.__setitem__, unified_msg_origin="test:private")
        received = []

        async def recorded(payload, *, contexts, streaming, **kwargs):
            received.append(payload["func_tool"])
            yield NS(is_chunk=False, completion_text="ok", tools_call_name=[])

        anthropic = NS(provider_config={"type": "anthropic_chat_completion"})
        openai = NS(provider_config={"type": "openai_chat_completion"})
        runner = NS(req=NS(prompt="hello"), provider=openai, _recorded_responses=recorded)
        context = NS(event=event, _output_turn=NS(session=NS(_runner=runner)))
        runner.run_context = NS(context=context, messages=[])
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        schema = json.loads(CalendarTools(None, None).catalog[1].parameters_json)
        handler = object()
        tools = [NS(name=f"tool_{i}", parameters={"type": "object"}) for i in range(20)]
        tools.append(NS(name="calendar_command", parameters=schema, handler=handler))
        tools.append(NS(name="external", parameters={"type": "object", "oneOf": [{"required": ["x"]}]}))
        original = NS(tools=tools)
        payload = {"func_tool": original, "model": "example"}
        for provider, streaming in ((anthropic, True), (anthropic, False), (openai, True)):
            runner._attempt_provider = provider
            async for _ in runner._recorded_responses(payload, contexts=[], streaming=streaming):
                pass
            sent = received[-1]
            if provider is openai:
                self.assertIs(sent, original)
                continue
            self.assertIsNot(sent, original)
            self.assertIs(sent.tools[20].handler, handler)
            self.assertEqual(sent.tools[20].parameters["then"], schema["allOf"][0]["then"])
            for tool in sent.tools:
                self.assertFalse({"allOf", "oneOf", "anyOf"}.intersection(tool.parameters))
        self.assertIs(payload["func_tool"], original)
        self.assertIn("allOf", original.tools[20].parameters)
        self.assertIn("oneOf", original.tools[21].parameters)

    def test_subclass_uses_anthropic_except_when_other_protocol_is_explicit(self):
        class ProviderAnthropic:
            pass

        class HostedModel(ProviderAnthropic):
            provider_config = {"type": "vendor_model"}

        provider = HostedModel()
        self.assertTrue(is_anthropic_provider(provider))
        for kind in ("openai_chat_completion", "googlegenai_chat_completion"):
            provider.provider_config = {"type": kind}
            self.assertFalse(is_anthropic_provider(provider))

    def test_legacy_runner_projects_only_the_current_attempt_and_restores_local_methods(self):
        extras = {}
        event = NS(get_extra=extras.get, set_extra=extras.__setitem__, unified_msg_origin="test:private")
        schema = {"type": "object", "oneOf": [{"required": ["x"]}]}
        original = NS(tools=[NS(name="external", parameters=schema)])
        anthropic = NS(provider_config={"type": "anthropic_chat_completion"})
        openai = NS(provider_config={"type": "openai_chat_completion"})
        runner = NS(req=NS(prompt="hello"), provider=anthropic, _sanitize_contexts_for_provider=lambda items: items,
                    _func_tool_for_provider=lambda **kwargs: original)
        resolver = runner._func_tool_for_provider
        context = NS(event=event, _output_turn=NS(session=NS(_runner=runner)))
        runner.run_context = NS(context=context, messages=[])
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        sent = runner._func_tool_for_provider()
        self.assertNotIn("oneOf", sent.tools[0].parameters)
        self.assertIn("oneOf", original.tools[0].parameters)
        self.assertIs(runner._func_tool_for_provider(provider=openai), original)
        runner._attempt_provider = openai
        self.assertIs(runner._func_tool_for_provider(), original)
        restore_core_reply_wire_projection(event, runner.run_context)
        self.assertIs(runner._func_tool_for_provider, resolver)
