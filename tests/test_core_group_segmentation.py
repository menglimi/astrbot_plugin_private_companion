"""Final and streaming group text keep native sends and per-part authorization."""

import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
import unittest

from astrbot.core.message.components import At, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain, MessageEventResult
from astrbot_host.core_reply import (CORE_REPLY_CONTEXT_EXTRA, activate_core_reply_delivery_guard,
                                    inject_core_reply_prompt, is_core_delivery_guard_active,
                                    prepare_core_reply_event, track_private_reply_history)
from astrbot_host.core_reply_segmentation import (
    prepare_core_reply_segmentation, prepare_core_reply_streaming_boundary, split_message,
)
from astrbot_host.core_reply_tool_dispatch import CORE_TOOL_DISPATCH_EXTRA, is_core_tool_batch_active
from astrbot_host.core_reply_perception import inject_core_reply_perception_context
from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER as MARKER
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import ReplyTextPolicy
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


FIRST, SECOND = "第一条完整的回复。", "第二条完整的回复。"


class CoreGroupSegmentationTests(unittest.IsolatedAsyncioTestCase):
    def prepare(self, *, policy=None, authorize=None, channel="group", result_type="LLM_RESULT",
                streaming=False):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        event.get_result = lambda: NS(result_content_type=NS(name=result_type))
        prepared = {"channel": channel, "event_id": "segmented-event", "prompt_instruction": "背景",
                    "segmentation_settings": {**asdict(policy or SegmentationPolicy()), "streaming": streaming,
                                              "part_gap_mode": "fixed", "part_gap_ms": 0}}

        async def allow(_):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=authorize or allow)
        prepare_core_reply_segmentation(event)
        prepare_core_reply_streaming_boundary(event)
        return event

    async def test_group_parts_keep_the_configured_gap_without_concurrent_pressure(self):
        from unittest.mock import AsyncMock, patch

        event = self.prepare(channel="group")
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_reply_segmentation"]["settings"]["part_gap_ms"] = 800
        activate_core_reply_delivery_guard(event)
        with patch("astrbot_host.core_reply_segmentation.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            await event.send(MessageChain(chain=[Plain(FIRST + SECOND)]))
            sleep_mock.assert_awaited()
            self.assertEqual(sleep_mock.await_args.args[0], 0.8)

    async def test_group_stream_parts_keep_the_configured_gap(self):
        from unittest.mock import AsyncMock, patch
        from astrbot_host.core_reply_segmentation import send_group_stream

        event = self.prepare(channel="group", streaming=True)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_group_segmentation"]["settings"].update(
            {"streaming_mode": "incremental", "part_gap_mode": "fixed", "part_gap_ms": 800})
        activate_core_reply_delivery_guard(event)

        async def chunks():
            yield FIRST
            yield SECOND

        with patch("astrbot_host.core_reply_segmentation.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            await send_group_stream(event, chunks())
            sleep_mock.assert_awaited()
            self.assertEqual(sleep_mock.await_args.args[0], 0.8)

    async def test_buffered_breeze_stream_harvests_pc_instr_and_strips_body_cues(self):
        from astrbot_host.core_reply_segmentation import send_managed_core_stream
        from astrbot_host.core_reply_voice import TURN_INSTRUCTIONS_KEY
        from companion_v2.conversation.voice_reply import VoiceReplyPolicy
        from tests.test_core_reply_voice import _production_prepare_send

        event = self.prepare(channel="private", streaming=True)
        event.get_platform_name = lambda: "telegram"
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["prepared"]["voice_reply_policy"] = VoiceReplyPolicy(
            generation_mode="model_tag", trigger_mode="always")
        core["prepared"]["voice_provider_is_breeze"] = True
        core["prepared"]["context"] = object()
        spoken = []

        async def renderer(_context, text, **_options):
            spoken.append(str(text))
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        core["prepare_send"] = _production_prepare_send(event, renderer)
        activate_core_reply_delivery_guard(event)

        # 没有 on_llm_response：流式交付是唯一的出站边界。标签外正文与朗读不同，
        # 才不会被 separate_spoken 的去重顺手抹掉 [叹气]。
        async def chunks():
            yield MessageChain([Plain("<pc_instr>语气轻快</pc_instr>\n[叹气]今天下班了。<pc_tts>好累呀[叹气]</pc_tts>")])

        await send_managed_core_stream(event, chunks())
        texts = [part.text for args, _ in event.sent for part in args[0].chain if isinstance(part, Plain)]
        self.assertTrue(texts)
        sent = "".join(texts)
        self.assertNotIn("[叹气]", sent)
        self.assertNotIn("pc_instr", sent)
        self.assertFalse(sent.startswith("\n"), sent)
        self.assertIn("今天下班了。", sent)
        self.assertEqual(core[TURN_INSTRUCTIONS_KEY], "语气轻快")
        self.assertEqual(spoken, ["好累呀[叹气]"])
        self.assertTrue(any(isinstance(part, Record) for args, _ in event.sent for part in args[0].chain))

    async def test_concurrent_group_turns_skip_inter_segment_sleep_to_prevent_interleaving(self):
        from unittest.mock import AsyncMock, patch
        from astrbot_host.core_reply_tracking import CORE_REPLY_TRACKING_EXTRA

        event = self.prepare(channel="group")
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_reply_segmentation"]["settings"]["part_gap_ms"] = 800
        admission = NS(has_concurrent_or_newer_core_turn=lambda ctx, eid: True)
        event.set_extra(CORE_REPLY_TRACKING_EXTRA, {
            "admission": admission, "context": object(), "event_id": "segmented-event",
        })
        activate_core_reply_delivery_guard(event)
        with patch("astrbot_host.core_reply_segmentation.asyncio.sleep", new_callable=AsyncMock) as sleep_mock:
            await event.send(MessageChain(chain=[Plain(FIRST + SECOND)]))
            sleep_mock.assert_not_awaited()
        self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], [FIRST, SECOND])

    async def test_final_group_reply_is_split_and_checks_each_actual_send(self):
        checks = []

        async def allow(prepared):
            checks.append(prepared)
            return Outcome.success(True)

        event = self.prepare(authorize=allow)
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain(FIRST + SECOND)]))
        self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], [FIRST, SECOND])
        self.assertEqual(len(checks), 2)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual((core["send_attempts"], core["send_returns"]), (2, 2))

    async def test_private_plugin_notice_is_untouched_and_final_reply_uses_plugin_parts(self):
        for channel in ("group", "private"):
            event = self.prepare(channel=channel)
            await event.send(FIRST + SECOND)
            self.assertEqual(event.sent, [((FIRST + SECOND,), {})])
            activate_core_reply_delivery_guard(event)
            await event.send(FIRST + SECOND)
            self.assertEqual([args[0] for args, _ in event.sent],
                             [FIRST + SECOND, FIRST, SECOND])

    async def test_same_private_window_input_ends_the_unsent_tail_and_keeps_delivered_history(self):
        from astrbot.core.agent.message import Message, TextPart
        from companion_v2.conversation.native_turns import note_private_window_input

        event = self.prepare(channel="private")
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        runtime = NS()
        scope = NS(platform="qq", account_id="account", bot_id="bot", session_id="friend")
        core["application"] = NS(runtime=runtime)
        core["prepared"]["context"] = NS(scope=scope)
        core["_reply_segmentation"]["settings"]["part_gap_ms"] = 10000
        first_sent = asyncio.Event()
        original = core["_original_send"]

        async def send(part, *args, **kwargs):
            result = await original(part, *args, **kwargs)
            first_sent.set()
            return result

        core["_original_send"] = send
        activate_core_reply_delivery_guard(event)
        # AstrBot appends the draft and runs on_agent_done before RespondStage starts.
        response = NS(role="assistant", completion_text=FIRST + SECOND)
        message = Message(role="assistant", content=[TextPart(text=response.completion_text)])
        earlier = Message(role="assistant", content=[TextPart(text="旧的回复")])
        track_private_reply_history(event, NS(messages=[earlier, message]), response)
        self.assertEqual(response.completion_text, FIRST + SECOND)
        sending = asyncio.create_task(event.send(MessageChain(chain=[Plain(FIRST + SECOND)])))
        self.addCleanup(sending.cancel)
        await asyncio.wait_for(first_sent.wait(), 1)
        at = datetime.now(timezone.utc)
        note_private_window_input(runtime, ("qq", "account", "bot", "other"), at)
        await asyncio.sleep(0)
        self.assertFalse(sending.done())
        note_private_window_input(runtime, ("qq", "account", "bot", "friend"), at)
        await asyncio.wait_for(sending, 1)
        self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], [FIRST])
        self.assertEqual((core["send_attempts"], core["send_returns"]), (1, 1))
        self.assertEqual(response.completion_text, FIRST)
        self.assertEqual(message.content[0].text, FIRST)
        self.assertEqual(earlier.content[0].text, "旧的回复")

    async def test_private_streaming_and_voice_messages_keep_host_delivery(self):
        streamed = self.prepare(channel="private", result_type="STREAMING_RESULT")
        activate_core_reply_delivery_guard(streamed)
        await streamed.send(FIRST + SECOND)
        self.assertEqual(streamed.sent, [((FIRST + SECOND,), {})])

        configured_stream = self.prepare(channel="private", streaming=True)
        self.assertIsNone(configured_stream.get_extra("enable_streaming"))
        activate_core_reply_delivery_guard(configured_stream)
        await configured_stream.send(FIRST + SECOND)
        self.assertEqual([args[0] for args, _ in configured_stream.sent], [FIRST, SECOND])

        disabled = self.prepare(channel="private", policy=SegmentationPolicy(enabled=False), streaming=True)
        self.assertIsNone(disabled.get_extra("enable_streaming"))

    async def test_disabled_segmentation_and_markdown_code_keep_complete_body(self):
        for policy, body in ((SegmentationPolicy(enabled=False), FIRST + SECOND),
                             (SegmentationPolicy(), "```python\nvalue = 1.25\nprint('hello.world')\n```")):
            event = self.prepare(policy=policy)
            activate_core_reply_delivery_guard(event)
            await event.send(body)
            self.assertEqual([args[0] for args, _ in event.sent], [body])

    async def test_unknown_first_send_never_continues_or_replays_later_parts(self):
        event = FakeEvent()
        attempted = []

        async def unknown(message):
            attempted.append(message)
            raise TimeoutError("unknown send")

        event.send = unknown
        prepared = {"channel": "group", "segmentation_settings": {**asdict(SegmentationPolicy()), "part_gap_mode": "fixed", "part_gap_ms": 0}}

        async def allow(_):
            return Outcome.success(True)

        prepare_core_reply_event(event, prepared, authorize=allow)
        prepare_core_reply_segmentation(event)
        activate_core_reply_delivery_guard(event)
        with self.assertRaises(TimeoutError):
            await event.send(FIRST + SECOND)
        await event.send(FIRST + SECOND)
        self.assertEqual(attempted, [FIRST])

    async def test_permission_revocation_between_parts_preserves_only_first_send(self):
        checks = []

        async def authorize(_):
            checks.append(True)
            return Outcome.success(True) if len(checks) == 1 else Outcome.failed("denied", "permission changed")

        event = self.prepare(authorize=authorize)
        activate_core_reply_delivery_guard(event)
        with self.assertRaises(Exception):
            await event.send(FIRST + SECOND)
        self.assertEqual([args[0] for args, _ in event.sent], [FIRST])

    async def test_buffered_and_incremental_qq_streams_send_complete_native_parts(self):
        for mode in ("buffered", "incremental"):
            event = self.prepare(policy=SegmentationPolicy(streaming_mode=mode), result_type="STREAMING_RESULT")

            async def stream():
                yield MessageChain(chain=[Plain(FIRST[:4])])
                yield MessageChain(chain=[Plain(FIRST[4:] + SECOND)])

            await event.send_streaming(stream(), use_fallback=True)
            self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], [FIRST, SECOND])
            self.assertEqual(event.streamed, [])
            core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
            self.assertEqual((core["send_attempts"], core["send_returns"]), (2, 2))
            self.assertIs(event.send.__func__, FakeEvent._send)

    async def test_split_marker_across_chunks_is_removed_and_total_limit_is_shared(self):
        event = self.prepare(policy=SegmentationPolicy(llm_controlled=True, max_segments=2, streaming_mode="incremental"), result_type="STREAMING_RESULT")

        async def stream():
            yield MessageChain(chain=[Plain("第一条完整回复\n" + MARKER[:10])])
            yield MessageChain(chain=[Plain(MARKER[10:] + "\n第二条完整回复\n" + MARKER + "\n最后补充内容")])

        await event.send_streaming(stream())
        bodies = [args[0].get_plain_text() for args, _ in event.sent]
        self.assertEqual(len(bodies), 2)
        self.assertNotIn("PRIVATE_COMPANION", "".join(bodies))
        self.assertIn("最后补充内容", bodies[-1])

    async def test_empty_control_only_stream_never_counts_a_send(self):
        event = self.prepare(result_type="STREAMING_RESULT")

        async def stream():
            yield MessageChain(chain=[Plain(MARKER)])

        await event.send_streaming(stream())
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        self.assertEqual(event.sent, [])
        self.assertEqual((core["send_attempts"], core["send_returns"]), (0, 0))

    async def test_already_segmented_native_components_keep_their_original_boundaries(self):
        event = self.prepare()
        first, second = Plain(FIRST + SECOND), Plain("宿主已拆出的另一条。")
        event.get_result = lambda: NS(chain=[first, second], result_content_type=NS(name="LLM_RESULT"))
        activate_core_reply_delivery_guard(event)
        for component in (first, second):
            await event.send(MessageChain(chain=[component]))
        self.assertEqual([args[0].get_plain_text() for args, _ in event.sent], [first.text, second.text])

    def test_quote_mention_and_images_keep_original_order_once(self):
        quote, mention, image = Reply(id="source", sender_id="200"), At(qq="200"), Image.fromURL("https://example.invalid/image.png")
        chain = MessageChain(chain=[quote, mention, Plain(FIRST), Plain(SECOND), image])
        parts = split_message(chain, SegmentationPolicy())
        self.assertEqual(parts[0].chain[:2], [quote, mention])
        self.assertEqual(parts[1].chain[-1], image)
        self.assertEqual([part.get_plain_text() for part in parts], [FIRST, SECOND])
        self.assertEqual(chain.chain, [quote, mention, Plain(FIRST), Plain(SECOND), image])

    def test_group_rule_boundaries_respect_configured_commas_and_keep_ellipsis_together(self):
        policy = SegmentationPolicy(
            split_words=json.dumps(["。", "？", "！", "?", ".", "!", "，"], ensure_ascii=False),
            min_segment_chars=5, max_segments=5)
        source = "笨蛋比折大人，大半夜的突然说什么呢...？真那么想看的话，真就只能看一眼哦？"
        parts = split_message(MessageChain(chain=[Plain(source)]), policy)
        self.assertEqual([part.get_plain_text() for part in parts], [
            "笨蛋比折大人，", "大半夜的突然说什么呢...？",
            "真那么想看的话，", "真就只能看一眼哦？",
        ])

    async def test_rule_segmentation_and_cleanup_do_not_instruct_the_model(self):
        presentation = ReplyTextPolicy(content_cleanup_enabled=True,
            content_cleanup_words='["，", "。"]', content_replacement_enabled=True,
            content_replacements='[{"from":"你好","to":"嗨"}]')
        for channel in ("private", "group"):
            for enabled in (True, False):
                with self.subTest(channel=channel, enabled=enabled):
                    event = self.prepare(channel=channel, policy=SegmentationPolicy(enabled=enabled,
                        prompt="自定义模型分段仅在开启时使用 {{split_marker}}"))
                    prepared = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["prepared"]
                    prepared["stable_prompt_instruction"] = presentation.instruction
                    prepared["presentation_settings"] = asdict(presentation)
                    request = NS(system_prompt="原人格", extra_user_content_parts=[])
                    inject_core_reply_prompt(event, request)
                    await inject_core_reply_perception_context(event, request)
                    self.assertEqual(request.system_prompt, "原人格")
                    payload = json.loads(request.extra_user_content_parts[0].text.split("\n", 1)[1]
                                         .removesuffix("\n</companion_v2_context>"))
                    self.assertEqual(payload["companion_background"], "背景")
                    self.assertNotIn("reply_format_guidance", payload)
                    for text in ("消息正文组织", "正文呈现偏好", "清理词", "替换", "自定义模型分段", MARKER):
                        self.assertNotIn(text, request.system_prompt + str(payload))

    async def test_model_segmentation_keeps_custom_protocol_out_of_system_prompt(self):
        for channel in ("private", "group"):
            with self.subTest(channel=channel):
                event = self.prepare(channel=channel, policy=SegmentationPolicy(llm_controlled=True,
                    prompt="用 {{ split_marker }} 标记自然的消息边界。"))
                request = NS(system_prompt="原人格", extra_user_content_parts=[])
                inject_core_reply_prompt(event, request)
                await inject_core_reply_perception_context(event, request)
                self.assertEqual(request.system_prompt, "原人格")
                payload = json.loads(request.extra_user_content_parts[0].text.split("\n", 1)[1]
                                     .removesuffix("\n</companion_v2_context>"))
                self.assertEqual(payload["reply_format_guidance"], f"用 {MARKER} 标记自然的消息边界。")

    async def test_native_group_turn_context_uses_free_text_segmentation_instructions(self):
        event = self.prepare(policy=SegmentationPolicy(llm_controlled=True))
        request = NS(system_prompt="原人格", extra_user_content_parts=[])
        inject_core_reply_prompt(event, request)
        self.assertNotIn(MARKER, request.system_prompt)
        await inject_core_reply_perception_context(event, request)
        context = request.extra_user_content_parts[0].text
        self.assertIn(MARKER, context)
        self.assertIn("直接输出聊天正文", context)

    async def test_private_turn_context_uses_private_wording_and_streaming_omits_markers(self):
        event = self.prepare(channel="private", policy=SegmentationPolicy(llm_controlled=True))
        request = NS(system_prompt="原人格", extra_user_content_parts=[])
        inject_core_reply_prompt(event, request)
        await inject_core_reply_perception_context(event, request)
        context = request.extra_user_content_parts[0].text
        self.assertIn(MARKER, context)
        self.assertIn("普通私聊正文", context)

        streamed = self.prepare(channel="private", policy=SegmentationPolicy(llm_controlled=True),
                                streaming=True)
        request = NS(system_prompt="原人格", extra_user_content_parts=[])
        inject_core_reply_prompt(streamed, request)
        await inject_core_reply_perception_context(streamed, request)
        self.assertIn(MARKER, request.extra_user_content_parts[0].text)

        external_stream = self.prepare(channel="private", policy=SegmentationPolicy(llm_controlled=True))
        external_stream.set_extra("enable_streaming", True)
        request = NS(system_prompt="原人格", extra_user_content_parts=[])
        inject_core_reply_prompt(external_stream, request)
        await inject_core_reply_perception_context(external_stream, request)
        self.assertNotIn(MARKER, request.extra_user_content_parts[0].text)

    async def test_streaming_external_tool_song_card_and_record_bypass_segmentation_and_preserve_llm_split(self):
        from unittest.mock import AsyncMock, patch
        from companion_v2.conversation.segmentation import DEFAULT_SPLIT_WORDS

        song_card_text = "\n".join((
            "……第 1 首",
            "🎵 歌名：夜曲！",
            "👤 歌手：周杰伦",
            "💿 专辑：十一月的萧邦",
            "⏱ 时长：03:46",
            "✨ 音质：标准音质",
        ))
        cover = Image.fromURL("https://example.invalid/cover.jpg")
        voice = Record(file="https://example.invalid/song.mp3")

        for mode in ("buffered", "incremental"):
            for with_batch_flag in (True, False):
                with self.subTest(mode=mode, with_batch_flag=with_batch_flag):
                    sent_callbacks = []
                    prepare_send_calls = []
                    event = FakeEvent()
                    event.get_platform_name = lambda: "aiocqhttp"
                    event.get_result = lambda: NS(result_content_type=NS(name="STREAMING_RESULT"))
                    policy = SegmentationPolicy(
                        enabled=True,
                        llm_controlled=True,
                        streaming_mode=mode,
                        split_words=json.dumps([*DEFAULT_SPLIT_WORDS, "\n"], ensure_ascii=False),
                        min_segment_chars=1,
                        max_segments=6,
                    )
                    prepared = {
                        "channel": "group",
                        "event_id": "music-turn",
                        "prompt_instruction": "背景",
                        "segmentation_settings": {
                            **asdict(policy),
                            "streaming": True,
                            "part_gap_mode": "fixed",
                            "part_gap_ms": 0,
                        },
                    }

                    async def allow(_):
                        return Outcome.success(True)

                    def on_sent(_prepared, text):
                        sent_callbacks.append(text)

                    def prepare_send(_prepared, message, _auth, seg_idx, seg_cnt):
                        prepare_send_calls.append((seg_idx, seg_cnt, message.get_plain_text()))
                        return message

                    prepare_core_reply_event(
                        event,
                        prepared,
                        authorize=allow,
                        on_sent=on_sent,
                        prepare_send=prepare_send,
                    )
                    prepare_core_reply_segmentation(event)
                    prepare_core_reply_streaming_boundary(event)
                    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)

                    gate_sources = []

                    async def fake_gate(_ev, msg, *, source):
                        gate_sources.append(source)
                        return NS(blocked_count=0, message=msg)

                    async def agent_stream():
                        # Simulate tool plugin calling event.send(song_card) + event.send(Record)
                        # inside the lazy agent generator before LLM text chunks arrive.
                        if with_batch_flag:
                            event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"batch_active": True})
                            self.assertTrue(is_core_tool_batch_active(event))
                        self.assertFalse(core.get("delivery_guard_active"))
                        self.assertFalse(is_core_delivery_guard_active(event, core))
                        await event.send(MessageChain(chain=[Plain(song_card_text), cover]))
                        await event.send(MessageChain(chain=[voice]))
                        if with_batch_flag:
                            event.get_extra(CORE_TOOL_DISPATCH_EXTRA)["batch_active"] = False
                            self.assertFalse(is_core_tool_batch_active(event))
                        # Tool Record must NOT poison _native_voice_response.
                        self.assertFalse(core.get("_native_voice_response", False))
                        yield MessageChain(chain=[Plain("这首歌给你点好啦，\n" + MARKER)])
                        yield MessageChain(chain=[Plain("\n你先听着，有想换的再告诉我。")])

                    with patch(
                        "astrbot_host.core_reply_image_review_gate.enforce_group_image_review_gate",
                        new=AsyncMock(side_effect=fake_gate),
                    ):
                        await event.send_streaming(agent_stream())

                    # Exactly 4 total sends: 1 intact song card, 1 voice record, 2 split LLM bubbles.
                    self.assertEqual(len(event.sent), 4)
                    card_msg = event.sent[0][0][0]
                    record_msg = event.sent[1][0][0]
                    bubble_1 = event.sent[2][0][0]
                    bubble_2 = event.sent[3][0][0]

                    self.assertEqual(card_msg.get_plain_text(), song_card_text)
                    self.assertIn(cover, card_msg.chain)
                    self.assertEqual(record_msg.chain, [voice])
                    self.assertEqual(bubble_1.get_plain_text().strip(), "这首歌给你点好啦，")
                    self.assertEqual(bubble_2.get_plain_text().strip(), "你先听着，有想换的再告诉我。")

                    # Tool sends routed through external_tool_send, never counted as core reply sends.
                    self.assertEqual(gate_sources[:2], ["external_tool_send", "external_tool_send"])
                    self.assertEqual(gate_sources[2:], ["core_reply_final", "core_reply_final"])
                    self.assertEqual((core["send_attempts"], core["send_returns"]), (2, 2))
                    self.assertEqual(len(prepare_send_calls), 2)
                    self.assertEqual([text.strip() for text in sent_callbacks],
                                     ["这首歌给你点好啦，", "你先听着，有想换的再告诉我。"])
                    self.assertFalse(core.get("_native_voice_response", False))
                    self.assertIs(event.send.__func__, FakeEvent._send)

    async def test_incremental_stream_concurrent_tool_send_during_gap_is_not_hijacked(self):
        event = self.prepare(
            channel="group",
            policy=SegmentationPolicy(enabled=True, llm_controlled=True, streaming_mode="incremental"),
            result_type="STREAMING_RESULT",
        )
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core["_reply_segmentation"]["settings"]["part_gap_ms"] = 40
        entered_gap = asyncio.Event()
        release_gap = asyncio.Event()

        async def controlled_sleep(_delay):
            entered_gap.set()
            await release_gap.wait()

        async def stream():
            yield MessageChain(chain=[Plain("第一条气泡。\n" + MARKER + "\n第二条气泡。")])

        from unittest.mock import patch

        with patch("astrbot_host.core_reply_segmentation.asyncio.sleep", side_effect=controlled_sleep):
            stream_task = asyncio.create_task(event.send_streaming(stream()))
            await asyncio.wait_for(entered_gap.wait(), 2)
            # While publish()/_send_part() is awaiting the inter-part gap, a concurrent
            # external task calling event.send() must see delivery_guard_active=False
            # and task-local _IN_MANAGED_CORE_DELIVERY unset, so it bypasses segmentation.
            self.assertFalse(core.get("delivery_guard_active"))
            self.assertFalse(is_core_delivery_guard_active(event, core))
            concurrent_msg = MessageChain(chain=[Plain("工具推送第一句。工具推送第二句。")])
            await event.send(concurrent_msg)
            self.assertEqual((core["send_attempts"], core["send_returns"]), (1, 1))
            release_gap.set()
            await asyncio.wait_for(stream_task, 2)

        texts = [args[0].get_plain_text().strip() for args, _ in event.sent]
        self.assertEqual(texts, ["第一条气泡。", "工具推送第一句。工具推送第二句。", "第二条气泡。"])
        self.assertEqual((core["send_attempts"], core["send_returns"]), (2, 2))

    async def test_tool_batch_active_bypasses_segmentation_even_when_delivery_guard_is_set(self):
        event = self.prepare(
            channel="group",
            policy=SegmentationPolicy(enabled=True, llm_controlled=True),
            result_type="LLM_RESULT",
        )
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        activate_core_reply_delivery_guard(event)
        event.set_extra(CORE_TOOL_DISPATCH_EXTRA, {"batch_active": True})
        self.assertTrue(is_core_tool_batch_active(event))
        self.assertFalse(is_core_delivery_guard_active(event, core))

        # External tool sends text with sentence punctuation + a Record while batch_active=True.
        await event.send(MessageChain(chain=[Plain("工具消息第一句。工具消息第二句。")]))
        await event.send(MessageChain(chain=[Record(file="https://example.invalid/audio.mp3")]))
        self.assertEqual(len(event.sent), 2)
        self.assertEqual(event.sent[0][0][0].get_plain_text(), "工具消息第一句。工具消息第二句。")
        self.assertFalse(core.get("_native_voice_response", False))
        self.assertEqual((core["send_attempts"], core["send_returns"]), (0, 0))

        # After the tool batch ends, the real LLM reply still splits cleanly.
        event.get_extra(CORE_TOOL_DISPATCH_EXTRA)["batch_active"] = False
        await event.send(MessageChain(chain=[Plain(f"核心第一条。\n{MARKER}\n核心第二条。")]))
        self.assertEqual([args[0].get_plain_text().strip() for args, _ in event.sent[2:]],
                         ["核心第一条。", "核心第二条。"])
        self.assertEqual((core["send_attempts"], core["send_returns"]), (2, 2))


if __name__ == "__main__":
    unittest.main()
