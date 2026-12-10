"""看完之后去评论区说一句：用她自己的话，一条视频只说一次。

这里守的是三件事：那句话真的存下来了（以前每看一条丢一句）、发出去要过几道门、
发过就不再发。评论是公开内容，比点赞重得多，所以每条用例都在钉一个「不该发」的理由。
"""

from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from companion_v2.bili.repository import BiliRecordRepository
from astrbot_host.native_extensions.bili.runtime import BiliRuntime

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
DAY = "2026-12-09"
"""固定日期：`records.comment_posted(posted_at=NOW)` 这类直接写库的用例靠它自洽。

注意：**走 runtime 的用例不能用它**——runtime 按 `datetime.now()` 算 local_day，
拿写死的日期去查会永远查不到（跨零点就红）。那种断言用 `_today()`。
"""


def _today() -> str:
    """runtime 记账用的「今天」，本地时区。"""
    return datetime.now().astimezone().date().isoformat()
SENTENCE = "那句「船开走了」在我脑子里停了好久。"


class FakeHost:
    def __init__(self, *, ok=True, refusal=""):
        self.ok, self.refusal = ok, refusal
        self.last_write_refusal = ""
        self.calls = []

    async def _send_comment(self, aid, text):
        self.calls.append((aid, text))
        self.last_write_refusal = "" if self.ok else self.refusal
        return 9001 if self.ok else False


class RecordCommentTests(unittest.TestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-comment-")
        self.addCleanup(self._dir.cleanup)
        self.records = BiliRecordRepository(self._dir.name)

    def watch(self, *, bvid="BV1xx411c7mD", comment=SENTENCE, score=8.0):
        return self.records.record(
            bvid=bvid, title="夜航船", author="UP", duration_seconds=60, local_day=DAY,
            source="proactive", note="摘要", watched_at=NOW,
            evaluation={"score": score, "comment": comment})

    def test_the_sentence_she_wrote_is_kept(self):
        self.assertEqual(self.watch().comment, SENTENCE)
        self.assertEqual(self.records.latest("BV1xx411c7mD").comment, SENTENCE)

    def test_a_long_sentence_is_bounded(self):
        record = self.watch(comment="她" * 500)
        self.assertEqual(len(record.comment), 120)

    def test_an_empty_sentence_stays_empty(self):
        self.assertEqual(self.watch(comment="").comment, "")


class CommentLedgerTests(unittest.TestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-comment-")
        self.addCleanup(self._dir.cleanup)
        self.records = BiliRecordRepository(self._dir.name)

    def test_a_video_can_carry_more_than_one_line(self):
        # 「一条视频最多说几次」是配置项，表结构不再写死；序号从 1 起
        self.assertEqual(
            self.records.comment_posted(video_key="BV1xx411c7mD", text="第一句", posted_at=NOW), 1)
        self.assertEqual(
            self.records.comment_posted(video_key="BV1xx411c7mD", text="第二句", posted_at=NOW), 2)
        self.assertTrue(self.records.commented_on("BV1xx411c7mD"))
        self.assertEqual(self.records.comments_on_video("BV1xx411c7mD"), 2)
        self.assertEqual(self.records.comments_on_day(DAY), 2)

    def test_days_are_counted_separately(self):
        self.records.comment_posted(video_key="BV1a", text="a", posted_at=NOW)
        self.assertEqual(self.records.comments_on_day(DAY), 1)
        self.assertEqual(self.records.comments_on_day("2026-12-10"), 0)


class AutoCommentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-autocomment-")
        self.addCleanup(self._dir.cleanup)
        self.host = FakeHost()

    def runtime(self, **config):
        base = {"enabled": True, "auto_comment_enabled": True}
        base.update(config)
        runtime = BiliRuntime(NS(), base, self._dir.name, None)
        runtime._host = self.host
        return runtime

    def watch(self, runtime, *, bvid="BV1xx411c7mD", comment=SENTENCE, score=8.0):
        return runtime.records().record(
            bvid=bvid, title="夜航船", author="UP", duration_seconds=60, local_day=DAY,
            source="proactive", note="摘要", watched_at=NOW,
            evaluation={"score": score, "comment": comment})

    async def run_once(self, runtime, record):
        return await runtime.interact_after_watch(
            record=record, info={"oid": 170001}, first_time=True)

    async def test_she_says_her_own_sentence_once(self):
        runtime = self.runtime()
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "posted")
        self.assertEqual(self.host.calls, [(170001, SENTENCE)])
        self.assertEqual(runtime.records().comments_on_day(_today()), 1)
        self.assertTrue(runtime.records().commented_on("BV1xx411c7mD"))

    async def test_the_switch_off_means_silence(self):
        runtime = self.runtime(auto_comment_enabled=False)
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "disabled")
        self.assertEqual(self.host.calls, [])

    async def test_a_mediocre_video_is_not_worth_a_public_sentence(self):
        runtime = self.runtime()
        result = await self.run_once(runtime, self.watch(runtime, score=6.0))
        self.assertEqual(result["comment"]["status"], "below_threshold")
        self.assertEqual(result["comment"]["min_score"], 7.0)
        self.assertEqual(self.host.calls, [])

    async def test_a_watch_without_a_sentence_says_nothing(self):
        runtime = self.runtime()
        result = await self.run_once(runtime, self.watch(runtime, comment=""))
        self.assertEqual(result["comment"]["status"], "no_comment")
        self.assertEqual(self.host.calls, [])

    async def test_the_same_video_is_not_commented_twice_by_default(self):
        runtime = self.runtime()
        await self.run_once(runtime, self.watch(runtime))
        again = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(again["comment"]["status"], "already_commented")
        self.assertEqual(again["comment"]["per_video"], 1)
        self.assertEqual(len(self.host.calls), 1)

    async def test_a_video_may_be_commented_again_when_configured(self):
        # 「同一条视频最多说几次」是配置项：配 2 就会在第二次看时再说一句
        runtime = self.runtime(auto_comment_per_video=2)
        await self.run_once(runtime, self.watch(runtime))
        second = await self.run_once(runtime, self.watch(runtime, comment="隔天又想到一句"))
        self.assertEqual(second["comment"]["status"], "posted")
        self.assertEqual([call[1] for call in self.host.calls],
                         [SENTENCE, "隔天又想到一句"])
        third = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(third["comment"]["status"], "already_commented")

    async def test_zero_per_video_silences_every_video(self):
        runtime = self.runtime(auto_comment_per_video=0)
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "limit_zero")
        self.assertEqual(self.host.calls, [])

    async def test_a_sentence_posted_by_hand_also_counts(self):
        runtime = self.runtime()
        runtime.records().comment_posted(video_key="BV1xx411c7mD", text="手动那句", posted_at=NOW)
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "already_commented")
        self.assertEqual(self.host.calls, [])

    async def test_the_daily_limit_stops_the_second_video(self):
        runtime = self.runtime(auto_comment_daily_limit=1)
        await self.run_once(runtime, self.watch(runtime, bvid="BV1xx411c7mD"))
        second = await self.run_once(runtime, self.watch(runtime, bvid="BV1yy411c7mE"))
        self.assertEqual(second["comment"]["status"], "daily_limit")
        self.assertEqual(len(self.host.calls), 1)

    async def test_zero_means_never(self):
        runtime = self.runtime(auto_comment_daily_limit=0)
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "limit_zero")
        self.assertEqual(self.host.calls, [])

    async def test_a_refused_send_is_reported_and_not_recorded(self):
        self.host.ok, self.host.refusal = False, "今日评论额度已用完"
        runtime = self.runtime()
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "refused")
        self.assertIn("额度", result["comment"]["reason"])
        self.assertEqual(runtime.records().comments_on_day(_today()), 0)

    async def test_a_failing_send_does_not_break_the_watch(self):
        class Boom(FakeHost):
            async def _send_comment(self, aid, text):
                raise RuntimeError("network")

        self.host = Boom()
        runtime = self.runtime()
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["comment"]["status"], "refused")
        self.assertEqual(runtime.records().comments_on_day(_today()), 0)

    async def test_commenting_is_independent_of_the_like_switch(self):
        runtime = self.runtime(auto_interact_enabled=False)
        result = await self.run_once(runtime, self.watch(runtime))
        self.assertEqual(result["status"], "disabled")
        self.assertEqual(result["comment"]["status"], "posted")


class VideoKeyTests(unittest.TestCase):
    def test_a_bv_is_taken_from_whatever_shape_it_arrives_in(self):
        self.assertEqual(BiliRuntime._video_key("BV1xx411c7mD"), "BV1xx411c7mD")
        self.assertEqual(BiliRuntime._video_key("https://www.bilibili.com/video/BV1xx411c7mD?p=2"),
                         "BV1xx411c7mD")
        self.assertEqual(BiliRuntime._video_key("AV170001"), "av170001")
        self.assertEqual(BiliRuntime._video_key("随便一句话"), "")
