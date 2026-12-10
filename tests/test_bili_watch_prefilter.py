"""看之前问一句想不想看：默认关、失败必放行、拒到上限就退回第一条。"""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.runtime import BiliRuntime


def video(bvid, title):
    return {"bvid": bvid, "title": title, "up_name": "某UP",
            "tname": "单机游戏", "desc": "简介", "_bucket": "pool"}


class PrefilterTests(unittest.IsolatedAsyncioTestCase):
    def runtime(self, config=None, *, answer="yes", records_recent=None):
        rt = BiliRuntime(NS(), {"enabled": True, **(config or {})}, ".", None)
        rt.enabled = lambda: True
        host = NS()
        host._llm_call = AsyncMock(return_value=answer)
        rt._host = host
        rt._taste_window = lambda: 7
        fake = NS()
        fake.recent = lambda **kwargs: records_recent or ()
        rt._records = fake
        return rt, host

    def candidates(self, rt, items):
        rt.collect_candidates = AsyncMock(return_value=items)

    async def test_switch_off_never_calls_the_model(self):
        rt, host = self.runtime()
        self.candidates(rt, [video("BV1a", "第一条"), video("BV1b", "第二条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")
        host._llm_call.assert_not_called()

    async def test_yes_keeps_the_first_candidate(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True}, answer="yes 想看")
        self.candidates(rt, [video("BV1a", "第一条"), video("BV1b", "第二条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")
        host._llm_call.assert_awaited_once()

    async def test_no_moves_to_the_next_candidate(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True}, answer="no 标题党")
        self.candidates(rt, [video("BV1a", "标题党"), video("BV1b", "有意思的")])
        # 第一次问说 no，第二次问也说 no——但候选只有两条，拒到上限就退回第一条
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")

    async def test_rejection_limit_falls_back_to_the_first(self):
        # 拒到上限还没遇到想看的，不能变成「今天没视频看」
        rt, host = self.runtime({"watch_prefilter_enabled": True,
                                 "watch_prefilter_max_rejects": 2},
                                answer="no")
        self.candidates(rt, [video(f"BV{i}", f"第{i}条") for i in range(5)])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV0")
        self.assertEqual(host._llm_call.await_count, 2)

    async def test_model_failure_lets_it_through(self):
        # 筛选失败必须放行，否则一次调用出错就整轮没候选
        rt, host = self.runtime({"watch_prefilter_enabled": True})
        host._llm_call = AsyncMock(side_effect=RuntimeError("model down"))
        self.candidates(rt, [video("BV1a", "第一条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")

    async def test_empty_answer_lets_it_through(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True}, answer="")
        self.candidates(rt, [video("BV1a", "第一条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")

    async def test_chinese_no_is_understood(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True,
                                 "watch_prefilter_max_rejects": 1},
                                answer="不看")
        self.candidates(rt, [video("BV1a", "广告"), video("BV1b", "第二条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")   # 拒满 1 条后退回
        self.assertEqual(host._llm_call.await_count, 1)

    async def test_zero_rejects_means_no_prefiltering(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True,
                                 "watch_prefilter_max_rejects": 0}, answer="no")
        self.candidates(rt, [video("BV1a", "第一条")])
        picked = await rt.pick_next_video()
        self.assertEqual(picked["bvid"], "BV1a")
        host._llm_call.assert_not_called()

    async def test_no_candidates_still_raises(self):
        rt, host = self.runtime({"watch_prefilter_enabled": True})
        self.candidates(rt, [])
        with self.assertRaises(LookupError):
            await rt.pick_next_video()
