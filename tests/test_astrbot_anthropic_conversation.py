import copy
import json
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from companion_v2.adapters.astrbot.model_wire import tool_alias
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, _anthropic_tools
from companion_v2.agenda.calendar_tools import CalendarTools
from companion_v2.execution.models import ProviderBinding
from companion_v2.model_gateway.models import ModelEnvelope, ToolSpec
from companion_v2.model_gateway.pricing import UsageTariff
from tests.test_astrbot_anthropic_payload import Native
from tests.test_astrbot_gemini_provider import RecordedGeminiProvider, StubContext, _Bridge
from tests.test_model_gateway import ModelFixture


class NativeConversation(Native):
    async def _query(self, payload, tools, **kwargs):
        self.calls.append((copy.deepcopy(payload), tools, 'query'))
        return NS(id='reply', raw_completion=None, completion_text=RecordedGeminiProvider.reply,
                  tools_call_name=[], tools_call_args=[], tools_call_ids=[],
                  usage=NS(input_other=5, input_cached=0, output=2))

    async def _query_stream(self, payload, tools, **kwargs):
        reply = await self._query(payload, tools, **kwargs)
        self.calls[-1] = (self.calls[-1][0], tools, 'stream')
        yield reply


class ConversationTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    async def test_private_calendar_at_index_twenty(self):
        calendar = CalendarTools(None, None).catalog[1]
        original = calendar.parameters_json
        inputs = tuple(ToolSpec(f'other.tool{i}', 'other', '{"type":"object"}')
                       for i in range(20)) + (calendar,)
        for streaming in (False, True):
            with self.subTest(streaming=streaming):
                native = NativeConversation()
                provider = AstrBotTextProvider(
                    StubContext(native), bridge=_Bridge(),
                    binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
                    provider_id='anthropic-native', version='4.29.1', provider_type=NativeConversation,
                    function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
                request = replace(self.request(), streaming=streaming)
                envelope = ModelEnvelope(request, 'task prompt', 256, 'configuration', tools=inputs,
                                         before_dispatch=lambda: None)
                response = await provider.generate(envelope)
                self.assertEqual(len(native.calls), 1)
                payload, tools, mode = native.calls[0]
                self.assertEqual(mode, 'stream' if streaming else 'query')
                self.assertTrue(payload['system'][0]['text'])
                self.assertNotIn('system', [m['role'] for m in payload['messages']])
                tool = tools.tools[20]
                self.assertEqual(tool.name, tool_alias('calendar.command'))
                expected = json.loads(original)
                expected.update(expected.pop('allOf')[0])
                self.assertEqual(tool.parameters, expected)
                self.assertEqual(calendar.parameters_json, original)
                self.assertEqual(response.status, 'generated')


class SchemaTests(unittest.TestCase):
    def test_composition_preserved_with_existing_conditional_and_nested_union(self):
        nested = {'anyOf': [{'type': 'string'}, {'type': 'number'}]}
        for key in ('allOf', 'oneOf', 'anyOf'):
            rules = {key: [{'required': ['x']}, {'required': ['y']}],
                     'if': {'required': ['z']}, 'then': {'required': ['x']}}
            schema = {'type': 'object', 'properties': {'x': nested}, **rules}
            wire = NS(aliases={}, tools=({'name': 'external', 'parameters': schema},))
            outbound = _anthropic_tools(wire)[0]['parameters']
            self.assertNotIn(key, outbound)
            self.assertEqual(outbound['if'], {})
            self.assertEqual(outbound['then'], rules)
            self.assertEqual(outbound['properties']['x'], nested)
            self.assertIn(key, schema)
