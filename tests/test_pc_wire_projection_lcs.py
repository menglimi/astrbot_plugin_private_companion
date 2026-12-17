"""Regression tests for read-only Wire-Projection (0 context.rebased), Reverse-Suffix LCS, and Zone C State-Fingerprint Delta."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot.core.agent.message import ImageURLPart, Message, TextPart, ThinkPart, ToolCall, dump_messages
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    _compact_private_reply_context,
    inject_core_reply_perception_context,
    inject_core_reply_perception_policy,
)
from astrbot_host.core_reply_tool_guard import mark_managed_turn
from astrbot_host.core_reply_wire_projection import (
    CORE_WIRE_PROJECTION_EXTRA,
    install_core_reply_wire_projection,
    project_wire_messages,
    restore_core_reply_wire_projection,
)
from astrbot_host.core_reply_zone_c_delta import (
    ZoneCStateFingerprintTracker,
    apply_zone_c_state_delta,
    compute_json_delta,
)
from astrbot_host.telegram_request import protect_telegram_messages, protect_telegram_request
from companion_v2.conversation.history_legality import MISSING_TOOL_RESULT_TEXT, tool_call_pairing_is_legal
from companion_v2.foundation.refs import ScopeKind


class _DummyTool(FunctionTool):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description=f"tool {name}",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        )

    async def call(self, context, **kwargs):
        return "{}"


class _FakeEvent:
    def __init__(self, umo: str = "qq:FriendMessage:u1"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _RecordingHistoryWriter:
    """Mirrors AstrBot 4.30 ConversationEventWriter.stage_history rebase detection."""

    def __init__(self, initial_history: list[dict]):
        self.closed = False
        self.current = copy.deepcopy(initial_history)
        self.events: list[tuple[str, str]] = []

    def stage_history(self, history: list[dict], *, origin: str = "unknown") -> None:
        normalized = copy.deepcopy(history)
        if normalized == self.current:
            return
        if len(normalized) >= len(self.current) and normalized[: len(self.current)] == self.current:
            self.events.append(("context.appended", origin))
        else:
            self.events.append(("context.rebased", origin))
        self.current = normalized


class _FakeRunner430:
    """Minimal AstrBot 4.30 ToolLoopAgentRunner surface for Wire-Projection tests."""

    def __init__(self, event, req, messages: list[Message]):
        self.req = req
        self.streaming = False
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.wire_snapshots: list[list[Message]] = []

    async def _recorded_responses(self, payload, *, contexts, streaming):
        self.last_payload = payload
        self.wire_snapshots.append(list(contexts))
        yield LLMResponse(role="assistant", completion_text="ok")


class _FakeRunner429:
    """Minimal older runner surface with _sanitize_contexts_for_provider only."""

    def __init__(self, event, req, messages: list[Message]):
        self.req = req
        self.run_context = NS(
            messages=messages,
            context=NS(
                event=event,
                _output_turn=NS(session=NS(_runner=self)),
            ),
        )
        self.sanitized_inputs: list[list[Message]] = []

    def _sanitize_contexts_for_provider(self, contexts):
        self.sanitized_inputs.append(list(contexts))
        return contexts


class WireProjectionZeroRebaseTests(unittest.IsolatedAsyncioTestCase):
    def test_signed_reasoning_only_trimmed_for_completed_chat_when_enabled(self):
        from astrbot_host.core_reply_wire_projection import _project_trim_reasoning
        from astrbot_host.core_reply_history_guard import _trim_assistant_reasoning

        think = {"type": "think", "encrypted": "xyz", "signature": "ab"}
        reply = {"role": "assistant", "content": [think, {"type": "text", "text": "ok"}]}
        tool = dict(reply, tool_calls=[{"id": "call"}])
        history = [reply, tool, {"role": "user", "content": "now"}, reply]
        self.assertEqual(_project_trim_reasoning(history)[1], 0)
        projected, count = _project_trim_reasoning(history, trim_signed=True)
        self.assertEqual(count, 1)
        self.assertEqual(projected[0]["content"], reply["content"][1:])
        self.assertEqual(projected[1:], history[1:])
        self.assertEqual(len(reply["content"]), 2)
        self.assertEqual(_trim_assistant_reasoning(reply, trim_signed=True)[1], 5)

    def test_wire_projection_trims_completed_tool_reasoning_and_keeps_current_tool_loop(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-history-think")
        old_call = ToolCall(
            id="call_old",
            function=ToolCall.FunctionBody(name="lookup", arguments="{}"),
        )
        current_call = ToolCall(
            id="call_current",
            function=ToolCall.FunctionBody(name="lookup", arguments="{}"),
        )
        tool_image = Message(
            role="user",
            content=[ImageURLPart(image_url=ImageURLPart.ImageURL(url="https://example.test/tool.png"))],
        )
        tool_image._turn_continuation = True
        messages = [
            Message(
                role="assistant",
                content=[ThinkPart(think="旧轮次大段推理" * 100), TextPart(text="已完成查询")],
                tool_calls=[old_call],
            ),
            Message(role="tool", tool_call_id="call_old", content="旧查询结果"),
            Message(role="user", content="当前问题"),
            Message(
                role="assistant",
                content=[ThinkPart(think="当前工具循环的推理"), TextPart(text="正在查询")],
                tool_calls=[current_call],
            ),
            Message(role="tool", tool_call_id="call_current", content="当前查询结果"),
            tool_image,
        ]
        before = copy.deepcopy(messages)
        request = NS(prompt="当前问题", func_tool=ToolSet(tools=[_DummyTool("lookup")]))

        projected, stats = project_wire_messages(messages, event=event, req=request)

        self.assertEqual(stats.reasoning_trimmed, 1)
        self.assertEqual(messages, before)
        self.assertEqual(projected[0].content, [TextPart(text="已完成查询")])
        self.assertEqual(projected[0].tool_calls, [old_call])
        self.assertEqual(projected[1].content, "旧查询结果")
        self.assertEqual(projected[2].content, "当前问题")
        self.assertEqual(projected[3].content[0].think, "当前工具循环的推理")
        self.assertEqual(projected[3].tool_calls, [current_call])
        self.assertEqual(projected[4].content, "当前查询结果")
        self.assertIs(projected[5], tool_image)
        self.assertTrue(tool_call_pairing_is_legal(projected))

    def test_disabled_reasoning_trim_preserves_history_but_still_repairs_tool_pairs(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-keep-history-think")
        old_thought = ThinkPart(think="此前的推理")
        old_call = ToolCall(
            id="call_old",
            function=ToolCall.FunctionBody(name="lookup", arguments="{}"),
        )
        messages = [
            Message(role="assistant", content=[old_thought], tool_calls=[old_call]),
            Message(role="user", content="当前问题"),
        ]
        request = NS(prompt="当前问题", func_tool=ToolSet(tools=[_DummyTool("lookup")]))
        projected, stats = project_wire_messages(
            messages, event=event, req=request, trim_historical_reasoning=False,
        )
        self.assertEqual(stats.reasoning_trimmed, 0)
        self.assertEqual(projected[0].content, [old_thought])
        self.assertTrue(tool_call_pairing_is_legal(projected))
        self.assertEqual(len(messages), 2)

    async def test_managed_turn_projects_all_repairs_with_zero_context_rebased(self):
        from astrbot.core.astr_agent_runtime.history import ConversationHistoryObserver

        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-wire-1")
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"event_ref": "ev-wire-1", "turn_id": "turn-1"}})

        undeclared_call = ToolCall(
            id="call_undeclared",
            function=ToolCall.FunctionBody(name="companion_v2_group_participation_choose", arguments="{}"),
        )
        unanswered_call = ToolCall(
            id="call_unanswered",
            function=ToolCall.FunctionBody(name="web_search", arguments='{"q":"weather"}'),
        )
        replayed_think = (
            "first thought\n"
            "<system_reminder>r1</system_reminder>th中文重演1\n"
            "<system_reminder>r2</system_reminder>th中文重演2"
        )
        nested_pc_instr = "<pc_tts><pc_instr>语气轻一点。</pc_instr>晚安啦。</pc_tts>"

        raw_messages = [
            Message(role="system", content="稳定系统提示词"),
            Message(role="user", content="帮我看看"),
            # Undeclared companion tool call + its matching tool result
            Message(role="assistant", content=None, tool_calls=[undeclared_call]),
            Message(role="tool", tool_call_id="call_undeclared", content="skip"),
            # Unanswered valid tool call (missing tool result) + isolated stray tool result
            Message(role="assistant", content=None, tool_calls=[unanswered_call]),
            Message(role="tool", tool_call_id="call_stray_orphan", content="orphan"),
            # Replayed reasoning + nested Breeze <pc_instr>
            Message(
                role="assistant",
                content=[
                    ThinkPart(think=replayed_think),
                    TextPart(text=nested_pc_instr),
                ],
            ),
            Message(role="user", content="现在呢？"),
        ]
        initial_contexts = dump_messages(raw_messages[1:], include_temporary=True)
        req = ProviderRequest(
            prompt="现在呢？",
            contexts=copy.deepcopy(initial_contexts),
            conversation=NS(cid="conv-wire-1"),
            func_tool=ToolSet(tools=[_DummyTool("web_search")]),
        )

        writer = _RecordingHistoryWriter(initial_contexts)
        observer = ConversationHistoryObserver(writer, request=req)

        # Simulate AstrBot 4.30 request hook stage (canonicalize tools only; no contexts mutation).
        observer("unknown")
        from astrbot_host.core_reply_history_guard import canonicalize_request_tools
        canonicalize_request_tools(req)
        observer("plugin")
        self.assertEqual(req.contexts, initial_contexts)

        # Simulate AstrBot 4.30 runner creation + on_agent_begin + observer check.
        runner = _FakeRunner430(event, req, raw_messages)
        observer.runtime_context = runner.run_context
        snapshot_before_begin = dump_messages(runner.run_context.messages[1:], include_temporary=True)

        installed = install_core_reply_wire_projection(event, runner.run_context)
        self.assertTrue(installed)
        observer("plugin")

        # Execute outbound provider call through wrapped _recorded_responses.
        payload = {"func_tool": req.func_tool}
        responses = []
        async for resp in runner._recorded_responses(payload, contexts=runner.run_context.messages, streaming=False):
            responses.append(resp)
        self.assertEqual(len(responses), 1)

        # Restore on agent done and observe final state.
        restore_core_reply_wire_projection(event, runner.run_context)
        observer("plugin")

        # 1. ZERO context.rebased(origin="plugin") events!
        rebased = [ev for ev in writer.events if ev[0] == "context.rebased"]
        self.assertEqual(rebased, [], f"Unexpected rebase events: {writer.events}")

        # 2. run_context.messages and every Message object inside stay 100% unmutated!
        snapshot_after_done = dump_messages(runner.run_context.messages[1:], include_temporary=True)
        self.assertEqual(snapshot_after_done, snapshot_before_begin)
        self.assertEqual(runner.run_context.messages[6].content[1].text, nested_pc_instr)
        self.assertEqual(runner.run_context.messages[6].content[0].think, replayed_think)

        # 3. Outbound wire payload received all repairs cleanly!
        self.assertEqual(len(runner.wire_snapshots), 1)
        wire = runner.wire_snapshots[0]
        self.assertTrue(tool_call_pairing_is_legal(wire))
        # Undeclared companion_v2_* call and its result were stripped on wire only.
        wire_dump = json.dumps(dump_messages(wire, include_temporary=True), ensure_ascii=False)
        self.assertNotIn("companion_v2_group_participation_choose", wire_dump)
        self.assertNotIn("call_stray_orphan", wire_dump)
        # Missing tool result for web_search was synthesized on wire.
        self.assertIn(MISSING_TOOL_RESULT_TEXT, wire_dump)
        # Historical reasoning is omitted and <pc_instr> moved ahead of <pc_tts>.
        assistant_wire = [m for m in wire if m.role == "assistant" and isinstance(m.content, list)][0]
        self.assertFalse(any(part.type == "think" for part in assistant_wire.content))
        self.assertEqual(
            assistant_wire.content[0].text,
            "<pc_instr>语气轻一点。</pc_instr>\n<pc_tts>晚安啦。</pc_tts>",
        )

    def test_unmanaged_turn_drops_orphan_tool_batch_on_wire_without_mutating_input(self):
        event = _FakeEvent()  # Not marked managed
        messages = [
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": "let me check",
                "tool_calls": [{"id": "orphan_1", "type": "function", "function": {"name": "calc", "arguments": "{}"}}],
            },
            {"role": "user", "content": "hello?"},
        ]
        before = copy.deepcopy(messages)
        projected, stats = project_wire_messages(messages, event=event)
        self.assertEqual(messages, before)
        self.assertEqual(stats.orphan_batches_removed, 1)
        self.assertNotIn("tool_calls", projected[1])
        self.assertEqual(projected[1]["content"], "let me check")

    def test_astrbot_429_sanitize_contexts_fallback_projects_without_mutation(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-429")
        call = ToolCall(id="c1", function=ToolCall.FunctionBody(name="lookup", arguments="{}"))
        msgs = [
            Message(role="system", content="sys"),
            Message(role="assistant", content=None, tool_calls=[call]),
            Message(role="user", content="next"),
        ]
        req = NS(func_tool=ToolSet(tools=[_DummyTool("lookup")]))
        runner = _FakeRunner429(event, req, msgs)
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        out = runner._sanitize_contexts_for_provider(runner.run_context.messages)
        self.assertTrue(tool_call_pairing_is_legal(out))
        self.assertEqual(len(runner.run_context.messages), 3)
        self.assertEqual(len(out), 4)
        restore_core_reply_wire_projection(event, runner.run_context)
        self.assertIsNone(event.get_extra(CORE_WIRE_PROJECTION_EXTRA))

    async def test_model_perception_tracks_actual_attempt_without_changing_history(self):
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial

        event = _FakeEvent()
        turn = {"perception_options": (True, True, True), "zone_c_format": "scene",
                "context": NS(scope=NS(platform="qq")),
                "perception_context": '{"current_local_time":{"local_time":"20:00"}}'}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": turn})
        req = ProviderRequest(prompt="那现在呢？", model="selected-model")
        await inject_core_reply_perception_context(event, req)
        provider = object.__new__(ProviderOpenAIOfficial)
        provider.provider_config = {"id": "private-route", "modalities": ["text", "image"]}
        provider.model_name = "provider-default"
        provider.client = NS(base_url=NS(host="example.test"))
        assembled = await provider.assemble_context(req.prompt, extra_user_content_parts=req.extra_user_content_parts)
        messages = [Message(role="system", content="人格"), Message.model_validate(assembled)]
        before = dump_messages(messages, include_temporary=True)
        runner = _FakeRunner430(event, req, messages)
        runner.provider = provider
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)

        async def send(payload):
            async for _ in runner._recorded_responses(payload, contexts=messages, streaming=False):
                pass
            return runner.wire_snapshots[-1]

        first = await send({"model": req.model})
        payload, _ = await provider._prepare_chat_payload(None, contexts=first, model=req.model)
        body = json.dumps(payload["messages"], ensure_ascii=False)
        self.assertIn("<companion_scene>", body)
        self.assertEqual(body.count("selected-model"), 1)
        self.assertIn("image", body)
        self.assertIn("平台为 qq", body)
        self.assertNotIn("private-route", body)
        self.assertNotIn("provider-default", body)
        self.assertNotIn("tts_route", body)
        self.assertTrue(first[-1].content[-1]._no_save)

        runner.provider = NS(get_model=lambda: "fallback-model", provider_config={"modalities": ["audio"]})
        fallback = await send({})
        self.assertIn("fallback-model", fallback[-1].content[-1].text)
        self.assertIn("audio", fallback[-1].content[-1].text)
        self.assertNotIn("selected-model", fallback[-1].content[-1].text)
        self.assertEqual(dump_messages(messages, include_temporary=True), before)
        self.assertEqual(dump_messages(fallback), dump_messages(messages))

    async def test_model_hint_is_a_temporary_extra_even_after_provider_serialization(self):
        event = _FakeEvent()
        turn = {"perception_options": (False, True, False)}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": turn})
        extra = TextPart(text="前置提示").mark_as_temp()
        runner = _FakeRunner430(event, ProviderRequest(prompt="原文"), [])
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)

        for as_dict in (True, False):
            for multipart in (True, False):
                with self.subTest(as_dict=as_dict, multipart=multipart):
                    content = [TextPart(text="原文"), extra] if multipart else "原文"
                    user = Message(role="user", content=content)
                    messages = [user.model_dump() if as_dict else user]
                    original = copy.deepcopy(messages)
                    extras = [extra] if multipart else []
                    payload = {"model": "chat-model", "extra_user_content_parts": extras}
                    for _ in range(2):
                        async for _response in runner._recorded_responses(payload, contexts=messages, streaming=False):
                            pass
                        outbound = runner.last_payload["extra_user_content_parts"]
                        self.assertEqual(outbound[:-1], extras)
                        hint = outbound[-1]
                        self.assertTrue(hint._no_save)
                        self.assertIn("chat-model", hint.text)
                        wire = runner.wire_snapshots[-1][0]
                        parts = (wire if as_dict else wire.model_dump())["content"]
                        self.assertEqual(parts[0], {"type": "text", "text": "原文"})
                        self.assertEqual(parts[1:], [part.model_dump() for part in outbound])
                        self.assertNotIn("_no_save", parts[-1])
                    self.assertEqual(messages, original)
                    self.assertEqual(payload["extra_user_content_parts"], [extra] if multipart else [])

    def test_model_perception_switches_are_independent_on_legacy_runner(self):
        event = _FakeEvent()
        prepared = {"channel": "group", "context": NS(scope=NS(platform="qq"))}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        messages = [{"role": "user", "content": "你能看图片吗？"}]
        runner = _FakeRunner429(event, NS(model=None), messages)
        runner.provider = NS(provider_config={"model_config": {"model": "nested-model"},
                                              "modalities": ["text", "image"]})
        self.assertTrue(install_core_reply_wire_projection(event, runner.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, runner.run_context)
        for platform, route, modalities in (
            (False, False, False), (True, False, False), (False, True, False), (False, False, True),
            (True, True, False), (True, False, True), (False, True, True), (True, True, True),
        ):
            with self.subTest(platform=platform, route=route, modalities=modalities):
                prepared["perception_options"] = (platform, route, modalities)
                wire = runner._sanitize_contexts_for_provider(messages)
                self.assertEqual("nested-model" in wire[0]["content"], route)
                self.assertEqual("image" in wire[0]["content"], modalities)
                self.assertEqual("平台为 qq" in wire[0]["content"], platform)
                self.assertEqual(messages[0]["content"], "你能看图片吗？")
        prepared["perception_options"] = (False, False, False)
        runner.provider = NS(provider_config={"id": "private-provider"})
        self.assertEqual(runner._sanitize_contexts_for_provider(messages), messages)

    async def test_projection_forwards_native_runner_options(self):
        messages = [Message(role="user", content="本轮")]
        request = NS(func_tool=ToolSet(tools=[]))
        provider = object()

        class RecordingRunner(_FakeRunner430):
            async def _recorded_responses(self, payload, *, contexts, streaming, provider):
                self.options = (streaming, provider)
                self.wire_snapshots.append(list(contexts))
                yield LLMResponse(role="assistant", completion_text="ok")

        class SanitizingRunner(_FakeRunner429):
            def _sanitize_contexts_for_provider(self, contexts, model, *, provider):
                self.options = (model, provider)
                return super()._sanitize_contexts_for_provider(contexts)

        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-projection-options")
        recording = RecordingRunner(event, request, messages)
        self.assertTrue(install_core_reply_wire_projection(event, recording.run_context))
        self.addCleanup(restore_core_reply_wire_projection, event, recording.run_context)
        responses = [
            response async for response in recording._recorded_responses(
                {"func_tool": request.func_tool}, contexts=messages, streaming=True, provider=provider,
            )
        ]
        self.assertEqual(len(responses), 1)
        self.assertEqual(recording.options, (True, provider))
        self.assertEqual(recording.wire_snapshots, [messages])

        old_event = _FakeEvent()
        mark_managed_turn(old_event, channel="private", event_ref="ev-sanitizer-options")
        sanitizing = SanitizingRunner(old_event, request, messages)
        self.assertTrue(install_core_reply_wire_projection(old_event, sanitizing.run_context))
        self.addCleanup(restore_core_reply_wire_projection, old_event, sanitizing.run_context)
        self.assertEqual(sanitizing._sanitize_contexts_for_provider(messages, "m1", provider=provider), messages)
        self.assertEqual(sanitizing.options, ("m1", provider))

    def test_telegram_clean_history_avoids_copy_or_reassignment(self):
        token = "123456:SECRET_TG_TOKEN"
        event = NS(bot=NS(token=token), platform_meta=NS(name="telegram"))
        # Patch private_token lookup cleanly via direct cleaner/request path.
        contexts = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "world"}]
        req = NS(prompt="hi", system_prompt="sys", contexts=contexts, extra_user_content_parts=[], image_urls=[], audio_urls=[])
        from unittest.mock import patch
        with patch("astrbot_host.telegram_request.private_token", return_value=token):
            protect_telegram_request(event, req)
            self.assertIs(req.contexts, contexts)
            msgs = [Message(role="user", content="hello")]
            run_ctx = NS(messages=msgs)
            protect_telegram_messages(event, run_ctx)
            self.assertIs(run_ctx.messages, msgs)


class ReverseSuffixLCSAlignmentTests(unittest.TestCase):
    def test_long_host_history_with_repeated_short_utterances_has_zero_double_injection(self):
        # Simulate a 200-message host history full of repeated "嗯", "好啊", "哈哈".
        host_contexts = []
        for idx in range(90):
            host_contexts.append({"role": "user", "content": "嗯" if idx % 3 == 0 else ("哈哈" if idx % 3 == 1 else f"早期话题{idx}")})
            host_contexts.append({"role": "assistant", "content": "好啊" if idx % 2 == 0 else f"早期回复{idx}"})

        # Last 20 messages shared with private_reply_context.before_input (packed with repeated short phrases).
        recent_pairs = [
            ("user", "嗯"),
            ("assistant", "好啊"),
            ("user", "哈哈"),
            ("assistant", "今天真顺利"),
            ("user", "嗯"),
            ("assistant", "好啊"),
            ("user", "待会儿吃啥"),
            ("assistant", "面条吧"),
            ("user", "好啊"),
            ("assistant", "嗯"),
            ("user", "哈哈"),
            ("assistant", "好啊"),
            ("user", "嗯"),
            ("assistant", "走吧"),
        ]
        before_input = []
        base_dt = datetime(2026, 12, 7, 23, 59, 58, 123456, tzinfo=timezone.utc)
        for idx, (speaker, text) in enumerate(recent_pairs):
            host_contexts.append({"role": speaker, "content": text})
            before_input.append({
                "speaker": speaker,
                "text": text,
                "at": (base_dt + timedelta(seconds=idx * 5)).isoformat(),
                "turn_id": f"raw-turn-{idx}",
            })

        context = {
            "before_input": before_input,
            "after_input": [],
            "last_sent_reply_turn_id": "raw-turn-13",
        }
        compacted = _compact_private_reply_context(context, NS(contexts=host_contexts, prompt="出发"))

        self.assertEqual(len(compacted["before_input"]), 2)
        for entry in compacted["before_input"]:
            self.assertTrue(entry.get("text_in_host_history"), f"Double-injected entry: {entry}")
            self.assertNotIn("text", entry)

        anchors = compacted["earlier_host_history"]
        self.assertEqual(len(anchors), len(recent_pairs) - 2)
        self.assertEqual(anchors[0], "turn_1@2026-12-07T23:59:58.123456+00:00(user)")
        self.assertEqual(anchors[1], "turn_2@2026-12-08T00:00:03.123456+00:00(assistant)")
        self.assertEqual(compacted["last_sent_reply_turn_id"], compacted["before_input"][-1]["turn_id"])
        old_rows = [
            {"speaker": item["speaker"], "at": item["at"], "turn_id": f"turn_{i}",
             "text_in_host_history": True}
            for i, item in enumerate(before_input, 1)
        ]
        full_json_len = len(json.dumps({"before_input": old_rows}, separators=(",", ":")))
        compact_json_len = len(json.dumps({
            "before_input": compacted["before_input"], "earlier_host_history": anchors,
        }, separators=(",", ":")))
        self.assertLess(compact_json_len, full_json_len * 0.65)

    def test_older_history_compaction_stops_at_distinct_evidence(self):
        base = datetime(2026, 12, 7, 11, 0, tzinfo=timezone.utc)
        original = [
            {"speaker": "user", "text": "上一段话题", "turn_id": "old",
             "at": base.isoformat()},
            {"speaker": "assistant", "text": "确认消息", "turn_id": "receipt",
             "at": (base + timedelta(seconds=1)).isoformat(), "sent_ref": "sent_1",
             "part": {"sequence": 1, "part_count": 1}, "recipient_read": "unknown"},
            {"speaker": "assistant", "text": "历史漏掉的转达", "turn_id": "missing",
             "at": (base + timedelta(seconds=2)).isoformat()},
            {"speaker": "user", "text": "上一条问题", "turn_id": "previous",
             "at": (base + timedelta(seconds=3)).isoformat()},
            {"speaker": "assistant", "text": "上一条回复", "turn_id": "previous",
             "at": (base + timedelta(seconds=4)).isoformat()},
        ]
        context = {"before_input": original, "after_input": [],
                   "current_inputs": [{"text": "继续", "received_at": (base + timedelta(seconds=5)).isoformat()}],
                   "last_sent_reply_turn_id": "previous"}
        history = [{"role": item["speaker"], "content": item["text"]}
                   for item in original if item["turn_id"] != "missing"]
        previous_context = copy.deepcopy(context)
        previous_history = copy.deepcopy(history)

        compacted = _compact_private_reply_context(context, NS(contexts=history, prompt="继续"))

        self.assertEqual(len(compacted["earlier_host_history"]), 1)
        receipt, missing, user, reply = compacted["before_input"]
        self.assertEqual(receipt["sent_ref"], "sent_1")
        self.assertEqual(receipt["recipient_read"], "unknown")
        self.assertEqual(receipt["part"], {"sequence": 1, "part_count": 1})
        self.assertEqual(missing["text"], "历史漏掉的转达")
        self.assertEqual(user["turn_id"], reply["turn_id"])
        self.assertEqual(compacted["current_inputs"][0]["text"], "继续")
        self.assertEqual(context, previous_context)
        self.assertEqual(history, previous_history)

        history[0]["content"] = "上一段 话题"
        original[0]["text"] = "上一段   话题"
        normalized_only = _compact_private_reply_context(context, NS(contexts=history, prompt="继续"))
        self.assertTrue(normalized_only["before_input"][0]["text_in_host_history"])
        self.assertNotIn("earlier_host_history", normalized_only)

    def test_ambiguous_many_to_fewer_truncation_preserves_text_safely(self):
        context = {
            "before_input": [
                {"speaker": "assistant", "text": "好啊", "at": "t1", "turn_id": "a"},
                {"speaker": "assistant", "text": "好啊", "at": "t2", "turn_id": "b"},
            ],
            "after_input": [],
            "last_sent_reply_turn_id": "b",
        }
        # Only 1 "好啊" in host -> genuinely ambiguous which turn was truncated -> keep both texts.
        partial = _compact_private_reply_context(context, NS(contexts=[{"role": "assistant", "content": "好啊"}]))
        self.assertEqual([item["text"] for item in partial["before_input"]], ["好啊", "好啊"])

    def test_unmatched_trailing_turn_keeps_text_while_prefix_matches(self):
        host = [
            {"role": "user", "content": "嗯"},
            {"role": "user", "content": "聊点别的"},
            {"role": "user", "content": "嗯"},
            {"role": "assistant", "content": "好"},
        ]
        context = {
            "before_input": [
                {"speaker": "user", "text": "聊点别的", "at": "t1", "turn_id": "1"},
                {"speaker": "user", "text": "嗯", "at": "t2", "turn_id": "2"},
                {"speaker": "assistant", "text": "好", "at": "t3", "turn_id": "3"},
                {"speaker": "assistant", "text": "跨窗口补充", "at": "t4", "turn_id": "4"},
            ],
            "after_input": [],
            "last_sent_reply_turn_id": "4",
        }
        compacted = _compact_private_reply_context(context, NS(contexts=host))
        self.assertTrue(all(item.get("text_in_host_history") for item in compacted["before_input"][:3]))
        self.assertEqual(compacted["before_input"][3]["text"], "跨窗口补充")


class ZoneCStateFingerprintDeltaTests(unittest.IsolatedAsyncioTestCase):
    def _sample_details(self, *, mood: str = "平静放松", energy: int = 82, extra_section: dict | None = None,
                        drop_life: bool = False, minute: int = 0) -> dict:
        sections = [
            {
                "title": "角色当前状态",
                "instruction": "下面是角色此刻延续下来的身心感受与状态，让它作为持续的人物体验自然影响说话节奏与语气，不要机械报数。",
                "materials": [
                    {
                        "kind": "role_state",
                        "content": {
                            "captured_at": f"2026-12-07T11:{minute:02d}:00+08:00",
                            "values": {"mood": mood, "energy": energy, "focus": "专注", "hunger": "刚吃过午饭"},
                            "narrative": "刚泡好一杯热乌龙茶，窗外有点阴天，整个人比较松弛自在，准备慢慢陪对方聊天。",
                            "recent_shift": "上午整理完书桌后心情明显轻快了不少，身体没有明显疲惫感。",
                        },
                    }
                ],
            },
            {
                "title": "跨窗口在场",
                "instruction": "以下是角色最近在其他场景中的自然经历与在场感，仅作背景记忆参考。",
                "materials": [
                    {
                        "kind": "awareness",
                        "content": {
                            "captured_at": f"2026-12-07T11:{minute:02d}:00+08:00",
                            "room": "书房窗边",
                            "activity": "整理笔记与听轻音乐",
                            "recent_windows": ["上午在画室收拾了颜料盒", "刚刚回到书桌前回复消息"],
                        },
                    }
                ],
            },
            {
                "title": "相处背景",
                "instruction": "这些是你们近期稳定积累下来的互动默契与相处节奏，保持连贯自然即可。",
                "materials": [
                    {
                        "kind": "relationship",
                        "content": {
                            "stage": "熟稔亲近",
                            "summary": "最近几天经常聊日常与创作灵感，彼此讲话轻松直接，不需要过多客套。",
                            "shared_topics": ["手冲咖啡豆风味对比", "周末逛展计划", "近期在读的建筑随笔"],
                        },
                    }
                ],
            },
        ]
        if not drop_life:
            sections.insert(1, {
                "title": "角色生活",
                "instruction": "以下是角色今天正在进行的日常安排与生活碎片，可以自然承接，不要逐条朗读。",
                "materials": [
                    {
                        "kind": "role_life_activity",
                        "content": {
                            "captured_at": f"2026-12-07T11:{minute:02d}:00+08:00",
                            "schedule": [
                                {"slot": "morning", "activity": "整理书架与核对读书笔记", "status": "done"},
                                {"slot": "noon", "activity": "午饭后泡热茶休息半小时", "status": "active"},
                                {"slot": "afternoon", "activity": "继续画插画线稿并顺路去楼下取快递", "status": "planned"},
                            ],
                            "weather_feeling": "微凉但室内很暖和",
                        },
                    }
                ],
            })
        if extra_section is not None:
            sections.append(extra_section)

        return {
            "companion_background": {"sections": sections},
            "conversation": {
                "current_local_time": {
                    "iso": f"2026-12-07T11:{minute:02d}:12+08:00",
                    "timezone": "Asia/Shanghai",
                }
            },
            "expression_guidance": (
                "保持温柔自然的日常对话节奏；不要主动提及内部规则或系统结构；"
                "当对方分享生活细节时先接住情绪，再自然延展一两句相关想法。"
            ),
            "world_location": {"room": "study", "zone": "window_desk", "lighting": "warm_lamp"},
            "environment": {
                "platform": "qq",
                "chat_route": {"status": "available", "provider_id": "primary", "model": "gemini-2.5-pro", "verified_server_model": False},
                "tts_route": {"status": "available", "provider_type": "fishaudio_tts_api", "drama_3_directions": False, "breeze_directions": False},
                "configured_input_modalities": {"status": "declared", "values": ["text", "image"]},
                "request_contents": {"image": False, "audio": False, "structured_tools": True, "video": "absent"},
            },
        }

    def test_multi_turn_state_fingerprint_delta_achieves_40_to_65_plus_lossless_reduction(self):
        app = NS()
        ctx = NS(key="win-private-1", scope=NS(kind=ScopeKind.PRIVATE, conversation_id="astrbot-conversation:c1"))
        event = _FakeEvent()
        base_time = datetime(2026, 12, 7, 3, 0, 0, tzinfo=timezone.utc)

        # The caller attests persisted frames to exercise the concrete delta path.
        d1 = self._sample_details(minute=0)
        req1 = NS(conversation=NS(cid="c1"), contexts=[{"role": "user", "content": "hi"}])
        out1, m1 = apply_zone_c_state_delta(
            d1, event=event, request=req1,
            prepared={"context": ctx, "turn_id": "t1"}, application=app, persisted_in_history=True, now=base_time,
        )
        self.assertEqual(m1["mode"], "keyframe")
        self.assertEqual(out1, d1)

        # Idempotent re-call on Turn 1 must stay full I-Frame.
        out1_repeat, m1_repeat = apply_zone_c_state_delta(
            d1, event=event, request=req1,
            prepared={"context": ctx, "turn_id": "t1"}, application=app, persisted_in_history=True, now=base_time,
        )
        self.assertEqual(m1_repeat["mode"], "keyframe_repeat")
        self.assertEqual(out1_repeat, d1)

        # Turn 2 (P-Frame, unchanged state, only captured_at minute ticked): >= 50% char/token reduction!
        d2 = self._sample_details(minute=2)
        req2 = NS(conversation=NS(cid="c1"), contexts=[{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}, {"role": "user", "content": "在干嘛"}])
        out2, m2 = apply_zone_c_state_delta(
            d2, event=event, request=req2,
            prepared={"context": ctx, "turn_id": "t2"}, application=app, persisted_in_history=True, now=base_time + timedelta(minutes=2),
        )
        self.assertEqual(m2["mode"], "delta")
        self.assertGreaterEqual(m2["reduction_pct"], 50.0, f"Expected >=50% reduction, got {m2}")
        self.assertIn("state_unchanged", out2)
        self.assertNotIn("expression_guidance", out2)
        self.assertNotIn("world_location", out2)
        # Per-turn fields must survive verbatim.
        self.assertEqual(out2["conversation"], d2["conversation"])
        self.assertEqual(out2["environment"]["request_contents"], d2["environment"]["request_contents"])
        # Compact scalar anchor preserves direct live cues.
        role_ref = out2["state_unchanged"]["refs"]["角色当前状态"]
        self.assertEqual(role_ref.get("mood"), "平静放松")
        self.assertEqual(role_ref.get("energy"), 82)
        self.assertEqual(out2["state_unchanged"]["refs"]["world_location"].get("room"), "study")

        # Turn 3 (1 field changed: mood -> "开心期待", everything else unchanged): delta emits new mood + >= 45% savings.
        d3 = self._sample_details(mood="开心期待", minute=4)
        req3 = NS(conversation=NS(cid="c1"), contexts=req2.contexts + [{"role": "assistant", "content": "喝茶呢"}])
        out3, m3 = apply_zone_c_state_delta(
            d3, event=event, request=req3,
            prepared={"context": ctx, "turn_id": "t3"}, application=app, persisted_in_history=True, now=base_time + timedelta(minutes=4),
        )
        self.assertEqual(m3["mode"], "delta")
        self.assertGreaterEqual(m3["reduction_pct"], 45.0, f"Expected >=45% reduction on partial diff, got {m3}")
        dumped3 = json.dumps(out3, ensure_ascii=False)
        self.assertIn("开心期待", dumped3)

        # Turn 4 (new mid-day section appears): emitted in full with zero information loss.
        new_sec = {"title": "表达习惯参考", "materials": [{"kind": "expression", "content": {"rule": "少用感叹号"}}]}
        d4 = self._sample_details(minute=6, extra_section=new_sec)
        req4 = NS(conversation=NS(cid="c1"), contexts=req3.contexts + [{"role": "user", "content": "嗯"}])
        out4, m4 = apply_zone_c_state_delta(
            d4, event=event, request=req4,
            prepared={"context": ctx, "turn_id": "t4"}, application=app, persisted_in_history=True, now=base_time + timedelta(minutes=6),
        )
        self.assertEqual(m4["mode"], "delta")
        self.assertIn("少用感叹号", json.dumps(out4, ensure_ascii=False))

        # Turn 5 (section removed): reported explicitly in state_removed_since_baseline.
        d5 = self._sample_details(minute=8, drop_life=True)
        req5 = NS(conversation=NS(cid="c1"), contexts=req4.contexts + [{"role": "assistant", "content": "好"}])
        out5, m5 = apply_zone_c_state_delta(
            d5, event=event, request=req5,
            prepared={"context": ctx, "turn_id": "t5"}, application=app, persisted_in_history=True, now=base_time + timedelta(minutes=8),
        )
        self.assertIn("角色生活", out5.get("state_removed_since_baseline", []))

        # Turn 6 (session reset / history shrunk): forces fresh full I-Frame immediately.
        d6 = self._sample_details(minute=10)
        req6 = NS(conversation=NS(cid="c1"), contexts=[])  # shrunk history!
        out6, m6 = apply_zone_c_state_delta(
            d6, event=event, request=req6,
            prepared={"context": ctx, "turn_id": "t6"}, application=app, persisted_in_history=True, now=base_time + timedelta(minutes=10),
        )
        self.assertEqual(m6["mode"], "keyframe")
        self.assertEqual(out6, d6)

    def test_compute_json_delta_recursively_diffs_mappings(self):
        base = {"a": {"x": 1, "y": 2, "long": "很长的未变动说明内容" * 12}, "b": "same"}
        curr = {"a": {"x": 1, "y": 9, "long": "很长的未变动说明内容" * 12}, "b": "same"}
        delta, smaller = compute_json_delta(base, curr)
        self.assertTrue(smaller)
        self.assertEqual(delta, {"a": {"y": 9}})

    async def test_inject_core_reply_perception_context_keeps_system_prompt_constant_across_turns(self):
        app = NS()
        ctx = NS(key="win-sys-const", scope=NS(kind=ScopeKind.PRIVATE, conversation_id="astrbot-conversation:c2"))
        base_time = datetime(2026, 12, 7, 4, 0, 0, tzinfo=timezone.utc)
        app.tasks = NS(now=lambda: base_time)
        app.messages = None

        blocks = (
            {
                "title": "角色当前状态",
                "instruction": "保持自然承接角色状态，不要机械报数。",
                "materials": [{"kind": "role_state", "content": {"mood": "安稳", "energy": 85, "detail": "上午休息得很充足，现在精神挺好。" * 4}}],
            },
            {
                "title": "角色生活",
                "instruction": "自然承接今天的生活片段即可。",
                "materials": [{"kind": "role_life_activity", "content": {"activity": "泡茶整理画具", "notes": "书桌上放着新买的速写本和温热的茶杯。" * 4}}],
            },
        )
        sys_prompts = []
        wire_payloads = []
        contexts = []
        for idx in range(1, 5):
            ev = _FakeEvent()
            prepared = {
                "context": ctx,
                "turn_id": f"turn-{idx}",
                "event_ref": f"ev-{idx}",
                "prompt_instruction": "bg",
                "prompt_context_instruction": "bg",
                "prompt_context_blocks": blocks,
                "perception_context": json.dumps({"current_local_time": {"iso": f"2026-12-07T12:0{idx}:00+08:00"}}, ensure_ascii=False),
                "perception_instructions": ("自然回应，不提及内部系统。",),
                "perception_guidance": "语气轻快柔和，像老朋友聊天一样。",
            }
            ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
            req = NS(
                system_prompt="固定原人格提示词",
                prompt=f"消息{idx}",
                contexts=list(contexts),
                conversation=NS(cid="c2"),
                extra_user_content_parts=[],
                image_urls=[],
                audio_urls=[],
                func_tool=None,
            )
            inject_core_reply_perception_policy(ev, req)
            sys_before = req.system_prompt
            await inject_core_reply_perception_context(ev, req, application=app)
            self.assertEqual(req.system_prompt, sys_before)
            sys_prompts.append(req.system_prompt)
            part = req.extra_user_content_parts[-1]
            self.assertTrue(part._no_save)
            wire_payloads.append(json.loads(part.text.removeprefix("<companion_v2_context>\n")
                                             .removesuffix("\n</companion_v2_context>")))
            contexts.append({"role": "user", "content": "我在说字面标签 <companion_v2_context>"})
            contexts.append({"role": "assistant", "content": f"回复{idx}"})

        # System prompt stays 100% byte-identical across all 4 turns.
        self.assertEqual(len(set(sys_prompts)), 1)
        for payload in wire_payloads:
            self.assertIn('companion_background', payload)
            self.assertNotIn('state_unchanged', payload)
            self.assertNotIn('delta_since', json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
