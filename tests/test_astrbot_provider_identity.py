"""宿主刷新 Provider 注册表后的身份复核：等价重建续接，真实变化拒绝。"""

from types import SimpleNamespace as NS
import unittest

from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff
from companion_v2.execution.models import ProviderBinding, TaskError


class StubProvider:
    """只实现 AstrBot 文本 Provider 对 V2 暴露的表面。"""

    def __init__(self):
        self.provider_config = {"id": "native", "type": "googlegenai_chat_completion",
                                "model": "gemini-x", "key": ["secret-value"]}
        self.client = object()
        self.default_params = {"temperature": 1.0}

    def get_model(self):
        return self.provider_config.get("model", "")

    async def _query(self, payload, tools, *, request_max_retries=None):
        return NS(completion_text="ok")


class StubContext:
    def __init__(self, provider):
        self.provider = provider

    def get_provider_by_id(self, provider_id):
        return self.provider


def clone_provider_class(name):
    """模拟 AstrBot 重新导入适配器模块后得到的同名新类。"""
    body = {key: value for key, value in StubProvider.__dict__.items()
            if key not in ("__dict__", "__weakref__", "__module__", "__qualname__", "__doc__")}
    return type(name, (), body)


def make_provider(native=None):
    native = native or StubProvider()
    provider = AstrBotTextProvider(
        StubContext(native), bridge=NS(),
        binding=ProviderBinding("model.text", "native", "4.29.1", "generation-1"),
        provider_id="native", version="4.29.1", provider_type=(StubProvider,),
        function_tool_type=object, tool_set_type=object, tariff=UsageTariff(3, 1, 9),
        maximum_output_tokens=1024)
    return provider, native


class ProviderIdentityTests(unittest.TestCase):
    def test_host_added_fields_do_not_replace_the_provider(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.provider_config["modalities"] = []
        replacement.provider_config["reasoning"] = False
        provider.context.provider = replacement

        provider._current()

        self.assertIs(provider.native, replacement)
        self.assertIs(provider.client, replacement.client)

    def test_host_rewritten_modalities_do_not_replace_the_provider(self):
        native = StubProvider()
        native.provider_config["modalities"] = []
        provider, _native = make_provider(native)
        replacement = StubProvider()
        replacement.provider_config["modalities"] = ["text", "tool_use", "image"]
        provider.context.provider = replacement

        provider._current()

        self.assertIs(provider.native, replacement)
        self.assertIs(provider.client, replacement.client)

    def test_reimported_host_class_is_the_same_provider(self):
        reimported = clone_provider_class("StubProvider")
        provider, _native = make_provider()
        replacement = reimported()
        provider.context.provider = replacement

        provider._current()

        self.assertIs(provider.native, replacement)

    def test_unrelated_host_class_is_rejected(self):
        unrelated = clone_provider_class("OtherProvider")
        provider, _native = make_provider()
        replacement = unrelated()
        replacement.provider_config["type"] = "openai_chat_completion"
        provider.context.provider = replacement

        with self.assertRaises(TaskError) as raised:
            provider._current()

        self.assertEqual(raised.exception.code, "host_provider_changed")

    def test_refreshed_credential_is_rebound_without_recording_its_value(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.provider_config["key"] = ["another-secret"]
        provider.context.provider = replacement

        provider._current()

        self.assertIs(provider.native, replacement)
        self.assertEqual(provider.config["key"], ["another-secret"])
        self.assertNotIn("another-secret", str(provider.binding))

    def test_credential_refresh_does_not_hide_another_changed_field(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.provider_config["key"] = ["another-secret"]
        replacement.provider_config["model"] = "gemini-y"
        provider.context.provider = replacement

        with self.assertRaises(TaskError) as raised:
            provider._current()

        self.assertEqual(raised.exception.code, "host_provider_changed")
        self.assertNotIn("another-secret", str(raised.exception))

    def test_removed_captured_field_is_rejected(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.provider_config.pop("key")
        provider.context.provider = replacement

        with self.assertRaises(TaskError) as raised:
            provider._current()

        self.assertEqual(raised.exception.code, "host_provider_changed")
        self.assertIn("key", str(raised.exception))

    def test_changed_model_is_rejected(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.provider_config["model"] = "gemini-y"
        provider.context.provider = replacement

        with self.assertRaises(TaskError) as raised:
            provider._current()

        self.assertEqual(raised.exception.code, "host_provider_changed")

    def test_changed_default_parameters_are_rejected(self):
        provider, _native = make_provider()
        replacement = StubProvider()
        replacement.default_params = {"top_p": 0.2}
        provider.context.provider = replacement

        with self.assertRaises(TaskError) as raised:
            provider._current()

        self.assertEqual(raised.exception.code, "host_provider_changed")

    def test_refreshed_api_base_and_transport_keys_rebind_cleanly_with_audit_log(self):
        native = StubProvider()
        native.provider_config.update({
            "api_base": "https://mirror-a.example.test/v1",
            "proxy": "",
            "timeout": 60,
            "provider_source_id": "relay-main",
        })
        provider, _ = make_provider(native)

        replacement = StubProvider()
        replacement.provider_config.update({
            "api_base": "https://mirror-b.example.test/v1",
            "key": ["rotated-secret-token"],
            "proxy": "http://127.0.0.1:7890",
            "timeout": 90,
            "provider_source_id": "relay-main",
        })
        provider.context.provider = replacement

        with self.assertLogs("companion_v2.adapters.astrbot.provider", level="INFO") as logs:
            provider._current()

        self.assertIs(provider.native, replacement)
        self.assertIs(provider.client, replacement.client)
        self.assertEqual(provider.config["api_base"], "https://mirror-b.example.test/v1")
        self.assertEqual(provider.config["key"], ["rotated-secret-token"])
        self.assertEqual(provider.config["proxy"], "http://127.0.0.1:7890")
        self.assertEqual(provider.config["timeout"], 90)
        joined = "\n".join(logs.output)
        self.assertIn("api_base", joined)
        self.assertNotIn("rotated-secret-token", joined)
        self.assertNotIn("mirror-b.example.test", joined)

        # Follow-up _current() call sees zero drift (no repeat INFO spam).
        with self.assertNoLogs("companion_v2.adapters.astrbot.provider", level="INFO"):
            provider._current()

    def test_in_place_api_base_refresh_reconfigures_openai_client(self):
        class _FakeOpenAIClient:
            def __init__(self, base_url: str, api_key: str):
                self.base_url = base_url
                self.api_key = api_key
                self.with_options_calls: list[dict] = []

            def with_options(self, **kwargs):
                self.with_options_calls.append(dict(kwargs))
                return _FakeOpenAIClient(
                    kwargs.get("base_url", self.base_url),
                    kwargs.get("api_key", self.api_key),
                )

        class _StubOpenAIProvider(StubProvider):
            def __init__(self):
                super().__init__()
                self.provider_config = {
                    "id": "oai-relay",
                    "type": "openai_chat_completion",
                    "model": "gpt-4o-mini",
                    "key": ["sk-old-secret"],
                    "api_base": "https://mirror-old.example.test/v1",
                }
                self.client = _FakeOpenAIClient("https://mirror-old.example.test/v1", "sk-old-secret")

            async def _prepare_chat_payload(self, **_kwargs):
                return {}, []

            async def _parse_openai_completion(self, *_args, **_kwargs):
                return NS(completion_text="ok")

        native = _StubOpenAIProvider()
        provider = AstrBotTextProvider(
            StubContext(native),
            bridge=NS(),
            binding=ProviderBinding("model.text", "oai-relay", "4.29.1", "generation-1"),
            provider_id="oai-relay",
            version="4.29.1",
            provider_type=(_StubOpenAIProvider,),
            function_tool_type=object,
            tool_set_type=object,
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=1024,
        )
        # Host updates provider_config in place without swapping native object.
        native.provider_config["api_base"] = "https://mirror-new.example.test/v1"
        native.provider_config["key"] = ["sk-new-secret"]

        provider._current()
        refreshed_client_1 = provider.client

        self.assertEqual(provider.client.base_url, "https://mirror-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-new-secret")
        self.assertEqual(
            native.client.with_options_calls,
            [{"base_url": "https://mirror-new.example.test/v1", "api_key": "sk-new-secret"}],
        )

        # Call 2 & Call 3 with no further config drift must preserve the refreshed client
        # instead of silently reverting to the stale native.client.
        provider._current()
        self.assertIs(provider.client, refreshed_client_1)
        self.assertEqual(provider.client.base_url, "https://mirror-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-new-secret")

        provider._current()
        self.assertIs(provider.client, refreshed_client_1)
        self.assertEqual(provider.client.base_url, "https://mirror-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-new-secret")

        # Sequential in-place drift (key rotated after earlier api_base refresh) must keep
        # the earlier base_url and apply the new api_key on top of the refreshed client.
        native.provider_config["key"] = ["sk-rotated-again"]
        provider._current()
        self.assertEqual(provider.client.base_url, "https://mirror-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-rotated-again")
        self.assertEqual(refreshed_client_1.with_options_calls, [{"api_key": "sk-rotated-again"}])
        provider._current()
        self.assertEqual(provider.client.base_url, "https://mirror-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-rotated-again")

        # If the host later swaps native.client itself, adopt the new host client cleanly.
        host_rebuilt_client = _FakeOpenAIClient("https://mirror-new.example.test/v1", "sk-rotated-again")
        native.client = host_rebuilt_client
        provider._current()
        self.assertIs(provider.client, host_rebuilt_client)

    def test_in_place_refresh_uses_deterministic_key_order_when_aliases_drift_together(self):
        class _FakeOpenAIClient:
            def __init__(self, base_url: str, api_key: str):
                self.base_url = base_url
                self.api_key = api_key

            def with_options(self, **kwargs):
                return _FakeOpenAIClient(
                    kwargs.get("base_url", self.base_url),
                    kwargs.get("api_key", self.api_key),
                )

        class _StubOpenAIProvider(StubProvider):
            def __init__(self):
                super().__init__()
                self.provider_config = {
                    "id": "oai-alias",
                    "type": "openai_chat_completion",
                    "model": "gpt-4o-mini",
                    "key": ["sk-key-old"],
                    "api_key": "sk-apikey-old",
                    "api_base": "https://apibase-old.example.test/v1",
                    "base_url": "https://baseurl-old.example.test/v1",
                }
                self.client = _FakeOpenAIClient("https://apibase-old.example.test/v1", "sk-key-old")

            async def _prepare_chat_payload(self, **_kwargs):
                return {}, []

            async def _parse_openai_completion(self, *_args, **_kwargs):
                return NS(completion_text="ok")

        native = _StubOpenAIProvider()
        provider = AstrBotTextProvider(
            StubContext(native),
            bridge=NS(),
            binding=ProviderBinding("model.text", "oai-alias", "4.29.1", "generation-1"),
            provider_id="oai-alias",
            version="4.29.1",
            provider_type=(_StubOpenAIProvider,),
            function_tool_type=object,
            tool_set_type=object,
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=1024,
        )
        native.provider_config["api_base"] = "https://apibase-new.example.test/v1"
        native.provider_config["base_url"] = "https://baseurl-new.example.test/v1"
        native.provider_config["key"] = ["sk-key-new"]
        native.provider_config["api_key"] = "sk-apikey-new"

        provider._current()
        self.assertEqual(provider.client.base_url, "https://apibase-new.example.test/v1")
        self.assertEqual(provider.client.api_key, "sk-key-new")

    def test_hot_refresh_rejects_non_finite_timeout_and_invalid_url_scheme(self):
        native = StubProvider()
        native.provider_config["api_base"] = "https://mirror-a.example.test/v1"
        native.provider_config["timeout"] = 60
        provider, _ = make_provider(native)

        for bad_timeout in (float("inf"), float("-inf"), float("nan"), "inf", "-inf", "nan", 0, -5, True):
            with self.subTest(bad_timeout=bad_timeout):
                bad = StubProvider()
                bad.provider_config["api_base"] = "https://mirror-a.example.test/v1"
                bad.provider_config["timeout"] = bad_timeout
                provider.context.provider = bad
                with self.assertRaises(TaskError) as err:
                    provider._current()
                self.assertEqual(err.exception.code, "host_provider_changed")

        for bad_url in ("not-a-url", "ftp://mirror-b.example.test/v1", "http://"):
            with self.subTest(bad_url=bad_url):
                bad = StubProvider()
                bad.provider_config["api_base"] = bad_url
                bad.provider_config["timeout"] = 60
                provider.context.provider = bad
                with self.assertRaises(TaskError) as err:
                    provider._current()
                self.assertEqual(err.exception.code, "host_provider_changed")

    def test_api_base_refresh_rejects_empty_url_removed_key_or_unrelated_source(self):
        # 1) Blank api_base is rejected.
        native = StubProvider()
        native.provider_config["api_base"] = "https://mirror-a.example.test/v1"
        native.provider_config["provider_source_id"] = "source-a"
        provider, _ = make_provider(native)

        blank_url = StubProvider()
        blank_url.provider_config["api_base"] = "   "
        blank_url.provider_config["provider_source_id"] = "source-a"
        provider.context.provider = blank_url
        with self.assertRaises(TaskError) as err_blank:
            provider._current()
        self.assertEqual(err_blank.exception.code, "host_provider_changed")

        # 2) Switching to an unrelated provider_source_id alongside api_base is rejected.
        other_source = StubProvider()
        other_source.provider_config["api_base"] = "https://mirror-b.example.test/v1"
        other_source.provider_config["provider_source_id"] = "source-b"
        provider.context.provider = other_source
        with self.assertRaises(TaskError) as err_source:
            provider._current()
        self.assertEqual(err_source.exception.code, "host_provider_changed")
        self.assertIn("provider_source_id", str(err_source.exception))

        # 3) Deleting api_base is rejected.
        removed_base = StubProvider()
        removed_base.provider_config["provider_source_id"] = "source-a"
        provider.context.provider = removed_base
        with self.assertRaises(TaskError) as err_removed:
            provider._current()
        self.assertEqual(err_removed.exception.code, "host_provider_changed")
        self.assertIn("api_base", str(err_removed.exception))

        # 4) Empty key list is rejected even alongside valid api_base change.
        empty_key = StubProvider()
        empty_key.provider_config["api_base"] = "https://mirror-b.example.test/v1"
        empty_key.provider_config["provider_source_id"] = "source-a"
        empty_key.provider_config["key"] = []
        provider.context.provider = empty_key
        with self.assertRaises(TaskError) as err_empty_key:
            provider._current()
        self.assertEqual(err_empty_key.exception.code, "host_provider_changed")


class GeminiStructuredJsonMimeTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _envelope(*, tools=()):
        import json
        from datetime import datetime, timezone
        from companion_v2.conversation.content.authoring import CREATE_SCHEMA
        from companion_v2.conversation.foreground import (
            BackgroundPromptTrigger, PromptRequest, SealedForegroundContext,
        )
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
        from companion_v2.model_gateway.models import ModelEnvelope

        scope = ScopeRef("inst-1", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "c-1", "s-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "onebot", "u-1", "bot-1", "acc-1")
        role = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        trigger = BackgroundPromptTrigger("req-1", principal, scope, datetime(2026, 11, 22, tzinfo=timezone.utc))
        req = PromptRequest(
            event=trigger,
            role_instruction="role instruction",
            context=SealedForegroundContext((), (), ()),
            instruction="write a short story",
            role_binding=role,
            output_format="content_authoring",
            response_format="json_schema",
            response_schema_json=json.dumps(CREATE_SCHEMA),
        )
        return ModelEnvelope(
            original=req,
            task_prompt="task prompt",
            max_output_tokens=2048,
            configuration_token="cfg-1",
            tools=tools,
            before_dispatch=lambda: None,
        )

    async def test_gemini_structured_json_sets_response_mime_type_on_config_and_skips_when_config_has_tools(self):
        captured_payloads = []
        captured_configs = []
        builtin_tools = [None]

        class FakeGeminiProvider(StubProvider):
            async def _prepare_query_config(self, payloads, tools, tool_choice, system_instruction, modalities):
                return NS(response_mime_type=None, tools=builtin_tools[0] or tools)

            async def _query(self, payload, tools, *, request_max_retries=None):
                captured_payloads.append(dict(payload))
                cfg = await self._prepare_query_config(payload, tools, "auto", None, ["TEXT"])
                captured_configs.append(cfg)
                return NS(
                    role="assistant",
                    completion_text='{"title":"夜航","work_type":"短篇","body":"正文"}',
                    tools_call_name=[],
                    tools_call_args=[],
                    tools_call_ids=[],
                    raw_completion=None,
                )

        async def _verify_role(*_args, **_kwargs):
            return None

        native = FakeGeminiProvider()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=NS(verify_role=_verify_role),
            binding=ProviderBinding("model.text", "native", "4.29.4", "generation-1"),
            provider_id="native", version="4.29.4", provider_type=(FakeGeminiProvider,),
            function_tool_type=lambda **kw: NS(**kw), tool_set_type=lambda tools: NS(tools=tools),
            tariff=UsageTariff(3, 1, 9), maximum_output_tokens=4096,
        )
        self.assertTrue(provider.supports_gemini_json_mime)
        self.assertFalse(provider.supports_response_format)

        result = await provider.generate(self._envelope())
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(captured_payloads), 1)
        self.assertEqual(captured_payloads[-1].get("response_mime_type"), "application/json")
        self.assertEqual(captured_configs[-1].response_mime_type, "application/json")

        # When Gemini built-in tools (e.g. Google Search) populate config.tools,
        # response_mime_type must not be set on GenerateContentConfig.
        builtin_tools[0] = [NS(google_search=True)]
        result_with_tools = await provider.generate(self._envelope())
        self.assertEqual(result_with_tools.status, "generated")
        self.assertEqual(len(captured_configs), 2)
        self.assertIsNone(captured_configs[-1].response_mime_type)

    async def test_gemini_retries_once_without_response_mime_type_when_relay_rejects_it(self):
        attempts = []

        class RejectMimeOnceError(RuntimeError):
            status_code = 400

        class RelayGeminiProvider(StubProvider):
            async def _prepare_query_config(self, payloads, tools, tool_choice, system_instruction, modalities):
                return NS(response_mime_type=None, tools=None)

            async def _query(self, payload, tools, *, request_max_retries=None):
                cfg = await self._prepare_query_config(payload, tools, "auto", None, ["TEXT"])
                attempts.append((payload.get("response_mime_type"), cfg.response_mime_type))
                if payload.get("response_mime_type"):
                    raise RejectMimeOnceError("400 Invalid argument: response_mime_type unsupported")
                return NS(
                    role="assistant",
                    completion_text='{"title":"夜航","work_type":"短篇","body":"正文"}',
                    tools_call_name=[],
                    tools_call_args=[],
                    tools_call_ids=[],
                    raw_completion=None,
                )

        async def _verify_role(*_args, **_kwargs):
            return None

        native = RelayGeminiProvider()
        provider = AstrBotTextProvider(
            StubContext(native), bridge=NS(verify_role=_verify_role),
            binding=ProviderBinding("model.text", "native", "4.29.4", "generation-1"),
            provider_id="native", version="4.29.4", provider_type=(RelayGeminiProvider,),
            function_tool_type=lambda **kw: NS(**kw), tool_set_type=lambda tools: NS(tools=tools),
            tariff=UsageTariff(3, 1, 9), maximum_output_tokens=4096,
        )
        result = await provider.generate(self._envelope())
        self.assertEqual(result.status, "generated")
        self.assertEqual(attempts, [("application/json", "application/json"), (None, None)])


class OpenAIParseForwardingTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _make_envelope(*, with_image: bool = False):
        import base64
        import hashlib
        from datetime import datetime, timezone
        from companion_v2.conversation.foreground import (
            BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext,
        )
        from companion_v2.conversation.media.models import ImageDescriptor, OWNER as IMAGE_OWNER, PromptImage
        from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
        from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, RoleBinding
        from companion_v2.model_gateway.models import ModelEnvelope

        now = datetime(2026, 12, 29, tzinfo=timezone.utc)
        scope = ScopeRef("inst-1", "onebot", ScopeKind.PRIVATE, "u-1", "bot-1", "acc-1", "c-1", "s-1")
        principal = AuthenticatedHostPrincipal("inst-1", "host-1", "onebot", "u-1", "bot-1", "acc-1")
        role = RoleBinding(scope, SubjectRef("inst-1", SubjectKind.BOT, "role-1"), 1)
        trigger = BackgroundPromptTrigger("req-oai-1", principal, scope, now)
        images = ()
        materials = ()
        if with_image:
            raw_bytes = b"\x89PNG\r\n\x1a\n"
            parent_ref = SourceRef("msg-img-1", "conversation.message", scope, VersionRef("lineage-msg", 1), now)
            img_ref = SourceRef("img-1", IMAGE_OWNER, scope, VersionRef("lineage-img", 1), now)
            desc = ImageDescriptor(
                position=0,
                mime_type="image/png",
                width=1,
                height=1,
                byte_count=len(raw_bytes),
                content_hash=hashlib.sha256(raw_bytes).hexdigest(),
            )
            images = (
                PromptImage(
                    source=img_ref,
                    parent=parent_ref,
                    descriptor=desc,
                    data_base64=base64.b64encode(raw_bytes).decode("ascii"),
                ),
            )
            materials = (
                PromptMaterial("conversation.message", "current_source", "看看这张图", parent_ref),
                PromptMaterial(IMAGE_OWNER, "image_attachment", "image", img_ref),
            )
        req = PromptRequest(
            event=trigger,
            role_instruction="role instruction",
            context=SealedForegroundContext(materials, (), ()),
            instruction="reply briefly",
            role_binding=role,
            output_format="role_state",
            response_format="text",
            images=images,
        )
        return ModelEnvelope(
            original=req,
            task_prompt="task prompt",
            max_output_tokens=512,
            configuration_token="cfg-oai-1",
            before_dispatch=lambda: None,
        )

    @staticmethod
    def _fake_openai_completion(text: str = "好的。"):
        return NS(
            id="chatcmpl-replay-1",
            choices=[
                NS(
                    index=0,
                    finish_reason="stop",
                    message=NS(content=text, refusal=None, tool_calls=None),
                )
            ],
            usage=NS(prompt_tokens=120, completion_tokens=18, total_tokens=138),
        )

    async def test_openai_streaming_parse_forwards_replay_origin_and_future_kwargs(self):
        forwarded_calls: list[tuple[tuple, dict]] = []
        payload_text = '{"ok": true}'
        final_completion = self._fake_openai_completion(payload_text)

        class _FakeAsyncStream:
            def __init__(self, chunks):
                self._chunks = list(chunks)
                self.closed = False

            def __aiter__(self):
                async def _gen():
                    for item in self._chunks:
                        yield item
                return _gen()

            async def close(self):
                self.closed = True

        class _FakeClient:
            max_retries = 0

            def __init__(self):
                self.chat = NS(completions=NS(create=self._create))

            def with_options(self, **_kwargs):
                return self

            async def _create(self, **kwargs):
                return _FakeAsyncStream([
                    NS(
                        id="chatcmpl-replay-1",
                        choices=[NS(index=0, delta=NS(content=payload_text, tool_calls=None, refusal=None, reasoning_content=None), finish_reason=None)],
                        usage=None,
                    ),
                    NS(
                        id="chatcmpl-replay-1",
                        choices=[NS(index=0, delta=NS(content="", tool_calls=None, refusal=None, reasoning_content=None), finish_reason="stop")],
                        usage=NS(prompt_tokens=120, completion_tokens=18, total_tokens=138),
                    ),
                ])

        class _AstrBot4305OpenAIProvider(StubProvider):
            def __init__(self):
                super().__init__()
                self.provider_config = {
                    "id": "oai-stream",
                    "type": "openai_chat_completion",
                    "model": "gpt-4o-mini",
                    "key": ["sk-test"],
                }
                self.client = _FakeClient()

            async def _prepare_chat_payload(self, *, prompt=None, contexts=None, model=None):
                return {"model": model or "gpt-4o-mini", "messages": list(contexts or [])}, []

            async def _query_stream(self, payload, tools, *, request_max_retries=None):
                stream = await self.client.chat.completions.create(stream=True, **payload)
                async for _chunk in stream:
                    pass
                # Matches AstrBot v4.30.5+ (#12121) openai_source.py:1672 call site.
                yield await self._parse_openai_completion(
                    final_completion,
                    tools,
                    replay_origin="v1:abc123def456",
                    future_trace_id="trace-99",
                )

            async def _parse_openai_completion(self, completion, offered, *args, **kwargs):
                forwarded_calls.append(((completion, offered, *args), dict(kwargs)))
                return NS(
                    role="assistant",
                    id=completion.id,
                    completion_text=completion.choices[0].message.content,
                    tools_call_name=[],
                    tools_call_args=[],
                    tools_call_ids=[],
                    raw_completion=completion,
                    is_chunk=False,
                )

        async def _verify_role(*_args, **_kwargs):
            return None

        native = _AstrBot4305OpenAIProvider()
        provider = AstrBotTextProvider(
            StubContext(native),
            bridge=NS(verify_role=_verify_role),
            binding=ProviderBinding("model.text", "oai-stream", "4.30.5", "generation-1"),
            provider_id="oai-stream",
            version="4.30.5",
            provider_type=(_AstrBot4305OpenAIProvider,),
            function_tool_type=lambda **kw: NS(**kw),
            tool_set_type=lambda tools: NS(tools=tools),
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=2048,
            streaming=True,
        )

        result = await provider.generate(self._make_envelope())
        self.assertEqual(result.status, "generated")
        self.assertEqual(result.draft.text, payload_text)
        self.assertEqual(len(forwarded_calls), 1)
        pos_args, kw_args = forwarded_calls[0]
        self.assertIs(pos_args[0], final_completion)
        self.assertEqual(kw_args, {"replay_origin": "v1:abc123def456", "future_trace_id": "trace-99"})

    async def test_openai_non_streaming_parse_forwards_replay_origin_positional_and_kw_tools(self):
        forwarded_calls: list[tuple[tuple, dict]] = []
        payload_text = '{"ok": true}'
        final_completion = self._fake_openai_completion(payload_text)

        class _FakeClient:
            max_retries = 0

            def with_options(self, **_kwargs):
                return self

        class _AstrBot4305NonStreamProvider(StubProvider):
            def __init__(self, call_style: str):
                super().__init__()
                self._call_style = call_style
                self.provider_config = {
                    "id": "oai-nonstream",
                    "type": "openai_chat_completion",
                    "model": "gpt-4o-mini",
                    "key": ["sk-test"],
                }
                self.client = _FakeClient()

            async def _prepare_chat_payload(self, *, prompt=None, contexts=None, model=None):
                return {"model": model or "gpt-4o-mini", "messages": list(contexts or [])}, []

            async def _query(self, payload, tools, *, request_max_retries=None):
                if self._call_style == "kw_tools":
                    return await self._parse_openai_completion(
                        final_completion,
                        tools=tools,
                        replay_origin="v1:kw-origin",
                        future_flag=True,
                    )
                return await self._parse_openai_completion(
                    final_completion,
                    tools,
                    "extra-positional",
                    replay_origin="v1:pos-origin",
                    future_flag=True,
                )

            async def _parse_openai_completion(self, completion, *args, **kwargs):
                forwarded_calls.append(((completion, *args), dict(kwargs)))
                return NS(
                    role="assistant",
                    id=completion.id,
                    completion_text=completion.choices[0].message.content,
                    tools_call_name=[],
                    tools_call_args=[],
                    tools_call_ids=[],
                    raw_completion=completion,
                    is_chunk=False,
                )

        async def _verify_role(*_args, **_kwargs):
            return None

        for style, expected_extra_pos, expected_kw in (
            ("pos_extra", ("extra-positional",), {"replay_origin": "v1:pos-origin", "future_flag": True}),
            ("kw_tools", (), {"tools": None, "replay_origin": "v1:kw-origin", "future_flag": True}),
        ):
            with self.subTest(style=style):
                forwarded_calls.clear()
                native = _AstrBot4305NonStreamProvider(style)
                provider = AstrBotTextProvider(
                    StubContext(native),
                    bridge=NS(verify_role=_verify_role),
                    binding=ProviderBinding("model.text", "oai-nonstream", "4.30.5", "generation-1"),
                    provider_id="oai-nonstream",
                    version="4.30.5",
                    provider_type=(_AstrBot4305NonStreamProvider,),
                    function_tool_type=lambda **kw: NS(**kw),
                    tool_set_type=lambda tools: NS(tools=tools),
                    tariff=UsageTariff(3, 1, 9),
                    maximum_output_tokens=2048,
                    streaming=False,
                )
                result = await provider.generate(self._make_envelope())
                self.assertEqual(result.status, "generated")
                self.assertEqual(result.draft.text, payload_text)
                self.assertEqual(len(forwarded_calls), 1)
                pos_args, kw_args = forwarded_calls[0]
                self.assertIs(pos_args[0], final_completion)
                if expected_extra_pos:
                    self.assertEqual(pos_args[2:], expected_extra_pos)
                else:
                    self.assertEqual(len(pos_args), 1)
                self.assertEqual(kw_args, expected_kw)

    async def test_openai_keep_original_images_wrapper_accepts_future_host_kwargs(self):
        final_completion = self._fake_openai_completion('{"ok": true}')
        materialize_result: list[list] = []

        class _FakeClient:
            max_retries = 0

            def with_options(self, **_kwargs):
                return self

        class _ImageOpenAIProvider(StubProvider):
            def __init__(self):
                super().__init__()
                self.provider_config = {
                    "id": "oai-img",
                    "type": "openai_chat_completion",
                    "model": "gpt-4o-mini",
                    "key": ["sk-test"],
                }
                self.client = _FakeClient()

            async def _materialize_context_image_parts(self, contexts, *_args, **_kwargs):
                raise AssertionError("host image materializer should be bypassed by keep_original_images")

            async def _prepare_chat_payload(self, *, prompt=None, contexts=None, model=None):
                materialized = await self._materialize_context_image_parts(
                    contexts, "extra-arg", replay_origin="v1:img", future_flag=True,
                )
                materialize_result.append(materialized)
                return {"model": model or "gpt-4o-mini", "messages": materialized}, []

            async def _query(self, payload, tools, *, request_max_retries=None):
                return await self._parse_openai_completion(final_completion, tools, replay_origin="v1:img")

            async def _parse_openai_completion(self, completion, offered, *, replay_origin=None):
                return NS(
                    role="assistant",
                    id=completion.id,
                    completion_text=completion.choices[0].message.content,
                    tools_call_name=[],
                    tools_call_args=[],
                    tools_call_ids=[],
                    raw_completion=completion,
                    is_chunk=False,
                )

        async def _verify_role(*_args, **_kwargs):
            return None

        native = _ImageOpenAIProvider()
        provider = AstrBotTextProvider(
            StubContext(native),
            bridge=NS(verify_role=_verify_role),
            binding=ProviderBinding("model.text", "oai-img", "4.30.5", "generation-1"),
            provider_id="oai-img",
            version="4.30.5",
            provider_type=(_ImageOpenAIProvider,),
            function_tool_type=lambda **kw: NS(**kw),
            tool_set_type=lambda tools: NS(tools=tools),
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=2048,
            streaming=False,
        )
        result = await provider.generate(self._make_envelope(with_image=True))
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(materialize_result), 1)


if __name__ == "__main__":
    unittest.main()
