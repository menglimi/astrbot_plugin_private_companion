"""Run native AstrBot dispatch, decoration and response with local model/IO doubles."""

from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests.test_main_no_reply import ENTRY
from astrbot.core.config import DEFAULT_CONFIG
from astrbot.core.message.components import Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageEventResult, ResultContentType
from astrbot.core.pipeline.process_stage.stage import ProcessStage
from astrbot.core.pipeline.respond.stage import RespondStage
from astrbot.core.pipeline.result_decorate import stage as decorate_module
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.astrbot_message import AstrBotMessage, MessageMember
from astrbot.core.platform.message_type import MessageType
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.provider.entities import LLMResponse
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.foundation.outcome import Outcome
from astrbot_host.core_reply import sent_core_text
from astrbot_host.voice import singsing_route_available


class PipelineEvent(AstrMessageEvent):
    def __init__(self):
        message = AstrBotMessage()
        message.type = MessageType.FRIEND_MESSAGE
        message.self_id = "100"
        message.sender = MessageMember("200", "测试用户")
        message.message_id = "core-pipeline-1"
        message.message = [Plain("摸摸")]
        message.raw_message = {"post_type": "message"}
        super().__init__("摸摸", message, NS(id="qq-main", name="aiocqhttp"), "200")
        self.sent, self.streams = [], []
        self.set_extra("activated_handlers", [])

    async def send(self, message):
        self.sent.append(list(message.chain))
        self._has_send_oper = True

    async def send_streaming(self, generator, use_fallback=False):
        async for chunk in generator:
            self.streams.append(chunk.get_plain_text())
        self._has_send_oper = True


class CoreAgentFixture:
    def __init__(self, plugin, *, streaming=False, response_text=None, native_tool_text=None):
        self.plugin, self.streaming = plugin, streaming
        self.response_text, self.native_tool_text = response_text, native_tool_text
        self.requests = []

    async def process(self, event):
        # The actual runner selects streaming before on_llm_request.
        streaming = self.streaming and event.get_extra("enable_streaming") is not False
        req = ProviderRequest(prompt=event.message_str, system_prompt="AstrBot 当前人格")
        await self.plugin.prepare_companion_core_request(event, req)
        self.requests.append(req)
        if event.is_stopped():
            return
        if self.native_tool_text is not None:
            from astrbot.core.message.message_event_result import MessageChain
            from astrbot_host.core_reply_idempotency import remember_native_tool_message

            remember_native_tool_message(event, MessageChain(chain=[Plain(self.native_tool_text),
                                                               Record(file="base64://YQ==")]))
        if streaming:
            if self.response_text is None:
                raw_chunks = ("嘿嘿，", "再摸一下！")
            else:
                mid = max(1, len(self.response_text) // 2)
                raw_chunks = (self.response_text[:mid], self.response_text[mid:])

            async def chunks():
                for fragment in raw_chunks:
                    yield MessageEventResult().message(fragment)
                if self.response_text is not None:
                    response = LLMResponse(role="assistant", completion_text=self.response_text)
                    await self.plugin.observe_companion_model_session(event, response)

            result = MessageEventResult().set_result_content_type(ResultContentType.STREAMING_RESULT)
            result.set_async_stream(chunks())
        else:
            text = self.response_text if self.response_text is not None else "嘿嘿！\n\n再摸一下！"
            if self.response_text is not None:
                response = LLMResponse(role="assistant", completion_text=text)
                await self.plugin.observe_companion_model_session(event, response)
                text = response.completion_text
            result = MessageEventResult().message(text)
            result.set_result_content_type(ResultContentType.LLM_RESULT)
        event.set_result(result)
        self.result = result
        yield


class CoreReplyPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def run_pipeline(self, *, streaming=False, authorize=None, segmented=False, tts=False, dual=False,
                           presentation=None, companion_segmenting=False, voice_policy=None, response_text=None,
                           native_tool_text=None, native_image=True, native_quote=False,
                           singsing_enabled=False, voice_available=True, tts_probability=None):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(key="target", target_id="target")
        observed = []
        # Baseline pipeline cases preserve their body; cleanup cases opt in below.
        if presentation is None:
            presentation = {"content_cleanup_enabled": False}
        prepared = {
            "context": object(), "instruction": "V2 人格资料", "prompt_instruction": "自然分段",
            "target_id": "target", "channel": "private", "event_id": "core-pipeline-1",
            "presentation_settings": presentation,
            "voice_reply_policy": voice_policy,
        }
        if companion_segmenting:
            policy = SegmentationPolicy(rule_mode="paragraphs", min_segment_chars=1, max_segments=3)
            prepared["segmentation_settings"] = {
                **asdict(policy), "streaming": streaming, "part_gap_mode": "fixed", "part_gap_ms": 0}
        plugin.staging = NS(
            claims=lambda event: True, target_for_event=lambda event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="role")),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=lambda _: None),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=authorize or AsyncMock(return_value=Outcome.success(True)),
            receive_claimed=AsyncMock(), runtime=None, now=lambda: None,
            session=NS(core_reply_observations=NS(outputs=observed,
                output=lambda prepared, text, **kwargs: observed.append((text, kwargs["state"]))
                    if kwargs.get("state") == "send_returned" else None),
                voice=AsyncMock(return_value={"type": "record", "data": {"file": "base64://YQ=="}}
                                if voice_available else None),
                voice_delivery=None),
        )
        event = PipelineEvent()

        config = deepcopy(DEFAULT_CONFIG)
        config["t2i"] = False
        config["provider_tts_settings"].update(enable=tts, dual_output=dual, use_file_service=False)
        if tts_probability is not None:
            config["provider_tts_settings"]["trigger_probability"] = tts_probability
        config["platform_settings"]["reply_with_mention"] = False
        config["platform_settings"]["reply_with_quote"] = native_quote
        config["platform_settings"]["reply_prefix"] = ""
        config["platform_settings"]["segmented_reply"].update(
            enable=segmented, split_mode="regex", regex=r"[^\n]+", interval="0,0", interval_method="random",
        )
        native_voice = AsyncMock(return_value="native-test-speech.wav")
        native_provider = (NS(get_audio=native_voice,
                              provider_config={"type": "fishaudio_tts_api", "model": "drama-3"}) if tts else None)

        async def get_tts_provider(_umo):
            return native_provider

        if singsing_enabled:
            native_context = NS(get_config=lambda _: config, get_using_tts_provider_async=get_tts_provider)
            prepared["voice_singsing_enabled"] = await singsing_route_available(
                native_context, event.unified_msg_origin, "")
        await plugin.receive_companion_message(event)

        pipeline_context = NS(astrbot_config=config,
                              plugin_manager=NS(context=NS(
                                  get_using_tts_provider=lambda _: native_provider,
                                  get_using_tts_provider_async=get_tts_provider)))
        process = ProcessStage()
        process.ctx = pipeline_context
        plugin.context = NS(get_config=lambda _: config)
        agent = CoreAgentFixture(plugin, streaming=streaming, response_text=response_text,
                                 native_tool_text=native_tool_text)
        agent.native_voice = native_voice
        process.agent_sub_stage = agent
        decorate = decorate_module.ResultDecorateStage()
        await decorate.initialize(pipeline_context)
        respond = RespondStage()
        await respond.initialize(pipeline_context)

        async def add_native_image(current):
            current.get_result().chain.append(Image.fromURL("https://example.invalid/image.png"))

        handlers = ([NS(handler_module_path="core_test", handler_name="native_image", handler=add_native_image)]
                    if native_image else [])
        handlers.extend([
            NS(handler_module_path="core_test", handler_name="v2_guard", handler=plugin.guard_companion_core_delivery),
            NS(handler_module_path="core_test", handler_name="v2_tool_repeat",
               handler=plugin.suppress_companion_native_tool_repeat),
        ])
        async def after_send(current, *_):
            await plugin.observe_companion_core_reply_sent(current)
            return False

        with patch.object(decorate_module.star_handlers_registry, "get_handlers_by_event_type", return_value=handlers), \
                patch.dict(decorate_module.star_map, {"core_test": NS(name="core_test")}), \
                patch("astrbot.core.pipeline.respond.stage.call_event_hook", side_effect=after_send):
            async for _ in process.process(event):
                async for _ in decorate.process(event):
                    pass
                await respond.process(event)
        return plugin, event, agent

    async def test_default_core_dispatch_preserves_plain_reply_and_other_plugin_image(self):
        plugin, event, agent = await self.run_pipeline()
        self.assertEqual(len(agent.requests), 1)
        self.assertIn("AstrBot 当前人格", agent.requests[0].system_prompt)
        self.assertNotIn("V2 人格资料", agent.requests[0].system_prompt)
        self.assertEqual([c.text for c in event.sent[0] if isinstance(c, Plain)], ["嘿嘿！\n\n再摸一下！"])
        self.assertEqual(sum(isinstance(c, Image) for c in event.sent[0]), 1)
        self.assertEqual(plugin.staging.authorize_core_reply.await_count, 2)
        plugin.staging.receive_claimed.assert_not_awaited()

    async def test_native_segmentation_keeps_each_paragraph_and_image(self):
        plugin, event, agent = await self.run_pipeline(segmented=True, companion_segmenting=True)
        self.assertEqual([[c.text for c in chain if isinstance(c, Plain)] for chain in event.sent],
                         [["嘿嘿！"], ["再摸一下！"], []])
        self.assertTrue(any(isinstance(c, Image) for c in event.sent[-1]))
        plugin.staging.receive_claimed.assert_not_awaited()

    async def test_native_segmentation_skips_an_already_sent_voice_tool_body(self):
        body = "第一段。\n\n第二段。"
        plugin, event, _ = await self.run_pipeline(
            segmented=True, companion_segmenting=True, response_text=body,
            native_tool_text=body, native_image=False)
        self.assertEqual(event.sent, [])
        plugin.staging.session.voice.assert_not_awaited()

    async def test_native_tool_match_does_not_remove_a_decorated_image_reply(self):
        body = "第一段。\n\n第二段。"
        _, event, _ = await self.run_pipeline(
            segmented=True, companion_segmenting=True, response_text=body,
            native_tool_text=body)
        self.assertTrue(any(isinstance(part, Image) for chain in event.sent for part in chain))
        self.assertTrue(any(isinstance(part, Plain) for chain in event.sent for part in chain))

    async def test_native_tool_match_keeps_a_host_quoted_reply(self):
        body = "第一段。\n\n第二段。"
        _, event, _ = await self.run_pipeline(
            segmented=True, companion_segmenting=True, response_text=body,
            native_tool_text=body, native_image=False, native_quote=True)
        self.assertTrue(any(isinstance(part, Reply) for chain in event.sent for part in chain))
        self.assertTrue(any(isinstance(part, Plain) for chain in event.sent for part in chain))

    async def test_native_tts_only_observes_actually_sent_record_text(self):
        plugin, event, agent = await self.run_pipeline(tts=True, companion_segmenting=True)
        self.assertEqual([c.text for c in event.sent[0] if isinstance(c, Record)], ["嘿嘿！\n\n再摸一下！"])
        self.assertFalse(any(isinstance(c, Plain) for c in event.sent[0]))
        self.assertEqual(plugin.staging.session.core_reply_observations.outputs,
                         [("嘿嘿！\n\n再摸一下！", "send_returned")])

    async def test_singsing_with_zero_host_tts_probability_keeps_text_and_speech_through_decoration(self):
        body = "月儿弯弯。"
        example = '示例：`<pc_tts style="sing">示例歌词</pc_tts>`'
        policy = VoiceReplyPolicy(trigger_mode="adaptive")
        for response_text, visible, voice_available, expected_singing in (
            (body, body, True, None),
            (example, example, True, None),
            (f"<pc_tts>{body}</pc_tts>", body, True, False),
            (f'<pc_tts style="sing">{body}</pc_tts>', body, True, True),
            (f'<pc_tts style="sing">{body}</pc_tts>', body, False, True),
        ):
            with self.subTest(response_text=response_text, voice_available=voice_available):
                with patch.object(decorate_module.SessionServiceManager, "is_tts_enabled_for_session",
                                  new_callable=AsyncMock, return_value=True), \
                        patch.object(decorate_module.random, "random", return_value=0.5):
                    plugin, event, agent = await self.run_pipeline(
                        tts=True, singsing_enabled=True, tts_probability=0, voice_policy=policy,
                        response_text=response_text, voice_available=voice_available, native_image=False)
                self.assertIn('style="sing"', agent.requests[0].system_prompt)
                self.assertTrue(agent.result.is_llm_result())
                self.assertNotIn("is_llm_result", vars(agent.result))
                agent.native_voice.assert_not_awaited()
                voice = plugin.staging.session.voice
                if expected_singing is None:
                    voice.assert_not_awaited()
                else:
                    self.assertEqual(voice.await_count, 1)
                    self.assertEqual(voice.await_args.args[1], body)
                    self.assertIs(voice.await_args.kwargs.get("singing", False), expected_singing)
                components = [part for chain in event.sent for part in chain]
                self.assertEqual([part.text for part in components if isinstance(part, Plain)], [visible])
                self.assertEqual(sum(isinstance(part, Record) for part in components),
                                 int(expected_singing is not None and voice_available))

    async def test_native_segmentation_does_not_reinterpret_a_literal_singing_tag(self):
        example = '<pc_tts style="sing">只是示例</pc_tts>'
        lyrics = "月儿弯弯。"
        response = f'> ```xml\n> {example}\n> ```\n<pc_tts style="sing">{lyrics}</pc_tts>'
        with patch.object(decorate_module.SessionServiceManager, "is_tts_enabled_for_session",
                          new_callable=AsyncMock, return_value=True), \
                patch.object(decorate_module.random, "random", return_value=0.5):
            plugin, event, agent = await self.run_pipeline(
                segmented=True, companion_segmenting=True, tts=True, tts_probability=0,
                singsing_enabled=True, voice_policy=VoiceReplyPolicy(trigger_mode="adaptive"),
                response_text=response, native_image=False)

        agent.native_voice.assert_not_awaited()
        components = [part for chain in event.sent for part in chain]
        self.assertEqual([part.text for part in components if isinstance(part, Plain)],
                         ["> ```xml", f"> {example}", "> ```", lyrics])
        voice = plugin.staging.session.voice
        self.assertEqual(voice.await_count, 1)
        self.assertEqual(voice.await_args.args[1], lyrics)
        self.assertTrue(voice.await_args.kwargs["singing"])

    async def test_default_host_tts_probability_does_not_admit_singsing(self):
        with patch.object(decorate_module.SessionServiceManager, "is_tts_enabled_for_session",
                          new_callable=AsyncMock, return_value=True), \
                patch.object(decorate_module.random, "random", return_value=0.5):
            plugin, event, agent = await self.run_pipeline(
                tts=True, singsing_enabled=True, voice_policy=VoiceReplyPolicy(trigger_mode="adaptive"),
                response_text="普通回复。", native_image=False)
        self.assertNotIn('style="sing"', agent.requests[0].system_prompt)
        agent.native_voice.assert_awaited_once_with("普通回复。")
        plugin.staging.session.voice.assert_not_awaited()
        self.assertEqual([type(part) for chain in event.sent for part in chain], [Record])

    async def test_plugin_segmentation_splits_complete_private_reply_before_each_authorized_send(self):
        plugin, event, agent = await self.run_pipeline(companion_segmenting=True)
        bodies = [next(c.text.strip() for c in chain if isinstance(c, Plain))
                  for chain in event.sent if any(isinstance(c, Plain) for c in chain)]
        self.assertEqual(bodies, ["嘿嘿！", "再摸一下！"])
        self.assertTrue(any(isinstance(c, Image) for c in event.sent[-1]))
        self.assertEqual(plugin.staging.authorize_core_reply.await_count, 3)

    async def test_plugin_segmentation_reserves_complete_body_when_host_streaming_is_enabled(self):
        plugin, event, agent = await self.run_pipeline(
            streaming=True, companion_segmenting=True, response_text="嘿嘿！\n\n再摸一下！")
        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertEqual(event.streams, [])
        bodies = [next(c.text.strip() for c in chain if isinstance(c, Plain))
                  for chain in event.sent if any(isinstance(c, Plain) for c in chain)]
        self.assertEqual(bodies, ["嘿嘿！", "再摸一下！"])

    async def test_native_pipeline_cleans_each_segmented_text_bubble_before_send(self):
        plugin, event, agent = await self.run_pipeline(segmented=True, presentation={
            "content_cleanup_enabled": True, "content_cleanup_scope": "trailing",
            "content_cleanup_words": '["！"]', "content_replacement_enabled": True,
            "content_replacements": '["嘿嘿 => 哈哈"]'})
        self.assertEqual([[c.text for c in chain if isinstance(c, Plain)] for chain in event.sent],
                         [["哈哈"], ["再摸一下"], []])
        self.assertEqual(plugin.staging.session.core_reply_observations.outputs,
                         [("哈哈", "send_returned"), ("再摸一下", "send_returned")])
        self.assertEqual(plugin.staging.authorize_core_reply.await_count, 4)
        self.assertIs(event.send.__func__, PipelineEvent.send)

    async def test_native_tts_dual_output_keeps_one_observation_for_the_same_body(self):
        plugin, event, agent = await self.run_pipeline(tts=True, dual=True, companion_segmenting=True)
        components = [c for chain in event.sent for c in chain]
        self.assertTrue(any(isinstance(c, Record) for c in components))
        self.assertTrue(any(isinstance(c, Plain) for c in components))
        self.assertEqual(sent_core_text(MessageEventResult(chain=components)), "嘿嘿！\n\n再摸一下！")
        # AstrBot sends Record separately from Plain. Both successful sends
        # carry the same body; the observation owner upgrades the same row.
        self.assertEqual(plugin.staging.session.core_reply_observations.outputs,
                         [("嘿嘿！\n\n再摸一下！", "send_returned"), ("嘿嘿！\n\n再摸一下！", "send_returned")])

    async def test_native_segmented_tts_observes_each_spoken_paragraph(self):
        plugin, event, agent = await self.run_pipeline(tts=True, segmented=True, companion_segmenting=True)
        self.assertEqual(plugin.staging.session.core_reply_observations.outputs,
                         [("嘿嘿！", "send_returned"), ("再摸一下！", "send_returned")])

    async def test_native_streaming_without_decoration_still_checks_permission_and_restores(self):
        plugin, event, agent = await self.run_pipeline(streaming=True)
        self.assertEqual(event.streams, ["嘿嘿，", "再摸一下！"])
        self.assertEqual(event.sent, [])
        self.assertEqual(plugin.staging.authorize_core_reply.await_count, 2)
        self.assertIs(event.send.__func__, PipelineEvent.send)
        self.assertIs(event.send_streaming.__func__, PipelineEvent.send_streaming)

    async def test_revoked_permission_stops_core_generation_before_any_response(self):
        plugin, event, agent = await self.run_pipeline(
            authorize=AsyncMock(return_value=Outcome.failed("private_access_dialogue_denied", "revoked")))
        self.assertTrue(event.is_stopped())
        self.assertEqual(event.sent, [])
        self.assertEqual(event.streams, [])
        plugin.staging.receive_claimed.assert_not_awaited()

    async def test_v2_japanese_voice_survives_native_regex_and_early_stream_selection(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation", segment_mode="each")
        plugin, event, agent = await self.run_pipeline(streaming=True, segmented=True,
            companion_segmenting=True, voice_policy=policy, native_image=False,
            response_text="<pc_tts>こんにちは。</pc_tts>你好呀！\n\n<pc_tts>もう一度。</pc_tts>再来一次吧！")
        self.assertIsNone(event.get_extra("enable_streaming"))
        self.assertEqual(event.streams, [])
        self.assertEqual([call.args[1] for call in plugin.staging.session.voice.await_args_list],
                         ["こんにちは。", "もう一度。"])
        components = [c for chain in event.sent for c in chain]
        self.assertEqual([c.text for c in components if isinstance(c, Plain)], ["你好呀！", "再来一次吧！"])
        self.assertEqual([c.text for c in components if isinstance(c, Record)], ["こんにちは。", "もう一度。"])
        self.assertTrue(all(len(chain) == 1 for chain in event.sent if any(isinstance(c, Record) for c in chain)))
        self.assertIn("<pc_tts>", agent.requests[0].system_prompt)

    async def test_v2_tagged_original_speech_is_not_lost_when_native_regex_splits_the_span(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", segment_mode="each")
        plugin, event, _ = await self.run_pipeline(segmented=True, companion_segmenting=True,
            voice_policy=policy, response_text="<pc_tts>你好呀！\n再来一次吧！</pc_tts>")
        self.assertEqual([call.args[1] for call in plugin.staging.session.voice.await_args_list],
                         ["你好呀！", "再来一次吧！"])
        self.assertEqual([c.text for chain in event.sent for c in chain if isinstance(c, Plain)],
                         ["你好呀！", "再来一次吧！"])

    async def test_translation_replacement_keeps_the_authored_foreign_voice(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation", segment_mode="each")
        for native in (False, True):
            plugin, event, _ = await self.run_pipeline(segmented=native, companion_segmenting=True,
                voice_policy=policy, response_text="<pc_tts>こんにちは。</pc_tts>你好呀！\n\n<pc_tts>もう一度。</pc_tts>再来一次吧！",
                presentation={"content_replacement_enabled": True,
                              "content_replacements": '["你好呀 => 哈喽", "再来一次吧 => 再摸摸"]'})
            self.assertEqual([call.args[1] for call in plugin.staging.session.voice.await_args_list],
                             ["こんにちは。", "もう一度。"])
            self.assertEqual([c.text for chain in event.sent for c in chain if isinstance(c, Plain)],
                             ["哈喽！", "再摸摸！"])

    def test_whole_reply_synthesis_is_the_default_voice_segment_contract(self):
        """整段朗读是本版本的默认口径（上游 85f2ba8），「每一段」只是可选项。

        这条用例只锁默认值本身：将来若有人把默认改回 ``each``，这里会先红，
        并与 ``test_default_whole_voice_follows_all_text_segments_and_keeps_foreign_speech``
        的整段行为断言同时指认这次改动，而不是让上面三条按「每一段」断言的管线用例
        再次莫名其妙地转红。``each`` 必须继续是合法取值——已有安装保存的「每一段」
        不会被静默改写，那三条用例正是显式传 ``segment_mode="each"`` 跑通的。
        """
        self.assertEqual(VoiceReplyPolicy().segment_mode, "whole")
        self.assertEqual(VoiceReplyPolicy(segment_mode="each").segment_mode, "each")
        with self.assertRaises(ValueError):
            VoiceReplyPolicy(segment_mode="per-segment")

    async def test_default_whole_voice_follows_all_text_segments_and_keeps_foreign_speech(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation")
        for native in (False, True):
            with self.subTest(native_segmentation=native):
                plugin, event, _ = await self.run_pipeline(segmented=native, companion_segmenting=True,
                    voice_policy=policy,
                    response_text="<pc_tts>こんにちは。</pc_tts>你好呀！\n\n<pc_tts>もう一度。</pc_tts>再来一次吧！")
                self.assertEqual([call.args[1] for call in plugin.staging.session.voice.await_args_list],
                                 ["こんにちは。\nもう一度。"])
                components = [part for chain in event.sent for part in chain]
                self.assertEqual([part.text for part in components if isinstance(part, Plain)],
                                 ["你好呀！", "再来一次吧！"])
                self.assertEqual(sum(isinstance(part, Record) for part in components), 1)
                voice_index = next(i for i, part in enumerate(components) if isinstance(part, Record))
                self.assertGreater(voice_index, max(i for i, part in enumerate(components) if isinstance(part, Plain)))


if __name__ == "__main__":
    unittest.main()
