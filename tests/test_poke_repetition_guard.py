"""Regression tests for poke repetition mitigation and scoped recent-reply memory."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.pokes import (
    DEFAULT_REPLIES,
    MODEL_REPLY_PROMPT,
    POKE_FLAVOR_HINTS,
    PokePolicy,
    RecentPokeReplyBuffer,
    poke_reply_profile,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind
from companion_v2.model_gateway.routing import configuration_fields
from tests.test_host_application import HostFixture
from tests.test_management_access import NOW, SCOPE
from tests.test_role_tool_loop import answered


UTC = timezone.utc


class PokeRepetitionMitigationTests(unittest.TestCase):
    def test_prompt_is_deanchored_and_defaults_are_diverse(self):
        self.assertNotIn("有人刚刚轻轻戳了你一下", MODEL_REPLY_PROMPT)
        self.assertNotIn("干嘛戳我", MODEL_REPLY_PROMPT)
        self.assertEqual(len(POKE_FLAVOR_HINTS), 8)
        self.assertEqual(len(set(POKE_FLAVOR_HINTS)), 8)
        self.assertGreaterEqual(len(DEFAULT_REPLIES), 10)
        self.assertLessEqual(len(DEFAULT_REPLIES), 12)
        self.assertEqual(len(set(DEFAULT_REPLIES)), len(DEFAULT_REPLIES))
        policy = PokePolicy.parse(None)
        self.assertEqual(policy.replies, DEFAULT_REPLIES)

    def test_recent_poke_reply_buffer_is_scoped_bounded_and_ttl_pruned(self):
        buf = RecentPokeReplyBuffer(ttl_seconds=1800, max_per_scope=3, max_scopes=8)
        t0 = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
        buf.record("scope-a", "刚泡好茶呢", at=t0)
        buf.record("scope-a", "怎么突然找我呀", at=t0 + timedelta(minutes=2))
        buf.record("scope-b", "另一个群的回应", at=t0 + timedelta(minutes=3))
        self.assertEqual(buf.recent("scope-a", at=t0 + timedelta(minutes=4)), ("刚泡好茶呢", "怎么突然找我呀"))
        self.assertEqual(buf.recent("scope-b", at=t0 + timedelta(minutes=4)), ("另一个群的回应",))

        # Per-scope ring buffer cap keeps only latest 3 entries.
        buf.record("scope-a", "第三句", at=t0 + timedelta(minutes=5))
        buf.record("scope-a", "第四句", at=t0 + timedelta(minutes=6))
        self.assertEqual(
            buf.recent("scope-a", at=t0 + timedelta(minutes=7)),
            ("怎么突然找我呀", "第三句", "第四句"),
        )

        # Entries older than TTL expire cleanly.
        self.assertEqual(buf.recent("scope-a", at=t0 + timedelta(minutes=33)), ("第三句", "第四句"))
        self.assertEqual(buf.recent("scope-a", at=t0 + timedelta(minutes=40)), ())

        # Scope key count stays bounded at max_scopes.
        for idx in range(12):
            buf.record(f"scope-{idx}", f"reply-{idx}", at=t0 + timedelta(minutes=50 + idx))
        self.assertLessEqual(len(buf._entries), 8)


class PokeModelRecentContextInjectionTests(HostFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profiles += (poke_reply_profile("primary"),)
        self.registry = FieldRegistry(version="host.poke.v1", fields=configuration_fields(self.profiles))

    async def test_consecutive_pokes_inject_scoped_recent_history_without_cross_scope_leak(self):
        host_instance = await self.start(self.host())
        app = host_instance.application
        trigger = host_instance.inbound.ingest(self.event("poke-seed"), capability="text").unwrap()
        ctx_a = TaskContext(self.important, trigger.runtime_scope.persona,
                            AudienceRef(SCOPE, (self.important.subject,)))
        other_scope = replace(SCOPE, kind=ScopeKind.GROUP, native_scope_id="group-other-999")
        self.grant(self.important, other_scope, "conversation.reply")

        replies = iter(["刚把耳机摘下来，怎么啦？", "这会儿正好闲着呢。"])

        async def model(envelope):
            return answered(next(replies))

        self.model_behavior = model
        first = await app.poke_reply_model.reply(ctx_a, "保持自然简短。", "poke-evt-1", poker_label="小明")
        self.assertEqual(first, "刚把耳机摘下来，怎么啦？")
        first_notice = self.called[0].original.context.materials[0].payload
        self.assertNotIn("刚才已用过的回应", first_notice)

        # Second poke in same scope sees prior reply in objective anti-repetition context.
        second = await app.poke_reply_model.reply(ctx_a, "保持自然简短。", "poke-evt-2", poker_label="小明", recent_count=2)
        self.assertEqual(second, "这会儿正好闲着呢。")
        second_notice = self.called[1].original.context.materials[0].payload
        self.assertIn("近十分钟内第 2 次", second_notice)
        self.assertNotIn("不必刻意升级反应", second_notice)
        self.assertIn("刚才已用过的回应", second_notice)
        self.assertIn("刚把耳机摘下来，怎么啦？", second_notice)

        # Another scope must never see scope A's recent poke replies.
        self.assertEqual(app.poke_reply_model._recent_replies.recent(other_scope.key, at=NOW), ())
        self.assertEqual(
            app.poke_reply_model._recent_replies.recent(SCOPE.key, at=NOW),
            ("刚把耳机摘下来，怎么啦？", "这会儿正好闲着呢。"),
        )


if __name__ == "__main__":
    unittest.main()
