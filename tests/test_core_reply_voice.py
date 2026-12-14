"""The AstrBot-owned reply path still executes V2's configured voice policy."""

import asyncio
from dataclasses import asdict
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # Isolate the SDK before importing the host.
from astrbot.core.message.components import Image, Plain, Record
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    activate_core_reply_delivery_guard,
    inject_core_reply_prompt,
    prepare_core_reply_event,
)
from astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
from astrbot_host.core_reply_reaction_delivery import prepare_core_reaction_message
from astrbot_host.core_reply_segmentation import prepare_core_reply_segmentation
from astrbot_host.core_reply_voice import prepare_core_reply_voice_message, voice_prompt_instruction
from astrbot_host.core_reply_voice import capture_core_voice_message, observe_core_voice_response
from astrbot_host.core_reply_voice_authoring import _should_repair
from astrbot.core.provider.entities import LLMResponse
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.outcome import Outcome


class FakeEvent:
    def __init__(self):
        self.extra = {}
        self.sent = []
        self.send = self._send
        self.send_streaming = None

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    async def _send(self, message, *args, **kwargs):
        self.sent.append(message)
        return True


class CoreReplyVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_segmented_whole_voice_only_waits_before_sending_and_falls_back(self):
        for native in (True, False):
            for succeeds in (True, False):
                with self.subTest(native=native, succeeds=succeeds):
                    event = FakeEvent()
                    parts = [Plain("第一段。"), Plain("第二段。")]
                    if native:
                        event.get_result = lambda: NS(chain=parts, result_content_type=NS(name="LLM_RESULT"))
                    prepared = {
                        "context": object(), "channel": "private", "event_id": "whole-only",
                        "voice_reply_policy": VoiceReplyPolicy(segment_mode="whole", delivery_mode="voice_only"),
                        "segmentation_settings": {**asdict(SegmentationPolicy(min_segment_chars=1)), "part_gap_ms": 0},
                    }
                    calls = []

                    async def render(_, text, **kwargs):
                        calls.append((text, len(event.sent)))
                        if succeeds:
                            return {"type": "record", "data": {"file": "base64://YQ=="}}

                    prepare_core_reply_event(event, prepared, authorize=_allow,
                                             prepare_send=_production_prepare_send(event, render))
                    prepare_core_reply_segmentation(event)
                    activate_core_reply_delivery_guard(event)
                    if native:
                        for part in parts:
                            await event.send(MessageChain(chain=[part]))
                    else:
                        await event.send(MessageChain(chain=[Plain("第一段。第二段。"), Image(file="x")]))
                    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                    self.assertTrue(calls, core.get("_voice_reply_diagnostics"))
                    self.assertEqual(calls[0][1], 0)
                    self.assertIn("第二段", calls[0][0])
                    components = [item for message in event.sent for item in message.chain]
                    self.assertEqual(sum(isinstance(item, Record) for item in components), int(succeeds))
                    self.assertEqual(sum(isinstance(item, Image) for item in components), int(not native))
                    texts = [item.text for item in components if isinstance(item, Plain)]
                    self.assertEqual(texts, [] if succeeds else ["第一段。", "第二段。"])

    async def test_reply_chain_keeps_code_examples_across_adjacent_components(self):
        event = FakeEvent()
        prepared = {"voice_reply_policy": VoiceReplyPolicy(trigger_mode="adaptive"),
                    "voice_singsing_enabled": True}
        prepare_core_reply_event(event, prepared, authorize=_allow)
        blocks = ("> ```xml\n", '> <pc_tts style="sing">示例</pc_tts>\n', "> ```\n",
                  '<pc_tts style="sing">月儿弯弯。</pc_tts>')
        chain = MessageChain(chain=[Plain(part) for part in blocks])
        response = LLMResponse(role="assistant", completion_text="".join(blocks), result_chain=chain)

        observe_core_voice_response(event, response)

        visible = "".join(blocks[:-1]) + "月儿弯弯。"
        self.assertEqual(response.completion_text, visible)
        self.assertEqual("".join(part.text for part in chain.chain), visible)
        plan = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_authored"]
        self.assertEqual(plan["spans"], ((len("".join(blocks[:-1])), "月儿弯弯。"),))

    async def test_singing_only_uses_final_authored_style_and_keeps_clean_text(self):
        raw = '<pc_tts style="sing">[singsing]月儿弯弯。</pc_tts>'
        for enabled, final, provider_available, expected_singing, has_record in (
            (True, True, True, True, True),
            (True, True, False, True, False),
            (True, False, True, False, True),
            (False, True, True, False, True),
        ):
            with self.subTest(enabled=enabled, final=final, provider_available=provider_available):
                event = FakeEvent()
                policy = VoiceReplyPolicy(trigger_mode="adaptive", zh_provider_id="drama")
                prepared = {"context": object(), "voice_reply_policy": policy,
                            "voice_singsing_enabled": enabled}
                calls = []

                async def renderer(_context, text, **options):
                    calls.append((text, options["provider_id"], options.get("singing", False)))
                    return {"type": "record", "data": {"file": "base64://YQ=="}} if provider_available else None

                async def prepare(current, message, check, segment_index, segment_count):
                    return await prepare_core_reply_voice_message(
                        event, current, message, renderer=renderer, delivery=None, authorize=check,
                        segment_index=segment_index, segment_count=segment_count)

                prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare)
                activate_core_reply_delivery_guard(event)
                response = LLMResponse(role="assistant", completion_text=raw)
                observe_core_voice_response(event, response, final=final)
                await event.send(MessageChain(chain=[Plain(response.completion_text)]))

                self.assertEqual(response.completion_text, "月儿弯弯。")
                spoken = "月儿弯弯。" if enabled else "[singsing]月儿弯弯。"
                self.assertEqual(calls, [(spoken, "drama", expected_singing)])
                self.assertEqual(len(event.sent), 2 if expected_singing and has_record else 1)
                chain = [part for message in event.sent for part in message.chain]
                self.assertEqual([type(part) for part in chain], [Plain, Record] if has_record else [Plain])
                self.assertEqual(chain[0].text, "月儿弯弯。")
                if has_record:
                    self.assertEqual(chain[1].text, spoken)

    async def test_qq_singing_sends_body_first_and_record_refusal_keeps_the_receipt(self):
        for singing in (True, False):
            with self.subTest(singing=singing):
                event = FakeEvent()
                event.get_platform_name = lambda: "aiocqhttp"
                attempts = []

                async def send(message, *args, **kwargs):
                    attempts.append(message.chain)
                    return not isinstance(message.chain[0], Record) or not singing

                event.send = send
                policy = VoiceReplyPolicy(trigger_mode="adaptive", position="before_text")
                prepared = {"context": object(), "voice_reply_policy": policy, "voice_singsing_enabled": True}
                observed = []

                async def renderer(*args, **kwargs):
                    self.assertIs(kwargs.get("singing", False), singing)
                    return {"type": "record", "data": {"file": "base64://YQ=="}}

                async def prepare(current, message, check, segment_index, segment_count):
                    return await prepare_core_reply_voice_message(
                        event, current, message, renderer=renderer, delivery=None, authorize=check,
                        segment_index=segment_index, segment_count=segment_count)

                prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare,
                                         on_sent=lambda _, text: observed.append(text))
                activate_core_reply_delivery_guard(event)
                wrapper = '<pc_tts style="sing">' if singing else "<pc_tts>"
                response = LLMResponse(role="assistant", completion_text=f"{wrapper}正文</pc_tts>")
                observe_core_voice_response(event, response)
                self.assertTrue(await event.send(MessageChain(chain=[Plain(response.completion_text)])))
                self.assertEqual([[type(part) for part in chain] for chain in attempts],
                                 [[Plain], [Record]] if singing else [[Record], [Plain]])
                if singing:
                    self.assertEqual(observed, ["正文"])

    def test_singing_prompt_does_not_change_plain_or_disabled_direction_modes(self):
        tagged = VoiceReplyPolicy(trigger_mode="adaptive")
        self.assertIn('style="sing"', voice_prompt_instruction(tagged, singsing=True))
        self.assertNotIn('style="sing"', voice_prompt_instruction(tagged))
        self.assertNotIn('style="sing"', voice_prompt_instruction(VoiceReplyPolicy(), singsing=True))
        self.assertNotIn('style="sing"', voice_prompt_instruction(
            VoiceReplyPolicy(trigger_mode="adaptive", direction_mode="off"), singsing=True))

    def test_singing_is_not_rewritten_by_spoken_language_repair(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja")
        text = '<pc_tts style="sing">Moon over the river.</pc_tts>'
        prepared = {"voice_reply_policy": policy, "voice_singsing_enabled": True}
        response = LLMResponse(role="assistant", completion_text=text)
        self.assertFalse(_should_repair({"prepared": prepared}, response))
        self.assertTrue(_should_repair({"prepared": prepared}, response, final=False))

    async def test_core_send_authorizes_before_and_after_tts_then_sends_record(self):
        event = FakeEvent()
        context = object()
        prepared = {"context": context, "event_id": "event-1", "event_ref": "ref-1",
                    "voice_reply_policy": VoiceReplyPolicy(position="after_text")}
        order = []

        async def authorize(_):
            order.append("authorize")
            return Outcome.success(True)

        async def renderer(actual_context, text, *, provider_id, timeout_seconds):
            self.assertIs(actual_context, context)
            self.assertEqual((text, provider_id, timeout_seconds), ("你好", "", 120))
            order.append("render")
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def prepare(current, message, check, segment_index, segment_count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=renderer, delivery=None, authorize=check,
                segment_index=segment_index, segment_count=segment_count)

        prepare_core_reply_event(event, prepared, authorize=authorize, prepare_send=prepare)
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain("你好")]))

        self.assertEqual(order, ["authorize", "render", "authorize"])
        self.assertEqual(len(event.sent), 1)
        self.assertEqual([type(part) for part in event.sent[0].chain], [Plain, Record])
        self.assertEqual(event.sent[0].chain[1]._companion_v2_spoken_text, "你好")

    async def test_whole_reply_mode_collects_all_segments_before_one_tts_render(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(segment_mode="whole", position="after_text")
        prepared = {"context": object(), "event_id": "whole-1", "event_ref": "whole-ref",
                    "voice_reply_policy": policy}
        rendered = []

        async def renderer(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        async def prepare(current, message, check, segment_index, segment_count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=renderer, delivery=None, authorize=check,
                segment_index=segment_index, segment_count=segment_count)

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare)
        first = await prepare(prepared, MessageChain(chain=[Plain("第一段。")]), _allow, 0, 2)
        second = await prepare(prepared, MessageChain(chain=[Plain("第二段。")]), _allow, 1, 2)

        self.assertEqual(rendered, ["第一段。\n第二段。"])
        self.assertEqual([type(part) for part in first.chain], [Plain])
        self.assertEqual([type(part) for part in second.chain], [Plain, Record])

    async def test_native_qq_whole_reply_synthesizes_while_text_sends(self):
        for outcome in ("success", "failure", "interrupted"):
            with self.subTest(outcome=outcome):
                event = FakeEvent()
                event.get_platform_name = lambda: "aiocqhttp"
                parts = [Plain("<pc_tts>こんばんは。</pc_tts>第一段中文。"),
                         Plain("<pc_tts>おやすみ。</pc_tts>第二段中文。")]
                result = NS(chain=parts, result_content_type=NS(name="LLM_RESULT"))
                event.get_result = lambda: result
                policy = VoiceReplyPolicy(
                    generation_mode="model_tag", language="ja", segment_mode="whole",
                    foreign_text_mode="translation", position="after_text", delivery_mode="voice_and_text",
                )
                prepared = {"context": object(), "event_id": "native-whole", "channel": "private",
                            "private_interrupt_mode": "all",
                            "voice_reply_policy": policy,
                            "segmentation_settings": asdict(SegmentationPolicy())}
                started, finish = asyncio.Event(), asyncio.Event()
                final_started, cancelled = asyncio.Event(), asyncio.Event()
                calls = []

                async def renderer(_, text, **__):
                    calls.append(str(text))
                    started.set()
                    try:
                        await finish.wait()
                    except asyncio.CancelledError:
                        cancelled.set()
                        raise
                    if outcome == "failure":
                        return None
                    return {"type": "record", "data": {"file": "base64://YQ=="}}

                prepare = _production_prepare_send(event, renderer)
                async def prepare_send(current, message, check, index, count):
                    if index == count - 1:
                        final_started.set()
                    return await prepare(current, message, check, index, count)

                prepare_core_reply_event(event, prepared, authorize=_allow,
                                         prepare_send=prepare_send)
                core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
                interrupt = core["_private_input_signal"] = asyncio.Event()
                prepare_core_reply_segmentation(event)
                activate_core_reply_delivery_guard(event)
                response = LLMResponse(role="assistant", completion_text="".join(p.text for p in parts),
                                       result_chain=MessageChain(chain=parts))
                observe_core_voice_response(event, response)
                # RespondStage creates the native Plain boundaries after the
                # final reply hook has already captured the reading script.
                result.chain = [Plain("第一段中文。"), Plain("第二段中文。")]

                await asyncio.wait_for(event.send(MessageChain(chain=[result.chain[0]])), 5)
                await asyncio.wait_for(started.wait(), 5)
                self.assertEqual([message.get_plain_text() for message in event.sent], ["第一段中文。"])
                self.assertFalse(finish.is_set())
                final_send = asyncio.create_task(event.send(MessageChain(chain=[result.chain[1]])))
                await asyncio.wait_for(final_started.wait(), 5)
                if outcome == "interrupted":
                    interrupt.set()
                else:
                    finish.set()
                await asyncio.wait_for(final_send, 5)
                self.assertEqual(calls, ["こんばんは。\nおやすみ。"])
                if outcome == "interrupted":
                    self.assertTrue(cancelled.is_set())
                    self.assertEqual([part.get_plain_text() for part in event.sent], ["第一段中文。"])
                    self.assertNotIn("_voice_segment_prefetch", core)
                    continue
                self.assertEqual([message.get_plain_text() for message in event.sent[:2]],
                                 ["第一段中文。", "第二段中文。"])
                self.assertEqual([type(part) for message in event.sent for part in message.chain],
                                 [Plain, Plain, Record] if outcome == "success" else [Plain, Plain])

    async def test_model_tags_speak_only_tagged_text_and_voice_only_keeps_translation(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="en",
                                  foreign_text_mode="translation", delivery_mode="voice_only")
        prepared = {"context": object(), "event_id": "event-2", "voice_reply_policy": policy}
        rendered = []

        async def renderer(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        output = await prepare_core_reply_voice_message(
            event, prepared, MessageChain(chain=[Plain("<pc_tts>Hello there.</pc_tts>你好。")]),
            renderer=renderer, delivery=None, authorize=_allow)

        self.assertEqual(rendered, ["Hello there."])
        self.assertEqual([type(part) for part in output.chain], [Plain, Record])
        self.assertEqual(output.chain[0].text, "你好。")

    async def test_failed_tts_keeps_clean_text_and_releases_cooldown_claim(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(cooldown_seconds=60)
        prepared = {"context": object(), "event_id": "event-3", "voice_reply_policy": policy}
        delivery = FakeDelivery()

        async def renderer(*_, **__):
            return None

        output = await prepare_core_reply_voice_message(
            event, prepared, MessageChain(chain=[Plain("<pc_tts>你好</pc_tts>")]),
            renderer=renderer, delivery=delivery, authorize=_allow)

        self.assertEqual([type(part) for part in output.chain], [Plain])
        self.assertEqual(output.chain[0].text, "你好")
        self.assertEqual(delivery.released, [("claim-1", "core:event")])

    async def test_active_policy_injects_rules_and_disables_streaming(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="adaptive")
        prepared = {"prompt_instruction": "Use the captured persona.\n\n" + voice_prompt_instruction(policy),
                    "voice_reply_policy": policy}
        prepare_core_reply_event(event, prepared, authorize=_allow)
        # The SDK picks streaming before on_llm_request, so admission must
        # reserve the complete reply before the prompt hook runs.
        self.assertFalse(event.get_extra("enable_streaming"))
        request = NS(system_prompt="base", prompt="hello")

        inject_core_reply_prompt(event, request)

        self.assertFalse(event.get_extra("enable_streaming"))
        self.assertIn("<pc_tts>", request.system_prompt)
        self.assertNotIn("Use the captured persona.", request.system_prompt)
        first_prompt = request.system_prompt
        inject_core_reply_prompt(event, request)
        self.assertEqual(request.system_prompt, first_prompt)

    def test_always_voice_prompt_covers_all_natural_reply_parts(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", trigger_mode="always",
                                  language="ja", foreign_text_mode="translation")
        instruction = voice_prompt_instruction(policy)
        self.assertIn("各段都保持一致的语音标签", instruction)
        self.assertIn("后续仍属于本次口语回应", instruction)

    async def test_long_spoken_text_is_split_without_losing_content_or_translation(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", max_speech_chars=6,
                                  foreign_text_mode="translation")
        prepared = {"voice_reply_policy": policy, "context": object(), "event_id": "long"}
        spoken = []
        async def renderer(_, text, **__):
            spoken.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}
        output = await prepare_core_reply_voice_message(event, prepared,
            MessageChain(chain=[Plain("<pc_tts>こんにちは。元気ですか。</pc_tts>你好，最近还好吗？")]),
            renderer=renderer, delivery=None, authorize=_allow)
        self.assertTrue(all(len(text) <= 6 for text in spoken))
        self.assertEqual("".join(spoken), "こんにちは。元気ですか。")
        self.assertEqual(output.get_plain_text(), "你好，最近还好吗？")
        self.assertEqual(len([part for part in output.chain if isinstance(part, Record)]), 2)

    async def test_extra_c_in_voice_closing_tag_keeps_translation_visible_and_spoken_text(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja",
                                  foreign_text_mode="translation")
        prepared = {"voice_reply_policy": policy, "context": object(), "event_id": "typo-tag"}
        spoken = []

        async def renderer(_, text, **__):
            spoken.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        source = "<pc_tts>ごめんね。呼び方はね。</pcc_tts>抱歉，不是故意。称呼嘛。"
        output = await prepare_core_reply_voice_message(
            event, prepared, MessageChain(chain=[Plain(source)]), renderer=renderer,
            delivery=None, authorize=_allow)

        self.assertEqual(spoken, ["ごめんね。呼び方はね。"])
        self.assertEqual(output.get_plain_text(), "抱歉，不是故意。称呼嘛。")
        self.assertNotIn("pcc_tts", output.get_plain_text())

    def test_unclosed_voice_tag_never_reaches_visible_text(self):
        """02:25 的第 3 条气泡：<pc_tts> 没有闭合时标签字面量不得随正文下发。"""
        event = FakeEvent()
        core = {"prepared": {"event_ref": "unclosed", "voice_reply_policy":
                             VoiceReplyPolicy(generation_mode="model_tag", language="ja")}}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)

        output = capture_core_voice_message(event, MessageChain(chain=[Plain("正文<pc_tts>よるのおやすみ")]))

        self.assertEqual(output.get_plain_text(), "正文よるのおやすみ")
        self.assertNotIn("tts", output.get_plain_text().casefold())
        self.assertEqual(capture_core_voice_message(event, "正文<pc_tts>よるのおやすみ"), "正文よるのおやすみ")
        self.assertNotIn("_voice_authored", core)

    async def test_segmented_delivery_removes_an_unclosed_voice_tag_before_the_platform_send(self):
        """契约守护：生产接线的分段出口对未闭合标签只发送清理后的正文。

        这条用例在生产同款 ``prepare_send`` 下也通过 origin/main 的实现
        （``prepare_core_reply_voice_message`` 自己没有 policy 分支/无语音分支都会清洗），
        所以它守护的是"分段出口的可见文本契约"，不承担旧实现必红的判别力。
        """
        event = FakeEvent()
        prepared = {"context": object(), "event_id": "segmented", "event_ref": "segmented",
                    "channel": "private",
                    "segmentation_settings": {**asdict(SegmentationPolicy()),
                                              "part_gap_mode": "fixed", "part_gap_ms": 0},
                    "voice_reply_policy": VoiceReplyPolicy(generation_mode="model_tag", language="ja")}
        prepare_core_reply_event(event, prepared, authorize=_allow,
                                 prepare_send=_production_prepare_send(event, _unexpected_voice_render))
        prepare_core_reply_segmentation(event)
        activate_core_reply_delivery_guard(event)

        await event.send(MessageChain(chain=[Plain("正文<pc_tts>よるのおやすみ")]))

        self.assertEqual(len(event.sent), 1)
        delivered = event.sent[0].get_plain_text()
        self.assertNotIn("pc_tts", delivered)
        self.assertNotIn("tts", delivered.casefold())
        self.assertEqual(delivered, "正文よるのおやすみ")

    async def test_native_voice_chain_still_cleans_an_unclosed_voice_tag_before_the_platform_send(self):
        """链上已有原生 Record 时语音准备会提前返回，清理必须发生在平台发送之前。

        ``prepare_core_reply_voice_message`` 见到 ``Record`` 就以 ``native_voice_exists``
        原样返回，此时 ``capture_core_voice_message`` 是最后一道清洗；没有本改动时
        ``<pc_tts>`` 字面量会随这条分段消息下发。
        """
        event = FakeEvent()
        prepared = {"context": object(), "event_id": "native-voice", "event_ref": "native-voice",
                    "channel": "private",
                    "segmentation_settings": {**asdict(SegmentationPolicy()),
                                              "part_gap_mode": "fixed", "part_gap_ms": 0},
                    "voice_reply_policy": VoiceReplyPolicy(generation_mode="model_tag", language="ja")}
        prepare_core_reply_event(event, prepared, authorize=_allow,
                                 prepare_send=_production_prepare_send(event, _unexpected_voice_render))
        prepare_core_reply_segmentation(event)
        activate_core_reply_delivery_guard(event)

        await event.send(MessageChain(chain=[Plain("正文<pc_tts>よるのおやすみ"),
                                            Record(file="base64://YQ==")]))

        self.assertEqual(len(event.sent), 1)
        delivered = event.sent[0]
        self.assertEqual([type(part) for part in delivered.chain], [Plain, Record])
        self.assertEqual(delivered.get_plain_text(), "正文よるのおやすみ")
        self.assertNotIn("pc_tts", delivered.get_plain_text())
        diagnostics = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_reply_diagnostics"]
        self.assertEqual(diagnostics[-1]["state"], "native_voice_exists")

    def test_unclosed_voice_tag_is_removed_when_voice_is_plain_generated(self):
        event = FakeEvent()
        core = {"prepared": {"event_ref": "plain", "voice_reply_policy": VoiceReplyPolicy()}}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)

        output = capture_core_voice_message(event, MessageChain(chain=[Plain("正文<pc_tts>よるのおやすみ")]))

        self.assertEqual(output.get_plain_text(), "正文よるのおやすみ")

    def test_unclosed_voice_tag_cleanup_keeps_the_rest_of_the_chain(self):
        event = FakeEvent()
        core = {"prepared": {"event_ref": "media", "voice_reply_policy":
                             VoiceReplyPolicy(generation_mode="model_tag", language="ja")}}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        image = Image.fromURL("https://example.invalid/a.png")

        output = capture_core_voice_message(
            event, MessageChain(chain=[Plain("正文<pc_tts>よる"), image]))

        self.assertEqual([type(part) for part in output.chain], [Plain, Image])
        self.assertEqual(output.get_plain_text(), "正文よる")

    def test_paired_voice_tag_keeps_its_speech_and_still_hides_the_wrapper(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation")
        core = {"prepared": {"event_ref": "paired", "voice_reply_policy": policy}}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)

        output = capture_core_voice_message(
            event, MessageChain(chain=[Plain("<pc_tts>おやすみ</pc_tts>晚安，好好睡")]))

        self.assertEqual(output.get_plain_text(), "晚安，好好睡")
        self.assertEqual(core["_voice_authored"]["visible"], "晚安，好好睡")
        self.assertEqual(core["_voice_authored"]["spans"], ((0, "おやすみ"),))

    def test_unpaired_voice_wrapper_variants_are_removed_from_visible_text(self):
        variants = (("未闭合开标签", "正文<pc_tts>よるのおやすみ", "正文よるのおやすみ"),
                    ("孤立的闭标签", "正文</tts>后续", "正文后续"),
                    ("标签内空白", "< pc_tts >空白变体", "空白变体"),
                    ("大写标签名", "大写变体<PC_TTS>", "大写变体"),
                    ("全角尖括号", "全角＜pc_tts＞变体", "全角变体"),
                    ("开闭标签名混用", "<pc_tts>混用</tts>结尾", "混用结尾"))
        for name, source, expected in variants:
            with self.subTest(variant=name):
                event = FakeEvent()
                core = {"prepared": {"event_ref": "variant", "voice_reply_policy":
                                     VoiceReplyPolicy(generation_mode="model_tag", language="ja")}}
                event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)

                output = capture_core_voice_message(event, MessageChain(chain=[Plain(source)]))

                self.assertEqual(output.get_plain_text(), expected)
                self.assertNotIn("_voice_authored", core)

    def test_voice_cleanup_log_reports_wrapper_pairing_without_the_text(self):
        cases = (("model_tag 未配对", VoiceReplyPolicy(generation_mode="model_tag", language="ja"),
                  "正文<pc_tts>よるのおやすみ", "正文よるのおやすみ",
                  "pairing=unpaired", "paired_wrappers=0 stray_tags=1"),
                 ("plain 成对", VoiceReplyPolicy(),
                  "<pc_tts>おやすみ</pc_tts>晚安", "おやすみ晚安",
                  "pairing=paired", "paired_wrappers=1 stray_tags=0"))
        for name, policy, source, visible, pairing, counts in cases:
            with self.subTest(case=name):
                event = FakeEvent()
                core = {"prepared": {"event_ref": "pairing", "voice_reply_policy": policy}}
                event.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)

                with self.assertLogs("astrbot", level="INFO") as captured:
                    output = capture_core_voice_message(event, MessageChain(chain=[Plain(source)]))

                self.assertEqual(output.get_plain_text(), visible)
                line = next(line for line in captured.output if "stage=voice_cleanup" in line)
                self.assertIn("state=voice_wrapper_cleanup", line)
                self.assertIn(pairing, line)
                self.assertIn(counts, line)
                self.assertNotIn(visible, line)
                self.assertNotIn(source, line)

    async def test_captured_performance_is_preserved_after_visible_reply_is_segmented(self):
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each")
        prepared = {"voice_reply_policy": policy, "context": object(), "event_id": "drama"}
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": prepared})
        response = LLMResponse(role="assistant",
            completion_text="<pc_tts>[温柔地]晚安。<whisper>好好休息。</whisper></pc_tts>")
        observe_core_voice_response(event, response)
        self.assertEqual(response.completion_text, "晚安。好好休息。")
        rendered = []

        async def renderer(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        for index, text in enumerate(("晚安。", "好好休息。")):
            output = await prepare_core_reply_voice_message(event, prepared,
                MessageChain(chain=[Plain(text)]), renderer=renderer, delivery=None,
                authorize=_allow, segment_index=index, segment_count=2)
            self.assertEqual(output.get_plain_text(), text)
        self.assertEqual(rendered, ["[温柔地]晚安。", "<whisper>好好休息。</whisper>"])

    async def test_voice_only_uses_spoken_words_instead_of_control_tags_for_text_comparison(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", delivery_mode="voice_only")
        prepared = {"voice_reply_policy": policy, "context": object(), "event_id": "drama-only"}

        async def renderer(_, text, **__):
            self.assertEqual(text, "[轻声]晚安。")
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        result = await prepare_core_reply_voice_message(FakeEvent(), prepared,
            MessageChain(chain=[Plain("<pc_tts>[轻声]晚安。</pc_tts>")]), renderer=renderer,
            delivery=None, authorize=_allow)
        self.assertEqual([type(part) for part in result.chain], [Record])

    async def test_qq_voice_is_sent_separately_from_text(self):
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        policy = VoiceReplyPolicy()
        prepared = {"voice_reply_policy": policy, "context": object(), "event_id": "qq"}
        async def prepare(current, message, check, index, count):
            async def render(*_, **__):
                return {"type": "record", "data": {"file": "base64://YQ=="}}
            return await prepare_core_reply_voice_message(event, current, message,
                renderer=render, delivery=None, authorize=check)
        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare)
        activate_core_reply_delivery_guard(event)
        await event.send(MessageChain(chain=[Plain("你好")]))
        self.assertEqual([[type(part) for part in message.chain] for message in event.sent], [[Plain], [Record]])
        self.assertEqual(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["send_returns"], 2)

    async def test_whole_reply_voice_survives_a_trailing_media_only_segment(self):
        """A reply ends with an image: the joined speech must still be synthesized."""
        event = FakeEvent()
        policy = VoiceReplyPolicy(generation_mode="model_tag", segment_mode="whole")
        prepared = {"context": object(), "event_id": "whole-media", "event_ref": "whole-media",
                    "voice_reply_policy": policy}
        rendered = []

        async def renderer(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        parts = [MessageChain(chain=[Plain("<pc_tts>第一段。</pc_tts>第一段。")]),
                 MessageChain(chain=[Image.fromURL("https://example.invalid/a.png")])]
        async def prepare(current, message, check, index, count):
            return await prepare_core_reply_voice_message(
                event, current, message, renderer=renderer, delivery=None, authorize=check,
                segment_index=index, segment_count=count)

        prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare)
        output = [await prepare(prepared, message, _allow, index, len(parts))
                  for index, message in enumerate(parts)]

        self.assertEqual(rendered, ["第一段。"])
        self.assertEqual([type(part) for part in output[0].chain], [Plain])
        self.assertEqual([type(part) for part in output[1].chain], [Image, Record])

    async def test_per_segment_voice_does_not_speak_a_media_only_segment(self):
        """Only whole-reply mode waits for the turn; per-segment voice has no text here."""
        event = FakeEvent()
        policy = VoiceReplyPolicy(segment_mode="each")
        prepared = {"context": object(), "event_id": "each-media", "voice_reply_policy": policy}
        rendered = []

        async def renderer(_, text, **__):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        prepare_core_reply_event(event, prepared, authorize=_allow)
        output = await prepare_core_reply_voice_message(
            event, prepared, MessageChain(chain=[Image.fromURL("https://example.invalid/a.png")]),
            renderer=renderer, delivery=None, authorize=_allow, segment_index=1, segment_count=2)

        self.assertEqual(rendered, [])
        self.assertEqual([type(part) for part in output.chain], [Image])
        diagnostics = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_voice_reply_diagnostics"]
        self.assertEqual(diagnostics[-1]["state"], "no_text")


class NativeVoiceDecorationTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_voice_only_retains_text_for_quote_and_mentions(self):
        from astrbot.core.message.components import At, AtAll, Reply
        for decoration in (Reply(id="4601"), At(qq="synthetic-member"), AtAll()):
            with self.subTest(decoration=type(decoration).__name__):
                event = FakeEvent()
                event.get_platform_name = lambda: "wechat_native"
                prepared = {"context": object(), "event_id": "native-voice",
                            "voice_reply_policy": VoiceReplyPolicy(delivery_mode="voice_only")}
                async def render(*_, **__):
                    return {"type": "record", "data": {"file": "base64://YQ=="}}
                async def prepare(current, message, check, index, count):
                    return await prepare_core_reply_voice_message(
                        event, current, message, renderer=render, delivery=None, authorize=check)
                prepare_core_reply_event(event, prepared, authorize=_allow, prepare_send=prepare)
                activate_core_reply_delivery_guard(event)
                await event.send(MessageChain(chain=[decoration, Plain("晚安，睡吧")]))
                self.assertEqual(len(event.sent), 1)
                chain = event.sent[0].chain
                self.assertIs(chain[0], decoration)
                self.assertEqual("".join(p.text for p in chain if isinstance(p, Plain)), "晚安，睡吧")
                self.assertEqual(sum(isinstance(p, Record) for p in chain), 1)

    async def test_undecorated_native_and_other_platforms_keep_voice_only(self):
        from astrbot.core.message.components import Reply
        for platform, decorated in (("wechat_native", False), ("aiocqhttp", True),
                                    ("weixin_oc", True), ("telegram", True)):
            with self.subTest(platform=platform):
                event = FakeEvent()
                event.get_platform_name = lambda: platform
                async def render(*_, **__):
                    return {"type": "record", "data": {"file": "base64://YQ=="}}
                chain = ([Reply(id="4601")] if decorated else []) + [Plain("晚安，睡吧")]
                prepared = {"context": object(), "event_id": "voice-only",
                            "voice_reply_policy": VoiceReplyPolicy(delivery_mode="voice_only")}
                result = await prepare_core_reply_voice_message(
                    event, prepared, MessageChain(chain=chain), renderer=render,
                    delivery=None, authorize=_allow)
                self.assertFalse(any(isinstance(p, Plain) for p in result.chain))
                self.assertTrue(any(isinstance(p, Record) for p in result.chain))

    async def test_native_tts_failure_keeps_original_quote_and_text(self):
        from astrbot.core.message.components import Reply
        event = FakeEvent()
        event.get_platform_name = lambda: "wechat_native"
        quote = Reply(id="4601")
        async def render(*_, **__):
            raise RuntimeError("synthetic synthesis failure")
        prepared = {"context": object(), "event_id": "voice-failure",
                    "voice_reply_policy": VoiceReplyPolicy(delivery_mode="voice_only")}
        result = await prepare_core_reply_voice_message(
            event, prepared, MessageChain(chain=[quote, Plain("晚安，睡吧")]),
            renderer=render, delivery=None, authorize=_allow)
        self.assertEqual([type(p) for p in result.chain], [Reply, Plain])
        self.assertIs(result.chain[0], quote)
        self.assertEqual(result.chain[1].text, "晚安，睡吧")

    def test_explicit_lang_attribute_skips_wrong_language_repair_and_unmarked_cued_chinese_still_caught(self):
        from astrbot_host.core_reply_voice import voice_turn_note
        from companion_v2.conversation.voice_reply import voice_policy_for_turn
        from companion_v2.decision.turn_intent_bundle import TurnIntentBundle

        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        # 1. Explicit <pc_tts lang="zh"> authored by the main LLM must NOT be rewritten back to Japanese.
        explicit_zh = LLMResponse(
            role="assistant",
            completion_text='<pc_tts lang="zh">[落ち着いた声で]好呀，这次用中文跟你说。</pc_tts>',
        )
        self.assertFalse(_should_repair({"prepared": {"voice_reply_policy": policy}}, explicit_zh))

        # 2. Unmarked Chinese speech wrapped in Japanese performance cues is detected as "zh" (not "ja") and caught by repair.
        unmarked_zh = LLMResponse(
            role="assistant",
            completion_text="<pc_tts>[落ち着いた声で]早啊，才刚醒没多久呢</pc_tts>",
        )
        self.assertTrue(_should_repair({"prepared": {"voice_reply_policy": policy}}, unmarked_zh))

        # 3. Laya voice_lang="zh" misfire in model_tag mode produces NO language override directive in voice_turn_note.
        misfire = TurnIntentBundle(
            source="laya_bundle",
            evaluated_heads=("turn_posture", "media_request", "voice_lang"),
            media_request="none",
            voice_lang="zh",
        )
        active = voice_policy_for_turn(policy, "从音源库放一首你的钢琴", turn_intent_bundle=misfire)
        note = voice_turn_note({
            "configured_voice_reply_policy": policy,
            "voice_reply_policy": active,
            "text": "从音源库放一首你的钢琴",
            "laya_turn_bundle": misfire,
            "channel": "private",
        })
        self.assertEqual(active.language, "ja")
        self.assertNotIn("本轮用户指定语种为中文", note)

    async def test_native_voice_reply_sanitized_failure_telemetry_and_single_channel_chunk_retry(self):
        import io
        import json
        from unittest.mock import patch
        import wave

        from astrbot_host import voice as voice_mod
        from astrbot_host.core_reply_voice import _synthesize_chunks
        from astrbot_host.voice import NativeVoiceReply
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        def _make_wav_file(path):
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(8000)
                wf.writeframes(b"\x00\x00" * 400)
            path.write_bytes(buf.getvalue())
            return str(path)

        import tempfile
        from pathlib import Path

        scope = ScopeRef(
            installation_id="inst-test",
            platform="onebot_qq",
            bot_id="bot-test",
            account_id="10000",
            kind=ScopeKind.PRIVATE,
            native_scope_id="20001",
            conversation_id="conv-1",
            session_id="20001",
        )
        task_context = NS(scope=scope)

        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "ok.wav"
            _make_wav_file(wav_path)

            # 1. Single-channel multi-chunk transient retry: chunk #2 fails once with TimeoutError,
            #    retries ONCE on the exact same provider (zero fallback!), and all 3 chunks succeed in order.
            calls_by_text: dict[str, int] = {}

            class SingleFishProvider:
                provider_config = {
                    "id": "fixture_tts_drama3",
                    "type": "fishaudio_tts_api",
                    "model": "drama-3",
                    "fishaudio-tts-reference-id": "abcdef0123456789abcdef0123456789",
                }
                provider_settings = {"timeout": 180}

                def meta(self):
                    return NS(id="fixture_tts_drama3", model="drama-3")

                async def get_audio(self, text):
                    calls_by_text[text] = calls_by_text.get(text, 0) + 1
                    if text == "第二段睡前故事" and calls_by_text[text] == 1:
                        raise TimeoutError("upstream relay timeout")
                    return str(wav_path)

            provider = SingleFishProvider()
            fake_ctx = NS(
                get_all_tts_providers=lambda: [provider],
                get_using_tts_provider=lambda _umo=None: provider,
            )
            native_voice = NativeVoiceReply(fake_ctx)

            async def _renderer(ctx, chunk, **opts):
                opts["retry_backoff_seconds"] = 0.0
                return await native_voice.render(ctx, chunk, **opts)

            policy = VoiceReplyPolicy(
                provider_id="fixture_tts_drama3",
                zh_provider_id="fixture_tts_drama3",
                language="zh",
                trigger_mode="always",
            )
            report: dict = {}
            with patch("astrbot_host.voice.get_astrbot_temp_path", return_value=tmpdir):
                records, lang = await _synthesize_chunks(
                    FakeEvent(),
                    task_context,
                    ["第一段睡前故事", "第二段睡前故事", "第三段睡前故事"],
                    policy,
                    kind="private",
                    singing=False,
                    renderer=_renderer,
                    segment_index=0,
                    segment_count=1,
                    whole=True,
                    report=report,
                )
            self.assertEqual(len(records), 3)
            self.assertEqual(lang, "zh")
            self.assertEqual(report["succeeded"], 3)
            self.assertEqual(report["failed"], 0)
            self.assertEqual(calls_by_text, {"第一段睡前故事": 1, "第二段睡前故事": 2, "第三段睡前故事": 1})

            # 2. Non-transient JSONDecodeError is NOT retried, and failure warning logs full sanitized telemetry
            #    with secrets and relay URLs strictly redacted.
            non_transient_calls = [0]

            class FailingFishProvider:
                provider_config = {
                    "id": "fixture_tts_drama3",
                    "type": "fishaudio_tts_api",
                    "model": "drama-3",
                    "fishaudio-tts-reference-id": "abcdef0123456789abcdef0123456789",
                }
                provider_settings = {"timeout": 180}

                def meta(self):
                    return NS(id="fixture_tts_drama3", model="drama-3")

                async def get_audio(self, _text):
                    non_transient_calls[0] += 1
                    raise json.JSONDecodeError(
                        "Expecting value at https://relay.secret.invalid/v1?key=abc Bearer super-secret-tok api_key=sk-verysecret999999",
                        "<html>bad</html>",
                        0,
                    )

            failing_provider = FailingFishProvider()
            fake_ctx_fail = NS(
                get_all_tts_providers=lambda: [failing_provider],
                get_using_tts_provider=lambda _umo=None: failing_provider,
            )
            native_fail = NativeVoiceReply(fake_ctx_fail)
            with patch.object(voice_mod.logger, "warning") as mock_warn:
                res = await native_fail.render(
                    task_context,
                    "测试日志脱敏和诊断字段",
                    provider_id="fixture_tts_drama3",
                    chunk_index=1,
                    chunk_count=3,
                    retry_backoff_seconds=0.0,
                )
            self.assertIsNone(res)
            self.assertEqual(non_transient_calls[0], 1)
            warn_messages = [
                call.args[0] % call.args[1:] if len(call.args) > 1 else str(call.args[0])
                for call in mock_warn.call_args_list
            ]
            joined_warn = "\n".join(warn_messages)
            self.assertIn("provider_id=fixture_tts_drama3", joined_warn)
            self.assertIn("error_type=JSONDecodeError", joined_warn)
            self.assertIn("chars=", joined_warn)
            self.assertIn("chunk_index=2/3", joined_warn)
            self.assertIn("voice_override=", joined_warn)
            self.assertIn("model_override=", joined_warn)
            self.assertIn("asmr=False", joined_warn)
            self.assertIn("<REDACTED>", joined_warn)
            self.assertIn("<REDACTED_URL>", joined_warn)
            self.assertNotIn("relay.secret.invalid", joined_warn)
            self.assertNotIn("super-secret-tok", joined_warn)
            self.assertNotIn("sk-verysecret999999", joined_warn)

    async def test_streaming_deferred_whole_voice_strips_split_markers_for_long_story(self):
        from astrbot_host.core_reply_segmentation import send_managed_core_stream
        from companion_v2.conversation.segment_control import LLM_SEGMENT_MARKER
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        scope = ScopeRef(
            installation_id="inst-test",
            platform="onebot_qq",
            bot_id="bot-test",
            account_id="10000",
            kind=ScopeKind.PRIVATE,
            native_scope_id="20001",
            conversation_id="conv-story",
            session_id="20001",
        )
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            trigger_mode="always",
            segment_mode="whole",
            delivery_mode="voice_and_text",
            language="zh",
        )
        event = FakeEvent()
        event.get_platform_name = lambda: "aiocqhttp"
        prepared = {
            "channel": "private",
            "event_id": "ev-story-1",
            "event_ref": "ev-story-1",
            "context": NS(scope=scope),
            "native_input": NS(text="跟我讲一段睡前小故事吧"),
            "voice_reply_policy": policy,
            "segmentation_settings": {
                "enabled": True,
                "streaming_mode": "incremental",
                "llm_controlled": True,
                "min_gap_seconds": 0.0,
                "max_gap_seconds": 0.0,
            },
            "post_delivery_sync": True,
        }
        prepare_core_reply_event(event, prepared, authorize=_allow)
        prepare_core_reply_segmentation(event)
        core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        rendered: list[str] = []

        async def _fake_renderer(_ctx, text, **_opts):
            rendered.append(text)
            return {"type": "record", "data": {"file": "base64://YQ=="}}

        core["_voice_async_runtime"] = {"renderer": _fake_renderer, "delivery": None}

        paragraphs = [
            "<pc_tts>夜里已经很安静了，窗外的风声轻轻拂过玻璃，台灯把房间角落染成一层柔和的暖黄色，整个人都慢慢松弛下来。</pc_tts>",
            "<pc_tts>刚才整理房间的时候随手翻到一本夹着旧书签的曲谱，纸页边缘微微卷起，还带着晒过太阳后的木质香气。</pc_tts>",
            "<pc_tts>其实平时总是嘴硬说早点休息别熬夜，可真正到了安静下来的零点，听着远车声反而觉得慢慢聊几句也挺安心。</pc_tts>",
            "<pc_tts>好啦，故事先讲到这里吧。把被角拉严实一点，闭上眼睛慢慢调整呼吸，晚安。</pc_tts>",
        ]
        stream_text = f"\n{LLM_SEGMENT_MARKER}\n".join(paragraphs)

        async def _story_gen():
            yield MessageChain(chain=[Plain(stream_text)])

        await send_managed_core_stream(event, _story_gen())
        voice_msgs = [m for m in event.sent if any(isinstance(c, Record) for c in m.chain)]
        self.assertEqual(len(voice_msgs), 1)
        self.assertEqual(len(rendered), 1)
        self.assertNotIn(LLM_SEGMENT_MARKER, rendered[0])


class FakeDelivery:
    def __init__(self):
        self.released = []

    def claim_core_route(self, *_):
        return {"part_id": "core:event", "cooldown_key": "claim-1"}

    def release(self, claim, part_id):
        self.released.append((claim["cooldown_key"], part_id))


async def _allow(*_):
    return Outcome.success(True)


async def _unexpected_voice_render(*_, **__):
    raise AssertionError("voice reply must not render while the chain already carries a Record")


def _production_prepare_send(event, renderer):
    """Mirror main.py's ``prepare_send`` callback: reaction, voice, then outbound."""
    async def prepare(current, message, authorize, segment_index, segment_count):
        message = await prepare_core_reaction_message(
            event, message, authorize=authorize,
            segment_index=segment_index, segment_count=segment_count)
        message = await prepare_core_reply_voice_message(
            event, current, message, renderer=renderer, delivery=None, authorize=authorize,
            segment_index=segment_index, segment_count=segment_count)
        return prepare_core_reply_outbound_message(
            event, current, message, segment_index=segment_index)

    return prepare
