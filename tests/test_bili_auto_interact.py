"""看完之后按分数留痕迹：只对首次看、只做配置里允许的动作、闸门照走。"""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import ANY, AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime


def record(score):
    return NS(score=score, bvid="BV1xx411c7mD", title="标题")


INFO = {"oid": 170001, "owner_mid": "88888", "bvid": "BV1xx411c7mD"}


def runtime(config=None, *, allowed=True):
    rt = BiliRuntime(NS(), {"enabled": True, **(config or {})}, ".", None)
    rt.enabled = lambda: True
    host = NS()
    host._like_video = AsyncMock(return_value=True)
    host._coin_video = AsyncMock(return_value=True)
    host._fav_video = AsyncMock(return_value=True)
    host._follow_user = AsyncMock(return_value=True)
    host._screen_write = lambda kind, sink=None: allowed
    host._note_write_result = lambda kind, code, sink=None: None
    host.last_write_refusal = "" if allowed else "今天点赞投币已经 50 次了"
    rt._host = host
    return rt, host


class InteractTests(unittest.IsolatedAsyncioTestCase):
    async def test_switch_off_by_default(self):
        rt, host = runtime()
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertEqual(result["status"], "disabled")
        host._like_video.assert_not_called()

    async def test_second_view_does_not_act_again(self):
        # 同一条视频重复看不该再点一遍
        rt, host = runtime({"auto_interact_enabled": True})
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=False)
        self.assertEqual(result["status"], "seen_before")
        host._like_video.assert_not_called()

    async def test_no_score_means_no_action(self):
        # 分数是看完内容后给的；没给说明没看到内容，凭标题点赞等于乱点
        rt, host = runtime({"auto_interact_enabled": True})
        result = await rt.interact_after_watch(
            record=record(None), info=INFO, first_time=True)
        self.assertEqual(result["status"], "no_score")
        host._like_video.assert_not_called()

    async def test_like_fires_at_its_threshold(self):
        rt, host = runtime({"auto_interact_enabled": True})
        result = await rt.interact_after_watch(
            record=record(6.0), info=INFO, first_time=True)
        self.assertEqual(result["acted"], ["like"])
        host._like_video.assert_awaited_once_with(170001)

    async def test_below_the_threshold_does_nothing(self):
        rt, host = runtime({"auto_interact_enabled": True})
        result = await rt.interact_after_watch(
            record=record(5.5), info=INFO, first_time=True)
        self.assertEqual(result["status"], "nothing")
        host._like_video.assert_not_called()

    async def test_only_configured_actions_run(self):
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["like", "favorite"]})
        result = await rt.interact_after_watch(
            record=record(8.5), info=INFO, first_time=True)
        self.assertEqual(result["acted"], ["like", "favorite"])
        host._fav_video.assert_awaited_once()
        # 没开 coin，就不该投币
        host._coin_video.assert_not_called()

    async def test_coin_needs_its_own_threshold(self):
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["coin"]})
        low = await rt.interact_after_watch(
            record=record(7.0), info=INFO, first_time=True)
        self.assertEqual(low["status"], "nothing")
        high = await rt.interact_after_watch(
            record=record(8.0), info=INFO, first_time=True)
        self.assertEqual(high["acted"], ["coin"])

    async def test_gated_action_is_reported_not_swallowed(self):
        # 收藏内部没有闸门，所以这里要包一层；被拒时要说清楚，不能静默当成功
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["favorite"]}, allowed=False)
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertEqual(result["status"], "nothing")
        self.assertEqual(result["refused"][0]["action"], "favorite")
        host._fav_video.assert_not_called()

    async def test_follow_uses_the_uploader_mid(self):
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["follow"]})
        await rt.interact_after_watch(
            record=record(9.5), info=INFO, first_time=True)
        host._follow_user.assert_awaited_once_with("88888", error_sink=ANY)
        # 返回码进 sink，上层才按真实风控码记账

    async def test_follow_without_a_mid_is_skipped(self):
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["follow"]})
        result = await rt.interact_after_watch(
            record=record(9.5), info={"oid": 1}, first_time=True)
        self.assertEqual(result["status"], "nothing")
        host._follow_user.assert_not_called()

    async def test_a_failing_action_does_not_raise(self):
        rt, host = runtime({"auto_interact_enabled": True,
                            "auto_interact_actions": ["favorite"]})
        host._fav_video = AsyncMock(side_effect=RuntimeError("boom"))
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertEqual(result["status"], "nothing")
        self.assertEqual(result["refused"][0]["action"], "favorite")


class RecommendTests(unittest.IsolatedAsyncioTestCase):
    """觉得好就跟你说一句：只写回执，不自己发消息。"""

    def setUp(self):
        import sqlite3
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(
            "CREATE TABLE runtime_metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.connection.commit()
        self.store = NS()

        class _Tx:
            def __init__(self, conn):
                self.conn = conn

            def __enter__(self):
                return self.conn

            def __exit__(self, *args):
                self.conn.commit()
                return False

        self.store.transaction = lambda: _Tx(self.connection)

    def runtime(self, config=None):
        rt = BiliRuntime(NS(), {"enabled": True, **(config or {})}, ".", None)
        rt.enabled = lambda: True
        application = NS(runtime=NS(configuration_store=self.store))
        rt.application = lambda: application
        host = NS()
        host._like_video = AsyncMock(return_value=True)
        host._screen_write = lambda kind, sink=None: True
        host._note_write_result = lambda kind, code, sink=None: None
        host.last_write_refusal = ""
        rt._host = host
        return rt, host

    def rows(self):
        return self.connection.execute(
            "SELECT key, value FROM runtime_metadata").fetchall()

    async def test_off_by_default(self):
        rt, host = self.runtime()
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertIsNone(result["suggested"])
        self.assertEqual(self.rows(), [])

    async def test_good_video_queues_a_receipt(self):
        rt, host = self.runtime({"recommend_owner_enabled": True})
        result = await rt.interact_after_watch(
            record=record(8.0), info=INFO, first_time=True)
        self.assertEqual(result["suggested"]["status"], "queued")
        stored = self.rows()
        self.assertEqual(len(stored), 1)
        self.assertTrue(stored[0]["key"].startswith("bili.recommend.v1:"))

    async def test_mediocre_video_is_not_recommended(self):
        rt, host = self.runtime({"recommend_owner_enabled": True})
        result = await rt.interact_after_watch(
            record=record(6.5), info=INFO, first_time=True)
        self.assertIsNone(result["suggested"])
        self.assertEqual(self.rows(), [])

    async def test_daily_limit_stops_it(self):
        rt, host = self.runtime({"recommend_owner_enabled": True,
                                 "recommend_owner_daily_limit": 1})
        await rt.interact_after_watch(record=record(9.0), info=INFO, first_time=True)
        second = await rt.interact_after_watch(
            record=record(9.0), info={**INFO, "oid": 2}, first_time=True)
        self.assertEqual(second["suggested"]["status"], "daily_limit")

    async def test_zero_limit_means_unlimited(self):
        rt, host = self.runtime({"recommend_owner_enabled": True,
                                 "recommend_owner_daily_limit": 0})
        for oid in (1, 2, 3, 4):
            result = await rt.interact_after_watch(
                record=record(9.0), info={**INFO, "oid": oid}, first_time=True)
            self.assertEqual(result["suggested"]["status"], "queued")

    async def test_no_application_is_not_an_error(self):
        rt, host = self.runtime({"recommend_owner_enabled": True})
        rt.application = lambda: None
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertEqual(result["suggested"]["status"], "no_application")

    async def test_recommendation_does_not_write_to_bilibili(self):
        # 它只写本地回执；即使写操作开关关着，推荐仍然成立
        rt, host = self.runtime({"recommend_owner_enabled": True,
                                 "enabled_write_actions": False})
        result = await rt.interact_after_watch(
            record=record(9.0), info=INFO, first_time=True)
        self.assertEqual(result["suggested"]["status"], "queued")
