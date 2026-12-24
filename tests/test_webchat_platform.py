"""First-class AstrBot built-in WebChat (ChatUI) support with zero non-WebChat regression."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests import astrbot_data_root  # noqa: F401 - isolate the SDK before import
try:
    from astrbot.core.message.components import Face, Plain
    from astrbot.core.message.message_event_result import MessageChain
    from astrbot.core.platform.message_type import MessageType
    from astrbot_host.core_reply import prepare_core_reply_event, restore_core_reply_event
    from astrbot_host.core_reply_media_delivery import native_wire_message
    from astrbot_host.core_reply_tools import inject_core_reply_tools
    from astrbot_host.multi_controller import AstrBotMultiController
    from astrbot_host.setup_api import SetupWebAPI
    from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
    HAS_ASTRBOT_SDK = True
except ModuleNotFoundError:
    Face = Plain = MessageChain = MessageType = None
    prepare_core_reply_event = restore_core_reply_event = native_wire_message = None
    inject_core_reply_tools = AstrBotMultiController = SetupWebAPI = AstrBotPlatformSender = None
    HAS_ASTRBOT_SDK = False

from astrbot_host.binding import event_identity
from astrbot_host.binding_store import PendingBinding, write_binding
from astrbot_host.display_names import configured_platform_families, event_person_names
from companion_v2.adapters.astrbot.connections import NativeAccountConnections
from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.native import (
    HostAccount,
    event_account_id,
    event_native_client,
    event_session_id,
    native_client_connected,
    native_user_subject_id,
    platform_client_matches,
    safe_platform_client,
    supported_platform_name,
)
from companion_v2.adapters.astrbot.presence import (
    OneBotPresencePort,
    TelegramPresencePort,
    UnsupportedPresencePort,
    native_presence_port,
)
from companion_v2.adapters.astrbot.staging import NativeAdapterTypes
from companion_v2.adapters.astrbot.webchat import (
    event_session,
    is_webchat_session_for,
    parse_webchat_session,
    webchat_adapter_alive,
)
from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.clock import DeterministicClock
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from tests.native_adapter_support import FakeEvent, FakeProvider, FakeReverseApi
from tests.test_management_access import NOW

if HAS_ASTRBOT_SDK:
    from tests.multi_host_support import MultiNativeContext, multi_config
else:
    MultiNativeContext = multi_config = None


USER = "小白金"
CID_1 = "conv-webchat-001"
CID_2 = "conv-webchat-002"
SESSION_1 = f"webchat!{USER}!{CID_1}"
SESSION_2 = f"webchat!{USER}!{CID_2}"


class FakeWebChatPlatform:
    """Minimal mirror of AstrBot's built-in WebChatAdapter (get_client() -> None)."""

    def __init__(self, platform_id: str = "webchat", *, status: str = "RUNNING"):
        self._meta = NS(
            name="webchat",
            id=platform_id,
            description="webchat",
            support_proactive_message=True,
        )
        self._shutdown_event = asyncio.Event()
        self.status = NS(name=status, value=status.lower())
        self.sent = []

    def meta(self):
        return self._meta

    def get_client(self):
        return None

    async def send_by_session(self, session, message_chain):
        self.sent.append((session, message_chain))

    async def terminate(self):
        self._shutdown_event.set()
        self.status = NS(name="STOPPED", value="stopped")


class FakeWebChatEvent(FakeEvent):
    """Minimal mirror of AstrBot's WebChatMessageEvent."""

    def __init__(
        self,
        *,
        platform_id: str = "webchat",
        username: str = USER,
        cid: str = CID_1,
        text: str = "你好呀",
        message_id: str = "wc-msg-1",
        session_id: str | None = None,
        umo: str | None = None,
        nickname: str | None = None,
        message_type=None,
        group_id: str = "",
        created_at: float | None = None,
    ):
        resolved_type = (
            message_type if message_type is not None
            else (MessageType.FRIEND_MESSAGE if MessageType is not None else NS(value="FriendMessage"))
        )
        resolved_session = session_id if session_id is not None else f"webchat!{username}!{cid}"
        kind_value = resolved_type.value
        plain_part = Plain(text=text) if Plain is not None else NS(type=NS(value="Plain"), text=text)
        self.platform_meta = NS(name="webchat", id=platform_id)
        self.message_obj = NS(
            type=resolved_type,
            self_id="webchat",
            sender=NS(user_id=username, nickname=nickname if nickname is not None else username),
            session_id=resolved_session,
            message_id=message_id,
            message=[plain_part],
            message_str=text,
            group_id=group_id,
            raw_message=(username, cid, {"message_id": message_id, "message": [{"type": "plain", "text": text}]}),
        )
        self.session = NS(
            platform_id=platform_id,
            platform_name=platform_id,
            message_type=resolved_type,
            session_id=resolved_session,
        )
        self.unified_msg_origin = umo if umo is not None else f"{platform_id}:{kind_value}:{resolved_session}"
        self.message_str = text
        self.text = text
        self.created_at = NOW.timestamp() if created_at is None else created_at
        self._extras = {}

    def get_platform_name(self):
        return "webchat"

    def get_extra(self, key=None, default=None):
        if key is None:
            return dict(self._extras)
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class WebChatHelperAndContractTests(unittest.IsolatedAsyncioTestCase):
    def test_parse_and_ownership_helpers(self):
        self.assertEqual(parse_webchat_session(SESSION_1), (USER, CID_1))
        self.assertEqual(parse_webchat_session("webchat!alice!550e8400-e29b-41d4-a716-446655440000"),
                         ("alice", "550e8400-e29b-41d4-a716-446655440000"))
        for bad in ("", None, 123, USER, "webchat!", f"webchat!{USER}!", "webchat!!cid",
                    "other!alice!cid", "webchat!alice!cid:bad", "webchat!alice!bad space"):
            self.assertIsNone(parse_webchat_session(bad), bad)

        self.assertTrue(is_webchat_session_for(SESSION_1, USER))
        self.assertTrue(is_webchat_session_for(SESSION_2, USER))
        self.assertFalse(is_webchat_session_for(SESSION_1, "小红"))
        self.assertFalse(is_webchat_session_for(USER, USER))
        self.assertFalse(is_webchat_session_for(f"webchat!{USER}!", USER))

    def test_event_session_validation_and_spoof_rejection(self):
        valid = FakeWebChatEvent()
        self.assertEqual(event_session(valid), SESSION_1)
        self.assertEqual(event_session_id(valid), SESSION_1)

        spoofed_owner = FakeWebChatEvent(username=USER, session_id="webchat!小红!cid-1")
        with self.assertRaises(ValueError):
            event_session(spoofed_owner)

        bad_umo = FakeWebChatEvent(umo=f"webchat:FriendMessage:{USER}")
        with self.assertRaises(ValueError):
            event_session(bad_umo)

        group_type = MessageType.GROUP_MESSAGE if MessageType is not None else NS(value="GroupMessage")
        group_like = FakeWebChatEvent(message_type=group_type, group_id="g1")
        with self.assertRaises(ValueError):
            event_session(group_like)

        self_sender = FakeWebChatEvent(username="webchat")
        with self.assertRaises(ValueError):
            event_session(self_sender)

    def test_adapter_contract_client_sentinel_and_connections(self):
        self.assertTrue(supported_platform_name("webchat"))
        event = FakeWebChatEvent()
        self.assertEqual(event_account_id(event), "webchat")
        self.assertEqual(native_user_subject_id("webchat", USER), f"webchat-user:{USER}")
        self.assertEqual(
            event_identity(event),
            {"platform_id": "webchat", "account_id": "webchat", "participant_id": USER},
        )
        self.assertIsNone(event_identity(FakeWebChatEvent(username=USER, session_id="webchat!小红!cid-1")))

        platform = FakeWebChatPlatform()
        self.assertIsNone(platform.get_client())
        client, has_getter = safe_platform_client(platform)
        self.assertIs(client, platform)
        self.assertTrue(has_getter)
        self.assertIs(event_native_client(platform, event), platform)
        self.assertTrue(platform_client_matches(platform, platform))
        self.assertFalse(platform_client_matches(platform, FakeWebChatPlatform()))
        self.assertTrue(webchat_adapter_alive(platform))
        self.assertTrue(native_client_connected(platform, "webchat", platform))
        self.assertFalse(native_client_connected(platform, "other-id", platform))
        self.assertFalse(native_client_connected(platform, "webchat", object()))

        # NativeAccountConnections marks webchat online with zero host_platform_changed
        # and survives clean adapter replacement (reload) without identity errors.
        account = HostAccount("webchat", "webchat", "bot-webchat")
        active = {"webchat": platform}
        ctx = NS(get_platform_inst=lambda pid: active.get(pid))
        connections = NativeAccountConnections(ctx, (account,), now=lambda: NOW)
        status = connections.statuses()[0]
        self.assertEqual((status["state"], status["reason_code"]), ("online", ""))
        self.assertIn("webchat", connections.online_platforms())
        lease = connections.acquire(account)
        self.assertIs(lease.platform, platform)
        self.assertIs(lease.client, platform)

        reloaded = FakeWebChatPlatform()
        active["webchat"] = reloaded
        connections.refresh()
        status = connections.statuses()[0]
        self.assertEqual((status["state"], status["reason_code"]), ("online", ""))
        self.assertIs(connections.acquire(account).platform, reloaded)

        # Shutdown / STOPPED / ERROR transitions mark adapter offline cleanly.
        reloaded._shutdown_event.set()
        self.assertFalse(webchat_adapter_alive(reloaded))
        self.assertFalse(native_client_connected(reloaded, "webchat", reloaded))
        connections.refresh()
        self.assertEqual(connections.statuses()[0]["reason_code"], "host_account_offline")

        errored = FakeWebChatPlatform(status="ERROR")
        self.assertFalse(webchat_adapter_alive(errored))
        stopped = FakeWebChatPlatform(status="STOPPED")
        self.assertFalse(webchat_adapter_alive(stopped))

    def test_group_route_excludes_webchat(self):
        group_type = MessageType.GROUP_MESSAGE if MessageType is not None else NS(value="GroupMessage")
        group_event = FakeWebChatEvent(message_type=group_type, group_id="g1")
        with self.assertRaises(TaskError) as caught:
            group_event_route(group_event)
        self.assertEqual(caught.exception.code, "host_route_mismatch")

    @unittest.skipUnless(HAS_ASTRBOT_SDK, "requires AstrBot SDK")
    async def test_platform_sender_session_and_face_degradation(self):
        sender = AstrBotPlatformSender(NS(), binding="b", version="4.29.0", reverse_api_type=FakeReverseApi,
                                       authorize=lambda: True)
        wc_scope = ScopeRef("inst", "webchat", ScopeKind.PRIVATE, USER, "bot-wc", "webchat", "cid", SESSION_1)
        wc_session = sender._session(wc_scope, platform_name="webchat")
        self.assertEqual(wc_session.session_id, SESSION_1)

        # Non-WebChat (QQ Official / OneBot) behavior stays byte-identical.
        qq_scope = ScopeRef("inst", "qq-main", ScopeKind.PRIVATE, "200", "bot-a", "100", "cid", "200")
        self.assertEqual(sender._session(qq_scope, platform_name="qq_official").session_id, "200")

        plan = NS(components=(NS(kind="text", value="晚安"), NS(kind="face", value="14")))
        wc_parts = AstrBotPlatformSender._chain(plan, platform_name="webchat").chain
        self.assertEqual([type(p) for p in wc_parts], [Plain, Plain])
        self.assertEqual(wc_parts[1].text, "[QQ表情 14]")

        qq_parts = AstrBotPlatformSender._chain(plan, platform_name="qq_official").chain
        self.assertIsInstance(qq_parts[1], Face)
        self.assertEqual(qq_parts[1].id, 14)

        rendered = await native_wire_message(FakeWebChatEvent(), MessageChain(chain=[Plain(text="晚安"), Face(id=14)]))
        self.assertEqual([type(p) for p in rendered.chain], [Plain, Plain])
        self.assertEqual(rendered.chain[1].text, "[QQ表情 14]")

    async def test_presence_port_no_crash_for_webchat_and_preserves_qq_and_telegram(self):
        wc_bridge = NS(platform_name=lambda _scope: "webchat")
        wc_scope = ScopeRef("inst", "webchat", ScopeKind.PRIVATE, USER, "bot-wc", "webchat", "cid", SESSION_1)
        wc_port = native_presence_port(wc_bridge, wc_scope, reverse_api_type=FakeReverseApi,
                                       authorize=lambda: True, now=lambda: NOW)
        self.assertIsInstance(wc_port, UnsupportedPresencePort)
        ctx = NS(scope=wc_scope)
        self.assertEqual(await wc_port.typing(ctx), {"state": "not_started", "code": "presence_unsupported"})
        self.assertEqual(await wc_port.custom_status(ctx, "开心"), {"state": "not_started", "code": "presence_unsupported"})
        self.assertEqual(await wc_port.online_status(ctx, "online"), {"state": "not_started", "code": "presence_unsupported"})

        qq_port = native_presence_port(NS(platform_name=lambda _s: "aiocqhttp"), wc_scope,
                                       reverse_api_type=FakeReverseApi, authorize=lambda: True, now=lambda: NOW)
        self.assertIsInstance(qq_port, OneBotPresencePort)
        tg_port = native_presence_port(NS(platform_name=lambda _s: "telegram"), wc_scope,
                                       reverse_api_type=FakeReverseApi, authorize=lambda: True, now=lambda: NOW)
        self.assertIsInstance(tg_port, TelegramPresencePort)

    def test_display_names_and_offline_family_fallback(self):
        event = FakeWebChatEvent(username="alice_id", nickname="爱丽丝")
        self.assertEqual(event_person_names(event), ("爱丽丝", ""))
        same_name_event = FakeWebChatEvent(username=USER, nickname=USER)
        self.assertEqual(event_person_names(same_name_event), ("", ""))

        empty_ctx = NS(get_config=lambda: {"platform": []})
        self.assertEqual(configured_platform_families(empty_ctx).get("webchat"), "webchat")


@unittest.skipUnless(HAS_ASTRBOT_SDK, "requires AstrBot SDK")
class WebChatHostIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix="companion-webchat-host-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = DeterministicClock.at(NOW)
        self.native = MultiNativeContext()
        self.webchat = FakeWebChatPlatform("webchat")
        self.native.platforms["webchat"] = self.webchat
        self.native.selections["webchat"] = "original"
        self.native.conversations["webchat"] = "wc-conv-1"
        self.native.get_all_providers = lambda: [self.native.provider]
        self.native.provider.meta = lambda: NS(id="native-model", name="Fixture model")
        self.window_personas = {
            f"webchat:FriendMessage:{SESSION_1}": "original",
            f"webchat:FriendMessage:{SESSION_2}": "original",
            "qq-main:FriendMessage:200": "original",
        }

        async def session_persona_override(umo):
            return self.window_personas.get(umo)

        self.types = NativeAdapterTypes(
            "4.29.4",
            FakeEvent,
            FakeProvider,
            NS,
            NS,
            FakeReverseApi,
            session_persona_override_lookup=session_persona_override,
        )

    def make_controller(self, config):
        controller = AstrBotMultiController(
            self.native,
            config,
            self.root,
            native_types=self.types,
            now=self.clock.now,
        )

        def save(candidate):
            config.clear()
            config.update(candidate)
            controller.refresh_settings()

        controller.save_plugin_config = save
        self.addAsyncCleanup(controller.terminate)
        return controller

    async def test_bind_confirm_step3_profile_multichat_and_zero_qq_regression(self):
        config = multi_config(
            targets=[
                dict(target_id="qq-target", platform_id="qq-main", account_id="100", bot_id="bot-a", participant_id="200"),
            ],
            personas=[
                dict(bot_id="bot-a", persona_id="original", role_id="role-a"),
            ],
        )
        controller = self.make_controller(config)

        # 1. Step 1 binding command in built-in WebChat by Chinese username 小白金.
        bind_event = FakeWebChatEvent(text="我会永远陪着你", cid=CID_1)
        bound = await controller.receive_binding(bind_event)
        self.assertTrue(bound["handled"] and bound["ok"], bound)
        self.assertEqual(bound["binding"]["platform_id"], "webchat")
        self.assertEqual(bound["binding"]["account_id"], "webchat")
        self.assertEqual(bound["binding"]["participant_id"], USER)
        self.assertEqual(
            controller.session_topology.route(f"webchat:FriendMessage:{SESSION_1}"),
            ("webchat", "private", USER),
        )
        self.assertEqual(
            controller.session_topology.private_session_id("webchat", "webchat", USER),
            SESSION_1,
        )

        # Confirm binding via SetupWebAPI & start runtime.
        api = SetupWebAPI(controller)
        req_empty = NS(username="administrator", query={}, body=AsyncMock(return_value=b""))
        req_post_empty = NS(username="administrator", query={}, body=AsyncMock(return_value=b"{}"))
        with patch("astrbot_host.setup_api.request", req_post_empty):
            confirmed = await api.confirm_binding()
        self.assertEqual(confirmed["status"], "ok", confirmed)

        initialized = await controller.initialize_profile()
        self.assertTrue(initialized.is_success, initialized.failure)
        started = await controller.start()
        self.assertTrue(started.is_success, started.failure)
        await controller.session.account_recovery.refresh(wait=True)

        # 2. Step 3 (/setup/profile) succeeds end-to-end with zero host_platform_changed!
        with patch("astrbot_host.setup_api.request", req_empty):
            profile_resp = await api.profile()
        self.assertEqual(profile_resp["status"], "ok", profile_resp)
        self.assertIn("role_profile", profile_resp["data"])
        self.assertIn("relationship_profile", profile_resp["data"])
        self.assertFalse(profile_resp["data"].get("read_only", False))

        # 3. Core reply turn 1 on cid-1: POKE_SPEC is hidden on webchat, still present on aiocqhttp!
        turn1 = FakeWebChatEvent(text="今天开心吗", cid=CID_1, message_id="wc-turn-1")
        prepared1 = require(await controller.prepare_core_reply(turn1))
        scope1 = prepared1["context"].scope
        self.assertEqual(scope1.session_id, SESSION_1)
        self.assertEqual(prepared1["context"].actor.subject.subject_id, f"webchat-user:{USER}")
        prepare_core_reply_event(turn1, prepared1,
                                 authorize=lambda value: controller.authorize_core_reply(turn1, value))
        self.addCleanup(restore_core_reply_event, turn1)
        wc_request = NS(func_tool=None, system_prompt="原人格")
        inject_core_reply_tools(turn1, wc_request, application=controller.session.application)
        wc_tool_names = {tool.name for tool in (wc_request.func_tool.tools if wc_request.func_tool else ())}
        self.assertNotIn("interaction_poke", wc_tool_names)
        self.assertNotIn("interaction.poke", wc_tool_names)

        # Verify QQ (aiocqhttp) target in the SAME host is 100% untouched!
        qq_event = FakeEvent(NS(platform=self.native.platforms["qq-main"]), event_id="qq-turn-1",
                             sender="200", login="100", text="在吗")
        qq_event.created_at = self.clock.now().timestamp()
        qq_prepared = require(await controller.prepare_core_reply(qq_event))
        self.assertEqual(qq_prepared["context"].scope.session_id, "200")
        self.assertEqual(qq_prepared["context"].actor.subject.subject_id, "onebot-user:200")
        prepare_core_reply_event(qq_event, qq_prepared,
                                 authorize=lambda value: controller.authorize_core_reply(qq_event, value))
        self.addCleanup(restore_core_reply_event, qq_event)
        qq_request = NS(func_tool=None, system_prompt="原人格")
        inject_core_reply_tools(qq_event, qq_request, application=controller.session.application)
        qq_tool_names = {tool.name for tool in (qq_request.func_tool.tools if qq_request.func_tool else ())}
        self.assertTrue(any("poke" in name for name in qq_tool_names), qq_tool_names)

        # 4. Multi-chat (+ New Chat): user starts cid-2 while keeping same username 小白金.
        self.clock.advance(timedelta(seconds=10))
        turn2 = FakeWebChatEvent(text="新开一个话题", cid=CID_2, message_id="wc-turn-2",
                                 created_at=self.clock.now().timestamp())
        prepared2 = require(await controller.prepare_core_reply(turn2))
        scope2 = prepared2["context"].scope
        self.assertEqual(scope2.session_id, SESSION_2)
        self.assertEqual(
            controller.session_topology.private_session_id("webchat", "webchat", USER),
            SESSION_2,
        )
        # Active cid-2 verifies cleanly; base NativePrivateBridge.verify_role accepts
        # owned cid-1 via prefix ownership check even after active session moved to cid-2,
        # while MultiAuthority fencing catches superseded role_binding revisions and
        # spoofed sessions owned by another user are rejected with host_route_changed.
        from companion_v2.adapters.astrbot.native import NativePrivateBridge
        bridge = controller.session.bridge
        prompt2 = await bridge.verify_role(scope2, prepared2["context"].role_binding)
        self.assertIsInstance(prompt2, str)
        prompt1 = await NativePrivateBridge.verify_role(bridge, scope1, prepared1["context"].role_binding)
        self.assertIsInstance(prompt1, str)
        with self.assertRaises(TaskError) as fenced:
            await bridge.verify_role(scope1, prepared1["context"].role_binding)
        self.assertEqual(fenced.exception.code, "role_binding_changed")
        spoofed_scope = ScopeRef(
            scope1.installation_id, "webchat", ScopeKind.PRIVATE, USER,
            scope1.bot_id, "webchat", scope1.conversation_id, "webchat!小红!cid-evil",
        )
        with self.assertRaises(TaskError) as caught:
            bridge.platform(spoofed_scope)
        self.assertEqual(caught.exception.code, "host_route_changed")

    async def test_existing_binding_discovers_webchat_session_from_native_db(self):
        """Upgrade path for users who already saved binding.json on WebChat before this fix."""
        config = multi_config(
            targets=[
                dict(target_id="wc-target", platform_id="webchat", account_id="webchat",
                     bot_id="bot-wc", participant_id=USER),
            ],
            personas=[
                dict(bot_id="bot-wc", persona_id="original", role_id="role-wc"),
            ],
        )
        self.native.conversation_manager.session_conversations = {
            f"webchat:FriendMessage:{SESSION_1}": "wc-conv-1",
        }
        controller = self.make_controller(config)
        write_binding(
            controller.binding_root,
            PendingBinding("webchat", "webchat", USER, "original", confirmed=True),
        )
        # Without any prior session_directory.json observation, private_session_id resolves
        # the real WebChat session directly from AstrBot's native conversation store.
        self.assertEqual(
            controller.session_topology.private_session_id("webchat", "webchat", USER),
            SESSION_1,
        )
        initialized = await controller.initialize_profile()
        self.assertTrue(initialized.is_success, initialized.failure)
        started = await controller.start()
        self.assertTrue(started.is_success, started.failure)
        api = SetupWebAPI(controller)
        req_empty = NS(username="administrator", query={}, body=AsyncMock(return_value=b""))
        with patch("astrbot_host.setup_api.request", req_empty):
            profile_resp = await api.profile()
        self.assertEqual(profile_resp["status"], "ok", profile_resp)


if __name__ == "__main__":
    unittest.main()
