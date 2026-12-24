import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from astrbot_host.calendar_command import (
    CalendarConfirmation,
    calendar_error_text,
    calendar_result_text,
    parse_calendar_command,
)


class CalendarCommandTests(unittest.TestCase):
    def test_recognizes_only_complete_supported_private_command_text(self):
        for text, refresh in (
            ("生成日程", False),
            ("陪伴 生成日程", False),
            ("/陪伴 生成日程", False),
            ("刷新日程", True),
            ("重新生成日程", True),
            ("生成周日程", False),
            ("刷新周日程", True),
            ("重新生成周日程", True),
            ("陪伴 待接受约定", False),
        ):
            with self.subTest(text=text):
                command = parse_calendar_command(text)
                self.assertIsNotNone(command)
                self.assertEqual((command.mode, command.refresh),
                                 (("pending" if "待接受" in text else "horizon" if "周" in text else "daily"),
                                  refresh))

        for text in ("帮我生成日程", "生成日程谢谢", "生成日程 明天", "/生成日程 now", ""):
            with self.subTest(text=text):
                self.assertIsNone(parse_calendar_command(text))

    def test_commitment_confirmation_names_the_record_and_revision(self):
        self.assertEqual(parse_calendar_command("/陪伴 接受约定 movie-plan 2"),
                         CalendarConfirmation("movie-plan", 2))
        for text in ("接受约定", "接受约定 movie-plan", "接受约定 movie-plan 0", "我想接受约定 movie-plan 2"):
            with self.subTest(text=text):
                self.assertIsNone(parse_calendar_command(text))

    def test_pending_commitments_list_keeps_the_exact_confirmation_command(self):
        from astrbot_host.calendar_command import pending_commitments_text

        text = pending_commitments_text(({
            "id": "music-after-work",
            "revision": 2,
            "title": "一起听歌",
            "next_start": "2026-12-24T20:00:00+08:00",
        },))
        self.assertIn("一起听歌", text)
        self.assertIn("12-24 20:00", text)
        self.assertIn("/陪伴 接受约定 music-after-work 2", text)
        self.assertEqual(pending_commitments_text(()), "目前没有待接受的未来约定。")

    def test_reply_reports_committed_result_or_replay(self):
        self.assertEqual(calendar_result_text({"state": "succeeded", "saved": 3, "replaced": 2}),
                         "今天的日程已生成，共写入 3 项。已替换 2 项旧的自动日程。")
        self.assertEqual(calendar_result_text({"state": "succeeded", "mode": "horizon", "saved": 4}),
                         "未来日程已生成，共写入 4 项。")
        self.assertIn("没有重复写入", calendar_result_text({"state": "already_attempted"}))

    def test_calendar_and_automatic_planning_switches_have_distinct_guidance(self):
        self.assertIn("角色日程总开关", calendar_error_text("calendar_disabled"))
        self.assertIn("自动规划已关闭", calendar_error_text("planning_disabled"))
        self.assertNotIn("此会话", calendar_error_text("calendar_disabled"))


class CalendarCommandDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_pending_commitments_command_uses_authenticated_private_route(self):
        from astrbot_host.calendar_command import receive_calendar_command

        event = SimpleNamespace(unified_msg_origin="qq:FriendMessage:200", text="陪伴 待接受约定")
        route = SimpleNamespace(login="100", peer="200")
        session = SimpleNamespace(pending_calendar_commitments=AsyncMock(return_value=(
            {"id": "movie-plan", "revision": 3, "title": "一起去看电影",
             "next_start": "2026-12-26T19:00:00+08:00"},
        )))
        with (patch("astrbot_host.calendar_command.authenticate_notice_route", return_value=route),
              patch("astrbot_host.calendar_command.send_private_notice", new_callable=AsyncMock,
                    return_value={"state": "delivered"}) as send):
            result = await receive_calendar_command(SimpleNamespace(), event, session, target="selected")
        self.assertTrue(result.is_success)
        session.pending_calendar_commitments.assert_awaited_once_with(event, "selected")
        self.assertIn("/陪伴 接受约定 movie-plan 3", send.await_args.kwargs["text"])
    async def test_only_authenticated_private_command_can_accept(self):
        from astrbot_host.calendar_command import receive_calendar_command

        event = SimpleNamespace(unified_msg_origin="qq:FriendMessage:200", text="陪伴 接受约定 movie-plan 2")
        route = SimpleNamespace(login="100", peer="200")
        session = SimpleNamespace(accept_calendar_commitment=AsyncMock())
        with (patch("astrbot_host.calendar_command.authenticate_notice_route", return_value=route) as auth,
              patch("astrbot_host.calendar_command.send_private_notice", new_callable=AsyncMock,
                    return_value={"state": "delivered"}) as send):
            result = await receive_calendar_command(SimpleNamespace(), event, session, target="selected")
            self.assertTrue(result.is_success)
            session.accept_calendar_commitment.assert_awaited_once_with(
                event, "selected", identifier="movie-plan", expected_revision=2)
            self.assertEqual(send.await_args.kwargs["text"], "已接受约定。")

            auth.return_value = None
            denied = await receive_calendar_command(SimpleNamespace(), event, session, target="selected")
            self.assertEqual(denied.failure.code, "host_calendar_command_route")
            event.unified_msg_origin = "qq:GroupMessage:300"
            self.assertIsNone(await receive_calendar_command(SimpleNamespace(), event, session))
            self.assertEqual(session.accept_calendar_commitment.await_count, 1)

    async def test_private_command_runs_planner_and_group_text_is_left_alone(self):
        from astrbot_host.calendar_command import receive_calendar_command

        event = SimpleNamespace(unified_msg_origin="qq:FriendMessage:200", text="刷新日程")
        route = SimpleNamespace(login="100", peer="200")
        session = SimpleNamespace(plan_calendar=AsyncMock(return_value={"state": "succeeded", "saved": 2,
                                                                          "replaced": 1, "rejected": []}))
        with (patch("astrbot_host.calendar_command.authenticate_notice_route", return_value=route),
              patch("astrbot_host.calendar_command.send_private_notice", new_callable=AsyncMock,
                    return_value={"state": "delivered"}) as send):
            result = await receive_calendar_command(SimpleNamespace(), event, session)

        self.assertTrue(result.is_success)
        session.plan_calendar.assert_awaited_once_with(event, mode="daily", refresh=True)
        self.assertEqual(send.await_args.kwargs["text"],
                         "今天的日程已生成，共写入 2 项。已替换 1 项旧的自动日程。")

        group = SimpleNamespace(unified_msg_origin="qq:GroupMessage:300_200", text="生成日程")
        self.assertIsNone(await receive_calendar_command(SimpleNamespace(), group, session))
        session.plan_calendar.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
