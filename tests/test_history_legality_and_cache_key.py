"""Focused tests for cross-provider history legality sanitization and background prompt cache keys."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

from companion_v2.model_gateway.history_legality import (
    EMPTY_CONTENT_PLACEHOLDER,
    sanitize_cross_provider_history,
)


class CrossProviderHistoryLegalityTests(unittest.TestCase):
    def test_relocates_interleaved_turn_continuation_and_merges_assistants(self) -> None:
        messages = [
            {"role": "user", "content": "帮我看下这几张图"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "call_1", "type": "function", "function": {"name": "inspect_history_image", "arguments": "{}"}},
                    {"id": "call_2", "type": "function", "function": {"name": "inspect_history_image", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "ok 1"},
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}}], "_turn_continuation": True},
            {"role": "tool", "tool_call_id": "call_2", "content": "ok 2"},
            {"role": "assistant", "content": "第一句"},
            {"role": "assistant", "content": "第二句"},
            {"role": "assistant", "content": None},
            {"role": "user", "content": "谢谢"},
        ]
        original_snapshot = json.loads(json.dumps(messages))
        sanitized, report = sanitize_cross_provider_history(messages)

        # Original list must NOT be mutated (copy-on-write invariant).
        self.assertEqual(messages, original_snapshot)
        self.assertTrue(report.changed)
        self.assertEqual(report.reordered_continuations, 1)
        self.assertEqual(report.merged_consecutive_assistants, 2)
        self.assertEqual(report.sanitized_empty_contents, 0)

        roles = [m["role"] for m in sanitized]
        self.assertEqual(roles, ["user", "assistant", "tool", "tool", "user", "assistant", "user"])
        self.assertEqual([sanitized[2]["tool_call_id"], sanitized[3]["tool_call_id"]], ["call_1", "call_2"])
        self.assertTrue(sanitized[4].get("_turn_continuation"))
        self.assertEqual(sanitized[5]["content"], "第一句\n\n第二句")
        self.assertNotIn(EMPTY_CONTENT_PLACEHOLDER, sanitized[5]["content"])

    def test_strips_malformed_tool_calls_and_fills_missing_results(self) -> None:
        messages = [
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "", "type": "function", "function": {"name": "bad"}},
                    {"id": "c1", "type": "function", "function": {"name": "good_tool", "arguments": "{}"}},
                ],
            },
            {"role": "user", "content": "next"},
        ]
        sanitized, report = sanitize_cross_provider_history(messages)
        self.assertEqual(report.stripped_malformed_tool_calls, 1)
        self.assertEqual(report.filled_tool_results, 1)
        self.assertEqual([m["role"] for m in sanitized], ["user", "assistant", "tool", "user"])
        self.assertEqual(sanitized[2]["tool_call_id"], "c1")

    def test_empty_contents_use_non_whitespace_placeholder_safe_for_anthropic(self) -> None:
        # Standalone empty user/assistant turns must never become whitespace-only (" "),
        # which Anthropic Messages API rejects with HTTP 400.
        messages = [
            {"role": "user", "content": "   \n\t  "},
            {"role": "assistant", "content": ""},
            {"role": "user", "content": "还在吗"},
            {"role": "assistant", "content": None},
            {"role": "assistant", "content": "在的  \n"},
            {"role": "user", "content": "好"},
            {"role": "assistant", "content": "   "},
            {"role": "assistant", "content": ""},
        ]
        sanitized, report = sanitize_cross_provider_history(messages)
        self.assertTrue(report.changed)
        self.assertEqual(
            [m["role"] for m in sanitized],
            ["user", "assistant", "user", "assistant", "user", "assistant"],
        )
        # Every sanitized non-tool message has non-whitespace content and zero trailing whitespace.
        for msg in sanitized:
            content = msg["content"]
            self.assertIsInstance(content, str)
            self.assertTrue(content.strip(), f"whitespace-only content breaks Anthropic: {content!r}")
            self.assertEqual(content, content.rstrip(), f"trailing whitespace breaks Anthropic: {content!r}")
        self.assertEqual(sanitized[0]["content"], EMPTY_CONTENT_PLACEHOLDER)
        self.assertEqual(sanitized[1]["content"], EMPTY_CONTENT_PLACEHOLDER)
        # Leading empty assistant followed by real assistant drops synthetic placeholder cleanly.
        self.assertEqual(sanitized[3]["content"], "在的")
        # Consecutive all-empty assistants collapse to a single non-whitespace placeholder.
        self.assertEqual(sanitized[5]["content"], EMPTY_CONTENT_PLACEHOLDER)
        # Exactly 3 placeholders remain in final output (user[0], assistant[1], assistant[5]);
        # the leading empty assistant absorbed into "在的" emitted no final placeholder.
        self.assertEqual(report.sanitized_empty_contents, 3)

    def test_empty_tool_calls_list_marks_report_changed_and_strips_via_wire_projection(self) -> None:
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_wire_projection import project_wire_messages

        messages = [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "hello", "tool_calls": []},
        ]
        sanitized, report = sanitize_cross_provider_history(messages)
        self.assertTrue(report.changed)
        self.assertEqual(report.stripped_empty_tool_calls, 1)
        self.assertNotIn("tool_calls", sanitized[1])
        self.assertNotIn('"tool_calls"', json.dumps(sanitized[1]))

        # Wire projection must actually apply sanitized_working when tool_calls=[] is the sole defect!
        managed_event = SimpleNamespace(
            get_extra=lambda k, d=None: {"prepared": {"context": object()}} if k == CORE_REPLY_CONTEXT_EXTRA else d,
            unified_msg_origin="test:private:1",
        )
        projected, _stats = project_wire_messages(messages, event=managed_event, where="test_empty_tool_calls")
        self.assertNotIn("tool_calls", projected[1])

    def test_copy_message_preserves_pydantic_private_attributes(self) -> None:
        from companion_v2.model_gateway.history_legality import _copy_message

        class _FakePydanticMessage:
            def __init__(self, role: str, content: str, priv: dict[str, object]):
                self.role = role
                self.content = content
                self.__pydantic_private__ = dict(priv)

            def model_copy(self, *, update: dict[str, object]):
                return _FakePydanticMessage(
                    str(update.get("role", self.role)),
                    str(update.get("content", self.content)),
                    {},  # mimics Pydantic v2 dropping private attrs on model_copy
                )

        orig = _FakePydanticMessage("assistant", "", {"_turn_continuation": True, "marker": "keep"})
        copied = _copy_message(orig, content=EMPTY_CONTENT_PLACEHOLDER)
        self.assertEqual(copied.content, EMPTY_CONTENT_PLACEHOLDER)
        self.assertEqual(copied.__pydantic_private__, {"_turn_continuation": True, "marker": "keep"})

    def test_trailing_continuation_without_following_tool_not_counted_as_reordered_and_secondary_fields_preserved(self) -> None:
        # Continuation AFTER tool(c1) with no later tool(c2) in history did not move past any tool.
        messages = [
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "f1", "arguments": "{}"}},
                    {"id": "c2", "type": "function", "function": {"name": "f2", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "ok"},
            {"role": "user", "content": "cont", "_turn_continuation": True},
        ]
        _sanitized, report = sanitize_cross_provider_history(messages)
        self.assertEqual(report.reordered_continuations, 0)
        self.assertEqual(report.filled_tool_results, 1)

        # Merging consecutive assistants preserves non-conflicting secondary fields like reasoning_content.
        merged_msgs, m_report = sanitize_cross_provider_history([
            {"role": "user", "content": "q"},
            {"role": "assistant", "content": "part1"},
            {"role": "assistant", "content": "part2", "reasoning_content": "thought-2", "extra_meta": "keep"},
        ])
        self.assertEqual(m_report.merged_consecutive_assistants, 1)
        self.assertEqual(merged_msgs[1]["content"], "part1\n\npart2")
        self.assertEqual(merged_msgs[1].get("reasoning_content"), "thought-2")
        self.assertEqual(merged_msgs[1].get("extra_meta"), "keep")


class BackgroundPromptCacheKeyTests(unittest.TestCase):
    def test_background_prompt_cache_key_and_negative_cache(self) -> None:
        from companion_v2.adapters.astrbot.provider import (
            _background_prompt_cache_key,
            _mark_prompt_cache_key_unsupported,
            _prompt_cache_key_negatively_cached,
            _prompt_cache_key_unsupported,
        )

        role_ref = SimpleNamespace(key="role:demo_companion")
        bg_env = SimpleNamespace(
            original=SimpleNamespace(output_format="role_state", role_binding=SimpleNamespace(role=role_ref))
        )
        fg_env = SimpleNamespace(
            original=SimpleNamespace(output_format="conversation", role_binding=SimpleNamespace(role=role_ref))
        )

        key = _background_prompt_cache_key(bg_env)
        self.assertIsNotNone(key)
        self.assertTrue(key.startswith("pc-bg:"))
        self.assertEqual(key, _background_prompt_cache_key(bg_env))
        self.assertIsNone(_background_prompt_cache_key(fg_env))

        class _FakeBadReq(Exception):
            status_code = 400

        self.assertTrue(_prompt_cache_key_unsupported(_FakeBadReq("Unknown parameter: 'prompt_cache_key'")))
        # SDK TypeError naming prompt_cache_key MUST also trigger downgrade!
        self.assertTrue(
            _prompt_cache_key_unsupported(TypeError("create() got an unexpected keyword argument 'prompt_cache_key'"))
        )
        # Generic unknown-parameter errors for OTHER fields MUST NEVER match or poison prompt_cache_key cache!
        self.assertFalse(_prompt_cache_key_unsupported(_FakeBadReq("Unknown parameter: 'reasoning_effort'")))
        self.assertFalse(_prompt_cache_key_unsupported(_FakeBadReq("Extra inputs are not permitted: 'response_format'")))
        self.assertFalse(_prompt_cache_key_unsupported(TypeError("unexpected keyword argument 'reasoning_effort'")))
        self.assertFalse(_prompt_cache_key_negatively_cached("prov-x", "m-y"))
        _mark_prompt_cache_key_unsupported("prov-x", "m-y")
        self.assertTrue(_prompt_cache_key_negatively_cached("prov-x", "m-y"))


from tests.test_model_gateway import ModelFixture


class PromptCacheKeyDowngradeOrderTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    async def test_prompt_cache_key_downgrade_preserves_response_format_and_reasoning_keys(self) -> None:
        from dataclasses import replace
        from companion_v2.adapters.astrbot.provider import (
            AstrBotTextProvider,
            _PROMPT_CACHE_KEY_UNSUPPORTED,
        )
        from companion_v2.execution.models import ProviderBinding
        from companion_v2.model_gateway.models import ModelEnvelope
        from companion_v2.model_gateway.pricing import UsageTariff
        from tests.test_astrbot_gemini_provider import StubContext, _Bridge

        class _BadReq400(Exception):
            status_code = 400

        for idx, first_exc in enumerate((
            TypeError("create() got an unexpected keyword argument 'prompt_cache_key'"),
            _BadReq400("Unknown parameter: 'prompt_cache_key'"),
        )):
            with self.subTest(case=idx, exc=type(first_exc).__name__):
                _PROMPT_CACHE_KEY_UNSUPPORTED.clear()
                seen_payloads: list[dict] = []

                class _StubOpenAIProvider:
                    def __init__(self, pid: str):
                        self.provider_config = {
                            "id": pid,
                            "type": "openai_chat_completion",
                            "model": "o3-mini",
                        }
                        self.default_params = {"model": "o3-mini"}
                        self.client = SimpleNamespace(
                            chat=SimpleNamespace(completions=SimpleNamespace(create=None)),
                            max_retries=0,
                            with_options=lambda **_kw: self.client,
                        )
                        self.timeout = 30

                    def meta(self):
                        return SimpleNamespace(id=self.provider_config["id"], type="openai_chat_completion")

                    def get_model(self):
                        return "o3-mini"

                    async def _prepare_chat_payload(self, prompt=None, contexts=None, model=None, **_kw):
                        return {"model": model or "o3-mini", "messages": list(contexts or [])}, None

                    async def _parse_openai_completion(self, completion, offered):
                        return completion

                    async def _query(self, payload, tools, **kwargs):
                        seen_payloads.append(dict(payload))
                        if len(seen_payloads) == 1:
                            raise first_exc
                        comp = SimpleNamespace(
                            id="resp-1",
                            completion_text='{"ok": true}',
                            raw_completion=None,
                            tools_call_name=[],
                            tools_call_args=[],
                            tools_call_ids=[],
                            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                        )
                        return await self._parse_openai_completion(comp, tools)

                pid = f"openai-cache-order-{idx}"
                native = _StubOpenAIProvider(pid)
                provider = AstrBotTextProvider(
                    StubContext(native),
                    bridge=_Bridge(),
                    binding=ProviderBinding("model.text", pid, "4.29.1", "gen-1"),
                    provider_id=pid,
                    version="4.29.1",
                    provider_type=_StubOpenAIProvider,
                    function_tool_type=SimpleNamespace,
                    tool_set_type=SimpleNamespace,
                    tariff=UsageTariff(3, 1, 9),
                )
                self.assertEqual(provider.kind, "openai")
                self.assertTrue(provider.supports_response_format)
                # Verify predicates never misclassify prompt_cache_key errors.
                self.assertFalse(provider._response_format_unsupported(first_exc))
                self.assertFalse(provider._reasoning_param_unsupported(first_exc, ("reasoning_effort",)))

                request = replace(
                    self.request(),
                    output_format="memory_reflection",
                    response_format="json_object",
                )
                envelope = ModelEnvelope(
                    request,
                    "task prompt",
                    256,
                    "configuration",
                    before_dispatch=lambda: None,
                    reasoning_policy="low",
                )
                res = await provider.generate(envelope)
                self.assertEqual(res.status, "generated")
                self.assertEqual(len(seen_payloads), 2, "must succeed on first retry after stripping prompt_cache_key only")
                # First attempt had ALL three optional fields (including real SubjectRef prompt_cache_key!).
                self.assertIn("prompt_cache_key", seen_payloads[0])
                self.assertTrue(seen_payloads[0]["prompt_cache_key"].startswith("pc-bg:"))
                self.assertIn("response_format", seen_payloads[0])
                self.assertIn("reasoning_effort", seen_payloads[0])
                # Retry MUST strip ONLY prompt_cache_key while keeping response_format & reasoning_effort!
                self.assertNotIn("prompt_cache_key", seen_payloads[1])
                self.assertEqual(seen_payloads[1].get("response_format"), seen_payloads[0]["response_format"])
                self.assertEqual(seen_payloads[1].get("reasoning_effort"), seen_payloads[0]["reasoning_effort"])


if __name__ == "__main__":
    unittest.main()
