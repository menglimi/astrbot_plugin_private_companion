"""Regression: default awareness budget must trim oversized payloads and keep newest entries."""

from __future__ import annotations

from datetime import timedelta
import unittest

from companion_v2.conversation.awareness_context import (
    ConversationAwarenessContext,
    MAX_PAYLOAD_CHARS,
)
from companion_v2.execution.models import encode
from companion_v2.foundation.refs import SourceRef, VersionRef
from companion_v2.role_work.awareness import RoleAwareness
from tests.test_role_awareness import (
    FakeAcquaintance,
    FakeRuntime,
    FakeSourceValidator,
    GROUP,
    NOW,
    PRIVATE,
    context,
)


class AwarenessBudgetCaptureRegressionTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FakeRuntime()
        self.private = context(PRIVATE)
        self.group = context(GROUP)
        self.service = RoleAwareness(
            self.runtime,
            acquaintance=FakeAcquaintance(),
            source_validator=FakeSourceValidator(),
        )
        self.prompt = ConversationAwarenessContext(self.service)

    def record_dialogue(self, pairs, *, at, step_minutes=15):
        for index, (question, reply) in enumerate(pairs):
            when = at + timedelta(minutes=index * step_minutes)
            with self.runtime.transaction() as connection:
                self.service.record_input(
                    connection, self.group, when, question, f"g{index}",
                    source=SourceRef(f"g{index}", "conversation.native_input", self.group.scope,
                                     VersionRef(f"g{index}", 1), when),
                    peer_count=3,
                )
                self.service.record_reply(
                    connection, self.group, when + timedelta(seconds=5), text=reply,
                    event_key=f"r{index}",
                    source=SourceRef(f"r{index}", "conversation.native_output", self.group.scope,
                                     VersionRef(f"r{index}", 1), when + timedelta(seconds=5)),
                )
        return at + timedelta(minutes=len(pairs) * step_minutes)

    def test_default_budget_trims_oversized_service_payload_and_stays_valid(self):
        question = ("周末我们群里打算去哪里玩比较好呢大家有什么推荐的地方吗"
                    "我想去爬山或者看海都可以有人一起吗最好交通方便一点的地方") * 2
        reply = ("我觉得可以去西湖边走走顺便爬一下宝石山风景很好交通也方便地铁直达"
                 "大家周六早上九点集合怎么样记得带水和零食啦") * 2
        at = self.record_dialogue([(question, reply)] * 4, at=NOW)

        raw = self.service.snapshot(self.private, at)
        self.assertEqual(len(raw["recent_group_activity"]), 4)
        self.assertGreater(len(encode(raw)), MAX_PAYLOAD_CHARS)

        snapshot = self.prompt.capture(self.private, at)
        ConversationAwarenessContext.validate_snapshot(snapshot, self.private)
        payload = snapshot["payload"]
        self.assertIsNotNone(payload)
        self.assertLessEqual(len(encode(payload)), MAX_PAYLOAD_CHARS)
        self.assertIn("recent_group_activity", payload)
        self.assertEqual(payload["recent_group_activity"][-1]["at"],
                         raw["recent_group_activity"][-1]["at"])

    def test_item_budget_keeps_newest_entries(self):
        pairs = [(f"Q{index} 第{index}个问题", f"R{index} 第{index}个回答") for index in range(1, 5)]
        at = self.record_dialogue(pairs, at=NOW, step_minutes=10)

        snapshot = self.prompt.capture(self.private, at, max_items=2)
        ConversationAwarenessContext.validate_snapshot(snapshot, self.private)
        topics = [item["topic"] for item in snapshot["payload"]["recent_group_activity"]]
        self.assertEqual(topics, ["Q3 第3个问题", "Q4 第4个问题"])

    def test_char_budget_drops_oldest_entries_first(self):
        pairs = [(f"Q{index} 第{index}个问题", f"R{index} 第{index}个回答") for index in range(1, 5)]
        at = self.record_dialogue(pairs, at=NOW, step_minutes=10)
        full = self.prompt.capture(self.private, at)
        full_topics = [item["topic"] for item in full["payload"]["recent_group_activity"]]
        self.assertEqual(len(full_topics), 4)

        snapshot = self.prompt.capture(self.private, at, max_chars=260)
        ConversationAwarenessContext.validate_snapshot(snapshot, self.private)
        payload = snapshot["payload"]
        self.assertIsNotNone(payload)
        self.assertLessEqual(len(encode(payload)), 260)
        topics = [item["topic"] for item in payload["recent_group_activity"]]
        self.assertTrue(topics)
        self.assertEqual(topics, full_topics[-len(topics):])
        self.assertEqual(topics[-1], "Q4 第4个问题")
        self.assertNotIn("Q1 第1个问题", topics)


if __name__ == "__main__":
    unittest.main()
