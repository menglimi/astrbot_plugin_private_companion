"""The V2 intake hands admitted turns to AstrBot's core response path."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.conversation.private_debounce import Policy
from astrbot_host.group_debounce import GroupDebounce
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from tests.test_main_no_reply import ENTRY


class CoreReplyEvent:
    def __init__(self):
        self.platform_meta = NS(name="aiocqhttp")
        self.message_obj = NS(type=NS(value="FriendMessage"), raw_message={"post_type": "message"},
                              message=[NS(type="Plain", text="摸摸")])
        self.message_str = "摸摸"
        self.call_llm = False
        self.is_wake = False
        self.is_at_or_wake_command = False
        self._has_send_oper = False
        self.extra = {}
        self.sent = []
        self.unified_msg_origin = "qq-main:FriendMessage:200"
        self.send = self._send
        self.send_streaming = self._send_streaming

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    def should_call_llm(self, value):
        self.call_llm = value

    def stop_event(self):
        self.stopped = True

    def is_stopped(self):
        return getattr(self, "stopped", False)

    async def _send(self, message):
        self.sent.append(message)
        self._has_send_oper = True

    async def _send_streaming(self, *args, **kwargs):
        self.sent.append((args, kwargs))


class MainCoreReplyTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_group_bare_mention_prefers_the_same_speakers_unanswered_text(self):
        from astrbot.core.agent.message import TextPart
        from astrbot.core.message.components import At, Plain
        from astrbot.core.provider.entities import ProviderRequest

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS()
        native_prompt = (
            "注意，你正在社交媒体上中与用户进行聊天，用户只是通过@来唤醒你，但并未在这条消息中输入内容，他可能会在接下来一条发送他想发送的内容。"
            "你友好地询问用户想要聊些什么或者需要什么帮助，回复要符合人设，不要太过机械化。"
            "请注意，你仅需要输出要回复用户的内容，不要输出其他任何东西"
        )
        group_history = TextPart(text="[甲/20:01:20]: 扣掉的发给我吧\n[乙/20:01:24]: 刚回家")
        for group_id, components, use_continuation in (
            ("group", [At(qq="100")], True),
            ("group", [At(qq="201")], False),
            ("group", [At(qq="100"), Plain("在吗")], False),
            ("", [At(qq="100")], False),
        ):
            with self.subTest(group_id=group_id, components=components):
                event = CoreReplyEvent()
                event.message_obj = NS(group_id=group_id, self_id="100", message=components)
                wrapped_prompt = f"[回复风格] {native_prompt} [结束]"
                request = ProviderRequest(prompt=wrapped_prompt, extra_user_content_parts=[group_history])

                await plugin.prepare_companion_core_request(event, request)

                self.assertEqual(request.extra_user_content_parts, [group_history])
                if use_continuation:
                    self.assertTrue(request.prompt.startswith("[回复风格] "))
                    self.assertTrue(request.prompt.endswith(" [结束]"))
                    self.assertIn("先看同一发言人刚在本群说过的话", request.prompt)
                    self.assertIn("衔接明确且你还没回应过前文时，直接接着答", request.prompt)
                    self.assertNotIn("他可能会在接下来一条发送", request.prompt)
                else:
                    self.assertEqual(request.prompt, wrapped_prompt)

    async def test_private_text_image_quote_and_followup_reach_one_latest_event(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(key="target", target_id="target")
        policy = Policy(enabled=True, min_seconds=0.8, max_seconds=0.8, total_seconds=2.0)
        context_ready = [asyncio.Event() for _ in range(4)]
        image = NS(type="Image", file="cached-image")
        quote = NS(type="Reply", id="123", chain=[])
        events = []
        for index, (text, parts) in enumerate((
                ("看看这个", []), ("图", [image]), ("我说的是前一条", [quote]), ("你觉得呢？", []))):
            event = CoreReplyEvent()
            event.message_obj.message_id = f"native-{index}"
            event.message_obj.sender = NS(user_id="200")
            event.message_obj.message = [NS(type="Plain", text=text), *parts]
            event.message_str = text
            event.created_at = 1_700_000_000 + index
            events.append(event)
        events[1]._temporary_local_files = ["cached-image", "unrelated"]
        events[1].untrack_temporary_local_file = events[1]._temporary_local_files.remove
        for event in events[2:]:
            event._temporary_local_files = []
            event.track_temporary_local_file = event._temporary_local_files.append
            event.untrack_temporary_local_file = event._temporary_local_files.remove

        async def prepare_context(event, _target, **_kwargs):
            context_ready[events.index(event)].set()
            return Outcome.success(NS(captured=NS(text=event.message_str), context=NS(key="context"),
                                      debounce=policy))

        async def prepare(event, _target, **kwargs):
            return Outcome.success({
                "context": object(), "instruction": "Use this companion persona.",
                "target_id": target.target_id, "channel": "private",
                "event_id": event.message_obj.message_id, "text": kwargs["plan"].captured.text,
            })

        plugin.staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target, settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=prepare_context,
            prepare_core_reply=AsyncMock(side_effect=prepare),
        )
        tasks = []
        try:
            for event, ready in zip(events, context_ready):
                tasks.append(asyncio.create_task(plugin.receive_companion_message(event)))
                await asyncio.wait_for(ready.wait(), 1)
                plugin.staging.prepare_core_reply.assert_not_awaited()
            await asyncio.wait_for(asyncio.gather(*tasks), 3)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        plugin.staging.prepare_core_reply.assert_awaited_once()
        self.assertIs(plugin.staging.prepare_core_reply.await_args.args[0], events[-1])
        self.assertIs(events[-1].message_obj.message[-2], image)
        self.assertIs(events[-1].message_obj.message[-1], quote)
        self.assertEqual(events[-1].message_str, "看看这个\n图\n我说的是前一条\n你觉得呢？")
        self.assertEqual(events[1]._temporary_local_files, ["unrelated"])
        self.assertEqual(events[-1]._temporary_local_files, ["cached-image"])

    async def test_completed_handoff_without_model_or_delivery_records_silence(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(target_id="target")
        plugin.staging = NS(target_for_event=lambda _: target,
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True)))
        plugin._core_followup_guard = ENTRY.CoreReplyFollowUpGuard(host_serializes_media=True)
        plugin._record_no_reply = Mock()
        prepared = {"event_ref": "silent-event", "origin_key": "origin", "channel": "private"}

        async def pipeline(*, request_seen=False, sent=False, stopped=False, delay=False):
            event = CoreReplyEvent()
            event.get_sender_id = lambda: "200"
            ENTRY.prepare_core_reply_event(event, prepared, authorize=AsyncMock())
            await plugin._enter_core_reply_followup_guard(
                event, prepared=prepared, event_ref=prepared["event_ref"], channel="private")
            event.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_core_request_seen"] = request_seen
            event._has_send_oper = sent
            if stopped:
                event.stop_event()
            if delay:
                plugin._watch_core_handoff_delay(event, prepared["event_ref"], timeout_seconds=0)
                await asyncio.sleep(0.001)
            return event

        for options in ({"request_seen": True}, {"sent": True}, {"stopped": True}):
            await asyncio.create_task(pipeline(**options))
        plugin._record_no_reply.assert_not_called()

        silent = await asyncio.create_task(pipeline())
        await asyncio.sleep(0)
        plugin._record_no_reply.assert_called_once_with(
            silent, "core_pipeline_silent", origin_key="origin", channel="private",
            event_ref="silent-event", stage="core_handoff", turn="silent-event")
        self.assertTrue(silent.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_presence_finished"])
        await asyncio.gather(*plugin._silent_core_notices)
        self.assertIn("可以再发一次", silent.sent[0].chain[0].text)
        plugin.staging.authorize_core_reply.assert_awaited_once_with(silent, target, prepared)

        plugin.staging.authorize_core_reply.return_value = Outcome.failed("message_withdrawn", "withdrawn")
        denied = await asyncio.create_task(pipeline())
        await asyncio.sleep(0)
        await asyncio.gather(*plugin._silent_core_notices)
        self.assertEqual(denied.sent, [])

        plugin.staging.authorize_core_reply.return_value = Outcome.success(True)
        plugin._record_no_reply.reset_mock()
        completed = await asyncio.create_task(pipeline(request_seen=True, delay=True))
        self.assertEqual(completed.sent, [])
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(pipeline(delay=True))
        await asyncio.sleep(0)
        plugin._record_no_reply.assert_called_once()
        timed_out = plugin._record_no_reply.call_args.args[0]
        self.assertEqual(plugin._record_no_reply.call_args.args[1], "core_pipeline_stalled")
        await asyncio.gather(*plugin._silent_core_notices)
        self.assertEqual(len(timed_out.sent), 1)
        self.assertIn("可以再发一次", timed_out.sent[0].chain[0].text)

    async def test_same_native_message_id_is_suppressed_before_a_second_turn(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(target_id="target")
        first, second, no_id = CoreReplyEvent(), CoreReplyEvent(), CoreReplyEvent()
        first.message_obj.message_id = "1555918896"
        second.message_obj.message_id = "1555918896"

        self.assertFalse(plugin._private_delivery_duplicate(first, target))
        self.assertTrue(plugin._private_delivery_duplicate(second, target))
        self.assertFalse(plugin._private_delivery_duplicate(no_id, target))

    async def test_admitted_private_turn_uses_core_and_rechecks_before_delivery(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        event.message_obj.message_id = "1555918896"
        target = NS(key="target", target_id="target")
        prepared = {
            "context": object(),
            "instruction": "Use this companion persona.",
            "prompt_instruction": "Reply conversationally.",
            "stable_prompt_instruction": "Use the configured companion voice.",
            "target_id": "target",
            "channel": "private",
            "event_id": "event-1",
        }
        staging = NS(
            runtime=None,
            now=lambda: None,
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(
                reply_enabled=AsyncMock(return_value=True),
                schedule_observe=Mock(),
            ),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())

        await plugin.receive_companion_message(event)

        staging.persona_mapping_for_event.assert_not_awaited()
        staging.prepare_core_reply.assert_awaited_once_with(event, target, group_admission=None)
        duplicate_event = CoreReplyEvent()
        duplicate_event.message_obj.message_id = "1555918896"
        await plugin.receive_companion_message(duplicate_event)
        staging.prepare_core_reply.assert_awaited_once_with(event, target, group_admission=None)
        self.assertFalse(getattr(duplicate_event, "sent", []))
        self.assertTrue(event.is_wake)
        self.assertTrue(event.is_at_or_wake_command)
        self.assertFalse(event.call_llm)

        request = NS(system_prompt="AstrBot base prompt")
        await plugin.prepare_companion_core_request(event, request)
        staging.session.core_reply_observations.phase.assert_called_once()
        self.assertEqual(staging.session.core_reply_observations.phase.call_args.args[1], "running")
        self.assertNotIn(prepared["instruction"], request.system_prompt)
        self.assertIn(prepared["stable_prompt_instruction"], request.system_prompt)
        self.assertNotIn(prepared["prompt_instruction"], request.system_prompt)
        self.assertIn(prepared["prompt_instruction"], request.extra_user_content_parts[-1].text)
        self.assertTrue(request.extra_user_content_parts[-1]._no_save)
        steps = event.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["_preparation_steps"]
        self.assertEqual([item["name"] for item in steps], ["request_authorization", "prompt_injection",
            "parallel_prefetch", "passive_cadence", "send_tool_injection", "perception_injection"])
        self.assertTrue(all(type(item["elapsed_ms"]) is int and item["elapsed_ms"] >= 0 for item in steps))
        staging.authorize_core_reply.assert_awaited_once()
        authorization_args = staging.authorize_core_reply.await_args.args
        self.assertEqual(authorization_args[:2], (event, target))
        prepared_for_core = authorization_args[2]
        self.assertEqual(prepared_for_core["event_id"], prepared["event_id"])
        self.assertEqual(prepared_for_core["channel"], "private")

        await event.send("Other plugin notice")
        self.assertEqual(staging.authorize_core_reply.await_count, 1)

        await plugin.guard_companion_core_delivery(event)
        await event.send("AstrBot core reply")
        self.assertEqual(staging.authorize_core_reply.await_count, 2)
        self.assertEqual(event.sent, ["Other plugin notice", "AstrBot core reply"])

        await plugin.observe_companion_core_reply_sent(event)
        self.assertIs(event.send.__self__, event)
        self.assertIs(event.send.__func__, CoreReplyEvent._send)

    async def test_face_only_private_turn_opens_no_follow_up_window(self):
        """纯表情消息没有正文，不能开「等首个模型请求」的合并窗口。

        窗口一旦开着，后来的普通消息会被并进这轮永远不会发出的回复里并被抑制，
        表现就是「发一个表情卡住整个对话」。
        """
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        first, second = CoreReplyEvent(), CoreReplyEvent()
        first.message_obj.message = [NS(type="Face", id="13")]
        first.message_obj.message_id = "native-face"
        first.message_str = "[表情:13]"
        second.message_obj.message = [NS(type="Plain", text="正经说话")]
        second.message_obj.message_id = "native-text"
        second.message_str = "正经说话"
        target = NS(key="target", target_id="target")
        plan = NS(captured=NS(text="正经说话"), context=NS(key="context"),
                  debounce=Policy(enabled=False))
        prepared_by_event = {
            "native-face": {
                "context": object(), "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private", "event_id": "native-face",
                "event_ref": "event-face", "text": "",
                "native_input": NS(text="", event_id="native-face"),
            },
            "native-text": {
                "context": object(), "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private", "event_id": "native-text",
                "event_ref": "event-text", "text": "正经说话",
                "native_input": NS(text="正经说话", event_id="native-text"),
            },
        }

        async def prepare(_event, _target, **_kwargs):
            return Outcome.success(prepared_by_event[_event.message_obj.message_id])

        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())

        await plugin.receive_companion_message(first)
        self.assertIsNone(plugin._private_reply_followups().active_for("target"))
        self.assertTrue(first.is_wake)

        await plugin.receive_companion_message(second)
        # 第二条消息没有被并进表情轮：它自己走完准入并交给核心。
        self.assertEqual(staging.prepare_core_reply.await_count, 2)
        self.assertTrue(second.is_wake)
        window = plugin._private_reply_followups().active_for("target")
        self.assertIsNotNone(window)
        self.assertIs(window.event, second)

    async def test_post_debounce_follow_up_joins_the_first_pending_model_request(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        first, second = CoreReplyEvent(), CoreReplyEvent()
        for event, text, identifier, created_at in (
                (first, "早上吃了什么", "native-first", 1_700_000_000),
                (second, "中午又吃了什么", "native-second", 1_700_000_001)):
            event.message_str = text
            event.message_obj.message = [NS(type="Plain", text=text)]
            event.message_obj.raw_message["message_id"] = identifier
            event.created_at = created_at
        target = NS(key="target", target_id="target")
        plan = NS(captured=NS(text="早上吃了什么"), context=NS(key="context"),
                  debounce=Policy(enabled=False))
        prepared = {
            "context": object(), "instruction": "Use this companion persona.",
            "prompt_instruction": "Reply conversationally.",
            "stable_prompt_instruction": "Use the configured companion voice.",
            "target_id": "target", "channel": "private", "event_id": "native-first",
            "event_ref": "event-first", "text": "早上吃了什么",
            "native_input": NS(text="早上吃了什么", event_id="native-first"),
        }
        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())

        await plugin.receive_companion_message(first)
        self.assertTrue(first.is_wake)
        self.assertTrue(first.is_at_or_wake_command)
        self.assertEqual(staging.prepare_core_reply.await_count, 1)

        await plugin.receive_companion_message(second)
        self.assertTrue(second.call_llm)
        self.assertFalse(second.is_wake)
        self.assertEqual(staging.prepare_core_reply.await_count, 1)

        request = NS(system_prompt="AstrBot base prompt", prompt="早上吃了什么",
                     extra_user_content_parts=[])
        await plugin.prepare_companion_core_request(first, request)
        self.assertEqual(request.prompt, "早上吃了什么\n中午又吃了什么")
        current = first.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]
        self.assertEqual(current["text"], "早上吃了什么\n中午又吃了什么")
        self.assertEqual(current["debounced_message_count"], 2)
        self.assertEqual([item["text"] for item in current["debounced_inputs"]],
                         ["早上吃了什么", "中午又吃了什么"])

    async def test_private_text_burst_uses_latest_event_for_merge_and_authorization(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        first, second = CoreReplyEvent(), CoreReplyEvent()
        for event, text, identifier, created_at in (
                (first, "在吗", "native-first", 1_700_000_000),
                (second, "我想问你个事", "native-latest", 1_700_000_001)):
            event.message_str = text
            event.message_obj.message = [NS(type="Plain", text=text)]
            event.message_obj.raw_message["message_id"] = identifier
            event.created_at = created_at
        target = NS(key="target", target_id="target")
        prepared_results = []
        first_context_started = asyncio.Event()
        second_context_started = asyncio.Event()
        release_first_context = asyncio.Event()
        plan = NS(captured=NS(text="在吗"), context=NS(key="context"),
                  debounce=Policy(enabled=True, min_seconds=0.05,
                                 max_seconds=0.08, total_seconds=0.2))

        async def prepare_context(event, _target, **_kwargs):
            if event is first:
                first_context_started.set()
                await release_first_context.wait()
            else:
                second_context_started.set()
            return Outcome.success(plan)

        async def prepare(event, _target, **kwargs):
            self.assertIs(event, second)
            self.assertIs(kwargs.get("plan"), plan)
            self.assertEqual(plan.captured.text, "在吗\n我想问你个事")
            prepared = {
                "context": object(), "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private",
                "event_id": event.message_obj.raw_message["message_id"],
                "text": event.message_str,
                "native_input": NS(text=event.message_str,
                                    event_id=event.message_obj.raw_message["message_id"]),
            }
            prepared_results.append(prepared)
            return Outcome.success(prepared)

        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(side_effect=prepare_context),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())
        first_task = asyncio.create_task(plugin.receive_companion_message(first))
        second_task = None
        try:
            await asyncio.wait_for(first_context_started.wait(), 2)
            second_task = asyncio.create_task(plugin.receive_companion_message(second))
            await asyncio.wait_for(second_context_started.wait(), 2)
            release_first_context.set()
            await asyncio.wait_for(asyncio.gather(first_task, second_task), 2)
        finally:
            release_first_context.set()
            for task in (first_task, second_task):
                if task is not None and not task.done():
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
        staging.prepare_core_reply.assert_awaited_once()
        self.assertIs(staging.prepare_core_reply.await_args.args[0], second)
        self.assertEqual(first.message_str, "在吗")
        self.assertTrue(first.call_llm)
        self.assertTrue(second.is_wake)
        self.assertTrue(second.is_at_or_wake_command)
        self.assertEqual(second.message_str, "在吗\n我想问你个事")
        self.assertEqual(len(prepared_results), 1)
        current = second.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]
        self.assertEqual(current["event_id"], "native-latest")
        self.assertEqual(current["native_input"].event_id, "native-latest")
        self.assertEqual(current["text"], second.message_str)
        self.assertEqual(current["debounced_message_count"], 2)
        self.assertEqual([item["text"] for item in current["debounced_inputs"]], ["在吗", "我想问你个事"])

        await plugin.guard_companion_core_delivery(second)
        await second.send("回复正文")
        auth_event, auth_target, authorized = staging.authorize_core_reply.await_args.args
        self.assertIs(auth_event, second)
        self.assertIs(auth_target, target)
        self.assertEqual(authorized["event_id"], "native-latest")

    async def test_stale_event_reply_disabled_does_not_abort_latest_pending(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        first, second = CoreReplyEvent(), CoreReplyEvent()
        for event, text, identifier in ((first, "在吗", "native-first"),
                                        (second, "我想问你个事", "native-latest")):
            event.message_str = text
            event.message_obj.message = [NS(type="Plain", text=text)]
            event.message_obj.raw_message["message_id"] = identifier
        target = NS(key="target", target_id="target")
        first_check_started = asyncio.Event()
        release_first_check = asyncio.Event()
        second_context_started = asyncio.Event()
        plan = NS(captured=NS(text="我想问你个事"), context=NS(key="context"),
                  debounce=Policy(enabled=True, min_seconds=0.03,
                                 max_seconds=0.05, total_seconds=0.12))

        async def reply_enabled(event):
            if event is first:
                first_check_started.set()
                await release_first_check.wait()
                return False
            return True

        async def prepare_context(event, _target, **_kwargs):
            if event is second:
                second_context_started.set()
            return Outcome.success(plan)

        async def prepare(event, _target, **_kwargs):
            return Outcome.success({
                "context": object(), "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private", "event_id": "native-latest",
                "text": event.message_str, "native_input": NS(text=event.message_str),
            })

        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            settings=NS(enabled=True), session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(side_effect=reply_enabled), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(side_effect=prepare_context),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())
        first_task = asyncio.create_task(plugin.receive_companion_message(first))
        second_task = None
        try:
            await asyncio.wait_for(first_check_started.wait(), 2)
            second_task = asyncio.create_task(plugin.receive_companion_message(second))
            await asyncio.wait_for(second_context_started.wait(), 2)
            release_first_check.set()
            await asyncio.wait_for(asyncio.gather(first_task, second_task), 2)
        finally:
            release_first_check.set()
            for task in (first_task, second_task):
                if task is not None and not task.done():
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task

        self.assertTrue(first.call_llm)
        staging.prepare_core_reply.assert_awaited_once()
        self.assertIs(staging.prepare_core_reply.await_args.args[0], second)
        self.assertTrue(second.is_at_or_wake_command)

    async def test_stale_busy_check_cannot_suppress_reused_latest_event(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        event.message_obj.message = [NS(type="Plain", text="在吗")]
        event.message_obj.raw_message["message_id"] = "native-first"
        event.message_str = "在吗"
        event.created_at = 1_700_000_000
        target = NS(key="target", target_id="target")
        first_check_started = asyncio.Event()
        release_first_check = asyncio.Event()
        latest_context_started = asyncio.Event()
        reply_checks = 0
        plan = NS(captured=NS(text="在吗"), context=NS(key="context"),
                  debounce=Policy(enabled=True, min_seconds=0.02,
                                 max_seconds=0.03, total_seconds=0.08))

        async def reply_enabled(_event):
            nonlocal reply_checks
            reply_checks += 1
            if reply_checks == 1:
                first_check_started.set()
                await release_first_check.wait()
                return False
            return True

        async def prepare_context(_event, _target, **_kwargs):
            latest_context_started.set()
            return Outcome.success(plan)

        async def prepare(current, _target, **kwargs):
            self.assertIs(current, event)
            self.assertEqual(kwargs["plan"].captured.text, "在吗\n我想问你个事")
            event_id = current.message_obj.raw_message["message_id"]
            return Outcome.success({
                "context": object(), "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private", "event_id": event_id,
                "text": current.message_str, "native_input": NS(text=current.message_str, event_id=event_id),
            })

        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            settings=NS(enabled=True), session=NS(profile=NS(target=target)),
            session_topology=NS(reply_enabled=AsyncMock(side_effect=reply_enabled), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(side_effect=prepare_context),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging
        staging.session.core_reply_observations = NS(phase=Mock())
        first_task = asyncio.create_task(plugin.receive_companion_message(event))
        latest_task = None
        try:
            await asyncio.wait_for(first_check_started.wait(), 2)
            event.message_obj.message = [NS(type="Plain", text="我想问你个事")]
            event.message_obj.raw_message["message_id"] = "native-latest"
            event.message_str = "我想问你个事"
            event.created_at = 1_700_000_001
            latest_task = asyncio.create_task(plugin.receive_companion_message(event))
            await asyncio.wait_for(latest_context_started.wait(), 2)
            await asyncio.wait_for(latest_task, 2)
            release_first_check.set()
            await asyncio.wait_for(first_task, 2)
        finally:
            release_first_check.set()
            for task in (first_task, latest_task):
                if task is not None and not task.done():
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task

        staging.prepare_core_reply.assert_awaited_once()
        self.assertIs(staging.prepare_core_reply.await_args.args[0], event)
        self.assertEqual(event.message_str, "在吗\n我想问你个事")
        self.assertEqual(event.message_obj.raw_message["message_id"], "native-latest")
        self.assertFalse(event.call_llm)
        self.assertEqual(event.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]["event_id"],
                         "native-latest")

    async def test_core_request_injects_configured_model_route_perception(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        event.extra["selected_provider"] = "chat-route"
        target = NS(key="target", target_id="target")
        provider = NS(provider_config={"id": "chat-route", "modalities": ["text", "image"]},
                      meta=lambda: NS(id="chat-route"), get_model=lambda: "qwen-chat-alias")
        tts = NS(provider_config={"id": "voice-route", "type": "fishaudio_tts_api"},
                 get_model=lambda: "drama-3", get_audio=AsyncMock())
        observations = NS(phase=Mock())
        staging = NS(
            runtime=None,
            now=lambda: None,
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=NS(enabled=True),
            context=NS(get_provider_by_id=Mock(side_effect=lambda key: tts if key == "voice-route" else provider),
                       get_using_provider_async=AsyncMock(), get_all_tts_providers=lambda: [tts]),
            session=NS(profile=NS(target=target), core_reply_observations=observations),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply=AsyncMock(return_value=Outcome.success({
                "context": NS(scope=NS(platform="qq-main")),
                "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "perception_options": (True, True, True),
                "diagnostic_route_enabled": True,
                "configured_voice_reply_policy": VoiceReplyPolicy(provider_id="voice-route", trigger_mode="request"),
                "target_id": "target", "channel": "private", "event_id": "event-1",
            })),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging

        await plugin.receive_companion_message(event)
        request = NS(system_prompt="AstrBot base prompt", model=None, image_urls=[], audio_urls=[], func_tool=None)
        await plugin.prepare_companion_core_request(event, request)

        self.assertIn("陪伴感知与自然表达", request.system_prompt)
        self.assertIn("Use the configured companion voice.", request.system_prompt)
        self.assertNotIn("Reply conversationally.", request.system_prompt)
        self.assertNotIn("chat-route", request.system_prompt)
        perception = request.extra_user_content_parts[-1].text
        self.assertIn("Reply conversationally.", perception)
        self.assertIn('"platform":"qq-main"', perception)
        self.assertIn('"provider_id":"chat-route"', perception)
        self.assertIn('"model":"qwen-chat-alias"', perception)
        self.assertIn('"values":["text","image"]', perception)
        self.assertIn('"tts_route":', perception)
        self.assertIn('"provider_id":"voice-route"', perception)
        self.assertIn('"model":"drama-3"', perception)
        self.assertIn('"companion_voice_active_this_turn":false', perception)
        self.assertNotIn("drama-3", request.system_prompt)
        tts.get_audio.assert_not_awaited()
        staging.context.get_using_provider_async.assert_not_awaited()

    async def test_native_runner_completion_observes_assistant_empty_and_error_phases_without_awaiting_storage(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        phase = Mock()
        plugin.staging = NS(session=NS(core_reply_observations=NS(phase=phase)))
        event = CoreReplyEvent()
        prepared = {"event_id": "phase-event", "turn_id": "phase-turn", "context": object()}
        ENTRY.prepare_core_reply_event(event, prepared, authorize=AsyncMock(return_value=Outcome.success(True)))
        for response, expected in ((NS(role="assistant", completion_text=""), "completed"), (None, "failed"),
                                   (NS(role="err", completion_text="model failed"), "failed")):
            await plugin.observe_companion_core_agent_done(event, NS(), response)
            self.assertEqual(phase.call_args.args, (prepared, expected))
        event.get_result = lambda: NS(result_content_type=NS(name="AGENT_RUNNER_ERROR"))
        await plugin.observe_companion_core_reply_sent(event)
        self.assertEqual(phase.call_args.args, (prepared, "failed"))
        phase.side_effect = OSError("optional background unavailable")
        await plugin.observe_companion_core_agent_done(event, NS(), NS(role="assistant"))
        self.assertEqual(event.sent, [])

    async def test_admitted_group_turn_keeps_candidate_and_enables_core_wake(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        event.message_obj.type = NS(value="GroupMessage")
        event.message_str = "小星来看看"
        target = NS(key="group-target", target_id="group-target")
        group_admission = {
            "admitted": True,
            "reason": "direct_word",
            "mentioned": False,
            "context_key": "group-context",
            "event_id": "group-event-1",
        }
        prepared = {
            "context": object(),
            "instruction": "Use the group companion persona.",
            "prompt_instruction": "Reply only when appropriate.",
            "target_id": "group-target",
            "channel": "group",
            "event_id": "group-event-1",
        }
        staging = NS(
            runtime=None,
            now=lambda: None,
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target)),
            session_topology=NS(
                reply_enabled=AsyncMock(return_value=True),
                schedule_observe=Mock(),
            ),
            group_reply_candidate=AsyncMock(return_value=NS(
                failure=None, unwrap=lambda: group_admission)),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging

        await plugin.receive_companion_message(event)

        staging.persona_mapping_for_event.assert_not_awaited()
        staging.prepare_core_reply.assert_awaited_once_with(
            event, target, group_admission=group_admission)
        self.assertTrue(event.is_wake)
        self.assertTrue(event.is_at_or_wake_command)
        state = event.get_extra("_companion_v2_core_reply_context")
        self.assertEqual(state["prepared"]["channel"], "group")

    async def test_silent_admitted_group_photo_is_kept_for_the_same_speaker(self):
        from astrbot.core.message.components import Image

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        target = NS(target_id="group-target", key="group-target")
        event = CoreReplyEvent()
        event.message_obj.type = NS(value="GroupMessage")
        event.message_obj.sender = NS(user_id="200")
        event.message_obj.message_id = "photo"
        event.message_obj.message = [Image(file="https://example.invalid/photo.jpg")]
        event.message_str = ""
        prepared = {
            "context": NS(scope=object()), "instruction": "Group persona", "prompt_instruction": "Reply",
            "target_id": target.target_id, "channel": "group", "event_id": "photo",
            "native_input": NS(principal=NS(native_account_id="200")),
        }
        plugin.staging = NS(
            runtime=None, now=lambda: None, claims=lambda _: True, target_for_event=lambda _: target,
            session=NS(profile=NS(target=target)), settings=NS(enabled=True),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            group_reply_candidate=AsyncMock(return_value=Outcome.success({"admitted": True, "reason": "candidate"})),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        decision = {"suppress_reply": True, "applied_decision": {"action": "silent"}}
        with patch.object(ENTRY, "group_event_route", return_value=NS(sender_id="200", account_id="100")), \
                patch.object(ENTRY, "prepare_core_reply_decision", AsyncMock(return_value=decision)) as decide:
            await plugin.receive_companion_message(event)
        decide.assert_awaited_once()
        cache = plugin._recent_bare_image_cache()
        self.assertEqual([item.message_id for item in cache.peek(target.target_id, "200")], ["photo"])
        self.assertEqual(cache.peek(target.target_id, "201"), ())

    async def test_group_text_burst_runs_one_candidate_on_latest_event(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._group_debounce = GroupDebounce(policy=Policy(
            min_seconds=0.03, max_seconds=0.05, total_seconds=0.12))
        first, second = CoreReplyEvent(), CoreReplyEvent()
        for event, text, message_id in (
                (first, "小星", "group-first"),
                (second, "帮我看看这个方案？", "group-latest")):
            event.message_obj.type = NS(value="GroupMessage")
            event.message_obj.sender = NS(user_id="200")
            event.message_obj.message_id = message_id
            event.message_obj.message = [NS(type="Plain", text=text)]
            event.message_str = text
            event.created_at = 1_700_000_000 if event is first else 1_700_000_001
        target = NS(key="group-target", target_id="group-target")

        async def candidate(event, **kwargs):
            self.assertIs(event, second)
            self.assertEqual(event.message_str, "小星\n帮我看看这个方案？")
            self.assertEqual(kwargs["merged_event_ids"], ("group-first",))
            self.assertEqual(kwargs["latest_native_text"], "帮我看看这个方案？")
            return NS(failure=None, unwrap=lambda: {
                "admitted": True, "reason": "direct_word", "mentioned": False,
                "context_key": "group-context", "event_id": "group-latest"})

        async def prepare(event, _target, **kwargs):
            self.assertIs(event, second)
            self.assertEqual(kwargs["group_admission"]["debounced_event_ids"], ("group-first",))
            return Outcome.success({
                "context": object(), "instruction": "Group persona", "prompt_instruction": "Reply naturally",
                "target_id": "group-target", "channel": "group", "event_id": "group-latest",
                "text": event.message_str, "native_input": NS(text=event.message_str),
            })

        staging = NS(runtime=None, now=lambda: None, claims=lambda _event: True,
            target_for_event=lambda _event: target,
            session=NS(profile=NS(target=target)), settings=NS(enabled=True),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            group_reply_candidate=AsyncMock(side_effect=candidate),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)))
        plugin.staging = staging

        with patch.object(ENTRY, "group_event_route", return_value=NS(sender_id="200", account_id="100")):
            first_task = asyncio.create_task(plugin.receive_companion_message(first))
            await asyncio.sleep(0.01)
            second_task = asyncio.create_task(plugin.receive_companion_message(second))
            await asyncio.wait_for(asyncio.gather(first_task, second_task), 2)

        staging.group_reply_candidate.assert_awaited_once_with(
            second, merged_event_ids=("group-first",), latest_native_text="帮我看看这个方案？")
        staging.prepare_core_reply.assert_awaited_once()
        self.assertFalse(first.is_wake)
        self.assertTrue(second.is_wake)
        prepared = second.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)["prepared"]
        self.assertEqual(prepared["debounced_message_count"], 2)
        self.assertEqual([item["text"] for item in prepared["debounced_inputs"]],
                         ["小星", "帮我看看这个方案？"])
        await plugin._group_debounce.close()

    async def test_slow_directory_observation_does_not_delay_intake_or_model_response(self):
        from astrbot_host.session_topology import SessionTopology

        temporary = TemporaryDirectory(prefix="companion-main-directory-")
        self.addCleanup(temporary.cleanup)
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        target = NS(key="target", target_id="target")
        staging = NS(data_root=Path(temporary.name), _terminated=False, runtime=None, now=lambda: None,
            claims=lambda event: True, target_for_event=lambda event: target,
            persona_mapping_for_event=AsyncMock(return_value=NS(role_id="persona")),
            session=NS(profile=NS(target=target)), settings=NS(enabled=True),
            prepare_core_reply=AsyncMock(return_value=Outcome.success({"event_id": "directory-slow"})),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)))
        topology = SessionTopology(staging)
        staging.session_topology = topology
        topology.reply_enabled = AsyncMock(return_value=True)
        entered, release = asyncio.Event(), asyncio.Event()

        async def slow_observe(event):
            entered.set()
            await release.wait()

        topology.observe = slow_observe
        plugin.staging = staging
        try:
            await asyncio.wait_for(plugin.receive_companion_message(event), 2)
            await asyncio.wait_for(entered.wait(), 2)
            self.assertTrue(event.is_at_or_wake_command)
            self.assertTrue(topology._pending)
            await asyncio.wait_for(plugin.observe_companion_model_session(event,
                NS(role="assistant", completion_text="摸摸你")), 2)
        finally:
            release.set()
            await topology.close()
        self.assertFalse(topology._pending)

    async def test_hot_reload_new_instance_adopts_in_flight_core_reply(self):
        event = CoreReplyEvent()
        event.get_result = lambda: NS(result_content_type=NS(name="LLM_RESULT"))
        target = NS(key="target", target_id="target")
        prepared = {
            "context": object(),
            "instruction": "Use this companion persona.",
            "target_id": "target",
            "channel": "private",
            "event_id": "in-flight-event",
            "event_ref": "in-flight-event",
            "origin_key": "origin",
        }
        old_authorize = AsyncMock(return_value=Outcome.failed(
            "host_not_claimed", "the native event is outside the active configured targets"))
        on_denied = Mock()
        old_owner = object()
        ENTRY.prepare_core_reply_event(
            event, prepared, authorize=old_authorize, on_denied=on_denied, owner=old_owner)
        ENTRY.activate_core_reply_delivery_guard(event)

        with self.assertRaises(TaskError):
            await event.send("stale host reply")
        self.assertEqual(event.sent, [])
        on_denied.assert_called_once()

        new_authorize = AsyncMock(return_value=Outcome.success(True))
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(
            now=lambda: None,
            target_for_event=lambda _event: target,
            authorize_core_reply=new_authorize,
            session=NS(),
        )

        await plugin.guard_companion_core_delivery(event)
        state = event.get_extra(ENTRY.CORE_REPLY_CONTEXT_EXTRA)
        self.assertIs(state["owner"], old_owner)
        self.assertTrue(state["denial_notified"])
        new_authorize.assert_not_awaited()

        require_running = Mock()
        plugin.staging.session.application = NS(require_running=require_running)
        await plugin.guard_companion_core_delivery(event)
        require_running.assert_called_once()
        self.assertIs(state["owner"], plugin._core_reply_owner_token())
        self.assertFalse(state["denial_notified"])

        await event.send("recovered core reply")

        new_authorize.assert_awaited_once()
        self.assertEqual(new_authorize.await_args.args[:2], (event, target))
        self.assertEqual(event.sent, ["recovered core reply"])
        self.assertEqual((state["send_attempts"], state["send_returns"], state["send_unknown"]), (1, 1, 0))


    async def test_denied_send_names_the_gate_and_says_the_reply_was_not_sent(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(now=lambda: None)
        plugin._record_no_reply = Mock()
        event = CoreReplyEvent()
        prepared = {"event_ref": "offline-event", "origin_key": "origin", "channel": "group"}

        callbacks = plugin._core_reply_delivery_callbacks(event, prepared, target=None)
        with patch.object(ENTRY.logger, "warning") as warning:
            callbacks["on_denied"](prepared, TaskError(
                "host_client_offline", "this account's native client is not connected"))

        self.assertEqual(plugin._record_no_reply.call_args.args[1], "core_reply_send_denied")
        self.assertEqual(plugin._record_no_reply.call_args.kwargs["code"], "host_client_offline")
        template, *arguments = warning.call_args.args
        self.assertIn("这条已生成的回复没有发出", template)
        self.assertEqual(arguments[1], "host_client_offline")
        self.assertEqual(arguments[2], ENTRY.CORE_REPLY_SEND_DENIAL_HINTS["host_client_offline"])

    async def test_recall_before_followup_start_suppresses_msg1_and_corrected_msg2_runs_cleanly(self):
        """Recall before follow-up window start suppresses msg #1 so corrected msg #2 runs cleanly."""
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._record_no_reply = Mock()
        scope = ScopeRef(
            installation_id="inst-test", platform="qq-main", kind=ScopeKind.PRIVATE,
            native_scope_id="200", bot_id="bot-1", account_id="100",
            conversation_id="conv-1", session_id="200",
        )
        recalled_ids: set[str] = set()
        application = NS(
            messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
            reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
            tasks=NS(now=lambda: None),
        )
        target = NS(key="target", target_id="target")

        first, second = CoreReplyEvent(), CoreReplyEvent()
        first_text = "你能看到我的具体位置吗？\n我目前在一什么方式出行？"
        second_text = "你能看到我的具体位置吗？\n我目前在以什么方式出行？"
        for ev, text, mid, ts in (
            (first, first_text, "-100101", 1_700_000_000),
            (second, second_text, "-100102", 1_700_000_008),
        ):
            ev.message_str = text
            ev.message_obj.message = [NS(type="Plain", text=text)]
            ev.message_obj.message_id = mid
            ev.message_obj.raw_message["message_id"] = int(mid)
            ev.created_at = ts

        async def prepare(ev, _target, **_kwargs):
            mid = ev.message_obj.message_id
            # Simulate user recalling msg #1 while prepare_core_reply is in flight
            # (before PrivateReplyFollowUps.start runs).
            if ev is first:
                recalled_ids.add(mid)
            return Outcome.success({
                "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
                "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private",
                "event_id": mid, "event_ref": f"ref-{mid}",
                "text": ev.message_str,
                "native_input": NS(text=ev.message_str, event_id=mid, principal=NS(native_account_id="200")),
            })

        async def authorize(_ev, _target, current):
            ids = current.get("surviving_event_ids")
            if ids is None:
                ids = (current["event_id"],)
            if not any(mid not in recalled_ids for mid in ids):
                return Outcome.failed("message_withdrawn", "the trigger message was withdrawn")
            return Outcome.success(True)

        plan = NS(captured=NS(text=first_text), context=NS(key="context"), debounce=Policy(enabled=False))
        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _ev: True,
            target_for_event=lambda _ev: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target), application=application,
                       core_reply_observations=NS(phase=Mock())),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(side_effect=authorize),
        )
        plugin.staging = staging

        # 1. Msg #1 arrives and is recalled before follow-up window opens.
        await plugin.receive_companion_message(first)
        self.assertFalse(first.is_wake)
        self.assertTrue(first.is_stopped())
        self.assertIsNone(plugin._private_reply_followups().active_for("target"))

        # 2. Corrected msg #2 arrives 4 seconds later: runs its own full turn cleanly!
        await plugin.receive_companion_message(second)
        self.assertTrue(second.is_wake)
        self.assertFalse(second.call_llm)
        self.assertEqual(staging.prepare_core_reply.await_count, 2)
        window = plugin._private_reply_followups().active_for("target")
        self.assertIsNotNone(window)
        self.assertIs(window.event, second)

        request = NS(system_prompt="AstrBot base prompt", prompt=second_text,
                     retrieval_query=second_text, conversation=NS(cid="cid-2"),
                     extra_user_content_parts=[])
        await plugin.prepare_companion_core_request(second, request)
        self.assertFalse(second.is_stopped())
        self.assertEqual(request.prompt, second_text)
        self.assertIsNotNone(request.conversation)

    async def test_recall_abort_immediately_releases_followup_window_so_corrected_msg2_is_never_folded(self):
        import sys
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        entry_core_reply = sys.modules[ENTRY.__package__ + ".astrbot_host.core_reply"]
        abort_active_core_reply = entry_core_reply.abort_active_core_reply

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._record_no_reply = Mock()
        scope = ScopeRef(
            installation_id="inst-test", platform="qq-main", kind=ScopeKind.PRIVATE,
            native_scope_id="200", bot_id="bot-1", account_id="100",
            conversation_id="conv-1", session_id="200",
        )
        recalled_ids: set[str] = set()
        application = NS(
            messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
            reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
            tasks=NS(now=lambda: None),
        )
        target = NS(key="target", target_id="target")

        first, second = CoreReplyEvent(), CoreReplyEvent()
        for ev, text, mid, ts in (
            (first, "错别字消息", "-100101", 1_700_000_000),
            (second, "修正后的完整提问", "-100102", 1_700_000_004),
        ):
            ev.message_str = text
            ev.message_obj.message = [NS(type="Plain", text=text)]
            ev.message_obj.message_id = mid
            ev.message_obj.raw_message["message_id"] = int(mid)
            ev.created_at = ts

        async def prepare(ev, _target, **_kwargs):
            mid = ev.message_obj.message_id
            return Outcome.success({
                "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
                "instruction": "Use this companion persona.",
                "prompt_instruction": "Reply conversationally.",
                "stable_prompt_instruction": "Use the configured companion voice.",
                "target_id": "target", "channel": "private",
                "event_id": mid, "event_ref": f"ref-{mid}",
                "text": ev.message_str,
                "native_input": NS(text=ev.message_str, event_id=mid, principal=NS(native_account_id="200")),
            })

        plan = NS(captured=NS(text="错别字消息"), context=NS(key="context"), debounce=Policy(enabled=False))
        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _ev: True,
            target_for_event=lambda _ev: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target), application=application,
                       core_reply_observations=NS(phase=Mock())),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging

        # 1. Msg #1 is admitted and opens the follow-up window.
        await plugin.receive_companion_message(first)
        self.assertIsNotNone(plugin._private_reply_followups().active_for("target"))

        # 2. User recalls msg #1 -> abort_active_core_reply aborts msg #1 AND releases window.
        recalled_ids.add("-100101")
        aborted = abort_active_core_reply(scope, "-100101", application=application)
        self.assertEqual(aborted, 1)
        self.assertTrue(first.is_stopped())
        self.assertIsNone(plugin._private_reply_followups().active_for("target"))

        # 3. Corrected msg #2 arrives and starts its own clean turn (never folded into msg #1).
        await plugin.receive_companion_message(second)
        self.assertTrue(second.is_wake)
        self.assertFalse(second.call_llm)
        self.assertEqual(staging.prepare_core_reply.await_count, 2)
        self.assertIs(plugin._private_reply_followups().active_for("target").event, second)
        ENTRY.restore_core_reply_event(first)
        ENTRY.restore_core_reply_event(second)

    async def test_folded_followup_survives_recalled_first_message_and_strips_recalled_text(self):
        import sys
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        entry_core_reply = sys.modules[ENTRY.__package__ + ".astrbot_host.core_reply"]
        abort_active_core_reply = entry_core_reply.abort_active_core_reply

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._record_no_reply = Mock()
        scope = ScopeRef(
            installation_id="inst-test", platform="qq-main", kind=ScopeKind.PRIVATE,
            native_scope_id="200", bot_id="bot-1", account_id="100",
            conversation_id="conv-1", session_id="200",
        )
        recalled_ids: set[str] = set()
        application = NS(
            messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
            reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
            tasks=NS(now=lambda: None),
        )
        target = NS(key="target", target_id="target")

        first, second = CoreReplyEvent(), CoreReplyEvent()
        first_text = "你能看到我的具体位置吗？\n我目前在一什么方式出行？"
        second_text = "你能看到我的具体位置吗？\n我目前在以什么方式出行？"
        for ev, text, mid, ts in (
            (first, first_text, "-100101", 1_700_000_000),
            (second, second_text, "-100102", 1_700_000_002),
        ):
            ev.message_str = text
            ev.message_obj.message = [NS(type="Plain", text=text)]
            ev.message_obj.message_id = mid
            ev.message_obj.raw_message["message_id"] = int(mid)
            ev.created_at = ts

        prepared = {
            "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
            "instruction": "Use this companion persona.",
            "prompt_instruction": "Reply conversationally.",
            "stable_prompt_instruction": "Use the configured companion voice.",
            "target_id": "target", "channel": "private",
            "event_id": "-100101", "event_ref": "event-first",
            "text": first_text,
            "native_input": NS(text=first_text, event_id="-100101", principal=NS(native_account_id="200")),
        }

        async def authorize(_ev, _target, current):
            ids = current.get("surviving_event_ids")
            if ids is None:
                ids = (current["event_id"],)
            if not any(mid not in recalled_ids for mid in ids):
                return Outcome.failed("message_withdrawn", "all turn inputs withdrawn")
            return Outcome.success(True)

        plan = NS(captured=NS(text=first_text), context=NS(key="context"), debounce=Policy(enabled=False))
        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _ev: True,
            target_for_event=lambda _ev: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target), application=application,
                       core_reply_observations=NS(phase=Mock())),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(side_effect=authorize),
        )
        plugin.staging = staging

        # 1. Msg #1 admitted, msg #2 folded BEFORE msg #1 is recalled.
        await plugin.receive_companion_message(first)
        await plugin.receive_companion_message(second)
        self.assertTrue(second.call_llm)

        # 2. User recalls msg #1 -> surviving msg #2 keeps the turn alive!
        recalled_ids.add("-100101")
        self.assertEqual(abort_active_core_reply(scope, "-100101", application=application), 0)
        self.assertFalse(first.is_stopped())

        # 3. on_llm_request strips recalled msg #1 and runs LLM on surviving msg #2 only.
        request = NS(system_prompt="AstrBot base prompt", prompt=first_text,
                     retrieval_query=first_text, conversation=NS(cid="cid-surviving"),
                     extra_user_content_parts=[])
        await plugin.prepare_companion_core_request(first, request)
        self.assertFalse(first.is_stopped())
        self.assertEqual(request.prompt, second_text)
        self.assertEqual(request.retrieval_query, second_text)
        self.assertNotIn("一什么方式", request.prompt)
        current = first.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]
        self.assertEqual(current["text"], second_text)
        self.assertEqual([item["text"] for item in current["debounced_inputs"]], [second_text])
        self.assertEqual(current["surviving_event_ids"], ("-100102",))
        self.assertEqual(current["recalled_event_ids"], ("-100101",))

        # 4. A second on_llm_request round (e.g. tool loop) does not clobber the prompt.
        round2_req = NS(system_prompt="AstrBot base prompt", prompt="",
                        conversation=NS(cid="cid-surviving"), extra_user_content_parts=[])
        await plugin.prepare_companion_core_request(first, round2_req)
        self.assertEqual(round2_req.prompt, "")

        # 5. If surviving msg #2 is ALSO recalled, abort_active_core_reply now aborts it cleanly.
        recalled_ids.add("-100102")
        self.assertEqual(abort_active_core_reply(scope, "-100102", application=application), 1)
        self.assertTrue(first.is_stopped())
        self.assertIsNone(plugin._private_reply_followups().active_for("target"))
        ENTRY.restore_core_reply_event(first)

    async def test_prepare_companion_core_request_early_abort_never_leaks_followup_window(self):
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._record_no_reply = Mock()
        target = NS(key="target", target_id="target")
        plan = NS(captured=NS(text="在吗"), context=NS(key="context"), debounce=Policy(enabled=False))

        for case in ("recall_aborted", "authorize_denied"):
            with self.subTest(case=case):
                ev = CoreReplyEvent()
                ev.message_str = "在吗"
                ev.message_obj.message = [NS(type="Plain", text="在吗")]
                ev.message_obj.message_id = f"mid-{case}"
                ev.created_at = 1_700_000_000
                prepared = {
                    "context": object(), "instruction": "Persona",
                    "prompt_instruction": "Reply", "stable_prompt_instruction": "Voice",
                    "target_id": "target", "channel": "private",
                    "event_id": f"mid-{case}", "event_ref": f"ref-{case}",
                    "text": "在吗",
                    "native_input": NS(text="在吗", event_id=f"mid-{case}"),
                }
                staging = NS(
                    runtime=None, now=lambda: None, claims=lambda _e: True,
                    target_for_event=lambda _e: target,
                    settings=NS(enabled=True),
                    session=NS(profile=NS(target=target), core_reply_observations=NS(phase=Mock())),
                    session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
                    prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
                    prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
                    authorize_core_reply=AsyncMock(
                        return_value=Outcome.failed("message_withdrawn", "withdrawn")
                        if case == "authorize_denied" else Outcome.success(True)
                    ),
                )
                plugin.staging = staging
                await plugin.receive_companion_message(ev)
                self.assertIsNotNone(plugin._private_reply_followups().active_for("target"))
                if case == "recall_aborted":
                    ev.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["recall_aborted"] = True

                req = NS(system_prompt="base", prompt="在吗", conversation=NS(cid="cid-leak"),
                         extra_user_content_parts=[])
                await plugin.prepare_companion_core_request(ev, req)

                # Follow-up window MUST be closed immediately on every early abort!
                self.assertIsNone(plugin._private_reply_followups().active_for("target"))
                self.assertTrue(ev.is_stopped())
                self.assertIsNone(req.conversation)
                ENTRY.restore_core_reply_event(ev)

    async def test_fold_private_follow_up_rejects_and_releases_window_when_owner_recalled_in_store(self):
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin._record_no_reply = Mock()
        scope = ScopeRef(
            installation_id="inst-test", platform="qq-main", kind=ScopeKind.PRIVATE,
            native_scope_id="200", bot_id="bot-1", account_id="100",
            conversation_id="conv-1", session_id="200",
        )
        recalled_ids: set[str] = set()
        application = NS(
            messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
            reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
            tasks=NS(now=lambda: None),
        )
        target = NS(key="target", target_id="target")
        first, second = CoreReplyEvent(), CoreReplyEvent()
        for ev, text, mid, ts in (
            (first, "第一条被撤回但尚未中止", "-100101", 1_700_000_000),
            (second, "第二条正常提问", "-100102", 1_700_000_005),
        ):
            ev.message_str = text
            ev.message_obj.message = [NS(type="Plain", text=text)]
            ev.message_obj.message_id = mid
            ev.message_obj.raw_message["message_id"] = int(mid)
            ev.created_at = ts

        async def prepare(ev, _target, **_kwargs):
            mid = ev.message_obj.message_id
            return Outcome.success({
                "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
                "instruction": "Persona",
                "prompt_instruction": "Reply",
                "stable_prompt_instruction": "Voice",
                "target_id": "target", "channel": "private",
                "event_id": mid, "event_ref": f"ref-{mid}",
                "text": ev.message_str,
                "native_input": NS(text=ev.message_str, event_id=mid, principal=NS(native_account_id="200")),
            })

        plan = NS(captured=NS(text=first.message_str), context=NS(key="context"), debounce=Policy(enabled=False))
        staging = NS(
            runtime=None, now=lambda: None, claims=lambda _e: True,
            target_for_event=lambda _e: target,
            settings=NS(enabled=True),
            session=NS(profile=NS(target=target), application=application,
                       core_reply_observations=NS(phase=Mock())),
            session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
            prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
            prepare_core_reply=AsyncMock(side_effect=prepare),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging

        await plugin.receive_companion_message(first)
        self.assertIsNotNone(plugin._private_reply_followups().active_for("target"))

        # Mark msg #1 recalled in store without invoking abort_active_core_reply:
        # _fold_private_follow_up must still refuse to fold msg #2 and release stale window.
        recalled_ids.add("-100101")
        await plugin.receive_companion_message(second)
        self.assertTrue(second.is_wake)
        self.assertFalse(second.call_llm)
        self.assertEqual(staging.prepare_core_reply.await_count, 2)
        self.assertIs(plugin._private_reply_followups().active_for("target").event, second)
        ENTRY.restore_core_reply_event(first)
        ENTRY.restore_core_reply_event(second)

    async def test_recalled_owner_never_leaks_text_or_forwards_when_followup_is_forward_or_text(self):
        from astrbot_host.core_reply_forwards import (
            PARSED_FORWARDS_EXTRA,
            get_parsed_forwards,
            set_parsed_forwards,
        )
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        def _forward_payload(card_id: str, snippet: str, message_id: str) -> dict:
            return {
                "version": 1,
                "source": "private_companion",
                "cards": [{
                    "forward_id": card_id,
                    "message_id": message_id,
                    "node_count": 1,
                    "truncated": False,
                    "summary_text": snippet,
                    "image_urls": [],
                    "failed": False,
                }],
                "combined_text": snippet,
                "total_nodes": 1,
                "image_urls": [],
                "truncated": False,
            }

        scope = ScopeRef(
            installation_id="inst-test", platform="qq-main", kind=ScopeKind.PRIVATE,
            native_scope_id="200", bot_id="bot-1", account_id="100",
            conversation_id="conv-1", session_id="200",
        )
        target = NS(key="target", target_id="target")

        # Case A: Owner sent recalled plain text; folded surviving follow-up is forward-only (empty text).
        with self.subTest(case="recalled_text_surviving_forward_only"):
            plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
            plugin._record_no_reply = Mock()
            recalled_ids: set[str] = set()
            application = NS(
                messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
                reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
                tasks=NS(now=lambda: None),
            )
            owner = CoreReplyEvent()
            owner.message_str = "发错了的一段私密话"
            owner.message_obj.message = [NS(type="Plain", text=owner.message_str)]
            owner.message_obj.message_id = "-200101"
            owner.message_obj.raw_message["message_id"] = -200101
            owner.created_at = 1_700_000_000

            followup = CoreReplyEvent()
            followup.message_str = ""
            followup.message_obj.message = [NS(type="Forward", id="fwd-keep")]
            followup.message_obj.message_id = "-200102"
            followup.message_obj.raw_message["message_id"] = -200102
            followup.created_at = 1_700_000_002
            set_parsed_forwards(followup, _forward_payload("fwd-keep", "保留的聊天记录内容", "-200102"))

            prepared = {
                "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
                "instruction": "Persona",
                "prompt_instruction": "Reply",
                "stable_prompt_instruction": "Voice",
                "target_id": "target", "channel": "private",
                "event_id": "-200101", "event_ref": "ref-owner",
                "text": owner.message_str,
                "native_input": NS(text=owner.message_str, event_id="-200101",
                                   principal=NS(native_account_id="200")),
            }

            async def authorize(_ev, _target, current):
                ids = current.get("surviving_event_ids")
                if ids is None:
                    ids = (current["event_id"],)
                if not any(mid not in recalled_ids for mid in ids):
                    return Outcome.failed("message_withdrawn", "all inputs recalled")
                return Outcome.success(True)

            plan = NS(captured=NS(text=owner.message_str), context=NS(key="context"),
                      debounce=Policy(enabled=False))
            plugin.staging = NS(
                runtime=None, now=lambda: None, claims=lambda _e: True,
                target_for_event=lambda _e: target, settings=NS(enabled=True),
                session=NS(profile=NS(target=target), application=application,
                           core_reply_observations=NS(phase=Mock())),
                session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
                prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
                prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
                authorize_core_reply=AsyncMock(side_effect=authorize),
            )

            await plugin.receive_companion_message(owner)
            self.assertTrue(plugin._fold_private_follow_up(
                followup, target, "ref-fwd", "", allow_empty=True))

            recalled_ids.add("-200101")
            req = NS(system_prompt="base", prompt=owner.message_str,
                     retrieval_query=owner.message_str, conversation=NS(cid="cid-a"),
                     extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(owner, req)

            self.assertFalse(owner.is_stopped())
            self.assertEqual(req.prompt, " ")
            self.assertEqual(req.retrieval_query, "")
            self.assertNotIn("私密话", req.prompt)
            self.assertNotIn("私密话", req.retrieval_query)
            parsed = get_parsed_forwards(owner)
            self.assertIsNotNone(parsed)
            self.assertIn("保留的聊天记录内容", parsed["combined_text"])
            current = owner.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]
            self.assertNotIn("私密话", current["text"])
            self.assertIn("保留的聊天记录内容", current["text"])
            injected_text = "\n".join(
                getattr(p, "text", p.get("text", "") if isinstance(p, dict) else "")
                for p in req.extra_user_content_parts
            )
            self.assertIn("保留的聊天记录内容", injected_text)
            ENTRY.restore_core_reply_event(owner)

        # Case B: Owner sent recalled forward card; folded surviving follow-up is plain text.
        with self.subTest(case="recalled_forward_surviving_text"):
            plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
            plugin._record_no_reply = Mock()
            recalled_ids = set()
            application = NS(
                messages=NS(recalls=NS(recalled=lambda _s, mid, _sender: str(mid) in recalled_ids)),
                reply_settings=NS(capture=lambda _ctx, _at: {"settings": {"recall_silence_enabled": True}}),
                tasks=NS(now=lambda: None),
            )
            owner = CoreReplyEvent()
            owner.message_str = ""
            owner.message_obj.message = [NS(type="Forward", id="fwd-recalled")]
            owner.message_obj.message_id = "-200201"
            owner.message_obj.raw_message["message_id"] = -200201
            owner.created_at = 1_700_000_010
            set_parsed_forwards(owner, _forward_payload("fwd-recalled", "已撤回的机密转发内容", "-200201"))

            followup = CoreReplyEvent()
            followup.message_str = "不用看那条了，只问你今天天气"
            followup.message_obj.message = [NS(type="Plain", text=followup.message_str)]
            followup.message_obj.message_id = "-200202"
            followup.message_obj.raw_message["message_id"] = -200202
            followup.created_at = 1_700_000_012

            prepared = {
                "context": NS(scope=scope, actor=NS(principal=NS(native_account_id="200"))),
                "instruction": "Persona",
                "prompt_instruction": "Reply",
                "stable_prompt_instruction": "Voice",
                "target_id": "target", "channel": "private",
                "event_id": "-200201", "event_ref": "ref-owner-fwd",
                "text": "[合并转发聊天记录]\n已撤回的机密转发内容",
                "native_input": NS(text="[合并转发聊天记录]", event_id="-200201",
                                   principal=NS(native_account_id="200")),
            }

            async def authorize(_ev, _target, current):
                ids = current.get("surviving_event_ids")
                if ids is None:
                    ids = (current["event_id"],)
                if not any(mid not in recalled_ids for mid in ids):
                    return Outcome.failed("message_withdrawn", "all inputs recalled")
                return Outcome.success(True)

            plan = NS(captured=NS(text="[合并转发聊天记录]"), context=NS(key="context"),
                      debounce=Policy(enabled=False))
            plugin.staging = NS(
                runtime=None, now=lambda: None, claims=lambda _e: True,
                target_for_event=lambda _e: target, settings=NS(enabled=True),
                session=NS(profile=NS(target=target), application=application,
                           core_reply_observations=NS(phase=Mock())),
                session_topology=NS(reply_enabled=AsyncMock(return_value=True), schedule_observe=Mock()),
                prepare_core_reply_context=AsyncMock(return_value=Outcome.success(plan)),
                prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
                authorize_core_reply=AsyncMock(side_effect=authorize),
            )

            await plugin.receive_companion_message(owner)
            self.assertTrue(plugin._fold_private_follow_up(
                followup, target, "ref-text", followup.message_str))

            recalled_ids.add("-200201")
            req = NS(system_prompt="base", prompt="[合并转发聊天记录]",
                     retrieval_query="[合并转发聊天记录]", conversation=NS(cid="cid-b"),
                     extra_user_content_parts=[])
            await plugin.prepare_companion_core_request(owner, req)

            self.assertFalse(owner.is_stopped())
            self.assertEqual(req.prompt, followup.message_str)
            self.assertEqual(req.retrieval_query, followup.message_str)
            self.assertIsNone(get_parsed_forwards(owner))
            self.assertIsNone(owner.get_extra(PARSED_FORWARDS_EXTRA))
            current = owner.extra[ENTRY.CORE_REPLY_CONTEXT_EXTRA]["prepared"]
            self.assertEqual(current["text"], followup.message_str)
            self.assertNotIn("机密转发", current["text"])
            injected_text = "\n".join(
                getattr(p, "text", p.get("text", "") if isinstance(p, dict) else "")
                for p in req.extra_user_content_parts
            )
            self.assertNotIn("机密转发", injected_text)
            ENTRY.restore_core_reply_event(owner)


if __name__ == "__main__":
    unittest.main()
