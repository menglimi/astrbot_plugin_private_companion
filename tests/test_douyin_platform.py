"""Douyin (`douyin`) uses its own account, subject namespace, and QQ Face degradation."""

from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate the SDK before import
from astrbot_host.binding import event_identity
from companion_v2.adapters.astrbot.native import (
    event_account_id,
    event_native_client,
    native_client_connected,
    native_user_subject_id,
    platform_client_matches,
    supported_platform_name,
)

try:
    from astrbot.core.message.components import Face, Plain
    from astrbot.core.message.message_event_result import MessageChain
    from astrbot_host.core_reply_media_delivery import native_wire_message
    from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
except ModuleNotFoundError:  # SDK-less contract test environments skip AstrBot wire checks.
    Face = Plain = MessageChain = native_wire_message = AstrBotPlatformSender = None


class FakeDouyinClient:
    def __init__(self, *, shutting_down=False, closed=False):
        self.is_shutting_down = shutting_down
        self._closed = closed

    def is_closed(self):
        return self._closed


def douyin_platform(*, platform_id="douyin-main", client=None):
    meta = NS(name="douyin", id=platform_id)
    return NS(meta=lambda: meta, get_client=lambda: client)


def douyin_event(*, platform_id="douyin-main", message_type="FriendMessage",
                 sender="MS4wLjABAAAA_synthetic_user_01", bot=None):
    meta = NS(name="douyin", id=platform_id)
    message = NS(type=NS(value=message_type), self_id="douyin_bot_synthetic",
                 sender=NS(user_id=sender), group_id="")
    return NS(platform_meta=meta, message_obj=message, bot=bot,
              get_platform_name=lambda: "douyin",
              unified_msg_origin=f"{platform_id}:{message_type}:{sender}")


class DouyinPlatformTests(unittest.TestCase):
    def test_douyin_is_in_the_supported_platform_set(self):
        self.assertTrue(supported_platform_name("douyin"))

    def test_instance_id_is_the_stable_account_key(self):
        self.assertEqual(event_account_id(douyin_event()), "douyin-main")

    def test_douyin_subjects_use_their_own_namespace(self):
        self.assertEqual(
            native_user_subject_id("douyin", "MS4wLjABAAAA_synthetic_user_01"),
            "douyin-user:MS4wLjABAAAA_synthetic_user_01",
        )
        self.assertEqual(native_user_subject_id("douyin", "100001"), "douyin-user:100001")

    def test_binding_identity_keeps_the_instance_and_sender(self):
        self.assertEqual(
            event_identity(douyin_event()),
            {
                "platform_id": "douyin-main",
                "account_id": "douyin-main",
                "participant_id": "MS4wLjABAAAA_synthetic_user_01",
            },
        )

    def test_native_client_matching_and_liveness(self):
        client = FakeDouyinClient()
        platform = douyin_platform(client=client)
        event = douyin_event(bot=client)

        self.assertIs(event_native_client(platform, event), client)
        self.assertTrue(platform_client_matches(platform, client))
        self.assertFalse(platform_client_matches(platform, FakeDouyinClient()))
        self.assertFalse(platform_client_matches(platform, None))
        self.assertTrue(native_client_connected(platform, "douyin-main", client))

        shutting_down = FakeDouyinClient(shutting_down=True)
        self.assertFalse(native_client_connected(
            douyin_platform(client=shutting_down), "douyin-main", shutting_down
        ))
        closed = FakeDouyinClient(closed=True)
        self.assertFalse(native_client_connected(
            douyin_platform(client=closed), "douyin-main", closed
        ))
        self.assertFalse(native_client_connected(
            douyin_platform(client=None), "douyin-main"
        ))


@unittest.skipIf(AstrBotPlatformSender is None, "requires AstrBot SDK")
class DouyinWireDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def test_platform_sender_degrades_qq_face_to_text(self):
        plan = NS(components=(NS(kind="text", value="晚安"), NS(kind="face", value="14")))
        parts = AstrBotPlatformSender._chain(plan, platform_name="douyin").chain
        self.assertEqual(len(parts), 2)
        self.assertIsInstance(parts[0], Plain)
        self.assertEqual(parts[0].text, "晚安")
        self.assertIsInstance(parts[1], Plain)
        self.assertEqual(parts[1].text, "[QQ表情 14]")

        qq_parts = AstrBotPlatformSender._chain(plan, platform_name="qq_official").chain
        self.assertIsInstance(qq_parts[1], Face)
        self.assertEqual(qq_parts[1].id, 14)

    async def test_core_reply_native_wire_degrades_qq_face_to_text(self):
        event = douyin_event()
        message = MessageChain(chain=[Plain(text="晚安"), Face(id=14)])
        rendered = await native_wire_message(event, message)
        self.assertEqual(len(rendered.chain), 2)
        self.assertIsInstance(rendered.chain[0], Plain)
        self.assertEqual(rendered.chain[0].text, "晚安")
        self.assertIsInstance(rendered.chain[1], Plain)
        self.assertEqual(rendered.chain[1].text, "[QQ表情 14]")

        plain_only = MessageChain(chain=[Plain(text="晚安")])
        self.assertIs(await native_wire_message(event, plain_only), plain_only)


if __name__ == "__main__":
    unittest.main()
