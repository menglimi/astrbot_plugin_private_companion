"""Exercise AstrBot's native private follow-up path with simulated OneBot receipts."""

import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests.multi_host_support import MultiFixture, multi_config
from tests.test_astrbot_group_native_delivery import LocalSocket
from tests.test_main_no_reply import ENTRY


class OneBotFollowupDeliveryTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_interrupted_stream_followup_is_sent_once_through_onebot(self):
        try:
            from astrbot.core.agent.runtime import AgentInput, AgentPermissions, AgentSession, InputReceipt
        except ImportError:
            self.skipTest("requires AstrBot's agent session runtime")
        from aiocqhttp import Event
        from aiocqhttp.api_impl import WebSocketReverseApi
        from astrbot import __version__
        from astrbot.core.agent.events import MessageCompleted, TextDelta, TurnResult
        from astrbot.core.agent.output import PlainOutput
        from astrbot.core.config import DEFAULT_CONFIG
        from astrbot.core.pipeline.process_stage.method.agent_sub_stages import internal
        from astrbot.core.pipeline.respond.stage import RespondStage
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import AiocqhttpMessageEvent
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import AiocqhttpAdapter
        from astrbot.core.provider.entities import ProviderRequest
        from companion_v2.conversation.native_history import dialogue

        config = deepcopy(DEFAULT_CONFIG)
        config["provider_settings"].update(streaming_response=True, unsupported_streaming_strategy="realtime_segmenting")
        config["platform_settings"]["segmented_reply"]["enable"] = False
        adapter = AiocqhttpAdapter(
            {"id": "qq-main", "ws_reverse_host": "127.0.0.1", "ws_reverse_port": 0},
            config["platform_settings"], asyncio.Queue(),
        )
        socket = LocalSocket(601)
        adapter.bot._wsr_api_clients["100"] = socket
        self.native.platforms["qq-main"] = adapter
        self.native.get_config = lambda _origin=None: config
        self.native.get_locale = AsyncMock(return_value="zh-CN")
        self.types = replace(self.types, version=__version__, event=AiocqhttpMessageEvent,
                             reverse_api=WebSocketReverseApi)
        companion_config = multi_config()
        companion_config["segmentation"] = {"rule_mode": "sentences"}
        self.controller = self.make_controller(companion_config)
        app = await self.start_host()
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = self.controller
        plugin.context = self.native

        async def incoming(message_id, text):
            message = await adapter.convert_message(Event(
                post_type="message", message_type="private", sub_type="friend",
                self_id=100, user_id=200, sender={"user_id": 200, "nickname": "测试好友"},
                time=int(self.clock.now().timestamp()), message_id=message_id,
                message=[{"type": "text", "data": {"text": text}}], raw_message=text,
            ))
            event = adapter.create_event(message)
            event.created_at = self.clock.now().timestamp()
            event.set_extra("activated_handlers", [])
            event.set_extra("enable_streaming", True)
            return event

        first = await incoming(450, "请继续模拟一个较长的工作")
        followup = await incoming(451, "不用继续试了，帮我确认现在的结果")
        release_old = asyncio.Event()
        executed, steered = [], []
        sent_first, old_tail, followup_reply = "第一段进度。", "旧轮未发送的尾段。", "已停止，当前结果已确认。"

        class ScriptedSession(AgentSession):
            async def execute_turn(self, turn):
                event = turn.input.event
                executed.append(event)
                self._runner = NS(run_context=NS(context=NS(event=event)))
                try:
                    if event is first:
                        turn.emit(TextDelta(message_id="reply", part_index=0, text=sent_first + old_tail))
                        await release_old.wait()
                    text = sent_first + old_tail if event is first else followup_reply
                    turn.emit(MessageCompleted(message_id="reply", content=(PlainOutput(text=text),)))
                    return TurnResult(content=(PlainOutput(text=text),))
                finally:
                    self._runner = None

            def steer_turn(self, _turn, agent_input):
                steered.append(agent_input.event)
                receipt = InputReceipt()
                receipt.resolve(True)
                return receipt

            async def history(self):
                return []

        session = ScriptedSession("synthetic-core-session", first.unified_msg_origin)
        self.addAsyncCleanup(session.close)
        runtime = NS(
            active_turn=lambda _: session.active_turn,
            open_session=AsyncMock(return_value=session),
        )
        self.native.agent = NS(_runtimes={"astrbot": runtime})
        pipeline_context = NS(
            astrbot_config=config, plugin_manager=NS(context=self.native), agent_runtimes={"astrbot": runtime},
        )
        agent, respond = internal.InternalAgentSubStage(), RespondStage()
        await agent.initialize(pipeline_context)
        await respond.initialize(pipeline_context)

        async def prepare_input(_context, event, *, streaming, **_kwargs):
            return AgentInput(event, AgentPermissions.from_event(event), streaming=streaming)

        async def admit(_context, agent_input):
            event = agent_input.event
            request = ProviderRequest(prompt=event.message_str, system_prompt="合成测试角色")
            await plugin.prepare_companion_core_request(event, request)
            return not event.is_stopped()

        async def pipeline(event):
            await plugin.receive_companion_message(event)
            if not event.is_stopped() and not event.call_llm:
                async for _ in agent.process(event, ""):
                    await plugin.guard_companion_core_delivery(event)
                    await respond.process(event)
            await plugin.observe_companion_core_reply_sent(event)

        def sent_texts():
            return [
                (frame["params"]["self_id"], frame["params"]["user_id"],
                 "".join(part["data"]["text"] for part in frame["params"]["message"] if part["type"] == "text"))
                for frame in socket.frames if frame["action"] == "send_private_msg"
            ]

        async def wait_for(predicate):
            async with asyncio.timeout(10):
                while not predicate():
                    await asyncio.sleep(0.01)

        with patch.object(internal, "prepare_agent_input", side_effect=prepare_input), \
                patch.object(internal, "admit_agent_input", side_effect=admit), \
                patch("astrbot.core.pipeline.respond.stage.call_event_hook", new_callable=AsyncMock, return_value=False):
            old_task, followup_task = asyncio.create_task(pipeline(first)), None
            try:
                await wait_for(lambda: bool(sent_texts()) or old_task.done())
                self.assertEqual(sent_texts(), [(100, 200, sent_first)])
                state = first.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)
                await wait_for(lambda: bool(state["send_returns"]) or old_task.done())
                self.assertEqual(state["send_returns"], 1)
                self.clock.advance(timedelta(seconds=1))
                followup_task = asyncio.create_task(pipeline(followup))
                await wait_for(lambda: state["_private_input_signal"].is_set())
                await wait_for(lambda: (steered or followup_task.done()
                                        or any(key.waiters for key in plugin._core_reply_followup_guard()._keys.values())))
                self.assertEqual(steered, [])
                self.assertFalse(followup_task.done())
                self.assertEqual(executed, [first])
                release_old.set()
                await asyncio.wait_for(asyncio.gather(old_task, followup_task), 8)
            finally:
                release_old.set()
                tasks = [task for task in (old_task, followup_task) if task is not None]
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

        self.assertIsNone(followup.get_extra("_follow_up_captured"))
        self.assertEqual(executed, [first, followup])
        self.assertEqual(sent_texts(), [(100, 200, sent_first), (100, 200, followup_reply)])
        observer = self.controller.session.core_reply_observations
        if observer._pending:
            await asyncio.gather(*tuple(observer._pending), return_exceptions=True)
        history = dialogue(app.messages, state["prepared"]["context"], self.clock.now())
        self.assertEqual([item["text"] for item in history if item["speaker"] == "assistant"],
                         [sent_first, followup_reply])
