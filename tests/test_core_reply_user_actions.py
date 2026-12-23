"""Bracketed actions in a user's message reach the core reply prompt as real interactions."""

import json
import unittest

from astrbot_host.core_reply_context import (
    USER_ACTION_INSTRUCTION,
    build_core_reply_prompt,
    extract_user_actions,
)
from tests.multi_host_support import MultiFixture

ACTION_HEADER = "【用户的互动动作】\n" + USER_ACTION_INSTRUCTION + "\n"


class ExtractUserActionTests(unittest.TestCase):
    def test_bracketed_spans_are_trimmed_and_kept_in_order(self):
        self.assertEqual(extract_user_actions("【 拍拍头 】记得吃饭【转账10元，备注买点好吃的】"),
                         ("拍拍头", "转账10元，备注买点好吃的"))

    def test_empty_oversized_and_unbracketed_text_yield_no_actions(self):
        self.assertEqual(extract_user_actions("【】今天有点冷【" + "长" * 121 + "】"), ())
        self.assertEqual(extract_user_actions("今天有点冷"), ())
        self.assertEqual(extract_user_actions(None), ())


class CoreReplyUserActionTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = await self.start_host()

    async def prompt_for(self, identifier, text):
        prepared = (await self.controller.prepare_core_reply(self.event(identifier=identifier, text=text))).unwrap()
        await prepared["native_source_future"]
        return build_core_reply_prompt(self.app, prepared["context"], prepared["native_input"], at=self.clock.now())

    async def test_bracketed_actions_become_a_background_section(self):
        prompt = await self.prompt_for("user-actions", "【拍拍头】【转账10元，备注买点好吃的】记得吃饭")
        self.assertIn("action_interactions", prompt.sections)
        self.assertIn(ACTION_HEADER, prompt.instruction)
        payload = prompt.context_instruction.split(ACTION_HEADER, 1)[1].strip().splitlines()[0]
        self.assertEqual(json.loads(payload),
                         [{"content": "拍拍头", "kind": "user_action"},
                          {"content": "转账10元，备注买点好吃的", "kind": "user_action"}])
        self.assertEqual(next(item for item in prompt.materials
                              if item["purpose"] == "action_interactions")["state"], "ready")
        # The section depends on this turn's message, so it must stay out of the cached stable prefix.
        self.assertNotIn("【用户的互动动作】", prompt.stable_instruction)

    async def test_plain_message_has_no_action_section(self):
        prompt = await self.prompt_for("user-actions-plain", "今天有点冷，记得多穿点")
        self.assertNotIn("action_interactions", prompt.sections)
        self.assertNotIn("【用户的互动动作】", prompt.instruction)
