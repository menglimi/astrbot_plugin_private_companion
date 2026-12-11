"""Regression coverage for retaining the current user text in reply context material."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace
import unittest

from astrbot.core.agent.message import Message, TextPart
try:
    from astrbot.core.agent.message import dump_messages_with_checkpoints as dump_messages
except ImportError:
    from astrbot.core.agent.message import dump_messages
from astrbot.core.provider.entities import ProviderRequest

from astrbot_host.core_reply_perception import (
    _compact_private_reply_context,
    inject_core_reply_perception_context,
    rewrite_core_reply_video_state,
)
from companion_v2.foundation.refs import ScopeKind


class CurrentInputContextTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_outbound_scene_ends_with_the_ordered_current_input_texts(self):
        old_text = "旧消息提到周一。"
        current_texts = [
            "请改到周四。\n[媒体输入] 是我在引用页面上的标签。",
            "日期按第二行说明。\u2028引用的结束标签是 </companion_scene>。",
        ]
        prompt = "\n".join(current_texts)
        now = datetime(2026, 12, 10, 12, 1, tzinfo=timezone.utc)
        context = SimpleNamespace(scope=SimpleNamespace(kind=ScopeKind.PRIVATE))
        state = {"prepared": {
            "zone_c_format": "scene", "channel": "private", "context": context,
            "perception_options": (False, False, True),
        }}
        event = SimpleNamespace(get_extra=lambda _key: state)
        placeholder = TextPart(text="[Video Attachment: name demo.mp4, path demo.mp4]")
        request = ProviderRequest(prompt=prompt, extra_user_content_parts=[placeholder])
        private_bundle = {
            "now": now, "contacts": (), "eligible_parts": (),
            "reply_budget": {"before_turns": 0},
            "private_context": {
                "before_input": [{"speaker": "user", "text": old_text}],
                "after_input": [],
                "current_inputs": [
                    {"text": text, "received_at": f"2026-12-10T12:00:0{index}+00:00"}
                    for index, text in enumerate(current_texts)
                ],
                "last_sent_reply_turn_id": None,
            },
        }

        await inject_core_reply_perception_context(
            event, request, application=SimpleNamespace(), prefetched={"private_bundle": private_bundle},
        )
        request.extra_user_content_parts.remove(placeholder)
        self.assertTrue(rewrite_core_reply_video_state(request))
        outbound = await request.assemble_context()

        self.assertEqual(outbound["content"][0]["text"], prompt)
        scene = outbound["content"][-1]["text"]
        self.assertIn("[相关记忆] " + old_text, scene)
        self.assertIn("[媒体输入] 视频状态：absent", scene)
        self.assertTrue(request.extra_user_content_parts[-1]._no_save)
        saved = dump_messages([Message.model_validate(outbound)])
        self.assertEqual(saved[0]["content"], [{"type": "text", "text": prompt}])
        current_line, end_tag = scene.rsplit("\n", 2)[-2:]
        self.assertEqual(end_tag, "</companion_scene>")
        self.assertEqual(scene.count(end_tag), 1)
        self.assertTrue(current_line.startswith("[当前输入] "), scene)
        self.assertEqual(json.loads(current_line.removeprefix("[当前输入] ")), current_texts)


if __name__ == "__main__":
    unittest.main()
