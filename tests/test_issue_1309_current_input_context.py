"""Regression coverage for retaining the current user text in reply context material."""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

from astrbot_host.core_reply_perception import _compact_private_reply_context


class CurrentInputContextTests(unittest.TestCase):
    def test_matching_current_input_remains_available_in_compacted_material(self):
        text = "短消息正文需要在长上下文材料里保留"
        context = {
            "before_input": [],
            "after_input": [],
            "current_inputs": [{"text": text, "received_at": "2026-12-10T12:00:00+08:00"}],
            "last_sent_reply_turn_id": None,
        }

        compacted = _compact_private_reply_context(
            context,
            SimpleNamespace(contexts=[], prompt=text),
        )

        self.assertEqual(compacted["current_inputs"], [{
            "text": text,
            "received_at": "2026-12-10T12:00:00+08:00",
            "text_in_current_prompt": True,
        }])
        self.assertIn(text, json.dumps(compacted, ensure_ascii=False))

    def test_different_current_prompt_keeps_original_arrival_text(self):
        context = {
            "before_input": [],
            "after_input": [],
            "current_inputs": [{"text": "原始合并输入", "received_at": "2026-12-10T12:00:00+08:00"}],
            "last_sent_reply_turn_id": None,
        }

        compacted = _compact_private_reply_context(
            context,
            SimpleNamespace(contexts=[], prompt="下游提示词发生了变化"),
        )

        self.assertEqual(compacted["current_inputs"][0]["text"], "原始合并输入")
        self.assertNotIn("text_in_current_prompt", compacted["current_inputs"][0])


if __name__ == "__main__":
    unittest.main()
