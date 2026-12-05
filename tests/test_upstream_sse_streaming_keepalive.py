"""Tests for upstream SSE keepalive, incremental tag/voice/sticker harmony, turn gate, and Gemini V2 streaming."""

import asyncio
from dataclasses import asdict, replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_tool_exec import FunctionToolExecutor
from astrbot.core.astr_agent_run_util import run_agent
from astrbot.core.message.components import Image, Plain, Record
from astrbot.core.message.message_event_result import MessageChain, ResultContentType
from astrbot.core.pipeline.process_stage.follow_up import _ACTIVE_AGENT_RUNNERS
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_mentions import prepare_bare_mention_request
from astrbot_host.core_reply_reaction_delivery import prepare_core_reaction_message
from astrbot_host.core_reply_segmentation import (
    core_stream_requires_buffering,
    prepare_core_reply_segmentation,
    prepare_core_reply_streaming_boundary,
    uses_managed_core_stream,
)
from astrbot_host.core_reply_tool_dispatch import (
    observe_core_tool_dispatch_begin,
    restore_core_tool_dispatch,
)
from astrbot_host.core_reply_turn_gate import (
    _downstream_buffers,
    close_core_reply_turn,
    install_core_reply_turn,
)
from astrbot_host.core_reply_voice import prepare_core_reply_voice, prepare_core_reply_voice_message
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider, UsageTariff
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER as MARKER
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.stream_segments import TextSegmentStream
from companion_v2.conversation.text_processing import InternalExpressionProtocolFilter
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.execution.models import ProviderBinding
from companion_v2.foundation.outcome import Outcome
from companion_v2.model_gateway.models import ModelEnvelope
from tests.test_astrbot_core_reply import FakeEvent
from tests.test_core_reply_turn_gate import (
    BODY,
    GateEvent,
    OTHER,
    ParticipationTool,
    ScriptedProvider,
    plain_text,
    text_round,
    tool_round,
)
from tests.test_model_gateway import ModelFixture


async def _allow(_prepared):
    return Outcome.success(True)


class UpstreamSseDecouplingTests(unittest.IsolatedAsyncioTestCase):
    """Voice, reaction, private segmentation, and bare-@ must never kill upstream SSE."""

    def _event(self, *, platform="aiocqhttp", result_type="STREAMING_RESULT"):
        event = FakeEvent()
        event.get_platform_name = lambda: platform
        event.get_result = lambda: NS(result_content_type=NS(name=result_type))
        event.unified_msg_origin = "onebot:FriendMessage:200"
        event.get_platform_id = lambda: "onebot"
        return event

    async def test_four_hooks_never_force_enable_streaming_false(self):
        # 1. Voice (whole + each)
        for seg_mode in ("whole", "each"):
            event = self._event()
            prepared = {
                "channel": "private",
                "event_id": f"voice-{seg_mode}",
                "voice_reply_policy": VoiceReplyPolicy(
                    generation_mode="model_tag", trigger_mode="always",
                    segment_mode=seg_mode, direction_mode="off",
                ),
                "reaction_reply_enabled": True,
                "segmentation_settings": {
                    **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental", llm_controlled=True)),
                    "part_gap_mode": "fixed", "part_gap_ms": 0,
                },
            }
            prepare_core_reply_event(event, prepared, authorize=_allow)
            prepare_core_reply_voice(event)
            prepare_core_reply_segmentation(event)
            prepare_core_reply_streaming_boundary(event)
            self.assertIsNone(event.get_extra("enable_streaming"))
            self.assertTrue(uses_managed_core_stream(event))
            self.assertIs(core_stream_requires_buffering(event), seg_mode == "whole")

        # 2. Bare-@ group mention
        bare = self._event()
        bare.message_str = ""
        bare.message_obj = NS(message=[], message_str="")
        conv = NS(cid="conv-1", history="[]")
        native_ctx = NS(
            conversation_manager=NS(
                get_curr_conversation_id=AsyncMock(return_value="conv-1"),
                get_conversation=AsyncMock(return_value=conv),
                new_conversation=AsyncMock(return_value="conv-new"),
            )
        )
        admitted = await prepare_bare_mention_request(bare, native_context=native_ctx)
        self.assertTrue(admitted)
        self.assertIsNone(bare.get_extra("enable_streaming"))

    async def test_explicit_global_or_event_non_streaming_is_respected(self):
        event = self._event(result_type="LLM_RESULT")
        event.set_extra("enable_streaming", False)
        prepared = {
            "channel": "private",
            "event_id": "non-stream-1",
            "voice_reply_policy": VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each"),
            "reaction_reply_enabled": True,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental")),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        # Never forced True when explicitly False.
        self.assertIs(event.get_extra("enable_streaming"), False)

    async def test_incremental_private_and_group_flush_first_bubble_before_stream_ends(self):
        for channel in ("private", "group"):
            with self.subTest(channel=channel):
                event = self._event()
                prepared = {
                    "channel": channel,
                    "event_id": f"inc-{channel}",
                    "segmentation_settings": {
                        **asdict(SegmentationPolicy(
                            enabled=True, llm_controlled=True, streaming_mode="incremental",
                            min_segment_chars=1, max_segments=5,
                        )),
                        "part_gap_mode": "fixed", "part_gap_ms": 0,
                    },
                }
                prepare_core_reply_event(event, prepared, authorize=_allow)
                prepare_core_reply_segmentation(event)
                prepare_core_reply_streaming_boundary(event)
                self.assertIsNone(event.get_extra("enable_streaming"))

                first_sent = asyncio.Event()
                release_second = asyncio.Event()
                orig_send = event._send

                async def tracked_send(*args, **kwargs):
                    res = await orig_send(*args, **kwargs)
                    first_sent.set()
                    return res

                event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_original_send"] = tracked_send

                async def upstream():
                    yield MessageChain(chain=[Plain("第一条气泡！\n" + MARKER[:12])])
                    yield MessageChain(chain=[Plain(MARKER[12:] + "\n")])
                    await asyncio.wait_for(release_second.wait(), 2.0)
                    yield MessageChain(chain=[Plain("第二条气泡！")])

                task = asyncio.create_task(event.send_streaming(upstream(), use_fallback=True))
                await asyncio.wait_for(first_sent.wait(), 2.0)
                # Bubble #1 MUST already be delivered while chunk #2 is still blocked!
                self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], ["第一条气泡！"])
                self.assertFalse(task.done())
                release_second.set()
                await asyncio.wait_for(task, 2.0)
                self.assertEqual(
                    [args[0].get_plain_text() for args, _ in event.sent],
                    ["第一条气泡！", "第二条气泡！"],
                )

    async def test_incremental_tail_reaction_sticker_delivers_after_flushed_bubbles(self):
        event = self._event()
        sticker_bytes = b"\x89PNG\r\n\x1a\nfake-sticker"
        semantic = NS(
            store=NS(settings=lambda: {
                "reactions_delivery_mode": "separate_after",
                "reactions_image_format": "png",
                "timeout_seconds": 5.0,
                "vision_review": False,
            }),
            reactions=NS(
                search_native=AsyncMock(return_value={"items": [{"review": {"state": "pass", "code": "ok"}}]}),
                native_images=lambda *_args: [NS(content=sticker_bytes, descriptor=NS(content_hash="hash-1"))],
                mark_reply_returned=lambda *_args: None,
            ),
            app=NS(now=lambda: None),
        )
        prepared = {
            "channel": "private",
            "event_id": "inc-reaction",
            "reaction_reply_enabled": True,
            "context": object(),
            "segmentation_settings": {
                **asdict(SegmentationPolicy(
                    enabled=True, llm_controlled=True, streaming_mode="incremental",
                    min_segment_chars=1, max_segments=5,
                )),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }

        async def prepare_send(current, message, authorize, index, count):
            return await prepare_core_reaction_message(
                event, message, authorize=authorize, segment_index=index, segment_count=count
            )

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare_send)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_reaction_reply"] = {
            "semantic": semantic,
            "context": prepared["context"],
            "turn_id": "turn-1",
            "capable": True,
            "enabled": True,
            "reason": "",
        }
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        self.assertIsNone(event.get_extra("enable_streaming"))

        # Tail tag arrives split across chunks AFTER bubble #2 already closed with split marker!
        async def upstream():
            yield MessageChain(chain=[Plain("第一句！\n" + MARKER + "\n第二句！\n" + MARKER + "\n<pc_reac")])
            yield MessageChain(chain=[Plain('tion_expression>{"intent":"开心挥手"}</pc_reaction_')])
            yield MessageChain(chain=[Plain('expression><pc_meta>{"tone":"warm"}</pc_meta>')])

        await event.send_streaming(upstream(), use_fallback=True)
        texts = [args[0].get_plain_text() for args, _ in event.sent if args[0].get_plain_text()]
        images = [c for args, _ in event.sent for c in args[0].chain if isinstance(c, Image)]
        self.assertEqual(texts, ["第一句！", "第二句！"])
        self.assertEqual(len(images), 1)
        self.assertNotIn("pc_reaction", "".join(texts))
        self.assertNotIn("pc_meta", "".join(texts))

    async def test_incremental_per_segment_voice_flushes_and_speaks_without_leaking_tags(self):
        event = self._event()
        spoken_calls = []

        async def fake_voice(_context, speech, **_kwargs):
            spoken_calls.append(speech)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag", trigger_mode="always",
            segment_mode="each", delivery_mode="voice_and_text", direction_mode="off",
        )
        prepared = {
            "channel": "private",
            "event_id": "inc-voice-each",
            "context": NS(scope=NS(kind=NS(value="private"))),
            "voice_reply_policy": voice_policy,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(
                    enabled=True, llm_controlled=True, streaming_mode="incremental",
                    min_segment_chars=1, max_segments=5,
                )),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }

        async def prepare_send(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=fake_voice, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare_send)
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertFalse(core_stream_requires_buffering(event))

        first_spoken = asyncio.Event()
        release_second = asyncio.Event()

        async def fake_voice_barrier(_context, speech, **_kwargs):
            spoken_calls.append(speech)
            first_spoken.set()
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def prepare_send_barrier(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=fake_voice_barrier, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepare_send"] = prepare_send_barrier

        async def upstream():
            yield MessageChain(chain=[Plain("<pc_tt")])
            yield MessageChain(chain=[Plain("s>早安呀！</pc_tts>\n" + MARKER + "\n")])
            await asyncio.wait_for(release_second.wait(), 2.0)
            yield MessageChain(chain=[Plain("<pc_tts>今天天气真好～</pc_tts>")])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            task = asyncio.create_task(event.send_streaming(upstream(), use_fallback=True))
            await asyncio.wait_for(first_spoken.wait(), 2.0)
            self.assertEqual(spoken_calls, ["早安呀！"])
            self.assertFalse(task.done())
            release_second.set()
            await asyncio.wait_for(task, 2.0)
        self.assertEqual(spoken_calls, ["早安呀！", "今天天气真好～"])
        sent_plains = [c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)]
        sent_records = [c for args, _ in event.sent for c in args[0].chain if isinstance(c, Record)]
        self.assertEqual(sent_plains, ["早安呀！", "今天天气真好～"])
        self.assertEqual(len(sent_records), 2)
        self.assertNotIn("pc_tts", "".join(sent_plains))

    async def test_whole_voice_buffers_audio_synthesis_while_keeping_upstream_sse_on(self):
        event = self._event()
        spoken_calls = []

        async def fake_voice(_context, speech, **_kwargs):
            spoken_calls.append(speech)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag", trigger_mode="always",
            segment_mode="whole", delivery_mode="voice_and_text",
        )
        prepared = {
            "channel": "private",
            "event_id": "whole-voice-sse",
            "context": NS(scope=NS(kind=NS(value="private"))),
            "voice_reply_policy": voice_policy,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(
                    enabled=True, llm_controlled=True, streaming_mode="incremental",
                    min_segment_chars=1, max_segments=5,
                )),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }

        async def prepare_send(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=fake_voice, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare_send)
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        # Upstream SSE is STILL untouched (None, not False!), while downstream buffers for whole-clip synthesis.
        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertTrue(core_stream_requires_buffering(event))

        async def upstream():
            yield MessageChain(chain=[Plain("<pc_tts>第一句！</pc_tts>\n" + MARKER[:8])])
            yield MessageChain(chain=[Plain(MARKER[8:] + "\n<pc_tts>第二句！</pc_tts><pc_meta>{\"ok\":1}</pc_meta>")])

        await event.send_streaming(upstream(), use_fallback=True)
        # Synthesized ONCE for the whole reply!
        self.assertEqual(spoken_calls, ["第一句！\n第二句！"])
        sent_plains = [c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)]
        sent_records = [c for args, _ in event.sent for c in args[0].chain if isinstance(c, Record)]
        self.assertEqual(sent_plains, ["第一句！", "第二句！"])
        self.assertEqual(len(sent_records), 1)
        self.assertNotIn("pc_meta", "".join(sent_plains))


class IncrementalTagStateMachineTests(unittest.TestCase):
    """Zero-leak character-by-character verification across all 8+ control tag families."""

    def _feed_by_step(self, text, step, *, on_block=None):
        flt = InternalExpressionProtocolFilter(on_block=on_block)
        out = []
        for idx in range(0, len(text), step):
            out.append(flt.feed(text[idx:idx + step]))
        out.append(flt.finish())
        return "".join(out), flt

    def test_all_eight_control_tags_strip_cleanly_at_every_chunk_size(self):
        payload = (
            "<think>先想一下怎么回答</think>"
            "<thinking>再检查一下语气</thinking>"
            "早安！"
            '<pc_tts lang="ja">おはよう！</pc_tts>'
            f"\n{MARKER}\n"
            "<pc_member_safety>{\"safe\":true}</pc_member_safety>"
            "<personality_sync>{\"mood\":\"happy\"}</personality_sync>"
            "今天也要开心哦～"
            '<pc_reaction_expression>{"intent":"开心挥手"}</pc_reaction_expression>'
            '<pc_meta>{"tone":"warm","intent":"greet"}</pc_meta>'
            '<pc_boundary_flag reason="none"/>'
            "<pc_closing/>"
        )
        expected = f"早安！おはよう！\n{MARKER}\n今天也要开心哦～"
        for step in (1, 2, 3, 5, 7, 13, len(payload)):
            with self.subTest(step=step):
                blocks = []
                visible, flt = self._feed_by_step(payload, step, on_block=lambda *args: blocks.append(args[0]))
                self.assertEqual(visible, expected)
                for leaked in ("pc_meta", "pc_tts", "pc_reaction", "pc_closing",
                               "pc_boundary", "pc_member_safety", "personality_sync", "think"):
                    self.assertNotIn(leaked, visible)
                self.assertIn("pc_meta", blocks)
                self.assertIn("pc_reaction_expression", blocks)
                self.assertIn("pc_closing", blocks)
                self.assertIn("pc_boundary_flag", blocks)
                self.assertIn("think", blocks)
                spans = flt.voice_spans()
                self.assertEqual(len(spans), 1)
                self.assertEqual(spans[0][1], "おはよう！")
                self.assertEqual(spans[0][2], "ja")

    def test_escaped_fullwidth_and_truncated_tails_never_leak_while_plain_prose_survives(self):
        # Escaped and fullwidth variants split character-by-character.
        sample = (
            "前缀"
            "&lt;pc_meta&gt;{\"a\":1}&lt;/pc_meta&gt;"
            "＜think＞隐藏思考＜/think＞"
            "&#x3C;pc_tts&#x3E;朗读&#x3C;/pc_tts&#x3E;"
            "后缀"
        )
        visible, _ = self._feed_by_step(sample, 1)
        self.assertEqual(visible, "前缀朗读后缀")

        # Truncated/unclosed tags at EOF must drop cleanly without leaking.
        for broken, expected in (
            ('正文<pc_meta>{"unclosed":1', "正文"),
            ('正文<pc_reaction_exp', "正文"),
            ('正文<pc_tt', "正文"),
            ('正文<think>未闭合思考内容', "正文"),
            ('正文<pc_meta>{"x":1}[[PCTTS:keep1]]', "正文[[PCTTS:keep1]]"),
        ):
            with self.subTest(broken=broken):
                out, _ = self._feed_by_step(broken, 1)
                self.assertEqual(out, expected)

        # Ordinary angle-bracket prose must NEVER be swallowed.
        for prose in ("1 < 2 且 3 > 2", "超喜欢你 <3", "测试 <div>保留</div>", "结尾 <"):
            with self.subTest(prose=prose):
                out, _ = self._feed_by_step(prose, 1)
                self.assertEqual(out, prose)

    def test_split_marker_flushes_bubble_immediately_in_text_segment_stream(self):
        policy = SegmentationPolicy(enabled=True, llm_controlled=True, streaming_mode="incremental", max_segments=5)
        stream = TextSegmentStream(policy)
        flt = InternalExpressionProtocolFilter()
        # Bubble #1 ends with MARKER (no second bubble chars yet!) -> flushes immediately!
        part1 = stream.feed(flt.feed(f"<think>草稿</think>第一条气泡！\n{MARKER}\n"))
        self.assertEqual(part1, ("第一条气泡！",))
        part2 = stream.feed(flt.feed("第二条气泡！<pc_meta>{}</pc_meta>"))
        self.assertEqual(part2, ())
        tail = stream.finish()
        self.assertEqual(tail, ("第二条气泡！",))


class IncrementalTurnGateTests(unittest.IsolatedAsyncioTestCase):
    """Turn gate withholds tool-round prose under incremental while passing tool-less turns immediately."""

    async def test_incremental_mode_withholds_tool_round_prose_without_not_buffered_bypass(self):
        event = GateEvent(buffered=False)
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "group",
            "event_ref": "inc-turn-gate",
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental", llm_controlled=True)),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)
        self.assertFalse(_downstream_buffers(event))

        provider = ScriptedProvider([tool_round(BODY), text_round(OTHER)])
        tool = ParticipationTool()
        request = ProviderRequest(prompt="查一下", func_tool=ToolSet(tools=[tool]), contexts=[])
        wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)
        gate_holder = {}

        class Hooks(BaseAgentRunHooks):
            async def on_agent_begin(self, run_context):
                observe_core_tool_dispatch_begin(event, run_context)
                gate_holder["state"] = install_core_reply_turn(event, run_context)

            async def on_agent_done(self, run_context, response):
                await close_core_reply_turn(event, response, release=True)
                restore_core_tool_dispatch(event, run_context)

        runner = ToolLoopAgentRunner()
        await runner.reset(provider, request, wrapper, FunctionToolExecutor(), Hooks(), streaming=True)
        tool.runner = runner
        _ACTIVE_AGENT_RUNNERS[event.unified_msg_origin] = runner
        self.addCleanup(_ACTIVE_AGENT_RUNNERS.pop, event.unified_msg_origin, None)

        chains = [chain async for chain in run_agent(runner, 8, False, False)]
        delivered = "".join(plain_text(c) for c in chains)
        self.assertEqual(delivered, OTHER)
        self.assertNotIn(BODY, delivered)
        self.assertTrue(gate_holder["state"]["hold_fragments"])

    async def test_incremental_tool_less_turn_streams_fragments_immediately_without_waiting(self):
        event = GateEvent(buffered=False)
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "private",
            "event_ref": "inc-tool-less",
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental", llm_controlled=True)),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)

        chunk1_seen = asyncio.Event()
        release_chunk2 = asyncio.Event()

        class PausingStreamProvider:
            provider_config = {"id": "pausing"}

            def get_model(self):
                return "test-model"

            async def text_chat_stream(self, **_):
                from astrbot.core.provider.entities import LLMResponse
                yield LLMResponse(role="assistant", completion_text="第一段！",
                                  result_chain=MessageChain().message("第一段！"),
                                  is_chunk=True, id="s-1")
                await asyncio.wait_for(release_chunk2.wait(), 2.0)
                yield LLMResponse(role="assistant", completion_text="第二段！",
                                  result_chain=MessageChain().message("第二段！"),
                                  is_chunk=True, id="s-1")
                yield LLMResponse(role="assistant", completion_text="第一段！第二段！",
                                  is_chunk=False, id="s-1")

        request = ProviderRequest(prompt="早安", func_tool=None, contexts=[])
        wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)
        gate_holder = {}

        class Hooks(BaseAgentRunHooks):
            async def on_agent_begin(self, run_context):
                observe_core_tool_dispatch_begin(event, run_context)
                gate_holder["state"] = install_core_reply_turn(event, run_context)

            async def on_agent_done(self, run_context, response):
                await close_core_reply_turn(event, response, release=True)
                restore_core_tool_dispatch(event, run_context)

        runner = ToolLoopAgentRunner()
        await runner.reset(PausingStreamProvider(), request, wrapper, FunctionToolExecutor(), Hooks(), streaming=True)
        _ACTIVE_AGENT_RUNNERS[event.unified_msg_origin] = runner
        self.addCleanup(_ACTIVE_AGENT_RUNNERS.pop, event.unified_msg_origin, None)

        seen = []

        async def consume():
            async for chain in run_agent(runner, 8, False, False):
                text = plain_text(chain)
                if text:
                    seen.append(text)
                    chunk1_seen.set()

        consumer = asyncio.create_task(consume())
        await asyncio.wait_for(chunk1_seen.wait(), 2.0)
        # First chunk MUST arrive immediately while chunk 2 is still blocked!
        self.assertEqual(seen, ["第一段！"])
        self.assertFalse(gate_holder["state"]["hold_fragments"])
        release_chunk2.set()
        await asyncio.wait_for(consumer, 2.0)
        self.assertEqual(seen, ["第一段！", "第二段！"])


class _DummyBridge:
    async def verify_role(self, *_args, **_kwargs):
        return True


class _StubContext:
    def __init__(self, provider):
        self.provider = provider

    def get_provider_by_id(self, _provider_id):
        return self.provider


class GeminiV2BackgroundStreamingTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    """Gemini (googlegenai) V2 background tasks stream via SSE with clean non-stream fallback."""

    def _adapter(self, native, *, streaming=True):
        return AstrBotTextProvider(
            _StubContext(native),
            bridge=_DummyBridge(),
            binding=ProviderBinding("model.text", "gemini-stream", "4.29.1", "gen-1"),
            provider_id="gemini-stream",
            version="4.29.1",
            provider_type=(type(native),),
            function_tool_type=object,
            tool_set_type=object,
            tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=1024,
            streaming=streaming,
        )

    async def test_gemini_query_stream_accumulates_background_json_usage_and_finish_reason(self):
        class StreamingGeminiProvider:
            def __init__(self):
                self.provider_config = {"id": "gemini-stream", "type": "googlegenai_chat_completion",
                                        "model": "gemini-2.5-pro"}
                self.client = object()
                self.stream_calls = []
                self.query_calls = []

            def get_model(self):
                return "gemini-2.5-pro"

            async def _query(self, payload, tools, *, request_max_retries=None):
                self.query_calls.append((payload, tools, request_max_retries))
                raise AssertionError("should use _query_stream when streaming=True")

            async def _query_stream(self, payload, tools, *, request_max_retries=None):
                self.stream_calls.append((payload, tools, request_max_retries))
                # Thinking chunk
                yield NS(role="assistant", is_chunk=True, reasoning_content="整理今日复盘",
                         result_chain=None, completion_text="", id="gem-resp-1")
                # Split JSON chunks
                yield NS(role="assistant", is_chunk=True, reasoning_content=None,
                         result_chain=MessageChain().message('{"items":['), completion_text='{"items":[',
                         id="gem-resp-1", raw_completion=NS(candidates=[NS(finish_reason=NS(name="STOP"))]))
                yield NS(role="assistant", is_chunk=True, reasoning_content=None,
                         result_chain=MessageChain().message(']}'), completion_text=']}',
                         id="gem-resp-1", raw_completion=NS(candidates=[NS(finish_reason=NS(name="STOP"))]))
                # Final summary response with trailing usage-only raw_completion (empty candidates)
                yield NS(role="assistant", is_chunk=False, id="gem-resp-1",
                         completion_text='{"items":[]}', tools_call_name=[], tools_call_ids=[],
                         tools_call_args=[], usage=NS(input_other=20, input_cached=5, output=12),
                         raw_completion=NS(candidates=[], usage_metadata=NS(total=37)))

        native = StreamingGeminiProvider()
        provider = self._adapter(native, streaming=True)
        self.assertEqual(provider.kind, "gemini")
        self.assertTrue(provider.streaming_supported)
        self.assertTrue(provider.streaming)

        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await provider.generate(envelope)

        self.assertEqual(result.status, "generated")
        self.assertEqual(len(native.stream_calls), 1)
        self.assertEqual(native.query_calls, [])
        self.assertEqual(result.draft.text, '{"items":[]}')
        self.assertEqual(result.usage.input_tokens, 25)
        self.assertEqual(result.usage.cached_input_tokens, 5)
        self.assertEqual(result.usage.output_tokens, 12)
        self.assertTrue(result.receipt_ref.endswith(":gem-resp-1"))
        # Candidate finish_reason survived the trailing usage-only frame!
        self.assertEqual(result.diagnostics.finish_reason, "stop")

    async def test_gemini_text_chat_stream_only_provider_accumulates_chunks_cleanly(self):
        class TextChatStreamOnlyGemini:
            def __init__(self):
                self.provider_config = {"id": "gemini-stream", "type": "googlegenai_chat_completion",
                                        "model": "gemini-2.5-flash"}
                self.client = object()
                self.stream_calls = []

            def get_model(self):
                return "gemini-2.5-flash"

            async def _query(self, payload, tools, *, request_max_retries=None):
                raise AssertionError("should use text_chat_stream")

            async def text_chat_stream(self, *, prompt=None, contexts=None, func_tool=None,
                                       model=None, request_max_retries=None):
                self.stream_calls.append(model)
                yield NS(role="assistant", is_chunk=True, id="gem-tcs-1",
                         completion_text='{"items":', usage=None)
                yield NS(role="assistant", is_chunk=True, id="gem-tcs-1",
                         completion_text='[{"title":"ok"}]}',
                         usage=NS(input_other=8, input_cached=0, output=6),
                         raw_completion=NS(candidates=[NS(finish_reason=NS(name="STOP"))]))

        native = TextChatStreamOnlyGemini()
        provider = self._adapter(native, streaming=True)
        self.assertTrue(provider.streaming)

        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await provider.generate(envelope)

        self.assertEqual(result.status, "generated")
        self.assertEqual(len(native.stream_calls), 1)
        self.assertEqual(result.draft.text, '{"items":[{"title":"ok"}]}')
        self.assertEqual(result.usage.input_tokens, 8)
        self.assertEqual(result.usage.output_tokens, 6)

    async def test_gemini_falls_back_cleanly_to_non_streaming_on_not_implemented(self):
        class NotImplementedStreamGemini:
            def __init__(self):
                self.provider_config = {"id": "gemini-stream", "type": "googlegenai_chat_completion",
                                        "model": "gemini-2.5-flash"}
                self.client = object()
                self.stream_attempts = []
                self.query_calls = []

            def get_model(self):
                return "gemini-2.5-flash"

            async def _query_stream(self, payload, tools, *, request_max_retries=None):
                self.stream_attempts.append(payload)
                raise NotImplementedError("stream not supported by relay")
                yield  # pragma: no cover

            async def _query(self, payload, tools, *, request_max_retries=None):
                self.query_calls.append(payload)
                return NS(role="assistant", id="gem-fallback-1",
                          completion_text='{"items":[]}', tools_call_name=[],
                          tools_call_ids=[], tools_call_args=[],
                          usage=NS(input_other=9, input_cached=1, output=4),
                          raw_completion=NS(candidates=[NS(finish_reason=NS(name="STOP"))]))

        native = NotImplementedStreamGemini()
        provider = self._adapter(native, streaming=True)
        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await provider.generate(envelope)

        self.assertEqual(result.status, "generated")
        self.assertEqual(len(native.stream_attempts), 1)
        self.assertEqual(len(native.query_calls), 1)
        self.assertEqual(result.draft.text, '{"items":[]}')
        self.assertEqual(result.usage.input_tokens, 10)
        self.assertEqual(result.usage.output_tokens, 4)


class MultiProtocolBackgroundStreamingTests(ModelFixture, unittest.IsolatedAsyncioTestCase):
    """OpenAI Responses, Compat, and OpenAI background tasks all keep SSE keepalive."""

    async def test_openai_responses_streams_background_tasks_and_falls_back_on_not_implemented(self):
        from astrbot.core.agent.tool import FunctionTool, ToolSet as AstrToolSet
        from astrbot.core.provider.sources.gemini_source import ProviderGoogleGenAI
        from astrbot.core.provider.sources.openai_responses_source import ProviderOpenAIResponses
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
        from companion_v2.adapters.astrbot.provider import provider_fingerprint
        from tests.test_astrbot_responses_provider import _FakeClient, _FakeState, _response

        native = ProviderOpenAIResponses({
            "id": "responses-bg", "type": "openai_responses", "model": "gpt-test",
            "key": ["sk-test-not-a-real-key"], "api_base": "https://api.example.invalid/v1",
        }, {})
        state = _FakeState()

        async def stream_events():
            yield NS(type="response.output_text.delta", delta='{"items":', response=NS(id="resp-sse-1"))
            yield NS(type="response.output_text.delta", delta='[{"title":"ok"}]}', response=NS(id="resp-sse-1"))
            yield NS(type="response.completed", response=_response(
                '{"items":[{"title":"ok"}]}', response_id="resp-sse-1",
            ))

        state.behavior = lambda **kwargs: stream_events() if kwargs.get("stream") else _response(
            '{"items":[{"title":"fallback"}]}', response_id="resp-fb-1",
        )
        native.client = _FakeClient(state)
        context = NS(get_provider_by_id=lambda pid: native if pid == "responses-bg" else None)
        adapter = AstrBotTextProvider(
            context, bridge=NS(verify_role=AsyncMock(return_value=True)),
            binding=ProviderBinding("model.text", "responses-bg", "4.27.3", provider_fingerprint(native)),
            provider_id="responses-bg", version="4.27.3",
            provider_type=(ProviderOpenAIOfficial, ProviderGoogleGenAI),
            function_tool_type=FunctionTool, tool_set_type=AstrToolSet,
            tariff=UsageTariff(3, 1, 9), maximum_output_tokens=1024, streaming=True,
        )
        self.assertTrue(adapter.streaming_supported)
        self.assertTrue(adapter.streaming)

        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await adapter.generate(envelope)

        self.assertEqual(result.status, "generated")
        self.assertEqual(result.draft.text, '{"items":[{"title":"ok"}]}')
        self.assertTrue(state.calls[-1].get("stream"))
        self.assertEqual(result.usage.input_tokens, 30)
        self.assertEqual(result.usage.output_tokens, 10)
        self.assertTrue(result.receipt_ref.endswith(":resp-sse-1"))

        # Now verify automatic NotImplementedError fallback to non-streaming _query.
        async def raise_not_impl(*_args, **_kwargs):
            raise NotImplementedError("responses stream disabled")
            yield  # pragma: no cover

        native._query_stream = raise_not_impl
        fallback_result = await adapter.generate(envelope)
        self.assertEqual(fallback_result.status, "generated")
        self.assertEqual(fallback_result.draft.text, '{"items":[{"title":"fallback"}]}')
        self.assertFalse(state.calls[-1].get("stream", False))

    async def test_compat_provider_streams_via_text_chat_stream_and_falls_back_to_text_chat(self):
        class StreamingCompatProvider:
            def __init__(self, *, raise_not_impl=False):
                self.provider_config = {"id": "compat-relay", "type": "custom_relay", "model": "relay-x"}
                self.raise_not_impl = raise_not_impl
                self.stream_calls = []
                self.chat_calls = []

            def get_model(self):
                return "relay-x"

            async def text_chat_stream(self, *, prompt=None, contexts=None, model=None, request_max_retries=None):
                self.stream_calls.append(model)
                if self.raise_not_impl:
                    raise NotImplementedError("no sse")
                yield NS(role="assistant", is_chunk=True, id="compat-sse-1", completion_text='{"items":')
                yield NS(role="assistant", is_chunk=True, id="compat-sse-1", completion_text='[{"title":"relay"}]}')
                yield NS(role="assistant", is_chunk=False, id="compat-sse-1",
                         completion_text='{"items":[{"title":"relay"}]}',
                         tools_call_name=[], tools_call_ids=[], tools_call_args=[],
                         usage=NS(input_other=12, input_cached=0, output=8),
                         raw_completion=None)

            async def text_chat(self, *, prompt=None, contexts=None, model=None, request_max_retries=None):
                self.chat_calls.append(model)
                return NS(role="assistant", id="compat-fb-1", completion_text='{"items":[]}',
                          tools_call_name=[], tools_call_ids=[], tools_call_args=[],
                          usage=NS(input_other=6, input_cached=0, output=3),
                          raw_completion=None)

        native = StreamingCompatProvider(raise_not_impl=False)
        adapter = AstrBotTextProvider(
            NS(get_provider_by_id=lambda pid: native if pid == "compat-relay" else None),
            bridge=NS(verify_role=AsyncMock(return_value=True)),
            binding=ProviderBinding("model.text", "compat-relay", "4.29.1", "gen-compat"),
            provider_id="compat-relay", version="4.29.1", provider_type=(NS,),
            function_tool_type=object, tool_set_type=object, tariff=UsageTariff(3, 1, 9),
            maximum_output_tokens=1024, streaming=True,
        )
        self.assertEqual(adapter.kind, "compat")
        self.assertTrue(adapter.streaming_supported)
        self.assertTrue(adapter.streaming)

        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await adapter.generate(envelope)
        self.assertEqual(result.status, "generated")
        self.assertEqual(len(native.stream_calls), 1)
        self.assertEqual(len(native.chat_calls), 0)
        self.assertEqual(result.draft.text, '{"items":[{"title":"relay"}]}')
        self.assertEqual(result.usage.input_tokens, 12)
        self.assertEqual(result.usage.output_tokens, 8)

        native.raise_not_impl = True
        fallback = await adapter.generate(envelope)
        self.assertEqual(fallback.status, "generated")
        self.assertEqual(len(native.stream_calls), 2)
        self.assertEqual(len(native.chat_calls), 1)
        self.assertEqual(fallback.draft.text, '{"items":[]}')

    async def test_openai_background_task_streams_when_streaming_enabled(self):
        from astrbot.core.agent.tool import FunctionTool, ToolSet as AstrToolSet
        from astrbot.core.provider.sources.openai_source import ProviderOpenAIOfficial
        from companion_v2.adapters.astrbot.provider import provider_fingerprint
        from tests.segmentation_stream_support import USAGE, chunk, native_provider

        native = native_provider()
        native.provider_config["id"] = "openai-bg"

        async def stream_bg(_payload):
            return [
                chunk(content='{"items":'),
                chunk(content='[{"title":"bg"}]}'),
                chunk(finish="stop"),
                chunk(usage=USAGE),
            ]

        native.client.state.behavior = stream_bg
        adapter = AstrBotTextProvider(
            NS(get_provider_by_id=lambda pid: native if pid == "openai-bg" else None),
            bridge=NS(verify_role=AsyncMock(return_value=True)),
            binding=ProviderBinding("model.text", "openai-bg", "4.29.1", provider_fingerprint(native)),
            provider_id="openai-bg", version="4.29.1", provider_type=ProviderOpenAIOfficial,
            function_tool_type=FunctionTool, tool_set_type=AstrToolSet,
            tariff=UsageTariff(3, 1, 9), maximum_output_tokens=1024, streaming=True,
        )
        request = replace(self.request(), output_format="calendar_planning", response_format="json_object")
        envelope = ModelEnvelope(request, "task prompt", 256, "cfg", before_dispatch=lambda: None)
        result = await adapter.generate(envelope)

        self.assertEqual(result.status, "generated")
        self.assertEqual(result.draft.text, '{"items":[{"title":"bg"}]}')
        self.assertEqual([call["stream"] for call in native.client.state.calls], [True])


from tests.test_role_tool_loop import ToolLoopFixture


class LayaSegmentModeKeepaliveTests(ToolLoopFixture, unittest.IsolatedAsyncioTestCase):
    """Laya segment_mode switches downstream delivery to buffered without killing upstream SSE."""

    async def test_laya_single_keep_together_and_natural_preserve_upstream_streaming(self):
        policy = SegmentationPolicy(enabled=True, llm_controlled=True, streaming_mode="incremental")
        self.generator.segmentation = policy
        reply_settings_payload = {
            "streaming_explicit": True,
            "settings": {
                **asdict(policy),
                "streaming": True,
                "part_gap_ms": 0,
            },
        }
        self.messages.reply_settings = NS(capture=lambda _c, _now: reply_settings_payload)
        for idx, mode in enumerate(("single", "keep_together", "natural"), 1):
            with self.subTest(segment_mode=mode):
                self.called.clear()

                class _LayaService:
                    async def decide(self, _facts, _mode=mode):
                        return {"status": "ok", "decision": {
                            "turn_state": "complete", "action": "reply", "reply_intent": "answer",
                            "reply_style": "normal", "reply_form": "text", "segment_mode": _mode,
                            "tool_need": "none", "reason_codes": [],
                        }}

                self.messages.laya_decision_resolver = lambda _context: _LayaService()
                batch = await self.generate(self.event(f"laya-stream-{idx}"))
                self.assertTrue(self.parts(batch))
                self.assertEqual(len(self.called), 1)
                _, envelope = self.called[0]
                # Upstream SSE stays True while downstream switches to buffered!
                self.assertTrue(envelope.original.streaming)
                self.assertEqual(envelope.original.streaming_mode, "buffered")


class TogetherStreamFilterTests(unittest.IsolatedAsyncioTestCase):
    """Together room bot_delta streaming strips internal protocol tags across chunk boundaries."""

    async def test_together_bot_delta_strips_split_internal_tags_and_flushes_plain_tail(self):
        from astrbot_host.native_extensions.together.model_methods import TogetherModelMethods

        sent_payloads = []

        class _Harness(TogetherModelMethods):
            def __init__(self, provider):
                self._provider = provider

            def _room_chat_provider(self, _room):
                return self._provider

            def _room_vision_provider(self, _room):
                return None

            async def _build_system_prompt(self, _room, **_kwargs):
                return "system prompt"

            async def _room_memory_tool_eligible(self, _room, **_kwargs):
                return False

            def _record_token_usage(self, *_args, **_kwargs):
                return None

            async def send_room_payload(self, _room, payload):
                sent_payloads.append(payload)

        class _StreamingTogetherProvider:
            async def text_chat_stream(self, **_kwargs):
                pieces = [
                    "<thi", "nk>先想一想</thi", "nk>你好",
                    "<pc_", "tts>音声部分</pc_", "tts>",
                    "<pc_me", 'ta>{"secret":1}</pc_meta>',
                    "<pc_reaction_", "expression>wink</pc_reaction_expression>",
                    "！<pc_clo", "sing/> 1 <",
                ]
                for piece in pieces:
                    yield NS(is_chunk=True, completion_text=piece)
                yield NS(is_chunk=False, completion_text="".join(pieces))

        harness = _Harness(_StreamingTogetherProvider())
        room = NS(mode="chat", history=[])
        result = await harness._generate_model_text(room, "hello", stream_to_room=True)

        deltas = [p["text"] for p in sent_payloads if p.get("type") == "bot_delta"]
        joined_deltas = "".join(deltas)
        self.assertEqual(joined_deltas, "你好音声部分！ 1 <")
        for forbidden in ("<think", "</think", "先想一想", "<pc_", "</pc_", "secret", "wink", "closing"):
            self.assertNotIn(forbidden, joined_deltas)
        self.assertTrue(result)


class VoiceAuthoringStreamingKeepaliveTests(unittest.IsolatedAsyncioTestCase):
    """Voice-authoring repair pass keeps upstream SSE streaming alive when the runner streams."""

    async def test_voice_authoring_repair_preserves_runner_streaming_and_collects_chunks(self):
        from astrbot.core.provider.entities import LLMResponse, TokenUsage
        from astrbot_host.core_reply import activate_core_reply_delivery_guard
        from astrbot_host.core_reply_media_prompt import finalize_core_reply_media_prompt
        from astrbot_host.core_reply_voice import observe_core_voice_response
        from astrbot_host.core_reply_voice_authoring import bind_core_voice_authoring, restore_core_voice_authoring
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy
        from companion_v2.foundation.outcome import Outcome
        from tests.test_core_reply_voice import FakeEvent
        from tests.test_core_reply_voice_authoring import Hooks, voice_plan

        class _StreamingProvider:
            provider_config = {"id": "core-stream-provider"}

            def __init__(self, turns):
                self.turns = list(turns)
                self.stream_calls = 0
                self.sync_calls = 0

            async def text_chat(self, **_kwargs):
                self.sync_calls += 1
                raise AssertionError("repair pass must keep streaming instead of calling text_chat")

            async def text_chat_stream(self, **_kwargs):
                self.stream_calls += 1
                chunks = self.turns.pop(0)
                for piece in chunks:
                    yield LLMResponse(role="assistant", is_chunk=True, completion_text=piece)
                yield LLMResponse(
                    role="assistant", is_chunk=False, completion_text="".join(chunks),
                    usage=TokenUsage(input_other=50, output=15),
                )

        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each",
                                  language="ja", foreign_text_mode="translation")
        prepared = {
            "context": object(), "event_id": "voice-stream-repair", "event_ref": "voice-stream-ref",
            "channel": "private", "native_input": NS(text="在干嘛呢"), "voice_reply_policy": policy,
            "voice_provider_instruction": "",
        }
        rendered = []

        async def render(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def allow(*_):
            return Outcome.success(True)

        async def prepare(current, message, check, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=render, delivery=None,
                authorize=check, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=allow, prepare_send=prepare)
        prepare_core_reply_segmentation(event)

        plan_json = voice_plan("今、君と話してるよ。")
        provider = _StreamingProvider([
            ["刚洗漱完，", "正陪你聊天呢。"],
            [plan_json[:18], plan_json[18:]],
        ])
        req = ProviderRequest(prompt="在干嘛呢", system_prompt="角色身份")
        runner = ToolLoopAgentRunner()
        run = NS(context=NS(event=event), messages=[])
        await runner.reset(
            provider=provider, request=req, run_context=run,
            tool_executor=None, agent_hooks=Hooks(), streaming=True,
        )
        finalize_core_reply_media_prompt(event, run)
        bind_core_voice_authoring(event, runner)
        async for _ in runner.step():
            pass
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain(runner.final_llm_resp.completion_text)]))

        self.assertEqual(provider.stream_calls, 2)
        self.assertEqual(provider.sync_calls, 0)
        self.assertTrue(runner.streaming)
        self.assertEqual(rendered, ["今、君と話してるよ。"])
        self.assertEqual(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_authoring_repair"]["state"], "authored")
        self.assertEqual([[type(part) for part in msg.chain] for msg in event.sent], [[Plain], [Record]])


if __name__ == "__main__":
    unittest.main()
