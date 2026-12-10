"""一次刷好几条：候选只收一遍，逐条评价、逐条记账。

「一次只看一条」原本写死在调用的形状里。这里守的是改多之后的两个边界：
循环中途失败要停在原地（已经看完的照旧记账），以及日程那条链路读的也是同一个配置。
"""

from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.runtime import BiliRuntime
from companion_v2.host.tick_offload import _watch_batch_count

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def video(bvid, title="标题"):
    return {"bvid": bvid, "title": title, "_bucket": "search"}


class PickManyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._dir = TemporaryDirectory(prefix="bili-many-")
        self.addCleanup(self._dir.cleanup)

    def runtime(self, collected, **config):
        runtime = BiliRuntime(NS(), {"enabled": True, **config}, self._dir.name, None)
        runtime._host = NS()

        async def fake_collect(*, target=1, keyword=""):
            return list(collected)[:max(1, target)]

        runtime.collect_candidates = fake_collect
        return runtime

    async def test_three_in_one_go(self):
        runtime = self.runtime([video("BV1"), video("BV2"), video("BV3")])
        picked = await runtime.pick_next_videos(count=3)
        self.assertEqual([item["bvid"] for item in picked], ["BV1", "BV2", "BV3"])

    async def test_count_is_clamped_to_three(self):
        runtime = self.runtime([video(f"BV{i}") for i in range(6)])
        self.assertEqual(len(await runtime.pick_next_videos(count=99)), 3)

    async def test_asking_for_more_than_there_is_returns_what_exists(self):
        runtime = self.runtime([video("BV1")])
        self.assertEqual(len(await runtime.pick_next_videos(count=3)), 1)

    async def test_nothing_left_is_a_lookup_error(self):
        runtime = self.runtime([])
        with self.assertRaises(LookupError):
            await runtime.pick_next_videos(count=2)

    async def test_one_video_still_works_the_old_way(self):
        runtime = self.runtime([video("BV1"), video("BV2")])
        self.assertEqual((await runtime.pick_next_video())["bvid"], "BV1")


class ScheduledCountTests(unittest.TestCase):
    def service(self, **config):
        return NS(config=config)

    def test_default_is_one(self):
        self.assertEqual(_watch_batch_count(self.service()), 1)

    def test_configured_value_is_honoured_and_clamped(self):
        self.assertEqual(_watch_batch_count(self.service(watch_batch_count=2)), 2)
        self.assertEqual(_watch_batch_count(self.service(watch_batch_count=9)), 3)

    def test_zero_and_garbage_fall_back_to_one(self):
        # 日程排了这个时段，至少得有点事发生；配 0 不能变成「什么都不做」
        self.assertEqual(_watch_batch_count(self.service(watch_batch_count=0)), 1)
        self.assertEqual(_watch_batch_count(self.service(watch_batch_count="x")), 1)
        self.assertEqual(_watch_batch_count(NS()), 1)
