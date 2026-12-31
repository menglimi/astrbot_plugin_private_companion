"""VoceChat's webhook addresses the bot in a DM and the channel in a group."""

from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from tests import astrbot_data_root  # noqa: F401 - isolate the SDK before import
from astrbot.core.platform.astr_message_event import AstrMessageEvent
from astrbot.core.platform.astrbot_message import AstrBotMessage, MessageMember
from astrbot.core.platform.message_type import MessageType
from astrbot.core.platform.platform_metadata import PlatformMetadata
from astrbot_host.binding import event_identity
from companion_v2.adapters.astrbot.connections import NativeAccountConnections
from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.native import (
    event_native_client, event_session_id, native_client_connected, native_user_subject_id,
)
from companion_v2.execution.models import TaskError


def adapter(instance="vc-main"):
    meta = PlatformMetadata("vocechat", "VoceChat", instance)
    return NS(meta=lambda: meta, server_url="https://chat.example.org", default_bot_self_uid="2",
              _webhook_site=NS(_server=NS(is_serving=lambda: True)), send_by_session=AsyncMock())


def webhook(platform, *, group=False):
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE if group else MessageType.FRIEND_MESSAGE
    message.self_id = "2"
    message.sender = MessageMember("1", "用户")
    message.session_id = "1"
    message.group_id = "1" if group else ""
    message.message_id = "31"
    message.message = []
    message.raw_message = {"mid": 31, "from_uid": 1, "target": {"gid": 1} if group else {"uid": 2}}
    event = AstrMessageEvent("你好", message, platform.meta(), message.session_id)
    event.adapter = platform
    return event


class VoceChatTests(unittest.TestCase):
    def test_equal_user_and_channel_numbers_do_not_share_a_binding(self):
        platform = adapter()
        private = webhook(platform)
        group = webhook(platform, group=True)
        self.assertEqual(event_session_id(private), "1")
        self.assertEqual(event_identity(private), {
            "platform_id": "vc-main", "account_id": "vc-main", "participant_id": "1",
        })
        self.assertEqual(group_event_route(group).group_id, "1")
        self.assertNotEqual(private.unified_msg_origin, group.unified_msg_origin)
        self.assertIsNone(event_identity(group))
        self.assertEqual(event_identity(webhook(adapter("1")))["account_id"], "1")
        self.assertEqual(native_user_subject_id("vocechat", "1"), "generic-vocechat-user:1")

    def test_rejects_wrong_recipient_echo_and_changed_original(self):
        for change in ({"target": {"gid": 1}}, {"target": {"uid": 8}},
                       {"target": {"uid": 2, "gid": 1}}, {"target": {}},
                       {"from_uid": 3}, {"mid": None}, {"mid": 32}):
            with self.subTest(change=change):
                event = webhook(adapter())
                event.message_obj.raw_message.update(change)
                self.assertIsNone(event_identity(event))
        echo = webhook(adapter())
        echo.message_obj.raw_message["from_uid"] = 2
        echo.message_obj.sender.user_id = echo.session.session_id = echo.message_obj.session_id = "2"
        self.assertIsNone(event_identity(echo))
        event = webhook(adapter(), group=True)
        event.message_obj.raw_message["target"] = {"gid": 3}
        with self.assertRaises(ValueError):
            group_event_route(event)
        self.assertIsNone(event_native_client(adapter(), event))

    def test_reconnect_requires_the_same_server_and_bot(self):
        platform = adapter()
        account = NS(platform_id="vc-main", self_id="vc-main", bot_id="bot")
        context = NS(get_platform_inst=lambda _: platform)
        connections = NativeAccountConnections(context, [account])
        original = connections.acquire(account)
        platform._webhook_site._server = None
        self.assertFalse(native_client_connected(platform, "vc-main"))
        self.assertEqual(connections.refresh()[0]["state"], "waiting")
        platform = adapter()
        platform.server_url += "/"
        self.assertIs(connections.acquire(account).client, platform)
        with self.assertRaises(TaskError):
            connections.assert_current(original)
        platform.default_bot_self_uid = "9"
        self.assertEqual(connections.refresh()[0]["reason_code"], "host_account_changed")
        platform = adapter()
        platform.server_url = "https://other.example.org"
        self.assertEqual(connections.refresh()[0]["reason_code"], "host_account_changed")
