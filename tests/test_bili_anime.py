"""番剧与关注动态：能查到什么、结果被裁到什么尺寸。"""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili import anime


def runtime(config=None):
    return BiliRuntime(NS(), {"enabled": True, **(config or {})}, ".", None)


class SearchTests(unittest.TestCase):
    def test_keeps_only_the_fields_a_caller_needs(self):
        # 镜像 ``search_bilibili_bangumi`` 已经把这些压平过：score 在顶层，
        # 不是原始 API 的 media_score 嵌套。
        raw = [{"season_id": 100, "media_id": 9, "title": "<em>进击</em>的巨人",
                "season_type_name": "番剧", "score": 9.2,
                "ep_size": 25, "areas": "日本", "styles": "热血",
                "desc": "人类与巨人", "cover": "http://x/y.jpg", "staff": "很多"}]
        got = anime.search_results(raw)
        self.assertEqual(got[0]["season_id"], 100)
        self.assertEqual(got[0]["title"], "<em>进击</em>的巨人")
        self.assertEqual(got[0]["score"], 9.2)
        # 封面/制作班底这类字段不进结果——它们只会占上下文
        self.assertNotIn("cover", got[0])
        self.assertNotIn("staff", got[0])

    def test_rows_without_a_season_id_are_dropped(self):
        self.assertEqual(anime.search_results([{"title": "没有 id"}]), [])

    def test_limit_caps_the_list(self):
        raw = [{"season_id": i, "title": f"番{i}"} for i in range(1, 20)]
        self.assertEqual(len(anime.search_results(raw, limit=3)), 3)


class DetailTests(unittest.TestCase):
    def _raw(self, **overrides):
        # 这是镜像 ``get_bangumi_detail`` 实际返回的形状：它已经把 PGC 的嵌套
        # rating/stat/areas 压平过一遍了。
        payload = {"season_id": 100, "title": "某番", "score": 8.5,
                   "total_ep": 12, "new_ep_desc": "更新至第 3 话",
                   "areas": "日本", "styles": "奇幻",
                   "evaluate": "简介" * 200, "stat_views": 1000,
                   "episodes": [{"ep_id": 1, "long_title": "第一话", "ep_index": "1",
                                 "badge": "会员", "duration": 24}]}
        payload.update(overrides)
        return payload

    def test_a_normal_detail_is_reshaped(self):
        got = anime.detail(self._raw())
        self.assertEqual(got["season_id"], 100)
        self.assertEqual(got["score"], 8.5)
        self.assertEqual(got["total_episodes"], 12)
        self.assertEqual(got["area"], "日本")
        self.assertEqual(got["episodes"][0]["minutes"], 24)
        self.assertLessEqual(len(got["summary"]), 300)

    def test_missing_season_id_means_not_found(self):
        self.assertIsNone(anime.detail({"title": "没有 id"}))

    def test_episode_list_is_capped(self):
        eps = [{"ep_id": i, "long_title": f"第{i}话"} for i in range(1, 200)]
        got = anime.detail(self._raw(episodes=eps), episode_limit=5)
        self.assertEqual(len(got["episodes"]), 5)


class TimelineTests(unittest.TestCase):
    def test_groups_flat_rows_by_day(self):
        # 镜像 v1/v2 都返回扁平行：一行一集，date 在每行上重复
        rows = [{"date": "12-09", "title": "某番", "ep_index": "第3话", "published": True},
                {"date": "12-09", "title": "另一部", "ep_index": "第1话", "published": False},
                {"date": "12-10", "title": "第三部", "ep_index": "第2话"}]
        got = anime.timeline(rows)
        self.assertEqual([day["date"] for day in got], ["12-09", "12-10"])
        self.assertEqual(len(got[0]["episodes"]), 2)
        self.assertEqual(got[0]["episodes"][0]["index"], "第3话")
        self.assertTrue(got[0]["episodes"][0]["published"])

    def test_caps_days_and_entries_per_day(self):
        rows = [{"date": f"12-{i:02d}", "title": f"番{j}", "ep_index": str(j)}
                for i in range(1, 20) for j in range(30)]
        got = anime.timeline(rows, max_days=3, per_day=4)
        self.assertEqual(len(got), 3)
        self.assertEqual(len(got[0]["episodes"]), 4)

    def test_empty_rows_yield_nothing(self):
        self.assertEqual(anime.timeline([]), [])


class FollowedTests(unittest.TestCase):
    def test_reads_the_new_episode_hint(self):
        rows = [{"season_id": 100, "title": "某番", "new_ep_index": "第 4 话"}]
        got = anime.followed(rows)
        self.assertEqual(got[0]["new_episode"], "第 4 话")
        # 镜像的追番条目里没有 score，别给一个恒 0 的字段
        self.assertNotIn("score", got[0])

    def test_entries_without_a_new_episode_are_dropped(self):
        rows = [{"season_id": 1, "title": "没更新", "new_ep_index": ""},
                {"season_id": 2, "title": "更新了", "new_ep_index": "第 2 话"}]
        got = anime.followed(rows)
        self.assertEqual([item["season_id"] for item in got], [2])


class DynamicTests(unittest.TestCase):
    def test_keeps_video_and_live_entries(self):
        rows = [{"up_name": "老番茄", "video_title": "新视频", "video_bvid": "BV1xx411c7mD"},
                {"up_name": "某主播", "live_title": "开播了"},
                {"up_name": "某人", "text": "随手一写"}]
        got = anime.dynamics(rows)
        self.assertEqual([item["up_name"] for item in got], ["老番茄", "某主播", "某人"])

    def test_entries_without_content_are_skipped(self):
        # 纯图片或纯转发的动态没有可读内容，占位置没意义
        self.assertEqual(anime.dynamics([{"up_name": "某人", "image_urls": ["a"]}]), [])

    def test_limit_applies(self):
        rows = [{"up_name": f"UP{i}", "text": "hi"} for i in range(30)]
        self.assertEqual(len(anime.dynamics(rows, limit=5)), 5)

    def test_describe_reads_like_a_sentence(self):
        rows = anime.dynamics([{"up_name": "老番茄", "video_title": "新视频"},
                               {"up_name": "某主播", "live_title": "开播了"}])
        text = anime.describe(rows)
        self.assertIn("老番茄", text)
        self.assertIn("开播了", text)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    """运行时入口：开关、参数校验、结果形状。"""

    async def test_disabled_capability_refuses(self):
        rt = BiliRuntime(NS(), {"enabled": False}, ".", None)
        with self.assertRaises(LookupError):
            await rt.search_bangumi("某番")

    async def test_search_needs_a_keyword(self):
        rt = runtime()
        rt.enabled = lambda: True
        with self.assertRaises(ValueError) as caught:
            await rt.search_bangumi("   ")
        self.assertEqual(str(caught.exception), "bili_bangumi_keyword_missing")

    async def test_detail_needs_a_target(self):
        rt = runtime()
        rt.enabled = lambda: True
        with self.assertRaises(ValueError) as caught:
            await rt.bangumi_detail()
        self.assertEqual(str(caught.exception), "bili_bangumi_target_missing")

    async def test_search_passes_the_keyword_through(self):
        rt = runtime()
        rt.enabled = lambda: True
        host = NS()
        host.search_bilibili_bangumi = AsyncMock(
            return_value=[{"season_id": 7, "title": "某番"}])
        rt._host = host
        got = await rt.search_bangumi("某番")
        self.assertEqual(got[0]["season_id"], 7)
        self.assertEqual(host.search_bilibili_bangumi.await_args.args[0], "某番")

    async def test_missing_detail_becomes_not_found(self):
        rt = runtime()
        rt.enabled = lambda: True
        host = NS()
        host.get_bangumi_detail = AsyncMock(return_value=None)
        rt._host = host
        with self.assertRaises(LookupError) as caught:
            await rt.bangumi_detail(season_id=7)
        self.assertEqual(str(caught.exception), "bili_bangumi_not_found")

    async def test_runtime_errors_become_contract_error_codes(self):
        """runtime 抛的裸异常必须翻成契约内的错误码。

        不翻的话调用方拿到的是一个 ValueError，错误码正则对不上，
        会被当成「插件崩了」而不是「这次没查到」。
        """
        from companion_v2.bili.provider import NativeBiliError, NativeBiliProvider

        async def boom():
            raise ValueError("bili_bangumi_keyword_missing")

        with self.assertRaises(NativeBiliError) as caught:
            await NativeBiliProvider._as_native(boom)
        self.assertEqual(str(caught.exception), "bili_bangumi_keyword_missing")

    async def test_lookup_errors_are_translated_too(self):
        from companion_v2.bili.provider import NativeBiliError, NativeBiliProvider

        async def boom():
            raise LookupError("bili_bangumi_not_found")

        with self.assertRaises(NativeBiliError) as caught:
            await NativeBiliProvider._as_native(boom)
        self.assertEqual(str(caught.exception), "bili_bangumi_not_found")

    async def test_dynamics_come_back_with_a_summary(self):
        rt = runtime()
        rt.enabled = lambda: True
        host = NS()
        host.get_following_updates = AsyncMock(
            return_value=[{"up_name": "老番茄", "video_title": "新视频"}])
        rt._host = host
        got = await rt.following_dynamics()
        self.assertEqual(got["count"], 1)
        self.assertIn("老番茄", got["summary"])
