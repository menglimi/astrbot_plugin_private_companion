"""Watch records keep one event per video per day and stay bounded."""

from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companion_v2.bili.repository import (
    BiliRecordError,
    BiliRecordRepository,
)


class BiliWatchRecordTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-records-")
        self.repository = BiliRecordRepository(Path(self.temporary.name))

    def tearDown(self):
        self.temporary.cleanup()

    def record(self, **overrides):
        payload = {"bvid": "BV1xx411c7mD", "title": "标题", "author": "UP",
                   "duration_seconds": 754, "local_day": "2026-12-08",
                   "source": "proactive"}
        payload.update(overrides)
        return self.repository.record(**payload)

    def test_records_one_event_per_video_per_day(self):
        first = self.record()
        again = self.record(title="改了标题")
        self.assertEqual(first.bvid, again.bvid)
        self.assertEqual(again.title, "标题", "重复记录不应覆盖首次的标题")
        self.assertEqual(len(self.repository.watched_on("2026-12-08")), 1)

    def test_same_video_on_another_day_is_a_new_event(self):
        self.record()
        self.record(local_day="2026-12-09")
        self.assertEqual(len(self.repository.watched_on("2026-12-09")), 1)
        self.assertEqual(len(self.repository.recent()), 2)

    def test_recent_honours_the_day_window(self):
        """``days`` 必须真的按时间切，不能只是「最近 N 行」。"""
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        self.record(bvid="BV1old000003", local_day=(now - timedelta(days=40)).date().isoformat(),
                    watched_at=now - timedelta(days=40))
        self.record(bvid="BV1fresh0004", local_day=now.date().isoformat(), watched_at=now)
        recent = self.repository.recent(days=7, limit=50)
        self.assertEqual([row.bvid for row in recent], ["BV1fresh0004"])
        # 窗口放宽就都能看见
        self.assertEqual(len(self.repository.recent(days=90, limit=50)), 2)

    def test_recent_returns_newest_first(self):
        self.record(bvid="BV1aaaaaaaaa", local_day="2026-12-07",
                    watched_at=datetime(2026, 12, 7, tzinfo=timezone.utc))
        self.record(bvid="BV1bbbbbbbbb", local_day="2026-12-08",
                    watched_at=datetime(2026, 12, 8, tzinfo=timezone.utc))
        self.assertEqual([item.bvid for item in self.repository.recent()],
                         ["BV1bbbbbbbbb", "BV1aaaaaaaaa"])

    def test_seen_recently_respects_the_window(self):
        self.record(local_day="2026-12-01")
        self.assertTrue(self.repository.seen_recently("BV1xx411c7mD", within=14,
                                                      today=date(2026, 12, 8)))
        self.assertFalse(self.repository.seen_recently("BV1xx411c7mD", within=3,
                                                       today=date(2026, 12, 8)))
        self.assertFalse(self.repository.seen_recently("BV1neverseen1", within=14))

    def test_text_and_source_are_bounded(self):
        for overrides, code in (
            ({"bvid": ""}, "invalid_bili_bvid"),
            ({"source": "telepathy"}, "invalid_bili_source"),
            ({"local_day": "not-a-day"}, "invalid_bili_local_day"),
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(BiliRecordError) as caught:
                    self.record(**overrides)
                self.assertEqual(caught.exception.code, code)

    def test_title_and_author_are_truncated_not_rejected(self):
        record = self.record(title="标" * 500, author="U" * 200,
                             note="备注" * 2000, duration_seconds=-5)
        self.assertEqual(len(record.title), 200)
        self.assertEqual(len(record.author), 80)
        self.assertEqual(len(record.note), 2000)
        self.assertEqual(record.duration_seconds, 0)

    def test_long_compilation_duration_is_kept_not_clipped(self):
        """合集视频的真实时长会超过一天，不能按 24 小时截断成假数据。"""
        record = self.record(duration_seconds=143894)
        self.assertEqual(record.duration_seconds, 143894)

    def test_document_round_trips_the_stored_row(self):
        record = self.record()
        document = record.document()
        # 27 个字段：原有 20 个 + 2026-12 补的 7 个（封面、内容概要、推荐理由、
        # 推荐时间、做过的动作、失败诊断、评价状态）。新增字段是给前端详情抽屉用的，
        # 这里守住「document() 的键集合不能悄悄变」这条约束。
        self.assertEqual(set(document), {"record_id", "bvid", "title", "author",
                                         "duration_seconds", "local_day",
                                         "watched_at", "source", "note", "score",
                                         "score_reason", "review", "mood",
                                         "preference_signals", "search_keywords",
                                         "analysis_basis", "tname", "source_detail",
                                         "up_mid", "comment",
                                         "pic", "content_summary", "recommend_reason",
                                         "recommended_at", "actions", "diagnostic",
                                         "evaluation_status"})
        self.assertEqual(document["bvid"], "BV1xx411c7mD")
        self.assertEqual(document["local_day"], "2026-12-08")
        # 没评价时评分留空，不编一个中间分
        self.assertIsNone(document["score"])
        self.assertEqual(document["preference_signals"], [])
