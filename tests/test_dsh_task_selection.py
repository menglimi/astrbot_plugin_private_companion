"""Continue one DSH task using the owner's message and confirmed choice prompt."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.dsh.task_selection import prepare_clarification
from companion_v2.conversation.segmentation import SegmentationPolicy
from tests import test_dsh_service as fixtures


class DshTaskSelectionTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = fixtures.DshServiceTests.asyncTearDown

    def setUp(self):
        fixtures.DshServiceTests.setUp(self)
        self.session["title"] = "写文档"
        self.service.store.bind(fixtures.OWNER_UMO, self.session)
        self.second_session = {**fixtures.bound_session("task-beta"), "title": "检查配置"}
        self.service.store.bind(fixtures.OWNER_UMO, self.second_session)

    async def offer(self, request_id="request"):
        event = fixtures.FakeEvent("修好了，帮我喊一声继续", message_id=request_id)
        result = await self.service.tool(event, "continue", task_id="task-beta")
        self.assertFalse(result["ok"], result)
        response = SimpleNamespace(role="assistant", completion_text="你想继续哪一个？",
                                   tools_call_name=[], result_chain=None)
        self.service.decorate_response(event, response)
        self.assertIn(self.second_session["title"], response.completion_text)
        return event, response.completion_text

    async def choose(self, message_id="choice", task_id="", title="检查配置"):
        event = fixtures.FakeEvent(title, message_id=message_id)
        return await self.service.tool(event, "continue", task_id=task_id)

    async def test_choice_requires_the_prompt_to_be_sent_on_its_original_turn(self):
        event, prompt = await self.offer()
        self.service.confirm_sent(event, "一条只有摘要的回复")
        self.service.confirm_sent(fixtures.FakeEvent(), prompt)
        self.assertFalse((await self.choose())["ok"])
        self.assertEqual(self.client.effects, [])

        self.service.confirm_sent(event, prompt)
        self.assertFalse((await self.choose(task_id=fixtures.TASK))["ok"])
        self.assertTrue((await self.choose(task_id="task-beta"))["ok"])
        self.assertFalse((await self.choose(message_id="later"))["ok"])
        self.assertEqual([params["externalSessionId"] for _, params in self.client.effects], ["task-beta"])

    async def test_full_title_and_continue_in_one_message(self):
        result = await self.choose(title="检查配置，继续")
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects[0][1]["externalSessionId"], "task-beta")

    async def test_segmented_choice_prompt_is_confirmed_after_the_last_part(self):
        event, prompt = await self.offer()
        parts = SegmentationPolicy(rule_mode="sentences", min_segment_chars=1).parts(prompt)
        self.assertGreaterEqual(len(parts), 3)
        for part in parts[:-1]:
            self.service.confirm_sent(event, part)
        self.assertFalse((await self.choose())["ok"])
        self.assertEqual(self.client.effects, [])

        self.service.confirm_sent(event, parts[-1])
        result = await self.choose()
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.effects[0][1]["externalSessionId"], "task-beta")

    async def test_duplicate_titles_require_an_explicit_task_id(self):
        self.session["title"] = self.second_session["title"]
        self.service.store.bind(fixtures.OWNER_UMO, self.session)
        event, prompt = await self.offer()
        self.service.confirm_sent(event, prompt)
        self.assertFalse((await self.choose(task_id="task-beta"))["ok"])
        self.assertFalse((await self.choose(title="检查配置，继续"))["ok"])
        self.assertTrue((await self.choose(title="DSH task-beta: 继续", task_id="task-beta"))["ok"])
        request_key = fixtures.stable_id("control", fixtures.OWNER_UMO, event.message_obj.message_id)
        self.assertEqual(self.service.store.receipt(request_key)["state"], "returned")

    async def test_expired_and_rebound_choices_are_refused(self):
        with patch("astrbot_host.dsh.task_selection.monotonic", return_value=0):
            event, prompt = await self.offer()
            self.service.confirm_sent(event, prompt)
        with patch("astrbot_host.dsh.task_selection.monotonic", return_value=301):
            self.assertFalse((await self.choose())["ok"])

        event, prompt = await self.offer("new-request")
        self.service.confirm_sent(event, prompt)
        self.service.store.bind(fixtures.OWNER_UMO, {**self.second_session, "sessionId": "different-session"})
        self.assertFalse((await self.choose())["ok"])
        self.assertEqual(self.client.effects, [])

    async def test_choices_are_limited_to_the_same_bot_account(self):
        event, prompt = await self.offer()
        self.service.confirm_sent(event, prompt)
        event = fixtures.FakeEvent("检查配置")
        event.get_self_id = lambda: "another-account"
        result = await self.service.tool(event, "continue", task_id="task-beta")
        self.assertFalse(result["ok"])
        self.assertEqual(self.client.effects, [])

    async def test_model_can_send_the_prepared_prompt_without_calling_the_tool(self):
        event = fixtures.FakeEvent("继续", message_id="plain-request")
        clarification = prepare_clarification(self.service, event, self.authorized_context)
        self.assertIsNotNone(clarification)
        self.assertFalse((await self.choose())["ok"])
        self.service.confirm_sent(event, clarification.prompt)
        self.assertTrue((await self.choose())["ok"])

    async def test_concurrent_answers_and_replayed_request_dispatch_once(self):
        event, prompt = await self.offer()
        self.service.confirm_sent(event, prompt)
        state_requested, release_state = asyncio.Event(), asyncio.Event()
        original_request = self.client.request

        async def request(method, params):
            if method == "session.getState":
                state_requested.set()
                await release_state.wait()
            return await original_request(method, params)

        with patch.object(self.client, "request", side_effect=request):
            first = asyncio.create_task(self.choose("first-choice"))
            await asyncio.wait_for(state_requested.wait(), timeout=1)
            second = asyncio.create_task(self.choose("second-choice"))
            await asyncio.sleep(0)
            release_state.set()
            first_result, second_result = await asyncio.gather(first, second)
        self.assertTrue(first_result["ok"], first_result)
        self.assertFalse(second_result["ok"], second_result)

        replay, prompt = await self.offer(event.message_obj.message_id)
        self.service.confirm_sent(replay, prompt)
        replay_result = await self.choose("replayed-choice")
        self.assertFalse(replay_result["ok"], replay_result)
        self.assertEqual(replay_result["receipt"]["state"], "returned")
        self.assertEqual(len(self.client.effects), 1)
