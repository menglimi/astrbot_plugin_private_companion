"""Targeted regression tests for Issue #1505 (QZone stale diaries + 3 bonus bugs)."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.qzone_life_publish import QzoneLifePublisher
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, ScopeRef
from companion_v2.qzone import configuration, life_publish, policy
from companion_v2.qzone.hybrid_gate import _compact_materials_summary
from companion_v2.role_work.journal.models import JournalKind


NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)  # 14:00 Asia/Shanghai


class QzoneIssue1505Tests(unittest.TestCase):
    def test_policy_restore_keeps_latest_eight_recent_publish_texts(self):
        texts = [f"说说-{i}" for i in range(12)]
        restored = policy.QzoneRuntimeState.restore({
            "recent_publish_texts": texts,
            "recent_publish_media": [f"m-{i}" for i in range(12)],
        })
        self.assertEqual(len(restored.recent_publish_texts), policy.RECENT_PUBLISH_TEXTS)
        self.assertEqual(restored.recent_publish_texts, tuple(texts[-8:]))
        self.assertEqual(restored.recent_publish_media, tuple(f"m-{i}" for i in range(4, 12)))

    def test_max_recent_posts_aligned_with_policy_retention(self):
        self.assertEqual(life_publish.MAX_RECENT_POSTS, policy.RECENT_PUBLISH_TEXTS)
        self.assertEqual(life_publish.MAX_RECENT_POSTS, 8)
        recent = [f"动态{i}" for i in range(10)]
        block = life_publish._recent_posts_block(recent)
        lines = block.splitlines()
        self.assertEqual(len(lines), 8)
        self.assertNotIn("动态0", block)
        self.assertNotIn("动态1", block)
        self.assertIn("动态9", block)

    def test_activities_block_preserves_timestamps_and_orders_recent_first(self):
        activities = [
            {
                "state": "completed",
                "description": "早上买豆浆",
                "updated_at": "2026-12-23T00:30:00+00:00",
            },
            {
                "state": "active",
                "description": "下午泡茶听雨",
                "updated_at": "2026-12-23T05:45:00+00:00",
            },
            {
                "state": "completed",
                "description": "中午整理书架",
                "updated_at": "2026-12-23T04:10:00+00:00",
            },
        ]
        block = life_publish._activities_block(activities, timezone_name="Asia/Shanghai")
        lines = block.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("2026-12-23 13:45", lines[0])
        self.assertIn("下午泡茶听雨", lines[0])
        self.assertIn("2026-12-23 12:10", lines[1])
        self.assertIn("2026-12-23 08:30", lines[2])

    def test_build_request_places_recent_activities_before_diary(self):
        req = life_publish.build_request(
            {"name": "和纱"},
            [{"local_date": "2026-12-22", "body": "昨晚练琴到十点。"}],
            now=NOW,
            activities=[{
                "state": "active",
                "description": "下午在窗边喝热红茶",
                "updated_at": "2026-12-23T05:50:00+00:00",
            }],
            timezone_name="Asia/Shanghai",
        )
        prompt = req["prompt"]
        self.assertIn("2026-12-23 13:50", prompt)
        self.assertLess(prompt.index("最近生活活动"), prompt.index("最近生活线索"))

    def test_diary_lookback_days_default_and_validation(self):
        self.assertEqual(configuration.DEFAULTS["life_publish_diary_lookback_days"], 1)
        self.assertEqual(configuration.LIMITS["life_publish_diary_lookback_days"], (1, 7))
        valid = dict(configuration.DEFAULTS)
        self.assertEqual(configuration.validate(valid)["life_publish_diary_lookback_days"], 1)
        invalid = {**configuration.DEFAULTS, "life_publish_diary_lookback_days": 0}
        with self.assertRaises(configuration.ConfigurationError):
            configuration.validate(invalid)

    def test_recent_diaries_filters_stale_entries_by_lookback_days(self):
        scope = ScopeRef(
            "inst", "qq", ScopeKind.PRIVATE, "u1",
            bot_id="bot", account_id="10001", conversation_id="qq:FriendMessage:u1", session_id="u1",
        )
        owner = RoleOwnerRef("inst", "bot", "kazusa")
        context = NS(
            scope=scope,
            role_binding=NS(role=NS(subject_id="kazusa")),
            actor=NS(subject=NS(subject_id="u1")),
        )
        entries_by_date = {
            "2026-12-22": "昨天傍晚散了步。",
            "2026-12-19": "四天前的旧日记。",
            "2026-12-15": "上周的旧日记。",
        }
        heads = [
            NS(key=NS(owner=owner, kind=JournalKind.DIARY, local_date=day))
            for day in entries_by_date
        ]

        class FakeJournal:
            runtime = None

            def context_days(self, *_args, **_kwargs):
                return heads

            def get_for_audience(self, key, **_kwargs):
                return NS(draft=NS(body=entries_by_date[key.local_date]))

        session = NS(application=NS(role_journal=FakeJournal()), runtime=None)
        # Default lookback_days=1 returns only 1 fresh diary (2026-12-22), excluding 12-19 and 12-15.
        fresh = QzoneLifePublisher._recent_diaries(
            session, context, NOW, JournalKind, timezone_name="Asia/Shanghai",
        )
        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]["local_date"], "2026-12-22")

        # Wider lookback_days=5 includes 12-22 and 12-19, still excluding 12-15.
        wider = QzoneLifePublisher._recent_diaries(
            session, context, NOW, JournalKind, limit=3, lookback_days=5, timezone_name="Asia/Shanghai",
        )
        self.assertEqual([item["local_date"] for item in wider], ["2026-12-22", "2026-12-19"])

    def test_hybrid_gate_summary_preserves_activity_timestamp_and_order(self):
        summary = _compact_materials_summary(
            activities=[
                {"state": "completed", "description": "早起", "updated_at": "2026-12-23T01:00:00+00:00"},
                {"state": "active", "description": "午后听歌", "updated_at": "2026-12-23T05:30:00+00:00"},
            ],
            recent_publish_texts=[f"旧{i}" for i in range(10)],
        )
        self.assertEqual(len(summary["recent_posts"]), 8)
        self.assertIn("午后听歌", summary["activities"][0])
        self.assertIn("2026-12-23", summary["activities"][0])


if __name__ == "__main__":
    unittest.main()
