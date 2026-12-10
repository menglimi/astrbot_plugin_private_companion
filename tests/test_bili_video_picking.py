"""刷视频的选片逻辑：来源配额、口味排序、探索位、去重。"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili import sources
from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.bili import ranking, taste


NOW = datetime.now(timezone.utc)


def _record(*, tname="", score=None, signals=(), hours_ago=0, bvid="BV1xx411c7mD",
            title="标题", author="UP", detail=""):
    return NS(bvid=bvid, title=title, author=author, tname=tname, score=score,
              preference_signals=tuple(signals), source_detail=detail,
              watched_at=NOW - timedelta(hours=hours_ago), source="proactive")


class TasteTests(unittest.TestCase):
    def test_partition_stats_group_by_tname(self):
        rows = [_record(tname="单机游戏", score=8.0), _record(tname="单机游戏", score=6.5),
                _record(tname="鬼畜", score=3.0), _record(tname="单机游戏", score=None)]
        stats = {item["tname"]: item for item in taste.partition_stats(rows)}
        self.assertEqual(stats["单机游戏"]["count"], 2)
        self.assertAlmostEqual(stats["单机游戏"]["average"], 7.25)
        self.assertEqual(stats["单机游戏"]["high_count"], 1)
        self.assertEqual(stats["鬼畜"]["low_count"], 1)
        # 没有分数的记录不进统计，也不编一个中间分
        self.assertEqual(sum(item["count"] for item in stats.values()), 3)

    def test_weighted_signals_split_into_like_and_dislike(self):
        rows = [_record(signals=[{"type": "work", "value": "空洞骑士",
                                  "polarity": "like", "strength": 0.9}]),
                _record(signals=[{"type": "work", "value": "无聊综艺",
                                  "polarity": "dislike", "strength": 0.9}],
                        bvid="BV1bad000002")]
        got = {item["value"]: item["tendency"] for item in taste.weighted_signals(rows)}
        self.assertEqual(got["空洞骑士"], "like")
        self.assertEqual(got["无聊综艺"], "dislike")

    def test_older_signals_decay_but_recent_ones_dominate(self):
        recent = _record(signals=[{"type": "work", "value": "新近喜欢的",
                                   "polarity": "like", "strength": 1.0}], hours_ago=1)
        old = _record(signals=[{"type": "work", "value": "很久以前喜欢的",
                                "polarity": "like", "strength": 1.0}],
                      hours_ago=24 * 14, bvid="BV1old000001")
        got = taste.weighted_signals([recent, old], half_life_days=7)
        self.assertEqual(got[0]["value"], "新近喜欢的")
        # 两个都在，但两周前的权重明显更低
        weights = {item["value"]: item["positive"] for item in got}
        self.assertLess(weights["很久以前喜欢的"], weights["新近喜欢的"])

    def test_fatigue_outweighs_praise(self):
        rows = [_record(signals=[{"type": "work", "value": "看腻的东西",
                                  "polarity": "fatigue", "strength": 1.0}])]
        item = taste.weighted_signals(rows)[0]
        self.assertEqual(item["tendency"], "fatigue")
        self.assertGreater(item["negative"], item["positive"])

    def test_no_signals_yields_nothing(self):
        self.assertEqual(taste.weighted_signals([]), [])

    def test_taste_tids_need_two_high_scores(self):
        mapping = {"单机游戏": 17, "鬼畜": 138}
        one = [_record(tname="单机游戏", score=9.0)]
        self.assertEqual(taste.taste_tids(one, mapping), [])
        two = [_record(tname="单机游戏", score=9.0), _record(tname="单机游戏", score=8.0)]
        self.assertEqual(taste.taste_tids(two, mapping), [17])

    def test_exploration_ratio_is_clamped(self):
        self.assertEqual(taste.exploration_ratio({}), 0.3)
        self.assertEqual(taste.exploration_ratio({"proactive_exploration_ratio": 5}), 1.0)
        self.assertEqual(taste.exploration_ratio({"proactive_exploration_ratio": -1}), 0.0)


class RankingTests(unittest.TestCase):
    def test_exploration_slot_is_deterministic(self):
        first = ranking.exploration_slot("BV1xx411c7mD", 0.3)
        second = ranking.exploration_slot("BV1xx411c7mD", 0.3)
        self.assertEqual(first, second)
        self.assertFalse(ranking.exploration_slot("BV1", 0.0))
        self.assertTrue(ranking.exploration_slot("BV1", 1.0))

    def test_score_rewards_matching_partition(self):
        index = {"tids": {17}, "tname_to_tid": {"单机游戏": 17},
                 "interests": [], "negative": set()}
        hit, reason = ranking.score_video({"tname": "单机游戏", "title": "x"}, index)
        miss, _ = ranking.score_video({"tname": "鬼畜", "title": "x"}, index)
        self.assertGreater(hit, miss)
        self.assertIn("分区", reason)

    def test_score_penalises_disliked_topic(self):
        index = {"tids": set(), "tname_to_tid": {}, "interests": [],
                 "negative": {"无聊综艺"}}
        score, reason = ranking.score_video(
            {"title": "无聊综艺合集", "up_name": ""}, index)
        self.assertLess(score, 0)
        self.assertIn("避开", reason)

    def test_rank_puts_matching_candidates_first(self):
        index = {"tids": {17}, "tname_to_tid": {"单机游戏": 17},
                 "interests": [], "negative": set()}
        items = [{"bvid": "BV1aaa", "tname": "鬼畜", "title": "a"},
                 {"bvid": "BV1bbb", "tname": "单机游戏", "title": "b"}]
        ranked = ranking.rank_candidates(items, index, 0.0)
        self.assertEqual(ranked[0]["bvid"], "BV1bbb")

    def test_rank_keeps_low_scores_in_the_queue(self):
        index = {"tids": set(), "tname_to_tid": {}, "interests": [],
                 "negative": {"无聊"}}
        items = [{"bvid": "BV1aaa", "title": "无聊"}, {"bvid": "BV1bbb", "title": "还行"}]
        ranked = ranking.rank_candidates(items, index, 0.0)
        # 只调顺序不过滤
        self.assertEqual(len(ranked), 2)


class SourceTests(unittest.TestCase):
    def test_dedupe_keeps_highest_view(self):
        items = [{"bvid": "BV1", "view": 10}, {"bvid": "BV1", "view": 99},
                 {"bvid": "BV2", "view": 5}]
        merged = sources.dedupe_by_bvid(items)
        self.assertEqual([item["bvid"] for item in merged], ["BV1", "BV2"])
        self.assertEqual(merged[0]["view"], 99)

    def test_parse_fav_folders_accepts_ids_and_links(self):
        raw = ["123456", "https://www.bilibili.com/medialist/detail/ml789?fid=789", ""]
        self.assertEqual(sources.parse_fav_folders(raw), ["123456", "789"])

    def test_pool_spec_resolves_aliases_and_zones(self):
        self.assertEqual(sources.resolve_pool_spec("热门"), ("popular", []))
        self.assertEqual(sources.resolve_pool_spec("首页推荐"), ("rcmd", []))
        self.assertEqual(sources.resolve_pool_spec("ranking:游戏")[0], "ranking")
        self.assertEqual(sources.resolve_pool_spec("123")[1], [123])

    def test_unknown_pool_spec_is_skipped(self):
        self.assertEqual(sources.resolve_pool_spec("不存在的池"), ("unknown", []))

    def test_similar_titles_collapse(self):
        items = [{"bvid": "BV1", "title": "同一个标题", "view": 10},
                 {"bvid": "BV2", "title": "同一个标题", "view": 5}]
        self.assertEqual(len(sources.dedupe_similar_titles(items)), 1)

    def test_pool_weights_cap_each_bucket(self):
        buckets = {"popular": [{"bvid": f"BV{i}"} for i in range(10)],
                   "rcmd": [{"bvid": f"BVr{i}"} for i in range(10)]}
        merged = sources.apply_pool_weights(buckets, ["popular:3", "rcmd:1"])
        self.assertLess(len(merged), 20)
        self.assertGreaterEqual(len(merged), 2)


class QuotaTests(unittest.TestCase):
    def runtime(self):
        return BiliRuntime(NS(), {"enabled": True}, ".", None)

    def test_quotas_split_evenly_and_push_remainder_forward(self):
        runtime = self.runtime()
        self.assertEqual(runtime._source_quotas(4),
                         {"fav": 1, "follow": 1, "search": 1, "pool": 1})
        self.assertEqual(runtime._source_quotas(1)["fav"], 1)
        self.assertEqual(runtime._source_quotas(0), {"fav": 0, "follow": 0,
                                                     "search": 0, "pool": 0})

    def test_batch_quotas_fill_the_behind_bucket_first(self):
        runtime = self.runtime()
        batch = runtime._batch_quotas(1, {"fav": 5, "follow": 0, "search": 0, "pool": 0})
        # fav 已经领先，名额给后面的
        self.assertEqual(batch["fav"], 0)
        self.assertEqual(sum(batch.values()), 1)


class CollectTests(unittest.IsolatedAsyncioTestCase):
    """收集候选：四类来源都要被问到，看过的要剔掉。"""

    def setUp(self):
        from tempfile import TemporaryDirectory

        from companion_v2.bili.repository import BiliRecordRepository

        self._root = TemporaryDirectory(prefix="bili-collect-")
        self.addCleanup(self._root.cleanup)
        self.records = BiliRecordRepository(self._root.name)

    def runtime(self, *, config=None):
        runtime = BiliRuntime(NS(), {"enabled": True, **(config or {})}, self._root.name, None)
        runtime._records = self.records
        return runtime

    async def test_all_four_buckets_are_consulted(self):
        runtime = self.runtime(config={"proactive_search_keywords": "科技"})
        seen_buckets = []

        async def fake_fav(host, folders):
            seen_buckets.append("fav")
            return [{"bvid": "BV1fav000001", "title": "收藏"}]

        async def fake_follow(host, specials, target, seen):
            seen_buckets.append("follow")
            return [{"bvid": "BV1follow001", "title": "关注"}]

        async def fake_search(host, keywords, limit, seen):
            seen_buckets.append("search")
            return [{"bvid": "BV1search001", "title": "搜索"}]

        async def fake_pool(host, specs):
            seen_buckets.append("pool")
            return [{"bvid": "BV1pool00001", "title": "池"}]

        from astrbot_host.native_extensions.bili import sources

        original = (sources.fav, sources.follow, sources.search, sources.pool)
        sources.fav, sources.follow, sources.search, sources.pool = (
            fake_fav, fake_follow, fake_search, fake_pool)
        try:
            collected = await runtime.collect_candidates(target=1)
        finally:
            sources.fav, sources.follow, sources.search, sources.pool = original
        self.assertEqual(sorted(set(seen_buckets)), ["fav", "follow", "pool", "search"])
        self.assertEqual(len(collected), 4)
        self.assertEqual({item["_bucket"] for item in collected},
                         {"fav", "follow", "search", "pool"})

    async def test_watched_videos_are_dropped(self):
        self.records.record(bvid="BV1seen00001", title="看过", author="A",
                            duration_seconds=60, local_day="2026-12-08",
                            source="proactive")
        runtime = self.runtime(config={"proactive_search_keywords": "科技"})

        async def empty(*args, **kwargs):
            return []

        async def only_seen(host, specs):
            return [{"bvid": "BV1seen00001", "title": "看过"},
                    {"bvid": "BV1fresh0002", "title": "没看过"}]

        from astrbot_host.native_extensions.bili import sources

        originals = (sources.fav, sources.follow, sources.search, sources.pool)
        sources.fav = sources.follow = sources.search = empty
        sources.pool = only_seen
        try:
            collected = await runtime.collect_candidates(target=1)
        finally:
            (sources.fav, sources.follow, sources.search, sources.pool) = originals
        self.assertEqual([item["bvid"] for item in collected], ["BV1fresh0002"])

    async def test_disabled_capability_collects_nothing(self):
        runtime = BiliRuntime(NS(), {"enabled": False}, self._root.name, None)
        runtime._records = self.records
        with self.assertRaises(LookupError) as caught:
            await runtime.collect_candidates(target=1)
        self.assertEqual(str(caught.exception), "bili_disabled")


class SearchKeywordTests(unittest.TestCase):
    """搜索词去重：默认关，开了才重排。"""

    def runtime(self, config=None):
        return BiliRuntime(NS(), {"enabled": True, **(config or {})}, ".", None)

    def test_off_by_default_keeps_words_as_is(self):
        rt = self.runtime()
        words = ["独立游戏", "独立游戏", "冷门历史"]
        self.assertEqual(rt._dedupe_search_keywords(words), words)

    def test_empty_input_stays_empty(self):
        rt = self.runtime({"search_query_dedup_enabled": True})
        self.assertEqual(rt._dedupe_search_keywords([]), [])

    def test_switched_on_returns_at_most_three(self):
        rt = self.runtime({"search_query_dedup_enabled": True})
        fake = NS()
        fake.recent = lambda **kwargs: ()
        rt._records = fake
        got = rt._dedupe_search_keywords(["a", "b", "c", "d", "e"])
        self.assertLessEqual(len(got), 3)
        self.assertTrue(got)
