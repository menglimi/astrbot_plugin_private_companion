"""写额度配 0 是「禁止」，不是「不限」。

`WriteGuard.allowed` 写的是 ``if limit and used >= limit``——0 是假值会被跳过，
等于放行。用户把额度配成 0 想表达的是「这一类动作别做了」，结果反而变成无限额。
所以在进闸门前先挡这一档。
"""

from types import SimpleNamespace as NS
import unittest

from astrbot_host.native_extensions.bili.host import BiliHost
from astrbot_host.native_extensions.bili.source.core.cookie_keeper import WriteGuard


class WriteLimitZeroTests(unittest.TestCase):
    def screen(self, limits: dict, used: int = 0) -> tuple[bool, str]:
        """走真的 `_screen_write`，只把 self 换成一个够用的壳。"""
        guard = WriteGuard(limits=limits)
        for _ in range(used):
            guard.record("like")
        holder = NS(write_guard=guard, last_write_refusal="",
                    runtime=NS(write_actions_enabled=lambda: True))
        allowed = BiliHost._screen_write(holder, "like")
        return allowed, holder.last_write_refusal

    def test_zero_means_refused(self):
        allowed, reason = self.screen({"like": 0})
        self.assertFalse(allowed)
        self.assertIn("禁止", reason)

    def test_unset_limit_falls_back_to_the_default(self):
        # 不配就是默认 50，一次都没用过时该放行
        allowed, reason = self.screen({})
        self.assertTrue(allowed)
        self.assertEqual(reason, "")

    def test_default_limit_still_bites_when_reached(self):
        allowed, reason = self.screen({}, used=50)
        self.assertFalse(allowed)
        self.assertIn("50", reason)

    def test_zero_refuses_even_though_nothing_was_used(self):
        # 这一条正是修复前会失败的地方：0 是假值，跳过判定就放行了
        allowed, _ = self.screen({"like": 0}, used=0)
        self.assertFalse(allowed)


class DisabledWriteActionTests(unittest.IsolatedAsyncioTestCase):
    """全局写开关关闭时，后台/自动路径不能触达任何发送端。"""

    def setUp(self):
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory

        self.temporary = TemporaryDirectory(prefix="bili-write-disabled-")
        self.addCleanup(self.temporary.cleanup)
        self.now = datetime.now(timezone.utc)
        self.sent = []

    def runtime(self, **config):
        from astrbot_host.native_extensions.bili.runtime import BiliRuntime

        settings = {"enabled": True, "enabled_write_actions": False, **config}
        runtime = BiliRuntime(NS(), settings, self.temporary.name, None)

        from astrbot_host.native_extensions.bili.source.core.cookie_keeper import WriteGuard

        class Host:
            last_write_refusal = ""

            def __init__(inner_self):
                inner_self.runtime = runtime
                inner_self.write_guard = WriteGuard()

            def _screen_write(inner_self, kind):
                return BiliHost._screen_write(inner_self, kind)

            def _note_write_result(inner_self, kind, code):
                pass

            async def _send_comment(inner_self, aid, text):
                if not inner_self._screen_write("comment"):
                    return False
                self.sent.append(("comment", aid, text))
                return 9001

            async def _like_video(inner_self, aid):
                if not inner_self._screen_write("like"):
                    return False
                self.sent.append(("like", aid))
                return True

            async def _post_dynamic_text(inner_self, text):
                self.sent.append(("dynamic", text))
                return True

            async def _send_reply(inner_self, *args):
                self.sent.append(("comment_reply", args))
                return True

            async def _send_bili_private_message(inner_self, talker_id, text):
                self.sent.append(("private_reply", talker_id, text))
                return True

        runtime._host = Host()
        return runtime

    async def test_auto_dynamic_does_not_call_publication_sender(self):
        from astrbot_host.native_extensions.bili.runtime import _parse_dynamic_draft

        runtime = self.runtime(auto_dynamic_enabled=True)
        runtime.records().record(
            bvid="BV1xx411c7mD", title="title", author="UP", duration_seconds=60,
            local_day=self.now.date().isoformat(), source="proactive", note="note",
            watched_at=self.now, evaluation={"score": 8, "review": "review"})
        async def draft(*args, **kwargs):
            return _parse_dynamic_draft('{"decision":"post","text":"公开内容"}')

        runtime._dynamic_draft = draft

        await runtime.publish_dynamic(now=self.now)

        self.assertEqual(self.sent, [])

    async def test_auto_like_does_not_call_like_sender(self):
        runtime = self.runtime(auto_interact_enabled=True, auto_interact_actions=["like"])

        result = await runtime._interact_once(
            runtime.ensure_host(), "like", 123, {}, [])

        self.assertFalse(result)
        self.assertEqual(self.sent, [])

    async def test_auto_comment_does_not_call_comment_sender(self):
        from types import SimpleNamespace

        runtime = self.runtime(auto_comment_enabled=True)
        record = SimpleNamespace(comment="公开评论", bvid="BV1xx411c7mD", title="title")

        result = await runtime._comment_after_watch(
            record, {"oid": 123}, score=9, task_context=None)

        self.assertEqual(self.sent, [])

    async def test_comment_reply_does_not_call_reply_sender(self):
        from unittest.mock import AsyncMock, patch
        from astrbot_host.native_extensions.bili.reply_service import CommentReplies

        runtime = self.runtime(reply_comments_enabled=True)
        service = CommentReplies(runtime)
        item = {"oid": 123, "rpid": "456", "comment_type": 1,
                "kind": "reply", "mid": "789", "content": "hello"}
        runtime.records = lambda: NS(
            replied_keys=lambda: set(),
            replied_on=lambda day: [],
            mark_replied=lambda **kwargs: None)
        with patch.object(CommentReplies, "poll", new=AsyncMock(return_value=[item])), \
             patch.object(CommentReplies, "decide", new=AsyncMock(
                 return_value={"decision": "reply", "reply": "答复"})):
            result = await service.run_once()

        self.assertEqual(result["status"], "write_disabled")
        self.assertEqual(self.sent, [])

    async def test_private_reply_does_not_call_private_sender(self):
        from unittest.mock import AsyncMock, patch
        from astrbot_host.native_extensions.bili.private_service import PrivateMessages

        runtime = self.runtime(private_messages_enabled=True)
        service = PrivateMessages(runtime)
        item = {"talker_id": 123, "key": "msg-1", "seqno": 2,
                "sender": "456", "username": "friend", "content": "hello"}
        runtime.records = lambda: NS(
            private_cursors=lambda: {123: 1},
            replied_keys=lambda: set(),
            replied_on=lambda day: [],
            set_private_cursor=lambda *args: None,
            mark_replied=lambda **kwargs: None)
        with patch.object(PrivateMessages, "_self_uid", new=AsyncMock(return_value="999")), \
             patch.object(PrivateMessages, "sessions", new=AsyncMock(return_value=[
                 {"talker_id": 123, "session_type": 1, "max_seqno": 2, "name": "friend"}])), \
             patch.object(PrivateMessages, "messages", new=AsyncMock(return_value={
                 "messages": [{"msg_key": "msg-1", "msg_seqno": 2, "sender_uid": "456",
                               "msg_type": 1, "timestamp": int(self.now.timestamp()),
                               "content": '{"content":"hello"}'}]})), \
             patch.object(PrivateMessages, "decide", new=AsyncMock(
                 return_value={"decision": "reply", "reply": "答复"})):
            result = await service.run_once()

        self.assertEqual(result["status"], "write_disabled")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
