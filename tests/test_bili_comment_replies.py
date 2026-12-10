"""回别人的评论和 @：解析、过滤、输出契约、一轮编排。"""

from types import SimpleNamespace as NS
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili.reply_service import CommentReplies
from companion_v2.bili import replies
from companion_v2.bili.repository import BiliRecordRepository


def reply_payload(*items):
    """``msgfeed/reply`` 的返回形状：条目在 item 里，用户在 user 里。"""
    return {"code": 0, "data": {"items": [
        {"item": {"source_id": rpid, "source_content": content,
                  "subject_id": oid, "business_id": 1, "root_id": rpid},
         "user": {"mid": mid, "nickname": name}}
        for rpid, content, mid, name, oid in items]}}


class ParseTests(unittest.TestCase):
    def test_reply_notifications_flatten_to_one_row(self):
        parsed = replies.parse_reply_notifications(
            reply_payload(("111", "说得对", "42", "阿明", 900)))
        self.assertEqual(len(parsed), 1)
        item = parsed[0]
        self.assertEqual(item["rpid"], "111")
        self.assertEqual(item["content"], "说得对")
        self.assertEqual(item["mid"], "42")
        self.assertEqual(item["username"], "阿明")
        self.assertEqual(item["oid"], 900)
        self.assertEqual(item["kind"], "reply")

    def test_reply_without_rpid_is_dropped(self):
        # 没有 rpid 就发不出回复，留着只会每轮失败一次
        payload = {"code": 0, "data": {"items": [
            {"item": {"source_content": "无 id"}, "user": {"mid": "1"}}]}}
        self.assertEqual(replies.parse_reply_notifications(payload), [])

    def test_at_notifications_strip_the_leading_handle(self):
        payload = {"code": 0, "data": {"items": [
            {"id": 777,
             "item": {"source_id": "222", "source_content": "@阿明 你怎么看",
                      "subject_id": 800, "business_id": 1},
             "user": {"mid": "43", "nickname": "小红"}}]}}
        parsed = replies.parse_at_notifications(payload)
        self.assertEqual(parsed[0]["content"], "你怎么看")
        self.assertEqual(parsed[0]["at_id"], "777")
        self.assertEqual(parsed[0]["kind"], "at")

    def test_at_notification_key_uses_rpid_when_available(self):
        self.assertEqual(replies.reply_key({"at_id": "777", "rpid": "222"}),
                         "rpid:222")
        self.assertEqual(replies.reply_key({"rpid": "222"}), "rpid:222")
        self.assertEqual(replies.reply_key({"at_id": "777"}), "at:777")

    def test_unreplied_drops_known_and_duplicated_rows(self):
        items = [{"rpid": "1", "content": "a"}, {"rpid": "1", "content": "a"},
                 {"rpid": "2", "content": "b"}, {"rpid": "3", "content": "c"}]
        kept = replies.unreplied(items, ["rpid:3"])
        self.assertEqual([item["rpid"] for item in kept], ["1", "2"])

    def test_at_and_reply_for_the_same_rpid_are_deduplicated_across_polls(self):
        at_item = {"rpid": "42", "at_id": "100", "kind": "at"}
        reply_item = {"rpid": "42", "kind": "reply"}
        other_reply = {"rpid": "43", "kind": "reply"}
        self.assertEqual(replies.unreplied([at_item, reply_item, other_reply], []),
                         [at_item, other_reply])
        # 首轮或前一轮将 @ 按 rpid 记账后，reply endpoint 后续返回应被排除。
        done = replies.mark_first_poll([at_item])
        self.assertEqual(done, ["rpid:42"])
        self.assertEqual(replies.unreplied([reply_item], done), [])


class FilterTests(unittest.TestCase):
    def test_empty_and_symbol_only(self):
        self.assertEqual(replies.filter_reason("   "), replies.FILTER_EMPTY)
        self.assertEqual(replies.filter_reason("？。！"), replies.FILTER_EMPTY)

    def test_low_value_phrases(self):
        for text in ("顶", "666", "哈哈哈", "打卡"):
            self.assertEqual(replies.filter_reason(text), replies.FILTER_LOW_VALUE)

    def test_repeated_character_spam(self):
        self.assertEqual(replies.filter_reason("好好好好好好"), replies.FILTER_REPEAT)

    def test_advertisement(self):
        self.assertEqual(replies.filter_reason("加微信 abc12345"), replies.FILTER_AD)
        self.assertEqual(replies.filter_reason("看看 https://example.com"),
                         replies.FILTER_AD)

    def test_duplicate_of_what_she_already_said(self):
        self.assertEqual(replies.filter_reason("这游戏真不错", recent=["这游戏真不错！"]),
                         replies.FILTER_DUPLICATE)

    def test_a_normal_comment_passes(self):
        self.assertIsNone(replies.filter_reason("这游戏后期难度是不是有点突然"))

    def test_filters_can_be_turned_off(self):
        self.assertIsNone(replies.filter_reason("顶", low_value=False))


class DecisionTests(unittest.TestCase):
    def test_reply_is_accepted(self):
        decided = replies.parse_decision('{"decision":"reply","reply":"我也这么觉得"}')
        self.assertEqual(decided["decision"], "reply")
        self.assertEqual(decided["reply"], "我也这么觉得")

    def test_ignore_must_not_carry_text(self):
        self.assertEqual(
            replies.parse_decision('{"decision":"ignore","reply":""}')["decision"],
            "ignore")
        with self.assertRaises(replies.ReplyProtocolError):
            replies.parse_decision('{"decision":"ignore","reply":"顺便说一句"}')

    def test_reply_decision_needs_text(self):
        with self.assertRaises(replies.ReplyProtocolError) as caught:
            replies.parse_decision('{"decision":"reply","reply":"  "}')
        self.assertEqual(str(caught.exception), "reply_decision_has_no_text")

    def test_unknown_decision_is_refused(self):
        with self.assertRaises(replies.ReplyProtocolError) as caught:
            replies.parse_decision('{"decision":"tool","reply":""}')
        self.assertEqual(str(caught.exception), "invalid_decision")

    def test_internal_fields_must_not_leak_into_the_reply(self):
        # 模型把自己的 JSON 当正文发出去是最难发现的坏情况
        with self.assertRaises(replies.ReplyProtocolError) as caught:
            replies.parse_decision('{"decision":"reply","reply":"signals: 好"}')
        self.assertEqual(str(caught.exception), "reply_contains_internal_fields")
        with self.assertRaises(replies.ReplyProtocolError):
            replies.parse_decision('{"decision":"reply","reply":"```json 很好"}')

    def test_fenced_json_is_accepted(self):
        decided = replies.parse_decision(
            '```json\n{"decision":"reply","reply":"好看"}\n```')
        self.assertEqual(decided["reply"], "好看")

    def test_only_broken_json_is_worth_retrying(self):
        self.assertTrue(replies.needs_retry(replies.ReplyProtocolError("invalid_json")))
        self.assertFalse(replies.needs_retry(
            replies.ReplyProtocolError("invalid_decision")))

    def test_overlong_reply_is_clipped(self):
        long_text = "好" * (replies.REPLY_MAX_LENGTH + 50)
        decided = replies.parse_decision(
            '{"decision":"reply","reply":"' + long_text + '"}')
        self.assertEqual(len(decided["reply"]), replies.REPLY_MAX_LENGTH)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-replies-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def test_marking_is_idempotent_and_keyed(self):
        self.records.mark_replied(key="rpid:1", rpid="1", outcome="replied")
        self.records.mark_replied(key="rpid:1", rpid="1", outcome="first_poll")
        # 后写的不覆盖已回过的结论
        self.assertEqual(self.records.replied_keys(), {"rpid:1"})
        self.assertEqual(self.records.replied_on("2026-12-08"), ())

    def test_daily_rows_expose_outcome(self):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc)
        day = stamp.astimezone().date().isoformat()
        self.records.mark_replied(key="rpid:1", content="原话", outcome="replied", at=stamp)
        self.records.mark_replied(key="rpid:2", content="另一句", outcome="model_ignore",
                                  at=stamp)
        rows = self.records.replied_on(day)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["outcome"] for row in rows}, {"replied", "model_ignore"})


class RunOnceTests(unittest.IsolatedAsyncioTestCase):
    """一轮编排：开关、首轮标已读、过滤、模型、发送、记账。"""

    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-reply-run-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def runtime(self, *, config=None, payload=None, decision=None, sent=True):
        runtime = NS()
        runtime.config = {"enabled": True, "enabled_write_actions": True,
                          **(config or {})}
        runtime.enabled = lambda: True
        runtime.records = lambda: self.records
        runtime.reply_to_comments = AsyncMock()
        host = NS()
        # 通知列表是「当前积压」，所以每轮要换一份才能真正模拟新消息到达
        state = {"payload": payload if payload is not None else reply_payload(
            ("111", "这游戏后期难度是不是有点突然", "42", "阿明", 900))}

        async def fake_get(url, params=None, **kwargs):
            if "msgfeed/at" in url:
                return ({"code": 0, "data": {"items": []}}, "")
            return (state["payload"], "")

        host._http_get = fake_get
        host._llm_call = AsyncMock(
            return_value=decision or '{"decision":"reply","reply":"我也觉得"}')
        host._get_system_prompt = AsyncMock(return_value="你是小firefly")
        host._send_reply = AsyncMock(return_value=sent)
        runtime.ensure_host = lambda: host
        return runtime, host, state

    async def test_switch_off_does_nothing(self):
        runtime, host, _ = self.runtime()
        runtime.config["reply_comments_enabled"] = False
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "disabled")
        host._send_reply.assert_not_called()

    async def test_first_poll_marks_existing_notifications_and_stays_silent(self):
        # 否则一开开关就对着历史积压连回一串
        runtime, host, _ = self.runtime(config={"reply_comments_enabled": True})
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "nothing_new")
        host._send_reply.assert_not_called()
        self.assertEqual(len(self.records.replied_keys()), 1)

    async def test_a_new_notification_after_the_first_poll_gets_replied(self):
        runtime, host, state = self.runtime(config={"reply_comments_enabled": True})
        await CommentReplies(runtime).run_once()  # 首轮把积压标成已处理
        state["payload"] = reply_payload(
            ("222", "你觉得后期哪里最难", "43", "小红", 901))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "replied")
        host._send_reply.assert_awaited_once()
        self.assertEqual(result["reply"], "我也觉得")

    async def test_a_marked_notification_never_comes_back(self):
        runtime, host, _ = self.runtime(config={"reply_comments_enabled": True})
        await CommentReplies(runtime).run_once()
        # 同一份列表再拉一次，还是那条，应该已经没有可回的了
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "nothing_new")
        host._send_reply.assert_not_called()

    async def test_model_ignore_is_recorded_not_retried(self):
        runtime, host, _ = self.runtime(
            config={"reply_comments_enabled": True},
            decision='{"decision":"ignore","reply":""}')
        await CommentReplies(runtime).run_once()
        host._http_get = host._http_get  # 保持同一份积压
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "nothing_new")

    async def test_low_value_comment_is_filtered_before_the_model(self):
        runtime, host, state = self.runtime(config={"reply_comments_enabled": True})
        await CommentReplies(runtime).run_once()
        state["payload"] = reply_payload(("222", "666", "43", "小红", 901))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "all_filtered")
        host._llm_call.assert_not_called()

    async def test_send_failure_is_reported_as_send_failed(self):
        runtime, host, state = self.runtime(config={"reply_comments_enabled": True},
                                            sent=False)
        await CommentReplies(runtime).run_once()
        state["payload"] = reply_payload(("222", "这游戏后期难度突然变高", "43", "小红", 901))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "send_failed")

    async def test_daily_limit_stops_further_replies(self):
        runtime, host, state = self.runtime(
            config={"reply_comments_enabled": True, "reply_comments_daily_limit": 1})
        await CommentReplies(runtime).run_once()
        state["payload"] = reply_payload(("222", "这游戏后期难度突然变高", "43", "小红", 901))
        await CommentReplies(runtime).run_once()  # 用掉唯一的名额
        state["payload"] = reply_payload(("333", "另一个问题在这边", "44", "小刚", 902))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "daily_limit")

    async def test_zero_daily_limit_means_silence(self):
        # 与「0 = 不限」相反：这里 0 是一条都不回
        runtime, _, state = self.runtime(
            config={"reply_comments_enabled": True, "reply_comments_daily_limit": 0})
        await CommentReplies(runtime).run_once()
        state["payload"] = reply_payload(("222", "这游戏后期难度突然变高", "43", "小红", 901))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "daily_limit")

    async def test_dice_can_skip_a_notification(self):
        runtime, host, state = self.runtime(
            config={"reply_comments_enabled": True, "reply_comments_probability": 0})
        await CommentReplies(runtime).run_once()
        state["payload"] = reply_payload(("222", "这游戏后期难度突然变高", "43", "小红", 901))
        result = await CommentReplies(runtime).run_once()
        self.assertEqual(result["status"], "all_filtered")
        host._llm_call.assert_not_called()
