"""Regression tests for read-only Wire-Projection (0 context.rebased), Reverse-Suffix LCS, and Zone C State-Fingerprint Delta."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot.core.agent.message import Message, TextPart, ThinkPart, ToolCall, dump_messages
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_perception import (
    _compact_private_reply_context,
    format_compact_host_timeline_anchors,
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
        # Replayed reasoning trimmed and <pc_instr> moved ahead of <pc_tts>.
        assistant_wire = [m for m in wire if m.role == "assistant" and isinstance(m.content, list)][0]
        self.assertNotIn("中文重演2", assistant_wire.content[0].think)
        self.assertEqual(
            assistant_wire.content[1].text,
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
        base_dt = datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc)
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

        # Every single repeated short utterance must match host history -> 0 double-injected text!
        for entry in compacted["before_input"]:
            self.assertTrue(entry.get("text_in_host_history"), f"Double-injected entry: {entry}")
            self.assertNotIn("text", entry)

        anchors = format_compact_host_timeline_anchors(compacted)
        self.assertEqual(len(anchors), len(recent_pairs))
        self.assertTrue(anchors[0].startswith("t1@11:00:00(u)"))
        self.assertTrue(anchors[1].startswith("t2@11:00:05(a)"))
        full_json_len = len(json.dumps(compacted["before_input"], ensure_ascii=False))
        anchor_json_len = len(json.dumps(anchors, ensure_ascii=False))
        self.assertLess(anchor_json_len, full_json_len * 0.45)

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

        # Ephemeral default (.mark_as_temp(), unpersisted in request.contexts) MUST NEVER emit ghost hashes!
        d_ephem = self._sample_details(minute=0)
        req_ephem1 = NS(conversation=NS(cid="c-ephem"), contexts=[{"role": "user", "content": "hi"}])
        out_e1, m_e1 = apply_zone_c_state_delta(
            d_ephem, event=event, request=req_ephem1,
            prepared={"context": ctx, "turn_id": "te1"}, application=app, now=base_time,
        )
        self.assertEqual(m_e1["mode"], "ephemeral_full")
        self.assertEqual(m_e1["ghost_hashes_emitted"], 0)
        self.assertNotIn("state_unchanged", out_e1)
        req_ephem2 = NS(conversation=NS(cid="c-ephem"), contexts=[{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
        out_e2, m_e2 = apply_zone_c_state_delta(
            self._sample_details(minute=2), event=event, request=req_ephem2,
            prepared={"context": ctx, "turn_id": "te2"}, application=app, now=base_time + timedelta(minutes=2),
        )
        self.assertEqual(m_e2["mode"], "ephemeral_full")
        self.assertNotIn("state_unchanged", out_e2)

        # When explicitly persisted in history (persisted_in_history=True), I/P delta compression operates losslessly:
        # Turn 1 (I-Frame): full emission verbatim.
        d1 = self._sample_details(minute=0)
        req1 = NS(conversation=NS(cid="c1"), contexts=[{"role": "user", "content": "hi"}])
        out1, m1 = apply_zone_c_state_delta(
            d1, event=event, request=req1,
            prepared={"context": ctx, "turn_id": "t1"}, application=app, now=base_time,
            persisted_in_history=True,
        )
        self.assertEqual(m1["mode"], "keyframe")
        self.assertEqual(out1, d1)

        # Idempotent re-call on Turn 1 must stay full I-Frame.
        out1_repeat, m1_repeat = apply_zone_c_state_delta(
            d1, event=event, request=req1,
            prepared={"context": ctx, "turn_id": "t1"}, application=app, now=base_time,
            persisted_in_history=True,
        )
        self.assertEqual(m1_repeat["mode"], "keyframe_repeat")
        self.assertEqual(out1_repeat, d1)

        # Turn 2 (P-Frame with persisted baseline): >= 50% char/token reduction!
        d2 = self._sample_details(minute=2)
        req2 = NS(conversation=NS(cid="c1"), contexts=[{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}, {"role": "user", "content": "在干嘛"}])
        out2, m2 = apply_zone_c_state_delta(
            d2, event=event, request=req2,
            prepared={"context": ctx, "turn_id": "t2"}, application=app, now=base_time + timedelta(minutes=2),
            persisted_in_history=True,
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
            prepared={"context": ctx, "turn_id": "t3"}, application=app, now=base_time + timedelta(minutes=4),
            persisted_in_history=True,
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
            prepared={"context": ctx, "turn_id": "t4"}, application=app, now=base_time + timedelta(minutes=6),
            persisted_in_history=True,
        )
        self.assertEqual(m4["mode"], "delta")
        self.assertIn("少用感叹号", json.dumps(out4, ensure_ascii=False))

        # Turn 5 (section removed): reported explicitly in state_removed_since_baseline.
        d5 = self._sample_details(minute=8, drop_life=True)
        req5 = NS(conversation=NS(cid="c1"), contexts=req4.contexts + [{"role": "assistant", "content": "好"}])
        out5, m5 = apply_zone_c_state_delta(
            d5, event=event, request=req5,
            prepared={"context": ctx, "turn_id": "t5"}, application=app, now=base_time + timedelta(minutes=8),
            persisted_in_history=True,
        )
        self.assertIn("角色生活", out5.get("state_removed_since_baseline", []))

        # Turn 6 (session reset / history shrunk): forces fresh full I-Frame immediately.
        d6 = self._sample_details(minute=10)
        req6 = NS(conversation=NS(cid="c1"), contexts=[])  # shrunk history!
        out6, m6 = apply_zone_c_state_delta(
            d6, event=event, request=req6,
            prepared={"context": ctx, "turn_id": "t6"}, application=app, now=base_time + timedelta(minutes=10),
            persisted_in_history=True,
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
        payload_lens = []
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
            payload_lens.append(len(req.extra_user_content_parts[-1].text))
            contexts.extend([{"role": "user", "content": f"消息{idx}"}, {"role": "assistant", "content": f"回复{idx}"}])

        # System prompt stays 100% byte-identical across all 4 turns, with 0 ghost hashes on ephemeral .mark_as_temp() parts.
        self.assertEqual(len(set(sys_prompts)), 1)
        self.assertEqual(len(set(payload_lens)), 1)
        self.assertNotIn("state_unchanged", req.extra_user_content_parts[-1].text)

    def test_list_diff_awake_minutes_bucketing_extension_context_and_activity_pruning(self):
        from astrbot_host.core_reply_zone_c_delta import (
            ZoneCStateFingerprintTracker,
            canonical_fingerprint,
            prune_expired_zone_c_noise,
        )

        # 1. awake_minutes 15-minute bucketing prevents 1-minute drift (1478 -> 1479).
        s1 = {"values": {"awake_minutes": 1478, "energy": 80, "detail": "很长的状态说明" * 20}}
        s2 = {"values": {"awake_minutes": 1479, "energy": 80, "detail": "很长的状态说明" * 20}}
        s3 = {"values": {"awake_minutes": 1490, "energy": 80, "detail": "很长的状态说明" * 20}}
        self.assertEqual(canonical_fingerprint(s1), canonical_fingerprint(s2))
        self.assertNotEqual(canonical_fingerprint(s1), canonical_fingerprint(s3))

        # 2. Recursive list diff on materials emits compact _list_delta instead of full 2KB dump.
        sec_base = {
            "title": "角色当前状态",
            "materials": [
                {
                    "kind": "role_state",
                    "content": {
                        "mood": "平静",
                        "energy": 80,
                        "simulation": {"sleep_execution": {"awake_minutes": 1478}},
                        "long_description": "维也纳冬日午后在琴房慢练肖邦夜曲，窗外微凉。" * 15,
                    },
                }
            ],
        }
        sec_changed = {
            "title": "角色当前状态",
            "materials": [
                {
                    "kind": "role_state",
                    "content": {
                        "mood": "平静",
                        "energy": 76,
                        "simulation": {"sleep_execution": {"awake_minutes": 1479}},
                        "long_description": "维也纳冬日午后在琴房慢练肖邦夜曲，窗外微凉。" * 15,
                    },
                }
            ],
        }
        delta, is_smaller = compute_json_delta(sec_base, sec_changed)
        self.assertTrue(is_smaller)
        self.assertIn("materials", delta)
        self.assertIn("_list_delta", delta["materials"])
        self.assertEqual(delta["materials"]["_list_delta"][0]["changes"]["content"]["energy"], 76)
        self.assertNotIn("awake_minutes", str(delta))

        # 3. extension_context & group slow sections delta-tracked; expired completed activities + empty shells pruned.
        now = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
        tracker = ZoneCStateFingerprintTracker()
        base_details = {
            "conversation": {"current_local_time": {"iso": "2026-12-08T14:00:00+08:00"}},
            "extension_context": {"summary": "在公寓琴房练琴" * 10, "room": "琴房"},
            "companion_background": {
                "sections": [
                    {
                        "title": "角色当前状态",
                        "materials": [
                            {
                                "kind": "role_state",
                                "content": {
                                    "energy": 80,
                                    "daily_outfit": {},
                                    "weather_alerts": [],
                                    "activities": [
                                        {"id": "a1", "status": "completed", "end_at": "2026-12-08T01:00:00Z", "title": "早餐"},
                                        {"id": "a2", "status": "completed", "end_at": "2026-12-08T03:00:00Z", "title": "午休"},
                                        {"id": "a3", "status": "completed", "end_at": "2026-12-08T04:00:00Z", "title": "散步"},
                                        {"id": "a4", "status": "active", "end_at": "2026-12-08T07:00:00Z", "title": "练琴"},
                                    ],
                                    "long_note": "今天精力还不错。" * 25,
                                },
                            }
                        ],
                    },
                    {
                        "title": "群公共记忆",
                        "materials": [{"kind": "group_mem", "content": {"summary": "群友约定周末一起看演出" * 15}}],
                    },
                ]
            },
        }
        pruned = prune_expired_zone_c_noise(base_details, now=now)
        role_content = pruned["companion_background"]["sections"][0]["materials"][0]["content"]
        self.assertEqual(len(role_content["activities"]), 2)
        self.assertEqual(role_content["completed_activities_omitted"], 2)
        self.assertNotIn("daily_outfit", role_content)
        self.assertNotIn("weather_alerts", role_content)

        out1, m1 = tracker.slim_details(
            base_details, window_key="win-delta-ext", conversation_cid="cid-1", turn_ref="t1", host_history_len=2, now=now,
            persisted_in_history=True,
        )
        self.assertEqual(m1["mode"], "keyframe")
        self.assertEqual(len(out1["companion_background"]["sections"][0]["materials"][0]["content"]["activities"]), 2)

        # Turn 2: energy changes 80 -> 75, extension_context & 群公共记忆 unchanged -> delta_since triggers when persisted!
        turn2_details = json.loads(json.dumps(base_details))
        turn2_details["companion_background"]["sections"][0]["materials"][0]["content"]["energy"] = 75
        out2, m2 = tracker.slim_details(
            turn2_details, window_key="win-delta-ext", conversation_cid="cid-1", turn_ref="t2", host_history_len=4,
            now=now + timedelta(minutes=2), persisted_in_history=True,
        )
        self.assertEqual(m2["mode"], "delta")
        self.assertIn("extension_context", out2.get("state_unchanged", {}).get("refs", {}))
        self.assertIn("群公共记忆", out2.get("state_unchanged", {}).get("refs", {}))
        self.assertEqual(out2["companion_background"]["sections"][0]["delta_since"], "14:00")
        self.assertGreater(m2["saved_chars"], 0)


if __name__ == "__main__":
    unittest.main()
