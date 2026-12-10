"""B 站私信：解析、游标、过滤、一轮编排。"""

from datetime import datetime, timezone
import json
from types import SimpleNamespace as NS
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.bili import private_service
from companion_v2.bili import inbox
from companion_v2.bili.repository import BiliRecordRepository


def sessions_data(*rows):
    """``data`` 那一层——解析函数都吃这一层。"""
    return {"session_list": [
        {"talker_id": talker, "session_type": kind, "max_seqno": seqno,
         "unread_count": unread,
         "account_info": {"name": name}}
        for talker, kind, seqno, unread, name in rows]}


def messages_data(*rows, max_seqno=0):
    return {"max_seqno": max_seqno, "messages": [
        {"msg_key": key, "msg_seqno": seqno, "sender_uid": sender,
         "msg_type": kind, "timestamp": ts, "content": content}
        for key, seqno, sender, kind, ts, content in rows]}


SELF = "999999"


class ContentTests(unittest.TestCase):
    def test_text_message_is_unwrapped(self):
        raw = json.dumps({"content": "在吗"})
        self.assertEqual(inbox.message_content(raw, inbox.MSG_TEXT), ("在吗", "text"))

    def test_video_share_becomes_a_link(self):
        raw = json.dumps({"bvid": "BV1xx411c7mD", "title": "某视频"})
        body, kind = inbox.message_content(raw, inbox.MSG_SHARE)
        self.assertEqual(kind, "video_share")
        self.assertIn("BV1xx411c7mD", body)
        self.assertIn("某视频", body)

    def test_share_without_a_valid_id_is_dropped(self):
        raw = json.dumps({"title": "没有 id"})
        self.assertEqual(inbox.message_content(raw, inbox.MSG_SHARE), ("", ""))

    def test_other_message_types_are_ignored(self):
        # 图片、撤回、系统通知都不处理
        self.assertEqual(inbox.message_content("{}", 2), ("", ""))


class SessionTests(unittest.TestCase):
    def test_keeps_one_to_one_sessions_only(self):
        payload = sessions_data((1, 1, 100, 2, "小明"), (2, 2, 50, 1, "群聊"))
        got = inbox.parse_sessions(payload)
        self.assertEqual([row["talker_id"] for row in got], [1])
        self.assertEqual(got[0]["name"], "小明")

    def test_missing_name_falls_back_to_the_uid(self):
        data = {"session_list": [
            {"talker_id": 7, "session_type": 1, "max_seqno": 5,
             "account_info": {}}]}
        self.assertEqual(inbox.parse_sessions(data)[0]["name"], "UID 7")


class MessageFilterTests(unittest.TestCase):
    def test_own_messages_are_skipped(self):
        payload = messages_data(("k1", 10, SELF, 1, 1_700_000_000, '{"content":"我"}'))
        self.assertEqual(inbox.parse_messages(payload, self_uid=SELF), [])

    def test_messages_at_or_before_the_cursor_are_skipped(self):
        payload = messages_data(
            ("k1", 5, "1", 1, 1_700_000_000, '{"content":"旧"}'),
            ("k2", 11, "1", 1, 1_700_000_000, '{"content":"新"}'))
        got = inbox.parse_messages(payload, self_uid=SELF, since_seqno=10)
        self.assertEqual([item["key"] for item in got], ["k2"])

    def test_stale_messages_are_skipped(self):
        now = 1_700_010_000
        payload = messages_data(
            ("k1", 11, "1", 1, now - 7200, '{"content":"两小时前"}'),
            ("k2", 12, "1", 1, now - 60, '{"content":"一分钟前"}'))
        got = inbox.parse_messages(payload, self_uid=SELF, now=now, max_age=3600)
        self.assertEqual([item["key"] for item in got], ["k2"])

    def test_millisecond_timestamps_are_normalised(self):
        now = 1_700_000_000
        payload = messages_data(
            ("k1", 11, "1", 1, now * 1000, '{"content":"刚发的"}'))
        got = inbox.parse_messages(payload, self_uid=SELF, now=now)
        self.assertEqual(got[0]["timestamp"], now)

    def test_rows_come_back_in_time_order(self):
        payload = messages_data(
            ("k2", 12, "1", 1, 1_700_000_100, '{"content":"后"}'),
            ("k1", 11, "1", 1, 1_700_000_000, '{"content":"先"}'))
        got = inbox.parse_messages(payload, self_uid=SELF)
        self.assertEqual([item["key"] for item in got], ["k1", "k2"])

    def test_cursor_advances_to_the_furthest_seen(self):
        payload = messages_data(
            ("k1", 11, "1", 1, 1, "{}"), ("k2", 15, "1", 1, 1, "{}"), max_seqno=15)
        self.assertEqual(inbox.observed_seqno(payload), 15)

    def test_key_is_namespaced(self):
        self.assertEqual(inbox.key_of({"key": "k1"}), "private:k1")


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    """一轮编排：首轮对齐游标、新消息才处理、限额、不回也记账。"""

    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-private-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def runtime(self, *, config=None, sessions=None, messages=None,
                decision=None, sent=True):
        runtime = NS()
        runtime.config = {"enabled": True, "dede_user_id": SELF,
                          "enabled_write_actions": True,
                          "private_messages_enabled": True, **(config or {})}
        runtime.enabled = lambda: True
        runtime.records = lambda: self.records
        host = NS()
        state = {"sessions": sessions or [(1, 1, 100, 1, "小明")],
                 "messages": messages or {}}

        # 真实的 `_headers` 是同步方法（utils.py:def _headers），这里不能写成 async：
        # 同步调用会拿到 coroutine，dict(coroutine) 抛 TypeError 被吞掉，Cookie 头就丢了。
        def fake_headers():
            return {"Cookie": "x"}

        async def fake_get(url, headers=None, params=None):
            if "get_sessions" in url:
                return ({"code": 0, "data": sessions_data(*state["sessions"])}, "")
            talker = (params or {}).get("talker_id")
            data = state["messages"].get(talker) or messages_data()
            return ({"code": 0, "data": data}, "")

        host._headers = fake_headers
        host._http_get = fake_get
        host._llm_call = AsyncMock(
            return_value=decision or '{"decision":"reply","reply":"嗯我在"}')
        host._get_system_prompt = AsyncMock(return_value="你是小firefly")
        host._send_bili_private_message = AsyncMock(return_value=sent)
        runtime.ensure_host = lambda: host
        return runtime, host, state

    async def test_switch_off_does_nothing(self):
        runtime, host, _ = self.runtime()
        runtime.config["private_messages_enabled"] = False
        self.assertEqual((await private_service.PrivateMessages(runtime).run_once())
                         ["status"], "disabled")

    async def test_missing_account_uid_stops(self):
        runtime, _, _ = self.runtime()
        runtime.config["dede_user_id"] = ""
        self.assertEqual((await private_service.PrivateMessages(runtime).run_once())
                         ["status"], "missing_account")

    async def test_first_run_aligns_cursors_and_stays_silent(self):
        # 否则一开开关就对着历史积压连回一串
        runtime, host, _ = self.runtime()
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "first_run")
        host._send_bili_private_message.assert_not_called()
        self.assertEqual(self.records.private_cursors(), {1: 100})

    async def test_a_new_message_gets_replied(self):
        runtime, host, state = self.runtime()
        await private_service.PrivateMessages(runtime).run_once()  # 对齐游标
        state["sessions"] = [(1, 1, 120, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"最近怎么样"}'), max_seqno=120)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "replied")
        host._send_bili_private_message.assert_awaited_once()
        self.assertEqual(result["reply"], "嗯我在")

    async def test_low_value_message_is_filtered_before_the_model(self):
        runtime, host, state = self.runtime()
        await private_service.PrivateMessages(runtime).run_once()
        state["sessions"] = [(1, 1, 120, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"666"}'), max_seqno=120)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "all_filtered")
        host._llm_call.assert_not_called()

    async def test_model_can_decide_not_to_reply(self):
        runtime, host, state = self.runtime(
            decision='{"decision":"ignore","reply":""}')
        await private_service.PrivateMessages(runtime).run_once()
        state["sessions"] = [(1, 1, 120, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"这句话值得回吗"}'), max_seqno=120)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "ignored")
        host._send_bili_private_message.assert_not_called()

    async def test_send_failure_is_reported(self):
        runtime, host, state = self.runtime(sent=False)
        await private_service.PrivateMessages(runtime).run_once()
        state["sessions"] = [(1, 1, 120, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"最近怎么样"}'), max_seqno=120)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "send_failed")

    async def test_daily_limit_stops_further_replies(self):
        runtime, _, state = self.runtime(
            config={"private_messages_daily_limit": 1})
        await private_service.PrivateMessages(runtime).run_once()
        state["sessions"] = [(1, 1, 120, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"最近怎么样"}'), max_seqno=120)}
        await private_service.PrivateMessages(runtime).run_once()  # 用掉唯一名额
        state["sessions"] = [(1, 1, 140, 1, "小明")]
        state["messages"] = {1: messages_data(
            ("k2", 130, "1", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"还有一个问题"}'), max_seqno=140)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "daily_limit")

    async def test_a_new_session_aligns_but_does_not_reply(self):
        """新出现的会话不能把历史当成新消息回掉。

        begin_seqno 传 0 会把整个会话拉下来，而 parse_messages 只按 max_age 过滤——
        一小时内的旧消息会被当成本轮的新消息。
        """
        runtime, host, state = self.runtime()
        await private_service.PrivateMessages(runtime).run_once()  # 对齐 talker 1
        state["sessions"] = [(1, 1, 100, 0, "小明"), (2, 1, 300, 5, "新朋友")]
        state["messages"] = {2: messages_data(
            ("k9", 290, "2", 1, int(datetime.now(timezone.utc).timestamp()),
             '{"content":"以前聊过的话"}'), max_seqno=300)}
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "nothing_new")
        host._send_bili_private_message.assert_not_called()
        # 新会话的游标被对齐，下一轮起才算新消息
        self.assertEqual(self.records.private_cursors(), {1: 100, 2: 300})

    async def test_missing_uid_falls_back_to_the_nav_probe(self):
        """扩展的配置表里没有 uid 这一项，所以不能只读配置。

        回退走客户端那条 nav 兜底（它本来就要带 Cookie），否则整条链路恒报
        missing_account、开关打开后什么都不发生也不打日志。
        """
        runtime, host, _ = self.runtime()
        runtime.config.pop("dede_user_id", None)
        host._resolve_self_mid = AsyncMock(return_value=SELF)
        result = await private_service.PrivateMessages(runtime).run_once()
        self.assertEqual(result["status"], "first_run")
        host._resolve_self_mid.assert_awaited_once()

    async def test_cursor_does_not_skip_unprocessed_messages(self):
        """一轮只处理一条，游标只能推到处理过的那条。

        推到 payload 最大值的话，剩下的消息游标已越过、下一轮直接 skip，
        等于永久丢失且没有任何记录。
        """
        runtime, host, state = self.runtime()
        Messages = private_service.PrivateMessages
        await Messages(runtime).run_once()  # 对齐到 100
        stamp = int(datetime.now(timezone.utc).timestamp())
        state["sessions"] = [(1, 1, 120, 2, "小明")]
        state["messages"] = {1: messages_data(
            ("k1", 110, "1", 1, stamp, '{"content":"第一条问题"}'),
            ("k2", 120, "1", 1, stamp, '{"content":"第二条问题"}'),
            max_seqno=120)}
        first = await Messages(runtime).run_once()
        self.assertEqual(first["status"], "replied")
        # 只推到 110，不是 120
        self.assertEqual(self.records.private_cursors(), {1: 110})
        # 第二条下一轮还能捡回来
        second = await Messages(runtime).run_once()
        self.assertEqual(second["status"], "replied")

    async def test_unread_lists_sessions_ahead_of_the_cursor(self):
        runtime, _, _ = self.runtime()
        await private_service.PrivateMessages(runtime).run_once()
        got = await private_service.PrivateMessages(runtime).unread()
        # 游标刚对齐到 100，会话 max_seqno 也是 100，所以没有新消息
        self.assertEqual(got["count"], 0)
        self.assertTrue(got["account_configured"])

    async def test_cursor_only_moves_forward(self):
        self.records.set_private_cursor(1, 100)
        self.records.set_private_cursor(1, 50)  # 退回去的写入被忽略
        self.assertEqual(self.records.private_cursors(), {1: 100})


class BackoffAndLookupTests(unittest.IsolatedAsyncioTestCase):
    """撞频控要停一会儿；私信里提到视频要先看一眼。"""

    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="bili-pm2-")
        self.addCleanup(self.temporary.cleanup)
        self.records = BiliRecordRepository(self.temporary.name)

    def runtime(self, config=None):
        runtime = NS()
        runtime.config = {"enabled": True, "dede_user_id": SELF,
                          "enabled_write_actions": True,
                          "private_messages_enabled": True, **(config or {})}
        runtime.enabled = lambda: True
        runtime.records = lambda: self.records
        host = NS()
        host._llm_call = AsyncMock(return_value='{"decision":"reply","reply":"嗯"}')
        host._get_system_prompt = AsyncMock(return_value="")
        runtime.ensure_host = lambda: host
        return runtime, host

    def test_backoff_after_quota_error(self):
        runtime, _ = self.runtime()
        svc = private_service.PrivateMessages(runtime)
        self.assertFalse(svc.cooling_down())
        svc._enter_backoff("bili_private_messages_failed_n509")
        self.assertTrue(svc.cooling_down())
        self.assertGreater(svc._cooldown_until, 0)

    def test_other_errors_do_not_trigger_backoff(self):
        runtime, _ = self.runtime()
        svc = private_service.PrivateMessages(runtime)
        svc._enter_backoff("bili_private_messages_failed_n404")
        self.assertFalse(svc.cooling_down())

    def test_zero_minutes_disables_backoff(self):
        runtime, _ = self.runtime({"private_messages_backoff_minutes": 0})
        svc = private_service.PrivateMessages(runtime)
        svc._enter_backoff("bili_private_messages_failed_n509")
        self.assertFalse(svc.cooling_down())

    async def test_run_once_reports_backoff(self):
        runtime, _ = self.runtime()
        svc = private_service.PrivateMessages(runtime)
        svc._enter_backoff("bili_private_messages_failed_n509")
        result = await svc.run_once()
        self.assertEqual(result["status"], "backoff")
        self.assertIn("seconds_left", result)

    async def test_lookup_is_off_by_default(self):
        runtime, host = self.runtime()
        svc = private_service.PrivateMessages(runtime)
        host._resolve_video_aid = AsyncMock(return_value=(123, ""))
        host._get_video_info = AsyncMock(return_value={"title": "某视频"})
        got = await svc._lookup_context({"content": "看看 BV1xx411c7mD 这个"})
        self.assertEqual(got, "")
        host._get_video_info.assert_not_called()

    async def test_lookup_fetches_title_only(self):
        runtime, host = self.runtime({"private_bili_lookup_enabled": True})
        svc = private_service.PrivateMessages(runtime)
        host._resolve_video_aid = AsyncMock(return_value=(123, ""))
        host._get_video_info = AsyncMock(
            return_value={"title": "某视频", "owner_name": "某UP"})
        got = await svc._lookup_context({"content": "看看 BV1xx411c7mD 这个"})
        self.assertIn("某视频", got)
        self.assertIn("没看过内容", got)

    async def test_lookup_without_a_bvid_does_nothing(self):
        runtime, host = self.runtime({"private_bili_lookup_enabled": True})
        svc = private_service.PrivateMessages(runtime)
        host._resolve_video_aid = AsyncMock(return_value=(123, ""))
        got = await svc._lookup_context({"content": "普通一句话"})
        self.assertEqual(got, "")
