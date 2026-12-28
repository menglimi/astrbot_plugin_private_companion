import json
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, _anthropic_payload
from companion_v2.execution.models import ProviderBinding
from companion_v2.model_gateway.models import ModelEnvelope
from companion_v2.model_gateway.pricing import UsageTariff
from tests.test_astrbot_gemini_provider import StubAnthropicProvider, StubContext, _Bridge
from tests.test_model_gateway import ModelFixture


class Native(StubAnthropicProvider):
    def get_replay_origin(self, *, model):
        return model

    def _prepare_payload(self, messages, *, replay_origin):
        if replay_origin != self.get_model():
            raise ValueError('wrong replay origin')
        system = messages.pop(0)
        if system['role'] != 'system':
            raise ValueError('missing system')
        return system['content'], messages

    async def _query_stream(self, payload, tools, **kwargs):
        self.calls.append((payload.copy(), tools, kwargs))
        payload['messages'] = []
        payload['system'].clear()
        raise NotImplementedError
        yield


class ProtocolTests(unittest.TestCase):
    def test_explicit_transport_precedes_wrapper_name(self):
        from companion_v2.adapters.astrbot.anthropic_compat import is_anthropic_provider

        class ClaudeWrapper:
            provider_config = {"type": "openai_chat_completion"}

        provider = ClaudeWrapper()
        self.assertFalse(is_anthropic_provider(provider))
        provider.provider_config = {"type": "custom_gateway"}
        self.assertTrue(is_anthropic_provider(provider))


class BackgroundTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_and_stream_fallback(self):
        for streaming in (False, True):
            native = Native()
            provider = AstrBotTextProvider(
                StubContext(native), bridge=_Bridge(),
                binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
                provider_id='anthropic-native', version='4.29.1', provider_type=Native,
                function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
            request = replace(self.request(), output_format='memory_reflection')
            envelope = ModelEnvelope(request, 'task prompt', 256, 'configuration', before_dispatch=lambda: None,
                                     keepalive_streaming=streaming)
            response = await provider.generate(envelope)
            self.assertEqual(response.status, 'generated')
            self.assertEqual(len(native.calls), 2 if streaming else 1)
            payload = native.calls[-1][0]
            self.assertTrue(payload['system'][0]['text'])
            self.assertTrue(payload['messages'])
            self.assertNotIn('system', [m['role'] for m in payload['messages']])

    async def test_calendar_tool_uses_mode_schema(self):
        from companion_v2.agenda.planning_output import planning_schema_hint

        native = Native()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=_Bridge(),
            binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
            provider_id='anthropic-native', version='4.29.1', provider_type=Native,
            function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
        for mode in ('daily', 'horizon', 'refine', 'intervention'):
            schema = planning_schema_hint(mode, include_outfit=mode == 'daily')
            request = replace(self.request(), output_format='calendar_planning', response_format='json_object',
                              response_schema_json=json.dumps(schema))
            args = {'detail': 'test'} if mode == 'refine' else {schema['required'][0]: []}

            async def respond(payload, tools, **kwargs):
                native.calls.append((payload, tools, kwargs))
                return NS(id='test', completion_text='', tools_call_name=['emit_json'],
                          tools_call_ids=['call-1'], tools_call_args=[args],
                          usage=NS(input_other=3, input_cached=0, output=2))

            native._query = respond
            result = await provider.generate(ModelEnvelope(request, 'task prompt', 256, 'configuration',
                                                           before_dispatch=lambda: None))
            self.assertEqual(result.status, 'generated')
            self.assertEqual(json.loads(result.draft.text), args)
            payload, offered, _ = native.calls[-1]
            self.assertEqual(payload['tool_choice'], {'type': 'tool', 'name': 'emit_json'})
            self.assertEqual(offered.tools[0].parameters, schema)

    async def test_schema_json_emit_json_applies_to_non_calendar_formats(self):
        native = Native()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=_Bridge(),
            binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
            provider_id='anthropic-native', version='4.29.1', provider_type=Native,
            function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
        schema = {'type': 'object', 'properties': {'summary': {'type': 'string'}}, 'required': ['summary']}
        args = {'summary': 'A concise reflection'}
        request = replace(self.request(), output_format='role_self_review', response_format='json_object',
                          response_schema_json=json.dumps(schema))

        async def respond(payload, tools, **kwargs):
            native.calls.append((payload, tools, kwargs))
            return NS(id='test', completion_text='', tools_call_name=['emit_json'],
                      tools_call_ids=['call-1'], tools_call_args=[args],
                      usage=NS(input_other=3, input_cached=0, output=2))

        native._query = respond
        result = await provider.generate(ModelEnvelope(request, 'task prompt', 256, 'configuration',
                                                       before_dispatch=lambda: None))
        self.assertEqual(result.status, 'generated')
        self.assertEqual(json.loads(result.draft.text), args)
        payload, offered, _ = native.calls[-1]
        self.assertEqual(payload['tool_choice'], {'type': 'tool', 'name': 'emit_json'})
        self.assertEqual(offered.tools[0].parameters, schema)

    async def test_emit_json_schema_variants_distinguish_cache_signature(self):
        native = Native()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=_Bridge(),
            binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
            provider_id='anthropic-native', version='4.29.1', provider_type=Native,
            function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
        schema_a = {'type': 'object', 'properties': {'summary': {'type': 'string'}}, 'required': ['summary'],
                    'additionalProperties': False}
        schema_b = {'type': 'object', 'properties': {'summary': {'type': 'string'}, 'outfit': {'type': 'string'}},
                    'required': ['summary'], 'additionalProperties': False}

        async def respond(payload, tools, **kwargs):
            native.calls.append((payload, tools, kwargs))
            return NS(id='test', completion_text='', tools_call_name=['emit_json'],
                      tools_call_ids=['call-1'], tools_call_args=[{'summary': 'ok'}],
                      usage=NS(input_other=3, input_cached=0, output=2))

        native._query = respond
        signatures = []
        for schema in (schema_a, schema_b):
            request = replace(self.request(), output_format='role_self_review', response_format='json_object',
                              response_schema_json=json.dumps(schema))
            result = await provider.generate(ModelEnvelope(
                request, 'task prompt', 256, 'configuration',
                before_dispatch=lambda: None,
                record_cache_signature=signatures.append,
            ))
            self.assertEqual(result.status, 'generated')
        self.assertEqual(len(signatures), 2)
        self.assertNotEqual(signatures[0].tools_hash, signatures[1].tools_hash)
        self.assertGreater(signatures[0].tool_est_tokens, 0)
        self.assertGreater(signatures[1].tool_est_tokens, 0)

    async def test_text_response_format_with_schema_still_uses_emit_json_on_anthropic(self):
        native = Native()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=_Bridge(),
            binding=ProviderBinding('model.text', 'anthropic-native', '4.29.1', 'generation-1'),
            provider_id='anthropic-native', version='4.29.1', provider_type=Native,
            function_tool_type=NS, tool_set_type=NS, tariff=UsageTariff(3, 1, 9))
        schema = {
            'type': 'object',
            'required': ['decision', 'text'],
            'additionalProperties': False,
            'properties': {
                'decision': {'type': 'string', 'enum': ['unchanged', 'rewrite']},
                'text': {'type': 'string'},
            },
        }
        request = replace(self.request(), output_format='role_expression_review', response_format='text',
                          response_schema_json=json.dumps(schema))

        async def respond(payload, tools, **kwargs):
            native.calls.append((payload, tools, kwargs))
            return NS(id='test', completion_text='', tools_call_name=['emit_json'],
                      tools_call_ids=['call-1'], tools_call_args=[{'decision': 'unchanged', 'text': '原文'}],
                      usage=NS(input_other=3, input_cached=0, output=2))

        native._query = respond
        result = await provider.generate(ModelEnvelope(request, 'task prompt', 256, 'configuration',
                                                       before_dispatch=lambda: None))
        self.assertEqual(result.status, 'generated')
        self.assertEqual(json.loads(result.draft.text), {'decision': 'unchanged', 'text': '原文'})
        payload, offered, _ = native.calls[-1]
        self.assertEqual(payload['tool_choice'], {'type': 'tool', 'name': 'emit_json'})
        self.assertEqual(offered.tools[0].parameters, schema)

    async def test_legacy_multi_system_and_tool_conversion(self):
        def prepare(messages):
            self.assertEqual([m['role'] for m in messages], ['system', 'user', 'tool'])
            return messages[0]['content'], [messages[1], converted]

        converted = {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'id'}]}
        messages = [{'role': 'system', 'content': 'first'}, {'role': 'user', 'content': 'input'},
                    {'role': 'system', 'content': 'second'}, {'role': 'tool', 'content': 'result'}]
        payload = await _anthropic_payload(NS(_prepare_payload=prepare), messages, 'model', 512)
        self.assertEqual(payload['system'], [{'type': 'text', 'text': 'first\n\nsecond'}])
        self.assertEqual(payload['messages'][-1], converted)
        self.assertEqual(len(messages), 4)

    async def test_no_system(self):
        messages = [{'role': 'user', 'content': 'input'}]
        payload = await _anthropic_payload(NS(), messages, 'model', 512)
        self.assertNotIn('system', payload)

    async def test_cadence_local_provider_and_proactive_cadence_emit_structured_schemas(self):
        from datetime import datetime, timezone
        from unittest.mock import AsyncMock
        from astrbot_host.core_reply_cadence import _invoke_local_provider
        from companion_v2.conversation.passive_cadence import POSTURES
        from companion_v2.proactive.service import ProactiveContacts

        seen = []

        class FakeProvider:
            maximum_output_tokens = 128
            capabilities = ('text',)

            async def generate(self, envelope):
                seen.append(envelope.original)
                return NS(draft=NS(text='{"posture":"casual_banter"}'))

        base_req = self.request()
        native_ctx = NS(
            scope=base_req.event.scope,
            actor=NS(principal=base_req.event.principal),
            role_binding=base_req.role_binding,
            key='ctx-key',
        )
        out = await _invoke_local_provider(
            FakeProvider(), native_ctx, user_prompt='hi', model='claude-haiku',
            at=datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(out, '{"posture":"casual_banter"}')
        cadence_schema = json.loads(seen[0].response_schema_json)
        self.assertEqual(cadence_schema['required'], ['posture'])
        self.assertEqual(cadence_schema['properties']['posture']['enum'], sorted(POSTURES))

        # Proactive cadence stages emit distinct, prompt-aligned structured schemas.
        captured = {}

        class FakeRouter:
            profiles = {'proactive.judge': object()}

            def selected_route(self, ctx, kind, req, *, at):
                stage_name = req.context.materials[0].purpose
                captured[stage_name] = json.loads(req.response_schema_json)
                if stage_name == 'cadence_posture':
                    reply_text = '{"posture":"warm_checkin"}'
                elif stage_name == 'cadence_polish':
                    reply_text = '{"text":"晚安，早点睡。"}'
                else:
                    reply_text = '{"verdict":"natural_human"}'
                return ('p1', 'm1', [NS(binding=NS(provider='p1'), model='m1', capabilities=(),
                                         generate=AsyncMock(return_value=NS(status='generated', draft=NS(text=reply_text))))])

        svc = object.__new__(ProactiveContacts)
        svc.gateway = NS(router=FakeRouter())
        svc.runtime = None
        svc.tasks = None
        job = NS(request_hash='rh', role_instruction='role', context=native_ctx)
        now = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)

        res_posture = await svc._call_routed_cadence_llm(
            job, stage='posture', instruction='choose',
            payload={'allowed_postures': ['warm_checkin', 'brief_ping']}, at=now,
        )
        self.assertEqual(res_posture, '{"posture":"warm_checkin"}')
        self.assertEqual(captured['cadence_posture']['required'], ['posture'])
        self.assertEqual(captured['cadence_posture']['properties']['posture']['enum'], ['warm_checkin', 'brief_ping'])

        res_polish = await svc._call_routed_cadence_llm(
            job, stage='polish', instruction='polish', payload={'draft': 'hello'}, at=now,
        )
        self.assertEqual(res_polish, '{"text":"晚安，早点睡。"}')
        self.assertEqual(captured['cadence_polish']['required'], ['text'])
        self.assertEqual(set(captured['cadence_polish']['properties']), {'text'})

        res_screen = await svc._call_routed_cadence_llm(
            job, stage='screen_and_polish', instruction='check', payload={'draft': 'hello'}, at=now,
        )
        self.assertEqual(res_screen, '{"verdict":"natural_human"}')
        self.assertEqual(captured['cadence_screen_and_polish']['required'], ['verdict'])
        self.assertEqual(captured['cadence_screen_and_polish']['properties']['verdict']['enum'], ['natural_human', 'ai_formulaic'])
        self.assertIn('text', captured['cadence_screen_and_polish']['properties'])
