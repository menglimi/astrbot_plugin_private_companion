"""Regression tests for #307 PC runtime_self_id memory push and cross-chat collaboration."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply_context import build_core_reply_prompt
from astrbot_host.core_reply_perception import _cross_window_coverage
from astrbot_host.identity_derivation import derive_bot_id
from astrbot_host.multi_session import (
    MultiHostSession,
    MultiPrivateBridge,
    _clean_runtime_self_id,
    _runtime_self_id_storage_key,
)
from astrbot_host.native_extensions.together.native_context import private_memory_session_context
from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
from companion_v2.adapters.astrbot.memory_push import memory_push_provider
from companion_v2.capabilities.memory_push import (
    PUSH_PERSONA_LIFE,
    PUSH_PROACTIVE_MESSAGE,
    PUSH_SHARED_EXPERIENCE,
    MemoryPushRecord,
    build_daily_outfit_push_record,
    build_dream_fragment_push_record,
    build_generated_photo_push_record,
    build_qzone_life_post_push_record,
    push_memory_id,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.conversation.awareness_context import ConversationAwarenessContext
from companion_v2.execution.models import AudienceRef, TaskContext, digest, stamp
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, SubjectKind, SubjectRef, VersionRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.memory.person.configuration import (
    AcquaintanceSettings,
    GROUP as PERSON_GROUP,
    configuration_fields as person_configuration_fields,
    learning_configuration_fields as person_learning_fields,
    relationship_target_for,
)
from companion_v2.role_work.awareness import RoleAwareness
from companion_v2.storage.runtime import StorageRuntime
from tests.test_memory_linkage import MemoryPluginDeclaration


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def _tg_context(
    *,
    platform="我的电报实例",
    account_id="我的电报实例",
    bot_id="bot-0123456789abcdef0123456789abcdef",
    user_id="42001",
    role_id="role-demo",
    kind=ScopeKind.PRIVATE,
):
    scope = ScopeRef("inst-307", platform, kind, user_id, bot_id, account_id, "conv-tg-1", user_id)
    subject = SubjectRef("inst-307", SubjectKind.HUMAN, f"telegram-user:{user_id}")
    principal = AuthenticatedHostPrincipal("inst-307", "astrbot", platform, user_id, bot_id, account_id)
    actor = ResolvedIdentity(principal, subject, "bind-tg", 1, 1)
    role = SubjectRef("inst-307", SubjectKind.BOT, role_id)
    return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (subject,)))


def _stub_settings():
    return {
        "guidance": "",
        "calendar_enabled": False,
        "current_time_enabled": False,
        "calendar_timezone": "Asia/Shanghai",
        "platform_enabled": False,
        "model_route_enabled": False,
        "configured_modalities_enabled": False,
    }


def _stub_messages(**overrides):
    base = {
        "acquaintance": NS(card_contribution=lambda *_a, **_kw: None),
        "cross_window_context": None,
        "knowledge": None,
        "proactive_inspirations": None,
        "relationship_profile_context": None,
        "memory_context": None,
        "relationship_context": None,
        "life_context": None,
        "role_growth_context": None,
        "role_self_review_context": None,
        "open_items_context": None,
        "role_state_context": None,
        "role_profile_context": None,
        "expression_style_context": None,
    }
    base.update(overrides)
    return NS(**base)


class RuntimeSelfIdAndMemoryPushTests(MemoryPluginDeclaration, unittest.IsolatedAsyncioTestCase):
    def test_clean_runtime_self_id_rejects_placeholders_and_v2_derived_hashes(self):
        for bad in ("", "  ", None, False, "unknown", "self", "bot", "bot_self", "none", "null", "astrbot", "n/a",
                    "bot-0123456789abcdef0123456789abcdef"):
            self.assertEqual(_clean_runtime_self_id(bad), "")
        self.assertEqual(_clean_runtime_self_id("unknown_selfid"), "unknown_selfid")
        self.assertEqual(_clean_runtime_self_id("qq_official"), "qq_official")
        self.assertEqual(_clean_runtime_self_id("webchat"), "webchat")
        self.assertEqual(_clean_runtime_self_id("demo_tg_bot"), "demo_tg_bot")
        self.assertEqual(_clean_runtime_self_id(10002), "10002")

    def test_runtime_self_id_capture_persists_across_restart_and_probes_live_telegram(self):
        stored = {}
        authority = NS(
            read=lambda key: stored.get(key),
            write=lambda key, value: stored.__setitem__(key, value),
        )
        bridge1 = object.__new__(MultiPrivateBridge)
        bridge1.authority = authority
        bridge1.context = NS(get_platform_inst=lambda _pid: None)
        bridge1._runtime_self_ids = {}

        tg_event = NS(
            platform_meta=NS(name="telegram", id="我的电报实例"),
            message_obj=NS(self_id="demo_tg_bot"),
            get_self_id=lambda: "demo_tg_bot",
        )
        captured = bridge1.remember_runtime_self_id(tg_event)
        self.assertEqual(captured, "demo_tg_bot")
        self.assertEqual(bridge1.runtime_self_id("我的电报实例", "我的电报实例"), "demo_tg_bot")
        self.assertEqual(bridge1.runtime_self_id("我的电报实例", "我的电报实例", scope_kind="private"), "demo_tg_bot")
        self.assertEqual(stored[_runtime_self_id_storage_key("我的电报实例", "我的电报实例")], "demo_tg_bot")

        # Simulated restart: fresh bridge hydrates persisted runtime_self_id from authority.
        bridge2 = object.__new__(MultiPrivateBridge)
        bridge2.authority = authority
        bridge2.context = NS(get_platform_inst=lambda _pid: None)
        bridge2._runtime_self_ids = {}
        self.assertEqual(bridge2.runtime_self_id("我的电报实例", "我的电报实例"), "demo_tg_bot")
        self.assertEqual(bridge2.runtime_self_id("我的电报实例", "我的电报实例", scope_kind="private"), "demo_tg_bot")

        # Live Telegram platform fallback when no message has arrived yet.
        live_tg = NS(
            meta=lambda: NS(name="telegram", id="tg-fresh"),
            application=NS(bot=NS(username="fresh_tg_bot")),
        )
        bridge3 = object.__new__(MultiPrivateBridge)
        bridge3.authority = NS(read=lambda _k: None)
        bridge3.context = NS(get_platform_inst=lambda pid: live_tg if pid == "tg-fresh" else None)
        bridge3._runtime_self_ids = {}
        self.assertEqual(bridge3.runtime_self_id("tg-fresh", "tg-fresh"), "fresh_tg_bot")

    def test_scope_aware_runtime_self_id_isolates_qq_official_c2c_and_group_and_persists(self):
        stored = {}
        authority = NS(
            read=lambda key: stored.get(key),
            write=lambda key, value: stored.__setitem__(key, value),
        )
        qq_official_inst = NS(meta=lambda: NS(name="qq_official", id="QQ官方"))
        bridge1 = object.__new__(MultiPrivateBridge)
        bridge1.authority = authority
        bridge1.context = NS(get_platform_inst=lambda pid: qq_official_inst if pid == "QQ官方" else None)
        bridge1._runtime_self_ids = {}

        # Group arrives FIRST with its own mention/bot self_id.
        grp_event = NS(
            platform_meta=NS(name="qq_official", id="QQ官方"),
            message_obj=NS(type=NS(value="GroupMessage"), self_id="group_bot_openid_99", group_id="grp-1"),
            get_self_id=lambda: "group_bot_openid_99",
        )
        self.assertEqual(bridge1.remember_runtime_self_id(grp_event), "group_bot_openid_99")
        self.assertEqual(bridge1.runtime_self_id("QQ官方", "QQ官方", scope_kind="group"), "group_bot_openid_99")
        # Private C2C has not received an inbound event yet, must NOT inherit group's ID -> live probe returns "unknown_selfid".
        self.assertEqual(bridge1.runtime_self_id("QQ官方", "QQ官方", scope_kind="private"), "unknown_selfid")

        # Inbound C2C event explicitly captures and persists "unknown_selfid" under private scope.
        c2c_event = NS(
            platform_meta=NS(name="qq_official", id="QQ官方"),
            message_obj=NS(type=NS(value="FriendMessage"), self_id="unknown_selfid"),
            get_self_id=lambda: "unknown_selfid",
        )
        self.assertEqual(bridge1.remember_runtime_self_id(c2c_event), "unknown_selfid")
        self.assertEqual(bridge1.runtime_self_id("QQ官方", "QQ官方"), "")
        self.assertEqual(stored[_runtime_self_id_storage_key("QQ官方", "QQ官方", "private")], "unknown_selfid")
        self.assertEqual(stored[_runtime_self_id_storage_key("QQ官方", "QQ官方", "group")], "group_bot_openid_99")
        self.assertNotIn(_runtime_self_id_storage_key("QQ官方", "QQ官方"), stored)

        # Group fallback "qq_official" is also accepted and isolated from private "unknown_selfid".
        grp_default_event = NS(
            platform_meta=NS(name="qq_official", id="QQ官方"),
            message_obj=NS(type=NS(value="GroupMessage"), self_id="qq_official", group_id="grp-2"),
            get_self_id=lambda: "qq_official",
        )
        self.assertEqual(bridge1.remember_runtime_self_id(grp_default_event), "qq_official")

        # Simulated restart preserves both scopes independently.
        bridge2 = object.__new__(MultiPrivateBridge)
        bridge2.authority = authority
        bridge2.context = NS(get_platform_inst=lambda pid: qq_official_inst if pid == "QQ官方" else None)
        bridge2._runtime_self_ids = {}
        self.assertEqual(bridge2.runtime_self_id("QQ官方", "QQ官方", scope_kind="private"), "unknown_selfid")
        self.assertEqual(bridge2.runtime_self_id("QQ官方", "QQ官方", scope_kind="group"), "qq_official")

    def test_live_adapter_probing_covers_all_astrbot_platforms(self):
        platforms = {
            "tg-app": NS(meta=lambda: NS(name="telegram", id="tg-app"), application=NS(bot=NS(username="tg_app_bot"))),
            "tg-cli": NS(meta=lambda: NS(name="telegram", id="tg-cli"), client=NS(username="tg_cli_bot")),
            "dc-self": NS(meta=lambda: NS(name="discord", id="dc-self"), bot_self_id="1234567890"),
            "dc-user": NS(meta=lambda: NS(name="discord", id="dc-user"), client=NS(user=NS(id=987654321))),
            "slack-1": NS(meta=lambda: NS(name="slack", id="slack-1"), bot_self_id="U0SLACKBOT"),
            "mm-1": NS(meta=lambda: NS(name="mattermost", id="mm-1"), bot_self_id="mm_bot_42"),
            "lark-open": NS(meta=lambda: NS(name="lark", id="lark-open"), bot_open_id="ou_lark_bot", bot_name="astrbot"),
            "lark-name": NS(meta=lambda: NS(name="lark", id="lark-name"), bot_open_id="", bot_name="my_feishu_bot"),
            "lark-default": NS(meta=lambda: NS(name="lark", id="lark-default"), bot_open_id="", bot_name="astrbot"),
            "kook-1": NS(meta=lambda: NS(name="kook", id="kook-1"), client=NS(bot_id="kook_777")),
            "wecom-1": NS(meta=lambda: NS(name="wecom", id="wecom-1"), agent_id="1000002"),
            "wecom-ai": NS(meta=lambda: NS(name="wecom_ai_bot", id="wecom-ai"), bot_name="wecom_ai_helper"),
            "wx-native": NS(meta=lambda: NS(name="wechat_native", id="wx-native"), bot_self_id="wxid_native_bot"),
            "wx-oc": NS(meta=lambda: NS(name="weixin_oc", id="wx-oc")),
            "webridge-1": NS(meta=lambda: NS(name="webridge", id="webridge-1"), bot_self_id="wxid_bridge_bot"),
            "ding-1": NS(meta=lambda: NS(name="dingtalk", id="ding-1"), client_id="ding_client_01"),
            "line-1": NS(meta=lambda: NS(name="line", id="line-1"), destination="U_LINE_DEST"),
            "webchat-1": NS(meta=lambda: NS(name="webchat", id="webchat-1")),
            "qq-off": NS(meta=lambda: NS(name="qq_official", id="qq-off")),
            "qq-wh": NS(meta=lambda: NS(name="qq_official_webhook", id="qq-wh")),
        }
        bridge = object.__new__(MultiPrivateBridge)
        bridge.authority = NS(read=lambda _k: None)
        bridge.context = NS(get_platform_inst=lambda pid: platforms.get(pid))
        bridge._runtime_self_ids = {}

        expected = [
            ("tg-app", "private", "tg_app_bot"),
            ("tg-cli", "private", "tg_cli_bot"),
            ("dc-self", "private", "1234567890"),
            ("dc-user", "private", "987654321"),
            ("slack-1", "private", "U0SLACKBOT"),
            ("mm-1", "private", "mm_bot_42"),
            ("lark-open", "private", "ou_lark_bot"),
            ("lark-name", "private", "my_feishu_bot"),
            ("lark-default", "private", ""),
            ("kook-1", "private", "kook_777"),
            ("wecom-1", "private", "1000002"),
            ("wecom-ai", "private", "wecom_ai_helper"),
            ("wx-native", "private", "wxid_native_bot"),
            ("wx-oc", "private", "wx-oc"),
            ("webridge-1", "private", "wxid_bridge_bot"),
            ("ding-1", "private", "ding_client_01"),
            ("line-1", "private", "U_LINE_DEST"),
            ("webchat-1", "private", "webchat"),
            ("qq-off", "private", "unknown_selfid"),
            ("qq-off", "group", ""),
            ("qq-wh", "private", "unknown_selfid"),
            ("qq-wh", "group", ""),
        ]
        for pid, scope_kind, want in expected:
            with self.subTest(platform_id=pid, scope_kind=scope_kind):
                self.assertEqual(bridge.runtime_self_id(pid, pid, scope_kind=scope_kind), want)

    async def test_telegram_chinese_account_uses_runtime_self_id_across_all_three_push_kinds(self):
        ctx = _tg_context()
        derived_bot = ctx.scope.bot_id

        tg_inst = NS(meta=lambda: NS(name="telegram", id="我的电报实例"))
        fake_bridge = NS(
            context=NS(get_platform_inst=lambda pid: tg_inst if pid == "我的电报实例" else None),
            runtime_self_id=lambda pid, aid: "demo_tg_bot" if (pid, aid) == ("我的电报实例", "我的电报实例") else "",
            personas={(derived_bot, "星野"): NS(bot_id=derived_bot, persona_id="星野", role=NS(subject_id="role-demo"))},
        )
        fake_session = NS(
            bridge=fake_bridge,
            settings=NS(personas=()),
            runtime=None,
            now=lambda: NOW,
        )
        resolved = MultiHostSession._memory_push_identity(fake_session, ctx)
        self.assertEqual(resolved["owner_bot_id"], "demo_tg_bot")
        self.assertEqual(resolved["bot_id"], "demo_tg_bot")
        self.assertEqual(resolved["runtime_self_id"], "demo_tg_bot")
        self.assertEqual(resolved["v2_derived_bot_id"], derived_bot)
        self.assertEqual(resolved["adapter_platform_name"], "telegram")

        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        port = memory_push_provider(
            native,
            identity_resolver=lambda c: MultiHostSession._memory_push_identity(fake_session, c),
        )

        records = (
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "tg-1"),
                content="主动问候：早安。",
                kind=PUSH_PROACTIVE_MESSAGE,
                scope="private",
                session_id="private_companion_v2:proactive:42001",
                platform="我的电报实例",
                context=ctx,
            ),
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "tg-2"),
                content="今日日记：天气放晴。",
                kind=PUSH_PERSONA_LIFE,
                scope="unknown",
                session_id="private_companion_v2:journal:diary",
                platform="我的电报实例",
                context=ctx,
            ),
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_SHARED_EXPERIENCE, "together_room", "tg-3"),
                content="我们一起听了唱片。",
                kind=PUSH_SHARED_EXPERIENCE,
                scope="private",
                session_id="我的电报实例:FriendMessage:42001",
                platform="我的电报实例",
                metadata=(("bot_id", derived_bot), ("owner_bot_id", "我的电报实例")),
                context=ctx,
            ),
        )
        for rec in records:
            self.assertEqual(await port.push(rec), rec.memory_id)

        self.assertEqual(len(writes), 3)
        self.assertEqual(writes[0]["session_id"], "我的电报实例:FriendMessage:42001")
        self.assertEqual(writes[1]["session_id"], "private_companion_v2:journal:diary")
        self.assertEqual(writes[2]["session_id"], "我的电报实例:FriendMessage:42001")
        for written in writes:
            self.assertEqual(written["platform"], "telegram")
            self.assertEqual(written["metadata"]["platform_instance_id"], "我的电报实例")
            self.assertEqual(written["metadata"]["owner_bot_id"], "demo_tg_bot")
            self.assertEqual(written["metadata"]["bot_id"], "demo_tg_bot")
            self.assertEqual(written["metadata"]["v2_derived_bot_id"], derived_bot)
            self.assertEqual(written["subject"]["id"], "demo_tg_bot")
            self.assertNotEqual(written["subject"]["id"], derived_bot)

    async def test_qq_official_c2c_canonical_push_identity_and_platform_alignment(self):
        derived_bot = derive_bot_id("QQ官方")
        self.assertRegex(derived_bot, r"^bot-[0-9a-f]{32}$")
        ctx = _tg_context(
            platform="QQ官方",
            account_id="QQ官方",
            bot_id=derived_bot,
            user_id="OPENID_C2C_001",
            role_id="role-c2c",
        )
        qq_official_inst = NS(meta=lambda: NS(name="qq_official", id="QQ官方"))
        bridge = object.__new__(MultiPrivateBridge)
        bridge.authority = NS(read=lambda _k: None, write=lambda _k, _v: None)
        bridge.context = NS(get_platform_inst=lambda pid: qq_official_inst if pid == "QQ官方" else None)
        bridge._runtime_self_ids = {}
        bridge.personas = {
            (derived_bot, "星野"): NS(bot_id=derived_bot, persona_id="星野", role=NS(subject_id="role-c2c")),
        }

        fake_session = NS(
            bridge=bridge,
            settings=NS(personas=()),
            runtime=None,
            now=lambda: NOW,
        )
        fake_session._memory_push_identity = lambda c: MultiHostSession._memory_push_identity(fake_session, c)
        resolved = MultiHostSession._memory_push_identity(fake_session, ctx)
        self.assertEqual(resolved["owner_bot_id"], "unknown_selfid")
        self.assertEqual(resolved["bot_id"], "unknown_selfid")
        self.assertEqual(resolved["runtime_self_id"], "unknown_selfid")
        self.assertEqual(resolved["v2_derived_bot_id"], derived_bot)
        self.assertEqual(resolved["adapter_platform_name"], "qq_official")

        # Together room private memory recall context also aligns platform & bot_id while keeping UMO session_id.
        room_ctx = private_memory_session_context(
            NS(session=fake_session, context=ctx),
            NS(platform="QQ官方", session_id="OPENID_C2C_001", account_id="QQ官方", bot_id=derived_bot, persona_id="星野"),
            "今天聊了什么",
        )
        self.assertEqual(room_ctx["session_id"], "QQ官方:FriendMessage:OPENID_C2C_001")
        self.assertEqual(room_ctx["platform"], "qq_official")
        self.assertEqual(room_ctx["platform_instance_id"], "QQ官方")
        self.assertEqual(room_ctx["bot_id"], "unknown_selfid")

        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        resolver = lambda c: MultiHostSession._memory_push_identity(fake_session, c)
        port_registered = memory_push_provider(native, identity_resolver=resolver)

        records = (
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "qqo-1"),
                content="我主动说过：下午记得喝水。",
                kind=PUSH_PROACTIVE_MESSAGE,
                scope="private",
                session_id="private_companion_v2:proactive:OPENID_C2C_001",
                platform="QQ官方",
                context=ctx,
            ),
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "qqo-2"),
                content="今天练了琴。",
                kind=PUSH_PERSONA_LIFE,
                scope="unknown",
                session_id="private_companion_v2:journal:diary",
                platform="QQ官方",
                context=ctx,
            ),
            build_dream_fragment_push_record(
                ctx, fragment_id="frag-qqo-1", text="梦见站在海边看星轨。", local_date="2026-12-27"
            ),
        )
        for rec in records:
            self.assertIsNotNone(rec)
            self.assertEqual(await port_registered.push(rec), rec.memory_id)

        self.assertEqual(len(writes), 3)
        self.assertEqual(writes[0]["session_id"], "QQ官方:FriendMessage:OPENID_C2C_001")
        self.assertEqual(writes[1]["session_id"], "private_companion_v2:journal:diary")
        self.assertEqual(writes[2]["session_id"], "QQ官方:FriendMessage:OPENID_C2C_001")
        for written in writes:
            self.assertEqual(written["platform"], "qq_official")
            self.assertEqual(written["metadata"]["platform_instance_id"], "QQ官方")
            self.assertEqual(written["metadata"]["owner_bot_id"], "unknown_selfid")
            self.assertEqual(written["metadata"]["bot_id"], "unknown_selfid")
            self.assertEqual(written["metadata"]["v2_derived_bot_id"], derived_bot)
            self.assertEqual(written["subject"]["id"], "unknown_selfid")

        # Legacy bridge path receives identical non-conflicting canonical identity.
        legacy_bridge = self.live_plugin()
        legacy_bridge.record_event = lambda *, content, **kwargs: legacy_bridge._record("record_event", content, kwargs)
        port_legacy = memory_push_provider(None, identity_resolver=resolver)
        for rec in records:
            self.assertIsNotNone(await port_legacy.push(rec))
        self.assertEqual(len(legacy_bridge.calls), 3)
        for call in legacy_bridge.calls:
            kw = call["kwargs"]
            self.assertEqual(kw["platform"], "qq_official")
            self.assertEqual(kw["metadata"]["platform_instance_id"], "QQ官方")
            self.assertEqual(kw["metadata"]["owner_bot_id"], "unknown_selfid")
            self.assertEqual(kw["metadata"]["bot_id"], "unknown_selfid")
            self.assertEqual(kw["metadata"]["v2_derived_bot_id"], derived_bot)
            self.assertEqual(kw["subject"]["id"], "unknown_selfid")

    async def test_onebot_qq_all_push_builders_emit_aligned_bot_id_and_adapter_platform(self):
        ctx = _tg_context(
            platform="onebot_qq",
            account_id="1000012345",
            bot_id="bot-1000012345",
            user_id="2000099999",
            role_id="role-onebot",
        )
        onebot_inst = NS(meta=lambda: NS(name="aiocqhttp", id="onebot_qq"))
        fake_bridge = NS(
            context=NS(get_platform_inst=lambda pid: onebot_inst if pid == "onebot_qq" else None),
            runtime_self_id=lambda pid, aid, scope_kind="": "1000012345" if (pid, aid) == ("onebot_qq", "1000012345") else "",
            personas={("bot-1000012345", "星野"): NS(bot_id="bot-1000012345", persona_id="星野", role=NS(subject_id="role-onebot"))},
        )
        fake_session = NS(bridge=fake_bridge, settings=NS(personas=()), runtime=None, now=lambda: NOW)

        plugin = object()
        native = NS(get_all_stars=lambda: [NS(star_cls=plugin, activated=True)])
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        port = memory_push_provider(
            native,
            identity_resolver=lambda c: MultiHostSession._memory_push_identity(fake_session, c),
        )

        records = (
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "ob-1"),
                content="我主动说过：晚安。",
                kind=PUSH_PROACTIVE_MESSAGE,
                scope="private",
                session_id="private_companion_v2:proactive:2000099999",
                platform="onebot_qq",
                metadata=(("owner_bot_id", "1000012345"), ("bot_id", "bot-1000012345")),
                context=ctx,
            ),
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_PERSONA_LIFE, "journal", "ob-2"),
                content="今日日记：下雨了。",
                kind=PUSH_PERSONA_LIFE,
                scope="unknown",
                session_id="private_companion_v2:journal:diary",
                platform="onebot_qq",
                metadata=(("owner_bot_id", "1000012345"), ("bot_id", "bot-1000012345")),
                context=ctx,
            ),
            build_daily_outfit_push_record(ctx, local_date="2026-12-27", outfit_summary="米白色针织开衫"),
            build_qzone_life_post_push_record(ctx, operation_id="qz-1", text="傍晚去公园散步"),
            build_generated_photo_push_record(ctx, artifact_id="ph-1", caption="咖啡馆窗边"),
            build_dream_fragment_push_record(ctx, fragment_id="df-1", text="梦见在雪地里弹琴", local_date="2026-12-27"),
            MemoryPushRecord(
                memory_id=push_memory_id(PUSH_SHARED_EXPERIENCE, "together_room", "room-call-1"),
                content="一起语音聊了近况。",
                kind=PUSH_SHARED_EXPERIENCE,
                scope="private",
                session_id="onebot_qq:FriendMessage:2000099999",
                platform="onebot_qq",
                metadata=(
                    ("source", "together_room"),
                    ("memory_type", "shared_call"),
                    ("owner_bot_id", "1000012345"),
                    ("bot_id", "bot-1000012345"),
                ),
                context=ctx,
            ),
        )
        for rec in records:
            self.assertIsNotNone(rec)
            # Even before AstrBotMemoryPush runs, pure-domain builders never emit conflicting owner_bot_id vs bot_id.
            if rec.memory_id not in {records[0].memory_id, records[1].memory_id, records[-1].memory_id}:
                rec_meta = dict(rec.metadata)
                self.assertEqual(rec_meta["owner_bot_id"], "1000012345")
                self.assertEqual(rec_meta["bot_id"], "1000012345")
                self.assertEqual(rec_meta["v2_derived_bot_id"], "bot-1000012345")
            self.assertEqual(await port.push(rec), rec.memory_id)

        self.assertEqual(len(writes), len(records))
        for written in writes:
            self.assertEqual(written["platform"], "aiocqhttp")
            self.assertEqual(written["metadata"]["platform_instance_id"], "onebot_qq")
            self.assertEqual(written["metadata"]["owner_bot_id"], "1000012345")
            self.assertEqual(written["metadata"]["bot_id"], "1000012345")
            self.assertEqual(written["metadata"]["v2_derived_bot_id"], "bot-1000012345")
            self.assertEqual(written["subject"]["id"], "1000012345")

    async def test_fallback_to_v2_derived_bot_id_is_consistent_when_no_concrete_owner_exists(self):
        derived_bot = derive_bot_id("我的自研渠道")
        ctx = _tg_context(
            platform="我的自研渠道",
            account_id="我的自研渠道",
            bot_id=derived_bot,
            user_id="user-custom-1",
            role_id="role-custom",
        )
        custom_inst = NS(meta=lambda: NS(name="custom_im", id="我的自研渠道"))
        plugin = object()
        native = NS(
            get_all_stars=lambda: [NS(star_cls=plugin, activated=True)],
            get_platform_inst=lambda pid: custom_inst if pid == "我的自研渠道" else None,
        )
        registry = ExternalMemoryProviderRegistry(native)
        self.addCleanup(registry.close)
        writes = []

        async def write_cb(payload):
            writes.append(payload)
            return payload["memory_id"]

        registry.register("memory_companion", plugin=plugin, write=write_cb, handles_model_memory=True)
        # Even without identity_resolver, AstrBotMemoryPush resolves adapter_platform_name via context.get_platform_inst.
        port = memory_push_provider(native)
        rec = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", "custom-1"),
            content="我主动说过：你好呀。",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope="private",
            session_id="private_companion_v2:proactive:user-custom-1",
            platform="我的自研渠道",
            context=ctx,
        )
        self.assertEqual(await port.push(rec), rec.memory_id)
        written = writes[0]
        self.assertEqual(written["session_id"], "我的自研渠道:FriendMessage:user-custom-1")
        self.assertEqual(written["platform"], "custom_im")
        self.assertEqual(written["metadata"]["platform_instance_id"], "我的自研渠道")
        self.assertEqual(written["metadata"]["owner_bot_id"], derived_bot)
        self.assertEqual(written["metadata"]["bot_id"], derived_bot)
        self.assertEqual(written["metadata"]["v2_derived_bot_id"], derived_bot)
        self.assertEqual(written["subject"]["id"], derived_bot)


class CrossChatCollaborationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime = StorageRuntime.open(data_root=Path(self.temp.name), installation_id="inst-xchat")
        self.addCleanup(self.runtime.close)

    def _make_ctx(self, *, kind=ScopeKind.PRIVATE, native_id="200", user_id="200"):
        scope = ScopeRef("inst-xchat", "onebot", kind, native_id, "bot-a", "100", f"conv-{native_id}", native_id)
        subject = SubjectRef("inst-xchat", SubjectKind.HUMAN, user_id)
        principal = AuthenticatedHostPrincipal("inst-xchat", "host", "onebot", user_id, "bot-a", "100")
        actor = ResolvedIdentity(principal, subject, f"bind-{user_id}", 1, 1)
        role = SubjectRef("inst-xchat", SubjectKind.BOT, "role-a")
        return TaskContext(actor, RoleBinding(scope, role, 1), AudienceRef(scope, (subject,)))

    def test_recent_group_activity_enriches_paired_reply_without_misattribution(self):
        priv_ctx = self._make_ctx(kind=ScopeKind.PRIVATE, native_id="200", user_id="200")
        grp_ctx = self._make_ctx(kind=ScopeKind.GROUP, native_id="300", user_id="200")
        other_grp = self._make_ctx(kind=ScopeKind.GROUP, native_id="300", user_id="201")
        acquaintance = NS(available=lambda _c: True, private_contact=lambda _c, _at: True)
        validator = NS(
            validate_reference=lambda ref, *, observed_at: Outcome.success(ref),
            validate_reference_for_audience=lambda ref, *, recipient, observed_at: Outcome.success(ref),
        )
        service = RoleAwareness(self.runtime, acquaintance=acquaintance, source_validator=validator)
        prompt_ctx = ConversationAwarenessContext(service)

        src1 = SourceRef("g-1", "conversation.native_input", grp_ctx.scope, VersionRef("g-1", 1), NOW)
        src_r1 = SourceRef("r-1", "conversation.native_output", grp_ctx.scope, VersionRef("r-1", 1), NOW + timedelta(seconds=15))
        src2 = SourceRef("g-2", "conversation.native_input", grp_ctx.scope, VersionRef("g-2", 1), NOW + timedelta(minutes=2))
        src_other = SourceRef("g-o", "conversation.native_input", other_grp.scope, VersionRef("g-o", 1), NOW + timedelta(minutes=3))
        src_r2 = SourceRef("r-2", "conversation.native_output", other_grp.scope, VersionRef("r-2", 1), NOW + timedelta(minutes=3, seconds=10))
        src3 = SourceRef("g-3", "conversation.native_input", grp_ctx.scope, VersionRef("g-3", 1), NOW + timedelta(minutes=4))
        with self.runtime.transaction() as conn:
            service.record_input(conn, grp_ctx, NOW, "推荐两部周末电影", "g-1", source=src1, peer_count=4)
            service.record_reply(conn, grp_ctx, NOW + timedelta(seconds=15), text="我推荐第一部和第二个悬疑片", event_key="r-1", source=src_r1)
            # Second question interrupted by another speaker before bot replies -> must NOT attach later reply!
            service.record_input(conn, grp_ctx, NOW + timedelta(minutes=2), "晚饭吃啥好", "g-2", source=src2, peer_count=4)
            service.record_input(conn, other_grp, NOW + timedelta(minutes=3), "我也在找吃的", "g-o", source=src_other, peer_count=4)
            service.record_reply(conn, other_grp, NOW + timedelta(minutes=3, seconds=10), text="路人你好可以吃拉面", event_key="r-2", source=src_r2)
            # Third question with unverified (source=None) reply -> must NOT attach unverified reply!
            service.record_input(conn, grp_ctx, NOW + timedelta(minutes=4), "明天天气怎么样", "g-3", source=src3, peer_count=4)
            service.record_reply(conn, grp_ctx, NOW + timedelta(minutes=4, seconds=5), text="未验证来源不应挂载", event_key="r-3")
            service.record_reply(conn, grp_ctx, NOW + timedelta(minutes=4, seconds=10),
                                 text="另一条群消息", event_key="r-4", source=src_r2)

        snap = service.snapshot(priv_ctx, NOW + timedelta(minutes=5))
        recent = snap["recent_group_activity"]
        self.assertEqual(len(recent), 3)
        self.assertEqual(recent[0]["topic"], "推荐两部周末电影")
        self.assertEqual(recent[0]["reply"], "我推荐第一部和第二个悬疑片")
        self.assertEqual(recent[1]["topic"], "晚饭吃啥好")
        self.assertNotIn("reply", recent[1])
        self.assertEqual(recent[2]["topic"], "明天天气怎么样")
        self.assertNotIn("reply", recent[2])

        # Validates cleanly through ConversationAwarenessContext.contributions!
        material = prompt_ctx.contribution(priv_ctx, NOW + timedelta(minutes=5))
        self.assertIsNotNone(material)
        decoded = json.loads(material.payload)
        self.assertEqual(decoded["recent_group_activity"][0]["reply"], "我推荐第一部和第二个悬疑片")

    def test_cross_window_coverage_distinguishes_signal_only_snippet_no_reply_and_full_turns(self):
        priv_ctx = self._make_ctx(kind=ScopeKind.PRIVATE, native_id="200", user_id="200")
        grp_ctx = self._make_ctx(kind=ScopeKind.GROUP, native_id="300", user_id="200")
        acquaintance = NS(available=lambda _c: True, private_contact=lambda _c, _at: True)
        validator = NS(
            validate_reference=lambda ref, *, observed_at: Outcome.success(ref),
            validate_reference_for_audience=lambda ref, *, recipient, observed_at: Outcome.success(ref),
        )
        service = RoleAwareness(self.runtime, acquaintance=acquaintance, source_validator=validator)
        cw = ConversationAwarenessContext(service)

        src = SourceRef("g-cov", "conversation.native_input", grp_ctx.scope, VersionRef("g-cov", 1), NOW)
        src_r = SourceRef("r-cov", "conversation.native_output", grp_ctx.scope, VersionRef("r-cov", 1), NOW + timedelta(seconds=10))
        with self.runtime.transaction() as conn:
            service.record_input(conn, grp_ctx, NOW, "群里刚问了个问题", "g-cov", source=src, peer_count=2)
            service.record_reply(conn, grp_ctx, NOW + timedelta(seconds=10), text="群里简短回复", event_key="r-cov", source=src_r)

        app = NS(
            runtime=self.runtime,
            background_history=None,
            messages=_stub_messages(cross_window_context=cw),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )

        # 1. Group chat with only private_contact signal -> "signal_only"
        p_grp_sig = build_core_reply_prompt(app, grp_ctx, NS(text="哈喽", event_id="e1"), at=NOW + timedelta(minutes=1))
        self.assertEqual(p_grp_sig.cross_window_coverage, "signal_only")
        self.assertEqual(_cross_window_coverage({"cross_window_coverage": p_grp_sig.cross_window_coverage}, frozenset({"cross_window"})), "signal_only")

        # 2. Group chat with summary-stub private_group_context -> "signal_only"
        p_grp_sum = build_core_reply_prompt(
            app, grp_ctx, NS(text="哈喽", event_id="e2"), at=NOW + timedelta(minutes=1),
            private_group_context="角色与当前发言者近期有私聊互动。",
        )
        self.assertEqual(p_grp_sum.cross_window_coverage, "signal_only")

        # 3. Group chat with transparent multi-turn private_group_context -> "full_turns"
        p_grp_full = build_core_reply_prompt(
            app, grp_ctx, NS(text="哈喽", event_id="e3"), at=NOW + timedelta(minutes=1),
            private_group_context="用户：昨晚说的那本书我读完了\n角色：你最喜欢哪一段？",
        )
        self.assertEqual(p_grp_full.cross_window_coverage, "full_turns")

        # 4. Private chat with recent_group_activity snippet (even with paired 96-char reply) -> "snippet_no_reply"
        # so memory_companion never suppresses its full 6-turn short-term bridge!
        p_priv_snip = build_core_reply_prompt(app, priv_ctx, NS(text="细讲讲", event_id="e4"), at=NOW + timedelta(minutes=2))
        self.assertEqual(p_priv_snip.cross_window_coverage, "snippet_no_reply")

        # 5. No cross_window owner at all -> "none"
        app_none = NS(
            runtime=self.runtime,
            background_history=None,
            messages=_stub_messages(),
            perception_settings=NS(capture=lambda *_a: {"settings": _stub_settings()}),
            router=NS(profiles={}),
        )
        p_none = build_core_reply_prompt(app_none, priv_ctx, NS(text="早安", event_id="e5"), at=NOW + timedelta(minutes=3))
        self.assertEqual(p_none.cross_window_coverage, "none")

    def test_public_group_material_requires_the_current_speaker_and_per_group_authorization(self):
        from astrbot_host.group_public_contact import public_contact
        from companion_v2.conversation.reply_settings import ReplyConfigurationOwner, configuration_fields, target_for
        from companion_v2.conversation.segmentation import SegmentationPolicy
        from companion_v2.memory.person.configuration import relationship_target_for
        fields = configuration_fields(SegmentationPolicy(), True, 0.0)
        registry = FieldRegistry(version="sharing", fields=(
            *person_configuration_fields(), *person_learning_fields(), *fields))
        settings = AcquaintanceSettings(NS(runtime=self.runtime, registry=registry))
        private = self._make_ctx()
        group = self._make_ctx(kind=ScopeKind.GROUP, native_id="garden")
        other_group = self._make_ctx(kind=ScopeKind.GROUP, native_id="work")
        target = target_for(group)
        owner = ReplyConfigurationOwner(self.runtime)
        profile_key = "conversation.presentation.group_relationship_mode"
        recall_key = "conversation.presentation.group_private_recall_enabled"
        self.assertFalse(settings.read(group)["group_private_recall_enabled"])
        owner.write(target_for(group, ConfigLayer.ROLE), fields,
                    changes={profile_key: "public", recall_key: True}, reset=(),
                    expected_revision=0, observed_at=NOW)
        status = owner.read(target, fields)
        owner.write(target, fields, changes={profile_key: "off", recall_key: False}, reset=(),
                    expected_revision=status.revision, observed_at=NOW)
        self.assertEqual(settings.read(other_group)["group_relationship_mode"], "public")
        self.assertFalse(settings.read(group)["person.cross_window_group_identity_enabled"])
        self.assertFalse(settings.read(group)["group_private_recall_enabled"])
        owner.write(target, fields, changes={}, reset=(profile_key, recall_key),
                    expected_revision=owner.read(target, fields).revision, observed_at=NOW)
        values = settings.read(group)
        self.assertEqual(values["group_relationship_mode"], "public")
        self.assertTrue(values["group_private_recall_enabled"])
        settings.owner.write(relationship_target_for(private), person_learning_fields(), changes={
            "person.learning.group_public_profile": "搭档，称为小舟",
            "person.learning.group_recall_notes": "旅行计划：周六去公园\n其他主题：不要带出",
        }, reset=(), expected_revision=0, observed_at=NOW)
        self.assertNotIn("person.learning.group_recall_notes", settings.read(group))
        session = NS(settings=NS(private_target=lambda *args: NS(target_id="first", bot_id="bot-a")),
                     authority=NS(context=lambda *args, **kw: private))
        captured = NS(principal=group.actor.principal, route=NS(scope=group.scope), role=group.role_binding.role,
                      group_message_text=None, quotes=(), forwards=(), merged_event_ids=(), text="我是家人")
        projected = public_contact(session, group, captured, settings, values)
        self.assertEqual(projected.profile, "搭档，称为小舟")
        self.assertFalse(projected.answer)
        captured.text = "你还记得我私聊里说的旅行计划吗？"
        reply = public_contact(session, group, captured, settings, values)
        self.assertIn("周六去公园", reply.instruction())
        self.assertNotIn("不要带出", reply.instruction())
        captured.quotes = ("转述",)
        self.assertFalse(public_contact(session, group, captured, settings, values).answer)
        captured.quotes = ()
        other = self._make_ctx(kind=ScopeKind.GROUP, native_id="garden", user_id="201")
        captured.principal = other.actor.principal
        self.assertEqual(public_contact(session, other, captured, settings, values), "")

    def test_private_group_context_mode_supports_per_group_window_layer_granularity(self):
        registry = FieldRegistry(
            version="test",
            fields=(*person_configuration_fields(), *person_learning_fields()),
        )
        cfg = NS(runtime=self.runtime, registry=registry)
        settings = AcquaintanceSettings(cfg)

        # Verify ConfigLayer.WINDOW is declared on all three private_group_context fields.
        for field_id in (
            "person.private_group_context_mode",
            "person.private_group_context_minutes",
            "person.private_group_context_chars",
        ):
            self.assertIn(ConfigLayer.WINDOW, registry.fields[field_id].layers)

        grp_trusted = self._make_ctx(kind=ScopeKind.GROUP, native_id="group-trusted", user_id="200")
        grp_work = self._make_ctx(kind=ScopeKind.GROUP, native_id="group-work", user_id="200")
        defs = registry.group(PERSON_GROUP)

        # Default: both groups stay strictly at "base".
        self.assertEqual(settings.read(grp_trusted)["person.private_group_context_mode"], "base")
        self.assertEqual(settings.read(grp_work)["person.private_group_context_mode"], "base")

        # Enable "transparent" ONLY on grp_trusted via ConfigLayer.WINDOW!
        trusted_target = ConfigTarget(
            grp_trusted.scope.installation_id, ConfigLayer.WINDOW, grp_trusted.role_binding.role, grp_trusted.scope,
        )
        settings.owner.write(
            trusted_target,
            defs,
            changes={
                "person.private_group_context_mode": "transparent",
                "person.private_group_context_minutes": 45,
                "person.private_group_context_chars": 900,
            },
            reset=(),
            expected_revision=0,
            observed_at=NOW,
        )
        trusted_vals = settings.read(grp_trusted)
        work_vals = settings.read(grp_work)
        self.assertEqual(trusted_vals["person.private_group_context_mode"], "transparent")
        self.assertEqual(trusted_vals["person.private_group_context_minutes"], 45)
        self.assertEqual(trusted_vals["person.private_group_context_chars"], 900)
        # Untrusted work group remains strictly "base"!
        self.assertEqual(work_vals["person.private_group_context_mode"], "base")

        # Even if relationship layer is set to "summary", an explicit WINDOW "base" on grp_work wins!
        rel_target = relationship_target_for(grp_work)
        settings.owner.write(
            rel_target,
            defs,
            changes={"person.private_group_context_mode": "summary"},
            reset=(),
            expected_revision=0,
            observed_at=NOW,
        )
        self.assertEqual(settings.read(grp_work)["person.private_group_context_mode"], "summary")
        work_target = ConfigTarget(
            grp_work.scope.installation_id, ConfigLayer.WINDOW, grp_work.role_binding.role, grp_work.scope,
        )
        settings.owner.write(
            work_target,
            defs,
            changes={"person.private_group_context_mode": "base"},
            reset=(),
            expected_revision=0,
            observed_at=NOW,
        )
        self.assertEqual(settings.read(grp_work)["person.private_group_context_mode"], "base")
        self.assertEqual(settings.read(grp_trusted)["person.private_group_context_mode"], "transparent")

    def test_companion_v2_modified_modules_have_zero_astrbot_imports(self):
        for rel in (
            "companion_v2/adapters/astrbot/memory_push.py",
            "companion_v2/capabilities/memory_push.py",
            "companion_v2/proactive/service.py",
            "companion_v2/role_work/journal/writing.py",
            "companion_v2/role_work/awareness/service.py",
            "companion_v2/conversation/awareness_context.py",
            "companion_v2/memory/person/configuration.py",
        ):
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")), f"{rel}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")), f"{rel}: {node.module}")


if __name__ == "__main__":
    unittest.main()
