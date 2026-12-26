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
from astrbot_host.multi_session import (
    MultiHostSession,
    MultiPrivateBridge,
    _clean_runtime_self_id,
    _runtime_self_id_storage_key,
)
from companion_v2.adapters.astrbot.memory_providers import ExternalMemoryProviderRegistry
from companion_v2.adapters.astrbot.memory_push import memory_push_provider
from companion_v2.capabilities.memory_push import (
    PUSH_PERSONA_LIFE,
    PUSH_PROACTIVE_MESSAGE,
    PUSH_SHARED_EXPERIENCE,
    MemoryPushRecord,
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
    role_id="role-kazusa",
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
        for bad in ("", "  ", None, False, "unknown", "unknown_selfid", "self", "bot", "qq_official",
                    "bot-0123456789abcdef0123456789abcdef"):
            self.assertEqual(_clean_runtime_self_id(bad), "")
        self.assertEqual(_clean_runtime_self_id("kazusa_tg_bot"), "kazusa_tg_bot")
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
            message_obj=NS(self_id="kazusa_tg_bot"),
            get_self_id=lambda: "kazusa_tg_bot",
        )
        captured = bridge1.remember_runtime_self_id(tg_event)
        self.assertEqual(captured, "kazusa_tg_bot")
        self.assertEqual(bridge1.runtime_self_id("我的电报实例", "我的电报实例"), "kazusa_tg_bot")
        self.assertEqual(stored[_runtime_self_id_storage_key("我的电报实例", "我的电报实例")], "kazusa_tg_bot")

        # Simulated restart: fresh bridge hydrates persisted runtime_self_id from authority.
        bridge2 = object.__new__(MultiPrivateBridge)
        bridge2.authority = authority
        bridge2.context = NS(get_platform_inst=lambda _pid: None)
        bridge2._runtime_self_ids = {}
        self.assertEqual(bridge2.runtime_self_id("我的电报实例", "我的电报实例"), "kazusa_tg_bot")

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

    async def test_telegram_chinese_account_uses_runtime_self_id_across_all_three_push_kinds(self):
        ctx = _tg_context()
        derived_bot = ctx.scope.bot_id

        fake_bridge = NS(
            runtime_self_id=lambda pid, aid: "kazusa_tg_bot" if (pid, aid) == ("我的电报实例", "我的电报实例") else "",
            personas={(derived_bot, "和纱"): NS(bot_id=derived_bot, persona_id="和纱", role=NS(subject_id="role-kazusa"))},
        )
        fake_session = NS(
            bridge=fake_bridge,
            settings=NS(personas=()),
            runtime=None,
            now=lambda: NOW,
        )
        resolved = MultiHostSession._memory_push_identity(fake_session, ctx)
        self.assertEqual(resolved["owner_bot_id"], "kazusa_tg_bot")
        self.assertEqual(resolved["runtime_self_id"], "kazusa_tg_bot")
        self.assertEqual(resolved["v2_derived_bot_id"], derived_bot)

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
        for written in writes:
            self.assertEqual(written["metadata"]["owner_bot_id"], "kazusa_tg_bot")
            self.assertEqual(written["metadata"]["v2_derived_bot_id"], derived_bot)
            self.assertEqual(written["subject"]["id"], "kazusa_tg_bot")
            self.assertNotEqual(written["subject"]["id"], derived_bot)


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
