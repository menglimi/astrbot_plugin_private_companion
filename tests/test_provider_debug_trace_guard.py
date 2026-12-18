"""Regression tests for lazy DEBUG trace guards and intermediate payload deduplication."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from companion_v2.adapters.astrbot import provider as provider_module
from companion_v2.adapters.astrbot.model_wire import REPLY_CONTRACT_EXAMPLE
from companion_v2.adapters.astrbot.provider import (
    AstrBotTextProvider,
    UsageTariff,
    _DeveloperRequestTrace,
    _developer_messages_summary,
    provider_fingerprint,
)
from companion_v2.conversation.foreground import PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.conversation.models import InboundConversationEvent
from companion_v2.execution.models import ProviderBinding, digest
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
from companion_v2.model_gateway.models import ModelEnvelope


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class _ListHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class _Bridge:
    async def verify_role(self, *_args, **_kwargs):
        return None


class _FakeSDKClient:
    def __init__(self, state, max_retries=2):
        self.state = state
        self.max_retries = max_retries
        self.base_url = NS(host="api.example.invalid")
        self.chat = NS(completions=NS(create=self._create_chat))
        self.responses = NS(create=self._create_response)

    def with_options(self, *, max_retries=0, **_kwargs):
        return _FakeSDKClient(self.state, max_retries=max_retries)

    async def _create_chat(self, **kwargs):
        self.state.calls.append(("chat", kwargs))
        return NS(
            id="chatcmpl-1",
            choices=[NS(finish_reason="stop", message=NS(role="assistant", content=REPLY_CONTRACT_EXAMPLE, tool_calls=[]))],
            usage=NS(prompt_tokens=20, completion_tokens=10, total_tokens=30),
        )

    async def _create_response(self, **kwargs):
        self.state.calls.append(("responses", kwargs))
        return NS(
            id="resp-1",
            completion_text=REPLY_CONTRACT_EXAMPLE,
            reasoning_content=None,
            tools_call_name=[],
            tools_call_ids=[],
            tools_call_args=[],
            raw_completion=None,
            usage=NS(input_other=20, input_cached=0, output=10),
        )


class _StubOpenAIResponsesProvider:
    def __init__(self):
        self.provider_config = {"id": "responses-stub", "type": "openai_responses", "model": "model-resp"}
        self.state = NS(calls=[])
        self.client = _FakeSDKClient(self.state)

    def get_model(self):
        return "model-resp"

    async def _prepare_chat_payload(self, prompt=None, contexts=None, model=None, **_kwargs):
        return {"model": model or self.get_model(), "input": list(contexts or [])}, None

    def _parse_response(self, raw):
        return raw

    async def _query(self, payloads, tools, *, request_max_retries=None):
        return await self.client.responses.create(**payloads)


class _StubGeminiProvider:
    def __init__(self):
        self.provider_config = {"id": "gemini-stub", "type": "googlegenai_chat_completion", "model": "model-gem"}
        self.client = object()
        self.calls = []

    def get_model(self):
        return "model-gem"

    async def _query(self, payloads, tools, *, request_max_retries=None):
        self.calls.append(payloads)
        return NS(
            id="gem-1",
            completion_text=REPLY_CONTRACT_EXAMPLE,
            reasoning_content=None,
            tools_call_name=[],
            tools_call_ids=[],
            tools_call_args=[],
            raw_completion=None,
            usage=NS(input_other=15, input_cached=0, output=8),
        )


class _StubCompatProvider:
    def __init__(self):
        self.provider_config = {"id": "compat-stub", "type": "custom_compat", "model": "model-compat"}
        self.calls = []

    def get_model(self):
        return "model-compat"

    async def text_chat(self, prompt=None, contexts=None, model=None, **_kwargs):
        self.calls.append(contexts)
        return NS(
            id="compat-1",
            completion_text=REPLY_CONTRACT_EXAMPLE,
            reasoning_content=None,
            tools_call_name=[],
            tools_call_ids=[],
            tools_call_args=[],
            raw_completion=None,
            usage=NS(input_other=12, input_cached=0, output=6),
        )


def _make_adapter(native, provider_id: str) -> AstrBotTextProvider:
    context = NS(get_provider_by_id=lambda pid: native if pid == provider_id else None)
    return AstrBotTextProvider(
        context,
        bridge=_Bridge(),
        binding=ProviderBinding("model.text", provider_id, "4.29.0", provider_fingerprint(native)),
        provider_id=provider_id,
        version="4.29.0",
        provider_type=(_StubOpenAIResponsesProvider, _StubGeminiProvider),
        function_tool_type=lambda **kwargs: NS(**kwargs),
        tool_set_type=lambda tools: NS(tools=tools),
        tariff=UsageTariff(0, 0, 0),
        maximum_output_tokens=256,
        streaming=False,
    )


def _make_envelope(sentinel: str = "PROMPT_MARKER") -> ModelEnvelope:
    scope = ScopeRef(
        "inst-trace",
        "chat",
        ScopeKind.PRIVATE,
        "peer-1",
        bot_id="bot-1",
        account_id="acc-1",
        conversation_id="conv-1",
        session_id="sess-1",
    )
    principal = AuthenticatedHostPrincipal("inst-trace", "host", "chat", "peer-1", bot_id="bot-1", account_id="acc-1")
    source = SourceRef("input-1", "conversation.host_input", scope, VersionRef("input-1", 1), NOW)
    event = InboundConversationEvent("evt-trace-1", principal, scope, source, "text", digest("hello"), NOW)
    binding = RoleBinding(scope, SubjectRef("inst-trace", SubjectKind.BOT, "role-1"), 1)
    request = PromptRequest(
        event,
        "Stay natural.",
        SealedForegroundContext((PromptMaterial("conversation.host_input", "current_source", "hello", source),), (), ()),
        f"Reply briefly. {sentinel}",
        binding,
        output_format="conversation",
        response_format="text",
    )
    return ModelEnvelope(
        request,
        f"Task instruction {sentinel}",
        128,
        "config-1",
        before_dispatch=lambda: True,
        reply_prefix_ready=lambda _draft: True,
    )


class ProviderDebugTraceGuardTests(unittest.IsolatedAsyncioTestCase):
    def test_developer_messages_summary_handles_text_multimodal_and_empty_inputs(self) -> None:
        self.assertEqual(
            _developer_messages_summary(None),
            {"count": 0, "chars": 0, "roles": []},
        )
        summary = _developer_messages_summary([
            {"role": "system", "content": "sys"},
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "hello"},
                    {"type": "input_image", "image_url": "data:image/png;base64,AAAA"},
                ],
            },
            {"type": "message", "text": "tail"},
        ])
        self.assertEqual(summary, {"count": 3, "chars": 12, "roles": ["system", "user"]})

    async def test_non_debug_level_skips_eager_developer_trace_serialization(self) -> None:
        native = _StubOpenAIResponsesProvider()
        adapter = _make_adapter(native, "responses-stub")
        envelope = _make_envelope("NON_DEBUG_SENTINEL")

        target_logger = provider_module.logger
        prev_level = target_logger.level
        prev_propagate = target_logger.propagate
        target_logger.setLevel(logging.INFO)
        target_logger.propagate = False
        try:
            with (
                patch.object(provider_module, "_developer_content", wraps=provider_module._developer_content) as content_spy,
                patch.object(provider_module, "_developer_payload", wraps=provider_module._developer_payload) as payload_spy,
                patch.object(provider_module, "_developer_completion", wraps=provider_module._developer_completion) as completion_spy,
            ):
                result = await adapter.generate(envelope)
            self.assertEqual(result.status, "generated")
            self.assertEqual(content_spy.call_count, 0)
            self.assertEqual(payload_spy.call_count, 0)
            self.assertEqual(completion_spy.call_count, 0)
        finally:
            target_logger.setLevel(prev_level)
            target_logger.propagate = prev_propagate

    async def test_debug_level_deduplicates_openai_responses_intermediate_dumps_and_keeps_final_wire(self) -> None:
        native = _StubOpenAIResponsesProvider()
        adapter = _make_adapter(native, "responses-stub")
        sentinel = "UNIQUE_SENTINEL_PROMPT_MARKER_987654321"
        envelope = _make_envelope(sentinel)

        target_logger = provider_module.logger
        handler = _ListHandler()
        prev_level = target_logger.level
        prev_propagate = target_logger.propagate
        target_logger.addHandler(handler)
        target_logger.setLevel(logging.DEBUG)
        target_logger.propagate = False
        try:
            result = await adapter.generate(envelope)
        finally:
            target_logger.removeHandler(handler)
            target_logger.setLevel(prev_level)
            target_logger.propagate = prev_propagate

        self.assertEqual(result.status, "generated")
        assembly_logs = [msg for msg in handler.messages if "模型提示词组装" in msg]
        actual_logs = [msg for msg in handler.messages if "实际模型请求" in msg]
        final_logs = [msg for msg in handler.messages if "最终模型请求" in msg]
        raw_reply_logs = [msg for msg in handler.messages if "模型原始回复" in msg]

        self.assertEqual(len(assembly_logs), 1)
        self.assertEqual(len(actual_logs), 1)
        self.assertEqual(len(final_logs), 1)
        self.assertEqual(len(raw_reply_logs), 1)

        # Intermediate stages emit compact summaries instead of re-dumping the full prompt.
        self.assertNotIn(sentinel, assembly_logs[0])
        self.assertNotIn(sentinel, actual_logs[0])
        self.assertIn("summary=", actual_logs[0])
        # Final wire trace preserves the full request payload once.
        self.assertIn(sentinel, final_logs[0])

    async def test_debug_level_retains_full_payload_for_non_openai_and_compat_transports(self) -> None:
        # 1. Gemini (non-OpenAI): assembly folded, actual request retains full payload once.
        gemini_native = _StubGeminiProvider()
        gemini_adapter = _make_adapter(gemini_native, "gemini-stub")
        gem_sentinel = "GEMINI_FULL_PAYLOAD_SENTINEL_123456"

        target_logger = provider_module.logger
        handler = _ListHandler()
        prev_level = target_logger.level
        prev_propagate = target_logger.propagate
        target_logger.addHandler(handler)
        target_logger.setLevel(logging.DEBUG)
        target_logger.propagate = False
        try:
            res_gem = await gemini_adapter.generate(_make_envelope(gem_sentinel))
            self.assertEqual(res_gem.status, "generated")
            assembly_logs = [msg for msg in handler.messages if "模型提示词组装" in msg]
            actual_logs = [msg for msg in handler.messages if "实际模型请求" in msg]
            final_logs = [msg for msg in handler.messages if "最终模型请求" in msg]
            self.assertEqual((len(assembly_logs), len(actual_logs), len(final_logs)), (1, 1, 0))
            self.assertNotIn(gem_sentinel, assembly_logs[0])
            self.assertIn(gem_sentinel, actual_logs[0])

            # 2. Compat transport returns before 实际模型请求, so assembly keeps full prompt once.
            handler.messages.clear()
            compat_native = _StubCompatProvider()
            compat_adapter = _make_adapter(compat_native, "compat-stub")
            compat_sentinel = "COMPAT_FULL_PAYLOAD_SENTINEL_654321"
            res_compat = await compat_adapter.generate(_make_envelope(compat_sentinel))
            self.assertEqual(res_compat.status, "generated")
            compat_assembly = [msg for msg in handler.messages if "模型提示词组装" in msg]
            self.assertEqual(len(compat_assembly), 1)
            self.assertIn(compat_sentinel, compat_assembly[0])
        finally:
            target_logger.removeHandler(handler)
            target_logger.setLevel(prev_level)
            target_logger.propagate = prev_propagate

    def test_developer_request_trace_log_is_guarded_when_debug_disabled(self) -> None:
        trace = _DeveloperRequestTrace(NS(), "provider-sample", "event-1")
        target_logger = provider_module.logger
        prev_level = target_logger.level
        prev_propagate = target_logger.propagate
        target_logger.setLevel(logging.WARNING)
        target_logger.propagate = False
        try:
            with patch.object(provider_module, "_developer_payload", wraps=provider_module._developer_payload) as spy:
                trace._log({"model": "sample", "messages": [{"role": "user", "content": "hi"}]})
            self.assertEqual(spy.call_count, 0)
        finally:
            target_logger.setLevel(prev_level)
            target_logger.propagate = prev_propagate


if __name__ == "__main__":
    unittest.main()
