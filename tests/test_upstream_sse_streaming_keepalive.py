"""Tests for upstream SSE keepalive, incremental tag/voice/sticker harmony, turn gate, and Gemini V2 streaming."""

import asyncio
from dataclasses import asdict, replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.agent.tool import FunctionTool, ToolSet
try:
    from astrbot.core.astr_agent_tool_exec import FunctionToolExecutor
except ImportError:
    from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
try:
    from astrbot.core.astr_agent_run_util import run_agent
except ImportError:
    from astrbot.core.astr_agent_runtime.runner import run_agent
from astrbot.core.message.components import At, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain, ResultContentType
from astrbot.core.pipeline.process_stage import follow_up as _follow_up_module
from astrbot.core.provider.entities import LLMResponse, ProviderRequest

_ACTIVE_AGENT_RUNNERS = getattr(_follow_up_module, "_ACTIVE_AGENT_RUNNERS", None)

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    await_core_reply_post_delivery,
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
try:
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
except ImportError:
    BODY = "我先看看这事的来龙去脉。"
    OTHER = "其实我刚查了，是服务器在维护。"
    _GATE_TOOL = "companion_v2_group_participation_choose"

    def tool_round(text=BODY, *, shape="openai", media=False, decorated=None, call_id="call-1"):
        return {"text": text, "tool": _GATE_TOOL, "shape": shape, "media": media,
                "decorated": decorated, "call_id": call_id}

    def text_round(text):
        return {"text": text}

    class ParticipationTool(FunctionTool):
        def __init__(self):
            super().__init__(name=_GATE_TOOL, description="Group participation",
                             parameters={"type": "object", "properties": {}})
            self.calls = 0
            self.runner = None
            self.stop_after = False
            self.skip_after = 0

        async def call(self, context, **kwargs):
            self.calls += 1
            if self.skip_after and self.calls >= self.skip_after:
                context.context.event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["group_participation"] = {
                    "mode": "skip", "reason": "保持旁听",
                }
            if self.stop_after and self.runner is not None:
                self.runner.request_stop()
            return '{"state":"succeeded","effect":"none","payload":{}}'

    class ScriptedProvider:
        def __init__(self, rounds):
            self.rounds = list(rounds)
            self.calls = 0
            self.responses = []
            self.provider_config = {"id": "scripted-model", "modalities": ["text"]}

        def get_model(self):
            return "scripted-model"

        def _next(self):
            spec = self.rounds[min(self.calls, len(self.rounds) - 1)]
            self.calls += 1
            return spec

        def _response(self, spec, *, is_chunk=False):
            text = spec.get("text") or ""
            chain = None
            if spec.get("media"):
                parts = [Plain(text)] if text else []
                parts.append(Image(file="fixture.png"))
                chain = MessageChain(chain=parts)
            elif spec.get("decorated") == "at":
                parts = [Plain(text)] if text else []
                parts.append(At(qq="12345"))
                chain = MessageChain(chain=parts)
            elif spec.get("decorated") == "reply":
                parts = [Plain(text)] if text else []
                parts.append(Reply(id="quoted-1"))
                chain = MessageChain(chain=parts)
            elif text and spec.get("shape") == "gemini":
                chain = MessageChain(chain=[Plain(text)])
            tool = spec.get("tool")
            response = LLMResponse(
                role=spec.get("role") or ("tool" if tool and spec.get("shape") != "anthropic" else "assistant"),
                completion_text="" if chain is not None else text,
                result_chain=chain,
                tools_call_name=[tool] if tool else [],
                tools_call_args=[{}] if tool else [],
                tools_call_ids=[spec.get("call_id") or "call-1"] if tool else [],
                reasoning_content=spec.get("reasoning"),
                is_chunk=is_chunk,
                id="scripted-%d" % self.calls,
            )
            self.responses.append(response)
            return response

        async def text_chat(self, **_):
            spec = self._next()
            if spec.get("raise"):
                raise spec["raise"]
            return self._response(spec)

        async def text_chat_stream(self, **_):
            spec = self._next()
            if spec.get("raise"):
                raise spec["raise"]
            fragments = spec.get("fragments")
            if fragments is None:
                fragments = [spec["text"]] if spec.get("text") and not spec.get("media") else []
            for fragment in fragments:
                yield self._response({**spec, "text": fragment, "media": False}, is_chunk=True)
            yield self._response({**spec, "text": ""})

    class GateEvent:
        def __init__(self, *, buffered=True):
            self.unified_msg_origin = "test:turn-gate"
            self.platform_meta = NS(name="aiocqhttp", id="qq-main")
            self.sent = []
            self.result = None
            self.stopped = False
            self.trace = NS(record=lambda *args, **kwargs: None)
            self._extra = {"enable_streaming": False} if buffered else {}

        def get_extra(self, key, default=None):
            return self._extra.get(key, default)

        def set_extra(self, key, value):
            self._extra[key] = value

        def get_platform_name(self):
            return self.platform_meta.name

        def get_platform_id(self):
            return self.platform_meta.id

        def is_stopped(self):
            return self.stopped

        def set_result(self, result):
            self.result = result

        def get_result(self):
            return self.result

        def clear_result(self):
            self.result = None

        async def send(self, message):
            self.sent.append(message)

        async def send_streaming(self, *args, **kwargs):
            self.sent.append(args)

    def plain_text(chain):
        getter = getattr(chain, "get_plain_text", None)
        return getter() if callable(getter) else ""


def _register_active_runner(test_case, event, wrapper, runner):
    if isinstance(_ACTIVE_AGENT_RUNNERS, dict):
        _ACTIVE_AGENT_RUNNERS[event.unified_msg_origin] = runner
        test_case.addCleanup(_ACTIVE_AGENT_RUNNERS.pop, event.unified_msg_origin, None)
    wrapper.context._output_turn = NS(session=NS(_runner=runner))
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
            # Both whole and each with voice_and_text stream incrementally;
            # whole-reply voice synthesizes in the per-session background task.
            self.assertFalse(core_stream_requires_buffering(event))

        # voice_only, whole+before_text, and explicit voice_inline_sync still buffer.
        for extra_policy, extra_prepared in (
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole", delivery_mode="voice_only"), {}),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole", position="before_text"), {}),
            (VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole"), {"voice_inline_sync": True}),
        ):
            ev_buf = self._event()
            prep_buf = {
                "channel": "private",
                "event_id": "voice-buf",
                "voice_reply_policy": extra_policy,
                "segmentation_settings": {
                    **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental", llm_controlled=True)),
                    "part_gap_mode": "fixed", "part_gap_ms": 0,
                },
                **extra_prepared,
            }
            prepare_core_reply_event(ev_buf, prep_buf, authorize=_allow)
            prepare_core_reply_voice(ev_buf)
            prepare_core_reply_segmentation(ev_buf)
            prepare_core_reply_streaming_boundary(ev_buf)
            self.assertIsNone(ev_buf.get_extra("enable_streaming"))
            self.assertTrue(core_stream_requires_buffering(ev_buf))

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
        # Text bubbles return immediately without blocking on reaction retrieval.
        texts = [args[0].get_plain_text() for args, _ in event.sent if args[0].get_plain_text()]
        self.assertEqual(texts, ["第一句！", "第二句！"])
        await await_core_reply_post_delivery(event, timeout=2.0)
        images = [c for args, _ in event.sent for c in args[0].chain if isinstance(c, Image)]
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
        tts_started = asyncio.Event()
        allow_tts_finish = asyncio.Event()

        async def fake_voice(_context, speech, **_kwargs):
            spoken_calls.append(str(speech))
            tts_started.set()
            await asyncio.wait_for(allow_tts_finish.wait(), 2.0)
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
        # Upstream SSE is untouched AND incremental text streaming is unlocked!
        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertFalse(core_stream_requires_buffering(event))

        first_bubble_sent = asyncio.Event()
        release_second = asyncio.Event()
        orig_send = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_original_send"]

        async def tracking_send(*args, **kwargs):
            res = await orig_send(*args, **kwargs)
            if args and any(isinstance(c, Plain) for c in getattr(args[0], "chain", ())):
                first_bubble_sent.set()
            return res

        event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_original_send"] = tracking_send

        async def upstream():
            yield MessageChain(chain=[Plain("<pc_tts>第一句！</pc_tts>\n" + MARKER + "\n")])
            await asyncio.wait_for(release_second.wait(), 2.0)
            yield MessageChain(chain=[Plain("<pc_tts>第二句！</pc_tts><pc_meta>{\"ok\":1}</pc_meta>")])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            stream_task = asyncio.create_task(event.send_streaming(upstream(), use_fallback=True))
            # Bubble 1 MUST flush live before chunk 2 arrives!
            await asyncio.wait_for(first_bubble_sent.wait(), 2.0)
            self.assertEqual([c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)], ["第一句！"])
            self.assertEqual(spoken_calls, [])
            release_second.set()
            # send_streaming MUST return immediately while whole-reply TTS is still running!
            await asyncio.wait_for(stream_task, 2.0)
            await asyncio.wait_for(tts_started.wait(), 2.0)
            sent_plains = [c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)]
            self.assertEqual(sent_plains, ["第一句！", "第二句！"])
            self.assertEqual([c for args, _ in event.sent for c in args[0].chain if isinstance(c, Record)], [])
            allow_tts_finish.set()
            await await_core_reply_post_delivery(event, timeout=2.0)

        # Synthesized ONCE for the whole reply and delivered right after text!
        self.assertEqual(spoken_calls, ["第一句！\n第二句！"])
        sent_records = [c for args, _ in event.sent for c in args[0].chain if isinstance(c, Record)]
        self.assertEqual(len(sent_records), 1)
        self.assertNotIn("pc_meta", "".join(sent_plains))

    async def test_incremental_whole_ja_translation_fishaudio_and_ordered_post_delivery(self):
        event = self._event()
        event.unified_msg_origin = "onebot:GroupMessage:ordered-session-1"
        spoken_calls = []
        tts_gate = asyncio.Event()
        sticker_bytes = b"\x89PNG\r\n\x1a\nordered-sticker"
        semantic = NS(
            store=NS(settings=lambda: {
                "reactions_delivery_mode": "separate_after",
                "reactions_image_format": "png",
                "timeout_seconds": 5.0,
                "vision_review": False,
            }),
            reactions=NS(
                search_native=AsyncMock(return_value={"items": [{"review": {"state": "pass", "code": "ok"}}]}),
                native_images=lambda *_args: [NS(content=sticker_bytes, descriptor=NS(content_hash="hash-ja"))],
                mark_reply_returned=lambda *_args: None,
            ),
            app=NS(now=lambda: None),
        )

        async def fake_voice(_context, speech, **kwargs):
            spoken_calls.append((str(speech), getattr(speech, "lang", ""), kwargs.get("instructions", "")))
            await asyncio.wait_for(tts_gate.wait(), 2.0)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        voice_policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            language="ja",
            foreign_text_mode="translation",
            direction_mode="fishaudio",
        )
        prepared = {
            "channel": "group",
            "event_id": "ja-whole-ordered",
            "reaction_reply_enabled": True,
            "context": NS(scope=NS(kind=NS(value="group"))),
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
            message = await prepare_core_reaction_message(
                event, message, authorize=authorize, segment_index=index, segment_count=count,
            )
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=fake_voice, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare_send)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_reaction_reply"] = {
            "semantic": semantic,
            "context": prepared["context"],
            "turn_id": "turn-ja-1",
            "capable": True,
            "enabled": True,
            "reason": "",
        }
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        self.assertFalse(core_stream_requires_buffering(event))

        async def upstream():
            yield MessageChain(chain=[Plain("<pc_instr>gentle tone</pc_instr>\n<pc_tts lang=\"ja\">[softly] おやす")])
            yield MessageChain(chain=[Plain("み。</pc_tts>晚安呀。\n" + MARKER + "\n")])
            yield MessageChain(chain=[Plain('<pc_tts lang="ja">[whisper] また明日。</pc_tts>明天见！<pc_reaction_expression>{"intent":"晚安挥手"}</pc_reaction_expression>')])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            await asyncio.wait_for(event.send_streaming(upstream(), use_fallback=True), 2.0)
            self.assertEqual([c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)], ["晚安呀。", "明天见！"])
            tts_gate.set()
            await await_core_reply_post_delivery(event, timeout=2.0)

        kinds = [type(args[0].chain[0]).__name__ for args, _ in event.sent if args[0].chain]
        self.assertEqual(kinds, ["Plain", "Plain", "Record", "Image"])
        self.assertEqual(spoken_calls, [("[softly] おやすみ。\n[whisper] また明日。", "ja", "gentle tone")])
        all_visible = "".join(c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain))
        self.assertNotIn("おやすみ", all_visible)
        self.assertNotIn("[softly]", all_visible)
        self.assertNotIn("[whisper]", all_visible)
        self.assertNotIn("pc_tts", all_visible)
        self.assertNotIn("pc_instr", all_visible)

    async def test_per_session_post_delivery_queue_orders_turns_without_blocking_next_text(self):
        events = []
        turn1_tts_gate = asyncio.Event()
        delivery_order = []

        for idx in (1, 2):
            ev = self._event()
            ev.unified_msg_origin = "onebot:GroupMessage:shared-order-session"

            async def make_voice(_ctx, speech, *, turn_idx=idx, **_kw):
                if turn_idx == 1:
                    await asyncio.wait_for(turn1_tts_gate.wait(), 2.0)
                return {"type": "record", "data": {"file": f"base64://V{turn_idx}"}}

            vp = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", segment_mode="whole")
            prep = {
                "channel": "group",
                "event_id": f"order-{idx}",
                "context": NS(scope=NS(kind=NS(value="group"))),
                "voice_reply_policy": vp,
                "segmentation_settings": {
                    **asdict(SegmentationPolicy(enabled=True, llm_controlled=True, streaming_mode="incremental", min_segment_chars=1)),
                    "part_gap_mode": "fixed", "part_gap_ms": 0,
                },
            }

            async def make_prepare(current, message, authorize, s_idx, s_cnt, *, e=ev, fn=make_voice):
                return await prepare_core_reply_voice_message(
                    e, current, message, renderer=fn, delivery=None,
                    authorize=authorize, segment_index=s_idx, segment_count=s_cnt,
                )

            prepare_core_reply_event(ev, prep, authorize=_allow, prepare_send=make_prepare)
            orig = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_original_send"]

            async def spy_send(msg, *args, _orig=orig, _t=idx, **kwargs):
                tag = "voice" if any(isinstance(c, Record) for c in getattr(msg, "chain", ())) else "text"
                delivery_order.append((_t, tag))
                return await _orig(msg, *args, **kwargs)

            ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_original_send"] = spy_send
            prepare_core_reply_segmentation(ev)
            prepare_core_reply_streaming_boundary(ev)
            events.append(ev)

        async def stream_turn(label):
            yield MessageChain(chain=[Plain(f"<pc_tts>{label}</pc_tts>")])

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            await asyncio.wait_for(events[0].send_streaming(stream_turn("第一轮"), use_fallback=True), 2.0)
            await asyncio.wait_for(events[1].send_streaming(stream_turn("第二轮"), use_fallback=True), 2.0)
            self.assertEqual(delivery_order, [(1, "text"), (2, "text")])
            turn1_tts_gate.set()
            await await_core_reply_post_delivery(events[0], timeout=2.0)
            await await_core_reply_post_delivery(events[1], timeout=2.0)

        self.assertEqual(delivery_order, [(1, "text"), (2, "text"), (1, "voice"), (2, "voice")])

    async def test_async_whole_voice_failure_degrades_gracefully_and_inline_sync_opt_in_works(self):
        # 1. Async whole voice exception degrades cleanly without breaking delivered text.
        event = self._event()

        async def broken_voice(*_args, **_kwargs):
            raise RuntimeError("tts backend boom")

        vp = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", segment_mode="whole")
        prep = {
            "channel": "private",
            "event_id": "voice-err-1",
            "context": NS(scope=NS(kind=NS(value="private"))),
            "voice_reply_policy": vp,
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, llm_controlled=True, streaming_mode="incremental", min_segment_chars=1)),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }

        async def prepare_broken(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=broken_voice, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(event, prep, authorize=_allow, prepare_send=prepare_broken)
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)

        async def stream_ok():
            yield MessageChain(chain=[Plain("<pc_tts>你好呀。</pc_tts>")])

        await event.send_streaming(stream_ok(), use_fallback=True)
        await await_core_reply_post_delivery(event, timeout=2.0)
        self.assertEqual([c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)], ["你好呀。"])
        self.assertEqual([c for args, _ in event.sent for c in args[0].chain if isinstance(c, Record)], [])

        # 2. Explicit voice_inline_sync=True preserves synchronous buffered whole voice.
        ev_sync = self._event()
        sync_spoken = []

        async def ok_voice(_ctx, speech, **_kw):
            sync_spoken.append(str(speech))
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        prep_sync = {**prep, "event_id": "voice-sync-1", "voice_inline_sync": True}

        async def prepare_sync(current, message, authorize, index, count):
            return await prepare_core_reply_voice_message(
                ev_sync, current, message, renderer=ok_voice, delivery=None,
                authorize=authorize, segment_index=index, segment_count=count,
            )

        prepare_core_reply_event(ev_sync, prep_sync, authorize=_allow, prepare_send=prepare_sync)
        prepare_core_reply_segmentation(ev_sync)
        prepare_core_reply_streaming_boundary(ev_sync)
        self.assertTrue(core_stream_requires_buffering(ev_sync))
        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0):
            await ev_sync.send_streaming(stream_ok(), use_fallback=True)
        self.assertEqual(sync_spoken, ["你好呀。"])
        self.assertEqual(len([c for args, _ in ev_sync.sent for c in args[0].chain if isinstance(c, Record)]), 1)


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
        _register_active_runner(self, event, wrapper, runner)

        chains = [chain async for chain in run_agent(runner, max_step=8, show_tool_use=False, stream_to_general=False)]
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
        _register_active_runner(self, event, wrapper, runner)

        seen = []

        async def consume():
            async for chain in run_agent(runner, max_step=8, show_tool_use=False, stream_to_general=False):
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

    async def test_incremental_turn_with_tools_streams_immediately_when_laya_tool_need_is_none(self):
        event = GateEvent(buffered=False)
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "group",
            "event_ref": "inc-laya-no-tool",
            "laya_decision": {
                "status": "ok",
                "applied_decision": {"tool_need": "none", "reply_form": "text"},
            },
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
            provider_config = {"id": "pausing-tools"}

            def get_model(self):
                return "test-model"

            async def text_chat_stream(self, **_):
                from astrbot.core.provider.entities import LLMResponse
                yield LLMResponse(role="assistant", completion_text="早安！",
                                  result_chain=MessageChain().message("早安！"),
                                  is_chunk=True, id="s-laya")
                await asyncio.wait_for(release_chunk2.wait(), 2.0)
                yield LLMResponse(role="assistant", completion_text="今天开心吗？",
                                  result_chain=MessageChain().message("今天开心吗？"),
                                  is_chunk=True, id="s-laya")
                yield LLMResponse(role="assistant", completion_text="早安！今天开心吗？",
                                  is_chunk=False, id="s-laya")

        tool = ParticipationTool()
        request = ProviderRequest(prompt="早安", func_tool=ToolSet(tools=[tool]), contexts=[])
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
        tool.runner = runner
        _register_active_runner(self, event, wrapper, runner)

        seen = []

        async def consume():
            async for chain in run_agent(runner, max_step=8, show_tool_use=False, stream_to_general=False):
                text = plain_text(chain)
                if text:
                    seen.append(text)
                    chunk1_seen.set()

        consumer = asyncio.create_task(consume())
        await asyncio.wait_for(chunk1_seen.wait(), 2.0)
        self.assertEqual(seen, ["早安！"])
        self.assertFalse(gate_holder["state"]["hold_fragments"])
        release_chunk2.set()
        await asyncio.wait_for(consumer, 2.0)

    async def test_incremental_turn_with_tools_adaptively_releases_prose_crossing_threshold(self):
        event = GateEvent(buffered=False)
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "group",
            "event_ref": "inc-adaptive-prose",
            "segmentation_settings": {
                **asdict(SegmentationPolicy(enabled=True, streaming_mode="incremental", llm_controlled=True)),
                "part_gap_mode": "fixed", "part_gap_ms": 0,
            },
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)

        chunk1_seen = asyncio.Event()
        release_chunk2 = asyncio.Event()

        class PausingMultiBubbleProvider:
            provider_config = {"id": "pausing-adaptive"}

            def get_model(self):
                return "test-model"

            async def text_chat_stream(self, **_):
                from astrbot.core.provider.entities import LLMResponse
                yield LLMResponse(role="assistant", completion_text="第一句呀！\n" + MARKER + "\n",
                                  result_chain=MessageChain().message("第一句呀！\n" + MARKER + "\n"),
                                  is_chunk=True, id="s-adapt")
                await asyncio.wait_for(release_chunk2.wait(), 2.0)
                yield LLMResponse(role="assistant", completion_text="第二句！",
                                  result_chain=MessageChain().message("第二句！"),
                                  is_chunk=True, id="s-adapt")
                yield LLMResponse(role="assistant", completion_text="第一句呀！\n" + MARKER + "\n第二句！",
                                  is_chunk=False, id="s-adapt")

        tool = ParticipationTool()
        request = ProviderRequest(prompt="聊聊", func_tool=ToolSet(tools=[tool]), contexts=[])
        wrapper = NS(context=NS(event=event), messages=[], tool_call_timeout=5)

        class Hooks(BaseAgentRunHooks):
            async def on_agent_begin(self, run_context):
                observe_core_tool_dispatch_begin(event, run_context)
                install_core_reply_turn(event, run_context)

            async def on_agent_done(self, run_context, response):
                await close_core_reply_turn(event, response, release=True)
                restore_core_tool_dispatch(event, run_context)

        runner = ToolLoopAgentRunner()
        await runner.reset(PausingMultiBubbleProvider(), request, wrapper, FunctionToolExecutor(), Hooks(), streaming=True)
        tool.runner = runner
        _register_active_runner(self, event, wrapper, runner)

        seen = []

        async def consume():
            async for chain in run_agent(runner, max_step=8, show_tool_use=False, stream_to_general=False):
                text = plain_text(chain)
                if text:
                    seen.append(text)
                    chunk1_seen.set()

        consumer = asyncio.create_task(consume())
        await asyncio.wait_for(chunk1_seen.wait(), 2.0)
        self.assertIn("第一句呀！", "".join(seen))
        release_chunk2.set()
        await asyncio.wait_for(consumer, 2.0)
        self.assertEqual("".join(seen), "第一句呀！\n" + MARKER + "\n第二句！")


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

            def get_model(self):
                return "core-stream-model"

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


class StreamingFilterEdgeAndShutdownTests(unittest.IsolatedAsyncioTestCase):
    """Regression guards for code fences, Markdown links, mixed media, shutdown drain, and intent bundle."""

    def test_streaming_voice_filter_preserves_cross_and_same_chunk_code_fences(self):
        from astrbot_host.core_reply_segmentation import _StreamingVoiceProtocolFilter
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy

        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", direction_mode="fishaudio")

        # Scenario A: unclosed bracket before cross-chunk code fence must not teleport inside fence.
        flt_a = _StreamingVoiceProtocolFilter(policy)
        out_a = (
            flt_a.feed("看下[说明")
            + flt_a.feed("\n```python\nx = 1\n")
            + flt_a.feed("```\n结束")
            + flt_a.finish()
        )
        self.assertEqual(out_a, "看下[说明\n```python\nx = 1\n```\n结束")

        # Scenario B: same-chunk code fence must preserve '[sigh]' inside code while stripping outside.
        flt_b = _StreamingVoiceProtocolFilter(policy)
        out_b = (
            flt_b.feed("前面[sigh]\n```python\nprint('[sigh]')\n```\n后面[sigh]")
            + flt_b.finish()
        )
        self.assertEqual(out_b, "前面\n```python\nprint('[sigh]')\n```\n后面")

        # Scenario C: fence marker split across chunk boundaries and tilde fences.
        flt_c = _StreamingVoiceProtocolFilter(policy)
        out_c = (
            flt_c.feed("看下[pause]\n``")
            + flt_c.feed("`python\nmsg = '[pause]'\n``")
            + flt_c.feed("`\n~~~bash\necho '[sigh]'\n~~~\n完[sigh]")
            + flt_c.finish()
        )
        self.assertEqual(out_c, "看下\n```python\nmsg = '[pause]'\n```\n~~~bash\necho '[sigh]'\n~~~\n完")

    def test_streaming_cue_stripper_preserves_markdown_links_double_brackets_and_decodes_html_entities(self):
        from astrbot_host.core_reply_segmentation import _StreamingCueStripper
        from companion_v2.conversation.voice_markup import strip_performance_controls

        samples = (
            "点这里[pause](https://example.com)继续",
            "点这里[pause] (https://example.com)继续",
            "保留[[sigh]]与[[pause]]不吞字",
            "前面&#60;sigh&#62;中间&#x3c;pause&#x3e;后面&#X3C;breath&#X3E;结束",
            "普通&符号与&amp;保留，[sigh]删除",
        )
        for sample in samples:
            expected = strip_performance_controls(sample)
            with self.subTest(mode="whole", sample=sample):
                stripper = _StreamingCueStripper(strip_performance_controls)
                self.assertEqual(stripper.feed(sample) + stripper.flush(), expected)
            with self.subTest(mode="char_by_char", sample=sample):
                stripper = _StreamingCueStripper(strip_performance_controls)
                got = "".join(stripper.feed(ch) for ch in sample) + stripper.flush()
                self.assertEqual(got, expected)

    async def test_mixed_non_plain_components_keep_protocol_filter_active(self):
        from astrbot.core.message.components import Image

        for has_voice in (False, True):
            with self.subTest(has_voice=has_voice):
                event = FakeEvent()
                event.get_platform_name = lambda: "aiocqhttp"
                event.get_result = lambda: NS(result_content_type=NS(name="STREAMING_RESULT"))
                event.unified_msg_origin = "onebot:GroupMessage:mixed-stream"
                event.get_platform_id = lambda: "onebot"
                prepared = {
                    "channel": "group",
                    "event_id": f"mixed-{has_voice}",
                    "context": NS(scope=NS(kind=NS(value="group"))),
                    "segmentation_settings": {
                        **asdict(SegmentationPolicy(
                            enabled=True, llm_controlled=True, streaming_mode="incremental",
                            min_segment_chars=1, max_segments=6,
                        )),
                        "part_gap_mode": "fixed", "part_gap_ms": 0,
                    },
                }
                if has_voice:
                    prepared["voice_reply_policy"] = VoiceReplyPolicy(
                        generation_mode="model_tag", trigger_mode="always",
                        segment_mode="whole", direction_mode="fishaudio",
                    )

                prepare_core_reply_event(event, prepared, authorize=_allow)
                prepare_core_reply_segmentation(event)
                prepare_core_reply_streaming_boundary(event)

                async def upstream():
                    yield MessageChain(chain=[Plain("前半段[说明")])
                    yield MessageChain(chain=[Image.fromBytes(b"\x89PNG\r\n\x1a\n")])
                    yield MessageChain(chain=[Plain('后半段[sigh]<pc_meta>{"closing":true}</pc_meta>')])

                await asyncio.wait_for(event.send_streaming(upstream(), use_fallback=True), 2.0)
                plains = [c.text for args, _ in event.sent for c in args[0].chain if isinstance(c, Plain)]
                joined = "".join(plains)
                self.assertIn("前半段[说明", joined)
                self.assertIn("后半段", joined)
                self.assertNotIn("pc_meta", joined)
                self.assertNotIn("closing", joined)
                if has_voice:
                    self.assertNotIn("[sigh]", joined)
                self.assertTrue(any(isinstance(c, Image) for args, _ in event.sent for c in args[0].chain))

    async def test_drain_or_cancel_post_delivery_chains_cleans_up_pending_tasks(self):
        from astrbot_host.core_reply import (
            _SESSION_POST_DELIVERY_CHAINS,
            drain_or_cancel_post_delivery_chains,
            enqueue_session_post_delivery,
        )

        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def stuck_delivery():
            started.set()
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        event = NS(unified_msg_origin="onebot:PrivateMessage:drain-test-session")
        state = {}
        task = enqueue_session_post_delivery(event, state, stuck_delivery)
        await asyncio.wait_for(started.wait(), 1.0)
        self.assertIn("onebot:PrivateMessage:drain-test-session", _SESSION_POST_DELIVERY_CHAINS)

        drained = await drain_or_cancel_post_delivery_chains(timeout=0.05)
        self.assertGreaterEqual(drained, 1)
        self.assertTrue(task.cancelled() or task.done())
        self.assertTrue(cancelled.is_set())
        self.assertEqual(len(_SESSION_POST_DELIVERY_CHAINS), 0)

    async def test_synthesize_deferred_whole_voice_forwards_turn_intent_bundle(self):
        from astrbot_host.core_reply_voice import synthesize_deferred_whole_voice
        from companion_v2.conversation.multimodal_gate import GateDecision
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy

        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always", segment_mode="whole")

        # 1) Standalone baseline honors laya_turn_bundle text_only and distressed suppression.
        for label, bundle_kwargs in (
            ("text_only", {"media_request": "text_only", "turn_posture": "casual"}),
            ("distressed", {"media_request": "none", "turn_posture": "distressed"}),
        ):
            with self.subTest(case=label):
                core = {}
                event = NS(get_extra=lambda k, default=None, c=core: c if k == CORE_REPLY_CONTEXT_EXTRA else default)
                bundle = TurnIntentBundle(
                    source="laya_bundle",
                    evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need"),
                    **bundle_kwargs,
                )
                prepared = {
                    "event_ref": f"deferred-{label}",
                    "voice_reply_policy": policy,
                    "native_input": NS(text="你好"),
                    "laya_turn_bundle": bundle,
                }
                rendered = []

                async def fake_renderer(*_args, **_kwargs):
                    rendered.append(1)
                    return {"type": "record", "data": {"file": "base64://YQ=="}}

                result = await synthesize_deferred_whole_voice(
                    event,
                    prepared,
                    visible_text="我在呢。",
                    spans=((0, "我在呢。"),),
                    renderer=fake_renderer,
                    delivery=None,
                    authorize=AsyncMock(),
                )
                self.assertIsNone(result)
                self.assertEqual(rendered, [])
                self.assertEqual(core["_voice_reply_diagnostics"][-1]["state"], "multimodal_gate_suppressed")

        # 2) When evaluate_voice_delivery_gate accepts turn_intent_bundle, it is passed explicitly.
        captured_kwargs = {}

        def fake_bundle_aware_gate(**kwargs):
            captured_kwargs.update(kwargs)
            return GateDecision(False, "laya_bundle_text_only", "laya_turn_bundle", "auto_jev")

        core = {}
        event = NS(get_extra=lambda k, default=None, c=core: c if k == CORE_REPLY_CONTEXT_EXTRA else default)
        bundle = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("turn_posture", "media_request", "turn_tone", "memory_recall_need"),
            media_request="text_only",
        )
        prepared = {
            "event_ref": "deferred-kwarg-pass",
            "voice_reply_policy": policy,
            "native_input": NS(text="普通问候"),
            "laya_turn_bundle": bundle,
        }
        with patch("astrbot_host.core_reply_voice.evaluate_voice_delivery_gate", side_effect=fake_bundle_aware_gate):
            result = await synthesize_deferred_whole_voice(
                event,
                prepared,
                visible_text="你好呀。",
                spans=((0, "你好呀。"),),
                renderer=AsyncMock(),
                delivery=None,
                authorize=AsyncMock(),
            )
        self.assertIsNone(result)
        self.assertIs(captured_kwargs.get("turn_intent_bundle"), bundle)


if __name__ == "__main__":
    unittest.main()
