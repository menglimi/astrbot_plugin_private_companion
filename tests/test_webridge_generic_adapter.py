"""Regression tests for generic non-OneBot private adapters (webridge, etc.) and throttled skips."""

from __future__ import annotations

import ast
import logging
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from tests import astrbot_data_root  # noqa: F401
from astrbot_host.binding import event_identity
from astrbot_host.display_names import event_person_names
from astrbot_host.session_topology import _warn_unsupported_platform_throttled, _unsupported_platform_warn_state
from companion_v2.adapters.astrbot.connections import NativeAccountConnections
from companion_v2.adapters.astrbot.native import (
    event_account_id,
    event_native_client,
    native_client_connected,
    native_user_subject_id,
    platform_client_matches,
    safe_platform_client,
    supported_platform_name,
)


ROOT = Path(__file__).resolve().parents[1]


class _BasePlatformStub:
    """Mimics AstrBot's abstract Platform.get_client() empty stub."""

    def get_client(self):
        """获取平台的客户端对象。"""


_BasePlatformStub.get_client.__qualname__ = "Platform.get_client"


class _FakeWebridgePlatform(_BasePlatformStub):
    def __init__(self, platform_id="webridge-000000000001", *, name="webridge", stopped=False):
        self._meta = NS(name=name, id=platform_id)
        self.stopped = stopped
        self._terminating = False
        self.is_shutting_down = False
        self.sent = []

    def meta(self):
        return self._meta

    async def send_by_session(self, session, chain):
        self.sent.append((session, chain))


def _webridge_event(
    *,
    platform_id="webridge-000000000001",
    platform_name="webridge",
    sender="wxid_demo000000001",
    nickname="微信好友A",
    self_id="wxid_bot_01",
    message_type="FriendMessage",
):
    meta = NS(name=platform_name, id=platform_id)
    message = NS(
        type=NS(value=message_type),
        self_id=self_id,
        sender=NS(user_id=sender, nickname=nickname),
        group_id="",
        raw_message=None,
    )
    session = NS(
        platform_id=platform_id,
        platform_name=platform_id,
        session_id=sender,
        message_type=NS(value=message_type),
    )
    # Standard AstrMessageEvent sets ``event.platform = platform_meta`` and has no ``event.bot``.
    return NS(
        platform_meta=meta,
        platform=meta,
        message_obj=message,
        session=session,
        unified_msg_origin=f"{platform_id}:{message_type}:{sender}",
    )


class GenericNonOneBotAdapterTests(unittest.TestCase):
    def test_webridge_and_standard_third_party_adapters_are_supported_while_placeholders_rejected(self):
        self.assertTrue(supported_platform_name("webridge"))
        self.assertTrue(supported_platform_name("wechat_native"))
        self.assertTrue(supported_platform_name("weixin_personal_bshd"))
        self.assertTrue(supported_platform_name("wecom"))
        self.assertTrue(supported_platform_name("satori"))
        # Placeholder / malformed names remain rejected so binding & runtime agree.
        for bad in ("", "   ", None, 123, "unknown", "Unknown", "none", "null", "bad/name", "123numeric"):
            self.assertFalse(supported_platform_name(bad), f"expected False for {bad!r}")

    def test_webridge_binding_and_runtime_identity_match_with_zero_deadlock(self):
        ev = _webridge_event()
        binding_id = event_identity(ev)
        self.assertEqual(
            binding_id,
            {
                "platform_id": "webridge-000000000001",
                "account_id": "webridge-000000000001",
                "participant_id": "wxid_demo000000001",
            },
        )
        self.assertEqual(event_account_id(ev), binding_id["account_id"])
        self.assertEqual(native_user_subject_id("webridge", "wxid_demo000000001"), "webridge-user:wxid_demo000000001")
        self.assertEqual(
            native_user_subject_id("weixin_personal_bshd", "wxid_1"),
            "generic-weixin-personal-bshd-user:wxid_1",
        )
        self.assertEqual(native_user_subject_id("satori", "u-42"), "generic-satori-user:u-42")
        with self.assertRaises(ValueError):
            native_user_subject_id("unknown", "wxid_1")

        # Invalid/placeholder/whitespace-only platform names are rejected cleanly at binding too.
        bad_ev = _webridge_event(platform_name="unknown")
        self.assertIsNone(event_identity(bad_ev))
        ws_ev = _webridge_event(platform_name="   ")
        self.assertIsNone(event_identity(ws_ev))

    def test_webridge_clientless_liveness_matching_and_connections_online(self):
        platform = _FakeWebridgePlatform()
        other = _FakeWebridgePlatform("webridge-other")
        ev = _webridge_event()

        # Inherited Platform.get_client() stub uses the platform instance itself as unified client sentinel.
        client, has_getter = safe_platform_client(platform)
        self.assertIs(client, platform)
        self.assertTrue(has_getter)
        self.assertTrue(native_client_connected(platform, "webridge-000000000001"))
        self.assertTrue(native_client_connected(platform, "webridge-000000000001", client=platform))
        self.assertFalse(native_client_connected(platform, "wrong-account"))

        # Stopped or terminating adapter reports offline cleanly even when client=platform sentinel is passed.
        stopped_platform = _FakeWebridgePlatform(stopped=True)
        self.assertFalse(native_client_connected(stopped_platform, "webridge-000000000001"))
        self.assertFalse(native_client_connected(stopped_platform, "webridge-000000000001", client=stopped_platform))
        terminating_platform = _FakeWebridgePlatform()
        terminating_platform._terminating = True
        self.assertFalse(native_client_connected(terminating_platform, "webridge-000000000001", client=terminating_platform))

        # Third-party adapter with its own get_client() returning None is genuinely offline
        # (only known clientless bridges or inherited Platform.get_client stubs use the platform sentinel).
        class _OfflineThirdPartyAdapter:
            def __init__(self, pid="satori-01", name="satori"):
                self._meta = NS(name=name, id=pid)
                self.stopped = False

            def meta(self):
                return self._meta

            def get_client(self):
                return None

        offline_third_party = _OfflineThirdPartyAdapter()
        self.assertEqual(safe_platform_client(offline_third_party), (None, True))
        self.assertFalse(native_client_connected(offline_third_party, "satori-01"))
        offline_ev = _webridge_event(platform_id="satori-01", platform_name="satori", sender="u-1")
        self.assertIsNone(event_native_client(offline_third_party, offline_ev))

        # Known clientless bridge overriding get_client() -> None uses platform sentinel and stays online when not stopped.
        known_clientless = _OfflineThirdPartyAdapter(pid="webridge-custom", name="webridge")
        self.assertEqual(safe_platform_client(known_clientless), (known_clientless, True))
        self.assertTrue(native_client_connected(known_clientless, "webridge-custom"))
        known_clientless.stopped = True
        self.assertFalse(native_client_connected(known_clientless, "webridge-custom", client=known_clientless))

        # Event client binding matches originating platform sentinel and rejects foreign platform.
        ev_client = event_native_client(platform, ev)
        self.assertIs(ev_client, platform)
        self.assertIs(ev_client, client)
        self.assertTrue(platform_client_matches(platform, ev_client))
        self.assertFalse(platform_client_matches(platform, other))
        self.assertFalse(platform_client_matches(platform, None))
        self.assertIsNone(event_native_client(other, ev))

        # NativeAccountConnections marks webridge online AND exposes it in online_platforms()!
        account = NS(platform_id="webridge-000000000001", self_id="webridge-000000000001", bot_id="bot-wb")
        context = NS(get_platform_inst=lambda pid: platform if pid == "webridge-000000000001" else None)
        connections = NativeAccountConnections(context, (account,))
        snap = connections.statuses()
        self.assertEqual(len(snap), 1)
        self.assertEqual(snap[0]["state"], "online")
        self.assertEqual(snap[0]["reason_code"], "")
        self.assertEqual(connections.online_platforms(), {"webridge-000000000001": (platform, platform)})

        # AccountSessionWebAPI._connection_status returns "ready" when alive and "account_unavailable" when stopped.
        from astrbot_host.account_session_api import AccountSessionWebAPI
        from astrbot_host.multi_controller import AstrBotMultiController

        row = {"platform_id": "webridge-000000000001", "account_id": "webridge-000000000001"}
        self.assertEqual(AccountSessionWebAPI._connection_status(context.get_platform_inst, row), "ready")
        platform.stopped = True
        connections.refresh()
        self.assertEqual(connections.statuses()[0]["state"], "waiting")
        self.assertEqual(connections.online_platforms(), {})
        self.assertEqual(AccountSessionWebAPI._connection_status(context.get_platform_inst, row), "account_unavailable")
        platform.stopped = False
        connections.refresh()
        self.assertEqual(connections.online_platforms(), {"webridge-000000000001": (platform, platform)})

        # MultiHostController native_bridges_current() stays True once online_platforms() is latched (zero rebuild loop!).
        ctrl = object.__new__(AstrBotMultiController)
        ctrl.context = context
        ctrl.settings = NS(accounts=(account,), group_targets=())
        latched = connections.online_platforms()
        ctrl.session = NS(
            application=NS(state="running", qzone=object()),
            native_bridge_pairs=(latched, {}),
        )
        ctrl._qzone_transport_ready = lambda: False
        self.assertTrue(ctrl.native_bridges_current())

        # Both single-target controller.claims() and multi_controller.target_for_event() (private + group)
        # see identical sentinel identity (`platform_client is event_native_client(platform, ev)`).
        from astrbot_host.controller import AstrBotStagingController
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        scope = ScopeRef(
            "inst-wb", "webridge-000000000001", ScopeKind.PRIVATE, "wxid_demo000000001",
            bot_id="bot-wb", account_id="webridge-000000000001",
            conversation_id="conv-wb", session_id="wxid_demo000000001",
        )
        single_ctrl = object.__new__(AstrBotStagingController)
        single_ctrl._accepting = True
        single_ctrl.native_types = NS(event=NS)
        single_ctrl.configuration = NS(scope=scope)
        single_ctrl.session = NS(
            application=NS(state="running"),
            bridge=NS(platform=lambda _s: platform, client=lambda _s: platform),
        )
        self.assertTrue(single_ctrl.claims(ev))

        priv_target = NS(target_id="priv-wb-1")
        grp_target = NS(target_id="grp-wb-1")
        ctrl.native_types = NS(event=NS)
        ctrl.settings = NS(
            accounts=(account,),
            private_target=lambda pid, acc_id, peer: priv_target if (pid, acc_id, peer) == ("webridge-000000000001", "webridge-000000000001", "wxid_demo000000001") else None,
            effective_private_target=lambda t: t,
            group_target=lambda pid, acc_id, gid: grp_target if (pid, acc_id, gid) == ("webridge-000000000001", "webridge-000000000001", "room-100") else None,
        )
        self.assertIs(ctrl.target_for_event(ev), priv_target)
        grp_ev = _webridge_event(sender="wxid_demo000000001", message_type="GroupMessage")
        grp_ev.message_obj.group_id = "room-100"
        grp_ev.message_obj.session_id = "room-100"
        grp_ev.message_obj.message_id = "msg-grp-1"
        grp_ev.session.session_id = "room-100"
        grp_ev.unified_msg_origin = "webridge-000000000001:GroupMessage:room-100"
        self.assertIs(ctrl.target_for_event(grp_ev), grp_target)
        platform.stopped = True
        self.assertIsNone(ctrl.target_for_event(grp_ev, connected=True))
        self.assertIs(ctrl.target_for_event(grp_ev, connected=False), grp_target)
        platform.stopped = False

        # Sender nickname is preserved from AstrBot MessageMember.nickname.
        nick, card = event_person_names(ev)
        self.assertEqual(nick, "微信好友A")
        self.assertEqual(card, "")

    def test_kook_style_stub_get_client_with_explicit_client_stays_symmetric(self):
        """Adapters like AstrBot's built-in kook inherit Platform.get_client() stub while exposing .client."""
        class _FakeKookPlatform(_BasePlatformStub):
            def __init__(self, platform_id="kook-main", *, stopped=False):
                self._meta = NS(name="kook", id=platform_id)
                self.client = NS(is_shutting_down=False, is_closed=lambda: False)
                self.stopped = stopped

            def meta(self):
                return self._meta

        kook = _FakeKookPlatform()
        ev = _webridge_event(platform_id="kook-main", platform_name="kook", sender="kook-u1")
        ev.client = kook.client

        client, has_getter = safe_platform_client(kook)
        self.assertIs(client, kook.client)
        self.assertTrue(has_getter)
        self.assertTrue(native_client_connected(kook, "kook-main"))
        ev_client = event_native_client(kook, ev)
        self.assertIs(ev_client, kook.client)
        self.assertTrue(platform_client_matches(kook, ev_client))

        # Spoofed/stale event.client is still strictly rejected!
        spoofed = _webridge_event(platform_id="kook-main", platform_name="kook", sender="kook-u1")
        spoofed.client = NS(is_shutting_down=False, is_closed=lambda: False)
        self.assertFalse(platform_client_matches(kook, event_native_client(kook, spoofed)))

        # NativeAccountConnections.online_platforms() and controller.claims() agree on kook.client!
        account = NS(platform_id="kook-main", self_id="kook-main", bot_id="bot-kook")
        context = NS(get_platform_inst=lambda pid: kook if pid == "kook-main" else None)
        connections = NativeAccountConnections(context, (account,))
        self.assertEqual(connections.statuses()[0]["state"], "online")
        self.assertEqual(connections.online_platforms(), {"kook-main": (kook, kook.client)})

        from astrbot_host.controller import AstrBotStagingController
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        scope = ScopeRef(
            "inst-kook", "kook-main", ScopeKind.PRIVATE, "kook-u1",
            bot_id="bot-kook", account_id="kook-main",
            conversation_id="conv-kook", session_id="kook-u1",
        )
        single_ctrl = object.__new__(AstrBotStagingController)
        single_ctrl._accepting = True
        single_ctrl.native_types = NS(event=NS)
        single_ctrl.configuration = NS(scope=scope)
        single_ctrl.session = NS(
            application=NS(state="running"),
            bridge=NS(platform=lambda _s: kook, client=lambda _s: kook.client),
        )
        self.assertTrue(single_ctrl.claims(ev))

        # Stopped kook platform, closed client, or explicit pre-login client=None reports offline.
        kook.stopped = True
        self.assertFalse(native_client_connected(kook, "kook-main"))
        kook.stopped = False
        kook.client.is_shutting_down = True
        self.assertFalse(native_client_connected(kook, "kook-main"))
        kook.client = None
        self.assertEqual(safe_platform_client(kook), (None, True))
        self.assertFalse(native_client_connected(kook, "kook-main"))

    def test_core_reply_native_wire_message_converts_face_for_webridge_and_generic_adapters(self):
        import asyncio
        from astrbot.api.event import MessageChain
        from astrbot.core.message.components import Face, Plain
        from astrbot_host.core_reply_media_delivery import native_wire_message

        wb_ev = NS(get_platform_name=lambda: "webridge")
        rendered = asyncio.run(native_wire_message(wb_ev, MessageChain(chain=[Plain(text="晚安"), Face(id=14)])))
        self.assertEqual([type(p) for p in rendered.chain], [Plain, Plain])
        self.assertEqual(rendered.chain[1].text, "[QQ表情 14]")

        kook_ev = NS(get_platform_name=lambda: "kook")
        rendered_kook = asyncio.run(native_wire_message(kook_ev, MessageChain(chain=[Face(id=7)])))
        self.assertEqual(rendered_kook.chain[0].text, "[QQ表情 7]")

        qq_ev = NS(get_platform_name=lambda: "qq_official")
        orig = MessageChain(chain=[Face(id=14)])
        self.assertIs(asyncio.run(native_wire_message(qq_ev, orig)), orig)

    def test_unsupported_platform_skip_logs_throttled_warning(self):
        import asyncio
        from astrbot_host.session_topology import (
            SessionTopology,
            _MAX_UNSUPPORTED_PLATFORM_WARN_ENTRIES,
        )

        _unsupported_platform_warn_state.clear()
        with patch("astrbot_host.session_topology.logger.warning") as warn:
            _warn_unsupported_platform_throttled("unknown", now=100.0)
            _warn_unsupported_platform_throttled("unknown", now=120.0)
            _warn_unsupported_platform_throttled("unknown", now=200.0)
            self.assertEqual(warn.call_count, 1)
            # After throttle interval elapses, emits summary warning with suppressed count.
            _warn_unsupported_platform_throttled("unknown", now=405.0)
            self.assertEqual(warn.call_count, 2)
            self.assertIn("累计跳过", warn.call_args[0][0])
            # LRU bound prevents unbounded memory growth under arbitrary invalid names.
            for idx in range(_MAX_UNSUPPORTED_PLATFORM_WARN_ENTRIES + 40):
                _warn_unsupported_platform_throttled(f"bad-plat-{idx}", now=500.0 + idx)
            self.assertLessEqual(len(_unsupported_platform_warn_state), _MAX_UNSUPPORTED_PLATFORM_WARN_ENTRIES)

        # End-to-end through SessionTopology.observe(): must emit throttled warning BEFORE event_account_id()!
        _unsupported_platform_warn_state.clear()
        controller = NS(
            _terminated=False,
            data_root=ROOT,
            native_types=NS(event=NS),
            context=NS(get_platform_inst=lambda _pid: _FakeWebridgePlatform("bad-1", name="unknown")),
        )
        topology = SessionTopology(controller)
        bad_ev = _webridge_event(platform_id="bad-1", platform_name="unknown", sender="u-1")
        with patch("astrbot_host.session_topology.logger.warning") as warn:
            asyncio.run(topology.observe(bad_ev))
            asyncio.run(topology.observe(bad_ev))
            self.assertEqual(warn.call_count, 1)
            self.assertIn("不在支持名单", warn.call_args[0][0])

    def test_adversarial_builtin_collision_aliases_and_case_variants_cannot_bypass_guards(self):
        # 1. Reserved built-in collision aliases MUST be rejected so generic adapters can never
        # forge onebot-user: / weixin-user: / qq-official-user: / wechat-native-user: identities.
        for alias in ("onebot", "OneBot", "weixin", "Weixin", "qq-official", "qqofficial", "wechat-native", "weixin-oc"):
            with self.subTest(alias=alias):
                self.assertFalse(supported_platform_name(alias), f"alias {alias!r} must be rejected")
                with self.assertRaises(ValueError):
                    native_user_subject_id(alias, "123456")

        # 2. Mixed/uppercase variants of canonical built-in names MUST be strictly rejected across
        # supported_platform_name(), event_identity(), event_account_id(), native_user_subject_id(),
        # event_native_client(), safe_platform_client(), native_client_connected(), and group_event_route()
        # so callers comparing canonical lowercase meta.name can never be bypassed.
        from companion_v2.adapters.astrbot.group import group_event_route
        from companion_v2.execution.models import TaskError

        for mixed_builtin in (
            "AIOCQHTTP", "Discord", "Telegram", "WebChat", "WeChat_Native",
            "Lark", "QQ_OFFICIAL", "Weixin_OC", "Douyin", "WeBridge",
        ):
            with self.subTest(mixed_builtin=mixed_builtin):
                self.assertFalse(supported_platform_name(mixed_builtin), f"{mixed_builtin!r} must be rejected")
                ev = _webridge_event(platform_id="inst-1", platform_name=mixed_builtin, sender="10001", self_id="20002")
                self.assertIsNone(event_identity(ev))
                with self.assertRaises(ValueError):
                    event_account_id(ev)
                with self.assertRaises(ValueError):
                    native_user_subject_id(mixed_builtin, "10001")
                fake_stub = _FakeWebridgePlatform(platform_id="inst-1", name=mixed_builtin)
                self.assertEqual(safe_platform_client(fake_stub), (None, False))
                self.assertFalse(native_client_connected(fake_stub, "inst-1"))
                self.assertFalse(platform_client_matches(fake_stub, fake_stub))
                self.assertIsNone(event_native_client(fake_stub, ev))

                g_ev = _webridge_event(
                    platform_id="inst-1", platform_name=mixed_builtin, sender="10001", self_id="20002",
                    message_type="GroupMessage",
                )
                g_ev.message_obj.group_id = "50001"
                g_ev.message_obj.session_id = "50001"
                g_ev.message_obj.message_id = "9001"
                g_ev.session.session_id = "50001"
                g_ev.unified_msg_origin = "inst-1:GroupMessage:50001"
                with self.assertRaises(TaskError) as err_ctx:
                    group_event_route(g_ev)
                self.assertEqual(err_ctx.exception.code, "host_route_mismatch")

        # 3. connections._identity & AstrBotPlatformSender remain consistent on canonical names.
        from astrbot.core.message.components import Face
        from companion_v2.adapters.astrbot.connections import _identity
        from companion_v2.adapters.astrbot.platform_sender import AstrBotPlatformSender
        from companion_v2.adapters.astrbot.telegram_wire import TelegramVoice
        from companion_v2.foundation.refs import ScopeKind, ScopeRef

        acc = NS(platform_id="inst-1", self_id="self-1")
        for builtin_strict in ("discord", "telegram", "lark", "qq_official"):
            with self.subTest(connections_identity=builtin_strict):
                stub_plat = _FakeWebridgePlatform(platform_id="inst-1", name=builtin_strict)
                self.assertIsNone(_identity(stub_plat, acc, builtin_strict, None))
        self.assertEqual(
            _identity(_FakeWebridgePlatform(platform_id="qq-1", name="aiocqhttp"), acc, "aiocqhttp", None),
            ("aiocqhttp", "self-1"),
        )

        sender_inst = object.__new__(AstrBotPlatformSender)
        priv_scope = ScopeRef(
            "inst-1", "dc-1", ScopeKind.PRIVATE, "peer-1",
            bot_id="b-1", account_id="dc-1", conversation_id="c-1", session_id="dm-chan-99",
        )
        self.assertEqual(sender_inst._session(priv_scope, platform_name="discord").session_id, "dm-chan-99")
        self.assertEqual(sender_inst._session(priv_scope, platform_name="webchat").session_id, "dm-chan-99")
        self.assertEqual(sender_inst._session(priv_scope, platform_name="wechat_native").session_id, "dm-chan-99")

        voice_plan = NS(components=(NS(kind="voice", value={"data": {"file": "base64://abc"}}),))
        tg_chain = AstrBotPlatformSender._chain(voice_plan, platform_name="telegram")
        self.assertIsInstance(tg_chain.chain[0], TelegramVoice)

        face_plan = NS(components=(NS(kind="face", value=14),))
        qq_chain = AstrBotPlatformSender._chain(face_plan, platform_name="aiocqhttp")
        self.assertIsInstance(qq_chain.chain[0], Face)

    def test_companion_v2_native_and_connections_have_zero_astrbot_imports(self):
        for rel in ("companion_v2/adapters/astrbot/native.py", "companion_v2/adapters/astrbot/connections.py"):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")), f"{rel}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")), f"{rel}: {node.module}")


if __name__ == "__main__":
    unittest.main()
