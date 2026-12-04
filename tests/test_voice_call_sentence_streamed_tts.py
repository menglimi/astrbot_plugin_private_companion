"""Tests for voice-call sentence-streamed LLM -> 2-worker ordered TTS pipeline."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock
import wave

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot data path
from astrbot_host.native_extensions.together.activity_methods import TogetherActivityMethods
from astrbot_host.native_extensions.together.media_methods import TogetherMediaMethods
from astrbot_host.native_extensions.together.model_methods import TogetherModelMethods
from astrbot_host.native_extensions.together.rooms_methods import TogetherRoomsMethods
from astrbot_host.native_extensions.together.settings_methods import TogetherSettingsMethods
from astrbot_host.native_extensions.together.speech_methods import TogetherSpeechMethods
from astrbot_host.native_extensions.together.stream_tts import (
    SentenceChunker,
    StreamProtocolFilter,
    StreamingTtsPipeline,
    SynthesizedSentence,
)
from companion_v2.together.models import RoomSession


class _FakeTogetherRuntime(
    TogetherModelMethods,
    TogetherMediaMethods,
    TogetherActivityMethods,
    TogetherRoomsMethods,
    TogetherSpeechMethods,
    TogetherSettingsMethods,
):
    pass


class _SocketRecorder:
    closed = False

    def __init__(self) -> None:
        self.payloads: list[dict] = []
        self.timestamps: list[tuple[str, float]] = []

    async def send_json(self, payload, **kwargs):
        item = dict(payload)
        self.payloads.append(item)
        self.timestamps.append((str(item.get("type") or ""), time.perf_counter()))


def _write_wav(path: Path, *, samples: int = 160) -> Path:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * samples)
    path.write_bytes(buf.getvalue())
    return path


class StreamProtocolFilterTests(unittest.TestCase):
    def test_strips_think_pc_tags_together_actions_and_code_fences_across_char_splits(self):
        raw = (
            "<think>先想一下 a < 5 的推理过程</think>"
            "今天天气真不错！"
            "```python\nprint('secret')\n```"
            "晚上一起散步吧。"
            "<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name=\"example\">"
            "<｜｜DSML｜｜ parameter name=\"topic\">内部工具参数</｜｜DSML｜｜ parameter>"
            "</｜｜DSML｜｜ invoke></｜｜DSML｜｜ calls>"
            "<pc_meta>{\"closing\":false,\"state_delta\":{\"needs_maintain\":false}}</pc_meta>"
            "<pc_reaction_expression>happy</pc_reaction_expression>"
            "<pc_closing/>"
            "<together-call action=\"hangup\" token=\"tok123\" />"
            "<together-work-state>{\"status\":\"in_progress\"}</together-work-state>"
        )
        # Feed 1 character at a time to stress-test every partial tag boundary.
        flt = StreamProtocolFilter()
        emitted = [flt.feed(ch) for ch in raw]
        emitted.append(flt.flush())
        result = "".join(emitted)
        self.assertIn("今天天气真不错！", result)
        self.assertIn("晚上一起散步吧。", result)
        for forbidden in (
            "推理过程",
            "内部工具参数",
            "secret",
            "pc_meta",
            "closing",
            "happy",
            "together-call",
            "tok123",
            "in_progress",
            "think",
        ):
            self.assertNotIn(forbidden, result)

    def test_honors_pc_tts_direct_multilingual_without_double_speaking_translation(self):
        raw = "<pc_tts>おはよう！今日もいい天気だね。</pc_tts>早安！今天天气也很好呢。"
        flt = StreamProtocolFilter()
        parts = [flt.feed(raw[i:i + 4]) for i in range(0, len(raw), 4)]
        parts.append(flt.flush())
        spoken = "".join(parts)
        self.assertTrue(flt.used_direct_tts)
        self.assertEqual(spoken, "おはよう！今日もいい天気だね。")
        self.assertNotIn("早安", spoken)

    def test_preserves_literal_less_than_and_drops_truncated_protocol_tail(self):
        flt = StreamProtocolFilter()
        out = flt.feed("温度 < 5 度的时候要穿厚点。<pc_meta>{\"closing\":tr") + flt.flush()
        self.assertEqual(out, "温度 < 5 度的时候要穿厚点。")


class SentenceChunkerTests(unittest.TestCase):
    def test_cjk_english_japanese_punctuation_and_min_length_guard(self):
        chunker = SentenceChunker()
        # Tiny fragment "嗯。" (< min_units) merges with the following sentence instead of chopping.
        s1 = chunker.feed("嗯。")
        self.assertEqual(s1, [])
        s2 = chunker.feed("今天天气真不错！")
        self.assertEqual(s2, ["嗯。今天天气真不错！"])
        # English with decimal and abbreviation must not split prematurely.
        s3 = chunker.feed("Dr. Smith checked version 7.5.2 carefully. Next we walk to the park! ")
        self.assertEqual(
            s3,
            [
                "Dr. Smith checked version 7.5.2 carefully.",
                "Next we walk to the park!",
            ],
        )
        # Japanese sentence splits cleanly on 。/？
        s4 = chunker.feed("今日のコーヒーはとても美味しいね？")
        self.assertEqual(s4, ["今日のコーヒーはとても美味しいね？"])
        self.assertEqual(chunker.flush(), [])

    def test_short_single_sentence_reply_still_flushes_at_eof(self):
        chunker = SentenceChunker()
        self.assertEqual(chunker.feed("好的！"), [])
        self.assertEqual(chunker.flush(), ["好的！"])

    def test_long_run_on_sentence_breaks_on_soft_clause_delimiter(self):
        chunker = SentenceChunker(min_units=12, soft_clause_units=40, hard_max_units=80)
        long_text = "我们今天先去书店逛一圈，再去旁边的咖啡馆坐一会儿，然后再慢慢走回家看看晚霞"
        out = chunker.feed(long_text)
        self.assertGreaterEqual(len(out), 1)
        self.assertTrue(out[0].endswith("，"))
        rest = chunker.flush()
        self.assertEqual("".join(out + rest), long_text)


class StreamingTtsPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_worker_concurrency_and_strict_ordered_emission(self):
        in_flight = 0
        max_concurrent = 0
        emitted: list[tuple[int, str, bool, str]] = []
        s0_started = asyncio.Event()
        s1_done = asyncio.Event()

        async def synth(sentence: str, seq: int) -> SynthesizedSentence:
            nonlocal in_flight, max_concurrent
            in_flight += 1
            max_concurrent = max(max_concurrent, in_flight)
            try:
                if seq == 0:
                    s0_started.set()
                    # Hold seq=0 until seq=1 finishes, proving out-of-order synthesis still emits in order!
                    await asyncio.wait_for(s1_done.wait(), timeout=2.0)
                    await asyncio.sleep(0.01)
                elif seq == 1:
                    await asyncio.wait_for(s0_started.wait(), timeout=2.0)
                    await asyncio.sleep(0.01)
                    s1_done.set()
                else:
                    await asyncio.sleep(0.005)
                return SynthesizedSentence(seq=seq, sentence=sentence, audio_bytes=f"wav-{seq}".encode("ascii"))
            finally:
                in_flight -= 1

        async def emit(seq: int, chunk: SynthesizedSentence, is_final: bool, action: str) -> bool:
            emitted.append((seq, chunk.sentence, is_final, action))
            return True

        pipeline = StreamingTtsPipeline(synthesize_fn=synth, emit_fn=emit, max_workers=2)
        await pipeline.feed_delta("第一句稍微慢一点合成出来。")
        await pipeline.feed_delta("第二句会比第一句更快完成！")
        await pipeline.feed_delta("第三句紧随其后自然收尾。")
        summary = await pipeline.finish(after_playback_action="hangup")

        self.assertEqual(max_concurrent, 2)
        self.assertEqual([row[0] for row in emitted], [0, 1, 2])
        self.assertEqual(emitted[0][2:], (False, ""))
        self.assertEqual(emitted[1][2:], (False, ""))
        self.assertEqual(emitted[2][2:], (True, "hangup"))
        self.assertEqual(summary.audio_emitted, 3)
        self.assertTrue(summary.playback_action_queued)

    async def test_barge_in_cancellation_kills_pending_workers_under_50ms(self):
        worker_started = asyncio.Event()
        cancelled_count = 0
        emitted: list[int] = []

        async def slow_synth(sentence: str, seq: int) -> SynthesizedSentence:
            nonlocal cancelled_count
            worker_started.set()
            try:
                await asyncio.sleep(5.0)
                return SynthesizedSentence(seq=seq, sentence=sentence, audio_bytes=b"late")
            except asyncio.CancelledError:
                cancelled_count += 1
                raise

        async def emit(seq: int, chunk: SynthesizedSentence, is_final: bool, action: str) -> bool:
            emitted.append(seq)
            return True

        pipeline = StreamingTtsPipeline(synthesize_fn=slow_synth, emit_fn=emit, max_workers=2)
        await pipeline.feed_delta("这一句正在合成中还没说完呢。")
        await pipeline.feed_delta("下一句也在排队等着合成呢。")
        await asyncio.wait_for(worker_started.wait(), timeout=1.0)

        t0 = time.perf_counter()
        pipeline.cancel()
        await pipeline.aclose()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertLess(elapsed_ms, 50.0)
        self.assertGreaterEqual(cancelled_count, 1)
        self.assertEqual(emitted, [])

    async def test_pending_limit_includes_out_of_order_audio_and_releases_on_cancel(self):
        later_synthesized = asyncio.Event()

        async def synthesize(sentence, seq):
            if seq == 0:
                await asyncio.Event().wait()
            if seq == 3:
                later_synthesized.set()
            return SynthesizedSentence(seq=seq, sentence=sentence, audio_bytes=b"audio")

        pipeline = StreamingTtsPipeline(
            synthesize_fn=synthesize, emit_fn=AsyncMock(return_value=True), max_queue_size=4,
        )
        feed = asyncio.create_task(pipeline.feed_delta("这是一个足够长的句子。" * 8))
        try:
            await asyncio.wait_for(later_synthesized.wait(), timeout=1)
            self.assertEqual(pipeline.queued_count, 4)
            self.assertFalse(feed.done())
            pipeline.cancel()
            await asyncio.wait_for(feed, timeout=1)
        finally:
            await pipeline.aclose()
            await asyncio.gather(feed, return_exceptions=True)

    async def test_single_chunk_error_does_not_deadlock_subsequent_sentences(self):
        emitted: list[int] = []

        async def flaky_synth(sentence: str, seq: int) -> SynthesizedSentence:
            if seq == 1:
                raise RuntimeError("transient tts error")
            return SynthesizedSentence(seq=seq, sentence=sentence, audio_bytes=b"ok")

        async def emit(seq: int, chunk: SynthesizedSentence, is_final: bool, action: str) -> bool:
            if chunk.error is not None:
                return False
            emitted.append(seq)
            return True

        pipeline = StreamingTtsPipeline(synthesize_fn=flaky_synth, emit_fn=emit, max_workers=2)
        await pipeline.feed_delta("第一句正常合成出来。")
        await pipeline.feed_delta("第二句模拟一次短暂失败。")
        await pipeline.feed_delta("第三句必须继续按顺序发出。")
        summary = await pipeline.finish()

        self.assertEqual(emitted, [0, 2])
        self.assertEqual(summary.audio_emitted, 2)


class TogetherVoiceCallStreamingIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = TemporaryDirectory(prefix="together-stream-tts-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.socket = _SocketRecorder()
        self.runtime = _FakeTogetherRuntime()
        self.runtime.controller = None
        self.runtime.context = NS(
            get_provider_by_id=lambda _id: None,
            get_all_tts_providers=lambda: [],
            get_using_tts_provider=lambda *a, **kw: None,
        )
        self.runtime.history_turns = 12
        self.runtime.enable_memory_context = False
        self.runtime.record_visible_turns = False
        self.runtime.sync_astrbot_conversation = False
        self.runtime.custom_system_prompt = ""
        self.runtime.model_hangup_enabled = True
        self.runtime.direct_multilingual_tts = True
        self.runtime.chat_provider_id = ""
        self.runtime.vision_provider_id = ""
        self.runtime.tts_provider_id = ""
        self.runtime.tts_timeout_seconds = 30
        self.runtime.persona_id = ""
        self.runtime.config = {}
        self.runtime._background_tasks = set()
        self.runtime.rooms = {}
        self.runtime.detached_rooms = {}
        self.runtime.media_sources = {}
        self.runtime.token_usage = NS(record=lambda **kwargs: None)
        self.runtime._persona_prompt_cached = AsyncMock(return_value="你是一位温柔的陪伴者。")
        self.runtime._companion_scene_cached = lambda _uid: {}
        self.runtime._companion_realtime_voice_config = lambda: {"voice_language": "zh"}
        self.runtime._companion_voice_policy = lambda _room: None
        self.runtime._sync_short_term_realtime_continuity = AsyncMock()
        self.runtime._push_live_subtitle = AsyncMock()
        self.runtime._start_live_mouth_sync = AsyncMock()
        self.runtime._stop_live_mouth_sync = AsyncMock()

        self.room = RoomSession("room-call-stream", "ticket", "call", "u-1", self.socket)
        self.room.call_active = True
        self.room.call_tts_enabled = True
        self.runtime.rooms[self.room.room_id] = self.room

    def _make_tts_provider(self, *, delay: float = 0.01):
        calls: list[str] = []
        counter = 0

        async def get_audio(text: str) -> str:
            nonlocal counter
            calls.append(text)
            idx = counter
            counter += 1
            await asyncio.sleep(delay)
            wav_path = _write_wav(self.root / f"tts_{idx}.wav")
            return str(wav_path)

        provider = NS(meta=lambda: {"id": "mock-tts", "model": "mock-tts"}, get_audio=get_audio)
        return provider, calls

    async def test_voice_call_streams_first_audio_before_llm_completes_and_filters_protocols(self):
        tts_provider, tts_calls = self._make_tts_provider(delay=0.01)
        self.runtime._room_tts_provider = lambda room, **kw: tts_provider

        first_audio_sent = asyncio.Event()
        llm_finished_at = 0.0
        first_audio_at = 0.0
        orig_send = self.socket.send_json

        async def tracked_send(payload, **kwargs):
            nonlocal first_audio_at
            await orig_send(payload, **kwargs)
            if payload.get("type") == "audio" and not first_audio_sent.is_set():
                first_audio_at = time.perf_counter()
                first_audio_sent.set()

        self.socket.send_json = tracked_send

        action_token = self.room.call_action_token

        class _StreamingProvider:
            def meta(self):
                return {"id": "mock-stream-llm", "model": "mock-stream-llm"}

            async def text_chat_stream(self, **kwargs):
                nonlocal llm_finished_at
                for delta in (
                    "<think>这段思考绝对不能念出来。</think>",
                    "今天晚上风很轻，我们一起听听音乐吧。",
                ):
                    yield NS(completion_text=delta, is_chunk=True)
                # Wait until sentence #0 audio has ALREADY been emitted while LLM is still mid-reply!
                await asyncio.wait_for(first_audio_sent.wait(), timeout=2.0)
                for delta in (
                    "你最近有没有特别喜欢的歌呀？",
                    "<pc_meta>{\"closing\":false}</pc_meta>",
                    f"\n<together-call action=\"hangup\" token=\"{action_token}\" />",
                ):
                    yield NS(completion_text=delta, is_chunk=True)
                llm_finished_at = time.perf_counter()

            async def text_chat(self, **kwargs):
                raise AssertionError("single-shot text_chat should not be used when streaming succeeds")

        self.runtime._room_chat_provider = lambda _room: _StreamingProvider()

        await self.runtime._reply_to_user(self.room, "晚上好呀", input_source="astrbot_stt", utterance_id="turn-stream-1")

        audio_frames = [p for p in self.socket.payloads if p.get("type") == "audio"]
        self.assertEqual(len(audio_frames), 2)
        self.assertEqual([p.get("seq") for p in audio_frames], [0, 1])
        self.assertGreater(first_audio_at, 0.0)
        self.assertLess(first_audio_at, llm_finished_at)
        self.assertFalse(audio_frames[0].get("stream_final"))
        self.assertNotIn("after_playback_action", audio_frames[0])
        self.assertTrue(audio_frames[1].get("stream_final"))
        self.assertEqual(audio_frames[1].get("after_playback_action"), "hangup")
        # Neither <think> nor <pc_meta> nor <together-call> was sent to TTS.
        joined_tts = " ".join(tts_calls)
        self.assertNotIn("思考", joined_tts)
        self.assertNotIn("pc_meta", joined_tts)
        self.assertNotIn("together-call", joined_tts)
        self.assertIn("听听音乐", joined_tts)
        self.assertIn("喜欢的歌", joined_tts)
        # Room history records the full clean assistant response once.
        assistant_turns = [item for item in self.room.history if item["role"] == "assistant"]
        self.assertEqual(len(assistant_turns), 1)
        self.assertNotIn("<think>", assistant_turns[0]["content"])

    async def test_interrupt_barge_in_cancels_generation_and_pending_tts_under_50ms(self):
        tts_started = asyncio.Event()
        tts_cancelled = 0

        async def slow_audio(text: str) -> str:
            nonlocal tts_cancelled
            tts_started.set()
            try:
                await asyncio.sleep(5.0)
                return str(_write_wav(self.root / "late.wav"))
            except asyncio.CancelledError:
                tts_cancelled += 1
                raise

        self.runtime._room_tts_provider = lambda room, **kw: NS(meta=lambda: {"id": "slow-tts"}, get_audio=slow_audio)

        class _SlowStreamLLM:
            def meta(self):
                return {"id": "slow-stream-llm", "model": "slow-stream-llm"}

            async def text_chat_stream(self, **kwargs):
                yield NS(completion_text="第一句话已经发给语音合成了。", is_chunk=True)
                await asyncio.sleep(5.0)
                yield NS(completion_text="第二句话永远不应该被念出来。", is_chunk=True)

            async def text_chat(self, **kwargs):
                return NS(completion_text="unused")

        self.runtime._room_chat_provider = lambda _room: _SlowStreamLLM()

        gen_task = asyncio.create_task(
            self.runtime._reply_to_user(self.room, "讲个故事", input_source="astrbot_stt", utterance_id="turn-barge")
        )
        self.room.generation_task = gen_task
        await asyncio.wait_for(tts_started.wait(), timeout=2.0)

        t0 = time.perf_counter()
        await self.runtime.handle_room_payload(self.room, {"type": "interrupt"})
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(gen_task, timeout=1.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertLess(elapsed_ms, 50.0)
        self.assertGreaterEqual(tts_cancelled, 1)
        self.assertEqual([p for p in self.socket.payloads if p.get("type") == "audio"], [])
        self.assertTrue(any(p.get("type") == "stop_audio" and p.get("interrupted") for p in self.socket.payloads))

    async def test_direct_room_cancel_generation_kills_streaming_tts_workers_under_50ms(self):
        tts_started = asyncio.Event()
        tts_cancelled = 0

        async def slow_audio(text: str) -> str:
            nonlocal tts_cancelled
            tts_started.set()
            try:
                await asyncio.sleep(5.0)
                return str(_write_wav(self.root / "late2.wav"))
            except asyncio.CancelledError:
                tts_cancelled += 1
                raise

        self.runtime._room_tts_provider = lambda room, **kw: NS(meta=lambda: {"id": "slow-tts"}, get_audio=slow_audio)

        class _SlowStreamLLM:
            def meta(self):
                return {"id": "slow-stream-llm", "model": "slow-stream-llm"}

            async def text_chat_stream(self, **kwargs):
                yield NS(completion_text="第一句话先推入语音队列。", is_chunk=True)
                await asyncio.sleep(5.0)

            async def text_chat(self, **kwargs):
                return NS(completion_text="unused")

        self.runtime._room_chat_provider = lambda _room: _SlowStreamLLM()
        gen_task = asyncio.create_task(self.runtime._reply_to_user(self.room, "继续聊"))
        self.room.generation_task = gen_task
        await asyncio.wait_for(tts_started.wait(), timeout=2.0)

        t0 = time.perf_counter()
        self.assertTrue(self.room.cancel_generation())
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(gen_task, timeout=1.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertLess(elapsed_ms, 50.0)
        self.assertGreaterEqual(tts_cancelled, 1)
        self.assertEqual([p for p in self.socket.payloads if p.get("type") == "audio"], [])

    async def test_last_member_hangup_stops_generation_and_audio(self):
        provider_started = asyncio.Event()
        provider_cancelled = asyncio.Event()
        tts_provider, _ = self._make_tts_provider()
        self.runtime._room_tts_provider = lambda _room, **kw: tts_provider

        async def stream(**kwargs):
            try:
                provider_started.set()
                await asyncio.Event().wait()
                yield NS(completion_text="通话还在进行。", is_chunk=True)
            finally:
                provider_cancelled.set()

        self.runtime._room_chat_provider = lambda _room: NS(text_chat_stream=stream)
        self.runtime._start_room_task(self.room, self.runtime._reply_to_user(self.room, "喂"))
        task = self.room.generation_task
        try:
            await asyncio.wait_for(provider_started.wait(), timeout=1)
            await self.runtime.handle_room_payload(self.room, {"type": "call_state", "active": False})
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout=1)
            self.assertTrue(provider_cancelled.is_set())
            self.assertTrue(any(p["type"] == "stop_audio" for p in self.socket.payloads))
            self.assertFalse(any(p["type"] == "audio" for p in self.socket.payloads))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_streaming_provider_keeps_existing_recall_tool_route(self):
        tts_provider, tts_calls = self._make_tts_provider()
        self.runtime._room_tts_provider = lambda _room, **kw: tts_provider
        recall_reply = "我还记得我们之前聊过这个约定。"
        self.runtime._room_memory_tool_eligible = AsyncMock(return_value=True)
        self.runtime._generate_with_room_memory_tools = AsyncMock(return_value=recall_reply)

        async def stream(**kwargs):
            yield NS(completion_text="没有召回时的普通流式回答。", is_chunk=True)

        provider = NS(text_chat_stream=stream, text_chat=AsyncMock())
        self.runtime._room_chat_provider = lambda _room: provider
        await self.runtime._reply_to_user(self.room, "你还记得我们的约定吗？")

        self.runtime._generate_with_room_memory_tools.assert_awaited_once()
        self.assertEqual(tts_calls, [recall_reply])

    async def test_streaming_uses_selected_language_and_keeps_visible_text(self):
        self.room.call_tts_language = "ja"
        tts_provider, tts_calls = self._make_tts_provider()
        routes = []
        visible = "今天我们一起去附近散步吧。"
        spoken = "今日は近所を散歩しよう。"

        def tts_route(_room, **kwargs):
            routes.append(kwargs)
            return tts_provider

        async def stream(**kwargs):
            yield NS(completion_text=visible, is_chunk=True)

        self.runtime._room_tts_provider = tts_route
        self.runtime._translate_spoken_for_tts = AsyncMock(return_value=spoken)
        self.runtime._room_chat_provider = lambda _room: NS(text_chat_stream=stream)
        await self.runtime._reply_to_user(self.room, "下午有什么安排？")

        self.assertEqual(tts_calls, [spoken])
        self.assertEqual(routes[-1]["target_language"], "ja")
        audio = next(p for p in self.socket.payloads if p["type"] == "audio")
        self.assertEqual(audio["language"], "ja-JP")
        self.assertEqual(audio["display_text"], visible)

    async def test_pc_tts_multilingual_stream_speaks_only_target_language_and_updates_bubble(self):
        self.room.call_tts_language = "ja"
        tts_provider, tts_calls = self._make_tts_provider(delay=0.005)
        self.runtime._room_tts_provider = lambda room, **kw: tts_provider

        class _DirectTtsStreamLLM:
            def meta(self):
                return {"id": "multi-stream-llm", "model": "multi-stream-llm"}

            async def text_chat_stream(self, **kwargs):
                for part in (
                    "<pc_tts>おはよう！今日もいい天気だね。</pc_tts>",
                    "早安！今天天气也很好呢。",
                ):
                    yield NS(completion_text=part, is_chunk=True)

            async def text_chat(self, **kwargs):
                raise AssertionError("should stream")

        self.runtime._room_chat_provider = lambda _room: _DirectTtsStreamLLM()
        await self.runtime._reply_to_user(self.room, "早安")

        audio_frames = [p for p in self.socket.payloads if p.get("type") == "audio"]
        self.assertEqual(len(audio_frames), 1)
        self.assertEqual(tts_calls, ["おはよう！今日もいい天気だね。"])
        replace_frames = [p for p in self.socket.payloads if p.get("type") == "bot_text" and p.get("replace_stream_bubble")]
        self.assertEqual(len(replace_frames), 1)
        self.assertEqual(replace_frames[0]["text"], "早安！今天天气也很好呢。")

    async def test_graceful_fallback_when_provider_does_not_support_streaming(self):
        tts_provider, tts_calls = self._make_tts_provider(delay=0.005)
        self.runtime._room_tts_provider = lambda room, **kw: tts_provider

        class _NonStreamingProvider:
            def meta(self):
                return {"id": "non-stream-llm", "model": "non-stream-llm"}

            async def text_chat(self, **kwargs):
                return NS(completion_text="不支持流式的时候也能平滑单次合成。")

        self.runtime._room_chat_provider = lambda _room: _NonStreamingProvider()

        await self.runtime._reply_to_user(self.room, "你好")

        audio_frames = [p for p in self.socket.payloads if p.get("type") == "audio"]
        self.assertEqual(len(audio_frames), 1)
        self.assertEqual(tts_calls, ["不支持流式的时候也能平滑单次合成。"])

    async def test_graceful_fallback_when_stream_raises_not_implemented(self):
        tts_provider, tts_calls = self._make_tts_provider(delay=0.005)
        self.runtime._room_tts_provider = lambda room, **kw: tts_provider

        class _NotImplStreamProvider:
            def meta(self):
                return {"id": "not-impl-stream", "model": "not-impl-stream"}

            async def text_chat_stream(self, **kwargs):
                raise NotImplementedError("streaming unsupported")
                yield  # pragma: no cover

            async def text_chat(self, **kwargs):
                return NS(completion_text="流式抛出未实现时自动回退单次语音。")

        self.runtime._room_chat_provider = lambda _room: _NotImplStreamProvider()

        await self.runtime._reply_to_user(self.room, "测试回退")

        audio_frames = [p for p in self.socket.payloads if p.get("type") == "audio"]
        self.assertEqual(len(audio_frames), 1)
        self.assertEqual(tts_calls, ["流式抛出未实现时自动回退单次语音。"])

    async def test_graceful_fallback_to_browser_tts_when_no_server_tts_provider(self):
        self.runtime._room_tts_provider = lambda room, **kw: None

        class _StreamingOnlyLLM:
            def meta(self):
                return {"id": "stream-llm", "model": "stream-llm"}

            async def text_chat_stream(self, **kwargs):
                yield NS(completion_text="没有服务端语音时走浏览器朗读。", is_chunk=True)

            async def text_chat(self, **kwargs):
                return NS(completion_text="fallback")

        self.runtime._room_chat_provider = lambda _room: _StreamingOnlyLLM()

        await self.runtime._reply_to_user(self.room, "你好")

        fallbacks = [p for p in self.socket.payloads if p.get("type") == "tts_fallback"]
        self.assertEqual(len(fallbacks), 1)
        self.assertIn("浏览器朗读", fallbacks[0]["text"])


if __name__ == "__main__":
    unittest.main()
