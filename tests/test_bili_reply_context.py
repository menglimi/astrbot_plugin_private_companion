"""回评论前先查资料：默认关、出错退回单次调用、引文要能在材料里找到。"""

from types import SimpleNamespace as NS
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.reply_service import CommentReplies
from companion_v2.bili.repository import BiliRecordRepository


def item(**overrides):
    payload = {"rpid": "111", "oid": 900, "comment_type": 1,
               "thread_id": "111", "sender": "42", "username": "小明",
               "content": "这游戏后期难度是不是有点突然"}
    payload.update(overrides)
    return payload


class ContextFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-ctx-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def service(self, *, config=None, flow=None, plain='{"decision":"reply","reply":"我也觉得"}'):
        runtime = NS()
        runtime.config = {"enabled": True, "dede_user_id": "999999", **(config or {})}
        runtime.enabled = lambda: True
        runtime.records = lambda: self.records
        host = NS()
        host._llm_call = AsyncMock(return_value=plain)
        host._get_system_prompt = AsyncMock(return_value="你是小firefly")
        if flow is not None:
            host._run_comment_reply_flow = flow
        runtime.ensure_host = lambda: host
        return CommentReplies(runtime), host

    async def test_switch_off_uses_the_single_call(self):
        flow = AsyncMock(return_value={"decision": "reply", "reply": "查过再说"})
        svc, host = self.service(flow=flow)
        decided = await svc.decide(item())
        self.assertEqual(decided["reply"], "我也觉得")
        flow.assert_not_called()

    async def test_switch_on_uses_the_flow(self):
        flow = AsyncMock(return_value={"decision": "reply", "reply": "查完资料后这么说",
                                       "_context_trace": []})
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        self.assertEqual(decided["reply"], "查完资料后这么说")
        flow.assert_awaited_once()
        # 传给 flow 的是 oid / comment_type / thread_id
        args = flow.await_args.args
        self.assertEqual(args[2], 900)
        self.assertEqual(args[3], 1)
        self.assertEqual(args[4], "111")

    async def test_flow_can_decide_not_to_reply(self):
        flow = AsyncMock(return_value={"decision": "ignore", "reply": ""})
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        self.assertEqual(decided["decision"], "ignore")

    async def test_flow_failure_falls_back_to_the_single_call(self):
        # 开着开关不该因为查询出错就不回
        flow = AsyncMock(side_effect=RuntimeError("查询炸了"))
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        self.assertEqual(decided["reply"], "我也觉得")
        host._llm_call.assert_awaited()

    async def test_missing_flow_falls_back_too(self):
        svc, host = self.service(config={"reply_context_enabled": True})
        decided = await svc.decide(item())
        self.assertEqual(decided["reply"], "我也觉得")

    async def test_unbacked_quote_is_rewritten(self):
        flow = AsyncMock(return_value={
            "decision": "reply",
            "reply": "他说「这游戏后期特别难」那段我也觉得",
            "_context_trace": [{"detail": "字幕里只有开场白"}],
        })
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        self.assertIn("某句话", decided["reply"])
        self.assertNotIn("这游戏后期特别难", decided["reply"])

    async def test_quote_found_in_material_is_kept(self):
        flow = AsyncMock(return_value={
            "decision": "reply",
            "reply": "「这游戏后期特别难」我同意",
            "_context_trace": [{"detail": "字幕：这游戏后期特别难"}],
        })
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        self.assertIn("这游戏后期特别难", decided["reply"])

    async def test_long_reply_from_flow_is_clipped(self):
        flow = AsyncMock(return_value={"decision": "reply", "reply": "好" * 400,
                                       "_context_trace": []})
        svc, host = self.service(config={"reply_context_enabled": True}, flow=flow)
        decided = await svc.decide(item())
        from companion_v2.bili import replies
        self.assertEqual(len(decided["reply"]), replies.REPLY_MAX_LENGTH)


class SimilarityTests(unittest.TestCase):
    """说过的太像就不再说。字符级比较，默认关。"""

    def service(self, config=None):
        runtime = NS()
        runtime.config = {"enabled": True, "dede_user_id": "999999", **(config or {})}
        runtime.enabled = lambda: True
        return CommentReplies(runtime)

    def test_zero_threshold_means_no_check(self):
        svc = self.service()
        self.assertEqual(svc.too_similar("这游戏真不错", ["这游戏真不错"]), "")

    def test_identical_reply_is_caught(self):
        svc = self.service({"reply_similarity_threshold": 0.85})
        hit = svc.too_similar("这游戏后期难度有点高", ["这游戏后期难度有点高！"])
        self.assertIn("这游戏后期难度", hit)

    def test_a_different_reply_passes(self):
        svc = self.service({"reply_similarity_threshold": 0.85})
        self.assertEqual(svc.too_similar("这游戏后期难度有点高", ["今天天气不错"]), "")

    def test_punctuation_does_not_defeat_it(self):
        svc = self.service({"reply_similarity_threshold": 0.85})
        hit = svc.too_similar("这游戏真不错", ["这游戏真不错。。。"])
        self.assertNotEqual(hit, "")

    def test_bad_threshold_falls_back_to_off(self):
        # 非法值退回「关闭」，与 schema 默认一致
        svc = self.service({"reply_similarity_threshold": "abc"})
        self.assertEqual(svc.similarity_threshold(), 0.0)

    def test_empty_text_never_matches(self):
        svc = self.service({"reply_similarity_threshold": 0.85})
        self.assertEqual(svc.too_similar("   ", ["随便一句"]), "")


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    """回评论时带上今天聊过什么。只用她自己的台账。"""

    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-hist-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def service(self, config=None):
        runtime = NS()
        runtime.config = {"enabled": True, "dede_user_id": "999999", **(config or {})}
        runtime.enabled = lambda: True
        runtime.records = lambda: self.records
        host = NS()
        host._llm_call = AsyncMock(return_value='{"decision":"reply","reply":"嗯"}')
        host._get_system_prompt = AsyncMock(return_value="")
        runtime.ensure_host = lambda: host
        return CommentReplies(runtime), host

    def test_off_by_default(self):
        svc, _ = self.service()
        self.assertEqual(svc.history_context({"mid": "42"}), "")

    def test_no_history_means_no_context(self):
        svc, _ = self.service({"reply_history_enabled": True})
        self.assertEqual(svc.history_context({"mid": "42"}), "")

    def test_previous_exchange_same_person_shows_up(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc)
        self.records.mark_replied(key="rpid:1", rpid="1", kind="",
                                  mid="42", username="小明",
                                  content="他之前问过这个", outcome="replied", at=stamp)
        svc, _ = self.service({"reply_history_enabled": True})
        text = svc.history_context({"mid": "42"})
        self.assertIn("今天你已经回过他", text)
        self.assertIn("他之前问过这个", text)

    def test_other_people_are_not_mixed_in(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc)
        self.records.mark_replied(key="rpid:1", rpid="1", kind="",
                                  mid="99", username="别人",
                                  content="另一个人的话", outcome="replied", at=stamp)
        svc, _ = self.service({"reply_history_enabled": True})
        self.assertEqual(svc.history_context({"mid": "42"}), "")

    def test_private_rows_are_ignored(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc)
        self.records.mark_replied(key="private:x", rpid="x", kind="private",
                                  mid="42", username="小明",
                                  content="私信里说的", outcome="replied", at=stamp)
        svc, _ = self.service({"reply_history_enabled": True})
        self.assertEqual(svc.history_context({"mid": "42"}), "")
